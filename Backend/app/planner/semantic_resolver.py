import logging
import re
from typing import Dict, Any

from . import time_expressions
from .domain_registry import get_registry
from .scope_filters import extract_scope_filters, is_factory_code

# Muc trong time_expressions.yaml -> goi y do min khi gom theo thoi gian
_TE_DATE_KEYS = {"date_range", "day_full", "day_month", "weekday_last_week", "sunday_last_week",
                 "weekday_this_week"}
_TE_MONTH_KEYS = {"this_month", "last_month", "month_year", "month_last_year", "month",
                  "month_to_date", "since_month"}
_TE_YEAR_KEYS = {"this_year", "last_year", "year_to_date", "next_year", "year_before_last"}  # B65-8: + nam sau / nam kia



# Chi so chi co o bang san xuat / bang loi: nhac toi la doi chu de, ke ca khi dang noi chu de khac.
_PRODUCTION_ANCHOR_METRICS = {"plan_qty", "actual_production_qty", "plan_attainment_percent",
                              "good_qty", "yield_rate", "variance_qty"}
_PRODUCTION_LIKE = {"production", "production_schedule", "oee"}
_DEFECT_ANCHOR_METRICS = {"defect_count", "defect_percent", "defect_ppm", "scrap_qty"}
# Bang san xuat da co cot loi; kiem tra IQC cung co NG -> khong doi chu de.
_DEFECT_LIKE = {"defect", "production", "oee", "inspection", "inspection_report"}
_LINE_COUNT_RE = re.compile(
    r"(m[aấ]y|bao\s*nhi[eê]u|nh[uữ]ng|c[aá]c|danh\s*s[aá]ch)\s*(line|d[aâ]y\s*chuy[eề]n)\b|how\s+many\s+lines",
    re.IGNORECASE)

