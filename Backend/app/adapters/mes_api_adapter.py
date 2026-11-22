import os
import json
import re
import httpx
from app.ai import khung_tra_loi as ktl

from . import auth_plan, data_notes, mes_cau_hinh, mes_gateway, mes_token, phan_trang
from .errors import MES_MISSING_ACCESS_TOKEN, MesAuthError, MesChuaCoApi, la_loi_token
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner import chi_so
import asyncio
import time
from typing import Dict, Any, List
import logging

logger = logging.getLogger(__name__)

# PR-SCOPE: frame scope carried by the planner, same carrier order as wh_service
# (filters, then params, then the plan itself).
def _scope_from_plan(plan: Any) -> Dict[str, Any]:
    """_scope dict from a plan, or {} when the frame carries no scope."""
    if not isinstance(plan, dict):
        return {}
    for src in (plan.get("filters"), plan.get("params") if isinstance(plan.get("params"), dict) else {}, plan):
        if isinstance(src, dict) and isinstance(src.get("_scope"), dict):
            return src["_scope"]
    return {}



def _ky_value_unit(tr) -> "tuple | None":
    """time_range dang cu {value, unit} / 'N_years' -> (from, to) ISO, hoac None.

    B64-1: truoc day tinh thang = 30 ngay, nam = 365 ngay, ngay/tuan lech 1 ngay so voi bo doc
    trung tam -> cung mot cau, ky gui MES khac ky Sun bao. Gio tinh qua time_expressions.last_n_range
    (thang lich, gio VN). Unit / value la -> None, khong doan.
    """
    from app.planner import time_expressions
    if isinstance(tr, dict):
        val, unit = tr.get("value"), tr.get("unit")
    elif isinstance(tr, str) and tr.endswith("_years"):
        try:
            val, unit = int(tr.split("_")[0]), "year"
        except ValueError:
            return None
    else:
        return None
    if not isinstance(val, int) or isinstance(val, bool):
        return None
    logger.warning("time_range value/unit cu: %s", tr)
    r = time_expressions.last_n_range(val, unit, gio_vn.hom_nay())
    return (r[0].isoformat(), r[1].isoformat()) if r else None


# Ma MES tu choi token (601 = unauthorized_invalid_token). Giong oee/wh/supply_service.
AUTH_STATUSES = (401, 403, 601)

# B09d1: template loi THANH PHAM duoc doc kho (facts_daily_defect) khi khoang ngay nam tron trong thang lich da dong.
# Chi template provides KHONG co defect_percent: ty le loi can san luong lam mau so — buoc san luong van goi MES, kho
# + API trong mot ty le la ghep hai nguon (tu ke hoach B09d1). Vi vay quality.defect_rate.line / .month.line / .model /
# quality.defect.symptom.pareto stay OUTSIDE: they only count defects (E138-C0 V2: they no longer claim
# defect_percent); the rate needs production output joined in through the computed path.
# quality.process_defect.symptom is a computed template whose step is quality.process_defect.raw ->
# only the raw template needs to be in the list.
DW_DEFECT_TEMPLATES = frozenset({"quality.process_defect.raw", "quality.defect.symptom.line"})


def _is_defect_plan(plan: Dict[str, Any]) -> bool:
    """True for process-defect questions (DW templates or the MES endpoint)."""
    if str(plan.get("template_id") or "") in DW_DEFECT_TEMPLATES:
        return True
    endpoint = str(plan.get("endpoint") or "")
    return "/process-defect/search" in endpoint or "/processDefect/search" in endpoint


# E942: production-result templates (one row per scan, B08d fixture).
PRODUCTION_RESULT_TEMPLATES = frozenset({"prod.result.actual.daily", "prod.result.actual.daily_shift"})


def _is_production_plan(plan: Dict[str, Any]) -> bool:
    """True for production-result questions (san_luong)."""
    if str(plan.get("template_id") or "") in PRODUCTION_RESULT_TEMPLATES:
        return True
    endpoint = str(plan.get("endpoint") or "")
    return "/production-result/details/search" in endpoint


def _is_station_scope(scope: Any) -> bool:
    """True when the resolved scope names stations, not only machines.
    station_codes alone cannot tell them apart: a machine scope also
    carries its parent station's code."""
    if not isinstance(scope, dict) or scope.get("kind") != "scope":
        return False
    return any(isinstance(n, dict) and n.get("node_type") == "work_station"
               for n in scope.get("nodes") or [])


def _is_machine_scope(scope: Any) -> bool:
    """True when the resolved scope names machines only (E959)."""
    if not isinstance(scope, dict) or scope.get("kind") != "scope":
        return False
    nodes = [n for n in scope.get("nodes") or [] if isinstance(n, dict)]
    return bool(nodes) and all(n.get("node_type") == "equipment_id" for n in nodes)


def _station_names(scope: Dict[str, Any]) -> set:
    """Station names/codes of a scope, upper-cased for row matching.
    Production-result API rows carry only the station NAME (B08d
    fixture field 'workstation'), so the join is by name (plus code,
    when a row carries one). A machine scope joins on its parent
    station (E959), carried in parent_station_nodes."""
    names = set()
    parents = scope.get("parent_station_nodes")
    nodes = parents if isinstance(parents, list) and parents else scope.get("nodes") or []
    for n in nodes:
        if not isinstance(n, dict) or n.get("node_type") != "work_station":
            continue
        for v in (n.get("name"), n.get("code")):
            if isinstance(v, str) and v.strip():
                names.add(v.strip().upper())
    return names
# Chieu nhom ma ban ghi kho dung duoc (co cot / suy tu ngay). Chieu khac (ca, cong doan, ...) kho khong co cot -> API.
DW_DEFECT_DIMS = frozenset({"line", "symptom", "model", "date", "month", "year", "quarter", "week"})
# Tham so thu hep pham vi gui MES (line/xuong/to/cong doan/model). SQL kho chi loc nha may + ngay -> co mot trong so
# nay (tu cau hoi hay MES_FACTORY_DEFAULT_PARAMS) thi so kho rong hon so API -> API.
DW_DEFECT_SCOPE_PARAMS = ("linePks", "plantPks", "teamPks", "groupPks", "partPks", "processPks", "modelId")
# B57: truong so luong loi khi plan khong co measure.field (thu tu nhu measure cua template loi)
DEFECT_QTY_FIELDS = ("processDefect.defectQty", "defectQty", "defect_qty", "qty", "quantity")

# B09d2: lenh SX doc kho (facts_daily_po) khi khoang ngay ke hoach nam tron trong thang lich da dong. Chi template
# thong ke ma ban ghi gop (ngay x line x model) du de tinh: so lenh (cong po_count), ke hoach / thuc te / loi, % dat
# (metrics_computer tinh tu tong). Template nhom theo trang thai / cong doan / ca o NGOAI: bang gop khong co cot do.
DW_PO_TEMPLATES = frozenset({"prod.stat.line", "prod.stat.line.model", "prod.stat.model", "prod.stat.month.line",
                             "prod.achievement.line", "prod.achievement.month", "prod.achievement.month.line"})
# Chieu nhom ma ban ghi kho dung duoc: line_code, model_code, thang suy tu plan_date
DW_PO_DIMS = frozenset({"line", "model", "month"})
# Tham so thu hep pham vi / loc gui MES. SQL kho chi loc nha may + ngay (moi trang thai, moi cong doan) -> co mot
# trong so nay thi so kho rong hon so API -> API.
DW_PO_SCOPE_PARAMS = ("linePks", "plantPks", "teamPks", "groupPks", "processPks", "modelId", "prodStatus",
                      "processType")
# Khoa ke hoach do nguoi hoi quyet (sap xep / chi so / cot / loc). Khong gom `aggregates` cua template: prod.stat.*
# luon khai bao avgTactTime trong do, neu quet ca no thi khong cau nao doc kho.
DW_PO_USER_KEYS = ("order_by", "metrics", "columns", "select", "sort", "sort_by", "having", "filters")


def _dw_param_set(v: Any) -> bool:
    """Tham so pham vi co hieu luc khong — DUNG dieu kien _apply_fixed_and_mapped dung de gui sang MES (None / chuoi
    rong = khong gui; con lai, ke ca 0 / False / [] / {}, deu gui). Lech dieu kien thi kho rong hon API."""
    return not (v is None or (isinstance(v, str) and not v.strip()))


def _dw_scoped(effective_filters: Dict[str, Any], names: Any) -> List[str]:
    return [k for k in names if _dw_param_set(effective_filters.get(k))]


# Chu "tact" / "takt" (ontology takt_time) / tieng Han. Ranh chu cai hai ben de "contact" / "CONTACT" khong khop;
# dau gach duoi va so khong tinh la chu cai nen "takt_time" van khop. camelCase (avgTactTime) tach truoc khi so.
_DW_TACT_RE = re.compile(r"(?<![^\W\d_])ta[ck]ts?(?![^\W\d_])|택트", re.IGNORECASE)
_DW_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _dw_text_has_tact(s: str) -> bool:
    return bool(_DW_TACT_RE.search(_DW_CAMEL_RE.sub(" ", s)))


