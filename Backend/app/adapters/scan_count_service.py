"""Two-source scan count service (design 4.4 round 2, G3).

Answers a scan-count question for one node (line / process / work_station /
equipment) from both sources and reports the gap, following rules L2-L7:

- counts are DISTINCT serials at every level (the readers count over the
  whole leaf set, never a sum of child counts);
- both sources and the signed gap are always reported, with no pass/fail
  verdict (scan_compare.compare keeps verdict None);
- a node without a machine has only source (i) and the answer says so;
- a source that cannot answer is reported as unavailable, never as zero;
- the production-day axis starts at the factory day-start hour (06:00 by
  default, passed in by the caller from Factory Configuration) and the
  rendered answer states that axis;
- a period straddling a warehouse cutoff is merged from the warehouse part
  and the API part, and the boundary is kept in the result and stated in
  the answer; no de-duplication across the boundary is guessed.

This module never imports error, OEE or downtime modules: a scan count is
never answered from those (rule L5). Node resolution is the shared KG
resolver's job (app.planner.kg_station_resolver, E46/E47/E50); ``chay``
calls it and ``count_scans`` receives the resolved stations / machines.
"""

from datetime import date as _date, datetime, time, timedelta

from app.adapters import dw_reader, eq_raw_api
from app.ai import khung_tra_loi as ktl
from app.dw import gio_vn
from app.planner import scan_compare

VN = gio_vn.VN
DEFAULT_DAY_START_HOUR = 6


def _lang(locale):
    """App language code from ktl (BAI 56: language is decided in ONE place, khung_tra_loi.ngon_ngu)."""
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]


def production_day_window(day, day_start_hour=DEFAULT_DAY_START_HOUR):
    """Half-open production-day window [day at day_start_hour, next day at day_start_hour) in VN time."""
    if isinstance(day_start_hour, bool) or not isinstance(day_start_hour, int) or not 0 <= day_start_hour <= 23:
        raise ValueError("scan_count_day_start_hour_out_of_range")
    start = datetime.combine(day, time(day_start_hour, 0), tzinfo=VN)
    return start, start + timedelta(days=1)


def _aware(value, key):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("scan_count_%s_not_aware" % key)
    return value


async def _call(fn, *args):
    """Call a reader directly (BAI 54 S law: no reflective door). Every reader of this service is
    a coroutine function (dw_reader / eq_raw_api and the test fakes alike), so await it."""
    return await fn(*args)


def _source_part(src, t0, t1, counted):
    return {"src": src, "t0": t0, "t1": t1, "serials": counted["serials"],
            "unlabeled": counted.get("unlabeled", 0), "manual_rows": counted.get("manual_rows", 0),
            "manual_qty": counted.get("manual_qty", 0), "dropped_rows": counted.get("dropped_rows", 0)}


async def _merged_source(t0, t1, dw_fn, api_fn):
    """One source over [t0, t1): warehouse part plus API part when straddling the cutoff.

    Returns (source_dict_or_None, boundary_or_None). The warehouse physically
    holds no rows past its cutoff, so reading the whole window from the
    warehouse yields exactly the warehouse part; the reader returns the
    cutoff in the same result. When the cutoff is None the warehouse has no
    such source and the whole window belongs to the API (split_period rule).
    When a needed API part cannot be answered, the whole source is None:
    a partial count must never be presented as the source total.
    """
    dw_counted = None
    cutoff = None
    if dw_fn is not None:
        try:
            dw_counted = await _call(dw_fn, t0, t1)
        except dw_reader.DwUnavailable:
            dw_counted = None
        if dw_counted is not None:
            cutoff = dw_counted.get("cutoff")
    parts = []
    boundary = None
    plan = scan_compare.split_period(t0, t1, cutoff) if dw_counted is not None else [{"src": "api", "t0": t0, "t1": t1}]
    for part in plan:
        if part["src"] == "dw":
            parts.append(_source_part("dw", part["t0"], part["t1"], dw_counted))
        else:
            if api_fn is None:
                return None, None
            try:
                api_counted = await _call(api_fn, part["t0"], part["t1"])
            except Exception:  # noqa: BLE001 -- an API failure is unavailability, not zero
                return None, None
            if api_counted is None:
                return None, None
            parts.append(_source_part("api", part["t0"], part["t1"], api_counted))
    merged = scan_compare.merge_parts(parts)
    boundary = merged["boundary"]
    return merged, boundary

