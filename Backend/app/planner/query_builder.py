import os
from typing import Dict, Any, Optional
import logging
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner import time_expressions  # B64-1: "N don vi gan nhat" tinh mot cho

from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)


class QueryBuilder:
    _templates = None

    def __init__(self, templates_path: Optional[str] = None):
        if templates_path:
            self.templates_path = templates_path
        else:
            self.templates_path = os.path.join(os.path.dirname(__file__), "..", "config", "templates.yaml")

        if QueryBuilder._templates is None:
            QueryBuilder._templates = self._load_templates()

    def _load_templates(self):
        try:
            with open(self.templates_path, "r", encoding="utf-8") as f:
                doc = nap_chat(f)
                return doc.get("templates", []) if isinstance(doc, dict) else []
        except OSError as e:
            logger.exception("Failed to load templates: %s", e)
            return []

    @staticmethod
    def _mau() -> list:
        """Template dang dung. B10s2b1y: co TRA_KHO_CHAT tat -> bo template adapter tra_kho (tra_kho.default), de
        khong duong nao (entity warehouse_query tu ngu canh cu / LLM) chon duoc no; doc co moi lan nhu tool_selector."""
        ds = QueryBuilder._templates or []
        from app.planner.tool_selector import TRA_KHO_TOOL, tra_kho_chat_bat

        if tra_kho_chat_bat():
            return ds
        return [t for t in ds if not (isinstance(t, dict)
                                      and str(t.get("adapter") or "").strip().lower() == TRA_KHO_TOOL)]

    def find_template(self, entity: str, action: str, group_by: Optional[str]):
        return self.find_template_with_metrics(entity=entity, action=action, group_by=group_by, metrics=None)

    def get_template_by_id(self, template_id: str | None):
        if not template_id:
            return None
        for t in self._mau():
            if t.get("id") == template_id:
                return t
        return None

    @staticmethod
    def _normalize_gb(gb):
        """Group-by set as a sorted tuple (order-insensitive), or None. Accepts a list,
        a comma-separated string, or a single string."""
        if gb is None:
            return None
        if isinstance(gb, list):
            parts = [str(x).strip() for x in gb if x]
            return tuple(sorted(parts)) if parts else None
        if isinstance(gb, str):
            if "," in gb:
                parts = [p.strip() for p in gb.split(",") if p.strip()]
                return tuple(sorted(parts)) if parts else None
            return (gb.strip(),)
        return None

    @staticmethod
    def _requested_metrics(metrics) -> Optional[list]:
        if isinstance(metrics, list):
            out = [str(m).strip() for m in metrics if str(m).strip()]
            return out or None
        return None

    @staticmethod
    def _provides(tpl: dict, requested_metrics: Optional[list]) -> bool:
        if not requested_metrics:
            return True
        provides = tpl.get("provides")
        if not isinstance(provides, list) or not provides:
            return False
        provides_set = {str(x).strip() for x in provides if str(x).strip()}
        # if any requested metric is provided, consider it a match (planner can request 1 primary metric)
        return any(m in provides_set for m in requested_metrics)

    def diagnose(self, entity, actions, group_by, metrics) -> list:
        """B105: when NO template matches, WHICH part really mismatches, using the same
        tiers as find_template_with_metrics (same _normalize_gb / _provides):
          - "action": the entity has no template for any of the tried actions;
          - "metric": templates exist but none provides the requested metric;
          - "dimension": templates provide the metric but none has exactly the requested
            group-by set and none is generic (no group_by) to fall back to.
        Empty = matched (nothing to report). This is the ONLY place that decides the
        mismatch kind; the answer builder only reads this list, never re-derives it."""
        ds = [t for t in self._mau() if isinstance(t, dict) and t.get("entity") == entity and t.get("action") in actions]
        if not ds:
            return ["action"]
        requested = self._requested_metrics(metrics)
        with_metric = [t for t in ds if self._provides(t, requested)]
        if not with_metric:
            return ["metric"]
        wanted = self._normalize_gb(group_by)
        if wanted is not None:
            gbs = [self._normalize_gb(t.get("group_by")) for t in with_metric]
            if wanted not in gbs and None not in gbs:
                return ["dimension"]
        return []

    def _can_represent_dimensions(self, template: dict, requested) -> bool:
        """True when a fallback template (different group_by, not generic) can still express
        the requested dimensions: its own group_by, its dimension_fields, or a date grain
        (daily rows regroup into month / week / quarter / year). Otherwise the fallback
        would silently substitute a differently-grouped figure, so it must not be used."""
        available = set(self._normalize_gb(template.get("group_by")) or ())
        fields = template.get("dimension_fields")
        if isinstance(fields, dict):
            available.update(str(k).strip() for k in fields if str(k).strip())
        available.update({"processType": "process", "process": "processType"}.get(c, c) for c in list(available))
        if "date" in available:
            available.update({"month", "week", "quarter", "year"})
        return set(requested) <= available

    def find_template_with_metrics(self, entity: str, action: str, group_by: Optional[str], metrics: Optional[list[str]]):
        normalize_gb = self._normalize_gb
        requested = normalize_gb(group_by)
        requested_metrics = self._requested_metrics(metrics)

        def provides_requested(tpl: dict) -> bool:
            return self._provides(tpl, requested_metrics)

        # prefer exact (order-insensitive) match on group_by
        for t in self._mau():
            if t.get("entity") == entity and t.get("action") == action:
                tpl_gb = normalize_gb(t.get("group_by"))
                if tpl_gb is not None and requested is not None and tpl_gb == requested and provides_requested(t):
                    return t

        # fallback: prefer templates with no group_by (generic)
        for t in self._mau():
            if t.get("entity") == entity and t.get("action") == action:
                if (t.get("group_by") in (None, "", []) or normalize_gb(t.get("group_by")) is None) and provides_requested(t):
                    return t

        # last fallback: any template matching entity+action
        for t in self._mau():
            if t.get("entity") == entity and t.get("action") == action:
                if not provides_requested(t):
                    continue
                return t
        return None

    def build(self, execution_plan: Dict[str, Any]) -> Dict[str, Any]:
        # enrich execution_plan in-place and return it
        entity = execution_plan.get("entity") or execution_plan.get("target")
        action = execution_plan.get("action")
        group_by = execution_plan.get("group_by")
        metrics = execution_plan.get("metrics")

        # Allow forcing a template_id (used by computed templates to run steps)
        forced = execution_plan.get("template_id")
        template = self.get_template_by_id(forced) if forced else None

        if template is None:
            template = self.find_template_with_metrics(entity, action, group_by, metrics=metrics)
        if template is None and str(action).lower() == "query":
            # Cau "liet ke / chi tiet" chi can DANH SACH ban ghi: khong rang buoc
            # group_by hay metric, neu khong se khong khop template nao va roi ve
            # duong tong hop mac dinh (1 dong gop).
            template = self.find_template_with_metrics(entity, action, None, metrics=None)
        if template is None and str(action).lower() == "query":
            # Loai du lieu da la DANH SACH san (lich SX, hang ve, lich bao tri, bien ban,
            # can doi vat tu...) chi co template statistic: "liet ke hang dang ve" tung
            # khong khop template nao -> tra ve rong.
            template = self.find_template_with_metrics(entity, "statistic", group_by, metrics=None) \
                or self.find_template_with_metrics(entity, "statistic", None, metrics=None)
            if template:
                execution_plan["action"] = "statistic"
        # B105: a fallback template grouped differently from the request must not silently
        # substitute its grouping (only when a metric is requested: with no metric the
        # plan is a generic production/defect view). If the fallback template cannot
        # express the requested dimensions (its group_by / dimension_fields / date grain),
        # drop it and record the real mismatch instead of returning wrongly-grouped data.
        if template is None or forced:
            pass
        elif self._requested_metrics(metrics) and self._normalize_gb(group_by):
            _template_gb = self._normalize_gb(template.get("group_by"))
            _requested_gb = self._normalize_gb(group_by)
            if _template_gb is not None and _template_gb != _requested_gb and not self._can_represent_dimensions(template, _requested_gb):
                template = None
        if template is None and entity:
            # B105: the layer that knows the reason records it on the plan; the answer
            # builder downstream only reads mismatch, never re-derives it.
            _actions = [action] + (["statistic"] if str(action).lower() == "query" else [])
            execution_plan["mismatch"] = self.diagnose(entity, _actions, group_by, metrics)
        if template:
            execution_plan["template_id"] = template.get("id")
            execution_plan["adapter"] = template.get("adapter")
            execution_plan.setdefault("aggregates", template.get("aggregates", []))
            # A question with no explicit dimension ("Today's production stats")
            # left group_by empty, so the planner skipped aggregation and dumped
            # raw MES records (audit fields + nested JSON) into the chat table.
            # Fall back to the template's own grain.
            if not execution_plan.get("group_by") and template.get("group_by"):
                execution_plan["group_by"] = template.get("group_by")
            # extended template schema support
            if template.get("type"):
                execution_plan.setdefault("type", template.get("type"))
            if template.get("provides"):
                execution_plan.setdefault("provides", template.get("provides"))
            if template.get("steps"):
                execution_plan.setdefault("steps", template.get("steps"))
            if template.get("formula"):
                execution_plan.setdefault("formula", template.get("formula"))
            if template.get("fixed_params"):
                execution_plan.setdefault("fixed_params", template.get("fixed_params"))
            if template.get("query_params"):
                execution_plan.setdefault("query_params", template.get("query_params"))
            if template.get("dimension_fields"):
                execution_plan.setdefault("dimension_fields", template.get("dimension_fields"))
            if template.get("dimension_defaults"):
                execution_plan.setdefault("dimension_defaults", template.get("dimension_defaults"))
            if template.get("measure"):
                execution_plan.setdefault("measure", template.get("measure"))
            # Optional routing and contract fields
            if template.get("method"):
                execution_plan.setdefault("method", template.get("method"))
            if template.get("endpoint"):
                execution_plan.setdefault("endpoint", template.get("endpoint"))
            if template.get("params"):
                execution_plan.setdefault("params", template.get("params"))
            if template.get("viz"):
                execution_plan.setdefault("viz", template.get("viz"))

        # convert time_range slot to explicit from/to params for adapters
        filters = execution_plan.get("filters") or {}
        tr = filters.get("time_range")
        if tr:
            from_to = self._time_range_to_from_to(tr)
            if from_to:
                filters.update(from_to)
                # remove time_range to avoid duplication
                filters.pop("time_range", None)

        # ------------------------------------------------------------
        # Default: production-result actual should use FINAL output
        # If the user doesn't ask for workstation-level detail, use:
        #   finalYn = Y and reflect = Y
        # so KPIs like defect PPM and plan achievement use end-of-line output.
        # ------------------------------------------------------------
        try:
            tpl_id = (template or {}).get("id")
            is_prod_actual_details = tpl_id in (
                "prod.result.actual.daily",
                "prod.result.actual.daily_shift",
            )

            if is_prod_actual_details:
                # Detect workstation/detail intent: process filters or group-by on process
                gb = execution_plan.get("group_by")
                gb_list = gb if isinstance(gb, list) else ([gb] if isinstance(gb, str) and gb.strip() else [])
                gb_norm = {str(x).strip() for x in gb_list if str(x).strip()}
                wants_workstation_detail = (
                    "process" in gb_norm
                    or "processType" in gb_norm
                    or "process_type" in gb_norm
                    or bool(filters.get("processPks"))
                )

                # Only apply defaults if user didn't explicitly set flags.
                if not wants_workstation_detail:
                    if not str(filters.get("finalYn") or "").strip():
                        filters["finalYn"] = "Y"
                    if not str(filters.get("reflect") or "").strip():
                        filters["reflect"] = "Y"
        except Exception:
            # Never block query execution on defaulting logic
            pass

        execution_plan["filters"] = filters
        return execution_plan

    def _time_range_to_from_to(self, tr) -> Optional[Dict[str, str]]:
        from datetime import date, timedelta, datetime
        try:
            # dict with explicit from/to
            if isinstance(tr, dict):
                if tr.get("from") and tr.get("to"):
                    # ensure isoformat strings
                    try:
                        _f = datetime.fromisoformat(str(tr.get("from")))
                        _t = datetime.fromisoformat(str(tr.get("to")))
                        return {"from": _f.date().isoformat(), "to": _t.date().isoformat()}
                    except Exception:
                        # fallthrough to other handlers
                        pass
                # structured {value, unit}: dang cu, resolver khong con sinh (B64-1). Con toi day
                # (LLM args, ngu canh cu) thi tinh THANG LICH qua bo doc trung tam, khong 30/365 ngay.
                val = tr.get("value")
                if "value" in tr or "unit" in tr:
                    logger.warning("time_range value/unit cu: %s", tr)
                if isinstance(val, int) and not isinstance(val, bool):
                    r = time_expressions.last_n_range(val, tr.get("unit"), gio_vn.hom_nay())
                    if r:
                        return {"from": r[0].isoformat(), "to": r[1].isoformat()}

            # string: ISO range like '2024-01-01/2024-01-31' or single ISO date
            if isinstance(tr, str):
                if "/" in tr:
                    parts = tr.split("/", 1)
                    try:
                        f = datetime.fromisoformat(parts[0].strip()).date()
                        t = datetime.fromisoformat(parts[1].strip()).date()
                        return {"from": f.isoformat(), "to": t.isoformat()}
                    except Exception:
                        pass
                # '1_years' legacy support
                if tr.endswith("_years"):
                    try:
                        years = int(tr.split("_")[0])
                        logger.warning("time_range value/unit cu: %s", tr)
                        r = time_expressions.last_n_range(years, "year", gio_vn.hom_nay())
                        if r:
                            return {"from": r[0].isoformat(), "to": r[1].isoformat()}
                    except Exception:
                        pass
                # single ISO date -> treat as from=<date> to=<date>
                try:
                    d = datetime.fromisoformat(tr.strip()).date()
                    return {"from": d.isoformat(), "to": d.isoformat()}
                except Exception:
                    pass
        except Exception:
            logger.exception("Failed to convert time_range: %s", tr)
        return None
