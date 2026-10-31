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

import inspect
from datetime import datetime, time, timedelta, timezone

from app.adapters import dw_reader, eq_raw_api
from app.planner import scan_compare

VN = timezone(timedelta(hours=7))
DEFAULT_DAY_START_HOUR = 6


def production_day_window(day, day_start_hour=DEFAULT_DAY_START_HOUR):
    """Half-open production-day window [day at day_start_hour, next day at day_start_hour) in VN time."""
    if isinstance(day_start_hour, bool) or not isinstance(day_start_hour, int) or not 0 <= day_start_hour <= 23:
        raise ValueError("day_start_hour must be an int in 0..23")
    start = datetime.combine(day, time(day_start_hour, 0), tzinfo=VN)
    return start, start + timedelta(days=1)


def _aware(value, key):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("%s must be a timezone-aware datetime" % key)
    return value


async def _call(fn, *args):
    result = fn(*args)
    if inspect.isawaitable(result):
        result = await result
    return result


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
        raise ValueError("t0 must be before t1")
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


_T = {
    "vi": {
        "head": "Lượt quét tại {code} từ {t0} đến {t1} (ngày sản xuất tính từ {axis:02d}:00 đến {axis:02d}:00 hôm sau):",
        "s1": "- Nguồn (i) kết quả sản xuất: {n} serial khác nhau.",
        "s1_none": "- Nguồn (i) kết quả sản xuất: không có số (nguồn này hiện không trả lời được cho kỳ này).",
        "s2": "- Nguồn (ii) dữ liệu thô từ máy: {n} serial khác nhau.",
        "s2_no_machine": "- Nguồn (ii) dữ liệu thô từ máy: nút này không có máy nên chỉ có nguồn (i).",
        "s2_none": "- Nguồn (ii) dữ liệu thô từ máy: không có số (nguồn này hiện không trả lời được cho kỳ này).",
        "gap": "- Mức lệch: nguồn (ii) {sign}{gap} serial so với nguồn (i){pct}.",
        "gap_pct": " ({pct}% so với nguồn (i))",
        "boundary": "- Kỳ cắt ngang mốc kho tại {when}: số đã ghép hai phần trước và sau mốc, serial quét ở cả hai phía mốc được tính ở mỗi phía.",
        "partial": "- Các trạm không có máy trong nút (chỉ có trong nguồn (i)): {codes}.",
    },
    "en": {
        "head": "Scan count at {code} from {t0} to {t1} (production day runs {axis:02d}:00 to {axis:02d}:00 next day):",
        "s1": "- Source (i) production result: {n} distinct serials.",
        "s1_none": "- Source (i) production result: no figure (this source cannot answer for this period).",
        "s2": "- Source (ii) equipment raw data: {n} distinct serials.",
        "s2_no_machine": "- Source (ii) equipment raw data: this node has no machine, so only source (i) applies.",
        "s2_none": "- Source (ii) equipment raw data: no figure (this source cannot answer for this period).",
        "gap": "- Gap: source (ii) is {sign}{gap} serials versus source (i){pct}.",
        "gap_pct": " ({pct}% versus source (i))",
        "boundary": "- The period straddles the warehouse cutoff at {when}: the figure merges the parts before and after the cutoff, and a serial scanned on both sides is counted on each side.",
        "partial": "- Stations without a machine inside this node (present only in source (i)): {codes}.",
    },

    "ko": {
        "head": "{code} 스캔 횟수, {t0}부터 {t1}까지 (생산일은 {axis:02d}:00부터 다음 날 {axis:02d}:00까지입니다):",
        "s1": "- 출처 (i) 생산 결과: 서로 다른 시리얼 {n}개.",
        "s1_none": "- 출처 (i) 생산 결과: 수치 없음 (이 기간에는 이 출처가 응답할 수 없습니다).",
        "s2": "- 출처 (ii) 장비 원시 데이터: 서로 다른 시리얼 {n}개.",
        "s2_no_machine": "- 출처 (ii) 장비 원시 데이터: 이 노드에는 장비가 없어 출처 (i)만 있습니다.",
        "s2_none": "- 출처 (ii) 장비 원시 데이터: 수치 없음 (이 기간에는 이 출처가 응답할 수 없습니다).",
        "gap": "- 차이: 출처 (ii)가 출처 (i)보다 {sign}{gap}개{pct}.",
        "gap_pct": " (출처 (i) 대비 {pct}%)",
        "boundary": "- 기간이 {when}의 창고 기준점을 가로지릅니다: 수치는 기준점 전후 두 부분을 합친 것이며, 양쪽에서 모두 스캔된 시리얼은 각 쪽에서 셉니다.",
        "partial": "- 이 노드 안에서 장비가 없는 작업장 (출처 (i)에만 있음): {codes}.",
    },
}


