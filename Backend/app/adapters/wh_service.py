"""Warehouse / Quality / Maintenance service (adapter: "wh").

Joins the plan-vs-actual MES documents the customer provided on 2026-08-24:

- /gr/purchase/search, /gr/production/search  — goods receipt (nhập kho)
- /gi/shipping/search                          — goods issue (xuất kho)
- /inspection/search                           — IQC / PQC / OQC
- /pm-result/search                            — maintenance plan vs actual

Date conventions (customer-approved model: one plan may be fulfilled over
several actual days):
- Aggregate views filter and bucket by the document's PLAN date (the search
  APIs filter server-side on it). actual_qty on the document is the
  accumulated actual regardless of which days it happened.
- Per-day actual detail lives in /detail-stock/search per grNo/giNo and is
  intentionally NOT swept in aggregates (N+1 on the MES); it is for future
  document-level drill-down.

Classification conventions:
- GI partner type: supplier.type.name -> VENDOR / CUSTOMER / INTERNAL.
- Inspection type: goodReceiptPlan.goodReceiptPlanType == PURCHASE -> IQC;
  PRODUCTION -> OQC if material.materialType.name == "FINISHED GOOD" else PQC.
- PM on-time: actualPMDate <= pmplanDate (done only when actualPMDate set).

All HTTP goes through mes_gateway (concurrency cap, cache, single-flight).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from . import auth_plan, data_notes, mes_cau_hinh, mes_gateway, mes_token, phan_trang
from .errors import MesAuthError  # noqa: F401 (B93d: loi quyen dung o mes_gateway.loi_quyen)
from app.ai import khung_tra_loi as ktl  # E312-A1: ask-back sentence for a missing gr/gi scope type
from app.planner import chi_so as _cs  # B71b
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC

logger = logging.getLogger(__name__)

# BAI 54 v4: token nguoi hoi KHONG con chep vao ContextVar rieng cua service (_REQ_TOKEN): ai dang hoi chi lay tu
# auth_plan (khai bao cua yeu cau), header Authorization dung o auth_plan.authorization.

PAGE_SIZE = mes_cau_hinh.PAGE_SIZE  # one shared constant (mes_cau_hinh)
GR_GI_STATUSES = ["D019001", "D019002", "D019003", "D019004", "D019005", "D019007"]
# E312-A1: the only scope types a gr/gi answer may filter on (ontology.yaml
# pham_vi loai_nhap / loai_doi_tac gia_tri); anything else asks back.
_GR_RECEIPT_TYPES = {"PURCHASE", "PRODUCTION"}
_GI_PARTNER_TYPES = {"VENDOR", "CUSTOMER", "INTERNAL"}
PM_APPROVAL_STATUSES = ["D018001", "D018002", "D018003", "D018004"]

SCREEN_IDS = {
    "/gr/purchase/search": ("PP01020103", "user.get"),
    "/gr/production/search": ("PP01020103", "user.get"),
    "/gi/shipping/search": ("PP01020104", "user.get"),
    "/inspection/search": ("PP03010101", "user.create"),
    "/pm-result/search": ("PP04040102", "user.create"),
}


def _month(d: str) -> str:
    return str(d or "")[:7]


def _so(v: Any) -> Optional[float]:
    """B71b: o THIEU (None / rong) = 0 nhu cu; o CO ma rac / NaN / inf -> None (khong bia 0, khong van ca bang).
    Chuoi VN/EN ("1.234,5", "1,234.5") doc qua chi_so.so — cung luat views_service (MUSE-C22)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return 0.0
    return _cs.so(v)


def _tong(g: List[dict], k: str) -> Optional[float]:
    """Tong cot k bo qua o None; moi o deu None (va co dong) -> None, khong tra 0 gia."""
    xs = [x[k] for x in g if x[k] is not None]
    return sum(xs) if xs else (None if g else 0.0)


