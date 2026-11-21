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
``chay`` reads the node and the period from the ticket (args and the
frame) only; the question wording is never read, so the same ticket
always resolves the same way (E312).
"""

from datetime import date, datetime, time, timedelta
from pathlib import Path

from app.adapters import dw_reader, eq_raw_api
from app.ai import khung_tra_loi as ktl
from app.ai.day_start import current_day_start
from app.dw import gio_vn
from app.planner import scan_compare

VN = gio_vn.VN
DEFAULT_DAY_START_HOUR = 6


def _lang(locale):
    """App language code from ktl (BAI 56: language is decided in ONE place, khung_tra_loi.ngon_ngu)."""
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]


def production_day_window(day, day_start_hour=DEFAULT_DAY_START_HOUR, day_start_minute=0):
    """Half-open production-day window [day at day_start, next day at day_start) in VN time.

    E902: the minute is part of the day start — a non-zero minute must
    never silently keep 06:00 (that would misplace the window by up to
    1h30). A minute outside 0..59 raises ValueError like the hour does.
    """
    if isinstance(day_start_hour, bool) or not isinstance(day_start_hour, int) or not 0 <= day_start_hour <= 23:
        raise ValueError("scan_count_day_start_hour_out_of_range")
    if isinstance(day_start_minute, bool) or not isinstance(day_start_minute, int) or not 0 <= day_start_minute <= 59:
        raise ValueError("scan_count_day_start_minute_out_of_range")
    start = datetime.combine(day, time(day_start_hour, day_start_minute), tzinfo=VN)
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
                      day_start_hour=DEFAULT_DAY_START_HOUR, day_start_minute=0,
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
    result["axis_start_minute"] = day_start_minute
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
    # E794: a machine-less node with zero (i) serials and no MANUAL rows has
    # no scan data at all: say so instead of printing a zero (i) line.
    if (source1 is not None and source1.get("serials") == 0
            and result.get("source2_reason") == "no_machine"
            and not source1.get("manual_rows")):
        lines.append(ktl.cau("sc_empty", lang))
    else:
        lines.append(ktl.cau("sc_s1", lang, n=source1["serials"]) if source1 is not None
                     else ktl.cau("sc_s1_none", lang))
    # E794: MANUAL rows of source (i) are printed on their own line, with
    # their own counts from source1; the (i) serial count is unchanged.
    if source1 is not None and source1.get("manual_rows"):
        lines.append(ktl.cau("sc_manual", lang, d=source1["manual_rows"],
                            q=source1["manual_qty"]))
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


# V2 rule 2: a machine found in the live MES catalogue is never called
# missing. The warehouse count reads by station code and the hit carries
# none, so the answer names the machine (code, name, machine type) and
# asks back for its station / line instead of guessing (law 6).
# Sentence lives in khung_tra_loi ('sc_equipment_found', KHOAN-E864).


_NODE_TYPE_MAP = {"line": "line", "process": "process", "work_station": "work_station",
                  "workstation": "work_station", "equipment": "equipment_id", "equipment_id": "equipment_id"}


def _iso_day(value):
    """Calendar date from an ISO date value (YYYY-MM-DD), else None."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _window_days(window):
    """(first, last) days of a time window dict, else (None, None).

    Accepts the flat {from, to} shape, a tu/den pair whose sides may
    each carry from/to/ngay/date or a plain date, and a single-day
    {ngay/date/day} shape. A relative window (no dates, only a position
    such as yesterday) carries no day here: the planner resolves it
    into args from/to before the service runs.
    """
    if not isinstance(window, dict):
        return None, None
    first = _iso_day(window.get("from"))
    last = _iso_day(window.get("to"))
    if first is None:
        first = _iso_day(window.get("ngay") or window.get("date") or window.get("day"))
    if last is None:
        last = first
    for side, is_first in (("tu", True), ("den", False)):
        sub = window.get(side)
        if isinstance(sub, dict):
            day = _iso_day(sub.get("from") or sub.get("to") or sub.get("ngay") or sub.get("date"))
        elif isinstance(sub, str):
            day = _iso_day(sub)
        else:
            day = None
        if day is not None:
            if is_first:
                first = first or day
            else:
                last = last or day
    return first, last


