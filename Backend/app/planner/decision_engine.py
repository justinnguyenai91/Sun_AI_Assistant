from typing import Any, Dict
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC

from .domain_registry import get_registry
from .query_builder import QueryBuilder


class DecisionEngine:
    """
    Translate semantic plan into an execution plan for the data adapter.
    """

    def decide(self, semantic_plan: Dict[str, Any]) -> Dict[str, Any]:
        raw_query = semantic_plan.get("raw_query") or ""
        raw_lc = str(raw_query).lower()
        params = dict(semantic_plan.get("params") or {})

        registry = get_registry()

        # -----------------------------
        # Metrics (if present) help disambiguate entity selection
        # -----------------------------
        metrics = params.pop("metrics", None)
        frame_metrics = params.pop("_frame_metrics", None)
        # KHOAN-3258-TANG1-V2: remember whether a frame verdict was given
        # at all. Normalisation below collapses [] to None, but an empty
        # frame (frame present, no metric asked) is a verdict too: the
        # defect_percent default below must not fire for it, only when
        # no frame was given (None, the semantic path).
        frame_present = frame_metrics is not None
        if isinstance(metrics, str) and metrics.strip():
            metrics = [metrics.strip()]
        if not isinstance(metrics, list):
            metrics = None
        else:
            metrics = [str(m).strip() for m in metrics if str(m).strip()] or None
        # KHOAN-3258 V3: the frame's asked metrics ride on the execution plan
        # in their OWN field, normalized the same way. They must never be
        # merged into "metrics": metrics drives template choice, group_by
        # and the computed-plan path, and the default template already
        # providing a metric must not make the asked metric vanish
        # (R-1BF Q3 keeps it out of metrics). Adapters that state an asked
        # figure (e.g. wh_service's unreceived-docs sentence) read this
        # field next to "metrics".
        if isinstance(frame_metrics, str) and frame_metrics.strip():
            frame_metrics = [frame_metrics.strip()]
        if not isinstance(frame_metrics, list):
            frame_metrics = None
        else:
            frame_metrics = [str(m).strip() for m in frame_metrics if str(m).strip()] or None

        inferred_entity = None
        if metrics:
            for mid in metrics:
                ent = registry.metric_entity(mid)
                if ent:
                    inferred_entity = ent
                    break

        # -----------------------------
        # Canonicalize entity and action
        # -----------------------------
        # LLM entity can be wrong (e.g., "date"); use combined text + fallback to metrics.
        # Tu ngu NGUOI DUNG viet phai thang phan doan cua LLM: intent parser tung
        # doan entity='san luong' cho cau "nhap kho ..." -> ghep chuoi lai lam
        # "san luong" khop truoc va tra ve du lieu san xuat thay vi nhap kho.
        # Resolver da chot entity theo tu uu tien trong LOI GOC nguoi dung (vd.
        # "thoi gian van hanh" -> oee) thi khong doan lai tu cau da viet lai.
        if semantic_plan.get("entity_locked") and semantic_plan.get("entity"):
            entity = str(semantic_plan["entity"])
        else:
            entity = registry.canonical_entity(str(raw_query), fallback=None)
        if not entity:
            entity_text = f"{semantic_plan.get('entity') or ''} {raw_query}".strip()
            entity = registry.canonical_entity(entity_text, fallback=None)
        if not entity:
            # Ten chinh tac khong tu khop mau tu ngu cua chinh no ('loss_time' co
            # gach duoi, mau la "loss time") -> chu de ke thua tu ngu canh bi vut
            # bo khi nguoi dung chi doi nha may. Nhan lai truc tiep theo danh sach.
            _se = str(semantic_plan.get("entity") or "").strip()
            if _se in registry.known_entities():
                entity = _se
        if not entity:
            entity = inferred_entity

        # intent from upstream (LLM/parser) is treated as action-like.
        # "unknown" la ket qua fallback, khong phai mot hanh dong: dung no lam
        # action_text se nuot mat dong tu that ("liet ke" -> action query).
        _intent = str(semantic_plan.get("intent") or "").strip().lower()
        action_text = raw_query if _intent in ("", "unknown", "fallback") else semantic_plan.get("intent")
        action = registry.canonical_action(str(action_text), fallback="statistic")

        # Map high-level report intent to statistic templates
        if action == "report":
            action = "statistic"

        # Intent parser gan het cau hoi du lieu la "report" -> dong tu that trong cau
        # ("chi tiet", "liet ke", "tung lenh") bi nuot mat va ket qua bi gop lai.
        # 1B: a selector plan (_from_schema) carries the LLM verdict (detail -> query, else statistic, group_by from
        # args); the word rules below were for the old intent parser and must not flip that verdict.
        from_selector = bool(semantic_plan.get("_from_schema"))
        if not from_selector and action == "statistic" and registry.matches_action(raw_query, "query"):
            action = "query"

        # Nguoc lai: intent parser (LLM) doan "list" cho tu viet tat no khong biet
        # ("cho minh xem sl hom qua") -> do bang PO thay vi thong ke. Chi chap nhan
        # action=query khi cau THUC SU co dong tu liet ke.
        if not from_selector and action == "query" and not registry.matches_action(raw_query, "query"):
            action = "statistic"

        # -----------------------------
        # Group-by from semantic params
        # -----------------------------
        group_by = params.pop("group_by", None)
        order_by = params.pop("order_by", None)
        limit = params.pop("limit", None)
        _list_detail = bool(params.pop("_list_detail", False))
        if _list_detail:
            # Nguoi dung doi xem tung dong (raw data / chi tiet): khong lay lai chieu
            # nhom tu cau da viet lai.
            action = "query"
            group_by = None
        elif not group_by and not from_selector:
            group_by = registry.parse_group_by(raw_query)

        # normalize group_by into None | str | list
        if isinstance(group_by, list):
            group_by = [str(x).strip() for x in group_by if str(x).strip()]
        elif isinstance(group_by, str):
            group_by = group_by.strip() or None
        else:
            group_by = None

        if not entity:
            return {"action": "noop", "entity": None, "filters": params, "group_by": group_by, "viz": None}

        # 1B: a selector plan asking for a metric that no ungrouped template provides (defect_percent needs the
        # production denominator, which only grouped templates join) is grouped by the unit of its own period, read
        # from the resolved dates, never from the wording.
        if from_selector and not metrics and frame_metrics and action == "statistic":
            metrics = _metrics_beyond_default(entity, action, group_by, frame_metrics)
        if from_selector and metrics and not group_by and action == "statistic":
            group_by = _period_unit_group_by(entity, action, metrics, params)

        # -----------------------------
        # Hoi LOI theo LINE/MODEL: template API quality.defect_rate.* tra ve ban ghi
        # loi tho, roi bi gop bang bo gop "theo line" von danh cho lenh san xuat ->
        # ra dung 1 dong rong. Duong tinh (metrics) join san luong dung va co
        # defect_count + defect_percent, nen mac dinh dung duong do.
        # Trieu chung: "thong ke loi thang 3/2026 theo line" -> bang trong,
        # trong khi "loi thang 3/2026 theo line" -> 5 dong dung.
        # Ty le loi khong dinh nghia duoc theo tung dang loi: san luong khong co
        # chieu symptom. De nguyen se ra bang RONG thay vi top loi.
        if entity == "defect" and metrics:
            _gb_sym = group_by if isinstance(group_by, list) else ([group_by] if group_by else [])
            if "symptom" in _gb_sym and any("percent" in str(m) or "rate" in str(m) for m in metrics):
                import logging as _lg
                _lg.getLogger(__name__).info(
                    "Bo metric ty le khi nhom theo symptom (%s) -> dem so luong loi", metrics)
                metrics = None

        # "San luong VA OEE theo line": entity=production nhung metrics=['oee'].
        # Khong template nao khop cap nay -> ke hoach rong -> mot dong toan so 0,
        # roi LLM ket luan "khong co san luong nao" trong khi thuc te co.
        # Bang production da duoc ghep san cot OA/OP/OQ/OEE that, nen chi can bo
        # metric 'oee' di la ra dung thu nguoi dung hoi.
        if entity == "production" and metrics:
            _rest = [m for m in metrics
                     if str(m).strip().lower() not in ("oee", "oa", "op", "oq",
                                                       "availability", "performance")]
            if len(_rest) != len(metrics):
                import logging as _lg2
                _lg2.getLogger(__name__).info(
                    "San luong + OEE: bo metric %s, dung template san luong "
                    "(da co san cot OEE that)", metrics)
                metrics = _rest or None

        # Dung may: chi so "downtime_hours"/"loss_minutes" khong co template rieng,
        # nen ke hoach roi vao duong theo-chi-so va goi endpoint mac dinh /report
        # (404) -> bang rong. Bo metric di de dung template loss cua adapter oee.
        # Chi xay ra khi Groq bi gioi han va model noi bo doan ra metric (eval A09).
        if entity == "loss_time" and metrics:
            import logging as _lg3
            _lg3.getLogger(__name__).info(
                "Dung may: bo metric %s, dung template loss time", metrics)
            metrics = None

        # A frame that already named its metrics (frame_metrics, from the
        # selector path) is a verdict: the defect_percent default below must
        # not override it (a frame asking only defect_count stays one plain
        # defect run, not a computed percent join). An empty frame is a
        # verdict too. No frame verdict -> the default still applies, as
        # on the semantic path.
        if entity == "defect" and not metrics and not frame_present:
            _gb = group_by if isinstance(group_by, list) else ([group_by] if group_by else [])
            # N9-B93C: the canonical dimension name is processType, not process.
            if any(g in ("line", "model", "process", "processType") for g in _gb) and "symptom" not in _gb:
                metrics = ["defect_percent"]
                import logging
                logging.getLogger(__name__).info(
                    "Defect theo %s: dung metric defect_percent de join dung san luong", _gb)

        # Build execution plan (config-driven)
        # -----------------------------
        plan: Dict[str, Any] = {
            "entity": entity,
            "action": action,
            "filters": params,
            "group_by": group_by,
            "order_by": order_by,
            "limit": limit,
            "metrics": metrics,
            # Composite adapters (e.g. OEE service) may need the original wording
            # to pick a view (machine vs line) that group-by parsing cannot express.
            "raw_query": raw_query,
        }

        # KHOAN-3258-TANG1-V2: the frame's asked metrics ride on the plan
        # ONLY when the frame asked some. A question whose frame asked
        # nothing (or with no frame at all) keeps the origin plan
        # byte-identical, so no key is set then. Adapters read it with
        # plan.get("frame_metrics").
        if frame_metrics:
            plan["frame_metrics"] = frame_metrics

        # BAI 54 v4: KHONG chep semantic_plan["auth"] sang execution plan: token nguoi hoi chi lay tu khai bao
        # (auth_plan.nguoi_hoi), plan khong con la nguon.

        qb = QueryBuilder()
        plan = qb.build(plan)
        plan = _ensure_time_range(plan)
        plan = _clamp_time_range(plan)
        plan = _cut_open_actual_period(plan)

        # ============================================================
        # (REMOVED) Defect-by-dimension override to /productionOrder/search.
        # The premise was wrong on both counts: process-defect records DO carry
        # line/model info (processDefect.workStation.process.line, .productionOrder.modelId),
        # and productionOrder.defectQty is not maintained at this customer (always 0),
        # which silently zeroed every defect statistic. Defect templates now point
        # at /process-defect/search-v2 directly (see quality.defect_rate.* in templates.yaml).
        # ============================================================

        # Provide a reasonable default viz if template didn't set it
        if not plan.get("viz"):
            # Default to table for all statistical queries
            # Only use chart when explicitly requested by user
            plan["viz"] = "table"

        return plan