def _dw_plan_needs_tact(execution_plan: Dict[str, Any]) -> bool:
    """Cau hoi ve tact: bang gop kho khong co tact (avgTactTime None) -> top-N / bang tact tren so kho la vo nghia ->
    phai di API. Planner that (duong schema LLM, semantic "line nao tact cao nhat") KHONG dat order_by / metrics cho
    cau tact, nen tin hieu chac chan duy nhat la cau goc `raw_query` (B09d2 tester vong 2) — quet ca no."""
    for k in DW_PO_USER_KEYS + ("raw_query",):
        v = execution_plan.get(k)
        if v in (None, "", [], {}):
            continue
        if isinstance(v, str):
            s = v
        else:
            try:
                s = json.dumps(v, default=str, ensure_ascii=False)
            except (TypeError, ValueError):
                s = str(v)
        if _dw_text_has_tact(s):
            return True
    return False


def _dw_months_missing(d_from: Any, d_to: Any, dates: Any) -> List[str]:
    """Thang trong [d_from, d_to] ma kho khong co dong nao (vd DJVN kho chi co tu 2026-05-07; TMS thieu 2025-01,
    2025-12 — do sun_core 05/10). Kho tra phan co ma khong bao thieu -> so thieu; nguoi goi phai ve API."""
    from . import dw_reader

    have = {str(d or "")[:7] for d in dates}
    return [m for m in dw_reader.months_between(d_from, d_to) if m not in have]


async def _dw_day_covered(code: Any, d_to: Any, table: str) -> bool:
    """True when the warehouse day marker for `table` reaches the last asked day d_to.

    The month check already passed, so this is only the day check inside a closed month:
    a warehouse whose rows stop mid-month must not answer the whole month. An unreadable
    marker (error or None) is unknown coverage -> False, so the caller falls back to the
    full-range MES API; the warehouse and the API are never mixed in one answer.
    """
    from . import dw_reader
    try:
        marker = await dw_reader.warehouse_day_marker(code, table)
    except auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
        raise
    except Exception:  # noqa: BLE001 -- any marker failure is "unknown coverage" -> API, never a crash
        return False
    return marker is not None and marker >= d_to


def _raise_if_auth(resp, url: str) -> None:
    """B10f: 401/403/601 -> MesAuthError de app tra no_permission (token nguoi hoi) / mes_unauthorized.

    Truoc day 601 (>= 500) bi doi thanh ConnectError -> nguoi dung thay "khong ket noi duoc MES", con 401/403 thanh
    RuntimeError -> loi 500 chung chung. Tu B10f duong schema goi MES bang token nguoi hoi nen ca nay gap thuong."""
    if resp.status_code in AUTH_STATUSES:
        # B93d: MOT cach dung loi quyen (mes_gateway.loi_quyen): khong mang than / query vao thong diep
        goc = mes_gateway._bo_query(url)
        raise mes_gateway.loi_quyen(resp, goc.rsplit("/api/rest/v1", 1)[-1] or goc)


def _raise_http(resp, url: str, method: str = "GET") -> None:
    """B93b: MES tra ma khong phai 200 va khong phai quyen (404/5xx/599...) -> loi chung mes_gateway.loi_http (cung
    duong B93: app.py tra cau "MES chua tra duoc du lieu (loi N)" HTTP 200). Truoc day RuntimeError (-> HTTP 500), 5xx
    thanh ConnectError (-> cau "khong ket noi duoc", sai: MES co tra loi), 404 nuot thanh [] (-> "khong co du lieu",
    sai). MES 200 rong van la khong co du lieu nhu cu."""
    raise mes_gateway.loi_http(resp.status_code, url, method, "MES tra ma %d" % resp.status_code)


def _la_report(url: Any) -> bool:
    """BAI 55: URL la dia chi mac dinh `/report` (MES khong co endpoint nay)."""
    return mes_gateway._bo_query(url).rstrip("/").endswith("/report")


def _chua_co_api(execution_plan: Dict[str, Any]) -> MesChuaCoApi:
    """BAI 55: MOT cach dung loi "chua co API MES cho ke hoach nay" (khong goi MES); log chi entity / metrics.
    B105: the mismatch kind travels with the error: prefer the plan's mismatch
    (recorded by QueryBuilder, the layer that knows the reason); a plan that never
    went through QueryBuilder and has no template gets a fresh diagnosis, otherwise
    the reason stays unknown and the caller uses the generic sentence."""
    plan = execution_plan or {}
    logger.warning("Chua co API MES cho ke hoach nay (entity=%s, metrics=%s, action=%s) -> khong goi MES",
                   plan.get("entity"), plan.get("metrics"), plan.get("action"))
    kinds = plan.get("mismatch")
    if not kinds and not plan.get("template_id") and plan.get("entity"):
        try:
            from app.planner.query_builder import QueryBuilder
            _act = plan.get("action")
            _actions = [_act] + (["statistic"] if str(_act).lower() == "query" else [])
            kinds = QueryBuilder().diagnose(plan.get("entity"), _actions, plan.get("group_by"), plan.get("metrics"))
        except Exception:
            kinds = []
    return MesChuaCoApi(plan.get("entity"), plan.get("metrics"), mismatch=kinds,
                        dimensions=plan.get("group_by"), action=plan.get("action"))


def _hang_tu_than(than: Any, url: Any, method: str) -> List[Dict[str, Any]]:
    """BAI 55: MOT luat lay dong tu than MES 200, dung chung _execute_api + lam giau PO (truoc day hai ban chep tay:
    _execute_api 4 cho `return []`, lam giau PO bo qua moi dang la -> du lieu khong doc duoc thanh "khong co du lieu").
    [..] / {data: [..]} / {[data:] {content|rows: [..]}} -> dong (cung doi tuong list, lam giau sua tai cho);
    null / vo trang (phan_trang.la_vo_trang, cung luat B72) -> rong; dang khac -> B93c (loi_khong_doc_duoc)."""
    if isinstance(than, list):
        return than
    if isinstance(than, dict) and "data" in than:
        than = than.get("data")
        if isinstance(than, list):
            return than
    if isinstance(than, dict):
        for k in ("content", "rows"):
            if isinstance(than.get(k), list):
                return than[k]
        if phan_trang.la_vo_trang(than):
            return []
    if than is None:
        return []
    logger.warning("MES tra than sai dang (%s) | %s", type(than).__name__, mes_gateway.log_an_toan(url))
    raise mes_gateway.loi_khong_doc_duoc(url, method or "GET")


def defect_recs_from_station_rows(rows):
    """Flat defect recs from defects_by_station rows (fact_defect).

    Same flat shape _defect_from_dw builds from defect_range, plus the
    workstation / process code, so the planner groups by line / date as
    with API rows and can show the per-station detail. fact_defect has
    no symptom / model, so those stay empty: a station question grouped
    by symptom falls back to the API path instead (see _defect_from_dw).
    """
    recs = []
    for r in rows or []:
        d = r.get("date")
        recs.append({
            "defectDate": d.isoformat() if hasattr(d, "isoformat") else str(d or ""),
            "lineCode": str(r.get("line_code") or ""),
            "modelCode": "",
            "symptom": "",
            "defectQty": r.get("qty") or 0.0,
            "workstationCode": str(r.get("workstation_code") or ""),
            "processCode": str(r.get("process_code") or ""),
            "processDefect": {"defectSymptomDetail": {"code": "", "name": ""}},
        })
    return recs


def lift_defect_workstation(rows):
    """Lift the station code of MES process-defect rows to the top level.

    The API returns it nested (processDefect.workStation.code); the row
    filter and the planner scope filter only read top-level keys. Rows
    without a workstation stay without one, so the caller can tell the
    API carries no station dimension and must not filter blindly.
    Mutates the row dicts in place, like _enrich_defect_with_line_info.
    """
    for row in rows or []:
        if not isinstance(row, dict) or row.get("workstationCode"):
            continue
        ws = (row.get("processDefect") or {}).get("workStation") or {}
        code = ws.get("code") if isinstance(ws, dict) else None
        if code:
            row["workstationCode"] = str(code)
    return rows


