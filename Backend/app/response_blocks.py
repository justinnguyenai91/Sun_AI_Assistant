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

from app import columns
from app.adapters import errors
from app.ai import khung_tra_loi
from app.planner.factory_registry import LIVE_MAP, live_factories  # MUSE-BAI57: nguon duy nhat

logger = logging.getLogger(__name__)

# B65-2: tier-7 logging must never change the payload. The source guarantee
# therefore binds the number checker at import time, not at request time,
# so a runtime replacement of kiem_so.kiem (the tier-7 failure simulation)
# cannot change blocks. The real checker never raises: on an internal error
# it returns so_cau 0, so in production this binding is identical to a
# dynamic lookup. If the import fails, _answer_has_number falls back to a
# dynamic lookup instead of breaking rendering.
try:
    from app.ai.kiem_so import kiem as _KIEM_SO_KIEM
except Exception:  # noqa: BLE001 — checker import failure falls back below
    _KIEM_SO_KIEM = None

RESPONSE_VERSION = 2

def column_label(key: str, locale: str = "vi", bang: Optional[str] = None) -> str:
    """Nhan hien thi cua mot cot theo ngon ngu nguoi hoi (vi / en / ko). MOT bang nhan: columns.NHAN (BAI 56 v5)."""
    return columns.nhan(key, locale, bang)


# Cot mang y nghia TRANG THAI -> client to mau theo muc do.
_STATUS_COLUMNS = {
    "conclusion": {"Đủ": "ok", "Đủ nếu hàng về đúng hẹn": "warning", "Thiếu": "danger"},
}

# Cot "status" / "result" cua cac view lich (views_service) — map lay tu service.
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
    if key in ("status", "result") and sample and all(isinstance(v, str) for v in sample):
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


# GS E441: a table cell the FE renders must be a scalar. A dict cell reached the MES FE as a React child (error #31,
# blank page): the intraday per-line row {"factory", "day", "start", "end", "total", "groups": {line: qty}}.
_SCALAR_CELL = (str, int, float, bool, type(None))
_GROUP_KEY_BY_DIMS = {("line",): "line", ("model",): "modelCode"}


def _is_group_row(r: Any) -> bool:
    g = r.get("groups") if isinstance(r, dict) else None
    return isinstance(g, dict) and all(isinstance(v, _SCALAR_CELL) for v in g.values())


def _group_rows(rows: List[dict], locale: str) -> List[dict]:
    """Intraday rows (production_intraday: total + groups dict) -> one row per group plus a total row. The group
    column follows the row's group_by (rows stored before it carried group_by were all grouped by line)."""
    out: List[dict] = []
    for r in rows:
        dims = r.get("group_by")
        dims = tuple(str(d) for d in dims) if isinstance(dims, (list, tuple)) and dims else ("line",)
        gk = _GROUP_KEY_BY_DIMS.get(dims, "group")
        for k, v in r["groups"].items():
            out.append({gk: str(k), "actual_production_qty": v})
        total = r.get("total")
        if isinstance(total, (int, float)) and not isinstance(total, bool):
            out.append({gk: khung_tra_loi.cau("table_total_row", locale), "actual_production_qty": total})
    return out


def _display_rows(rows: List[dict], locale: str) -> List[dict]:
    if rows and all(_is_group_row(r) for r in rows):
        return _group_rows(rows, locale)
    return rows


def _scalar_cell(v: Any, file_column: bool) -> Any:
    """A non-scalar cell -> list of scalars joined, anything else as JSON text. A {url} cell of a file column is the
    declared file type and stays."""
    if isinstance(v, _SCALAR_CELL) or (file_column and isinstance(v, dict) and v.get("url")):
        return v
    if isinstance(v, (list, tuple)) and all(isinstance(x, _SCALAR_CELL) for x in v):
        return ", ".join("" if x is None else str(x) for x in v)
    try:
        return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:  # noqa: BLE001 - unserialisable value: its str form, never the object
        return str(v)