# ------------------------------------------------------------------
# Guardrail: cap the queried time window per entity so one chat message
# cannot sweep years of MES data (OEE joins 6 sources -> tighter cap).
# Configurable via RANGE_LIMIT_MONTHS_JSON, e.g. {"oee":3,"loss_time":3,"default":12}.
# ------------------------------------------------------------------
def _cut_open_actual_period(plan: Dict[str, Any]) -> Dict[str, Any]:
    """H67 at the one point every Planner data plan passes once its entity is final (MUSE-R-1BF4): an open period
    of actual figures ends today, whichever path built it (frame, words, inherited, fallback resolver). Planned
    figures, closed and future periods are left as they are (same table as doi_moc, ontology cat_ky_mo)."""
    filters = plan.get("filters")
    if not isinstance(filters, dict) or not filters.get("from") or not filters.get("to"):
        return plan
    from .tool_selector import cut_open_period_for_entity

    frm, to = str(filters["from"])[:10], str(filters["to"])[:10]
    new_from, new_to = cut_open_period_for_entity(frm, to, plan.get("entity"))
    if new_to != to:
        import logging

        logging.getLogger(__name__).info("[H67] open period of actual figures cut at today: %s..%s -> %s", frm, to, new_to)
        plan["filters"] = dict(filters, to=new_to)
    return plan


