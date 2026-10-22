"""Chuan hoa cau tra loi thanh danh sach KHOI HIEN THI (response_version 2).

Truoc day client phai tu doan: co chat_text thi in chu, co planner_result.data
thi ve bang, decision.viz == "chart" thi ve bieu do... Frontend rieng cua Sun
doan duoc vi viet cung luc, nhung widget trong MES la mot ung dung khac va da
tung hien sai (hoi ve bieu do thi nhan huong dan Excel).

Nay moi response kem `blocks`: danh sach co thu tu, moi khoi mot `type` ro rang.
Client chi can duyet tu tren xuong va ve theo `type`; gap `type` chua biet thi
bo qua (tuong thich ve sau khi Sun them loai khoi moi). Vi vay (B106) y nghia cau tra loi luon doc duoc tu RIENG
cac khoi `text`; khoi khac chi tang cuong — xem bao_dam_khoi_text.

Cac truong cu (chat_text, planner_result, decision...) van giu nguyen.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

RESPONSE_VERSION = 2

# Nhan hien thi cho cac cot ky thuat thuong gap (cot da la tieng Viet thi giu nguyen).
_LABELS_VI = {
    "lineCode": "Mã line", "lineName": "Tên line", "line": "Line",
    "month": "Tháng", "date": "Ngày", "week": "Tuần", "shift": "Ca",
    "model": "Model", "modelCode": "Mã model", "process": "Công đoạn",
    "equipment": "Mã máy", "equipment_name": "Tên máy",
    "totalPlanQty": "Kế hoạch", "totalActualQty": "Thực tế", "totalDefectQty": "Lỗi",
    "avgTactTime": "Tact TB (giây)", "orderCount": "Số lệnh",
    "defect_count": "Số lỗi", "defect_percent": "Tỷ lệ lỗi %", "actual_production_qty": "Sản lượng",
    "work_minutes": "Thời gian làm việc (phút)", "loss_minutes": "Thời gian dừng (phút)",
    "operating_minutes": "Thời gian vận hành (phút)", "work_days": "Số ngày làm việc",
    "oa_pct": "OA %", "op_pct": "OP %", "oq_pct": "OQ %", "oee_pct": "OEE %",
    "availability_pct": "OA %", "actual_qty": "Thực tế", "plan_qty": "Kế hoạch",
    "ideal_minutes": "Thời gian chuẩn (phút)", "loss_count": "Số lần dừng",
    "productionStatusLabels": "Trạng thái", "processTypeLabels": "Loại công đoạn",
    "factoryCode": "Nhà máy",
    "plan_attainment_percent": "Tỷ lệ đạt %", "yield_percent": "Chất lượng %",
    "actualQty": "Thực tế", "planQty": "Kế hoạch", "defectQty": "Lỗi",
    # B11b2: hoi sau (nghi pham xep hang + lich / nhan luc)
    "rank": "Hạng", "suspect_type": "Loại", "code": "Mã", "score": "Điểm (tỷ lệ kỳ − nền)",
    "period_rate": "Tỷ lệ kỳ xét", "baseline_rate": "Tỷ lệ nền", "ratio": "Hệ số (kỳ / nền)",
    "period_qty": "Số kỳ xét", "baseline_qty": "Số nền", "unit": "Đơn vị", "enough_sample": "Đủ mẫu",
    "reached_from_line": "Nối tới line (đồ thị)", "evidence_edges": "Số cạnh bằng chứng",
    "window": "Cửa sổ", "days": "Số ngày", "days_with_calendar": "Ngày có lịch",
    "days_without_calendar": "Ngày không lịch", "plan_minutes_avg": "Phút KH TB / ngày có lịch",
    "overtime_minutes_avg": "Tăng ca TB (phút) / ngày có lịch", "shifts": "Ca",
    "staffed_days": "Ngày có người trực", "headcount_avg": "Người trực TB / ngày có trực",
    "staffing_coverage": "Độ phủ người trực (0–1)", "output_qty": "Sản lượng",
    # B89: bang nhap/xuat kho gom theo doi tac
    "partner": "Mã đối tác", "partner_name": "Tên đối tác",
}

# Nhan tieng Anh (nguoi hoi bang tieng Anh / Han). Thieu thi dung chinh khoa.
_LABELS_EN = {
    "lineCode": "Line", "lineName": "Line name", "line": "Line",
    "month": "Month", "date": "Date", "week": "Week", "shift": "Shift",
    "model": "Model", "modelCode": "Model code", "process": "Process",
    "equipment": "Machine", "equipment_name": "Machine name",
    "totalPlanQty": "Plan", "totalActualQty": "Actual", "totalDefectQty": "Defects",
    "avgTactTime": "Avg tact (s)", "orderCount": "Orders",
    "defect_count": "Defects", "defect_percent": "Defect %", "actual_production_qty": "Output",
    "work_minutes": "Working time (min)", "loss_minutes": "Downtime (min)",
    "operating_minutes": "Operating time (min)", "work_days": "Working days",
    "oa_pct": "OA %", "op_pct": "OP %", "oq_pct": "OQ %", "oee_pct": "OEE %",
    "availability_pct": "OA %", "actual_qty": "Actual", "plan_qty": "Plan",
    "ideal_minutes": "Standard time (min)", "loss_count": "Stops",
    "productionStatusLabels": "Status", "processTypeLabels": "Process type",
    "factoryCode": "Factory",
    "plan_attainment_percent": "Achievement %", "yield_percent": "Yield %",
    "actualQty": "Actual", "planQty": "Plan", "defectQty": "Defects",
    "rank": "Rank", "suspect_type": "Type", "code": "Code", "score": "Score (period − baseline rate)",
    "period_rate": "Period rate", "baseline_rate": "Baseline rate", "ratio": "Ratio (period / baseline)",
    "period_qty": "Period qty", "baseline_qty": "Baseline qty", "unit": "Unit", "enough_sample": "Enough sample",
    "reached_from_line": "Linked to line (graph)", "evidence_edges": "Evidence edges",
    "window": "Window", "days": "Days", "days_with_calendar": "Days with calendar",
    "days_without_calendar": "Days without calendar", "plan_minutes_avg": "Avg planned min / calendar day",
    "overtime_minutes_avg": "Avg overtime min / calendar day", "shifts": "Shifts",
    "staffed_days": "Staffed days", "headcount_avg": "Avg headcount / staffed day",
    "staffing_coverage": "Staffing coverage (0–1)", "output_qty": "Output",
    "partner": "Partner code", "partner_name": "Partner name",
}


def column_label(key: str, locale: str = "vi") -> str:
    """Nhan hien thi cua mot cot theo ngon ngu nguoi hoi."""
    if str(locale or "vi").lower().startswith("vi"):
        return _LABELS_VI.get(key, key)
    return _LABELS_EN.get(key) or _LABELS_VI.get(key, key)

# Cot mang y nghia TRANG THAI -> client to mau theo muc do.
_STATUS_COLUMNS = {
    "Kết luận": {"Đủ": "ok", "Đủ nếu hàng về đúng hẹn": "warning", "Thiếu": "danger"},
}

# Cot "Tình trạng" / "Kết quả" cua cac view lich (views_service) — map lay tu service.
def _views_status_map() -> Dict[str, str]:
    try:
        from app.adapters.views_service import STATUS_MAP
        return STATUS_MAP
    except Exception:
        return {}


_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_PCT_STR_RE = re.compile(r"^-?\d+(?:\.\d+)?%$")


def _column_type(key: str, values: List[Any]) -> str:
    if key in _STATUS_COLUMNS:
        return "status"
    k = key.lower()
    sample = [v for v in values if v not in (None, "")][:50]
    if sample and all(isinstance(v, dict) and v.get("url") for v in sample):
        return "file"
    if key in ("Tình trạng", "Kết quả") and sample and all(isinstance(v, str) for v in sample):
        smap = _views_status_map()
        if all(v in smap for v in sample):
            return "status"
    if "%" in key or k.endswith("_pct") or k.endswith("percent"):
        return "percent"
    if sample and all(isinstance(v, str) and _PCT_STR_RE.match(v.strip()) for v in sample):
        return "percent"
    if sample and all(isinstance(v, (list, tuple)) for v in sample):
        return "list"
    if sample and all(isinstance(v, bool) for v in sample):
        return "boolean"
    if sample and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in sample):
        return "number"
    if sample and all(isinstance(v, str) and _MONTH_RE.match(v) for v in sample):
        return "month"
    if sample and all(isinstance(v, str) and _DATETIME_RE.match(v) for v in sample):
        return "datetime"
    if sample and all(isinstance(v, str) and _DATE_RE.match(v) for v in sample):
        return "date"
    return "text"


def _to_number(v: Any) -> Any:
    if isinstance(v, str) and _PCT_STR_RE.match(v.strip()):
        try:
            return float(v.strip().rstrip("%"))
        except ValueError:
            return v
    return v


def _table_block(rows: List[dict], block_id: str, locale: str = "vi") -> Dict[str, Any]:
    keys: List[str] = []
    for r in rows:
        for k in r.keys():
            if k not in keys:
                keys.append(k)
    columns = []
    for k in keys:
        vals = [r.get(k) for r in rows]
        ctype = _column_type(k, vals)
        col: Dict[str, Any] = {
            "key": k,
            "label": column_label(k, locale),
            "type": ctype,
            "align": "right" if ctype in ("number", "percent") else "left",
        }
        # Cot chi co mot gia tri giong nhau cho moi dong (vd. nha may) -> an mac dinh.
        distinct = {str(v) for v in vals}
        if k in ("factoryCode", "factory_code", "Nguồn nhu cầu") and len(distinct) <= 1:
            col["hidden"] = True
        if ctype == "status":
            if k in _STATUS_COLUMNS:
                col["status_map"] = _STATUS_COLUMNS[k]
            else:
                smap = _views_status_map()
                col["status_map"] = {v: smap[v] for v in sorted(distinct) if v in smap}
        columns.append(col)
    pct_keys = {c["key"] for c in columns if c["type"] == "percent"}
    out_rows = [{k: (_to_number(v) if k in pct_keys else v) for k, v in r.items()} for r in rows]
    return {"type": "table", "id": block_id, "columns": columns, "rows": out_rows, "total_rows": len(out_rows)}


# ---------------------------------------------------------------- gantt / timeline
def _gantt_block(rows: List[dict]) -> Optional[Dict[str, Any]]:
    if not rows or "Bắt đầu KH" not in rows[0] or "Kết thúc KH" not in rows[0]:
        return None
    if not any(r.get("Bắt đầu KH") and r.get("Kết thúc KH") for r in rows):
        return None
    return {"type": "gantt", "id": "g1", "data_ref": "t1",
            "row_key": "lineCode", "row_label": "lineName",
            "bar_label": "Lệnh SX", "bar_detail": ["Model", "Kế hoạch", "Thực tế"],
            "start": "Bắt đầu KH", "end": "Kết thúc KH",
            "actual_start": "Bắt đầu thực tế",
            "progress": "Tiến độ %", "status": "Tình trạng",
            "status_map": _views_status_map()}


def _timeline_block(entity: str, rows: List[dict]) -> Optional[Dict[str, Any]]:
    if not rows:
        return None
    first = rows[0]
    if entity == "inbound_delivery" and "ETA" in first:
        return {"type": "timeline", "id": "tl1", "data_ref": "t1",
                "date": "ETA", "secondary_date": "ETA theo PO",
                "title": "Tên vật tư", "subtitle": "Mã vật tư",
                "detail": ["Số lượng", "Nhà cung cấp", "Số inbound"],
                "group": "Nhà cung cấp", "status": "Tình trạng",
                "status_map": _views_status_map(), "today_marker": True}
    if entity == "maintenance_schedule" and "Ngày kế hoạch" in first:
        return {"type": "timeline", "id": "tl1", "data_ref": "t1",
                "date": "Ngày kế hoạch", "secondary_date": "Ngày thực hiện",
                "title": "Tên máy", "subtitle": "Mã máy",
                "detail": ["Loại PM", "Chu kỳ", "Số PM"],
                "group": "Mã máy", "status": "Tình trạng",
                "status_map": _views_status_map(), "today_marker": True}
    return None


# ---------------------------------------------------------------- heatmap
# Bang dai "doi tuong x thoi gian" (line x ngay, may x ca...) -> xem duoc dang ban do nhiet.
_HM_OBJECT = {"lineCode": "lineName", "line": None, "equipment": "equipment_name",
              "model": None, "modelCode": None, "process": None}
_HM_TIME = ("date", "month", "week", "shift")


def _heatmap_block(table: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    rows = table["rows"]
    if len(rows) < 4:
        return None
    cols = {c["key"]: c for c in table["columns"]}
    objs = [k for k in _HM_OBJECT if k in cols]
    times = [k for k in _HM_TIME if k in cols]
    # Bang theo ngay thuong kem cot thang/tuan suy ra tu ngay -> khong phai chieu rieng.
    if "date" in times:
        times = [k for k in times if k not in ("month", "week")]
    if len(objs) != 1 or len(times) != 1:
        return None
    y, x = objs[0], times[0]
    ys = {str(r.get(y)) for r in rows}
    xs = {str(r.get(x)) for r in rows}
    if len(ys) < 2 or len(xs) < 2:
        return None
    if len({(str(r.get(y)), str(r.get(x))) for r in rows}) != len(rows):
        return None  # con chieu khac chua gom -> o bi trung
    measures = [c for c in table["columns"]
                if c["type"] in ("percent", "number") and c["key"] not in (x, y) and not c.get("hidden")]
    if not measures:
        return None
    # Uu tien cot % (OEE, ty le loi): to mau theo nguong de doc hon so tuyet doi.
    pct = [c for c in measures if c["type"] == "percent"]
    # B65-3b: cot uu tien va chieu tot lay tu so chi so (config/danh_gia.yaml), khong danh sach / regex rieng
    from app.planner import chi_so as _cs

    def _muc(key: Any) -> Dict[str, Any]:
        return _cs.SO.get(_cs.chi_so_cua_cot(key) or "") or {}

    preferred = next((c for c in pct if _muc(c["key"]).get("heatmap_uu_tien")), None)
    value = preferred or (pct[0] if pct else measures[0])
    return {"type": "heatmap", "id": "h1", "data_ref": "t1",
            "x": x, "y": y, "y_label": _HM_OBJECT.get(y) if _HM_OBJECT.get(y) in cols else None,
            "value": value["key"], "value_type": value["type"],
            "value_options": [c["key"] for c in measures],
            # cang thap cang tot (chieu thap_tot trong so: loi, dung may...) -> client dao thang mau; cot khong co
            # trong so -> False (khong doan chieu theo ten cot)
            "lower_is_better": _cs.chieu_cot(value["key"]) == "thap_tot"}


# ---------------------------------------------------------------- link sang MES
_DEFAULT_WEB_BASE = {
    "TMS": "http://192.168.1.49", "DJVN": "http://192.168.1.49",
    "FAC01_PROD": "http://192.168.1.49", "DJVN1_PROD": "http://192.168.1.49",
    "FAC01_CLOUD": "http://113.161.32.179:9080", "DJVN1_CLOUD": "http://113.161.32.179:9080",
    "FAC01": "http://113.161.32.179:9080", "DJVN1": "http://113.161.32.179:9080",
    "FAC01_TEST": "http://113.161.32.179:9080", "DJVN1_TEST": "http://113.161.32.179:9080",
}

# entity -> [(ma man hinh MES, nhan)]. Ma da doi chieu voi bang route cua MES FE.
_DEFAULT_SCREENS = {
    "production": [("PP01010101", "Lệnh sản xuất")],
    "production_schedule": [("PP01010101", "Lệnh sản xuất")],
    "defect": [("PP03020304", "Lỗi công đoạn")],
    "material_demand": [("PP01020101", "Kế hoạch nhu cầu")],
    "goods_receipt": [("PP01020103", "Nhập kho")],
    "goods_issue": [("PP01020104", "Xuất kho")],
    "loss_time": [("PP04010201", "Dừng máy"), ("PP02030101", "Kết quả sản xuất theo line")],
    "oee": [("PP02030101", "Kết quả sản xuất theo line"), ("MD01010203", "Lịch làm việc")],
    "inspection": [("PP03010101", "Kiểm tra chất lượng")],
    "inspection_report": [("PP03010101", "Kiểm tra chất lượng")],
    "maintenance": [("PP04040102", "Kết quả bảo trì")],
    "maintenance_schedule": [("PP04040102", "Kết quả bảo trì")],
    "inventory": [("PP05010103", "Báo cáo tồn kho"), ("PP05010102", "Tồn trên line"),
                  ("PP05010106", "Tồn ở nhà cung cấp")],
    "material_coverage": [("PP01020101", "Kế hoạch nhu cầu"), ("PP05010103", "Báo cáo tồn kho"),
                          ("MM01010601", "Hàng đang về (Inbound)")],
    "inbound_delivery": [("MM01010601", "Hàng đang về (Inbound)")],
}


def _json_env(name: str) -> Dict[str, Any]:
    try:
        v = json.loads(os.getenv(name) or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _link_block(entity: str, factory: str) -> Optional[Dict[str, Any]]:
    if not entity or not factory:
        return None
    screens = _DEFAULT_SCREENS.get(entity)
    override = _json_env("MES_SCREEN_LINKS").get(entity)  # {"entity": [["PP..","Nhan"], ...]}
    if isinstance(override, list):
        screens = [tuple(x) for x in override if isinstance(x, (list, tuple)) and len(x) == 2]
    if not screens:
        return None
    fk = factory.upper()
    base = str(_json_env("MES_WEB_BASE_URLS").get(fk) or _DEFAULT_WEB_BASE.get(fk) or "").rstrip("/")
    fpk = str((_json_env("MES_FACTORY_DEFAULT_PARAMS").get(fk) or {}).get("factoryPks") or "")
    if not fpk:
        from app.planner.factory_registry import api_code
        fpk = "DJVN1-13" if api_code(fk) == "DJVN1" else "FAC01-6"
    items = []
    for code, label in screens:
        path = f"/pages/{code}?factory={fpk}"
        items.append({"label": f"Mở trên MES: {label}", "screen": code, "factory": fpk,
                      "path": path, "url": f"{base}{path}" if base else None, "target": "mes"})
    return {"type": "link", "items": items}


def _coverage_kpi(rows: List[dict]) -> Optional[Dict[str, Any]]:
    if not rows or "Kết luận" not in rows[0]:
        return None
    total = len(rows)
    ok = sum(1 for r in rows if r.get("Kết luận") == "Đủ")
    wait = sum(1 for r in rows if r.get("Kết luận") == "Đủ nếu hàng về đúng hẹn")
    bad = sum(1 for r in rows if r.get("Kết luận") == "Thiếu")
    return {"type": "kpi", "items": [
        {"label": "Tổng mã vật tư", "value": total, "unit": "mã", "status": "neutral"},
        {"label": "Đủ", "value": ok, "unit": "mã", "status": "ok"},
        {"label": "Đủ nếu hàng về đúng hẹn", "value": wait, "unit": "mã", "status": "warning"},
        {"label": "Thiếu, phải mua thêm", "value": bad, "unit": "mã", "status": "danger" if bad else "ok"},
    ]}


def _suggestions(entity: str, rows: List[dict], viz: str, locale: str) -> List[Dict[str, str]]:
    """Cau hoi goi y tiep theo — chi goi y nhung gi Sun THUC SU tra loi duoc."""
    if not str(locale or "vi").lower().startswith("vi"):
        return []
    out: List[Dict[str, str]] = []
    cols = set(rows[0].keys()) if rows else set()
    if rows and viz != "chart" and any(k in cols for k in ("lineCode", "line", "month", "date")):
        out.append({"label": "Vẽ biểu đồ cột", "query": "vẽ biểu đồ cột dựa theo dữ liệu trên"})
    if rows:
        out.append({"label": "Phân tích kỹ hơn", "query": "phân tích kỹ hơn giúp mình"})
    if entity == "production":
        out.append({"label": "Tỷ lệ lỗi cùng kỳ", "query": "tỷ lệ lỗi theo line cùng kỳ"})
        out.append({"label": "OEE cùng kỳ", "query": "OEE theo line cùng kỳ"})
    return out[:4]


# B11b2: thu tu va tieu de cac bang hoi sau (section do hoi_sau_service gan)
ROOT_CAUSE_SECTIONS = (
    ("nghi_pham_loi", "suspects", "Nghi phạm lỗi sản phẩm", "Product defect suspects"),
    ("nghi_pham_linh_kien", "suspects", "Nghi phạm linh kiện (đơn vị vật tư, xếp riêng)",
     "Part / material suspects (material units, ranked separately)"),
    ("nghi_pham_dung", "suspects", "Nghi phạm dừng máy", "Downtime suspects"),
    ("lich_nhan_luc", "calendar_workforce", "Lịch làm việc / nhân lực (kỳ xét so với nền)",
     "Work calendar / workforce (period vs baseline)"),
)


def _root_cause_tables(rows: List[dict], locale: str = "vi") -> List[Dict[str, Any]]:
    vi = str(locale or "vi").lower().startswith("vi")
    out: List[Dict[str, Any]] = []
    for sec, role, t_vi, t_en in ROOT_CAUSE_SECTIONS:
        part = [{k: v for k, v in r.items() if k != "section"} for r in rows if r.get("section") == sec]
        if not part:
            continue  # bang rong: hoi_sau_service da ghi chu "khong co nghi pham", khong ve bang 0 dong
        b = _table_block(part, "t%d" % (len(out) + 1), locale)
        b["title"] = t_vi if vi else t_en
        b["role"] = role
        out.append(b)
    return out


# B10b-2c: truy vet = nhieu bang khac cot (nhan SP / PO / line-model / nhan VT / vat tu / NCC) trong mot danh sach dong
# (cot section, truy_vet_service). Thu tu theo chuoi nguoc; chieu xuoi chi co mot phan cac section.
# Nhan cot rieng cua bang truy vet (khong dua vao _LABELS_*: khoa nhu material_code / lot_no co o bang khac, doi nhan
# chung se doi ca bang do)
_TRACE_LABELS_VI = {
    "po_code": "PO", "po_name": "Tên PO", "label_code": "Mã nhãn", "lot_no": "Lô", "node_state": "Trạng thái",
    "label_date": "Ngày nhãn", "label_count": "Số nhãn VT", "issue_count": "Số lượt xuất",
    "first_date": "Ngày đầu", "last_date": "Ngày cuối", "certainty": "Độ chắc", "dim_kind": "Loại",
    "dim_code": "Mã", "dim_name": "Tên", "material_code": "Mã vật tư", "material_name": "Tên vật tư",
    "supplier_code": "Mã NCC", "supplier_name": "Tên NCC", "gr_rows": "Số dòng nhập mua",
}
_TRACE_LABELS_EN = {
    "po_code": "PO", "po_name": "PO name", "label_code": "Label", "lot_no": "Lot", "node_state": "State",
    "label_date": "Label date", "label_count": "Material labels", "issue_count": "Issue events",
    "first_date": "First date", "last_date": "Last date", "certainty": "Certainty", "dim_kind": "Type",
    "dim_code": "Code", "dim_name": "Name", "material_code": "Material", "material_name": "Material name",
    "supplier_code": "Supplier", "supplier_name": "Supplier name", "gr_rows": "Purchase receipt rows",
}
TRACE_SECTIONS = (
    ("truy_vet_nhan_sp", "Nhãn sản phẩm", "Product labels"),
    ("truy_vet_po", "Lệnh sản xuất (PO)", "Production orders (PO)"),
    ("truy_vet_line_model", "Line / model của PO", "Line / model of the PO"),
    ("truy_vet_nhan_vt", "Nhãn vật tư / lô đã xuất cho PO (có thể đã dùng)",
     "Material labels / lots issued to the PO (may have been used)"),
    ("truy_vet_vat_tu", "Vật tư", "Materials"),
    ("truy_vet_ncc", "NCC theo vật tư (không biết lô nào)", "Suppliers by material (lot unknown)"),
)


# MUSE-C5: tieu de trung tinh cho bang nhan VT chieu XUOI (khong phai "da xuat cho PO").
# TRACE_SECTIONS giu nguyen (test khac doc); chi doi tieu de luc ve bang theo cot certainty.
_TRUY_VET_NHAN_VT_NEUTRAL_VI = "Nhãn vật tư / lô"
_TRUY_VET_NHAN_VT_NEUTRAL_EN = "Material labels / lots"


def _truy_vet_nhan_vt_title(rows: List[Any], vi: bool) -> Optional[str]:
    """Tieu de bang truy_vet_nhan_vt theo cot certainty; None = giu tieu de cu.

    - Tra ve tieu de trung tinh khi moi dong deu "thang" (hoac khong co certainty).
    - Tra ve None (giu cu) khi: import loi, co dong qua_po / la / sai kieu, khong phai dict.
    """
    try:
        from app.adapters.truy_vet_service import DO_CHAC_EN, DO_CHAC_VI
    except Exception:
        return None
    try:
        thang = {DO_CHAC_VI.get("thang"), DO_CHAC_EN.get("thang"), "thang"}
    except Exception:
        return None
    try:
        for r in rows:
            c = r.get("certainty")
            if c is None:
                continue
            if not isinstance(c, str):
                return None
            if not c.strip():
                continue
            if c.strip() in thang:
                continue
            return None
    except Exception:
        return None
    return _TRUY_VET_NHAN_VT_NEUTRAL_VI if vi else _TRUY_VET_NHAN_VT_NEUTRAL_EN


def _truy_vet_tables(rows: List[dict], locale: str = "vi") -> List[Dict[str, Any]]:
    vi = str(locale or "vi").lower().startswith("vi")
    out: List[Dict[str, Any]] = []
    for sec, t_vi, t_en in TRACE_SECTIONS:
        part = [{k: v for k, v in r.items() if k != "section"} for r in rows if r.get("section") == sec]
        if not part:
            continue  # buoc khong co nut: cau tra loi da noi, khong ve bang 0 dong
        b = _table_block(part, "t%d" % (len(out) + 1), locale)
        for c in b["columns"]:
            c["label"] = (_TRACE_LABELS_VI if vi else _TRACE_LABELS_EN).get(c["key"], c["label"])
        b["title"] = t_vi if vi else t_en
        if sec == "truy_vet_nhan_vt":
            # MUSE-C5: bang nhan VT chieu XUOI (dong khong certainty / toan "thang") -> tieu de trung tinh.
            # part la cac dong cua bang nay (da bo cot section); dong khong phai dict da vang o dong loc
            # part nhu cu nen o day khong them loi vang moi.
            t_rieng = _truy_vet_nhan_vt_title(part, vi)
            if t_rieng is not None:
                b["title"] = t_rieng
        b["role"] = "trace"
        out.append(b)
    return out


# ---- B54a1: block source chuan (nguon, ngay ban sao / gio lay, pham vi, cach tinh, do phu) ----
# Chi cac khoa bo loc pham vi nay duoc chep ra block; token / userId / khoa la khong bao gio lot ra ngoai.
_SCOPE_KEYS = ("lineCode", "lineCodes", "lineName", "modelCode", "modelCodes",
               "processCode", "processCodes", "processTypes")
_SCOPE_MAX_LEN = 100     # ma line/model that ngan; chuoi dai bat thuong la rac -> cat
_SCOPE_MAX_ITEMS = 50
_ONTOLOGY_METRICS: Optional[Dict[str, Any]] = None


def _clean_scope_str(v: Any) -> Optional[str]:
    import unicodedata
    if isinstance(v, bool) or not isinstance(v, (str, int)):
        return None
    out = []
    for ch in str(v):
        cat = unicodedata.category(ch)
        # dieu khien / vo hinh (ZWSP) / surrogate le (lam vo ma hoa UTF-8 cua JSONResponse) -> bo
        if cat in ("Cc", "Cf", "Cs"):
            continue
        out.append(" " if cat.startswith("Z") else ch)   # NBSP va khoang trang la -> dau cach thuong
    s = " ".join("".join(out).split())
    return s[:_SCOPE_MAX_LEN] or None


def _source_scope(filters: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    scope: Dict[str, Any] = {}
    for k in _SCOPE_KEYS:
        v = filters.get(k)
        if isinstance(v, (list, tuple)):
            items = [c for c in (_clean_scope_str(x) for x in list(v)[:_SCOPE_MAX_ITEMS]) if c]
            if items:
                scope[k] = items
        else:
            c = _clean_scope_str(v)
            if c:
                scope[k] = c
    return scope or None


def _safe_int(v: Any) -> Optional[int]:
    """So trang / so dong hong (NaN, chuoi la) -> None, khong bao gio thanh 0."""
    import math
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v >= 0 else None
    if isinstance(v, float):
        return int(v) if math.isfinite(v) and v >= 0 and v == int(v) else None
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def _ontology_metrics() -> Dict[str, Any]:
    """Doc metrics cua ontology.yaml MOT lan. Loi doc -> {} (block khong co method, khong bia cong thuc)."""
    global _ONTOLOGY_METRICS
    if _ONTOLOGY_METRICS is None:
        try:
            import yaml
            path = os.path.join(os.path.dirname(__file__), "config", "ontology.yaml")
            with open(path, "r", encoding="utf-8") as f:
                doc = yaml.safe_load(f) or {}
            m = doc.get("metrics")
            _ONTOLOGY_METRICS = m if isinstance(m, dict) else {}
        except Exception:
            _ONTOLOGY_METRICS = {}
    return _ONTOLOGY_METRICS


def _method_for(metrics: Any) -> Optional[List[Dict[str, Any]]]:
    """Cong thuc cua metric lay NGUYEN VAN tu ontology.yaml (khoa chuan, hoac khop dung mot synonym sau khi doi
    '_' thanh dau cach — vd defect_rate -> "defect rate" cua defect_percent). Khong co -> None, khong bao gio de
    LLM tu viet cong thuc."""
    if isinstance(metrics, str):
        metrics = [metrics]
    if not isinstance(metrics, (list, tuple)):
        return None
    cfg = _ontology_metrics()
    out: List[Dict[str, Any]] = []
    seen = set()
    for m in metrics:
        if not isinstance(m, str) or not m.strip():
            continue
        key = m.strip()
        d = cfg.get(key)
        if not isinstance(d, dict):
            want = key.lower().replace("_", " ")
            d = next((v for v in cfg.values() if isinstance(v, dict)
                      and any(isinstance(s, str) and s.strip().lower() == want for s in (v.get("synonyms") or []))),
                     None)
        f = d.get("formula") if isinstance(d, dict) else None
        if not isinstance(f, str) or not f.strip() or key in seen:
            continue
        seen.add(key)
        out.append({"metric": key, "formula": f.strip(),
                    "unit": d.get("unit") if isinstance(d.get("unit"), str) else None})
    return out or None


def _fetched_at_vn(ts: Any) -> Optional[str]:
    import math
    from datetime import datetime
    from app.dw import gio_vn
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or not math.isfinite(ts) or ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(ts, gio_vn.VN).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _source_block(resp: Dict[str, Any], decision: Dict[str, Any], filters: Dict[str, Any], entity: str,
                  rows: List[dict]) -> Dict[str, Any]:
    ds = resp.get("data_source") if isinstance(resp.get("data_source"), dict) else {}
    origins = [o for o in (ds.get("origins") or []) if o in ("kho", "mes_api")] \
        if isinstance(ds.get("origins"), (list, tuple)) else []
    origin = "+".join(o for o in ("kho", "mes_api") if o in origins) or None
    snap = ds.get("snapshot_date")
    snap = snap.strip() if isinstance(snap, str) and snap.strip() and "kho" in origins else None
    truncated = [t for t in (ds.get("truncated") or []) if isinstance(t, dict)] \
        if isinstance(ds.get("truncated"), (list, tuple)) else []
    coverage: Dict[str, Any] = {"row_count": len(rows), "complete": not truncated}
    if truncated:
        coverage["pages_read"] = _safe_int(truncated[0].get("pages"))
        coverage["total_pages"] = _safe_int(truncated[0].get("total_pages"))
    ep = resp.get("execution_plan") if isinstance(resp.get("execution_plan"), dict) else {}
    metrics = decision.get("metrics") or ep.get("metrics")
    return {"type": "source", "entity": entity or None,
            "factory": filters.get("factoryCode"),
            "period": {"from": filters.get("from"), "to": filters.get("to")},
            "row_count": len(rows),
            "origin": origin,
            "snapshot_date": snap,
            "fetched_at": _fetched_at_vn(ds.get("oldest_fetch")) if "mes_api" in origins else None,
            "scope": _source_scope(filters),
            "method": _method_for(metrics),
            "coverage": coverage}


def export_url_for(session_id: Optional[str], user_id: Optional[str]) -> Optional[str]:
    """URL tai bang CSV cua phien (B54a2). /export chi tra cho chu phien (cung luat /history), nen thieu
    user_id thi link chac chan 404 -> khong dua link."""
    if not session_id or not isinstance(user_id, str) or not user_id.strip():
        return None
    return "/export/last-result.csv?" + urlencode({"session_id": session_id, "user_id": user_id})


# ---------------------------------------------------------------- B106: bat bien "y nghia nam o khoi text"
# Hop dong v2 (tai lieu FE muc 4): FE gap loai khoi chua ve duoc thi BO QUA, va khong doc chat_text khi da co blocks.
# Vay y nghia cau tra loi phai doc duoc tu RIENG cac khoi text; moi khoi khac chi TANG CUONG (nut, mau, bang, bieu
# do...). Truoc B106 nhanh hoi lai / loi tra MOT khoi clarify / notice -> MES (chua ve clarify) hien bong bong trang.
# Khoi MANG CHU (cau nguoi dung phai doc): clarify (cau hoi + lua chon), notice (thong diep). Chu cua no dat vao mot
# khoi text dung NGAY TRUOC; khoi do tro lai bang text_ref = id khoi text: FE ve duoc khoi nay thi bo khoi text do
# (khong hien hai lan), FE chua ve duoc thi bo khoi nay, khoi text van du y.
_KHOI_MANG_CHU = ("clarify", "notice")


_NGON = ("vi", "en", "ko")


def _ngon(locale: Any) -> str:
    """vi / en / ko theo locale (cung cach chan_so._lang; locale khac -> en)."""
    lg = str(locale or "vi").strip().lower()
    return "vi" if lg.startswith("vi") else ("ko" if lg.startswith("ko") else "en")


# Cau hoi lai theo field cua khoi clarify — MOT nguon (B106 sua 3): dong dau cau hoi lai cua app._hoi_nha_may /
# app._hoi_ky lay tu day (cau_hoi_mac_dinh), khoi clarify khong co chat_text cung lay tu day.
_CAU_HOI_MAC_DINH = {
    "factoryCode": {"vi": "Bạn muốn xem dữ liệu nhà máy nào?", "en": "Which factory should I query?",
                    "ko": "어느 공장의 데이터를 볼까요?"},
    "period": {"vi": "Bạn muốn xem khoảng thời gian nào?", "en": "Which period should I look at?",
               "ko": "어느 기간의 데이터를 볼까요?"},
    "ten_goi": {"vi": "Bạn muốn xem mã nào?", "en": "Which code do you mean?", "ko": "어느 코드를 말씀하시나요?"},
    "profile": {"vi": "Sun chưa biết hồ sơ cá nhân của bạn.", "en": "Sun does not know your profile yet.",
                "ko": "Sun은 아직 회원님의 프로필을 모릅니다."},
}

# Lua chon ky: value la cum tieng Viet (time_expressions doc duoc), label theo ngon ngu nguoi hoi. Luu y (22/10): tai
# lieu FE dan gui lai context.period = value nhung app CHUA doc context.period — chi cum ky go thanh cau moi (cho_ky).
_KY_LUA_CHON = (
    ("hôm nay", {"vi": "Hôm nay", "en": "Today", "ko": "오늘"}),
    ("hôm qua", {"vi": "Hôm qua", "en": "Yesterday", "ko": "어제"}),
    ("tuần này", {"vi": "Tuần này", "en": "This week", "ko": "이번 주"}),
    ("tháng này", {"vi": "Tháng này", "en": "This month", "ko": "이번 달"}),
    ("tháng trước", {"vi": "Tháng trước", "en": "Last month", "ko": "지난달"}),
)

# Nha may hoi lai: (ma, nhom) — MOT nguon cho nut clarify factoryCode va cau app._hoi_nha_may.
NHA_MAY_LUA_CHON = (("TMS", "production"), ("DJVN", "production"), ("FAC01_CLOUD", "test"), ("DJVN1_CLOUD", "test"))


# Dong dau cua cau hoi lai DAY DU (menu co lua chon) cua app khac cau mac dinh cua khoi clarify o dung mot cho: ky
# tieng Viet co "số liệu của". Giu ca hai nguyen van (menu: fixture hoi quy chat that; mac dinh: noi dung tin luu /
# ngu canh cu) — ca hai nam o day, khong noi nao khac viet lai.
_CAU_HOI_MENU = {"period": {"vi": "Bạn muốn xem số liệu của khoảng thời gian nào?"}}


def cau_hoi_mac_dinh(field: str, locale: Any = "vi", menu: bool = False) -> str:
    """Dong cau hoi lai cua field (factoryCode / period / ten_goi / profile) theo ngon ngu. menu=True: dong dau cau hoi
    lai day du cua app (_hoi_ky / _hoi_nha_may)."""
    ngon = _ngon(locale)
    return (_CAU_HOI_MENU.get(field) or {}).get(ngon) if menu and (_CAU_HOI_MENU.get(field) or {}).get(ngon) \
        else _CAU_HOI_MAC_DINH[field][ngon]


def nhan_ky(locale: Any = "vi") -> List[str]:
    """Nhan 5 lua chon ky theo ngon ngu (cung nhan tren nut clarify period)."""
    ngon = _ngon(locale)
    return [nhan[ngon] for _, nhan in _KY_LUA_CHON]


def nhom_nha_may() -> List[Any]:
    """[(nhom, [ma...])] theo thu tu NHA_MAY_LUA_CHON."""
    out: List[Any] = []
    for ma, nhom in NHA_MAY_LUA_CHON:
        if out and out[-1][0] == nhom:
            out[-1][1].append(ma)
        else:
            out.append((nhom, [ma]))
    return out

# ui_command khong ve gi -> phan hoi chi co lenh (chat_text rong) thi mo ta lenh thanh chu (khong noi "da lam":
# FE chua ho tro lenh thi bang khong doi).
_MO_TA_UI = {
    "hide_column": {"vi": "Ẩn cột “%s” trong bảng gần nhất.", "en": "Hide column “%s” in the latest table.",
                    "ko": "최근 표에서 “%s” 열 숨기기."},
    "show_column": {"vi": "Hiện cột “%s” trong bảng gần nhất.", "en": "Show column “%s” in the latest table.",
                    "ko": "최근 표에서 “%s” 열 표시."},
}


def _cau_hoi(text: str, field: str, ngon: str, ca_cau: bool = False) -> str:
    if text:
        return text if ca_cau else text.split("\n")[0]
    return _CAU_HOI_MAC_DINH[field][ngon]


def _co_nguyen_tu(ten: Any, chu: str) -> bool:
    """`ten` co mat NGUYEN TU trong `chu` (hai ben khong dinh chu / so / '_' / '-'): "DJVN" khong nam trong
    "DJVN1_CLOUD", "BA1" khong nam trong "BA10". Khong phan biet hoa thuong."""
    ten = str(ten or "").strip()
    return bool(ten) and re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(ten), chu, re.IGNORECASE) is not None


def _du_lua_chon(cau: str, b: Dict[str, Any], ngon: str) -> str:
    """BAT BIEN clarify (B106 sua 3): chu cua khoi doc duoc MOI lua chon, theo luat B65-7c P3(d) — tu 8 lua chon tro
    xuong thi du ca; nhieu hon thi 8 dau + "va M muc khac". Cau cua tang hoi lai (chat_text / content cu) giu NGUYEN
    VAN; lua chon chua co mat (khop nguyen tu nhan hoac ma) them MOT dong cuoi, moi lua chon mot lan. Cau da du thi
    khong doi (goi lai khong doi)."""
    from app.planner.ten_goi_map import HOI_LAI_TOI_DA, cau_muc_khac

    opts = [o for o in (b.get("options") or []) if isinstance(o, dict) and (o.get("label") or o.get("value"))]
    # Mot lua chon "co mat" khi cau goi no bang nhan, ma, hoac ten cung lua chon o ngon ngu khac cua nguon nhan ky
    # (_KY_LUA_CHON) — cau cua tang hoi lai da noi "Today" thi khong noi them "Hôm nay".
    ky = dict(_KY_LUA_CHON)
    thieu = ["**%s**" % str(o.get("label") or o.get("value")) for o in opts[:HOI_LAI_TOI_DA]
             if not any(_co_nguyen_tu(x, cau) for x in
                        [o.get("label"), o.get("value")] + list((ky.get(str(o.get("value") or "")) or {}).values()))]
    duoi = cau_muc_khac(len(opts) - HOI_LAI_TOI_DA, ngon) if len(opts) > HOI_LAI_TOI_DA else ""
    if duoi and any(cau_muc_khac(len(opts) - HOI_LAI_TOI_DA, x) in cau for x in _NGON):
        duoi = ""
    them = " · ".join(thieu + ([duoi] if duoi else []))
    if not them:
        return cau
    return cau + "\n" + ("• " + them if thieu else them)


def _chu_cua_khoi(b: Dict[str, Any], chat_text: str, ngon: str) -> str:
    """Chu nguoi dung phai doc cua mot khoi mang chu. clarify: chat_text cua nhanh hoi lai (cau hoi + lua chon do
    noi tao cau viet, da theo ngon ngu va luat cat danh sach dai cua ten_goi_map) + lua chon con thieu
    (_du_lua_chon) — rong thi ghep cau hoi + nhan lua chon cua khoi theo cung luat cat. notice: message."""
    t = b.get("type")
    if t == "clarify":
        if chat_text:
            return _du_lua_chon(chat_text, b, ngon)
        q = str(b.get("question") or "").strip()
        dong = ["• **%s**" % str(o.get("label") or o.get("value")) for o in (b.get("options") or [])
                if isinstance(o, dict) and (o.get("label") or o.get("value"))]
        if dong:
            from app.planner.ten_goi_map import rut_gon_dong
            return (q + "\n" if q else "") + rut_gon_dong(dong, ngon)
        return q
    if t == "notice":
        return str(b.get("message") or "").strip()
    return ""


def _mo_ta_ui(b: Dict[str, Any], ngon: str) -> str:
    cmd = b.get("command") if isinstance(b.get("command"), dict) else {}
    mau = _MO_TA_UI.get(str(cmd.get("type") or ""))
    col = str(cmd.get("column") or "").strip()
    return (mau[ngon] % col) if mau and col else ""


def bao_dam_khoi_text(blocks: List[Dict[str, Any]], chat_text: Any = "", locale: str = "vi") -> List[Dict[str, Any]]:
    """BAT BIEN cua hop dong v2 — MOT cho cho moi noi dung blocks tra FE (build_blocks, notice chong gui dup, lich su
    cu): doc rieng cac khoi text la du y. Khong sua danh sach vao (tra danh sach moi); goi lai tren ket qua khong
    doi gi (khoi da co text_ref tro toi khoi text co that thi bo qua).

    1. Moi khoi mang chu (_KHOI_MANG_CHU) co chu ma chua co khoi text tro toi -> khoi text {id, content} ngay truoc
       no (hoac khoi text san co dung y het noi dung do), khoi mang chu nhan text_ref = id do.
    2. Van khong co khoi text nao co chu -> mo ta ui_command (theo locale); khong co -> chat_text. Khong co gi de noi thi KHONG
       bia chu: ghi log (noi tao phan hoi khong dua noi dung)."""
    ngon = _ngon(locale)
    chinh = str(chat_text or "").strip()
    src = [dict(b) for b in (blocks or []) if isinstance(b, dict)]
    ids = {str(b.get("id")) for b in src if b.get("id") is not None}
    dem = [0]

    def _id_moi() -> str:
        while True:
            dem[0] += 1
            k = "txt%d" % dem[0]
            if k not in ids:
                ids.add(k)
                return k

    def _khoi_text(noi_dung: str) -> Dict[str, Any]:
        return {"type": "text", "format": "markdown", "id": _id_moi(), "content": noi_dung}

    out: List[Dict[str, Any]] = []
    for b in src:
        if b.get("type") in _KHOI_MANG_CHU:
            ref = b.get("text_ref")
            co_ref = ref is not None and any(x.get("type") == "text" and x.get("id") == ref for x in src)
            chu = "" if co_ref else _chu_cua_khoi(b, chinh, ngon)
            if chu:
                # out truoc: khoi text vua chen cho khoi mang chu truoc (hai notice cung message) dung lai, khong
                # sinh khoi text trung; src sau: khoi text san co dung sau khoi mang chu.
                san = next((x for x in out + src if x.get("type") == "text"
                            and str(x.get("content") or "").strip() == chu), None)
                if san is None:
                    san = _khoi_text(chu)
                    out.append(san)
                elif san.get("id") is None:
                    san["id"] = _id_moi()
                b["text_ref"] = san["id"]
        out.append(b)

    if not any(x.get("type") == "text" and str(x.get("content") or "").strip() for x in out):
        # Mo ta lenh (theo locale, tu chinh khoi ui_command) truoc chat_text: phan hoi chi co lenh thi chat_text rong
        # (luot moi) hoac la nhan noi bo history._assistant_text (tin cu "[Lệnh giao diện: ...]").
        chu = next((m for m in (_mo_ta_ui(x, ngon) for x in out if x.get("type") == "ui_command") if m), "") or chinh
        if chu:
            out.insert(0, _khoi_text(chu))
        else:
            logger.warning("[B106] phan hoi khong co khoi text co chu: %s", [x.get("type") for x in out])
    return out


# Cau co dinh tra client cho tung loai loi (giu khoa "detail" cho FE cu). Khong ghep str(e) vao day. B106 sua 2:
# chuyen nguyen van tu app.py (app.py import lai dung ten _PUBLIC_ERROR_DETAIL) — /history can cau nay de ep bat bien.
PUBLIC_ERROR_DETAIL = {
    "llm_unavailable": "Dịch vụ AI tạm thời không sẵn sàng, vui lòng thử lại sau ít giây.",
    "upstream_timeout": "Hệ thống nguồn phản hồi quá chậm, vui lòng thử lại.",
    "internal_error": "Có lỗi khi xử lý câu hỏi. Gửi mã request_id cho bộ phận hỗ trợ nếu lỗi lặp lại.",
}


# Cau theo MA loi x ngon ngu — MOT nguon (B106 sua 3). Ban vi cua internal_error / llm_unavailable / upstream_timeout
# CHINH LA PUBLIC_ERROR_DETAIL (detail 5xx, tai lieu FE muc 6). Dung khi khoi notice co `code` ma thieu `message`
# (giu ma goc, khong doi thanh internal_error) va cho notice internal_error cua bao_dam_co_chu theo ngon ngu nguoi hoi.
CAU_THEO_MA = {
    "internal_error": {"vi": PUBLIC_ERROR_DETAIL["internal_error"],
                       "en": "Something went wrong while processing your question. Send the request_id to support "
                             "if this keeps happening.",
                       "ko": "질문을 처리하는 중 오류가 발생했습니다. 계속 발생하면 request_id를 지원 담당자에게 보내 주세요."},
    "llm_unavailable": {"vi": PUBLIC_ERROR_DETAIL["llm_unavailable"],
                        "en": "The AI service is temporarily unavailable; please try again in a few seconds.",
                        "ko": "AI 서비스를 일시적으로 사용할 수 없습니다. 잠시 후 다시 시도해 주세요."},
    "upstream_timeout": {"vi": PUBLIC_ERROR_DETAIL["upstream_timeout"],
                         "en": "The source system is responding too slowly; please try again.",
                         "ko": "원본 시스템의 응답이 너무 느립니다. 다시 시도해 주세요."},
    "no_permission": {"vi": "Tài khoản của bạn không có quyền xem dữ liệu này trên MES.",
                      "en": "Your account does not have permission to view this data in MES.",
                      "ko": "회원님의 계정에는 MES에서 이 데이터를 볼 권한이 없습니다."},
    "mes_unauthorized": {"vi": "MES từ chối token tích hợp của Sun — cần quản trị cấp lại token.",
                         "en": "MES rejected Sun's integration token — an administrator needs to renew it.",
                         "ko": "MES가 Sun의 연동 토큰을 거부했습니다 — 관리자가 토큰을 다시 발급해야 합니다."},
    "mes_unreachable": {"vi": "Sun chưa kết nối được máy chủ MES, bạn thử lại sau ít phút.",
                        "en": "Sun cannot reach the MES server right now; please try again in a few minutes.",
                        "ko": "Sun이 지금 MES 서버에 연결할 수 없습니다. 몇 분 후 다시 시도해 주세요."},
    "mes_http_error": {"vi": "MES chưa trả được dữ liệu, bạn thử lại sau ít phút.",
                       "en": "The MES did not return the data; please try again in a few minutes.",
                       "ko": "MES에서 데이터를 받지 못했습니다. 몇 분 후 다시 시도해 주세요."},
    # BAI 55: ke hoach khong khop API MES nao -> Sun khong goi MES. Khong phai MES loi, thu lai cung khong khac.
    "mes_chua_co_api": {"vi": "Sun chưa có API MES để lấy dữ liệu cho câu hỏi này. Bạn thử hỏi cách khác "
                              "hoặc báo quản trị Sun.",
                        "en": "Sun does not have an MES API for this question yet. Try asking it another way or "
                              "tell the Sun administrator.",
                        "ko": "Sun에는 아직 이 질문에 대한 MES API가 없습니다. 다른 방식으로 질문하거나 "
                              "Sun 관리자에게 알려 주세요."},
}
# Ma chua co cau rieng: van giu ma, noi ro ma (khong doan nghia).
_CAU_MA_KHAC = {"vi": "Sun không trả lời được câu hỏi này (mã: %s).",
                "en": "Sun could not answer this question (code: %s).",
                "ko": "Sun이 이 질문에 답하지 못했습니다 (코드: %s)."}


def cau_theo_ma(code: Any, locale: Any = "vi") -> str:
    ngon = _ngon(locale)
    m = CAU_THEO_MA.get(str(code or ""))
    return m[ngon] if m else _CAU_MA_KHAC[ngon] % str(code or "?")


def notice_loi_noi_bo(locale: Any = "vi") -> Dict[str, Any]:
    """Khoi notice cua phan hoi loi noi bo, cau theo ngon ngu (CAU_THEO_MA). Mac dinh vi = PUBLIC_ERROR_DETAIL: duong
    loi co `error` + `detail` (app._blocks_loi_noi_bo: che bi mat hong / build_blocks nem loi) giu cau vi cua detail
    (tai lieu FE muc 4.5 + 6)."""
    return {"type": "notice", "level": "error", "code": "internal_error",
            "message": cau_theo_ma("internal_error", locale)}


def co_khoi_text_co_chu(blocks: Any) -> bool:
    return any(isinstance(b, dict) and b.get("type") == "text" and str(b.get("content") or "").strip()
               for b in (blocks or []))


# Cau toi thieu SINH TU DU LIEU khi phan hoi co khoi du lieu ma khong co chu (tom tat / LLM tra rong). Khong noi
# "da lam" voi ui_command (mo ta lenh theo locale do bao_dam_khoi_text lo), khong dung cho luot chat (luot chat khong
# co khoi du lieu nao).
_CAU_TOI_THIEU = {
    "dong": {"vi": "Đã lấy %d dòng dữ liệu.", "en": "Fetched %d rows of data.", "ko": "데이터 %d행을 가져왔습니다."},
    "khong_dong": {"vi": "Không có dòng dữ liệu nào cho câu hỏi này.", "en": "No data rows for this question.",
                   "ko": "이 질문에 해당하는 데이터 행이 없습니다."},
}
# Khoi mang noi dung cua mot luot du lieu (bang, bieu do, the so, nut tai, nguon, mo tren MES, goi y). Khoi link chi
# co o luot du lieu (decision.mode khong la chat / ui) -> khong co bang = khong co dong nao.
_KHOI_DU_LIEU = ("table", "chart", "kpi", "heatmap", "gantt", "timeline", "file", "source", "link", "suggestions")


def _co_du_lieu(b: Dict[str, Any]) -> bool:
    """Khoi co noi dung du lieu: bang can co cot hoac dong (bang khong cot khong dong = khong mang gi)."""
    if b.get("type") == "table":
        return bool(b.get("rows") or b.get("columns"))
    return b.get("type") in _KHOI_DU_LIEU


def _cau_toi_thieu(blocks: List[Dict[str, Any]], ngon: str) -> str:
    if not any(_co_du_lieu(b) for b in blocks):
        return ""
    n = sum(len(b.get("rows") or []) for b in blocks if b.get("type") == "table")
    return (_CAU_TOI_THIEU["dong"][ngon] % n) if n else _CAU_TOI_THIEU["khong_dong"][ngon]


def bao_dam_co_chu(blocks: List[Dict[str, Any]], chat_text: Any = "", locale: str = "vi") -> List[Dict[str, Any]]:
    """Quy tac 5 cua tai lieu FE (>= 1 khoi text co chu) DUOC BAO DAM — MOT ham cho /analyze (_analyze_chinh, ngay sau
    build_blocks) va /history (tin luu + last_message_preview). THIEU CHU KHONG PHAI LOI (B106 sua 3): moi khoi du lieu
    giu nguyen (so lieu khong giau), chi them chu.
      1. Khoi text rong bo di (khong mang gi); notice co `code` ma thieu `message` -> message theo ma + ngon ngu
         (giu ma goc).
      2. bao_dam_khoi_text (chu cua khoi mang chu / mo ta ui_command / chat_text).
      3. Van khong co chu ma con khoi du lieu -> MOT cau toi thieu sinh tu du lieu dung dau ("Đã lấy N dòng dữ liệu.").
      4. CHI khi khong con khoi nao co noi dung -> notice internal_error + khoi text, cau theo ngon ngu nguoi hoi."""
    ngon = _ngon(locale)
    vao: List[Dict[str, Any]] = []
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and not str(b.get("content") or "").strip():
            continue
        if b.get("type") == "notice" and b.get("code") and not str(b.get("message") or "").strip():
            b = dict(b, message=cau_theo_ma(b.get("code"), ngon))
        vao.append(b)
    out = bao_dam_khoi_text(vao, chat_text, locale)
    if co_khoi_text_co_chu(out):
        return out
    cau = _cau_toi_thieu(out, ngon)
    if cau:
        return [{"type": "text", "format": "markdown", "content": cau}] + out
    return bao_dam_khoi_text([notice_loi_noi_bo(ngon)], "", locale)


def build_blocks(resp: Dict[str, Any], locale: str = "vi", session_id: Optional[str] = None,
                 user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Khoi hien thi cua mot phan hoi /analyze. Moi nhanh di qua bao_dam_khoi_text (B106) — khong nhanh nao tu them
    khoi text cho rieng minh."""
    return bao_dam_khoi_text(_dung_khoi(resp, locale, session_id, user_id), resp.get("chat_text"), locale)


