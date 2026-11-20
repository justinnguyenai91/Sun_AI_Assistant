"""Cac goc nhin theo thoi gian / chung tu: lich san xuat, hang ve, lich bao tri,
bien ban kiem tra.

Moi view tra ve bang PHANG voi KHOA COT KY THUAT (nhan vi/en/ko: columns.NHAN, BAI 56 v5); lop response_blocks
nhin ten entity de gan them khoi gantt / timeline, va cot "report_file" (file PDF) de client hien nut tai.

Dung chung bo goi MES cua SupplyService (phan trang, token theo nguoi dung,
tach cache theo token).
"""
from __future__ import annotations

import logging
import math
import os
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from app.adapters import supply_service as _sup
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC
from app.planner import chi_so as _cs

logger = logging.getLogger(__name__)

_sup.SCREEN_IDS.update({
    "/productionOrder/search": ("PP01010101", "user.get"),
    "/inspection/search": ("PP03010101", "user.create"),
    "/pm-result/search": ("PP04040102", "user.create"),
})

PM_APPROVAL_STATUSES = ["D018001", "D018002", "D018003", "D018004"]

# Tinh trang -> muc do (client to mau). Dung chung cot "status" (gia tri o van la chu vi: U2, vong sau).
STATUS_MAP = {
    # hang ve
    "Đang trên đường": "info", "Đã về": "ok", "Quá ETA chưa về": "danger",
    # bao tri
    "Đúng hạn": "ok", "Trễ hạn": "warning", "Chưa làm": "info", "Quá hạn chưa làm": "danger",
    # lenh san xuat
    "Chưa chạy": "info", "Đang chạy": "warning", "Tạm dừng": "neutral", "Hoàn thành": "ok", "Trễ so với kế hoạch": "danger",
    "Hoàn thành một phần": "warning", "Hết hạn": "neutral",
    # bien ban kiem tra
    "PASS": "ok", "FAIL": "danger", "NG": "danger", "PENDING": "info",
}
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
_MATERIAL_KEYS = ("material", "materialCode", "material_code")
_METRIC_KEYS = ("chi_so", "metrics", "provides")


def _plan_carriers(plan: Any) -> List[Dict[str, Any]]:
    """Dict carriers of a plan in scope order: filters, params, args, _scope, the plan itself."""
    if not isinstance(plan, dict):
        return []
    out: List[Dict[str, Any]] = []
    for src in (plan.get("filters"), plan.get("params"), plan.get("args")):
        if isinstance(src, dict):
            out.append(src)
    scope = _scope_from_plan(plan)
    if scope:
        out.append(scope)
    out.append(plan)
    return out


def _plan_material_code(plan: Any) -> str:
    """Material code named by the plan, or '' when no carrier names one."""
    for src in _plan_carriers(plan):
        for key in _MATERIAL_KEYS:
            v = src.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def _plan_has_metric(plan: Any, metric: str) -> bool:
    """True when any plan carrier lists the metric (chi_so / metrics / provides)."""
    for src in _plan_carriers(plan):
        for key in _METRIC_KEYS:
            v = src.get(key)
            if isinstance(v, str) and v.strip().lower() == metric:
                return True
            if isinstance(v, (list, tuple)) and any(isinstance(x, str) and x.strip().lower() == metric for x in v):
                return True
    return False


_PO_STATUS_VI = {"PLANNED": "Chưa chạy", "IN-PROCESSING": "Đang chạy", "COMPLETED": "Hoàn thành",
                 "PENDING": "Tạm dừng", "PARTIALLY COMPLETED": "Hoàn thành một phần",
                 "EXPIRED": "Hết hạn"}


def _code(o: Any) -> str:
    return str((o or {}).get("code") or "") if isinstance(o, dict) else ""


def _name(o: Any) -> str:
    return str((o or {}).get("name") or "") if isinstance(o, dict) else ""


def _so(v: Any, thieu: Optional[float] = None) -> Optional[float]:
    if v is None:
        return thieu
    if isinstance(v, str) and not v.strip():
        return thieu
    return _cs.so(v)


def _chia_duoc(tu: Any, mau: Any) -> bool:
    try:
        if tu is None or mau is None:
            return False
        if not (mau > 0):
            return False
        return math.isfinite(tu / mau)
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        return False


def _huu_han(x: Any) -> Optional[float]:
    try:
        return x if math.isfinite(x) else None
    except TypeError:
        return None


_NGAY_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _ngay(v: Any) -> Optional[str]:
    if not isinstance(v, str):
        return None
    s = v.strip()[:10]
    if not _NGAY_RE.match(s):
        return None
    try:
        date.fromisoformat(s)
    except ValueError:
        return None
    return s