def ensure_scalar_cells(blocks: Any, locale: str = "vi") -> Any:
    """GS E441 safety latch: every table block handed to the FE has only scalar cells (or {url} in a file column).
    Group rows are spread into rows; any other non-scalar cell becomes text and its column type text. A column
    whose label is still its raw key while columns.NHAN has a label for that key (a table stored before the key
    got its label, GS E452) takes the label in this turn's locale. Used by
    bao_dam_co_chu (/analyze + /history) and finalize_analyze_blocks (tables expanded after it). Idempotent; the
    input list is not modified."""
    if not isinstance(blocks, list):
        return blocks
    out = []
    for b in blocks:
        if not (isinstance(b, dict) and b.get("type") == "table" and isinstance(b.get("rows"), list)):
            out.append(b)
            continue
        rows = [r for r in b["rows"] if isinstance(r, dict)]
        if rows and all(_is_group_row(r) for r in rows):
            t = _table_block(rows, str(b.get("id") or "t1"), locale)
            out.append(dict(b, columns=t["columns"], rows=t["rows"], total_rows=t["total_rows"]))
            continue
        cols = [c for c in (b.get("columns") or []) if isinstance(c, dict)]
        files = {c.get("key") for c in cols if c.get("type") == "file"}
        changed = set()
        new_rows = []
        for r in rows:
            nr = {}
            for k, v in r.items():
                nv = _scalar_cell(v, k in files)
                if nv is not v:
                    changed.add(k)
                nr[k] = nv
            new_rows.append(nr)
        raw = {c.get("key") for c in cols if c.get("key") and c.get("label") == c.get("key")
               and columns.co_nhan(c.get("key"))}
        if not changed and not raw and len(rows) == len(b["rows"]):
            out.append(b)
            continue
        new_cols = []
        for c in cols:
            if c.get("key") in changed:
                c = dict(c, type="text", align="left")
            if c.get("key") in raw:
                c = dict(c, label=column_label(c["key"], locale))
            new_cols.append(c)
        out.append(dict(b, columns=new_cols, rows=new_rows, total_rows=len(new_rows)))
    return out


def _table_block(rows: List[dict], block_id: str, locale: str = "vi") -> Dict[str, Any]:
    rows = _display_rows(rows, locale)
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
        if k in ("factoryCode", "factory_code", "demand_source") and len(distinct) <= 1:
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
    if not rows or "planned_start" not in rows[0] or "planned_end" not in rows[0]:
        return None
    if not any(r.get("planned_start") and r.get("planned_end") for r in rows):
        return None
    return {"type": "gantt", "id": "g1", "data_ref": "t1",
            "row_key": "lineCode", "row_label": "lineName",
            "bar_label": "po_no", "bar_detail": ["po_model", "po_plan_qty", "po_actual_qty"],
            "start": "planned_start", "end": "planned_end",
            "actual_start": "actual_start",
            "progress": "po_progress_percent", "status": "status",
            "status_map": _views_status_map()}