def _local_filter_fields(view: str) -> Dict[str, str]:
    """Filter key -> normalized row field for one wh view, from configuration.

    The mapping lives in mes_catalog.yaml under ``wh_local_filter_fields``
    (next to ``filter_response_columns``); a view or filter key with no
    entry has no row field to filter on locally.
    """
    try:
        from app.yaml_chat import nap_chat

        path = os.path.join(os.path.dirname(__file__), "..", "config", "mes_catalog.yaml")
        with open(path, encoding="utf-8") as handle:
            doc = nap_chat(handle) or {}
    except OSError:
        return {}
    raw = doc.get("wh_local_filter_fields") if isinstance(doc, dict) else None
    fields = raw.get(view) if isinstance(raw, dict) else None
    if not isinstance(fields, dict):
        return {}
    return {key: field for key, field in fields.items()
            if isinstance(key, str) and isinstance(field, str) and key and field}


def _apply_local_filters(rows: List[dict], filters: Any, view: str) -> tuple:
    """Filter normalized rows locally on the plan's filter keys (GS E253).

    For each filter key that configuration maps to a row field of this
    view, only rows whose field value equals the filter value survive
    (strip / upper-case, the unchecked-filter normalisation); a row with
    an empty field value is not a match and is dropped. Returns the kept
    rows plus the mapped fields, so the caller can keep those fields in
    the output dimensions. No mapped filter key -> rows unchanged.
    """
    if not isinstance(filters, dict):
        return rows, []
    extra_fields: List[str] = []
    for key, field in _local_filter_fields(view).items():
        value = filters.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        wanted = {str(item).strip().upper() for item in (value if isinstance(value, list) else [value])
                  if str(item).strip()}
        if not wanted:
            continue
        rows = [row for row in rows if str(row.get(field) or "").strip().upper() in wanted]
        if field not in extra_fields:
            extra_fields.append(field)
    return rows, extra_fields


def _code_name(obj: Any) -> str:
    if isinstance(obj, dict):
        return str(obj.get("name") or obj.get("code") or "")
    return str(obj or "")


def _cancelled_statuses() -> set:
    """Status values that mark a cancelled GR/GI document, from lookup.yaml.

    lookup.yaml prod_status is the single source of the code -> name map;
    both the code and the name are returned because a normalized row's
    status may carry either one. GR_GI_STATUSES does not request the
    cancelled code from MES, so cancelled documents normally never reach
    this service; the set is a guard for when MES returns one anyway.
    """
    try:
        from app.yaml_chat import nap_chat

        path = os.path.join(os.path.dirname(__file__), "..", "config", "lookup.yaml")
        with open(path, encoding="utf-8") as handle:
            doc = nap_chat(handle) or {}
    except OSError:
        return set()
    prod = doc.get("prod_status") if isinstance(doc, dict) else None
    out = set()
    if isinstance(prod, dict):
        for code, name in prod.items():
            if str(name).strip().upper() == "CANCELLED":
                out.add(str(code).strip().upper())
                out.add(str(name).strip().upper())
    return out


def _not_received(row: dict, cancelled: set) -> bool:
    """GS E264 (warehouse law I.Q14): a planned GR/GI document that has not
    been received/issued even once has actual_qty None or 0; the PLANNED
    status is NOT a criterion (it is unreliable), and cancelled documents
    are excluded by their status."""
    actual = row.get("actual_qty")
    if actual is not None and actual != 0:
        return False
    return str(row.get("status") or "").strip().upper() not in cancelled


def _safe_name(v: Any) -> str:
    """B89: ten doi tac (chuoi, strip hai dau); so/dict/None/... -> ''."""
    if isinstance(v, str):
        return v.strip()
    return ""


def _ten_doi_tac(sup: Any) -> str:
    """B89 (eval 21/10): supplier MES that KHONG co khoa name, chi co englishName / nationalName
    -> lay ten khac rong dau tien theo thu tu name, englishName, nationalName."""
    if not isinstance(sup, dict):
        return ""
    for key in ("name", "englishName", "nationalName"):
        ten = _safe_name(sup.get(key))
        if ten:
            return ten
    return ""


def _scope_from_plan(plan: Any) -> Dict[str, Any]:
    """The _scope dict a plan carries (filters / params / plan top level, first hit)."""
    if not isinstance(plan, dict):
        return {}
    for _src in (plan.get("filters"), plan.get("params"), plan):
        if isinstance(_src, dict) and isinstance(_src.get("_scope"), dict):
            return _src["_scope"]
    return {}