def _dict(v: Any) -> Dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _d(v: Any) -> str:
    return str(v or "")[:10]


# MES tra gio UTC ("...Z"). Doi sang gio nha may de ca LLM lan client doc dung.
# B64-2: bo env MES_TZ_OFFSET_HOURS — ca hai nha may deu o VN, mot mui gio chung voi gio_vn
_LOCAL_TZ = gio_vn.VN


def _local_ts(v: Any) -> Optional[str]:
    s = str(v or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_LOCAL_TZ).replace(microsecond=0).isoformat()


class ViewsService:
    def __init__(self) -> None:
        self._sup = _sup.get_supply_service()

    async def _fetch(self, factory, path, params):
        return await self._sup._fetch(factory, path, params)

    # ------------------------------------------------------------ lich san xuat
    async def _schedule(self, factory, common, d_from, d_to, raw_query: str = "", scope: Any = None) -> List[Dict[str, Any]]:
        raw = await self._fetch(factory, "/productionOrder/search", {**common, "factoryPk": common["factoryPks"], "from": d_from, "to": d_to})
        now = datetime.now(timezone.utc)
        rows = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            st = _name(r.get("prodStatus")).strip().upper()
            if st in ("DELETED", "CANCELED", "CANCELLED"):
                continue
            plan = _so(r.get("planQty"))
            if "actualQty" not in r:
                actual = 0.0
            else:
                actual = _so(r.get("actualQty"), 0.0)
            status = _PO_STATUS_VI.get(st, st.title() if st else "")
            end = _local_ts(r.get("endTime"))
            # Da qua gio ket thuc ke hoach ma chua xong -> tre.
            try:
                overdue = bool(end) and datetime.fromisoformat(end) < now
            except ValueError:
                overdue = False
            if st != "COMPLETED" and overdue and actual is not None and plan is not None and actual < plan:
                status = "Trễ so với kế hoạch"
            _mid = _dict(r.get("modelId"))
            _pc = _dict(_mid.get("parentCode"))
            model = _pc if _pc else _mid
            rows.append({
                "po_no": r.get("prodOrderNo") or r.get("planId") or "",
                "lineCode": _code(r.get("line")),
                "lineName": _name(r.get("line")),
                "process": _name(r.get("process")),
                # po_model, khong "model": "model" / "modelName" la khoa chieu cua nhan_dinh._KHOA_MODEL ->
                # nhan_dinh se dat ten dong theo model, khac hanh vi truoc doi khoa (test_bai56_v5 bat bien)
                "po_model": _code(model),
                "po_model_name": _name(model),
                "lot_no": r.get("lotNo") or "",
                "planned_start": _local_ts(r.get("startTime")),
                "planned_end": end,
                "actual_start": _local_ts(r.get("actualStartTime")),
                "po_plan_qty": plan,
                "po_actual_qty": actual,
                "po_progress_percent": _huu_han(round(actual / plan * 100, 1)) if _chia_duoc(actual, plan) else None,
                "status": status,
            })
        rows.sort(key=lambda x: (x["lineCode"], str(x["planned_start"] or "")))
        # PR-SCOPE: "dang chay" comes from the frame scope (ontology dang_chay)
        # only: orders that already started in the period, even if finished
        # later. raw_query never decides this; it is kept for callers that
        # pass the question along.
        if scope is not None:
            rows = [x for x in rows if x["actual_start"]]
        return rows

    # ------------------------------------------------------------- hang ve
    async def _inbound(self, factory, common, d_from, d_to) -> List[Dict[str, Any]]:
        # from/to cua API loc theo NGAY TAO chung tu -> quet rong roi loc bang ETA.
        raw = await self._fetch(factory, "/inbound-delivery/search",
                                {**common, "from": "2022-01-01", "to": "2099-12-31"})
        today = gio_vn.hom_nay().isoformat()
        rows = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            st = _name(r.get("inboundStatus")).strip().upper()
            eta = _ngay(r.get("etaDate")) or _ngay(r.get("poEtaDate"))
            if st == "IN_TRANSIT":
                status = "Quá ETA chưa về" if eta and eta < today else "Đang trên đường"
            elif st == "ARRIVED":
                # Hang da ve: chi hien trong ky dang hoi.
                if not (eta and d_from <= eta <= d_to):
                    continue
                status = "Đã về"
            else:
                continue
            _pod = _dict(r.get("purchaseOrderDetail"))
            mat = _dict(r.get("material")) or _dict(_pod.get("material"))
            po_eta = _ngay(r.get("poEtaDate"))
            late = None
            if eta and po_eta:
                late = (date.fromisoformat(eta) - date.fromisoformat(po_eta)).days
            rows.append({
                "eta": _d(r.get("etaDate") or r.get("poEtaDate")) or None,
                "status": status,
                "material_code": _code(mat),
                "material_name": _name(mat),
                "delivery_qty": _so(r.get("deliveryQty")),
                "supplier": _code(r.get("partnerCode")),
                "inbound_no": r.get("inboundNo") or "",
                "document_no": r.get("inboundDocNo") or "",
                "po_eta": _d(r.get("poEtaDate")) or None,
                "delay_vs_po_days": late,
            })
        rows.sort(key=lambda x: (x["eta"] or "9999"))
        return rows

    # ----------------------------------------------------------- lich bao tri
    async def _pm_schedule(self, factory, common, d_from, d_to) -> List[Dict[str, Any]]:
        raw = await self._fetch(factory, "/pm-result/search",
                                {**common, "from": d_from, "to": d_to, "approvalStatuses": PM_APPROVAL_STATUSES})
        today = gio_vn.hom_nay().isoformat()
        rows = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            me = _dict(r.get("maintenanceEquipment"))
            eq = _dict(me.get("equipmentID"))
            ps = _dict(me.get("pmSchedule"))
            _plan, _act = _ngay(r.get("pmplanDate")), _ngay(r.get("actualPMDate"))
            plan_d, act_d = _d(r.get("pmplanDate")), _d(r.get("actualPMDate"))
            if act_d:
                status = "Đúng hạn" if (_plan and _act and _act <= _plan) else "Trễ hạn"
            else:
                status = "Quá hạn chưa làm" if (_plan and _plan < today) else "Chưa làm"
            rows.append({
                "planned_date": plan_d or None,
                "done_date": act_d or None,
                "status": status,
                "equipment": _code(eq),
                "equipment_name": _name(eq),
                "pm_type": _name(ps.get("pmType")),
                "pm_cycle": _name(ps.get("pmCycle")),
                "pm_no": r.get("pmNo") or "",
            })
        rows.sort(key=lambda x: (x["planned_date"] or "9999"))
        return rows

    # ----------------------------------------------------- bien ban kiem tra
    async def _reports(self, factory, common, d_from, d_to, raw_query: str) -> List[Dict[str, Any]]:
        raw = await self._fetch(factory, "/inspection/search", {**common, "from": d_from, "to": d_to})
        rows = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            files = r.get("attachedFiles")
            if not isinstance(files, list):
                continue
            if not files:
                continue
            grp = _dict(r.get("goodReceiptPlan"))
            mat = _dict(grp.get("material"))
            gtype = str(grp.get("goodReceiptPlanType") or "").upper()
            mtype = _name(mat.get("materialType")).strip().upper()
            kind = "IQC" if gtype == "PURCHASE" else ("OQC" if "FINISHED" in mtype else "PQC")
            for f in files:
                if not isinstance(f, dict):
                    continue
                _rp = f.get("relativePath")
                if not isinstance(_rp, str) or not _rp.strip():
                    continue
                path = str(_rp or "")
                if not path:
                    continue
                lot, ng = _so(r.get("qty")), _so(r.get("ngQty"))
                rows.append({
                    # Ngay nhap hang (MES loc from/to theo ngay nay); ngay SX la cua NCC, co the rat cu.
                    "receipt_date": _d(grp.get("planDate")) or None,
                    "production_date": _d(r.get("productionDate")) or None,
                    "inspection_type": kind,
                    "receipt_no": grp.get("grNo") or "",
                    "material_code": _code(mat),
                    "material_name": _name(mat),
                    "result": _name(r.get("qcResult")) or "PENDING",
                    "lot_qty": lot,
                    "sample_qty": _so(r.get("sampleQty")),
                    "ng_qty": ng,
                    # Cung cong thuc voi thong ke IQC (wh_service): NG / SL lo.
                    "ng_percent": _huu_han(round(ng / lot * 100, 3)) if _chia_duoc(ng, lot) else None,
                    "action": _name(r.get("action")),
                    # Tai qua Sun (MES tra link IP noi bo ma trinh duyet co the khong vao duoc).
                    "report_file": {
                        "name": f.get("fileName") or path.rsplit("/", 1)[-1],
                        "url": "/files/mes?factory=%s&path=%s" % (quote(factory), quote(path, safe="")),
                        "mime": f.get("contentType") or "application/pdf",
                        "auth": "bearer",
                    },
                })
        # Loc theo loai kiem tra neu nguoi dung noi ro
        low = (raw_query or "").lower()
        for k in ("iqc", "oqc", "pqc"):
            if k in low:
                rows = [x for x in rows if x["inspection_type"].lower() == k]
                break
        rows.sort(key=lambda x: str(x["receipt_date"] or ""), reverse=True)
        return rows

    async def _production_dates(self, factory, common, d_from, d_to, material_code: str) -> List[Dict[str, Any]]:
        # GS E773: production date of one material, read from the same
        # /inspection/search fetch as _reports but WITHOUT the attachedFiles
        # requirement (a report with no file still proves a production date).
        # Only IQC rows (goodReceiptPlanType PURCHASE) carry a supplier
        # production date (docs/api-mes-da-cung-cap.md:77); PQC/OQC rows are
        # production plans, so they are not read here.
        raw = await self._fetch(factory, "/inspection/search", {**common, "from": d_from, "to": d_to})
        wanted = str(material_code or "").strip().upper()
        rows = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            grp = _dict(r.get("goodReceiptPlan"))
            if str(grp.get("goodReceiptPlanType") or "").strip().upper() != "PURCHASE":
                continue
            mat = _dict(grp.get("material"))
            if str(_code(mat) or "").strip().upper() != wanted:
                continue
            pdate = _d(r.get("productionDate")) or None
            rows.append({
                "material_code": _code(mat),
                "material_name": _name(mat),
                "production_date": pdate,
                "production_date_note": "" if pdate else "khong co ngay SX",
                "receipt_date": _d(grp.get("planDate")) or None,
                "receipt_no": grp.get("grNo") or "",
                "inspection_type": "IQC",
            })
        rows.sort(key=lambda x: str(x["receipt_date"] or ""), reverse=True)
        if not rows:
            from app.adapters import data_notes
            data_notes.mark_note(
                "Không có biên bản IQC của mã %s trong kỳ." % wanted,
                "There is no IQC inspection report for material %s in the period." % wanted,
                "%s \uc790\uc7ac\uc758 IQC \uac80\uc0ac \ubcf4\uace0\uc11c\uac00 \ud574\ub2f9 \uae30\uac04\uc5d0 \uc5c6\uc2b5\ub2c8\ub2e4." % wanted,
            )
        return rows

    # ----------------------------------------------------------------- entry
    async def execute(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        # BAI 54 v4: khong chep token nguoi hoi vao _REQ_TOKEN cua supply nua; header MES dung o auth_plan.authorization
        # (bao dam). Doc khai bao o dau cua chi de bao som (chua khai / hong truoc loi tham so).
        from app.adapters import auth_plan
        auth_plan.token_nguoi_hoi()
        f = plan.get("filters") or {}
        # B10g: thieu nha may -> ThieuNhaMay (app hoi lai), khong lui ve FAC01 = MES TEST
        from app.planner.factory_registry import routing_key_bat_buoc
        factory = routing_key_bat_buoc(f.get("factoryCode"))
        dau, hn = gio_vn.ky_mac_dinh()
        d_from = str(f.get("from") or dau.isoformat())[:10]
        d_to = str(f.get("to") or hn.isoformat())[:10]
        from app.planner.factory_registry import api_code
        import json as _json
        import os as _os

        try:
            fdef = (_json.loads(_os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}") or {}).get(factory.upper()) or {}
        except Exception:
            fdef = {}
        mes_code = api_code(factory)
        common = {"factoryCode": mes_code, "factoryPks": fdef.get("factoryPks") or f"{mes_code}-6"}
        view = str((plan.get("fixed_params") or {}).get("view") or "")
        if view == "schedule":
            rows = await self._schedule(factory, common, d_from, d_to, str(plan.get("raw_query") or ""),
                                  _scope_from_plan(plan).get("dang_chay"))
        elif view == "inbound":
            rows = await self._inbound(factory, common, d_from, d_to)
        elif view == "pm_schedule":
            rows = await self._pm_schedule(factory, common, d_from, d_to)
            # E46/E47: same station / machine filter as bao_tri (wh_service pm
            # view): a schedule row carries only an equipment code, so the
            # caller passes the KG-resolved codes as "equipmentCodes".
            _eq = f.get("equipmentCodes") if isinstance(f, dict) else None
            if isinstance(_eq, list) and _eq:
                _keep = {str(c).strip().upper() for c in _eq if str(c).strip()}
                rows = [r for r in rows if str(r.get("equipment") or "").strip().upper() in _keep]
        elif view == "reports":
            _mat = _plan_material_code(plan)
            if _mat and _plan_has_metric(plan, "production_date"):
                rows = await self._production_dates(factory, common, d_from, d_to, _mat)
            else:
                rows = await self._reports(factory, common, d_from, d_to, str(plan.get("raw_query") or ""))
        else:
            rows = []
        logger.info("[VIEWS] %s %s %s..%s -> %d dong", view, factory, d_from, d_to, len(rows))
        for r in rows:
            r.setdefault("factoryCode", factory)
        return rows


_service: Optional[ViewsService] = None


def get_views_service() -> ViewsService:
    global _service
    if _service is None:
        _service = ViewsService()
    return _service