def _dung_khoi(resp: Dict[str, Any], locale: str, session_id: Optional[str],
               user_id: Optional[str]) -> List[Dict[str, Any]]:
    blocks: List[Dict[str, Any]] = []
    export_url = export_url_for(session_id, user_id)
    decision = resp.get("decision") if isinstance(resp.get("decision"), dict) else {}
    pr = resp.get("planner_result") if isinstance(resp.get("planner_result"), dict) else {}
    rows = [r for r in (pr.get("data") or []) if isinstance(r, dict)]
    text = str(resp.get("chat_text") or "").strip()
    error = str(resp.get("error") or "")
    ngon = _ngon(locale)

    # 1) Loi / can hoi lai: khoi clarify / notice la noi dung chinh. Chu cua no (chat_text) do bao_dam_khoi_text dat
    # vao khoi text ngay truoc — khong them o day.
    if resp.get("needs_factory"):
        blocks.append({
            "type": "clarify",
            "field": "factoryCode",
            "question": _cau_hoi(text, "factoryCode", ngon),
            "options": [{"label": ma, "value": ma, "group": nhom} for ma, nhom in NHA_MAY_LUA_CHON],
        })
        return blocks
    # Thieu moc thoi gian -> hoi lai kem cac lua chon san.
    if resp.get("needs_period"):
        blocks.append({
            "type": "clarify",
            "field": "period",
            "question": _cau_hoi(text, "period", ngon),
            "options": [{"label": nhan[ngon], "value": v} for v, nhan in _KY_LUA_CHON],
        })
        return blocks
    # B07b: ten goi tro nhieu ma -> moi ma mot nut "ma — ten danh muc"; cung dang khoi clarify, field moi.
    if resp.get("needs_name"):
        blocks.append({
            "type": "clarify",
            "field": "ten_goi",
            "question": _cau_hoi(text, "ten_goi", ngon),
            "options": [{"label": str(o.get("label") or o.get("value")), "value": str(o.get("value")),
                         "group": o.get("group")}
                        for o in (resp.get("name_options") or []) if isinstance(o, dict) and o.get("value")],
        })
        return blocks
    # B55a: "chuyen toi" ma chua khai ho so -> hoi lai. Khong co nut: cau hoi la ca huong dan khai (mot dong).
    if resp.get("needs_profile"):
        blocks.append({
            "type": "clarify",
            "field": "profile",
            "profile_field": resp.get("profile_field"),
            "question": _cau_hoi(text, "profile", ngon, ca_cau=True),
            "options": [],
        })
        return blocks

    if error:
        code = error  # no_permission | mes_unauthorized | mes_unreachable | ...
        blocks.append({"type": "notice", "level": "error", "code": code, "message": text})
        return blocks

    # 2) Ghi chu phu (mac dinh thoi gian) tach khoi phan tra loi chinh.
    # Chi tach khi doan DAU dung la cau mac dinh thoi gian (mot dong, mang dung ky trong time_defaulted). app.py ghep
    # canh bao du lieu (H74 "Day la so toan nha may...", ⚠️ cat trang) LEN TRUOC cau nay -> doan dau la canh bao: de
    # nguyen trong khoi text, dung thu tu nguoi dung phai thay (H74 truoc), khong gan nham code time_defaulted.
    td = resp.get("time_defaulted")
    first, _, rest = text.partition("\n\n")
    # B65-7c P3 (a): app.py gan co time_note_first (True/False) = cau mac dinh ky co dung dau van ban hay khong -> tin co,
    # khong do chuoi from/to (cau tra loi co the chua chuoi giong vay). Khong co co (duong khac) -> dung cach do cu.
    co_dau = resp.get("time_note_first")
    if isinstance(co_dau, bool):
        tach_duoc = co_dau and "\n" not in first
    else:
        tach_duoc = (first.startswith("ℹ️") and "\n" not in first
                     and str(td.get("from") or "\0") in first and str(td.get("to") or "\0") in first) \
            if isinstance(td, dict) else False
    if isinstance(td, dict) and tach_duoc:
        blocks.append({"type": "notice", "level": "info", "code": "time_defaulted",
                       "message": first.replace("ℹ️", "").strip(),
                       "period": {"from": td.get("from"), "to": td.get("to")}})
        text = rest.strip()

    # 3) Lenh chi tac dong giao dien (an/hien cot)
    ui_cmd = decision.get("ui_command")
    if isinstance(ui_cmd, dict) and ui_cmd.get("type") and ui_cmd.get("type") != "render_chart":
        blocks.append({"type": "ui_command", "command": ui_cmd})

    # 4) KPI tom tat (hien truoc bang cho de nhin)
    kpi = _coverage_kpi(rows)
    if kpi:
        blocks.append(kpi)

    # 5) Cau tra loi / nhan xet
    if text:
        blocks.append({"type": "text", "format": "markdown", "content": text})

    # 6) Bang + bieu do dung chung du lieu cua bang
    entity = str(decision.get("entity") or "")
    viz = str(decision.get("viz") or "")
    if rows and entity == "root_cause":
        # B11b2: hoi sau = nhieu bang khac cot / khac don vi trong mot danh sach dong (cot section). Moi section mot
        # khoi table rieng — gop chung thi bang linh kien (m/kg) xep cung loi san pham (sp).
        blocks.extend(_root_cause_tables(rows, locale))
        if export_url:
            blocks.append({"type": "file", "name": "sun-ket-qua.csv", "mime": "text/csv",
                           "url": export_url, "auth": "bearer", "label": "Tải bảng (CSV / Excel)"})
    elif rows and entity == "trace":
        # B10b-2c: khong co nut tai CSV — bang truy vet khong luu vao last_result cua phien (CSV se ra bang cu)
        blocks.extend(_truy_vet_tables(rows, locale))
    elif rows:
        blocks.append(_table_block(rows, "t1", locale))
        spec = decision.get("chart_spec")
        if viz == "chart" and isinstance(spec, dict):
            blocks.append({"type": "chart", "id": "c1", "data_ref": "t1",
                           "chart_type": spec.get("type") or "bar",
                           "x": spec.get("x"), "y": list(spec.get("y") or []),
                           "value_type": spec.get("value_type") or "number",
                           "series_labels": {k: column_label(k, locale) for k in (spec.get("y") or [])}})
        visual = _gantt_block(rows) if entity == "production_schedule" else _timeline_block(entity, rows)
        if visual:
            blocks.append(visual)
        elif viz != "chart":
            hm = _heatmap_block(next(b for b in blocks if b.get("id") == "t1"))
            if hm:
                blocks.append(hm)
        # Xuat file: bang co tu 1 dong la tai duoc
        if export_url:
            blocks.append({"type": "file", "name": "sun-ket-qua.csv", "mime": "text/csv",
                           "url": export_url, "auth": "bearer", "label": "Tải bảng (CSV / Excel)"})

    # 7) Nguon du lieu (minh bach: so lieu lay tu dau, ky nao)
    filters = decision.get("filters") if isinstance(decision.get("filters"), dict) else {}
    if rows and (filters.get("factoryCode") or filters.get("from")):
        src = _source_block(resp, decision, filters, entity, rows)
        # "Xem du lieu": tro ve dung bang vua tra (CSV cua phien), khong co API rieng.
        src["data_url"] = export_url
        blocks.append(src)

    # 8) Mo man hinh tuong ung tren MES (ca khi khong co dong nao — de nguoi dung tu kiem tra)
    if decision.get("mode") not in ("chat", "ui"):
        link = _link_block(entity, str(filters.get("factoryCode") or ""))
        if link:
            blocks.append(link)

    # 9) Goi y cau hoi tiep
    sugg = _suggestions(entity, rows, viz, locale)
    if sugg:
        blocks.append({"type": "suggestions", "items": sugg})
    return blocks