def _clamp_time_range(plan: Dict[str, Any]) -> Dict[str, Any]:
    import json as _json
    import os
    from datetime import date

    filters = plan.get("filters") or {}
    f_raw, t_raw = str(filters.get("from") or ""), str(filters.get("to") or "")
    if len(f_raw) < 10 or len(t_raw) < 10:
        return plan
    try:
        fy, fm, fd = int(f_raw[:4]), int(f_raw[5:7]), int(f_raw[8:10])
        ty, tm, td = int(t_raw[:4]), int(t_raw[5:7]), int(t_raw[8:10])
    except Exception:
        return plan
    try:
        limits = _json.loads(os.getenv("RANGE_LIMIT_MONTHS_JSON") or "{}")
    except Exception:
        limits = {}
    entity = str(plan.get("entity") or "")
    months = int(limits.get(entity, limits.get("default", 12)))
    if entity in ("oee", "loss_time") and entity not in limits:
        months = int(limits.get("default_oee", 3))
    # min allowed 'from' = first day of the month `months-1` months before 'to'
    total = (ty * 12 + (tm - 1)) - (months - 1)
    min_y, min_m = divmod(total, 12)
    min_from = date(min_y, min_m + 1, 1)
    if date(fy, fm, fd) < min_from:
        filters["from"] = min_from.isoformat()
        plan["filters"] = filters
        plan["range_clamped"] = {"requested_from": f_raw, "applied_from": min_from.isoformat(), "months": months}
    return plan