class SemanticResolver:
    """
    Normalize intent into a semantic plan.
    Expects request to include 'intent' (dict from LLMIntentParser) and 'user_input'.
    """

    def resolve(self, request: Dict[str, Any]) -> Dict[str, Any]:
        intent = request.get("intent") or {}
        raw = intent.get("raw_query") or request.get("user_input") or ""

        registry = get_registry()

        params: Dict[str, Any] = {}

        # ------------------------------------------------------------
        # KPI/metric selection (config-driven)
        # We only select metric IDs here; formulas and dependencies are defined in ontology.yaml.
        # ------------------------------------------------------------
        # Normalize common shorthand so ontology synonyms can stay clean.
        # Example: "defect %" -> "defect percent"
        metric_text = str(raw).replace("%", " percent ")
        metrics = registry.parse_metrics(metric_text)
        if metrics:
            params["metrics"] = metrics

        # ------------------------------------------------------------
        # Factory context (routing): prefer explicit request.context.factoryCode
        # ------------------------------------------------------------
        ctx = request.get("context") or {}
        if isinstance(ctx, dict):
            fc = ctx.get("factoryCode") or ctx.get("factory")
            if isinstance(fc, str) and fc.strip():
                # The frontend's factory regex also matches line/model codes
                # ("line CA01" -> factoryCode=CA01 -> MES 601). Only accept
                # codes that are configured factories.
                if is_factory_code(fc):
                    params["factoryCode"] = fc.strip()
                else:
                    logging.getLogger(__name__).info(f"Ignoring non-factory context code: {fc}")

            # Pass-through a small set of optional adapter filters from context.
            # This is intentionally config/ops oriented (auth, routing, scoping).
            passthrough_keys = [
                "featureCode",
                "feature_code",
                "state",
                "factoryPks",
                "plantPks",
                "teamPks",
                "groupPks",
                "partPks",
                "linePks",
                "processPks",
                "finalYn",
                "reflect",
                "from",
                "to",
            ]
            for k in passthrough_keys:
                if k in ctx and ctx.get(k) is not None:
                    # do not override values extracted from text
                    params.setdefault(k, ctx.get(k))

            # BAI 54 v4: token MES nguoi hoi KHONG chep vao plan nua (nguon duy nhat: auth_plan.nguoi_hoi).

        # Nha may neu THANG trong cau phai thang ngu canh cu: "how about DJVN?" giua
        # phien dang xem TMS phai doi nha may, khong duoc giu factoryCode da merge.
        #
        # NHUNG `raw` la cau DA VIET LAI, khong phai loi nguoi dung. Bo viet lai
        # tung bia "nha may TMS" cho cau "Vay san luong hom nay thi sao ?" trong
        # khi ngu canh la DJVN -> he thong doi han nha may ma nguoi dung khong hay.
        # Nen: chi LOI NGUOI DUNG moi duoc quyen doi nha may.
        def _find_factory(text):
            # B65-7: mot cua thuc_the (ten tu registry / env), van loc bang is_factory_code nhu cu
            from . import thuc_the
            for cand in thuc_the.ten_nha_may_go(text):
                if is_factory_code(cand):
                    return cand
            return None

        _orig = str(request.get("original_input") or "") if isinstance(request, dict) else ""
        m_fc = _find_factory(_orig)          # nguoi dung tu go -> co quyen quyet dinh
        _fc_rw = _find_factory(raw)          # bo viet lai de nghi
        if not m_fc and _fc_rw:
            _saved = request.get("_saved_context") if isinstance(request, dict) else None
            _saved_fc = str((_saved or {}).get("factory_code") or "").upper()
            # Bo viet lai duoc phep NHAC LAI nha may cua ngu canh, va duoc phep sua
            # loi go neu cau goc con dau vet ("FAC0" -> "FAC01_CLOUD").
            _typo_trace = any(
                len(tok) >= 3 and _fc_rw.startswith(tok)
                for tok in re.findall(r"[A-Z][A-Z0-9_]{2,15}", _orig.upper())
            )
            if _fc_rw == _saved_fc or _typo_trace:
                m_fc = _fc_rw
            else:
                logging.getLogger(__name__).warning(
                    "Bo viet lai tu them nha may %s nhung nguoi dung khong go "
                    "(ngu canh: %s) -> BO QUA de khong doi nham nha may",
                    _fc_rw, _saved_fc or "(chua co)")

        if m_fc:
            if params.get("factoryCode") and str(params["factoryCode"]).upper() != m_fc:
                logging.getLogger(__name__).info(
                    f"Factory switched by message text: {params['factoryCode']} -> {m_fc}"
                )
            params["factoryCode"] = m_fc

        if "factoryCode" not in params:
            # Fallback to saved context from previous queries
            saved_context = request.get("_saved_context") if isinstance(request, dict) else None
            if isinstance(saved_context, dict):
                saved_fc = saved_context.get("factory_code")
                if saved_fc and is_factory_code(saved_fc):
                    params["factoryCode"] = saved_fc
                    logging.getLogger(__name__).info(f"Using factoryCode from saved context: {saved_fc}")

        # Scope filters mentioned inline: "line CA01", "máy TMS-023-0001", "công đoạn X".
        # Uu tien loi GOC cua nguoi dung: rewriter tung lam roi mat "line Motor".
        _orig_scope = extract_scope_filters(str(request.get("original_input") or "")) \
            if isinstance(request, dict) else {}
        for k, v in {**extract_scope_filters(str(raw)), **_orig_scope}.items():
            params.setdefault(k, v)

        # Cau tiep noi ("them 1 cot thoi gian van hanh", "chat luong thi sao?") khong
        # neu nha may, thoi gian hay line nao -> giu line da loc o cau truoc.
        # Cau neu nha may / moc thoi gian / "theo line" la cau hoi moi -> khong ke thua.
        if not any(k in params for k in ("lineCode", "lineName")) and isinstance(request, dict):
            _sc = request.get("_saved_context") or {}
            _codes = [c for c in (_sc.get("line_codes") or []) if c]
            _o = str(request.get("original_input") or "")
            _fresh = (
                _find_factory(_o)
                or re.search(r"\b(line|d\u00e2y\s*chuy\u1ec1n|day\s*chuyen)\b", _o, re.IGNORECASE)
                or re.search(r"(h\u00f4m|tu\u1ea7n|th\u00e1ng|n\u0103m|qu\u00fd|ng\u00e0y|\d{1,2}/\d{1,2}|today|yesterday|week|month|year)",
                             _o, re.IGNORECASE)
            )
            if len(_codes) == 1 and not _fresh and _o.strip():
                params["lineCode"] = str(_codes[0]).upper()
                logging.getLogger(__name__).info("Giu line %s tu cau truoc", params["lineCode"])

        # ------------------------------------------------------------
        # Infer entity from saved context if not explicitly mentioned
        # This helps with follow-up queries like "thế còn tháng 11" or "từ tháng 9 đến 1"
        # ------------------------------------------------------------
        # Cau nay co PHAI la cau tiep noi khong (chu de lay tu ngu canh, khong do
        # nguoi dung neu ra)? Dung de quyet dinh co ke thua chieu nhom hay khong.
        entity_from_context = False
        if "_saved_context" in request and isinstance(request.get("_saved_context"), dict):
            saved_context = request["_saved_context"]
            # If no entity mentioned and we have saved entity, use it
            # Entity rong HOAC rac: bo intent parser tung tra ve entity = "tháng 3"
            # cho cau "tháng 3 thì sao ?" -> khong con rong nen khong ke thua chu de,
            # cuoi ham lai mac dinh ve 'production' => nguoi dung hoi LOI ma nhan SAN LUONG.
            _ent_now = str(intent.get("entity", "")).strip()
            if _ent_now in ("", "None") or _ent_now not in registry.known_entities():
                # An entity named in the text (ontology synonyms) beats the remembered one.
                detected = registry.canonical_entity(str(raw), fallback=None)
                saved_entity = detected or saved_context.get("last_entity")
                if saved_entity:
                    entity_from_context = not detected
                    intent["entity"] = saved_entity
                    pass  # logging imported at module level
                    logging.getLogger(__name__).info(f"Using entity from saved context: {saved_entity}")

        # ------------------------------------------------------------
        # Time range extraction (supports explicit VN month range)
        # Example: "từ tháng 3 đến tháng 9 năm 2025"
        # ------------------------------------------------------------
        time_range = None
        time_granularity_hint: str | None = None
        _inherited_range = None

        # ============================================================
        # MOC THOI GIAN trong cau (da viet lai): mot nguon duy nhat
        # config/time_expressions.yaml. Truoc day ~250 dong regex rieng o day,
        # lech voi lop chon cong cu va buoc hoi lai. B64-5: bo not phan trung (tuan ISO,
        # quy 2025-Q1, khoang thang ISO / MM/YYYY, truoc/sau ngay theo date.today UTC) — YAML da hieu.
        # ============================================================
        _te = time_expressions.find(raw)
        if _te:
            time_range = {"from": _te["from"], "to": _te["to"]}
            _k = _te["key"]
            if _k in _TE_DATE_KEYS:
                time_granularity_hint = "date"
            elif _k in _TE_MONTH_KEYS:
                time_granularity_hint = "month"
            elif _k in _TE_YEAR_KEYS:
                time_granularity_hint = "year"

        # Trung tam da thay cum thoi gian ma khong doc chac ("tuan 53 nam 2027" khong ton tai,
        # "tuan 3 thang 9", "tuan 1 va tuan 6 nam 2026") -> phai HOI LAI. Cac nhanh du phong ben
        # duoi chi nhin "<so> <don vi>" nen nuot con so cua cum do thanh "53 nam gan nhat" /
        # "3 thang gan nhat" (B64-5 tester), va ke thua ky cu cung lang le thay cau nguoi dung.
        # B64-5 v3: xet ca CAU GOC nguoi dung go (original_input). Luot tiep noi, raw la ban VIET LAI:
        # bo viet lai tung bien "tuan 53 nam 2027" thanh "53 nam gan nhat" -> ky bia. Cau goc co cum
        # hoi_lai thi ca ky chua ro, bo luon moc ma ban viet lai sinh ra.
        _goc_tg = str(request.get("original_input") or "") if isinstance(request, dict) else ""
        _hoi_lai_tg = any(
            x.get("loai") == "hoi_lai"
            for c in (raw, _goc_tg) if c
            for x in time_expressions.hieu_thoi_gian(c))
        if _hoi_lai_tg:
            time_range, time_granularity_hint = None, None

        # B64-1: bo hai nhanh du phong "<so> <don vi> [gan nhat]" -> {value, unit}. "N don vi gan
        # nhat" trung tam da doc (last_n, thang lich); "N thang/nam" tron thi trung tam danh hoi_lai
        # (H26 a). Nhanh cu con nuot so cua "line 2 thang 13" thanh 2 thang va tinh thang = 30 ngay.

        # ============================================================
        # HOUR_RANGE - Hour range filter (stored for shift/time filter)
        # ============================================================
        # Pattern: "từ 8h đến 17h", "from 8:00 to 17:00"
        m_hour_range = re.search(r"\b(từ|tu|from)\s*(\d{1,2})(?:h|:|giờ)?\s*(?:00)?\s*(đến|den|to)\s*(\d{1,2})(?:h|:|giờ)?\s*(?:00)?\b", raw, re.IGNORECASE)
        if m_hour_range:
            hour_from = int(m_hour_range.group(2))
            hour_to = int(m_hour_range.group(4))
            if 0 <= hour_from <= 23 and 0 <= hour_to <= 23:
                params["hour_range"] = {"from": hour_from, "to": hour_to}

        if time_range:
            params["time_range"] = time_range
        else:
            # Cau cut khong neu thoi gian ("theo model di") ma rewriter khong chay
            # duoc (Groq 429) tung khien truy van MES KHONG co from/to -> tra ve
            # toan bo du lieu (371 dong) nhung trinh bay nhu cua ky dang xem.
            sc = request.get("_saved_context") if isinstance(request, dict) else None
            if (not _hoi_lai_tg and isinstance(sc, dict)
                    and sc.get("last_time_from") and sc.get("last_time_to")):
                params["time_range"] = {"from": str(sc["last_time_from"])[:10],
                                        "to": str(sc["last_time_to"])[:10]}
                _inherited_range = params["time_range"]
                logging.getLogger(__name__).info(
                    "Ke thua khoang thoi gian tu ngu canh: %s..%s",
                    params["time_range"]["from"], params["time_range"]["to"])

        # Group-by extraction from text via registry (config-driven)
        group_by = registry.parse_group_by(raw)

        # Chieu nhom nguoi dung TU GO phai duoc giu: bo viet lai tung nuot cum
        # "theo may" trong "thoi gian dung may thang 8 theo may" -> bang bi gom
        # theo thang, khong con tung may. Chi lay chieu KHONG phai thoi gian:
        # chu "thang 8" trong cau la BO LOC, khong phai chieu nhom.
        _o_txt = str(request.get("original_input") or "") if isinstance(request, dict) else ""
        if _o_txt:
            _time_dims = ("month", "week", "quarter", "year", "date")
            _o_dims = [d for d in (registry.parse_group_by(_o_txt) or []) if d not in _time_dims]
            _add = [d for d in _o_dims if d not in (group_by or [])]
            if _add:
                group_by = list(group_by or []) + _add
                logging.getLogger(__name__).info(
                    "Chieu nhom theo cau goc: them %s -> %s", _add, group_by)

        # "tháng 3 thì sao ?" — "tháng 3" o day la BO LOC thoi gian, khong phai
        # chieu nhom. registry.parse_group_by bat chu "tháng" nen tra ve ['month'],
        # khien cau hoi ve DUNG MOT THANG bi gom lai con 1 dong vo nghia.
        # Chi giu 'month' khi nguoi dung noi ro "theo tháng" / "by month".
        if group_by == ["month"] and isinstance(time_range, dict):
            _f, _t = str(time_range.get("from") or "")[:7], str(time_range.get("to") or "")[:7]
            _explicit = re.search(
                r"((theo|cho)\s+(t[uừ]ng\s+|m[oỗ]i\s+)?(th[aá]ng|thang)|by\s+(each\s+)?month|hang\s*th[aá]ng)",
                raw, re.IGNORECASE)
            if _f and _f == _t and not _explicit:
                group_by = []

        # N9-B93C: a bare time word inside a single-bucket time filter is
        # not a grouping dimension, even when combined with a spatial
        # dimension. Example: Vietnamese 'thang' matches the month synonym,
        # so 'defect rate by process ... September 2026' parses as
        # [month, processType], while the English/Korean equivalents parse
        # as [processType] only. The production join for defect_percent
        # then looks for a [month, processType] production template,
        # finds none, and the whole defect question falls back to the
        # unsupported-production sentence. Drop a time dimension only
        # when the time range covers exactly one bucket of that dimension,
        # at least one non-time dimension remains, and neither the
        # rewritten nor the original question explicitly requests grouping
        # by that dimension. Explicit month+process questions therefore
        # keep [month, processType] and stay unsupported, as before.
        if isinstance(group_by, list) and len(group_by) > 1 and isinstance(time_range, dict):
            # Time-grouping law: explicit grouping is read ONLY from the
            # shared time layer. hieu_thoi_gian() marks a grouping request
            # as loai 'chia_nhom' (key day/week/month/quarter/year),
            # while a plain time filter is loai 'moc'. No local time
            # regex lives here: every grouping phrase, including
            # standalone frequency words (monthly, hang thang),
            # must come from config/time_expressions.yaml group_units.
            _explicit_groups = set()
            try:
                _chia_map = {'day': 'date', 'week': 'week', 'month': 'month', 'quarter': 'quarter', 'year': 'year'}
                for _src in (raw, _o_txt):
                    for _el in time_expressions.hieu_thoi_gian(_src or ''):
                        if _el.get('loai') == 'chia_nhom' and _el.get('key') in _chia_map:
                            _explicit_groups.add(_chia_map[_el['key']])
            except Exception:
                _explicit_groups = set()
            _range_from = str(time_range.get('from') or '')[:10]
            _range_to = str(time_range.get('to') or '')[:10]
            try:
                from datetime import date as _bucket_date
                _d_from = _bucket_date.fromisoformat(_range_from)
                _d_to = _bucket_date.fromisoformat(_range_to)
                _single_bucket = {
                    'month': (_d_from.year, _d_from.month) == (_d_to.year, _d_to.month),
                    'week': _d_from.isocalendar()[:2] == _d_to.isocalendar()[:2],
                    'quarter': (_d_from.year, (_d_from.month - 1) // 3) == (_d_to.year, (_d_to.month - 1) // 3),
                    'year': _d_from.year == _d_to.year,
                    'date': _d_from == _d_to,
                }
            except Exception:
                _single_bucket = {
                    'month': bool(_range_from[:7] and _range_from[:7] == _range_to[:7]),
                    'year': bool(_range_from[:4] and _range_from[:4] == _range_to[:4]),
                    'date': bool(_range_from and _range_from == _range_to),
                    'week': False,
                    'quarter': False,
                }
            _time_dims = ('month', 'week', 'quarter', 'year', 'date')
            _non_time = [g for g in group_by if g not in _time_dims]
            if _non_time:
                _dropped = []
                for _dim in list(group_by):
                    if _dim not in _time_dims or not _single_bucket.get(_dim):
                        continue
                    if _dim in _explicit_groups:
                        continue
                    _dropped.append(_dim)
                if _dropped:
                    group_by = [g for g in group_by if g not in _dropped]
                    logging.getLogger(__name__).info('Dropped single-bucket time dimensions %s -> %s', _dropped, group_by)

        # Tuong tu cho tuan/ngay/quy: "tuan nay nhe" la BO LOC thoi gian, khong
        # phai chieu nhom. Khong chan thi cau tiep noi bi gom theo tuan va mat
        # chieu "theo line" dang ke thua (hoi quy 18/09, luc ca hai lop LLM ban).
        _TIME_ONLY = {"week": r"(theo|cho)\s+(t[uừ]ng\s+|m[oỗ]i\s+)?tu[aầ]n|by\s+week",
                      "date": r"(theo|cho)\s+(t[uừ]ng\s+|m[oỗ]i\s+)?ng[aà]y|by\s+(day|date)|h[aà]ng\s*ng[aà]y",
                      "quarter": r"(theo|cho)\s+(t[uừ]ng\s+|m[oỗ]i\s+)?qu[yý]|by\s+quarter",
                      "year": r"(theo|cho)\s+(t[uừ]ng\s+|m[oỗ]i\s+)?n[aă]m|by\s+year"}
        if isinstance(group_by, list) and len(group_by) == 1 and group_by[0] in _TIME_ONLY:
            if not re.search(_TIME_ONLY[group_by[0]], raw, re.IGNORECASE):
                _prev = (request.get("_saved_context") or {}) if isinstance(request, dict) else {}
                _prev_gb = _prev.get("last_group_by") or []
                _prev_gb = [_prev_gb] if isinstance(_prev_gb, str) else list(_prev_gb)
                logging.getLogger(__name__).info(
                    "Bo chieu '%s' (chi la moc thoi gian), giu chieu cu %s", group_by[0], _prev_gb)
                group_by = [g for g in _prev_gb if g] if _prev_gb else []

        # Cau tiep noi chi doi thoi gian ("tháng 3 thì sao ?") van phai giu CHIEU
        # NHOM cua cau truoc. Khong ke thua thi "lỗi theo line" -> hoi thang khac
        # lai tra ve bang gop chung, nguoi dung tuong line da bi bo.
        # Shared default dimensions (same rules as the tool path): inherit
        # the previous dimensions on a follow-up, else split by line when
        # the tool allows it. Lazy import, as elsewhere in this file.
        from .tool_selector import default_dimensions, tools as _tool_list
        # The entity may not be on the intent yet (it is only detected from
        # the text further below); fall back to that same detection here, or
        # the allowed list is empty and every parsed dimension is wiped.
        _ent_for_dims = str(intent.get("entity") or "").strip()
        if not _ent_for_dims:
            _ent_for_dims = str(registry.canonical_entity(str(raw), fallback=None) or "")
        _allowed = []
        for _tool in _tool_list():
            if str(_tool.get("entity") or "") == _ent_for_dims:
                _allowed = [str(x) for x in (_tool.get("group_by") or [])]
                break
        _saved = request.get("_saved_context") if isinstance(request, dict) else None
        _prev_gb = _saved.get("last_group_by") if isinstance(_saved, dict) else []
        # Dimensions the user explicitly asked for (parsed from the question
        # above) are never deleted by the selector-tool list of one tool:
        # that list is the LLM tool contract, not the semantic catalog, and
        # it lacks dimensions the template layer does support or must
        # diagnose as unsupported (B105 guard). default_dimensions only
        # decides when the question named no dimension (inherit / default).
        _explicit_gb = [str(x) for x in group_by if str(x).strip()] if isinstance(group_by, list) else []
        group_by = _explicit_gb or default_dimensions(group_by, {}, _allowed, _prev_gb, entity_from_context)
        logging.getLogger(__name__).info("Default dimensions: %s", group_by)


        # Detect defect symptom analysis patterns
        # This indicates user wants defect breakdown by symptom, not just total count
        # Patterns: "lỗi nào", "chi tiết lỗi", "hạng mục lỗi", "defect items", etc.
        # BUT: If user explicitly requests spatial dimensions (line, model, process), respect that instead
        if not group_by or not isinstance(group_by, list) or "symptom" not in group_by:
            # Check if user wants ANY dimension grouping (time or spatial)
            # Spatial: "theo line", "cho line", "theo từng line", "cho từng line", "by line", "by model"
            # Time: "theo tháng", "cho tháng", "by month", etc.
            spatial_dimension_pattern = r"\b((theo|cho)\s+(từng\s+|mỗi\s+|each\s+)?(line|dây|day|model|mẫu|mau|process|công\s*đoạn|cong\s*doan)|by\s+(each\s+)?(line|model|process))\b"
            time_dimension_pattern = r"\b((theo|cho)\s+(từng\s+|mỗi\s+|each\s+)?(tháng|thang|ngày|ngay|tuần|tuan|quý|quy|năm|nam|ca|shift)|by\s+(each\s+)?(month|day|week|quarter|year|shift))\b"
            
            has_spatial_grouping = re.search(spatial_dimension_pattern, raw, re.IGNORECASE)
            has_time_grouping = re.search(time_dimension_pattern, raw, re.IGNORECASE)
            
            # Defect symptom breakdown patterns
            defect_pattern = r"\b(" \
                r"lỗi\s+nào|loi\s+nao|" \
                r"lỗi\s+nhiều\s*nhất|loi\s+nhieu\s*nhat|" \
                r"loại\s+lỗi|loai\s+loi|" \
                r"dạng\s+lỗi|dang\s+loi|" \
                r"chi\s*tiết\s+lỗi|chi\s*tiet\s+loi|" \
                r"chi\s*tiết\s+defect|chi\s*tiet\s+defect|" \
                r"chi\s*tiết\s+(defect\s+)?symptom|chi\s*tiet\s+(defect\s+)?symptom|" \
                r"chi\s*tiết\s+hạng\s*mục\s+lỗi|chi\s*tiet\s+hang\s*muc\s+loi|" \
                r"hạng\s*mục\s+lỗi|hang\s*muc\s+loi|" \
                r"danh\s*sách\s+lỗi|danh\s*sach\s+loi|" \
                r"liệt\s*kê\s+lỗi|liet\s*ke\s+loi|" \
                r"phân\s*tích\s+lỗi|phan\s*tich\s+loi|" \
                r"defect\s+items?|" \
                r"defect\s+symptom\s+items?|" \
                r"defect\s+types?|" \
                r"error\s+types?|" \
                r"defect\s+breakdown|" \
                r"error\s+breakdown|" \
                r"symptom\s+breakdown|" \
                r"symptom\s+analysis|" \
                r"defect\s+details?|" \
                r"error\s+details?|" \
                r"list\s+of\s+(defects?|errors?)|" \
                r"which\s+(error|defect)|" \
                r"top.*lỗi|top.*loi" \
                r")\b"
            
            # Add symptom grouping ONLY if:
            # 1. Defect pattern detected (chi tiết lỗi, lỗi nào, etc.)
            # 2. No explicit spatial dimension requested (theo line, by model)
            # 3. No time dimension requested (theo tháng, by day)
            # Reasoning: "chi tiết lỗi theo line" → user wants line grouping with defect details, NOT symptom breakdown
            if re.search(defect_pattern, raw, re.IGNORECASE) and not has_spatial_grouping and not has_time_grouping:
                if not group_by:
                    group_by = ["symptom"]
                elif isinstance(group_by, list) and "symptom" not in group_by:
                    group_by.append("symptom")
                pass  # logging imported at module level
                logging.getLogger(__name__).info(f"Detected defect symptom pattern (no dimension conflict) → added group_by symptom")

        # If user asked for a specific month (e.g., "Jan 2026" / "tháng 1/2026")
        # but didn't specify a grouping dimension, default to monthly buckets.
        if (not group_by) and time_granularity_hint == "month":
            group_by = ["month"]

        # Clean up time-based grouping when symptom is primary dimension
        # Symptom queries should treat time as filter, not grouping
        # But keep spatial dimensions (line/model/process) if they exist
        if isinstance(group_by, list) and group_by and "symptom" in group_by:
            # Remove only time-based dimensions, keep spatial ones
            original_group_by = group_by.copy()
            group_by = [g for g in group_by if g not in ("date", "week", "month", "quarter", "year", "shift")]
            
            if not group_by:
                group_by = ["symptom"]
            pass  # logging imported at module level
            if original_group_by != group_by:
                logging.getLogger(__name__).info(f"Removed time dimensions from symptom query: {original_group_by} → {group_by}")

        if group_by:
            params["group_by"] = group_by

        # ------------------------------------------------------------
        # Planning filters extraction (minimal)
        # Example:
        # - "poType NORMAL"
        # - "PO type: REWORK"
        # - "loại lệnh = NORMAL"
        # ------------------------------------------------------------
        m_potype = re.search(
            r"\b(?:po\s*type|potype|loại\s*lệnh|loai\s*lenh)\b\s*(?:[:=]|là|la|is)?\s*([A-Za-z0-9_\-]+)",
            raw,
            re.IGNORECASE,
        )
        if m_potype:
            params["poType"] = m_potype.group(1)

        # ------------------------------------------------------------
        # Order-by extraction (minimal, metric-focused)
        # Examples:
        # - "order by actual desc"
        # - "sort by defect"
        # - "xếp theo thực tế giảm dần"
        # ------------------------------------------------------------
        raw_lc = str(raw).lower()

        # ------------------------------------------------------------
        # Top/Bottom N parsing (ranking-lite)
        # Examples:
        # - "Top 5 ..."
        # - "Worst 10 ..."
        # - "Top 5 loại lỗi" (Pareto)
        # This sets limit + a reasonable default order_by if user didn't specify one.
        # ------------------------------------------------------------
        limit = None
        m_top = re.search(r"\b(top|worst|bottom)\s*(\d{1,3})\b", raw_lc, re.IGNORECASE)
        if m_top:
            try:
                limit = int(m_top.group(2))
                if limit <= 0:
                    limit = None
            except Exception:
                limit = None
        if limit is None:
            m_top_vi = re.search(r"\b(top)\s*(\d{1,3})\b", raw_lc, re.IGNORECASE)
            if m_top_vi:
                try:
                    limit = int(m_top_vi.group(2))
                except Exception:
                    limit = None

        if isinstance(limit, int) and limit > 0:
            params["limit"] = limit

        def _map_sort_field(text: str):
            if re.search(r"\b(line\s*code|linecode|mã\s*dây\s*chuyền|ma\s*day\s*chuyen)\b", text, re.IGNORECASE):
                return "lineCode"
            if re.search(r"\b(line\s*name|tên\s*dây\s*chuyền|ten\s*day\s*chuyen)\b", text, re.IGNORECASE):
                return "lineName"
            if re.search(r"\b(model\s*code|modelcode|mã\s*model|ma\s*model)\b", text, re.IGNORECASE):
                return "modelCode"
            if re.search(r"\b(model\s*name|tên\s*model|ten\s*model)\b", text, re.IGNORECASE):
                return "modelName"
            if re.search(r"\b(plan\s*date|planned\s*date|by\s*date|date|ngày|ngay)\b", text, re.IGNORECASE):
                return "date"
            if re.search(r"\b(month|tháng|thang)\b", text, re.IGNORECASE):
                return "month"
            if re.search(r"\b(week|weekly|tuần|tuan)\b", text, re.IGNORECASE):
                return "week"
            if re.search(r"\b(quarter|quarterly|quý|quy)\b", text, re.IGNORECASE):
                return "quarter"
            if re.search(r"\b(year|yearly|năm|nam)\b", text, re.IGNORECASE):
                return "year"
            if re.search(r"\b(status|trạng\s*thái|trang\s*thai)\b", text, re.IGNORECASE):
                return "productionStatusLabel"
            if re.search(r"\b(process\s*type|process|công\s*đoạn|cong\s*doan)\b", text, re.IGNORECASE):
                return "processTypeCode"
            if re.search(r"\b(actual|thực\s*tế|thuc\s*te)\b", text, re.IGNORECASE):
                return "totalActualQty"
            if re.search(r"\b(plan|planned|kế\s*hoạch|ke\s*hoach)\b", text, re.IGNORECASE):
                return "totalPlanQty"
            if re.search(r"\b(defect|lỗi|loi)\b", text, re.IGNORECASE):
                # For quality surface outputs, the metric column is often defect_count.
                # For PO summary outputs, the metric column is totalDefectQty.
                if re.search(r"\b(defect\s*count|number\s*of\s*defects|số\s*lỗi|so\s*loi|số\s*lượng\s*lỗi|so\s*luong\s*loi|ng)\b", text, re.IGNORECASE):
                    return "defect_count"
                return "totalDefectQty"
            if re.search(r"\b(tact|takt)\b", text, re.IGNORECASE):
                return "avgTactTime"
            return None

        def _map_sort_dir(text: str):
            if re.search(r"\b(asc|ascending|tăng\s*dần|tang\s*dan)\b", text, re.IGNORECASE):
                return "asc"
            if re.search(r"\b(desc|descending|giảm\s*dần|giam\s*dan)\b", text, re.IGNORECASE):
                return "desc"
            return None

        sort_field = None
        sort_dir = None

        m_en = re.search(r"\b(order\s*by|sort\s*by)\s+([^\n\r]+)$", raw_lc, re.IGNORECASE)
        if m_en:
            clause = m_en.group(2)
            sort_field = _map_sort_field(clause)
            sort_dir = _map_sort_dir(clause)

        if sort_field is None:
            m_vi = re.search(r"\b(xếp\s*theo|sap\s*xep\s*theo|sắp\s*xếp\s*theo)\s+([^\n\r]+)$", raw_lc, re.IGNORECASE)
            if m_vi:
                clause = m_vi.group(2)
                sort_field = _map_sort_field(clause)
                sort_dir = _map_sort_dir(clause)

        if sort_field:
            params["order_by"] = {"field": sort_field, "direction": sort_dir or "desc"}

        # If user asked for Top N but didn't specify sorting, pick a sensible default.
        # B09d2h vong 2: mac dinh cu luon desc nen "top 3 line loi thap nhat" / "bottom 5" tra NGUOC chieu (so sai).
        # Doc chieu cung bo voi duong schema; co tu "thap/it/low/bottom" ma lai mo ho (kem tu cao, phu dinh, so
        # sanh...) -> khong dat order_by (luat 5: giu du dong) thay vi doan desc. Khong co tu thap -> giu desc cu.
        from .tool_selector import _chieu_top

        _tang, _giam, _chan = _chieu_top(raw)
        _top_dir = None if (_tang and (_giam or _chan)) else ("asc" if _tang else "desc")
        if isinstance(limit, int) and limit > 0 and "order_by" not in params and _top_dir:
            # If the query is about defects/symptoms, default to defect_count desc.
            if re.search(r"\b(defect|lỗi|loi|ppm|ng)\b", raw_lc, re.IGNORECASE):
                params["order_by"] = {"field": "defect_count", "direction": _top_dir}
            elif re.search(r"\b(actual|thực\s*tế|thuc\s*te)\b", raw_lc, re.IGNORECASE):
                params["order_by"] = {"field": "actual_production_qty", "direction": _top_dir}

        # If query is about defect symptom breakdown with "nhiều nhất"/"most", auto-sort by defect_count
        if "order_by" not in params:
            if params.get("group_by") and isinstance(params.get("group_by"), list) and "symptom" in params["group_by"]:
                # "top loai loi it nhat" khop "top" nhung hoi chieu nguoc -> khong ep desc.
                if _top_dir == "desc" and re.search(r"\b(nhiều\s*nhất|nhieu\s*nhat|most|highest|top)\b", raw_lc,
                                                    re.IGNORECASE):
                    params["order_by"] = {"field": "defect_count", "direction": "desc"}
                    params.setdefault("limit", 10)  # Default to top 10 if not specified
                    pass  # logging imported at module level
                    logging.getLogger(__name__).info(f"Auto-sorting symptom breakdown by defect_count desc with limit 10")

        # Default entity to production if we have time range but no explicit entity
        # This handles queries like "kiểm tra từ tháng 9 đến tháng 12"
        entity_str = str(intent.get("entity", "")).strip()
        is_empty_entity = entity_str in ("", "None") or re.search(r"(từ|from|đến|to|tháng|month|năm|year|/|\d{4})", entity_str, re.IGNORECASE)
        
        # Override entity to "defect" if query is about defect breakdown (symptom)
        # E.g., "lỗi nào nhiều nhất" should query defect entity, not production
        if params.get("group_by") and isinstance(params.get("group_by"), list) and "symptom" in params["group_by"]:
            intent["entity"] = "defect"
            pass  # logging imported at module level
            logging.getLogger(__name__).info(f"Overriding entity to 'defect' for symptom breakdown query")
        elif is_empty_entity:
            # Prefer an entity named in the text (ontology synonyms: loss_time, oee, defect...)
            detected = registry.canonical_entity(str(raw), fallback=None)
            if detected:
                intent["entity"] = detected
                pass  # logging imported at module level
                logging.getLogger(__name__).info(f"Entity from ontology synonyms: '{detected}' (was: '{entity_str}')")
            elif params.get("time_range") or params.get("from") or params.get("to"):
                intent["entity"] = "production"
                pass  # logging imported at module level
                logging.getLogger(__name__).info(f"Defaulting entity to 'production' for time range query (was: '{entity_str}')")

        # Nguoi dung noi "thoi gian van hanh" / "OP" nhung rewriter doi thanh
        # "loss time may" -> sai loai du lieu. Tu uu tien trong LOI GOC thang.
        _orig_txt = str(request.get("original_input") or "") if isinstance(request, dict) else ""
        _prio = registry.priority_entity(_orig_txt) if _orig_txt else None
        if _prio and intent.get("entity") != _prio and "symptom" not in (params.get("group_by") or []):
            logging.getLogger(__name__).info(
                "Entity theo tu uu tien trong cau goc: %s (thay cho %s)", _prio, intent.get("entity"))
            intent["entity"] = _prio

        # CHU DE theo LOI GOC. Bo viet lai tung bia chu de ("liet ke PO dang chay" ->
        # "liet ke xuat kho"), chu de bia do duoc luu lam ngu canh va keo sai ca
        # chuoi cau sau ("so luong ke hoach, thuc te" van ra xuat kho).
        _locked_entity = None
        if _orig_txt and not _prio:
            _sc_ent = str(((request.get("_saved_context") or {}) if isinstance(request, dict) else {})
                          .get("last_entity") or "")
            _orig_ent = registry.canonical_entity(_orig_txt, fallback=None)
            _orig_metrics = set(registry.parse_metrics(_orig_txt) or [])
            _why = ""
            if _orig_ent:
                _locked_entity, _why = _orig_ent, "tu thuc the trong cau goc"
            elif _orig_metrics & _PRODUCTION_ANCHOR_METRICS and _sc_ent not in _PRODUCTION_LIKE:
                _locked_entity, _why = "production", "chi so san xuat trong cau goc (%s)" % sorted(_orig_metrics)
            elif _orig_metrics & _DEFECT_ANCHOR_METRICS and _sc_ent not in _DEFECT_LIKE:
                _locked_entity, _why = "defect", "chi so loi trong cau goc (%s)" % sorted(_orig_metrics)
            elif _LINE_COUNT_RE.search(_orig_txt):
                _locked_entity, _why = "production", "hoi so line dang chay"
            elif _sc_ent in registry.known_entities() and "symptom" not in (params.get("group_by") or []):
                _locked_entity, _why = _sc_ent, "cau goc khong neu chu de -> giu chu de dang noi"
            if _locked_entity and _locked_entity != intent.get("entity"):
                logging.getLogger(__name__).info(
                    "Chu de theo cau goc: %s (thay cho %s) — %s", _locked_entity, intent.get("entity"), _why)
            if _locked_entity:
                intent["entity"] = _locked_entity

        # "raw data" / "chi tiet" / "liet ke": nguoi dung muon TUNG DONG. Bo viet lai
        # hay tu them "theo ngay" -> bi gop lai con 1 dong.
        # Chi san xuat co template liet ke tung dong (prod.query.raw).
        if (_orig_txt and intent.get("entity") == "production"
                and registry.matches_action(_orig_txt, "query") and not registry.parse_group_by(_orig_txt)):
            if params.get("group_by"):
                logging.getLogger(__name__).info(
                    "Cau goc yeu cau liet ke chi tiet, bo chieu nhom %s do bo viet lai them", params.get("group_by"))
            params["group_by"] = []
            params["_list_detail"] = True

        # Moc thoi gian neu trong cau GOC luon thang bo viet lai / LLM (bo viet lai
        # co the xoa "in August 2026", LLM co the bo trong "hom nay"). Mot nguon
        # duy nhat: config/time_expressions.yaml (ca thi hien tai "dang chay" = hom nay).
        if _orig_txt:
            _o_range = time_expressions.find(_orig_txt)
            if _o_range:
                _o_range = {"from": _o_range["from"], "to": _o_range["to"]}
                if params.get("time_range") != _o_range:
                    logging.getLogger(__name__).info(
                        "Moc thoi gian theo cau goc: %s..%s (thay cho %s)",
                        _o_range["from"], _o_range["to"], params.get("time_range"))
                    params["time_range"] = _o_range
                # Ky 1 ngay ("hom nay", "dang chay") ma bo viet lai them "thang nay"
                # -> chieu gom theo thang/tuan vo nghia, tru khi nguoi dung noi ro.
                _gb0 = params.get("group_by") or []
                if isinstance(_gb0, str):
                    _gb0 = [_gb0]
                _tdims = [d for d in _gb0 if d in ("month", "week", "year", "quarter")]
                if (_o_range["from"] == _o_range["to"] and _tdims
                        and not re.search(r"theo\s*(th[aá]ng|tu[aầ]n|n[aă]m|qu[yý])|by\s*(month|week|year|quarter)",
                                          _orig_txt, re.IGNORECASE)):
                    params["group_by"] = [d for d in _gb0 if d not in _tdims]
                    logging.getLogger(__name__).info("Ky 1 ngay -> bo chieu thoi gian %s", _tdims)
            else:
                time_expressions.log_if_unmatched(_orig_txt)

        # "so sanh thang 7 VA thang 8" = muon SO SANH: khoang ngay da do
        # time_expressions (muc month_span) tinh, o day chi them chieu gom theo thang.
        # Khac voi "tu thang 1 den thang 8" (mot khoang) — khong them chieu thang.
        if _orig_txt and "symptom" not in (params.get("group_by") or []):
            _ms = {int(x) for x in re.findall(r"(?:th[aá]ng|thang)\s*(\d{1,2})", _orig_txt)
                   if 1 <= int(x) <= 12}
            _listed = re.search(
                r"(?:th[aá]ng|thang)\s*\d{1,2}(?:\s*/\s*\d{4})?[^\d]{0,12}(?:v[aà]|and|&|,)\s*"
                r"(?:th[aá]ng|thang)?\s*\d{1,2}", _orig_txt, re.IGNORECASE)
            if len(_ms) >= 2 and _listed:
                logging.getLogger(__name__).info("Cau goc liet ke nhieu thang %s -> gom theo thang", sorted(_ms))
                _gb = params.get("group_by") or []
                if isinstance(_gb, str):
                    _gb = [_gb]
                if "month" not in _gb:
                    params["group_by"] = list(_gb) + ["month"]

        if _inherited_range is not None and params.get("time_range") is _inherited_range:
            # H67 (MUSE-R-1BF3 S1): the saved period may be a planned turn's full month; cut it for actual figures,
            # by the entity this plan ends with (it can change above)
            from .tool_selector import cut_open_period_for_entity
            _f, _t = cut_open_period_for_entity(_inherited_range["from"], _inherited_range["to"], intent.get("entity"))
            params["time_range"] = {"from": _f, "to": _t}

        out = {
            "intent": intent.get("intent"),
            "entity": intent.get("entity"),
            "raw_query": raw,
            "params": params,
        }
        if (_prio and out["entity"] == _prio) or (_locked_entity and out["entity"] == _locked_entity):
            # DecisionEngine tu doan lai entity tu cau DA VIET LAI -> phai khoa lai.
            out["entity_locked"] = True
        return out