def answer_kind(resp: Dict[str, Any]) -> str:
    """Phan loai cau tra loi de ghi log (bao cao su dung)."""
    if (resp.get("needs_factory") or resp.get("needs_period") or resp.get("needs_name")
            or resp.get("needs_profile")):
        return "clarify"
    if resp.get("error"):
        return "error"
    intent = resp.get("intent") if isinstance(resp.get("intent"), dict) else {}
    src = str(intent.get("source") or "")
    if src in ("capability", "chart"):
        return src
    d = resp.get("decision") if isinstance(resp.get("decision"), dict) else {}
    # H44=b (B65-4): gop y / phan bien cau tra loi truoc -> ra_soat nhom gop_y doc lai kem cau tra loi cu.
    # Chi True dung kieu: intent la cua app.py, gia tri khac (chuoi "true", 1) = khong chac -> giu loai cu
    if intent.get("gop_y") is True and d.get("mode") == "chat":
        return "gop_y"
    # B56b: truoc day nhanh tu choi (mode abstain, khong co dong) roi xuong "empty" -> job ra soat dem nham thanh
    # "khong co du lieu" va khong dem duoc cau ngoai pham vi
    if d.get("mode") == "abstain":
        return "abstain"
    if d.get("mode") == "ui":
        return "ui"
    if d.get("mode") == "chat":
        return "chat"
    rows = ((resp.get("planner_result") or {}).get("data") or []) if isinstance(resp.get("planner_result"), dict) else []
    return "data" if rows else "empty"