# ------------------------------------------------------------------
# Chan cuoi: khong bao gio goi MES cho du lieu theo thoi gian ma thieu
# from/to — mot cau cut mat ngu canh tung keo ve toan bo du lieu.
# ------------------------------------------------------------------
_TIME_BASED_ENTITIES = {
    "production", "defect", "oee", "loss_time",
    "goods_receipt", "goods_issue", "inspection", "maintenance",
    "material_coverage", "inventory",
    "production_schedule", "inbound_delivery", "maintenance_schedule", "inspection_report",
    "root_cause",  # B11b2: hoi sau luon theo ky (app.py hoi lai khi thieu, day chi la chan cuoi)
}


_METRICS_CFG = None


def _ontology_metrics() -> Dict[str, Any]:
    """Ontology metric definitions (same source planner._load_ontology_metrics reads), cached."""
    global _METRICS_CFG
    if _METRICS_CFG is None:
        import os

        from app.yaml_chat import nap_chat

        path = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
        try:
            with open(path, "r", encoding="utf-8") as f:
                doc = nap_chat(f) or {}
        except OSError:
            doc = {}
        metrics = doc.get("metrics")
        _METRICS_CFG = metrics if isinstance(metrics, dict) else {}
    return _METRICS_CFG


def _metric_available(qb: QueryBuilder, entity: str, metric: str, action: str = "statistic", visiting=frozenset()) -> bool:
    """True when the metric can be answered: a template of the entity provides it, or it is a computed
    metric of this entity (ontology formula) whose base dependencies are each provided by some template
    (the dynamic computed plan joins those base metrics, e.g. defect_percent = defect_count joined with
    production actual_production_qty). E138-C0: raw record templates no longer claim ratio metrics their
    own endpoint cannot compute, so template provides alone would make the metric look unanswerable and
    the frame plan would stay on the raw path. Another entity's metric never counts (R-1BF Q3)."""
    same = [t for t in qb._mau() if t.get("entity") == entity and t.get("action") == action]
    if any(qb._provides(t, [metric]) for t in same):
        return True
    if metric in visiting:
        return False
    cfg = _ontology_metrics()
    mdef = cfg.get(metric)
    if not isinstance(mdef, dict) or str(mdef.get("entity") or "") != entity:
        return False
    formula = mdef.get("formula")
    if not isinstance(formula, str) or not formula.strip():
        return False
    deps = mdef.get("depends_on")
    if not isinstance(deps, list) or not deps:
        return False
    visiting = visiting | {metric}
    for dep in deps:
        dep = str(dep).strip()
        if not dep:
            return False
        dep_def = cfg.get(dep)
        dep_entity = str(dep_def.get("entity") or "") if isinstance(dep_def, dict) else ""
        if _is_computed(dep_def):
            if not dep_entity or not _metric_available(qb, dep_entity, dep, action, visiting):
                return False
        elif not any(qb._provides(t, [dep]) for t in qb._mau()):
            return False
    return True