def _day_start_from_args(args):
    """(hour, minute) day start for a ticket (E902).

    An explicit args day_start_hour / day_start_minute wins; when the
    ticket carries neither, the turn's day_start context supplies both
    (06:00 by default). A non-int or out-of-range explicit value falls
    back to the default for that field, never to a guessed hour.
    """
    hour = args.get("day_start_hour")
    minute = args.get("day_start_minute")
    if isinstance(hour, int) and not isinstance(hour, bool) and 0 <= hour <= 23:
        if isinstance(minute, int) and not isinstance(minute, bool) and 0 <= minute <= 59:
            return hour, minute
        return hour, 0
    if isinstance(minute, int) and not isinstance(minute, bool) and 0 <= minute <= 59:
        return DEFAULT_DAY_START_HOUR, minute
    return current_day_start()


def _period_from_args(args, khung=None):
    """(t0, t1) from the ticket only: args, then the frame time window.

    Sources in order: explicit args t0/t1 datetimes; a single args day /
    date; the args time_window day; args from/to dates; the frame
    (khung.thoi_gian) window. The question wording is never read: a
    ticket with no period asks again instead of guessing one.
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
            day = date.fromisoformat(str(raw_day)[:10])
        except ValueError:
            day = None
    if day is None:
        window = args.get("time_window")
        if isinstance(window, dict):
            day = _iso_day(window.get("day"))
    hour, minute = _day_start_from_args(args)
    if day is not None:
        return production_day_window(day, hour, minute)
    for window in ({"from": args.get("from"), "to": args.get("to")},
                   khung.get("thoi_gian") if isinstance(khung, dict) else None):
        first, last = _window_days(window)
        if first is None or last is None:
            continue
        if last < first:
            raise ScanClarify("missing_period")
        if first == last:
            return production_day_window(first, hour, minute)
        return production_day_window(first, hour, minute)[0], production_day_window(last, hour, minute)[1]
    raise ScanClarify("missing_period")



_DOI_TUONG_LOAI = None


def _doi_tuong_loai():
    """Frame object-kind -> KG node type, from ontology khung.doi_tuong_loai.

    Cached; an unreadable file yields no mapping, so no frame item counts
    as a station / machine (fail closed to asking again). No kind name
    lives in code: the ontology data decides which kinds are stations
    and machines.
    """
    global _DOI_TUONG_LOAI
    if _DOI_TUONG_LOAI is None:
        mapping = {}
        try:
            from app.yaml_chat import nap_chat as _nap_chat
            with open(Path(__file__).resolve().parents[1] / "config" / "ontology.yaml",
                      encoding="utf-8") as f:
                doc = _nap_chat(f)
            khung = (doc or {}).get("khung") or {}
            raw = khung.get("doi_tuong_loai") or {}
            if isinstance(raw, dict):
                mapping = {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v}
        except Exception:  # noqa: BLE001 - no ontology -> no frame node
            mapping = {}
        _DOI_TUONG_LOAI = mapping
    return _DOI_TUONG_LOAI


def _ticket_node_code(args):
    """Node code the ticket itself carries (args node_code / equipmentCode / equipment)."""
    for key in ("node_code", "equipmentCode", "equipment"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _frame_node(plan):
    """(phrase, only_machine) of the first frame object that is a station / machine.

    Only khung.doi_tuong items (falling back to a plain plan doi_tuong
    list, as in danh_muc_service) speak here, and only an item whose
    kind maps through the ontology to work_station / equipment_id. A
    line / process / other kind is not the scan node: it only narrows
    the match through the line arg. Returns (None, False) when the
    frame names no station or machine.
    """
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    mapping = _doi_tuong_loai()
    for src in (khung.get("doi_tuong"), plan.get("doi_tuong")):
        for item in src or []:
            if not isinstance(item, dict):
                continue
            phrase = str(item.get("nguyen_van") or "").strip()
            kind = mapping.get(str(item.get("loai") or "").strip())
            if not phrase or kind not in ("work_station", "equipment_id"):
                continue
            return phrase, kind == "equipment_id"
    return None, False


async def chay(plan, index_loader=None):
    """Entry point mirroring dem_serial_service.chay: plan -> {chat_text, rows, result}.

    plan = {"filters": {"factoryCode"}, "args": {...}, "khung": {...}, "locale": ...}.
    Node identification, in order: args["node_code"] / args["equipment"],
    then the first khung.doi_tuong item of station / machine kind (the
    kind is read from ontology khung.doi_tuong_loai, never hard-coded).
    The period comes from args / khung.thoi_gian (_period_from_args).
    The question wording is never read, so the same ticket always
    resolves the same way. Raises ScanClarify when the period or the
    node cannot be pinned down.
    """
    filters = plan.get("filters") or {}
    factory = str(filters.get("factoryCode") or "").strip().upper()
    args = plan.get("args") or {}
    locale = plan.get("locale") or "vi"
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else None
    t0, t1 = _period_from_args(args, khung)
    if index_loader is None:
        index_loader = dw_reader.kg_index
    try:
        index = await _call(index_loader, factory)
    except dw_reader.DwUnavailable:
        raise ScanClarify("warehouse_unavailable")
    code = _ticket_node_code(args)
    # E46/E47/E50: node resolution goes through the shared KG resolver only.
    from app.planner import kg_station_resolver as _kg
    _lang_sc = _lang(locale)
    _wanted = _NODE_TYPE_MAP.get(str(args.get("node_type") or "").strip())
    _line = str(args.get("line") or "").strip() or None
    if code:
        _res = _kg.resolve(index, "", node_code=code, line_code=_line,
                           only_machine=(_wanted == "equipment_id"))
    else:
        _phrase, _only_machine = _frame_node(plan)
        if _phrase is None:
            raise ScanClarify("node_not_found", text=ktl.cau("kg_not_in_catalog", _lang_sc))
        _res = _kg.resolve(index, _phrase, line_code=_line, only_machine=_only_machine)
    if _res["status"] == "suggest":
        raise ScanClarify("node_not_found", text=ktl.cau("kg_station_suggest", _lang_sc, typed=_res["query"],
                                                         suggestion=", ".join(_kg.describe(n) for n in _res["suggestions"])))
    if _res["status"] == "not_found":
        # M9 law (GS E796): the KG is last night's snapshot, so a node it
        # misses gets one shared live-catalogue check with the ticket's own
        # span (args node_code, else the frame station / machine phrase).
        # Only a work_station hit can be counted on: the warehouse count
        # reads by station code, and a line / process hit carries no DW
        # station code to count from, so it stays the nightly-catalogue
        # sentence instead of a made-up 0. A machine hit is never called
        # missing (V2 rule 2): it names the machine and asks back for its
        # station / line. A catalogue error never drops the old M9 output
        # (V2 rule 1): one source-error line, then the M9 sentence.
        _span = code if code else _phrase
        _kind = _wanted if code else ("equipment_id" if _only_machine else "work_station")
        _fb = await dw_reader.catalog_fallback(factory, _span, _kind)
        if _fb.get("found") and _fb.get("node_type") == "work_station":
            _node = {"node_type": "work_station", "code": _fb["code"],
                     "name": _fb.get("name") or _fb["code"]}
            _res = {"status": "single", "nodes": [_node], "stations": [_node],
                    "equipment": [], "parent": None}
        elif _fb.get("found") and _fb.get("node_type") == "equipment_id":
            raise ScanClarify("node_no_station_count",
                              text=ktl.cau("sc_equipment_found", _lang_sc, code=_fb["code"],
                                           name=_fb.get("name") or _fb["code"]))
        elif _fb.get("available"):
            raise ScanClarify("node_not_found", text=ktl.cau("kg_not_in_catalog", _lang_sc))
        else:
            raise ScanClarify("node_not_found", text=ktl.cau_loi_mes_unreachable(_lang_sc)
                              + "\n" + ktl.cau("kg_not_in_catalog", _lang_sc))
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
    # E902: no explicit args day_start_hour -> the turn's day_start
    # context supplies (hour, minute); an explicit hour wins.
    _hour, _minute = _day_start_from_args(args)
    result = await count_scans(factory, node, [str(n.get("code")) for n in stations],
                               [n.get("node_id") for n in equipment], t0, t1,
                               day_start_hour=_hour, day_start_minute=_minute)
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
                                     [n.get("node_id") for n in _meq], t0, t1,
                                     day_start_hour=_hour, day_start_minute=_minute)
            rows.append(_det)
            _s1 = _det.get("source1") or {}
            _s2 = _det.get("source2") or {}
            chat += "\n- %s: %s serial (i)%s." % (_kg.describe(_m), _s1.get("serials", "?"),
                                                 (" / %s serial (ii)" % _s2.get("serials")) if _s2 else "")
    return {"chat_text": chat, "rows": rows, "result": result}