def missing_scope_type(plan: Any) -> Optional[str]:
    """Pure pre-fetch gate (E939): the ask-back reason when this plan's wh
    view needs a scope type it does not carry, else None.

    Same view default (gr) and the same _scope sources execute() reads, so
    the caller and the service can never disagree about whether the turn
    asks back. No fetch, no token read, no question wording is consulted.
    """
    if not isinstance(plan, dict):
        return None
    _fixed = plan.get("fixed_params") if isinstance(plan.get("fixed_params"), dict) else {}
    view = str(_fixed.get("view") or "gr")
    _scope = _scope_from_plan(plan)
    if view == "gr" and _scope.get("loai_nhap") not in _GR_RECEIPT_TYPES:
        return "thieu_loai_nhap"
    if view == "gi" and _scope.get("loai_doi_tac") not in _GI_PARTNER_TYPES:
        return "thieu_loai_doi_tac"
    return None



class WhService:
    def __init__(self) -> None:
        # BAI 54 v7: URL MES doc o MOT noi (mes_cau_hinh, chung voi adapter + chot mang)
        from app.adapters import mes_cau_hinh
        self._base_urls = mes_cau_hinh.ban_do_url_nha_may(os.environ)
        self._prefix = os.getenv("EXTERNAL_API_PREFIX", "/api/rest/v1")
        self._token = mes_token.dich_vu_token("wh", os.getenv("OEE_API_TOKEN") or os.getenv("EXTERNAL_API_TOKEN") or "")

    def _headers(self, path: str, token: Optional[str] = None) -> Dict[str, str]:
        screen, feature = SCREEN_IDS.get(path, ("PP01010101", "user.get"))
        return {
            "Authorization": auth_plan.authorization(self._token, token),  # BAI 54 v4: MOT ham dung header
            "FeatureCode": feature,
            "ScreenId": screen,
            "Accept": "application/json, text/plain, */*",
            "Origin": "http://113.161.32.179:9080",
            "Referer": "http://113.161.32.179:9080/",
            "User-Agent": "Mozilla/5.0 (sun-mes-assistant)",
        }

    async def _fetch(self, factory: str, path: str, params: Dict[str, Any], token: Optional[str] = None) -> List[dict]:
        base = (self._base_urls.get(factory.upper()) or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
        url = f"{base}{self._prefix}{path}"
        items: List[dict] = []
        max_pages = phan_trang.doc_tran_trang(os.getenv("MES_MAX_PAGES"))
        page = 0
        tong = None  # B72b: totalPages lon nhat da doc o cac trang truoc
        while True:
            q = {**params, "page": page, "size": PAGE_SIZE}
            resp = await mes_gateway.request("GET", url, params=q, headers=self._headers(path, token), timeout=120)
            if resp.status_code in (401, 403, 601):
                raise mes_gateway.loi_quyen(resp, path)  # B93d: khong mang than MES vao thong diep loi
            resp.raise_for_status()
            d = resp.json()
            if isinstance(d, dict) and "data" not in d and "content" not in d:
                # B72b: body vo ngoai cung o trang giua ma cac trang truoc da bao con trang sau -> cat + ghi chu
                tong = phan_trang.doc_tong_nho(tong, d)
                if page > 0 and phan_trang.cat_giua(page, d, tong):
                    logger.warning("[WH] %s factory=%s: trang %d body vo, tong trang da biet %d -> cat", path, factory, page, tong)
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                    break
                logger.warning("[WH] %s factory=%s: body khong co data/content (khoa: %s) -> 0 dong",
                               path, factory, sorted(d)[:8])
                break
            data = d.get("data", d) if isinstance(d, dict) else d
            if data is None or isinstance(data, (str, int, float, bool)):
                if phan_trang.cat_giua(page, data, tong):
                    logger.warning("[WH] %s factory=%s: trang %d la vo, tong trang da biet %d -> cat", path, factory, page, tong)
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                break
            if isinstance(data, list):
                items.extend(x for x in data if isinstance(x, dict))
                if not data and phan_trang.cat_giua(page, data, tong):
                    logger.warning("[WH] %s factory=%s: trang %d rong, tong trang da biet %d -> cat", path, factory, page, tong)
                    data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                break
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, list):
                if phan_trang.la_vo_trang(data):
                    tong = phan_trang.doc_tong_nho(tong, data)  # vo mang tp lon hon thi lay so do
                    if phan_trang.cat_giua(page, data, tong):
                        logger.warning("[WH] %s factory=%s: trang %d la vo, totalPages cho biet con trang sau -> cat",
                                       path, factory, page)
                        data_notes.mark_truncated(path, page + 1, tong, data_notes.REASON_UNREADABLE)
                        break
                    break
                items.append(data)
                break
            items.extend(x for x in content if isinstance(x, dict))
            tp = phan_trang.doc_tong_trang(data.get("totalPages"))
            so = sum(1 for x in content if isinstance(x, dict))
            # B72b: trang rong khong mang totalPages thi dung tong da nho o trang truoc (trang co dong: giu luat cu)
            tong = phan_trang.doc_tong_nho(tong, data)
            if so == 0:
                tp = tong
            b = phan_trang.buoc_tiep(page, tp, so, max_pages, PAGE_SIZE)
            if b == "het":
                break
            if b == "tiep":
                page += 1
                continue
            if b == "tran":
                logger.warning("[WH] %s: page cap %d hit, result truncated", path, max_pages)
                data_notes.mark_truncated(path, max_pages, tp)
                break
            logger.warning("[WH] %s factory=%s: khong doc duoc totalPages, trang day (%d dong) -> cat",
                           path, factory, so)
            data_notes.mark_truncated(path, page + 1, tp, data_notes.REASON_UNREADABLE)
            break
        logger.info(f"[WH] {path} factory={factory} -> {len(items)} records")
        return items

    # ---------------------------------------------------------- normalizers
    @staticmethod
    def _norm_gr(raw: List[dict], gr_kind: str) -> List[dict]:
        out = []
        for r in raw:
            mat = r.get("material") or {}
            sup = r.get("supplier") or {}
            out.append({
                "type": gr_kind,
                "plan_id": r.get("planId") or "",
                "doc_no": r.get("grNo") or "",
                "material": mat.get("code") or "",
                "material_name": mat.get("name") or "",
                "partner": sup.get("code") or "",
                "partner_name": _ten_doi_tac(sup),
                "partner_type": _code_name((sup.get("type") or {})),
                "plan_date": str(r.get("planDate") or ""),
                "plan_qty": _so(r.get("planQty")),
                "actual_qty": _so(r.get("actualQty")),
                "status": _code_name(r.get("grStatus")),
            })
        return out

    @staticmethod
    def _norm_gi(raw: List[dict]) -> List[dict]:
        out = []
        for r in raw:
            mat = r.get("material") or {}
            sup = r.get("supplier") or {}
            out.append({
                "plan_id": r.get("planId") or "",
                "doc_no": r.get("giNo") or "",
                "material": mat.get("code") or "",
                "material_name": mat.get("name") or "",
                "partner": sup.get("code") or "",
                "partner_name": _ten_doi_tac(sup),
                "partner_type": _code_name((sup.get("type") or {})) or "?",
                "plan_date": str(r.get("planDate") or ""),
                "plan_qty": _so(r.get("planQty")),
                "actual_qty": _so(r.get("actualQty")),
                "status": _code_name(r.get("giStatus")),
            })
        return out

    @staticmethod
    def _norm_inspection(raw: List[dict]) -> List[dict]:
        out = []
        for r in raw:
            grp = r.get("goodReceiptPlan") or {}
            mat = grp.get("material") or {}
            gr_plan_type = str(grp.get("goodReceiptPlanType") or "").upper()
            mat_type = _code_name(mat.get("materialType")).upper()
            if gr_plan_type == "PURCHASE":
                qc_type = "IQC"
            elif mat_type == "FINISHED GOOD":
                qc_type = "OQC"
            else:
                qc_type = "PQC"
            out.append({
                "qc_type": qc_type,
                "doc_no": grp.get("grNo") or "",
                "material": mat.get("code") or "",
                "model": mat.get("modelCode") or "",
                "plan_date": str(grp.get("planDate") or ""),
                "qty": _so(r.get("qty")),
                "ng_qty": _so(r.get("ngQty")),
                "sample_qty": _so(r.get("sampleQty")),
                "result": _code_name(r.get("qcResult")) or "PENDING",
            })
        return out

    @staticmethod
    def _norm_pm(raw: List[dict]) -> List[dict]:
        out = []
        for r in raw:
            me = r.get("maintenanceEquipment") or {}
            eq = me.get("equipmentID") or {}
            ps = me.get("pmSchedule") or {}
            plan_d = str(r.get("pmplanDate") or "")
            act_d = str(r.get("actualPMDate") or "")
            out.append({
                "pm_no": r.get("pmNo") or "",
                "equipment": eq.get("code") or "",
                "equipment_name": eq.get("name") or "",
                "pm_type": _code_name(ps.get("pmType")),
                "pm_cycle": _code_name(ps.get("pmCycle")),
                "plan_date": plan_d,
                "actual_date": act_d,
                "done": bool(act_d),
                "on_time": bool(act_d) and bool(plan_d) and act_d <= plan_d,
                "status": _code_name(r.get("approvalStatus")),
            })
        return out

    # ---------------------------------------------------------- aggregation
    @staticmethod
    def _key(row: dict, dims: List[str]) -> tuple:
        return tuple(row.get(d, "") for d in dims)

    @staticmethod
    def _bucket(rows: List[dict], dims: List[str]) -> Dict[tuple, List[dict]]:
        for r in rows:
            r["month"] = _month(r.get("plan_date"))
            r["date"] = r.get("plan_date")
        groups: Dict[tuple, List[dict]] = {}
        for r in rows:
            groups.setdefault(tuple(r.get(d, "") for d in dims), []).append(r)
        return groups

    def _view_grgi(self, rows: List[dict], dims: List[str], allowed: List[str]) -> List[dict]:
        dims = [d for d in dims if d in allowed] or [d for d in ("type", "partner_type") if d in allowed][:1] or ["month"]
        if "month" not in dims and "date" not in dims:
            dims = dims + ["month"]
        cancelled = _cancelled_statuses()
        out = []
        for k, g in sorted(self._bucket(rows, dims).items()):
            plan, act = _tong(g, "plan_qty"), _tong(g, "actual_qty")
            # Ty le: tu va mau cung tap dong (dong thieu mot ve khong tham gia)
            both = [x for x in g if x["plan_qty"] is not None and x["actual_qty"] is not None]
            bp, ba = sum(x["plan_qty"] for x in both), sum(x["actual_qty"] for x in both)
            row = dict(zip(dims, k))
            row.update({
                "docs": len(g),
                "docs_not_received": sum(1 for x in g if _not_received(x, cancelled)),
                "plan_qty": None if plan is None else round(plan, 1),
                "actual_qty": None if act is None else round(act, 1),
                "fulfillment_pct": round(ba / bp * 100, 2) if bp else None,
            })
            if "partner" in dims:
                row["partner_name"] = self._most_frequent_name(g)
            out.append(row)
        return out

    @staticmethod
    def _most_frequent_name(rows: List[dict]) -> str:
        """B89: chon ten khac rong nhieu nhat trong nhom; ho ngau -> thu tu chu cai."""
        counts: Dict[str, int] = {}
        for r in rows:
            name = r.get("partner_name", "")
            if name:
                counts[name] = counts.get(name, 0) + 1
        if not counts:
            return ""
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


    def _view_inspection(self, rows: List[dict], dims: List[str]) -> List[dict]:
        allowed = ["qc_type", "month", "date", "model", "material", "result"]
        dims = [d for d in dims if d in allowed] or ["qc_type"]
        if "month" not in dims and "date" not in dims:
            dims = dims + ["month"]
        out = []
        for k, g in sorted(self._bucket(rows, dims).items()):
            qty, ng = _tong(g, "qty"), _tong(g, "ng_qty")
            both = [x for x in g if x["qty"] is not None and x["ng_qty"] is not None]
            bq, bn = sum(x["qty"] for x in both), sum(x["ng_qty"] for x in both)
            judged = [x for x in g if x["result"] in ("PASS", "FAIL")]
            passed = [x for x in judged if x["result"] == "PASS"]
            row = dict(zip(dims, k))
            row.update({
                "checks": len(g),
                "qty": None if qty is None else round(qty, 1),
                "ng_qty": None if ng is None else round(ng, 1),
                "ng_rate_pct": round(bn / bq * 100, 3) if bq else None,
                "pass_rate_pct": round(len(passed) / len(judged) * 100, 2) if judged else None,
            })
            out.append(row)
        return out

    def _view_pm(self, rows: List[dict], dims: List[str]) -> List[dict]:
        allowed = ["month", "date", "equipment", "pm_type", "pm_cycle", "status"]
        dims = [d for d in dims if d in allowed] or ["month"]
        out = []
        for k, g in sorted(self._bucket(rows, dims).items()):
            done = [x for x in g if x["done"]]
            on_time = [x for x in g if x["on_time"]]
            row = dict(zip(dims, k))
            row.update({
                "planned": len(g),
                "done": len(done),
                "done_rate_pct": round(len(done) / len(g) * 100, 2) if g else None,
                "on_time": len(on_time),
                "on_time_rate_pct": round(len(on_time) / len(done) * 100, 2) if done else None,
            })
            out.append(row)
        return out

    # ---------------------------------------------------------------- entry
    async def execute(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        # BAI 54 v4: plan khong con la nguon token; header moi luot MES dung o auth_plan.authorization (bao dam). Doc
        # khai bao o DAU cua chi de bao som: chua khai / hong noi TRUOC loi tham so (ThieuNhaMay...), khong chep di dau.
        auth_plan.token_nguoi_hoi()
        filters = plan.get("filters") or {}
        # B10g: thieu nha may -> ThieuNhaMay (app hoi lai), khong lui ve FAC01 = MES TEST
        from app.planner.factory_registry import routing_key_bat_buoc
        factory = routing_key_bat_buoc(filters.get("factoryCode"))
        date_from = str(filters.get("from") or "")
        date_to = str(filters.get("to") or "")
        if not date_from or not date_to:
            # Unparseable/missing range: default to the current month instead of failing.
            dau, today = gio_vn.ky_mac_dinh()
            date_from = date_from or dau.isoformat()
            date_to = date_to or today.isoformat()
            logger.info("[WH] missing time range, defaulting to current month %s..%s", date_from, date_to)
        view = str((plan.get("fixed_params") or {}).get("view") or "gr")
        gb = plan.get("group_by")
        dims = [gb] if isinstance(gb, str) else [str(x) for x in (gb or [])]
        try:
            fdef = (json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}") or {}).get(factory.upper()) or {}
        except Exception:
            fdef = {}
        # factory = routing key (TMS/FAC01_PROD/...); MES chỉ hiểu mã gốc FAC01/DJVN1.
        from app.planner.factory_registry import api_code
        mes_code = api_code(factory)
        fpk = fdef.get("factoryPks") or f"{mes_code}-6"
        common = {"factoryCode": mes_code, "factoryPks": fpk, "from": date_from, "to": date_to}
        raw = str(plan.get("raw_query") or "").lower()
        # 1B-G6b: frame scope carried in filters by the planner (DecisionEngine
        # keeps semantic params as filters); a direct plan may carry it at top
        # level or under params. When present it replaces the wording regex.
        _scope = {}
        for _src in (filters, plan.get("params") if isinstance(plan.get("params"), dict) else {}, plan):
            if isinstance(_src, dict) and isinstance(_src.get("_scope"), dict):
                _scope = _src["_scope"]
                break

        # E312-A1 / E939: a gr/gi answer depends on the type, so a missing
        # or unknown scope type asks back (CauLoi, caught by app.py) instead
        # of guessing from the question wording; checked before any MES
        # fetch. The check lives in missing_scope_type so app.py can run
        # the same gate before the lazy grid read (E939).
        _missing_type = missing_scope_type(plan)
        if _missing_type is not None:
            raise ktl.CauLoi.tu_ma("wh_hoi_loai", _missing_type)
        if view == "gr":
            purchase, production = await asyncio.gather(
                self._fetch(factory, "/gr/purchase/search", {**common, "grStatuses": GR_GI_STATUSES}),
                self._fetch(factory, "/gr/production/search", {**common, "grStatuses": GR_GI_STATUSES}),
            )
            rows = self._norm_gr(purchase, "PURCHASE") + self._norm_gr(production, "PRODUCTION")
            # Scope type was validated above, so filter on it only.
            rows = [r for r in rows if r["type"] == _scope["loai_nhap"]]
            rows, _local_fields = _apply_local_filters(rows, filters, view)
            dims = dims + [f for f in _local_fields if f not in dims]
            result = self._view_grgi(rows, dims, ["type", "month", "date", "material", "partner", "partner_type", "status"])
        elif view == "gi":
            raw_gi = await self._fetch(factory, "/gi/shipping/search", {**common, "giStatuses": GR_GI_STATUSES})
            rows = self._norm_gi(raw_gi)
            # Scope type was validated above, so filter on it only.
            rows = [r for r in rows if r["partner_type"] == _scope["loai_doi_tac"]]
            rows, _local_fields = _apply_local_filters(rows, filters, view)
            dims = dims + [f for f in _local_fields if f not in dims]
            result = self._view_grgi(rows, dims, ["partner_type", "partner", "month", "date", "material", "status"])
        elif view == "inspection":
            raw_ins = await self._fetch(factory, "/inspection/search", common)
            rows = self._norm_inspection(raw_ins)
            # Frame scope wins; the wording regex below is only the fallback
            # when the frame carries no loai_kiem_tra key (frame mode off).
            if _scope.get("loai_kiem_tra") is not None:
                rows = [r for r in rows if r["qc_type"] == _scope["loai_kiem_tra"]]
            else:
                m = re.search(r"\b(iqc|pqc|oqc)\b", raw)
                if m:
                    rows = [r for r in rows if r["qc_type"] == m.group(1).upper()]
            rows, _local_fields = _apply_local_filters(rows, filters, view)
            dims = dims + [f for f in _local_fields if f not in dims]
            result = self._view_inspection(rows, dims)
        elif view == "pm":
            raw_pm = await self._fetch(factory, "/pm-result/search", {**common, "approvalStatuses": PM_APPROVAL_STATUSES})
            rows_pm = self._norm_pm(raw_pm)
            # E46/E47: station / machine filter for bao_tri. A pm row carries
            # only an equipment code, so the caller resolves a station to its
            # machines first (shared KG resolver) and passes their codes as
            # the new dimension "equipmentCodes" (M1 puts it in the contract).
            _eq = filters.get("equipmentCodes") if isinstance(filters, dict) else None
            if isinstance(_eq, list) and _eq:
                _keep = {str(c).strip().upper() for c in _eq if str(c).strip()}
                rows_pm = [r for r in rows_pm if str(r.get("equipment") or "").strip().upper() in _keep]
            rows_pm, _local_fields = _apply_local_filters(rows_pm, filters, view)
            dims = dims + [f for f in _local_fields if f not in dims]
            result = self._view_pm(rows_pm, dims)
        else:
            raise ValueError(f"unknown wh view: {view}")

        for r in result:
            r.setdefault("factoryCode", factory)
        # GS E264: when the plan asked for the unreceived-documents metric,
        # state its total as one answer sentence (key wh_unreceived_docs in
        # khung_tra_loi); the figure comes from the docs_not_received column.
        # KHOAN-3258 V3: the asked metric is read from "metrics" OR from the
        # plan's own "frame_metrics" field (DecisionEngine carries the
        # frame's asked metrics there, since a metric the default template
        # already provides never enters "metrics", R-1BF Q3).
        _asked = [str(m) for m in (plan.get("metrics") or [])] + [str(m) for m in (plan.get("frame_metrics") or [])]
        if view in ("gr", "gi") and "unreceived_docs" in _asked:
            data_notes.ghi_cau("wh_unreceived_docs", n=sum(int(r.get("docs_not_received") or 0) for r in result))
        return result


_service: Optional[WhService] = None


def get_wh_service() -> WhService:
    global _service
    if _service is None:
        _service = WhService()
    return _service