async def count_scans(factory, node, workstation_codes, equipment_ids, t0, t1,
                      day_start_hour=DEFAULT_DAY_START_HOUR,
                      source1_dw=None, source2_dw=None, source1_api=None, source2_api=None):
    """Count scans for one node from both sources over [t0, t1).

    ``node`` is the scan_compare node dict; ``workstation_codes`` are the
    leaf stations of the node (source (i) is counted over the whole set) and
    ``equipment_ids`` the leaf machines (source (ii)). Reader callables are
    injectable for tests; by default the warehouse readers are used and
    source (ii) API goes through the isolated eq_raw_api adapter. A missing
    time window is a caller error (ValueError): the caller must ask the
    user again instead of guessing a period (law 6).
    """
    _aware(t0, "t0")
    _aware(t1, "t1")
    if t0 >= t1:
        raise ValueError("scan_count_t0_not_before_t1")
    if source1_dw is None:
        source1_dw = lambda a, b: dw_reader.scan_all_serials(factory, workstation_codes, a, b)  # noqa: E731
    if source2_dw is None:
        source2_dw = lambda a, b: dw_reader.raw_serials(factory, equipment_ids, a, b)  # noqa: E731
    if source2_api is None:
        source2_api = lambda a, b: eq_raw_api.fetch_raw_serials(factory, equipment_ids, a, b)  # noqa: E731
    source1, boundary1 = await _merged_source(t0, t1, source1_dw, source1_api)
    if node.get("has_machine"):
        source2, boundary2 = await _merged_source(t0, t1, source2_dw, source2_api)
    else:
        source2, boundary2 = None, None
    result = scan_compare.compare(node, source1, source2)
    result["source1_reason"] = None if source1 is not None else "unavailable"
    result["period"] = {"t0": t0, "t1": t1}
    result["axis_start_hour"] = day_start_hour
    result["boundaries"] = {"source1": boundary1, "source2": boundary2}
    return result


def _fmt_dt(value):
    return value.astimezone(VN).strftime("%d/%m/%Y %H:%M")


def render(result, locale="vi"):
    """Render a count_scans result as answer text via khung_tra_loi (sc_* templates).

    Only numbers already in the result are printed.
    """
    lang = _lang(locale)
    node = result["node"]
    period = result["period"]
    axis = int(result.get("axis_start_hour", DEFAULT_DAY_START_HOUR))
    lines = [ktl.cau("sc_head", lang, code=node.get("code", ""), t0=_fmt_dt(period["t0"]),
                     t1=_fmt_dt(period["t1"]), axis=axis)]
    source1 = result.get("source1")
    lines.append(ktl.cau("sc_s1", lang, n=source1["serials"]) if source1 is not None
                 else ktl.cau("sc_s1_none", lang))
    reason2 = result.get("source2_reason")
    source2 = result.get("source2")
    if reason2 == "no_machine":
        lines.append(ktl.cau("sc_s2_no_machine", lang))
    elif source2 is not None:
        lines.append(ktl.cau("sc_s2", lang, n=source2["serials"]))
    else:
        lines.append(ktl.cau("sc_s2_none", lang))
    if result.get("gap") is not None:
        pct = ktl.cau("sc_gap_pct", lang, pct=result["gap_pct"]) if result.get("gap_pct") is not None else ""
        gap = result["gap"]
        lines.append(ktl.cau("sc_gap", lang, sign="+" if gap > 0 else "", gap=gap, pct=pct))
    for key in ("source1", "source2"):
        boundary = (result.get("boundaries") or {}).get(key)
        if boundary is not None:
            lines.append(ktl.cau("sc_boundary", lang, when=_fmt_dt(boundary)))
    if result.get("partial_no_machine"):
        lines.append(ktl.cau("sc_partial", lang, codes=", ".join(result["partial_no_machine"])))
    return "\n".join(lines)