class ApiDataAdapter:
    """
    Adapter that calls a test MES HTTP API to fetch report data.

    Expects env var `MES_TEST_URL` to point to an endpoint that accepts
    POST requests with the execution plan and returns JSON list of rows.

    This keeps CSV files untouched and exercises the API-first flow.
    """

    def __init__(self, base_url: str | None = None):
        # Use external API config if available (prefer explicit base + prefix)
        # BAI 54 v7: URL goc doc o MOT noi (mes_cau_hinh) chung voi chot mang auth_plan
        if base_url:
            self.base_url = base_url
        else:
            self.base_url = mes_cau_hinh.url_bao_cao(os.environ)

        # timeout (seconds)
        try:
            self.timeout = int(os.getenv("EXTERNAL_API_TIMEOUT", "60"))
        except Exception:
            self.timeout = 60

        # TLS verification (default true). Set EXTERNAL_API_VERIFY_TLS=false for test.
        v = str(os.getenv("EXTERNAL_API_VERIFY_TLS", "true")).strip().lower()
        self.verify_tls = not (v in ("0", "false", "no", "off"))

        # optional bearer token. BAI 53: qua mes_token.dich_vu_token nhu oee / wh / supply (lam sach / ghi loi cau hinh)
        self.bearer = mes_token.dich_vu_token("api", os.getenv("EXTERNAL_API_TOKEN") or os.getenv("MES_API_TOKEN") or "")
        # optional feature code header
        # NOTE: do NOT set a default here. If MES requires a feature code,
        # it must be explicitly provided via EXTERNAL_API_FEATURE_CODE.
        self.feature_code = os.getenv("EXTERNAL_API_FEATURE_CODE")

        # Optional per-factory routing map.
        # Preferred: a single JSON mapping to avoid hardcoding per-factory env var names.
        #   MES_FACTORY_BASE_URLS={"FAC01":"http://10.0.0.1:9082","DJVN1":"http://10.0.0.1:9083"}
        # Backward-compatible: per-factory env vars.
        #   MES_FACTORY_BASE_URL_FAC01=http://10.0.0.1:9082
        # BAI 54 v7: tach o mes_cau_hinh (go dau nhay .env, ROUTES, bien rieng de len) - chung voi chot mang
        self._factory_base_urls: Dict[str, str] = mes_cau_hinh.ban_do_url_nha_may(os.environ)

        # Optional per-factory default query params (org hierarchy, line/process lists, etc.)
        # Example:
        #   MES_FACTORY_DEFAULT_PARAMS={"FAC01":{"factoryPks":"FAC01-6","plantPks":"FAC01-1","linePks":"FAC01-1,FAC01-2"}}
        self._factory_default_params: Dict[str, Dict[str, Any]] = {}
        raw_defaults = os.getenv("MES_FACTORY_DEFAULT_PARAMS") or os.getenv("MES_FACTORY_QUERY_DEFAULTS")
        if raw_defaults and isinstance(raw_defaults, str):
            candidate = raw_defaults.strip()
            if (candidate.startswith('"') and candidate.endswith('"')) or (candidate.startswith("'") and candidate.endswith("'")):
                candidate = candidate[1:-1].strip()
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    for code, params in parsed.items():
                        if not isinstance(code, str) or not isinstance(params, dict):
                            continue
                        c = code.strip().upper()
                        if not c:
                            continue
                        self._factory_default_params[c] = params
            except Exception:
                # ignore invalid JSON
                pass

    def _resolve_base_url(self, execution_plan: Dict[str, Any]) -> str | None:
        logger = logging.getLogger(__name__)
        filters = execution_plan.get("filters", {}) or {}
        if isinstance(filters, list):
            filters = next((x for x in filters if isinstance(x, dict)), {})
        elif not isinstance(filters, dict):
            filters = {}

        params = execution_plan.get("params", {}) or {}
        if isinstance(params, list):
            params = next((x for x in params if isinstance(x, dict)), {})
        elif not isinstance(params, dict):
            params = {}
        fc = filters.get("factoryCode") or params.get("factoryCode") or execution_plan.get("factoryCode")
        if isinstance(fc, str) and fc.strip():
            fc_upper = fc.strip().upper()
            base = self._factory_base_urls.get(fc_upper)
            if base:
                logger.info("[MES] Resolved base URL for factory %s: %s", fc_upper, mes_gateway.log_an_toan(base))
                return base
            else:
                logger.warning("[MES] No base URL configured for factory %s, available: %s", fc_upper,
                               sorted(self._factory_base_urls))
        else:
            # B10g: khong co ma nha may -> hoi lai; lui ve EXTERNAL_API_BASE_URL = tra du lieu MES TEST am tham.
            # Ma co nhung chua cau hinh base van lui nhu cu (viec B10e).
            from .errors import ThieuNhaMay
            raise ThieuNhaMay("mes_api_adapter._resolve_base_url")
        # fallback to global base
        fallback = os.getenv("EXTERNAL_API_BASE_URL")
        logger.info("[MES] Using fallback base URL: %s (factoryCode=%s)", mes_gateway.log_an_toan(fallback), fc)
        return fallback

    def _resolve_factory_defaults(self, execution_plan: Dict[str, Any]) -> Dict[str, Any]:
        filters = execution_plan.get("filters", {}) or {}
        if isinstance(filters, list):
            filters = next((x for x in filters if isinstance(x, dict)), {})
        elif not isinstance(filters, dict):
            filters = {}

        params = execution_plan.get("params", {}) or {}
        if isinstance(params, list):
            params = next((x for x in params if isinstance(x, dict)), {})
        elif not isinstance(params, dict):
            params = {}
        fc = filters.get("factoryCode") or params.get("factoryCode") or execution_plan.get("factoryCode")
        if isinstance(fc, str) and fc.strip():
            return dict(self._factory_default_params.get(fc.strip().upper()) or {})
        return {}

    @staticmethod
    def _to_query_value(v: Any) -> Any:
        if v is None:
            return None
        # list -> comma separated
        if isinstance(v, (list, tuple)):
            parts = []
            for x in v:
                if x is None:
                    continue
                s = str(x).strip()
                if s:
                    parts.append(s)
            return ",".join(parts)
        return str(v) if isinstance(v, (str, int, float, bool)) else str(v)

    async def _fetch_remaining_pages(self, data, method, url, params, payload, headers, retries):
        """Follow Spring-style pagination (data.content + totalPages).

        The MES page size caps a template's result; anything beyond page 0 was
        being dropped silently, so aggregates over large ranges were wrong.
        Bounded by MES_MAX_PAGES so a huge range cannot hammer the MES.
        """
        if not isinstance(data, dict):
            return data
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        if not isinstance(inner, dict) or not isinstance(inner.get("content"), list):
            return data
        total_pages = inner.get("totalPages") or 1
        try:
            total_pages = int(total_pages)
        except Exception:
            return data
        if total_pages <= 1:
            return data

        max_pages = int(os.getenv("MES_MAX_PAGES", "40"))
        last = min(total_pages, max_pages)
        if total_pages > max_pages:
            logger.warning("MES pagination capped at %d of %d pages for %s", max_pages, total_pages, mes_gateway.log_an_toan(url))
            data_notes.mark_truncated(url, max_pages, total_pages)

        content = list(inner["content"])
        for page in range(1, last):
            p = dict(params or {})
            for key in ("page", "pageNumber"):
                if key in p:
                    p[key] = page
            if "page" not in p and "pageNumber" not in p:
                p["page"] = page
            resp = await mes_gateway.request(
                method, url, params=p, json_body=payload, headers=headers,
                timeout=self.timeout, verify=self.verify_tls, retries=retries,
            )
            if resp.status_code != 200:
                # B10f: truoc day ngat im lang -> bang thieu cac trang sau ma khong ai biet.
                # Token bi tu choi giua chung -> loi quyen; ma khac -> giu cac trang da doc nhung danh dau bi cat.
                _raise_if_auth(resp, url)
                logger.warning("MES pagination stopped at page %d of %d (status %s) for %s",
                               page, total_pages, resp.status_code, mes_gateway.log_an_toan(url))
                data_notes.mark_truncated(url, page, total_pages, data_notes.REASON_ERROR)
                break
            try:
                d2 = resp.json()
                inner2 = d2.get("data") if isinstance(d2.get("data"), dict) else d2
            except Exception as e:  # noqa: BLE001
                # B10f vong 3: trang sau 200 nhung than la HTML / khong phai JSON object. Truoc day loi nay noi len
                # except cua execute -> mat CA trang 1 thanh [] im lang. Giu cac trang da doc, noi ro bi cat.
                logger.warning("MES pagination: trang %d of %d khong doc duoc (%s) for %s",
                               page, total_pages, type(e).__name__, mes_gateway.log_an_toan(url))
                data_notes.mark_truncated(url, page, total_pages, data_notes.REASON_UNREADABLE)
                break
            rows2 = inner2.get("content") if isinstance(inner2, dict) else None
            if not rows2:
                break
            content.extend(rows2)

        inner["content"] = content
        logger.info("MES pagination: %d rows over %d page(s) for %s", len(content), last, mes_gateway.log_an_toan(url))
        return data

    async def execute(self, execution_plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        # Composite OEE / loss-time views are served by a dedicated service
        # (joins calendar + loss + PO + defect with approved formulas).
        if str(execution_plan.get("adapter") or "").lower() == "oee":
            from .oee_service import get_oee_service
            return await get_oee_service().execute(execution_plan)
        # Warehouse / quality / maintenance documents (plan-vs-actual model).
        if str(execution_plan.get("adapter") or "").lower() == "wh":
            from .wh_service import get_wh_service
            return await get_wh_service().execute(execution_plan)
        # Can doi vat tu: nhu cau x BOM phang vs ton kho/line/NCC.
        if str(execution_plan.get("adapter") or "").lower() == "supply":
            from .supply_service import get_supply_service
            return await get_supply_service().execute(execution_plan)
        # Lich SX (gantt), hang ve / lich bao tri (timeline), bien ban kiem tra (file).
        if str(execution_plan.get("adapter") or "").lower() == "views":
            from .views_service import get_views_service
            return await get_views_service().execute(execution_plan)
        # B11b2: hoi sau (vi sao loi / dung tang) chi co tren kho sun_core, khong co API MES tuong ung
        if str(execution_plan.get("adapter") or "").lower() == "hoi_sau":
            from .hoi_sau_service import chay as _hoi_sau
            return await _hoi_sau(execution_plan)
        # B10s2b1: tra kho (LLM viet SQL) chi tren kho sun_core; cong nha may / production / kho / token trong service
        if str(execution_plan.get("adapter") or "").lower() == "tra_kho":
            from .tra_kho_service import chay as _tra_kho
            return await _tra_kho(execution_plan)
        # E46/E47/E50 (M2, V2): a named station / machine in a defect
        # question is resolved once here through the shared KG resolver.
        # Clarify (near name / several matches / not in the catalogue)
        # ends the question with the suggestion instead of a
        # whole-factory total; a scope is stashed for _defect_from_dw
        # and the API row filter below.
        if _is_defect_plan(execution_plan):
            from . import station_scope as _ss
            _scope = await _ss.resolve_for_plan(execution_plan)
            if isinstance(_scope, dict) and _scope.get("kind") == "clarify":
                _ss.note_clarify(_scope)
                # BAI 55: chi _hang_tu_than moi duoc tra [] (luat lay dong
                # tu than MES); None o day la tra loi trong, khong phai
                # "khong co du lieu".
                return _hang_tu_than(None, "", "GET")
            # E959: a named machine with no parent station has no station
            # defect figure (fact_defect carries no machine column), so
            # the question ends here instead of a whole-line total.
            if _is_machine_scope(_scope) and not _ss.has_parent_station(_scope):
                _ss.note_machine_no_parent(_scope)
                return _hang_tu_than(None, "", "GET")
            if isinstance(_scope, dict):
                execution_plan["_kg_station_scope"] = _scope
        # E942: a named station / machine in a production question is
        # resolved once here through the same shared KG resolver.
        # Clarify ends the question with the suggestion (0 MES data
        # calls); a station scope is stashed for the API row filter
        # below. E959: a machine scope is stashed too, so the rows are
        # filtered to its parent station (E942-A1) instead of the whole
        # line; a machine with no parent station ends here with the
        # no-parent note instead of a whole-line total.
        if _is_production_plan(execution_plan):
            from . import station_scope as _ss
            _scope = await _ss.resolve_for_plan(execution_plan)
            if isinstance(_scope, dict) and _scope.get("kind") == "clarify":
                _ss.note_clarify(_scope)
                return _hang_tu_than(None, "", "GET")
            if _is_machine_scope(_scope) and not _ss.has_parent_station(_scope):
                _ss.note_machine_no_parent(_scope)
                return _hang_tu_than(None, "", "GET")
            if _is_station_scope(_scope) or _is_machine_scope(_scope):
                execution_plan["_kg_station_scope"] = _scope
        rows = await self._execute_api(execution_plan)
        # B57: moc o day (khong trong _defect_from_dw) de phu ca duong kho lan duong API cua loi thanh pham
        await self._undeclared_defect_note(execution_plan, rows)
        # E759: a defect plan whose open period was really cut notes the scope.
        self._note_defect_record_date(execution_plan)
        # PR-SCOPE: san_luong / loi rows carry no shift field (raw MES rows
        # and the warehouse defect groups have none), so a shift scope cannot
        # filter them -> note, never the whole-period figure as a shift figure.
        # (oee / dung_may are routed to OeeService, which handles ca itself.)
        if _scope_from_plan(execution_plan).get("ca") is not None:
            data_notes.ghi_cau("scope_ca_chua_loc", dau=True)
        return rows

    async def _execute_api(self, execution_plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        logger = logging.getLogger(__name__)
        headers = {"Accept": "application/json"}

        # B111 (luat B1): luot hoi chi chay bang token MES cua nguoi hoi; khong token -> CanDangNhapMes o auth_plan
        # (khong con "service mode" trong luot hoi). Token dich vu (self.bearer) chi dung trong auth_plan.dich_vu (job).
        # B62y SUA: MOT luat token nguoi hoi nhu 15 cua con lai (auth_plan.token_nguoi_hoi). Truoc day cua nay tu doc
        # `mes_token or token`: {"mes_token": 0} xuong token dich vu, {"mes_token": "\u3000", "token": TB} bo TB.
        # Gui token ma hong -> TokenHong o day, khong bao gio xuong token dich vu (B62).
        # BAI 54 v4: header dung o MOT ham (auth_plan.authorization, nguon = khai bao nguoi hoi; plan khong con la nguon).
        # "Bearer " = job dich_vu ma khong co token dich vu -> fail fast duoi day (luot hoi khong token da dung o tren).
        headers["Authorization"] = auth_plan.authorization(self.bearer)
        # If no token is available, fail fast so callers don't mistake it for "no data".
        # BAI 54 v5: so / xoa "Bearer " rong o auth_plan.bo_header_rong (ten header MES chi o auth_plan).
        if auth_plan.bo_header_rong(headers):
            # CT3: ma lay tu errors.py (MOT cho khai; errors.MA_MES_CHI_JOB_DICH_VU ghi day la noi phat duy nhat)
            raise RuntimeError(
                f"{MES_MISSING_ACCESS_TOKEN}: job dich_vu khong co token dich vu (EXTERNAL_API_TOKEN / MES_API_TOKEN)"
            )

        # Feature code can be provided either via env (EXTERNAL_API_FEATURE_CODE)
        # or per-request (filters.featureCode) to support multiple MES permissions.
        filters = execution_plan.get("filters", {}) or {}
        if isinstance(filters, list):
            filters = next((x for x in filters if isinstance(x, dict)), {})
        elif not isinstance(filters, dict):
            filters = {}

        params_in = execution_plan.get("params", {}) or {}
        if isinstance(params_in, list):
            params_in = next((x for x in params_in if isinstance(x, dict)), {})
        elif not isinstance(params_in, dict):
            params_in = {}
        feature_code = (
            filters.get("featureCode")
            or filters.get("feature_code")
            or params_in.get("featureCode")
            or params_in.get("feature_code")
            or execution_plan.get("featureCode")
            or execution_plan.get("feature_code")
            or self.feature_code
        )
        if isinstance(feature_code, str) and feature_code.strip():
            feature_code = feature_code.strip()
        else:
            feature_code = None

        # Some MES gateways require a feature code for authorization.
        # Send a few common header variants to avoid vendor-specific mismatch.
        if feature_code:
            headers.setdefault("Feature-Code", feature_code)
            headers.setdefault("FeatureCode", feature_code)
            headers.setdefault("X-Feature-Code", feature_code)
        retries = int(os.getenv("EXTERNAL_API_RETRIES", "3"))
        # Config-driven routing: prefer explicit method/endpoint from template.
        action = execution_plan.get("action")
        method = (execution_plan.get("method") or "").upper()
        endpoint = execution_plan.get("endpoint")

        def _build_endpoint_url(ep: str) -> str:
            env_base = self._resolve_base_url(execution_plan)
            env_prefix = os.getenv("EXTERNAL_API_PREFIX", "")
            if env_base:
                prefix = env_prefix.rstrip("/")
                return f"{env_base.rstrip('/')}{prefix}{str(ep).strip()}"
            return self.base_url.replace("/report", str(ep).strip())

        def _build_effective_filters() -> Dict[str, Any]:
            effective: Dict[str, Any] = {}
            for k, v in (self._resolve_factory_defaults(execution_plan) or {}).items():
                if v is None:
                    continue
                effective[str(k)] = v
            filters_local = execution_plan.get("filters", {}) or {}
            if isinstance(filters_local, dict):
                for k, v in filters_local.items():
                    effective[str(k)] = v

            # Routing key ("TMS", "FAC01_PROD"...) chọn endpoint; MES chỉ hiểu mã
            # gốc FAC01/DJVN1 nên đổi lại trước khi gửi đi.
            if effective.get("factoryCode"):
                from app.planner.factory_registry import api_code
                effective["factoryCode"] = api_code(effective["factoryCode"])

            # B53b3: template productionOrder khai params `factoryPk` (so it) con env/semantic chi co
            # `factoryPks` -> truoc day khong lenh nao gui pk. Chep sang giong views_service/oee_service;
            # gia tri factoryPk da co (nguoi goi dat rieng) thi giu nguyen. Da so T8/2026 TMS+DJVN: tap dong
            # co/khong pk trung khop.
            fpks = effective.get("factoryPks")
            has_fpks = fpks is not None and not (isinstance(fpks, str) and not fpks.strip())
            fpk = effective.get("factoryPk")
            if has_fpks and (fpk is None or (isinstance(fpk, str) and not fpk.strip())):
                effective["factoryPk"] = fpks

            # Convert time_range {value, unit} to from/to dates if not already present
            tr = effective.get("time_range")
            if tr and isinstance(tr, dict) and "from" not in effective:
                ky = _ky_value_unit(tr)
                if ky:
                    effective["from"], effective["to"] = ky

            return effective

        def _apply_fixed_and_mapped(target: Dict[str, Any], effective_filters: Dict[str, Any]):
            fixed = execution_plan.get("fixed_params") or {}
            if isinstance(fixed, dict):
                for k, v in fixed.items():
                    if v is None:
                        continue
                    target[str(k)] = v

            qmap = execution_plan.get("query_params")
            if isinstance(qmap, dict) and qmap:
                for filter_key, qp in qmap.items():
                    if not qp:
                        continue
                    if filter_key not in effective_filters:
                        continue
                    v = effective_filters.get(filter_key)
                    if v is None or (isinstance(v, str) and not v.strip()):
                        continue
                    target[str(qp)] = v
            else:
                for name in execution_plan.get("params") or []:
                    if name in (None, ""):
                        continue
                    if name not in effective_filters:
                        continue
                    v = effective_filters.get(name)
                    if v is None or (isinstance(v, str) and not v.strip()):
                        continue
                    target[str(name)] = v

            if effective_filters.get("from") is not None:
                target["from"] = str(effective_filters.get("from"))
            if effective_filters.get("to") is not None:
                target["to"] = str(effective_filters.get("to"))

            target.pop("factoryCode", None)

        # Template-driven endpoint call (GET/POST)
        if endpoint and method in ("GET", "POST"):
            url = _build_endpoint_url(str(endpoint))
            effective_filters = _build_effective_filters()

            # B09d1: loi thanh pham thang lich da dong -> kho, 0 luot MES lay du lieu, khong enrich
            dw_rows = await self._defect_from_dw(execution_plan, effective_filters)
            if dw_rows is not None:
                return dw_rows
            # B09d2: lenh SX thang lich da dong -> kho, cung luat
            dw_rows = await self._po_from_dw(execution_plan, effective_filters)
            if dw_rows is not None:
                return dw_rows

            # Build params/body from fixed_params + query_params mapping
            payload: Dict[str, Any] = {}
            params: Dict[str, Any] = {}
            _apply_fixed_and_mapped(payload, effective_filters)

            # For GET we must send query params; for POST default to JSON body.
            if method == "GET":
                for k, v in payload.items():
                    params[str(k)] = self._to_query_value(v)
                if feature_code:
                    params.setdefault("featureCode", feature_code)
            else:
                # Many gateways accept ONLY query params for paging/filtering.
                # Send both: query params (serialized) + JSON body (raw).
                for k, v in payload.items():
                    params[str(k)] = self._to_query_value(v)
                if feature_code:
                    payload.setdefault("featureCode", feature_code)
                    params.setdefault("featureCode", feature_code)

            safe_headers = auth_plan.che_header(headers)
            # B93d: URL / tham so / payload chi qua log_an_toan (bo query, chi ten khoa), header chi ten
            logger.debug("MES %s %s headers=%s payload=%s", method, mes_gateway.log_an_toan(url, params=params),
                         sorted(safe_headers), mes_gateway.log_an_toan(params=payload) if method == "POST" else None)
            if _la_report(url):
                # BAI 55: template tro ve dia chi mac dinh /report (MES khong co) -> cung luat nhanh khong endpoint
                raise _chua_co_api(execution_plan)
            # All MES traffic goes through the shared gateway: concurrency cap,
            # single-flight, and a Redis response cache (long TTL for closed months).
            # BAI 55: moi loi (truyen tai, loi khong luong truoc) NOI ra — tra [] = "khong co du lieu" la noi doi.
            try:
                r = await mes_gateway.request(
                    method,
                    url,
                    params=params,
                    json_body=(payload if method == "POST" else None),
                    headers=headers,
                    timeout=self.timeout,
                    verify=self.verify_tls,
                    retries=retries,
                )
            except Exception as e:
                logger.warning("MES %s loi: %s | %s", method, type(e).__name__, mes_gateway.log_an_toan(url))
                raise

            logger.debug("MES response status=%s %s", r.status_code, mes_gateway.log_an_toan(body=r.text))
            if r.status_code != 200:
                safe_headers = auth_plan.che_header(headers)
                # B93c: khong ghi nguyen than / URL / gia tri tham so (token co the nam trong query hoac bi lap lai)
                logger.warning("MES returned non-200: %s | %s | headers=%s", r.status_code,
                               mes_gateway.log_an_toan(url, r.text, params), sorted(safe_headers))
                # Phai dung TRUOC _raise_http: 601 la token bi tu choi, khong phai MES loi
                _raise_if_auth(r, url)
                _raise_http(r, url, method)
            # Trang 1 khong doc duoc -> MesKhongDocDuoc (B93c); trang sau bi tu choi / dut mang -> noi ra. BAI 55: bo
            # `except Exception: return []` — moi loi con lai cung khong duoc thanh "khong co du lieu".
            data = r.json()
            # Paginated endpoints (data.content + totalPages) return only the
            # first page here; without this the result is silently truncated
            # (defect stats were undercounted at the 1000-row page size).
            data = await self._fetch_remaining_pages(
                data, method, url, params,
                (payload if method == "POST" else None), headers, retries,
            )

        elif action == "production_order_search":
            # build URL from EXTERNAL_API_BASE_URL + prefix + /productionOrder/search
            env_base = self._resolve_base_url(execution_plan)
            env_prefix = os.getenv("EXTERNAL_API_PREFIX", "")
            if env_base:
                prefix = env_prefix.rstrip("/")
                url = f"{env_base.rstrip('/')}{prefix}/productionOrder/search"
            else:
                url = self.base_url.replace("/report", "/productionOrder/search")

            # Map filters -> query params. Support explicit from/to or time_range -> from/to
            # Start with no params; only include adapter defaults if explicitly provided via env
            params = {}
            # Do NOT inject global defaults.
            filters = execution_plan.get("filters", {}) or {}
            tr = filters.get("time_range")
            # support explicit 'from'/'to' already present (QueryBuilder may convert time_range)
            explicit_from = filters.get("from")
            explicit_to = filters.get("to")
            if explicit_from or explicit_to:
                if explicit_from:
                    params["from"] = str(explicit_from)
                if explicit_to:
                    params["to"] = str(explicit_to)
            # support structured time_range {value, unit} or legacy string
            if tr:
                ky = _ky_value_unit(tr)
                if ky:
                    params.setdefault("from", ky[0])
                    params.setdefault("to", ky[1])

            # Do NOT send groupBy to MES by default.
            # We fetch raw rows and do grouping/aggregation in backend response phase.

            # Some MES gateways require featureCode as a query param (not only header)
            if feature_code:
                params.setdefault("featureCode", feature_code)

            # (defaults already merged above if present)

            # Planning filters
            if filters.get("poType"):
                params["poType"] = str(filters.get("poType"))

            # NOTE: factoryCode is used only for routing base URL; do not send as a query param.

            safe_headers = auth_plan.che_header(headers)
            logger.debug("MES GET %s headers=%s", mes_gateway.log_an_toan(url, params=params), sorted(safe_headers))
            # BAI 55: qua mes_gateway nhu moi luot MES (truoc day httpx thang: khong gioi han dong thoi, khong cache, khong
            # bo loc bi mat; loi la -> [] = "khong co du lieu"). Thu lai / loi truyen tai do gateway lo, loi nao cung noi ra.
            try:
                r = await mes_gateway.request("GET", url, params=params, headers=headers, timeout=self.timeout,
                                              verify=self.verify_tls, retries=retries)
            except Exception as e:
                logger.warning("MES GET loi: %s | %s", type(e).__name__, mes_gateway.log_an_toan(url))
                raise

            logger.debug("MES response status=%s %s", r.status_code, mes_gateway.log_an_toan(body=r.text))
            if r.status_code != 200:
                safe_headers = auth_plan.che_header(headers)
                logger.warning("MES returned non-200: %s | %s | headers=%s", r.status_code,
                               mes_gateway.log_an_toan(url, r.text, params), sorted(safe_headers))
                _raise_if_auth(r, url)  # B10f: token bi tu choi -> no_permission, khong phai loi 500
                _raise_http(r, url)  # B93b: 404/5xx -> cau B93, khong 500 / khong nuot thanh rong
            data = mes_gateway.doc_json(r, url, "GET")  # B93c: than khong doc duoc -> cau B93, khong nuot thanh []

        else:
            # BAI 55 (goc BAI 53): ke hoach khong khop template API nao. Truoc day POST /report voi body = nguyen plan
            # (auth, filters, metrics... — danh sach khoa duoc gui la "moi thu trong plan", khong ai khai). MES khong co
            # /report: prod 3/3 tra 404 {"path":"/api/rest/v1/report"}, eval 49x 404 + 23x 599, chua lan nao 200 ->
            # khong co hop dong body nao de giu. Chu SP chot (qua S2): khong goi MES, noi ro "chua co API".
            raise _chua_co_api(execution_plan)
        # BAI 55: MOT luat lay dong tu than (_hang_tu_than, dung chung voi lam giau PO).
        rows = _hang_tu_than(data, url, method)
        # E46/E47 (M2, V2): a named station filters process-defect rows by
        # the workstation code lifted to the top level above. Rows without
        # any station dimension stay unfiltered (see station_scope).
        _scope = execution_plan.get("_kg_station_scope") if isinstance(execution_plan, dict) else None
        if (isinstance(_scope, dict) and _scope.get("kind") == "scope"
                and _is_defect_plan(execution_plan)):
            from . import station_scope as _ss
            _lifted = lift_defect_workstation(rows)
            _had_station = any(isinstance(r, dict) and r.get("workstationCode")
                               for r in _lifted)
            rows = _ss.filter_rows(_lifted, _scope,
                                   station_key="workstationCode", equipment_key="")
            # E959: the station total above is the parent station's figure
            # for a machine question; say so in the first sentence.
            if _had_station:
                _ss.note_machine_to_station(_scope, "loi")
        # E942: a named station filters production-result rows by the
        # station field of the API row (B08d fixture 'workstation', a
        # NAME, not a code). Rows without any station field stay
        # unfiltered and are flagged: the table shows line figures,
        # not the station's.
        if (isinstance(_scope, dict) and _scope.get("kind") == "scope"
                and _is_production_plan(execution_plan)):
            names = _station_names(_scope)
            if not names or not any(isinstance(r, dict) and r.get("workstation")
                                    for r in rows or []):
                data_notes.ghi_cau("scope_tram_chua_loc", dau=True)
            else:
                rows = [r for r in rows or []
                        if str(r.get("workstation") or "").strip().upper() in names]
                # E959: the station total above is the parent station's
                # figure for a machine question; say so first.
                from . import station_scope as _ss
                _ss.note_machine_to_station(_scope, "san_luong")
        logger.debug("MES rows count=%d", len(rows))
        if str(os.getenv("MES_DEBUG_ROWS", "")).strip().lower() in ("1", "true", "yes", "on"):
            logger.info("MES.rows", extra={"endpoint": endpoint, "method": method, "row_count": len(rows)})
        if isinstance(data, list):
            # Defect query can need line grouping but the defect API has no line info -> join with production
            # orders by PO number (giu hanh vi cu: chi khi MES tra danh sach tran; xem bao cao BAI 55).
            await self._enrich_defect_with_line_info(execution_plan, data, headers)
        return rows

    def _measure_field_declared(self, execution_plan: Dict[str, Any]) -> bool:
        """True only when the plan declares a measure field: a non-empty string, or a list
        containing at least one non-empty string. Missing / wrong-typed / empty field -> False."""
        meas = execution_plan.get("measure")
        meas = meas if isinstance(meas, dict) else {}
        fields = meas.get("field")
        if isinstance(fields, str):
            return bool(fields.strip())
        if isinstance(fields, list):
            return any(isinstance(f, str) and f.strip() for f in fields)
        return False

    def _defect_rows_all_zero(self, execution_plan: Dict[str, Any], rows: Any) -> bool:
        """B57: True khi rows rong hoac moi qty doc duoc va deu = 0 (thieu qty coi la 0). Mot qty khong doc duoc /
        NaN / am / > 0 -> False: khong chac la "0" thi khong ghi chu."""
        if not isinstance(rows, list):
            return False
        if not rows:
            return True
        meas = execution_plan.get("measure")
        meas = meas if isinstance(meas, dict) else {}
        # Planner dem moi dong la 1 (op count) / dong thieu qty la 1 (assume_one_if_missing): cau tra loi khong ra 0
        if str(meas.get("op") or "").lower() == "count":
            return False
        one_if_missing = meas.get("assume_one_if_missing") is True
        fields = meas.get("field")
        # B57c (a): ke hoach khong khai cot do xac dinh (thieu / khong phai chuoi /
        # list toan rong) ma co dong -> khong chac la 0 (planner dem moi dong la 1),
        # nen False. Rows rong da True o tren, khong anh huong nhanh nay.
        # B57c-V2: same undeclared test as the new note branch below.
        if not self._measure_field_declared(execution_plan):
            return False
        if isinstance(fields, str):
            fields = [fields]
        if not isinstance(fields, list) or not fields:
            fields = list(DEFECT_QTY_FIELDS)
        for r in rows:
            if not isinstance(r, dict):
                return False
            v = None
            for f in fields:
                v = self._get_nested_value(r, str(f))
                if v is not None:
                    break
            if v is None:
                if one_if_missing:
                    return False
                continue
            q = chi_so.so(v)
            if q is None:
                return False
            if q != 0:
                return False
        return True

    async def _undeclared_defect_note(self, execution_plan: Dict[str, Any], rows: Any) -> None:
        """B57 (chu SP 05/10, phuong an c): nha may chua tung khai bao loi thanh pham tren MES (kho 0 dong product
        MANUAL, hien la DJVN) thi ket qua rong/0 de bi doc thanh "khong co loi" -> gan mot ghi chu. Kho co tu 1 dong
        la tu tat, khong sua ma. Loi kho nao cung nuot: khong ghi chu, rows giu nguyen."""
        endpoint = str(execution_plan.get("endpoint") or "")
        if "/process-defect/search" not in endpoint and "/processDefect/search" not in endpoint:
            return
        f = execution_plan.get("filters") or {}
        routing = f.get("factoryCode") if isinstance(f, dict) else None
        if not isinstance(routing, str) or not routing.strip():
            return
        from app.planner.factory_registry import api_code, display_name, is_production

        # Kho la ban sao MES production: so dong cua no khong noi gi ve MES test/cloud
        if not is_production(routing):
            return
        # B57c-V2: split the two cases before the warehouse check, without guessing
        # a measure column and without falling back to DEFECT_QTY_FIELDS:
        # (ii) no declared measure field + at least one row -> the new note saying
        # the defect rate cannot be calculated; (i) declared field + all rows 0,
        # or no rows at all -> the old empty/0 note. Anything else -> no note.
        if not self._measure_field_declared(execution_plan) and isinstance(rows, list) and rows:
            note_key = "mes_defect_no_measure"
        elif self._defect_rows_all_zero(execution_plan, rows):
            note_key = "mes_loi_tp_chua_khai"
        else:
            return
        from . import dw_reader

        code = api_code(routing)
        try:
            if not dw_reader.enabled():
                logger.warning("[B57] kho tat -> khong kiem duoc %s da khai bao loi thanh pham chua", code)
                return
            span = await dw_reader.product_defect_span(code)
        except auth_plan.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:  # noqa: BLE001 — DwUnavailable / timeout / loi la: chi mat ghi chu, khong mat cau tra loi
            logger.warning("[B57] khong doc duoc kho cho %s (%s) -> khong ghi chu", code, type(e).__name__)
            return
        if not isinstance(span, dict) or span.get("count") != 0:
            return
        name = display_name(routing)
        data_notes.ghi_cau(note_key, nm=name)

    def _note_defect_record_date(self, execution_plan: Dict[str, Any]) -> None:
        """E759 (GS E759): note the record-date scope of a defect plan whose
        open period the decision engine really cut. The note is written only
        when the plan carries the cut marker filters["_open_period_cut"]
        written by _cut_open_actual_period; no time is inferred here, so a
        period that did not pass through the cut function gets no note even
        when it looks like an overnight period. Only defect plans are noted
        (a marker on a loss_time plan stays silent), and at most one note per
        answer: the first marker's date wins, kept in the per-question
        data_notes state (begin() resets it for the next question).
        """
        if not _is_defect_plan(execution_plan):
            return
        entity = execution_plan.get("entity")
        if entity is not None and str(entity) != "defect":
            return
        filters = execution_plan.get("filters") or {}
        if not isinstance(filters, dict):
            return
        marker = filters.get("_open_period_cut")
        if not isinstance(marker, dict):
            return
        day = str(marker.get("to_after") or "")[:10]
        if not day:
            return
        try:
            from datetime import date as _date

            _date.fromisoformat(day)
        except ValueError:
            return
        state = data_notes._state.get()
        if state is None:
            return
        if state.get("_e759_record_date_noted"):
            return
        state["_e759_record_date_noted"] = True
        data_notes.ghi_cau("mes_loi_ngay_ghi_nhan", ngay=day)

    async def _defect_from_dw(self, execution_plan: Dict[str, Any],
                              effective_filters: Dict[str, Any],
                              index_loader: Any = None) -> "List[Dict[str, Any]] | None":
        """B09d1: loi thanh pham MANUAL tu kho cho template trong DW_DEFECT_TEMPLATES khi [from, to] nam tron trong
        thang lich da dong. None = khong du dieu kien / kho loi / kho khong co dong -> duong API nhu cu.

        Cong token + routing production + DW_READ_ENABLED + chay song song: dung chung supply_service._dw_checked
        (lan kiem token /stock-closing-report, cache 10 phut). Ban ghi tra ve la ban ghi PHANG (moi dong = mot nhom
        ngay x line x model x trieu chung) khop dimension_fields / measure san co cua template, nen planner gop theo
        line / trieu chung / thang nhu voi ban ghi API."""
        from datetime import date as _date, datetime as _dt

        tid = execution_plan.get("template_id")
        if tid not in DW_DEFECT_TEMPLATES:
            return None
        # Cau "liet ke" can tung ban ghi loi; kho chi co nhom theo ngay -> chi cau thong ke co chieu nhom
        if str(execution_plan.get("action") or "").lower() != "statistic":
            return None
        gb = execution_plan.get("group_by")
        gb = [gb] if isinstance(gb, str) and gb.strip() else (gb if isinstance(gb, list) else [])
        gb = [str(g).strip() for g in gb if str(g).strip()]
        if not gb or any(g not in DW_DEFECT_DIMS for g in gb):
            return None
        scoped = _dw_scoped(effective_filters, DW_DEFECT_SCOPE_PARAMS)
        if scoped:
            logger.info("[DW] loi %s co tham so pham vi %s -> duong API", tid, scoped)
            return None
        f = execution_plan.get("filters") or {}
        routing = f.get("factoryCode") if isinstance(f, dict) else None
        if not isinstance(routing, str) or not routing.strip():
            return None
        try:
            d_from = _date.fromisoformat(str(effective_filters.get("from") or "")[:10])
            d_to = _date.fromisoformat(str(effective_filters.get("to") or "")[:10])
        except ValueError:
            return None
        if d_from > d_to:
            return None
        from . import dw_reader

        if not dw_reader.enabled():
            return None
        # Loc som theo dong ho (khong DB, khong MES): thang chua qua het thi chac chan mo -> API, khoi kiem token
        now = gio_vn.bay_gio()
        if not all(gio_vn.thang_da_qua(m, now) for m in dw_reader.months_between(d_from, d_to)):
            return None

        # E46/E47 (M2, V2): a named station reads fact_defect by station
        # instead of the daily roll-up (which has no station column).
        # execute() usually stashed the scope already; a direct call
        # resolves it here. Clarify ends with None and the note, no MES.
        # E46/E47 (M2, V2): resolve fresh from the plan every time: a scope
        # stashed by an earlier call may belong to a different question
        # when the caller reuses the plan dict.
        from . import station_scope as _ss
        scope = await _ss.resolve_for_plan(execution_plan, index_loader=index_loader)
        if isinstance(scope, dict) and scope.get("kind") == "clarify":
            _ss.note_clarify(scope)
            # BAI 55: chi _hang_tu_than moi duoc tra [] trong file nay;
            # None = tu choi kho (ghi chu da ghi), de duong API tra loi.
            return None
        station_codes = scope.get("station_codes") if isinstance(scope, dict) and scope.get("kind") == "scope" else []
        # fact_defect has no symptom / model, and the daily roll-up has no
        # station: a station question grouped by either cannot be served
        # from the warehouse without misattributing other stations' rows,
        # so decline (None) and let the API path answer it.
        if station_codes and (set(gb) & {"symptom", "model"}):
            return None
        use_station = bool(station_codes)

        async def period(code: str, _month: str):
            return await dw_reader.calendar_range_closed(code, d_from, d_to)

        async def read(code: str, _month: str):
            if use_station:
                return await dw_reader.defects_by_station(code, station_codes, d_from, d_to)
            return await dw_reader.defect_range(code, d_from, d_to)

        from .supply_service import get_supply_service

        try:
            res = await get_supply_service()._dw_checked(execution_plan, routing, d_to.strftime("%Y-%m"),
                                                        read, period)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong (khai bao) khong phai "MES tu choi" -> noi len, khong lui API
        except MesAuthError as e:
            # B62d2: kiem token cho DUONG KHO ma MES tu choi (401/601/TokenHong/403) -> bo ket qua kho, lui ve API (luat B09d);
            # API se bao dung nhan token_het_han neu token that su hong. Chi them nhan vao log.
            nhan = "token" if la_loi_token(e) else "quyen"
            # 403: de duong API goi that va tra loi quyen y nhu truoc B09d1
            logger.info("[DW] loi %s: MES tu choi (%s) khi kiem -> duong API", tid, nhan)
            return None
        if res is None:
            return None
        code, rng, got = res
        if use_station:
            recs = defect_recs_from_station_rows(got.get("rows") or [])
        else:
            recs = []
            for r in got.get("rows") or []:
                sym, sym_name = r.get("symptom_code") or "", r.get("symptom_name") or ""
                recs.append({
                    "defectDate": r.get("date") or "",
                    "lineCode": r.get("line_code") or "",
                    "modelCode": r.get("model_code") or "",
                    "symptom": sym,
                    "defectQty": r.get("qty") or 0.0,
                    # quality.defect.symptom.line chi doc trieu chung o duong long nhau nay (ma + ten nhu ban ghi API)
                    "processDefect": {"defectSymptomDetail": {"code": sym, "name": sym_name}},
                })
        if not recs:
            logger.warning("[DW] loi %s %s %s..%s: kho khong co dong -> duong API", tid, code, d_from, d_to)
            return None
        # Thang khong co loi MANUAL nao co the la 0 that hoac kho thieu (DJVN chua co, TMS thieu 2023-05, 2023-11..
        # 2024-02, 2025-12 — do 05/10); khong phan biet duoc tu kho -> API (an toan, chi cham hon)
        missing = _dw_months_missing(d_from, d_to, (r["defectDate"] for r in recs))
        if missing:
            logger.warning("[DW] loi %s %s %s..%s: kho khong co thang %s -> duong API", tid, code, d_from, d_to,
                           missing)
            return None
        if not await _dw_day_covered(code, d_to, "defect_station" if use_station else "defect"):
            logger.warning("[DW] defect %s %s %s..%s: warehouse day coverage stops before %s -> API path",
                           tid, code, d_from, d_to, d_to)
            return None
        # Co danh dau nguon: _enrich_defect_with_line_info khong duoc chay tren so kho
        execution_plan["dw_source"] = "sun_core"
        snap = got.get("snapshot") or rng.get("snapshot") or ""
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        frm_s, to_s = d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y")
        data_notes.ghi_cau("mes_loi_kho", d0=frm_s, d1=to_s, code=code,
                           snap=lambda lg: snap or ktl.cau("mes_ngay_khong_ro", lg))
        # E959: a station total from the warehouse is the parent station's
        # figure for a machine question; say so first.
        if use_station:
            _ss.note_machine_to_station(scope, "loi")
        logger.info("[DW] loi %s %s (%s) %s..%s: %d nhom (ban sao %s)", tid, code, routing, d_from, d_to, len(recs),
                    snap or "?")
        return recs

    async def _po_from_dw(self, execution_plan: Dict[str, Any],
                          effective_filters: Dict[str, Any]) -> "List[Dict[str, Any]] | None":
        """B09d2: lenh SX tu kho (facts_daily_po) cho template trong DW_PO_TEMPLATES khi [from, to] nam tron trong
        thang lich da dong. None = khong du dieu kien / kho loi / kho khong co dong -> duong API nhu cu.

        Cung cong voi B09d1 (supply_service._dw_checked: token dung nha may, routing production, DW_READ_ENABLED).
        Ban ghi PHANG (moi dong = ngay ke hoach x line x model) mang poCount = so lenh that cua nhom: planner cong
        poCount vao so lenh (khong dem dong); B09d4b: tactSum / tactCount = tu / mau avgTactTime, planner cong roi chia."""
        from datetime import date as _date, datetime as _dt

        tid = execution_plan.get("template_id")
        if tid not in DW_PO_TEMPLATES:
            return None
        if str(execution_plan.get("action") or "").lower() != "statistic":
            return None
        gb = execution_plan.get("group_by")
        gb = [gb] if isinstance(gb, str) and gb.strip() else (gb if isinstance(gb, list) else [])
        gb = [str(g).strip() for g in gb if str(g).strip()]
        if not gb or any(g not in DW_PO_DIMS for g in gb):
            return None
        scoped = _dw_scoped(effective_filters, DW_PO_SCOPE_PARAMS)
        if scoped:
            logger.info("[DW] lenh SX %s co tham so pham vi %s -> duong API", tid, scoped)
            return None
        # B09d4b: kho co tu / mau tact (tactSum / tactCount) -> cau hoi / sap xep / cot tact doc kho duoc, bo cong tact
        # tren raw_query / order_by / metrics / columns. LOC theo tact (filters / having, vd tactTimeMin) van ve API:
        # kho gop theo ngay x line x model, khong loc duoc tung lenh theo tact — doc kho se bo qua dieu kien loc.
        if _dw_plan_needs_tact({k: execution_plan.get(k) for k in ("filters", "having")}):
            logger.info("[DW] lenh SX %s loc theo tact -> duong API", tid)
            return None
        f = execution_plan.get("filters") or {}
        routing = f.get("factoryCode") if isinstance(f, dict) else None
        if not isinstance(routing, str) or not routing.strip():
            return None
        try:
            d_from = _date.fromisoformat(str(effective_filters.get("from") or "")[:10])
            d_to = _date.fromisoformat(str(effective_filters.get("to") or "")[:10])
        except ValueError:
            return None
        if d_from > d_to:
            return None
        from . import dw_reader

        if not dw_reader.enabled():
            return None
        # Loc som theo dong ho: thang chua qua het thi chac chan mo -> API, khoi kiem token
        now = gio_vn.bay_gio()
        if not all(gio_vn.thang_da_qua(m, now) for m in dw_reader.months_between(d_from, d_to)):
            return None

        async def period(code: str, _month: str):
            return await dw_reader.calendar_range_closed(code, d_from, d_to)

        async def read(code: str, _month: str):
            return await dw_reader.po_range(code, d_from, d_to)

        from .supply_service import get_supply_service

        try:
            res = await get_supply_service()._dw_checked(execution_plan, routing, d_to.strftime("%Y-%m"),
                                                        read, period)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong (khai bao) khong phai "MES tu choi" -> noi len, khong lui API
        except MesAuthError as e:
            # B62d2: kiem token cho DUONG KHO ma MES tu choi (401/601/TokenHong/403) -> bo ket qua kho, lui ve API (luat B09d);
            # API se bao dung nhan token_het_han neu token that su hong. Chi them nhan vao log.
            nhan = "token" if la_loi_token(e) else "quyen"
            logger.info("[DW] lenh SX %s: MES tu choi (%s) khi kiem -> duong API", tid, nhan)
            return None
        if res is None:
            return None
        code, rng, got = res
        # Khong co khoa lenh (poId/orderCode...) trong ban ghi: planner phai di nhanh cong theo dong, khong khu trung
        recs = [{
            "planDate": r.get("plan_date") or "",
            "lineCode": r.get("line_code") or "",
            "modelCode": r.get("model_code") or "",
            "planQty": r.get("plan_qty") or 0.0,
            "actualQty": r.get("actual_qty") or 0.0,
            "defectQty": r.get("defect_qty") or 0.0,
            "poCount": r.get("po_count") or 0.0,
            # B09d4b: tu / mau avgTactTime (chi lenh co tact) — planner cong ca hai roi chia o nhom cuoi
            "tactSum": r.get("tact_sum") or 0.0,
            "tactCount": r.get("tact_po_count") or 0.0,
        } for r in got.get("rows") or []]
        if not recs:
            logger.warning("[DW] lenh SX %s %s %s..%s: kho khong co dong -> duong API", tid, code, d_from, d_to)
            return None
        missing = _dw_months_missing(d_from, d_to, (r["planDate"] for r in recs))
        if missing:
            logger.warning("[DW] lenh SX %s %s %s..%s: kho khong co thang %s -> duong API", tid, code, d_from, d_to,
                           missing)
            return None
        if not await _dw_day_covered(code, d_to, "po"):
            logger.warning("[DW] production order %s %s %s..%s: warehouse day coverage stops before %s -> API path",
                           tid, code, d_from, d_to, d_to)
            return None
        execution_plan["dw_source"] = "sun_core"
        snap = got.get("snapshot") or rng.get("snapshot") or ""
        data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)
        frm_s, to_s = d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y")
        data_notes.ghi_cau("mes_lenh_kho", d0=frm_s, d1=to_s, code=code,
                           snap=lambda lg: snap or ktl.cau("mes_ngay_khong_ro", lg))
        logger.info("[DW] lenh SX %s %s (%s) %s..%s: %d nhom (ban sao %s)", tid, code, routing, d_from, d_to,
                    len(recs), snap or "?")
        return recs

    async def _enrich_defect_with_line_info(
        self,
        execution_plan: Dict[str, Any],
        defect_rows: List[Dict[str, Any]],
        headers: Dict[str, str]
    ) -> None:
        """
        Enrich defect data with line information from production order API.
        
        Defect API (/process-defect/search-v2) doesn't include line info,
        but production order API does. We join via PO number and factory code.
        
        This method modifies defect_rows in-place.
        """
        if not defect_rows:
            return
        # B09d1: so kho da co line/model theo tram; ghep them PO tu MES la sai nguon va ton luot goi
        if execution_plan.get("dw_source"):
            return

        # Check if this is a defect query that needs line enrichment
        endpoint = execution_plan.get("endpoint", "")
        group_by = execution_plan.get("group_by") or []
        if not isinstance(group_by, list):
            group_by = [group_by] if group_by else []
        
        # Only enrich if:
        # 1. This is a defect endpoint
        # 2. User requested group by line (or model/process that also need PO data)
        if "/process-defect/search" not in endpoint and "/processDefect/search" not in endpoint:
            return
        
        needs_enrichment = any(dim in group_by for dim in ["line", "model", "process"])
        if not needs_enrichment:
            return
        
        # Extract unique PO numbers from defect data
        po_field_candidates = [
            "processDefect.productionOrder.code",
            "processDefect.productionOrder.poCode", 
            "processDefect.poCode",
            "productionOrder.code",
            "productionOrder.poCode",
            "poCode",
            "po_code",
            "po",
            "productionOrderCode"
        ]
        
        po_numbers = set()
        for row in defect_rows:
            for field in po_field_candidates:
                val = self._get_nested_value(row, field)
                if val and isinstance(val, str):
                    po_numbers.add(val)
                    break
        
        if not po_numbers:
            logger.debug("No PO numbers found in defect data, cannot enrich with line info")
            return
        
        logger.info(f"Enriching {len(defect_rows)} defect rows with line info from {len(po_numbers)} POs")
        
        # Query production order API to get line info for these POs
        filters = execution_plan.get("filters", {}) or {}
        factory_code = filters.get("factoryCode") or filters.get("factory_code")
        
        # Build PO search request
        po_url = self._build_po_search_url(execution_plan)
        po_params = {
            "pageSize": 1000,
            "pageNumber": 0
        }
        
        # Add factory filter if available
        if factory_code:
            # Try both factoryPk (singular) and factoryPks (plural)
            po_params["factoryPk"] = factory_code
        
        # Query for specific PO codes (if API supports it)
        # Note: Some MES APIs support poCodes filter, others require fetching all and filtering
        po_list = ",".join(sorted(po_numbers)[:100])  # Limit to first 100 POs to avoid URL length issues
        po_params["poCodes"] = po_list
        
        # BAI 55: qua mes_gateway nhu moi luot MES (truoc day httpx thang: khong gioi han dong thoi, khong cache, khong
        # bo loc bi mat). Loi KHONG con nuot: nguoi hoi chia theo line ma lam giau hong thi bang ra sai (dong thieu
        # line gom vao 'khong ro') ma khong ai biet -> MES tu choi / loi HTTP / dut mang / than hong deu noi ra (B93).
        logger.debug("Fetching PO data %s", mes_gateway.log_an_toan(po_url, params=po_params))
        r = await mes_gateway.request("GET", po_url, params=po_params, headers=headers, timeout=self.timeout,
                                      verify=self.verify_tls, retries=int(os.getenv("EXTERNAL_API_RETRIES", "3")))
        if r.status_code != 200:
            logger.warning("PO API returned %s | %s", r.status_code, mes_gateway.log_an_toan(po_url, r.text, po_params))
            _raise_if_auth(r, po_url)
            _raise_http(r, po_url)
        po_data = mes_gateway.doc_json(r, po_url)  # B93c

        po_rows = _hang_tu_than(po_data, po_url, "GET")  # BAI 55: cung luat voi _execute_api
        
        if not po_rows:
            logger.warning("No PO data returned from production order API")
            return
        
        # Build PO number -> line info mapping
        po_to_line_map = {}
        for po_row in po_rows:
            po_code = (
                po_row.get("poCode") or 
                po_row.get("po_code") or 
                po_row.get("code") or
                po_row.get("productionOrderCode")
            )
            if not po_code:
                continue
            
            # Extract line info from PO row
            line_info = {
                "lineCode": (
                    self._get_nested_value(po_row, "line.code") or
                    po_row.get("lineCode") or
                    po_row.get("line_code")
                ),
                "lineName": (
                    self._get_nested_value(po_row, "line.name") or
                    po_row.get("lineName") or
                    po_row.get("line_name")
                ),
                "modelCode": (
                    self._get_nested_value(po_row, "model.code") or
                    po_row.get("modelCode") or
                    po_row.get("model_code")
                ),
                "modelName": (
                    self._get_nested_value(po_row, "model.name") or
                    po_row.get("modelName") or
                    po_row.get("model_name")
                ),
                "processTypeCode": (
                    self._get_nested_value(po_row, "process.code") or
                    po_row.get("processTypeCode") or
                    po_row.get("process_code")
                ),
                "processTypeName": (
                    self._get_nested_value(po_row, "process.name") or
                    po_row.get("processTypeName") or
                    po_row.get("process_name")
                )
            }
            po_to_line_map[po_code] = line_info
        
        logger.info(f"Built PO -> line mapping with {len(po_to_line_map)} entries")
        
        # Enrich defect rows with line info
        enriched_count = 0
        for row in defect_rows:
            # Find PO code in defect row
            po_code = None
            for field in po_field_candidates:
                val = self._get_nested_value(row, field)
                if val and isinstance(val, str):
                    po_code = val
                    break
            
            if not po_code or po_code not in po_to_line_map:
                continue
            
            # Merge line info into defect row
            line_info = po_to_line_map[po_code]
            for key, value in line_info.items():
                if value and key not in row:
                    row[key] = value
            enriched_count += 1
        
        logger.info(f"Enriched {enriched_count}/{len(defect_rows)} defect rows with line info")
        
    
    def _build_po_search_url(self, execution_plan: Dict[str, Any]) -> str:
        """Build production order search URL based on base URL configuration."""
        env_base = self._resolve_base_url(execution_plan)
        env_prefix = os.getenv("EXTERNAL_API_PREFIX", "")
        if env_base:
            prefix = env_prefix.rstrip("/")
            return f"{env_base.rstrip('/')}{prefix}/productionOrder/search"
        else:
            return self.base_url.replace("/report", "/productionOrder/search")
    
    def _get_nested_value(self, obj: Dict[str, Any], path: str) -> Any:
        """Get nested value from dict using dot notation (e.g., 'line.code')."""
        if not isinstance(obj, dict):
            return None
        keys = path.split(".")
        value = obj
        for key in keys:
            if not isinstance(value, dict):
                return None
            value = value.get(key)
            if value is None:
                return None
        return value