def _is_computed(mdef: Any) -> bool:
    return isinstance(mdef, dict) and isinstance(mdef.get("formula"), str) and bool(mdef.get("formula").strip())


def formula_dependencies(mdef: Any) -> list:
    """Ontology formula dependency keys of a metric definition, else [].

    The single shared reader of the ontology metric-definition keys
    ("formula" / "depends_on"): tier-2 modules such as multi_metric
    must use this (and _is_computed) instead of naming those keys
    themselves, so the 3.5 ratchet keeps one source of truth.
    """
    if not isinstance(mdef, dict):
        return []
    deps = mdef.get("depends_on")
    if not isinstance(deps, list):
        return []
    return [str(d).strip() for d in deps if isinstance(d, str) and str(d).strip()]


def _template_provides_metric(qb: QueryBuilder, tpl: Any, metric: str) -> bool:
    """True when a template claims the metric in its provides list.

    E138-C0 V2: the catalog is truthful now — a raw record template no
    longer claims a ratio metric its own endpoint cannot compute
    (defect_percent needs the production denominator, which only the
    computed join supplies), so the claim itself is the answer and the
    former self-containment check is redundant. A false claim re-added
    to the catalog is caught by the invariant scan in
    tests/test_e138c0_loi_line.py, which fails on any ratio claim whose
    dependencies the template cannot supply itself."""
    if tpl is None:
        return False
    return qb._provides(tpl, [metric])


def _metrics_beyond_default(entity: str, action: str, group_by, frame_metrics: list):
    """The frame metrics the template chosen without metrics does not provide and another template of the entity
    does, or that are computable from provided base metrics (see _metric_available); None otherwise (the metric-less
    plan already answers them, or nothing can). Only those metrics are pulled:
    a metric of another entity in the same frame (multi-metric runs share the turn frame) or one the default already
    provides never rides along (R-1BF Q3). A default without a provides list counts as not providing (prod parity:
    "sản lượng TMS tháng 9" reads prod.po.actual.month on prod 76fe946a too, test_b93_tester sl_vi_ok)."""
    qb = QueryBuilder()
    wanted = qb._requested_metrics(frame_metrics)
    if not wanted:
        return None
    default = qb.find_template_with_metrics(entity, action, group_by, None)
    beyond = []
    unanswerable = []
    for m in wanted:
        if _template_provides_metric(qb, default, m):
            continue
        if _metric_available(qb, entity, m, action):
            beyond.append(m)
        else:
            unanswerable.append(m)
    if unanswerable:
        # E158 V2 (narrowing): carry only the unanswerable metrics that belong
        # to this entity's own question. A metric of another entity is that
        # other entity's question, not this one: e.g. defect_count on a
        # root_cause (hoi_sau) plan is the service's evidence for ranking
        # suspects, not an unanswerable statistic question, so the old path
        # keeps it and cause / follow-up / trace questions keep their service
        # route instead of mes_chua_co_api with zero MES calls.
        _belonging = [m for m in unanswerable if _metric_belongs_to_entity(m, entity)]
        if _belonging:
            return _belonging
    return beyond or None