def _timeline_block(entity: str, rows: List[dict]) -> Optional[Dict[str, Any]]:
    if not rows:
        return None
    first = rows[0]
    if entity == "inbound_delivery" and "eta" in first:
        return {"type": "timeline", "id": "tl1", "data_ref": "t1",
                "date": "eta", "secondary_date": "po_eta",
                "title": "material_name", "subtitle": "material_code",
                "detail": ["delivery_qty", "supplier", "inbound_no"],
                "group": "supplier", "status": "status",
                "status_map": _views_status_map(), "today_marker": True}
    if entity == "maintenance_schedule" and "planned_date" in first:
        return {"type": "timeline", "id": "tl1", "data_ref": "t1",
                "date": "planned_date", "secondary_date": "done_date",
                "title": "equipment_name", "subtitle": "equipment",
                "detail": ["pm_type", "pm_cycle", "pm_no"],
                "group": "equipment", "status": "status",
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
# MUSE-BAI57: base URL theo routing key, xay tu LIVE_MAP (cung URL, cung thu tu cu:
# ten hien thi -> prod, <ma>_PROD -> prod, <ma>_CLOUD / <ma> / <ma>_TEST -> test).
_DEFAULT_WEB_BASE = {}
for _ten, _ma in LIVE_MAP.items():
    _DEFAULT_WEB_BASE[_ten] = "http://192.168.1.49"
for _ma in live_factories():
    _DEFAULT_WEB_BASE[_ma + "_PROD"] = "http://192.168.1.49"
for _ma in live_factories():
    _DEFAULT_WEB_BASE[_ma + "_CLOUD"] = "http://113.161.32.179:9080"
for _ma in live_factories():
    _DEFAULT_WEB_BASE[_ma] = "http://113.161.32.179:9080"
for _ma in live_factories():
    _DEFAULT_WEB_BASE[_ma + "_TEST"] = "http://113.161.32.179:9080"

# entity -> [ma man hinh MES]. Ma da doi chieu voi bang route cua MES FE. Ten man hinh vi/en/ko:
# khung_tra_loi.TEN_MAN_HINH_MES (BAI 56 v5).
_DEFAULT_SCREENS = {
    "production": ["PP01010101"],
    "production_schedule": ["PP01010101"],
    "defect": ["PP03020304"],
    "material_demand": ["PP01020101"],
    "goods_receipt": ["PP01020103"],
    "goods_issue": ["PP01020104"],
    "loss_time": ["PP04010201", "PP02030101"],
    "oee": ["PP02030101", "MD01010203"],
    "inspection": ["PP03010101"],
    "inspection_report": ["PP03010101"],
    "maintenance": ["PP04040102"],
    "maintenance_schedule": ["PP04040102"],
    "inventory": ["PP05010103", "PP05010102", "PP05010106"],
    "material_coverage": ["PP01020101", "PP05010103", "MM01010601"],
    "inbound_delivery": ["MM01010601"],
}


def _json_env(name: str) -> Dict[str, Any]:
    try:
        v = json.loads(os.getenv(name) or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _link_block(entity: str, factory: str, locale: Any = "vi") -> Optional[Dict[str, Any]]:
    if not entity or not factory:
        return None
    ngon = _ngon(locale)
    screens = [(c, khung_tra_loi.TEN_MAN_HINH_MES[c][ngon]) for c in _DEFAULT_SCREENS.get(entity) or ()]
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
        items.append({"label": khung_tra_loi.NHAN_MO_MES[ngon] % label, "screen": code, "factory": fpk,
                      "path": path, "url": f"{base}{path}" if base else None, "target": "mes"})
    return {"type": "link", "items": items}


def _coverage_kpi(rows: List[dict], locale: Any = "vi") -> Optional[Dict[str, Any]]:
    if not rows or "conclusion" not in rows[0]:
        return None
    ngon = _ngon(locale)
    kpi, dv = khung_tra_loi.KPI_DO_PHU, khung_tra_loi.DON_VI_MA[ngon]
    total = len(rows)
    ok = sum(1 for r in rows if r.get("conclusion") == kpi["du"]["vi"])
    wait = sum(1 for r in rows if r.get("conclusion") == kpi["du_neu_ve"]["vi"])
    bad = sum(1 for r in rows if r.get("conclusion") == "Thiếu")
    return {"type": "kpi", "items": [
        {"label": kpi["tong"][ngon], "value": total, "unit": dv, "status": "neutral"},
        {"label": kpi["du"][ngon], "value": ok, "unit": dv, "status": "ok"},
        {"label": kpi["du_neu_ve"][ngon], "value": wait, "unit": dv, "status": "warning"},
        {"label": kpi["thieu"][ngon], "value": bad, "unit": dv, "status": "danger" if bad else "ok"},
    ]}


def _suggestions(entity: str, rows: List[dict], viz: str, locale: str) -> List[Dict[str, str]]:
    """Cau hoi goi y tiep theo — chi goi y nhung gi Sun THUC SU tra loi duoc."""
    if khung_tra_loi.ngon_ngu(locale) != 0:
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


# B11b2: thu tu va tieu de cac bang hoi sau (section do hoi_sau_service gan). Hinh (sec, role, vi, en) giu nhu cu
# (test doc); tieu de vi/en/ko o khung_tra_loi.TIEU_DE_HOI_SAU (BAI 56 v5).
_ROLE_HOI_SAU = (("nghi_pham_loi", "suspects"), ("nghi_pham_linh_kien", "suspects"), ("nghi_pham_dung", "suspects"),
                 ("lich_nhan_luc", "calendar_workforce"))
ROOT_CAUSE_SECTIONS = tuple((s, r, khung_tra_loi.TIEU_DE_HOI_SAU[s]["vi"], khung_tra_loi.TIEU_DE_HOI_SAU[s]["en"])
                            for s, r in _ROLE_HOI_SAU)


def _root_cause_tables(rows: List[dict], locale: str = "vi") -> List[Dict[str, Any]]:
    ngon = _ngon(locale)
    out: List[Dict[str, Any]] = []
    for sec, role, _t_vi, _t_en in ROOT_CAUSE_SECTIONS:
        part = [{k: v for k, v in r.items() if k != "section"} for r in rows if r.get("section") == sec]
        if not part:
            continue  # bang rong: hoi_sau_service da ghi chu "khong co nghi pham", khong ve bang 0 dong
        b = _table_block(part, "t%d" % (len(out) + 1), locale)
        b["title"] = khung_tra_loi.TIEU_DE_HOI_SAU[sec][ngon]
        b["role"] = role
        out.append(b)
    return out


# B10b-2c: truy vet = nhieu bang khac cot (nhan SP / PO / line-model / nhan VT / vat tu / NCC) trong mot danh sach dong
# (cot section, truy_vet_service). Thu tu theo chuoi nguoc; chieu xuoi chi co mot phan cac section.
# Nhan cot rieng cua bang truy vet: columns.NHAN_THEO_BANG["truy_vet"] (khoa nhu material_code co o bang khac,
# doi nhan chung khong doi nhan bang truy vet va nguoc lai)
# Hinh (sec, vi, en) giu nhu cu (test doc); tieu de vi/en/ko o khung_tra_loi.TIEU_DE_TRUY_VET (BAI 56 v5).
TRACE_SECTIONS = tuple((s, t["vi"], t["en"]) for s, t in khung_tra_loi.TIEU_DE_TRUY_VET.items())


# MUSE-C5: tieu de trung tinh cho bang nhan VT chieu XUOI (khong phai "da xuat cho PO").
# TRACE_SECTIONS giu nguyen (test khac doc); chi doi tieu de luc ve bang theo cot certainty.
_TRUY_VET_NHAN_VT_NEUTRAL_VI = khung_tra_loi.TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH["vi"]
_TRUY_VET_NHAN_VT_NEUTRAL_EN = khung_tra_loi.TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH["en"]


def _truy_vet_nhan_vt_title(rows: List[Any], vi: Any) -> Optional[str]:
    """Tieu de bang truy_vet_nhan_vt theo cot certainty; None = giu tieu de cu.

    - Tra ve tieu de trung tinh khi moi dong deu "thang" (hoac khong co certainty).
    - Tra ve None (giu cu) khi: import loi, co dong qua_po / la / sai kieu, khong phai dict.
    `vi`: ngon ngu (vi / en / ko) hoac co cu (True = vi, False = en).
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
    ngon = vi if isinstance(vi, str) else ("vi" if vi else "en")
    return khung_tra_loi.TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH[_ngon(ngon)]


def _truy_vet_tables(rows: List[dict], locale: str = "vi") -> List[Dict[str, Any]]:
    ngon = _ngon(locale)
    out: List[Dict[str, Any]] = []
    for sec, _t_vi, _t_en in TRACE_SECTIONS:
        part = [{k: v for k, v in r.items() if k != "section"} for r in rows if r.get("section") == sec]
        if not part:
            continue  # buoc khong co nut: cau tra loi da noi, khong ve bang 0 dong
        b = _table_block(part, "t%d" % (len(out) + 1), locale)
        for c in b["columns"]:
            c["label"] = column_label(c["key"], locale, "truy_vet")
        b["title"] = khung_tra_loi.TIEU_DE_TRUY_VET[sec][ngon]
        if sec == "truy_vet_nhan_vt":
            # MUSE-C5: bang nhan VT chieu XUOI (dong khong certainty / toan "thang") -> tieu de trung tinh.
            # part la cac dong cua bang nay (da bo cot section); dong khong phai dict da vang o dong loc
            # part nhu cu nen o day khong them loi vang moi.
            t_rieng = _truy_vet_nhan_vt_title(part, ngon)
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
    """Read ontology.yaml metrics once. Missing file -> {} (block has no
    method, never invents a formula); a syntax error or duplicate key
    raises YamlChatLoi."""
    global _ONTOLOGY_METRICS
    if _ONTOLOGY_METRICS is None:
        try:
            from app.yaml_chat import nap_chat

            path = os.path.join(os.path.dirname(__file__), "config", "ontology.yaml")
            with open(path, "r", encoding="utf-8") as f:
                doc = nap_chat(f) or {}
            m = doc.get("metrics")
            _ONTOLOGY_METRICS = m if isinstance(m, dict) else {}
        except OSError:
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


def export_url_for(session_id: Optional[str], user_id: Optional[str], lang: Optional[str] = None) -> Optional[str]:
    """URL tai bang CSV cua phien (B54a2). /export chi tra cho chu phien (cung luat /history), nen thieu
    user_id thi link chac chan 404 -> khong dua link. BAI 56 v5 (U1 b): `lang` (vi / en / ko) -> tham so `lang` de
    dong tieu de CSV cung ngon ngu voi bang tren giao dien; None -> khong them (endpoint mac dinh vi)."""
    if not session_id or not isinstance(user_id, str) or not user_id.strip():
        return None
    q = {"session_id": session_id, "user_id": user_id}
    if lang is not None:
        q["lang"] = _ngon(lang)
    return "/export/last-result.csv?" + urlencode(q)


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
    return _NGON[khung_tra_loi.ngon_ngu(locale)]


# Cau hoi lai theo field cua khoi clarify — MOT nguon (B106 sua 3): dong dau cau hoi lai cua app._hoi_nha_may /
# app._hoi_ky lay tu day (cau_hoi_mac_dinh), khoi clarify khong co chat_text cung lay tu day. Chu: khung_tra_loi.
_CAU_HOI_MAC_DINH = khung_tra_loi.CAU_HOI_MAC_DINH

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
# MUSE-BAI57: suy tu LIVE_MAP (ten hien thi -> production, <ma>_CLOUD -> test), cung thu tu cu.
NHA_MAY_LUA_CHON = tuple((ten, "production") for ten in LIVE_MAP) + tuple((ma + "_CLOUD", "test") for ma in live_factories())


# Dong dau cua cau hoi lai DAY DU (menu co lua chon) cua app khac cau mac dinh cua khoi clarify o dung mot cho: ky
# tieng Viet co "số liệu của". Giu ca hai nguyen van (menu: fixture hoi quy chat that; mac dinh: noi dung tin luu /
# ngu canh cu) — ca hai nam o khung_tra_loi, khong noi nao khac viet lai (en / ko cua menu = cau mac dinh).
_CAU_HOI_MENU = khung_tra_loi.CAU_HOI_MENU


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
_MO_TA_UI = khung_tra_loi.MO_TA_UI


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
# BAI 56: cau theo MA loi nam o khung_tra_loi.CAU_THEO_MA (khoa bang hang errors.*, du vi/en/ko); o day chi giu lai
# ten cu cho noi goi / tai lieu FE. PUBLIC_ERROR_DETAIL = ban vi cua 3 ma 5xx (detail, tai lieu FE muc 6).
CAU_THEO_MA = khung_tra_loi.CAU_THEO_MA
_CAU_MA_KHAC = khung_tra_loi.CAU_MA_KHAC
PUBLIC_ERROR_DETAIL = {m: CAU_THEO_MA[m]["vi"]
                       for m in (errors.LLM_UNAVAILABLE, errors.UPSTREAM_TIMEOUT, errors.INTERNAL_ERROR)}


def cau_theo_ma(code: Any, locale: Any = "vi") -> str:
    return khung_tra_loi.cau_theo_ma(code, _ngon(locale))


def notice_loi_noi_bo(locale: Any = "vi") -> Dict[str, Any]:
    """Khoi notice cua phan hoi loi noi bo, cau theo ngon ngu (CAU_THEO_MA). Mac dinh vi = PUBLIC_ERROR_DETAIL: duong
    loi co `error` + `detail` (app._blocks_loi_noi_bo: che bi mat hong / build_blocks nem loi) giu cau vi cua detail
    (tai lieu FE muc 4.5 + 6)."""
    return {"type": "notice", "level": "error", "code": "internal_error",
            "message": cau_theo_ma("internal_error", locale)}


def co_khoi_text_co_chu(blocks: Any) -> bool:
    return any(isinstance(b, dict) and b.get("type") == "text" and str(b.get("content") or "").strip()
               for b in (blocks or []))


# Cau toi thieu SINH TU DU LIEU khi phan hoi co khoi du lieu ma khong co chu (tom tat / LLM tra rong): cau do
# khung_tra_loi.cau_toi_thieu dung (BAI 49: cau tra loi chi dung o khung_tra_loi). Khong noi "da lam" voi ui_command
# (mo ta lenh theo locale do bao_dam_khoi_text lo), khong dung cho luot chat (luot chat khong co khoi du lieu nao).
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
    return khung_tra_loi.cau_toi_thieu(n, ngon)


def bao_dam_co_chu(blocks: List[Dict[str, Any]], chat_text: Any = "", locale: str = "vi") -> List[Dict[str, Any]]:
    """Quy tac 5 cua tai lieu FE (>= 1 khoi text co chu) DUOC BAO DAM — MOT ham cho /analyze (_analyze_chinh, ngay sau
    build_blocks) va /history (tin luu + last_message_preview). THIEU CHU KHONG PHAI LOI (B106 sua 3): moi khoi du lieu
    giu nguyen (so lieu khong giau), chi them chu.
      1. Khoi text rong bo di (khong mang gi); notice co `code` ma thieu `message` -> message theo ma + ngon ngu
         (giu ma goc).
      2. bao_dam_khoi_text (chu cua khoi mang chu / mo ta ui_command / chat_text).
      3. Van khong co chu ma con khoi du lieu -> MOT cau toi thieu sinh tu du lieu (khung_tra_loi.cau_toi_thieu) dung dau.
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
    out = bao_dam_khoi_text(ensure_scalar_cells(vao, locale), chat_text, locale)
    if co_khoi_text_co_chu(out):
        return out
    cau = _cau_toi_thieu(out, ngon)
    if cau:
        return [{"type": "text", "format": "markdown", "content": cau}] + out
    return bao_dam_khoi_text([notice_loi_noi_bo(ngon)], "", locale)


def _visible_answer_text(blocks: List[Dict[str, Any]]) -> str:
    """User-visible answer text, excluding block metadata.

    Link, file and suggestion blocks are not answer text: their screen codes,
    file names and follow-up questions must never trigger a source block.
    Clarify options are excluded for the same reason (factory codes such as
    FAC01 are identifiers, not answer numbers); only the question counts.
    """
    parts: List[str] = []
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            parts.append(str(b.get("content") or ""))
        elif b.get("type") == "notice":
            parts.append(str(b.get("message") or ""))
        elif b.get("type") == "clarify":
            parts.append(str(b.get("question") or ""))
    return "\n".join(p for p in parts if p.strip())


def _answer_has_number(resp: Dict[str, Any], blocks: List[Dict[str, Any]]) -> bool:
    """Whether the guarantee must add a source block, per ai.kiem_so.

    Text numbers come from kiem_so.kiem on the visible answer text, so dates,
    years, codes and zero are excluded exactly as kiem_so excludes them, and
    no second definition of "a number" is invented here. This function only
    decides whether to ADD a block: the pre-existing branch in _dung_khoi
    (rows plus factory or period) already supplies a source block for scoped
    data answers, and an existing block is never removed by the guarantee,
    so a scoped table answer keeps its block even when its prose has no
    number. Conversely, a table alone, without scope and without numeric
    prose, keeps the B54a1 condition (no block): such a block would have no
    factory, period or origin to describe. Finally, when there is no text
    block at all but a table has rows, bao_dam_co_chu downstream synthesises
    a sentence stating the row count, so that final answer is numeric.
    """
    text = _visible_answer_text(blocks)
    if text.strip():
        try:
            checker = _KIEM_SO_KIEM
            if checker is None:
                from app.ai import kiem_so

                checker = kiem_so.kiem
            if checker(text).get("so_cau", 0) > 0:
                return True
        except Exception:  # noqa: BLE001 — checker failure must not break rendering
            logger.warning("[B54] kiem_so check failed")
    if not co_khoi_text_co_chu(blocks):
        for b in blocks or []:
            if isinstance(b, dict) and b.get("type") == "table" and b.get("rows"):
                return True
    return False


def _is_clarify_answer(resp: Dict[str, Any], blocks: List[Dict[str, Any]]) -> bool:
    """Whether the answer is a clarification question, not a data answer.

    The common marker is a clarify block, or the payload flags that
    _dung_khoi uses to build one (needs_factory / needs_period /
    needs_name / needs_profile), or a decision in clarify mode. Numbers
    in a clarification question are choice counts and codes, not data
    figures, and a clarification has no data source to describe, so it
    must never carry a source block. No text matching is used: only
    these structural markers decide.
    """
    if any(isinstance(b, dict) and b.get("type") == "clarify" for b in (blocks or [])):
        return True
    if not isinstance(resp, dict):
        return False
    if any(resp.get(flag) for flag in ("needs_factory", "needs_period", "needs_name", "needs_profile")):
        return True
    decision = resp.get("decision") if isinstance(resp.get("decision"), dict) else {}
    return decision.get("mode") == "clarify"


def _ensure_single_source_block(resp: Dict[str, Any], blocks: List[Dict[str, Any]], locale: str,
                                session_id: Optional[str], user_id: Optional[str]) -> List[Dict[str, Any]]:
    """B54 single guarantee: a numeric final answer carries exactly one
    source block; a number-free answer gets no new block.

    An existing source block is kept untouched (position and content), even
    when the prose has no number, because the pre-existing _dung_khoi branch
    supplies it for scoped data answers. A new
    block is built with _source_block, so its origin, snapshot date, fetch
    time, scope, method and coverage come from the real data source, never
    invented. When a part of that description is unknown, it stays None and
    is listed in "unknown" instead of being guessed (for example, a computed
    number with no rows and no data_source has unknown origin and method).
    """
    out = [b for b in (blocks or []) if isinstance(b, dict)]
    if _is_clarify_answer(resp, out):
        # A clarification question has no data source: numbers in it are
        # choice counts and codes. Never add a source block here, and drop
        # one if it arrived with the blocks, so the answer stays exactly
        # [text, clarify] as B106 requires.
        return [b for b in out if b.get("type") != "source"]
    if not _answer_has_number(resp, out):
        return out
    sources = [b for b in out if b.get("type") == "source"]
    if len(sources) == 1:
        return out
    if len(sources) > 1:
        first = sources[0]
        return [b for b in out if b.get("type") != "source" or b is first]
    decision = resp.get("decision") if isinstance(resp.get("decision"), dict) else {}
    filters = decision.get("filters") if isinstance(decision.get("filters"), dict) else {}
    pr = resp.get("planner_result") if isinstance(resp.get("planner_result"), dict) else {}
    rows = [r for r in (pr.get("data") or []) if isinstance(r, dict)]
    entity = str(decision.get("entity") or "")
    src = _source_block(resp, decision, filters, entity, rows)
    src["data_url"] = export_url_for(session_id, user_id, locale)
    unknown: List[str] = []
    if not src.get("origin"):
        unknown.append("origin")
    if not filters.get("factoryCode"):
        unknown.append("factory")
    if not filters.get("from") and not filters.get("to"):
        unknown.append("period")
    if not src.get("method"):
        unknown.append("method")
    if unknown:
        src["unknown"] = unknown
    index = next((i for i, b in enumerate(out) if b.get("type") in ("link", "suggestions")), len(out))
    out.insert(index, src)
    return out


def _expand_multi_metric_blocks(blocks: List[Dict[str, Any]], multi_parts: Any, locale: str) -> List[Dict[str, Any]]:
    """MUSE-35-G2 table expansion, moved here from _analyze_chinh so the
    finalization below can run after it. One table per successful run,
    in run order; a failed run keeps its place as a text block with the
    existing error wording. All other blocks stay untouched. A failure
    of the expansion itself keeps the input blocks unchanged, exactly
    as _analyze_chinh did when the expansion raised."""
    if not isinstance(multi_parts, list) or not multi_parts:
        return blocks
    try:
        new_blocks: List[Dict[str, Any]] = []
        replaced = False
        counter = 0
        for block in blocks:
            if isinstance(block, dict) and block.get("type") == "table" and not replaced:
                replaced = True
                for part in multi_parts:
                    if isinstance(part, dict) and part.get("error"):
                        new_blocks.append({"type": "text", "format": "markdown",
                                           "content": str(part["error"])})
                    elif isinstance(part, dict) and part.get("rows"):
                        counter += 1
                        new_blocks.append(_table_block(list(part["rows"]), "t%d" % counter, locale))
                continue
            new_blocks.append(block)
        return new_blocks
    except Exception as exc:  # noqa: BLE001 — expansion failure must not break the answer
        logger.warning("[MultiMetric] table expansion failed: %s", type(exc).__name__)
        return blocks


def finalize_analyze_blocks(resp: Any, blocks: Any, multi_parts: Any, locale: str = "vi",
                            session_id: Optional[str] = None, user_id: Optional[str] = None) -> Any:
    """B54 round 2 single choke point for /analyze final blocks.

    _analyze_chinh calls this exactly once, after both the try branch
    (build_blocks) and the except branch (bao_dam_khoi_text fallback)
    have produced blocks, and before data_source is popped, so a real
    origin survives when one is available. Inside, the MUSE-35-G2
    expansion runs first and the source guarantee second: expansion
    therefore can neither drop an existing source block (non-table
    blocks are copied unchanged, and the guarantee keeps a single
    existing block) nor create a second one (the guarantee dedupes),
    and a number introduced by an expanded failed-run text is still
    covered. Non-list blocks are returned unchanged, so error
    responses without blocks gain no blocks here. Calling this twice
    with no further parts returns the same blocks, because the
    guarantee keeps a single existing source block untouched.
    """
    if not isinstance(blocks, list):
        return blocks
    if not isinstance(resp, dict):
        return blocks
    expanded = ensure_scalar_cells(_expand_multi_metric_blocks(blocks, multi_parts, locale), locale)
    return _ensure_single_source_block(resp, expanded, locale, session_id, user_id)



def build_blocks(resp: Dict[str, Any], locale: str = "vi", session_id: Optional[str] = None,
                 user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Display blocks for one /analyze response. Every branch goes through
    bao_dam_khoi_text (B106) — no branch adds its own text block — and the
    result goes through the single B54 source guarantee."""
    blocks = bao_dam_khoi_text(_dung_khoi(resp, locale, session_id, user_id), resp.get("chat_text"), locale)
    return _ensure_single_source_block(resp, blocks, locale, session_id, user_id)


def _dung_khoi(resp: Dict[str, Any], locale: str, session_id: Optional[str],
               user_id: Optional[str]) -> List[Dict[str, Any]]:
    blocks: List[Dict[str, Any]] = []
    export_url = export_url_for(session_id, user_id, locale)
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
    kpi = _coverage_kpi(rows, locale)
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
                           "url": export_url, "auth": "bearer", "label": khung_tra_loi.NHAN_TAI_BANG[_ngon(locale)]})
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
                           "url": export_url, "auth": "bearer", "label": khung_tra_loi.NHAN_TAI_BANG[_ngon(locale)]})

    # 7) Nguon du lieu (minh bach: so lieu lay tu dau, ky nao)
    filters = decision.get("filters") if isinstance(decision.get("filters"), dict) else {}
    if rows and (filters.get("factoryCode") or filters.get("from")):
        src = _source_block(resp, decision, filters, entity, rows)
        # "Xem du lieu": tro ve dung bang vua tra (CSV cua phien), khong co API rieng.
        src["data_url"] = export_url
        blocks.append(src)

    # 8) Mo man hinh tuong ung tren MES (ca khi khong co dong nao — de nguoi dung tu kiem tra)
    if decision.get("mode") not in ("chat", "ui"):
        link = _link_block(entity, str(filters.get("factoryCode") or ""), locale)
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
    # KHOAN-410A: knowledge-gap turn -> its own answer_kind, before the chat branch.
    if src == "chua_co_tri_thuc":
        return "chua_co_tri_thuc"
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