def _fmt_dt(value):
    return value.astimezone(VN).strftime("%d/%m/%Y %H:%M")


def render(result, locale="vi"):
    """Render a count_scans result as answer text. Only numbers already in the result are printed."""
    lang = str(locale or "vi").lower()[:2]
    if lang not in _T:
        lang = "vi"
    tpl = _T[lang]
    node = result["node"]
    period = result["period"]
    axis = int(result.get("axis_start_hour", DEFAULT_DAY_START_HOUR))
    lines = [tpl["head"].format(code=node.get("code", ""), t0=_fmt_dt(period["t0"]), t1=_fmt_dt(period["t1"]), axis=axis)]
    source1 = result.get("source1")
    lines.append(tpl["s1"].format(n=source1["serials"]) if source1 is not None else tpl["s1_none"])
    reason2 = result.get("source2_reason")
    source2 = result.get("source2")
    if reason2 == "no_machine":
        lines.append(tpl["s2_no_machine"])
    elif source2 is not None:
        lines.append(tpl["s2"].format(n=source2["serials"]))
    else:
        lines.append(tpl["s2_none"])
    if result.get("gap") is not None:
        pct = tpl["gap_pct"].format(pct=result["gap_pct"]) if result.get("gap_pct") is not None else ""
        gap = result["gap"]
        lines.append(tpl["gap"].format(sign="+" if gap > 0 else "", gap=gap, pct=pct))
    for key in ("source1", "source2"):
        boundary = (result.get("boundaries") or {}).get(key)
        if boundary is not None:
            lines.append(tpl["boundary"].format(when=_fmt_dt(boundary)))
    if result.get("partial_no_machine"):
        lines.append(tpl["partial"].format(codes=", ".join(result["partial_no_machine"])))
    return "\n".join(lines)



class ScanClarify(Exception):
    """The question cannot be answered as asked: the caller must ask again or say so."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason

    def text(self, locale="vi"):
        messages = {
            "missing_period": {
                "vi": "Bạn muốn xem lượt quét của ngày nào? Hãy cho tôi biết ngày (ngày sản xuất tính từ 06:00 đến 06:00 hôm sau).",
                "en": "Which day should I count scans for? Please give me the date (the production day runs 06:00 to 06:00 next day).",
                "ko": "어느 날짜의 스캔 횟수를 볼까요? 날짜를 알려 주세요 (생산일은 06:00부터 다음 날 06:00까지입니다).",
            },
            "node_not_found": {
                "vi": "Tôi không tìm thấy nút (line / công đoạn / trạm / máy) này trong danh mục của nhà máy. Bạn kiểm tra lại mã giúp tôi.",
                "en": "I cannot find this node (line / process / station / machine) in the factory catalogue. Please check the code.",
                "ko": "공장 카탈로그에서 이 노드(라인 / 공정 / 작업장 / 장비)를 찾을 수 없습니다. 코드를 확인해 주세요.",
            },
            "node_ambiguous": {
                "vi": "Mã này khớp nhiều nút trong nhà máy. Bạn nói rõ line / công đoạn / trạm / máy giúp tôi.",
                "en": "This code matches several nodes in the factory. Please say which line / process / station / machine you mean.",
                "ko": "이 코드와 일치하는 노드가 여러 개입니다. 라인 / 공정 / 작업장 / 장비 중 어느 것인지 알려 주세요.",
            },
            "warehouse_unavailable": {
                "vi": "Kho dữ liệu hiện không truy cập được nên tôi chưa đếm được lượt quét. Bạn thử lại sau giúp tôi.",
                "en": "The data warehouse is not reachable right now, so I cannot count scans yet. Please try again later.",
                "ko": "지금은 데이터 웨어하우스에 연결할 수 없어 스캔 횟수를 셀 수 없습니다. 나중에 다시 시도해 주세요.",
            },
        }
        lang = str(locale or "vi").lower()[:2]
        entry = messages.get(self.reason, messages["node_not_found"])
        return entry.get(lang, entry["vi"])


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