# B56b — luat phu cho du lieu CU (truoc khi answer_kind co "abstain"): nhan cau tu choi qua NOI DUNG tra loi.
# _TU_CHOI_CO_DINH = cau duoi co dinh app.py gan vao moi lan tu choi (ngoai pham vi / nha may la) -> chac chan la
# abstain (ra_soat dung cho answer_kind empty); _TU_CHOI_LOI = cach LLM chat noi "ngoai pham vi" -> ra_soat CHI
# dung cho answer_kind chat (empty ma co "chua ho tro" van la rong: cau loi qua rong de ket luan tu choi).
_TU_CHOI_CO_DINH = re.compile(
    r"(Mình trả lời được: sản lượng|I can answer: output, plan vs actual|Mình không biết nhà máy \"|"
    r"I do not know factory \")")
_TU_CHOI_LOI = re.compile(
    # Khong them "khong co du lieu": do la cau tra loi RONG (dung pham vi, ky do khong co dong), khong phai tu choi
    r"(ngoài phạm vi|nằm ngoài khả năng|chưa hỗ trợ|không hỗ trợ|"
    r"out of (my )?scope|not supported|outside (of )?(my|the) scope)", re.IGNORECASE)


def tu_choi_co_dinh(text: Any) -> bool:
    """Cau tra loi la ban tu choi co dinh cua app.py (du lieu cu ghi answer_kind = empty)."""
    return bool(_TU_CHOI_CO_DINH.search(str(text or "")))


def noi_dung_ngoai_pham_vi(text: Any) -> bool:
    """Cau tra loi (chat / du lieu cu) noi thang la ngoai pham vi Sun."""
    t = str(text or "")
    return bool(_TU_CHOI_CO_DINH.search(t) or _TU_CHOI_LOI.search(t))