class ScanClarify(Exception):
    """The question cannot be answered as asked: the caller must ask again or say so.

    ``text`` (E50) overrides the fixed sc_* sentence: a near-name suggestion
    or a multi-match choice names the actual names, so it cannot live in a
    fixed template.
    """

    def __init__(self, reason, text=None):
        super().__init__(reason)
        self.reason = reason
        self._text = text

    def text(self, locale="vi"):
        if self._text is not None:
            return self._text
        return ktl.cau("sc_" + self.reason, _lang(locale))


_NODE_TYPE_MAP = {"line": "line", "process": "process", "work_station": "work_station",
                  "workstation": "work_station", "equipment": "equipment_id", "equipment_id": "equipment_id"}


def _period_from_args(args):
    """Production-day window from the ticket args only, never the question text.

    Sources, in order: explicit t0/t1 datetimes, a single day/date, or the
    reconciled from/to dates (tool_selector.reconcile_with_text sets those
    from the ticket period frame). A from/to range spans whole production
    days, from the start of the first day to the start of the day after
    the last. No period in the args -> ScanClarify("missing_period").
    """
    t0_raw, t1_raw = args.get("t0"), args.get("t1")
    if t0_raw and t1_raw:
        try:
            return _aware(datetime.fromisoformat(str(t0_raw)), "t0"), _aware(datetime.fromisoformat(str(t1_raw)), "t1")
        except ValueError:
            raise ScanClarify("missing_period") from None
    day = None
    raw_day = args.get("day") or args.get("date")
    if raw_day:
        try:
            day = _date.fromisoformat(str(raw_day)[:10])
        except ValueError:
            day = None
    if day is None:
        raw_from, raw_to = args.get("from"), args.get("to")
        if raw_from and raw_to:
            try:
                first = _date.fromisoformat(str(raw_from)[:10])
                last = _date.fromisoformat(str(raw_to)[:10])
            except ValueError:
                first = last = None
            if first is not None and last is not None and first <= last:
                hour = args.get("day_start_hour", DEFAULT_DAY_START_HOUR)
                hour = hour if isinstance(hour, int) else DEFAULT_DAY_START_HOUR
                start, _ = production_day_window(first, hour)
                _, end = production_day_window(last, hour)
                return start, end
    if day is None:
        raise ScanClarify("missing_period")
    hour = args.get("day_start_hour", DEFAULT_DAY_START_HOUR)
    return production_day_window(day, hour if isinstance(hour, int) else DEFAULT_DAY_START_HOUR)


def _cum_doi_tuong(plan):
    """Object phrases the LLM extracted: khung.doi_tuong nguyen_van items
    (or a plain plan['doi_tuong'] list). Order kept, duplicates dropped."""
    out = []
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    for src in (khung.get("doi_tuong"), plan.get("doi_tuong")):
        for item in src or []:
            value = item.get("nguyen_van") if isinstance(item, dict) else item
            value = str(value or "").strip()
            if value and value not in out:
                out.append(value)
    return out