def _metric_belongs_to_entity(metric: str, entity: str) -> bool:
    """True when the metric is this entity's own question: its ontology entity
    is the plan entity, or (computed metric) one of its formula dependencies
    belongs to the plan entity (total_loss_qty = defect_count + scrap_qty is
    a defect question even though its own entity is production)."""
    cfg = _ontology_metrics()
    mdef = cfg.get(metric)
    if not isinstance(mdef, dict):
        return False
    if str(mdef.get("entity") or "") == entity:
        return True
    deps = mdef.get("depends_on")
    if isinstance(deps, list):
        for dep in deps:
            ddef = cfg.get(str(dep).strip())
            if isinstance(ddef, dict) and str(ddef.get("entity") or "") == entity:
                return True
    return False


def _period_unit_group_by(entity: str, action: str, metrics: list, filters: Dict[str, Any]):
    """[unit] for a metric that only grouped templates provide, the unit taken from the period dates: one day -> date,
    a Monday-Sunday week -> week, anything else -> month. None when an ungrouped template already provides the metric
    or no template provides it at all (the template choice then stands). E138-C0 V2: a computed metric no template
    provides directly (e.g. defect_percent, answered by the join of its base metrics) takes the same unit: the join
    groups by the period unit, and no ungrouped template provides it either. Known limit (R-1BF Q1): a quarter /
    several months / a week across a month end is split by month, since the catalog has no quarter or year template
    for these metrics and no grouping is worse (production would read daily rows)."""
    from datetime import date, timedelta
    qb = QueryBuilder()
    wanted = qb._requested_metrics(metrics)
    same = [t for t in qb._mau() if t.get("entity") == entity and t.get("action") == action and qb._provides(t, wanted)]
    if same:
        if any(qb._normalize_gb(t.get("group_by")) is None for t in same):
            return None
    elif not (len(wanted) == 1 and _is_computed(_ontology_metrics().get(wanted[0]))
              and _metric_available(qb, entity, wanted[0], action)):
        return None
    tr = filters.get("time_range") if isinstance(filters.get("time_range"), dict) else filters
    try:
        d_from = date.fromisoformat(str(tr.get("from") or "")[:10])
        d_to = date.fromisoformat(str(tr.get("to") or "")[:10])
    except ValueError:
        return ["month"]
    if d_from == d_to:
        return ["date"]
    if d_from.weekday() == 0 and d_to - d_from == timedelta(days=6):
        return ["week"]
    return ["month"]


def _ensure_time_range(plan: Dict[str, Any]) -> Dict[str, Any]:
    entity = str(plan.get("entity") or "")
    # Inventory is a point-in-time snapshot: a question with no period means
    # current stock, so no month-to-date range is set (otherwise dong_khung
    # shows an open month instead of the current as-of mark). SupplyService
    # defaults to the current month when "from" is missing
    # (adapters/supply_service.py:971-975). Other entities are unchanged.
    if entity == "inventory":
        return plan
    if entity not in _TIME_BASED_ENTITIES:
        return plan
    filters = plan.get("filters") or {}
    if filters.get("from") and filters.get("to"):
        return plan
    # H27 b: dau thang VN -> HOM NAY (khong phai cuoi thang: ngay chua toi khong co du lieu, ky mo di MES API)
    d_from, d_to = gio_vn.ky_mac_dinh()
    filters["from"] = d_from.isoformat()
    filters["to"] = d_to.isoformat()
    plan["filters"] = filters
    plan["time_defaulted"] = {"from": filters["from"], "to": filters["to"]}
    return plan

