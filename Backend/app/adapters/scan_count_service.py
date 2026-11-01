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
never answered from those (rule L5). Node resolution (KG leaves, station
codes, equipment ids) is the caller's job; this service receives them.
"""

from datetime import datetime, time, timedelta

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
    """The question cannot be answered as asked: the caller must ask again or say so."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason

    def text(self, locale="vi"):
        return ktl.cau("sc_" + self.reason, _lang(locale))


_NODE_TYPE_MAP = {"line": "line", "process": "process", "work_station": "work_station",
                  "workstation": "work_station", "equipment": "equipment_id", "equipment_id": "equipment_id"}


def _descendants(index, start):
    children = {}
    for edge in index.get("edges") or []:
        if edge.get("rel") == "chua":
            children.setdefault((edge.get("src_type"), edge.get("src_id")), []).append((edge.get("dst_type"), edge.get("dst_id")))
    by_key = {(n.get("node_type"), n.get("node_id")): n for n in index.get("nodes") or []}
    out, seen, stack = [], set(), [(start.get("node_type"), start.get("node_id"))]
    while stack:
        key = stack.pop()
        if key in seen:
            continue
        seen.add(key)
        node = by_key.get(key)
        if node is not None and key != (start.get("node_type"), start.get("node_id")):
            out.append(node)
        stack.extend(children.get(key, []))
    return out, children, by_key


def _find_node(index, code):
    matches = [n for n in index.get("nodes") or [] if str(n.get("code") or "") == code]
    return matches


def _period_from_args(args, text):
    import re as _re
    from datetime import date as _date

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
    if day is None and text:
        m = _re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m:
            try:
                day = _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                day = None
        if day is None:
            m = _re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
            if m:
                try:
                    day = _date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                except ValueError:
                    day = None
    if day is None:
        raise ScanClarify("missing_period")
    hour = args.get("day_start_hour", DEFAULT_DAY_START_HOUR)
    return production_day_window(day, hour if isinstance(hour, int) else DEFAULT_DAY_START_HOUR)



async def chay(plan, index_loader=None):
    """Entry point mirroring dem_serial_service.chay: plan -> {chat_text, rows, result}.

    plan = {"filters": {"factoryCode"}, "args": {...}, "text": ..., "locale": ...}.
    Node identification: args["node_code"] when given, otherwise an exact node
    code token in the text, resolved against the warehouse KG index of the
    factory (FAC01 / DJVN1 stay separate even when a code exists in both).
    Raises ScanClarify when the period or the node cannot be pinned down.
    """
    filters = plan.get("filters") or {}
    factory = str(filters.get("factoryCode") or "").strip().upper()
    args = plan.get("args") or {}
    text = str(plan.get("text") or "")
    locale = plan.get("locale") or "vi"
    t0, t1 = _period_from_args(args, text)
    if index_loader is None:
        index_loader = dw_reader.kg_index
    try:
        index = await _call(index_loader, factory)
    except dw_reader.DwUnavailable:
        raise ScanClarify("warehouse_unavailable")
    code = str(args.get("node_code") or "").strip()
    candidates = _find_node(index, code) if code else []
    if not candidates and text:
        tokens = [tok.strip(",.;:()[]{}\"'") for tok in text.split()]
        for tok in tokens:
            found = _find_node(index, tok)
            if found:
                candidates, code = found, tok
                break
    if not candidates:
        raise ScanClarify("node_not_found")
    wanted_type = _NODE_TYPE_MAP.get(str(args.get("node_type") or "").strip())
    if wanted_type:
        typed = [n for n in candidates if _NODE_TYPE_MAP.get(str(n.get("node_type"))) == wanted_type]
        if typed:
            candidates = typed
    if len(candidates) > 1:
        raise ScanClarify("node_ambiguous")
    start = candidates[0]
    node_type = _NODE_TYPE_MAP.get(str(start.get("node_type")))
    if node_type is None:
        raise ScanClarify("node_not_found")
    descendants, children, _by_key = _descendants(index, start)
    stations = [n for n in descendants if _NODE_TYPE_MAP.get(str(n.get("node_type"))) == "work_station"]
    if node_type == "work_station":
        stations = [start] + stations
    equipment = [n for n in descendants if _NODE_TYPE_MAP.get(str(n.get("node_type"))) == "equipment_id"]
    if node_type == "equipment_id":
        equipment = [start] + equipment
        # Source (i) is counted by station: an equipment node counts at its parent station.
        start_key = (start.get("node_type"), start.get("node_id"))
        for parent_key, kids in children.items():
            if start_key in kids:
                parent = _by_key.get(parent_key)
                if parent is not None and _NODE_TYPE_MAP.get(str(parent.get("node_type"))) == "work_station":
                    stations = [parent] + stations
                break
    has_machine = bool(equipment)
    station_keys = {(n.get("node_type"), n.get("node_id")) for n in stations}
    with_machine = set()
    for eq in equipment:
        for key in station_keys:
            if (eq.get("node_type"), eq.get("node_id")) in children.get(key, []):
                with_machine.add(key)
    # A station also counts as with-machine when an equipment sits deeper under it.
    if len(with_machine) < len(equipment):
        desc_by_station = {}
        for st in stations:
            sub, _c, _b = _descendants(index, st)
            desc_by_station[(st.get("node_type"), st.get("node_id"))] = {
                (n.get("node_type"), n.get("node_id")) for n in sub}
        eq_keys = {(n.get("node_type"), n.get("node_id")) for n in equipment}
        for key, sub_keys in desc_by_station.items():
            if sub_keys & eq_keys:
                with_machine.add(key)
    stations_without = [str(n.get("code")) for n in stations
                        if (n.get("node_type"), n.get("node_id")) not in with_machine]
    node = {"node_type": node_type, "code": str(start.get("code") or code), "has_machine": has_machine,
            "stations_without_machine": stations_without if has_machine else []}
    result = await count_scans(factory, node, [str(n.get("code")) for n in stations],
                               [n.get("node_id") for n in equipment], t0, t1,
                               day_start_hour=args.get("day_start_hour", DEFAULT_DAY_START_HOUR)
                               if isinstance(args.get("day_start_hour", DEFAULT_DAY_START_HOUR), int) else DEFAULT_DAY_START_HOUR)
    return {"chat_text": render(result, locale), "rows": [result], "result": result}