async def chay(plan, index_loader=None):
    """Entry point mirroring dem_serial_service.chay: plan -> {chat_text, rows, result}.

    plan = {"filters": {"factoryCode"}, "args": {...}, "text": ..., "locale": ...}.
    Node identification: args["node_code"] (or equipmentCode / equipment)
    when given, otherwise the ticket frame object phrases
    (khung.doi_tuong nguyen_van), resolved against the warehouse KG index
    of the factory (FAC01 / DJVN1 stay separate even when a code exists in
    both). The question text is never scanned for a date or a node code.
    Raises ScanClarify when the period or the node cannot be pinned down.
    """
    filters = plan.get("filters") or {}
    factory = str(filters.get("factoryCode") or "").strip().upper()
    args = plan.get("args") or {}
    locale = plan.get("locale") or "vi"
    t0, t1 = _period_from_args(args)
    if index_loader is None:
        index_loader = dw_reader.kg_index
    try:
        index = await _call(index_loader, factory)
    except dw_reader.DwUnavailable:
        raise ScanClarify("warehouse_unavailable")
    code = str(args.get("node_code") or args.get("equipmentCode") or args.get("equipment") or "").strip()
    # E46/E47/E50: node resolution goes through the shared KG resolver only.
    from app.planner import kg_station_resolver as _kg
    _lang_sc = _lang(locale)
    _wanted = _NODE_TYPE_MAP.get(str(args.get("node_type") or "").strip())
    _line = str(args.get("line") or "").strip() or None
    _only_machine = (_wanted == "equipment_id")
    _res = None
    if code:
        _res = _kg.resolve(index, "", node_code=code, line_code=_line,
                           only_machine=_only_machine)
    else:
        _suggest = None
        for _phrase in _cum_doi_tuong(plan):
            _cand = _kg.resolve(index, _phrase, line_code=_line,
                                only_machine=_only_machine)
            if _cand["status"] in ("single", "grouped", "stations_only"):
                _res = _cand
                break
            if _cand["status"] == "ambiguous":
                raise ScanClarify("node_ambiguous", text=ktl.cau("kg_ask_choose", _lang_sc, typed=_cand["query"],
                                                                     options=", ".join(_kg.describe(n) for n in _cand["nodes"][:5])))
            if _cand["status"] == "suggest" and _suggest is None:
                _suggest = _cand
        if _res is None:
            _res = _suggest or {"status": "not_found", "nodes": [], "stations": [],
                                 "equipment": [], "suggestions": [], "parent": None, "query": ""}
    if _res["status"] == "suggest":
        raise ScanClarify("node_not_found", text=ktl.cau("kg_station_suggest", _lang_sc, typed=_res["query"],
                                                         suggestion=", ".join(_kg.describe(n) for n in _res["suggestions"])))
    if _res["status"] == "not_found":
        raise ScanClarify("node_not_found", text=ktl.cau("kg_not_in_catalog", _lang_sc))
    if _res["status"] == "ambiguous":
        raise ScanClarify("node_ambiguous", text=ktl.cau("kg_ask_choose", _lang_sc, typed=_res["query"],
                                                         options=", ".join(_kg.describe(n) for n in _res["nodes"][:5])))
    candidates = _res["nodes"]
    _res_stations = _res["stations"]
    _res_equipment = _res["equipment"]
    _res_parent = _res.get("parent")
    # E47: several matches sharing one parent are one grouped answer, not an
    # ambiguity; the resolver already decided single / grouped above.
    start = _res_parent or candidates[0]
    node_type = _NODE_TYPE_MAP.get(str(start.get("node_type"))) or "work_station"
    stations = list(_res_stations)
    equipment = list(_res_equipment)
    has_machine = bool(equipment)
    with_machine = {(n.get("node_type"), n.get("node_id")) for n in stations
                    if _kg.equipment_of(index, [n])}
    stations_without = [str(n.get("code")) for n in stations
                        if (n.get("node_type"), n.get("node_id")) not in with_machine]
    node = {"node_type": node_type, "code": str(start.get("code") or code), "has_machine": has_machine,
            "stations_without_machine": stations_without if has_machine else []}
    _hour = args.get("day_start_hour", DEFAULT_DAY_START_HOUR)
    _hour = _hour if isinstance(_hour, int) else DEFAULT_DAY_START_HOUR
    result = await count_scans(factory, node, [str(n.get("code")) for n in stations],
                               [n.get("node_id") for n in equipment], t0, t1, day_start_hour=_hour)
    rows = [result]
    chat = render(result, locale)
    if _res["status"] == "grouped":
        # E47: the grouped total is counted once over the whole leaf set
        # (count_scans above); each matched station/machine adds one detail row.
        for _m in _res["nodes"]:
            _mst = _kg.stations_of(index, [_m])
            if not _mst:
                continue
            _meq = _kg.equipment_of(index, [_m])
            _mnode = {"node_type": _NODE_TYPE_MAP.get(str(_m.get("node_type"))) or "work_station",
                      "code": str(_m.get("code") or ""), "has_machine": bool(_meq),
                      "stations_without_machine": []}
            _det = await count_scans(factory, _mnode, [str(n.get("code")) for n in _mst],
                                     [n.get("node_id") for n in _meq], t0, t1, day_start_hour=_hour)
            rows.append(_det)
            _s1 = _det.get("source1") or {}
            _s2 = _det.get("source2") or {}
            chat += "\n- %s: %s serial (i)%s." % (_kg.describe(_m), _s1.get("serials", "?"),
                                                 (" / %s serial (ii)" % _s2.get("serials")) if _s2 else "")
    return {"chat_text": chat, "rows": rows, "result": result}

