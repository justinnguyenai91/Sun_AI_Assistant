"""B65-3 (tang 5b) — phep tinh nguoi dung yeu cau tren bang Sun dang co. MA tinh, LLM chi dien loi.

Luat chu SP (docs/kho-du-lieu-MES.md, "Kien truc 7 tang" + "Chuan tra loi so lieu 15/10"):
  - So do ma tinh. LLM khong tinh: no chi nhan khoi KET QUA PHEP TINH (khoi_van_ban) roi dien loi.
  - Ty le gop nhieu dong = Σtu / Σmau qua chi_so.gop (H42 b), KHONG BAO GIO trung binh cong %.
    Moi phep chia chi so di qua app/planner/chi_so.py (ty_le, ty_le_dat, ppm, gop, so) — o day khong co phep chia
    ty le rieng.
  - Khong cham dat / khong dat, khong doc nguong KPI (B65-3b). "dat X% KH" la su that -> duoc noi.
  - Muc tieu chi lay tu cot ke hoach cua bang hoac so nguoi dung go (spec muc_tieu).
  - Du bao chi TMS, ky = ngay SX dang chay, luon ghi "du bao (tuyen tinh theo phut lam viec cua lich ca)" kem phut
    da qua / tong. Thieu du kien -> khong tinh, ghi ly do.
  - Bang bi cat (chi co N dong dau) -> phep can CA bang (tong, trung binh, ty trong, dem...) khong tinh: so se sai.

Ham thuan, khong I/O (tru doan_loai doc phep_tinh.yaml mot lan). Dau vao rac khong nem loi.
Tra ve {loai, ket_qua[{nhan, gia_tri, don_vi}], cong_thuc, ghi_chu[], khong_tinh_duoc}.
"""
import logging
import math
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.planner import chi_so

logger = logging.getLogger(__name__)

LOAI = ("tong", "trung_binh", "ty_trong", "tren_1000", "ppm", "chenh_lech", "chenh_ky", "dem",
        "con_thieu_ke_hoach", "can_moi_ngay", "du_bao_cuoi_ca")

# ------------------------------------------------------------------ danh muc cot (MOT cho; B65-3b thay bang so chi so)
# Cot CONG duoc (dem / so luong / phut). Don vi de ghi kem ket qua.
_COT_CONG: Dict[str, str] = {
    "totalActualQty": "sp", "actualQty": "sp", "actual_qty": "sp", "actual_production_qty": "sp",
    "output_qty": "sp", "period_qty": "sp",
    "totalPlanQty": "sp", "planQty": "sp", "plan_qty": "sp",
    "totalDefectQty": "sp", "defectQty": "sp", "defect_count": "sp", "defect_qty": "sp",
    "loss_minutes": "phút", "work_minutes": "phút", "operating_minutes": "phút", "ideal_minutes": "phút",
    "loss_count": "lần", "issue_count": "lần", "label_count": "tem", "orderCount": "lệnh",
    "days": "ngày", "work_days": "ngày",
}
# Cot TY LE -> ten chi so cua chi_so.gop. None = ty le khong gop duoc tu bang (khong co tu / mau).
_COT_TY_LE: Dict[str, Optional[str]] = {
    "plan_attainment_percent": "plan_attainment", "defect_percent": "defect", "yield_percent": "yield",
    "oee_pct": "oee", "oa_pct": "oa", "availability_pct": "oa", "op_pct": "op", "oq_pct": "oq",
    "staffing_coverage": None, "ratio": None, "period_rate": None, "baseline_rate": None,
}
# Cot da la trung binh cua nhom (TB cua TB khong co trong so -> khong tinh)
_COT_TRUNG_BINH_SAN = ("avgTactTime", "headcount_avg", "overtime_minutes_avg", "plan_minutes_avg")
# Cot nhan dong (de nguoi dung goi ten dong: "FC01", "Short", "2026-10-01")
_COT_NHAN = ("lineCode", "lineName", "line", "model", "modelCode", "modelName", "symptom", "defect_name",
             "equipment", "equipment_name", "process", "shift", "date", "week", "month", "code", "label",
             "material_code", "supplier_code", "po_code")
# Cot san luong / ke hoach / loi: dung lai thu tu uu tien cua chi_so de moi duong doc cung mot cot
_SL = chi_so._SL
_KH = chi_so._KH
_LOI = chi_so._LOI

NHA_MAY_DU_BAO = ("TMS", "FAC01")
NHAN_DU_BAO_VI = "dự báo (tuyến tính theo phút làm việc của lịch ca)"
NHAN_DU_BAO_EN = "forecast (linear by working minutes of the shift calendar)"
GIOI_HAN_KHOI = 1500
_MAX_DONG_SPEC = 10
_MAX_DAI_NHAN = 80
_MAX_SO_NGAY = 366

_TEN_LOAI_VI = {"tong": "tổng", "trung_binh": "trung bình", "ty_trong": "tỷ trọng", "tren_1000": "trên 1000",
                "ppm": "ppm", "chenh_lech": "chênh lệch", "chenh_ky": "thay đổi giữa các kỳ", "dem": "đếm", "con_thieu_ke_hoach": "còn thiếu kế hoạch",
                "can_moi_ngay": "cần mỗi ngày", "du_bao_cuoi_ca": "dự báo cuối ca"}
_TEN_LOAI_EN = {"tong": "total", "trung_binh": "average", "ty_trong": "share", "tren_1000": "per 1000",
                "ppm": "ppm", "chenh_lech": "difference", "chenh_ky": "change between periods", "dem": "count", "con_thieu_ke_hoach": "remaining to plan",
                "can_moi_ngay": "needed per day", "du_bao_cuoi_ca": "end-of-shift forecast"}

_KY_TU_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_KHOANG = dict.fromkeys(map(ord, "   \t\r\n"), " ")


def _t(lang: str, vi: str, en: str) -> str:
    return en if lang == "en" else vi


def _ten_cot(cot: Any, lang: Any) -> str:
    """Nhan hien thi cua ten cot cho cau ly do / ghi chu nguoi dung doc.

    Dung mot nguon nhan (app.response_blocks.column_label, import TRE de tranh vong import).
    Moi loi -> giu khoa goc (str(cot))."""
    try:
        from app.response_blocks import column_label

        lab = column_label(str(cot), str(lang) if isinstance(lang, str) else "vi")
    except Exception:  # noqa: BLE001 — nhan hong thi giu khoa goc
        lab = None
    if not isinstance(lab, str) or lab.strip() == "":
        try:
            return str(cot)
        except Exception:  # noqa: BLE001
            return ""
    return lab


def _nhan_sach(cot, lang):
    """Nhan hien thi an toan: luon la chuoi; hong/rong -> khoa goc."""
    try:
        lab = _ten_cot(cot, lang)
    except Exception:  # noqa: BLE001
        lab = None
    if not isinstance(lab, str) or lab.strip() == "":
        try:
            return str(cot)
        except Exception:  # noqa: BLE001
            return ""
    return lab


def _thay_khoa(ra, khoa, nhan):
    """Thay khoa bang nhan theo ranh gioi tu; nhan qua lambda (an toan re)."""
    try:
        return re.sub(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(khoa),
                      lambda _m: nhan, ra)
    except Exception:  # noqa: BLE001
        return ra


def _nhieu_cot(cots: Any, lang: Any) -> str:
    """Chuoi nhan hien thi cua danh sach cot, bo trung giu thu tu theo nhan."""
    if not isinstance(cots, (list, tuple)):
        try:
            return str(cots)
        except Exception:  # noqa: BLE001
            return ""
    thay: List[str] = []
    for c in cots:
        try:
            n = _nhan_sach(c, lang)
        except Exception:  # noqa: BLE001
            try:
                n = str(c)
            except Exception:  # noqa: BLE001
                n = ""
        if n not in thay:
            thay.append(n)
    return ", ".join(thay)


def _ds_gach(cots: Sequence[str], lang: Any) -> str:
    """Danh sach cot noi bang '/' — doi tung khoa sang nhan roi bo trung giu thu tu."""
    try:
        thay: List[str] = []
        for c in cots:
            n = _nhan_sach(c, lang)
            if n not in thay:
                thay.append(n)
        return "/".join(thay)
    except Exception:  # noqa: BLE001
        return "/".join(str(c) for c in cots)


def _ds_nhan(cots: Sequence[str], lang: Any) -> str:
    """Cot ky = cot ky + [cac cot khac]. Ten cot -> nhan (khong trung)."""
    try:
        if not isinstance(cots, (list, tuple)):
            try:
                return str(cots)
            except Exception:  # noqa: BLE001
                return ""
        ra = []
        for c in (cots or []):
            lab = _nhan_sach(c, lang)
            if lab not in ra:
                ra.append(lab)
        return ", ".join(ra)
    except Exception:  # noqa: BLE001
        try:
            return str(cots)
        except Exception:  # noqa: BLE001
            return ""


def _ly_do_gop(ly_do: Any, lang: str) -> Any:
    """Ly do chi_so.gop cho nguoi dung: DOI KHOA KY THUAT SANG NHAN hien thi.

    Nhan duoc DOI ROI nhung SO DONG giu nguyen de kiem tra lai duoc (vi du
    "dong 2 thieu cot ..."): lop 5 chi thay cot thanh nhan, khong xoa so.
    Dau vao khong phai chuoi (None / so) tra ve nguyen.
    """
    if not isinstance(ly_do, str):
        return ly_do
    if ly_do == "":
        return ly_do
    try:
        return _ly_do_gop_trong(ly_do, lang)
    except Exception:  # noqa: BLE001
        return ly_do


def _ly_do_gop_trong(ly_do, lang):
    lo = "en" if str(lang or "").lower().startswith("en") else "vi"
    en = lo == "en"
    hau = ""
    than = ly_do
    _HAU_VI = " — bảng chỉ có cột %, không lấy trung bình cộng %"
    if _HAU_VI in than:
        hau = (" — the table has only a % column; do not take the average of %"
               if en else _HAU_VI)
        than = than.replace(_HAU_VI, "")
    if "; " in than:
        ds = [q.strip() for q in than.split("; ")]
        if len(ds) > 1:
            moi = []
            for q in ds:
                if ":" in q:
                    dau, _, sau = q.partition(":")
                    dau = (dau or "").strip()
                    if dau != "" and re.fullmatch(r"[A-Z]{2,}", dau):
                        moi.append(dau + ": " + _ly_do_gop_mot((sau or "").strip(), en, lo))
                        continue
                moi.append(_ly_do_gop_mot(q, en, lo))
            return "; ".join(moi) + hau
    return _ly_do_gop_mot(than, en, lo) + hau


def _ly_do_gop_mot(q, en, lo):
    try:
        m = re.match(r"^dòng (\d+) thiếu cột (.+)$", q)
        if m:
            try:
                cot_moi = _ds_gach(m.group(2).split("/"), lo)
            except Exception:  # noqa: BLE001
                cot_moi = m.group(2)
            if en:
                return "row %s is missing column(s) %s" % (m.group(1), cot_moi)
            return "dòng %s thiếu cột %s" % (m.group(1), cot_moi)
        m = re.match(r"^dòng (\d+) cột (\S+) không đọc được số \((.*)\)$", q, re.S)
        if m:
            cot_moi = _nhan_sach(m.group(2), lo)
            if en:
                return "row %s, column %s is not readable as a number (%s)" % (m.group(1), cot_moi, m.group(3))
            return "dòng %s cột %s không đọc được số (%s)" % (m.group(1), cot_moi, m.group(3))
        m = re.match(r"^dòng (\d+) cột (\S+) âm \((.*)\)$", q, re.S)
        if m:
            cot_moi = _nhan_sach(m.group(2), lo)
            if en:
                return "row %s, column %s is negative (%s)" % (m.group(1), cot_moi, m.group(3))
            return "dòng %s cột %s âm (%s)" % (m.group(1), cot_moi, m.group(3))
        m = re.match(r"^tổng mẫu \u2264 0 \((.*)\)$", q, re.S)
        if m:
            if en:
                return "total denominator \u2264 0 (%s)" % m.group(1)
            return q
        m = re.match(r"^tổng (\S+) không hữu hạn$", q)
        if m:
            if m.group(1) not in ("mẫu", "tử"):
                if en:
                    return "total is not finite"
                return "tổng không hữu hạn"
            if en:
                return "total %s is not finite" % m.group(1)
            return q
        m = re.match(r"^(.+) không hữu hạn$", q, re.S)
        if m:
            if en:
                return "%s is not finite" % m.group(1)
            return q
        if q == "không có dòng":
            return "no rows" if en else q
        if q == "chỉ số không biết cách gộp":
            return "the metric has no aggregation rule" if en else q
        if q == "sổ chỉ số thiếu thành phần OEE":
            return "the metric registry is missing OEE parts" if en else q
    except Exception:  # noqa: BLE001
        return q
    return q


def _sach(v: Any) -> str:
    """Chuoi da bo ky tu an / dieu khien, gop khoang trang. Khong phai chuoi -> ''."""
    if not isinstance(v, str):
        return ""
    v = v.translate(_KY_TU_AN).translate(_KHOANG)
    v = "".join(ch for ch in v if unicodedata.category(ch)[0] != "C")
    return " ".join(v.split())


def _khoa(v: Any) -> str:
    return _sach(v).casefold() if isinstance(v, str) else (_sach(str(v)).casefold() if v is not None else "")


def la_cot_ty_le(cot: Any) -> bool:
    """Cot ty le (%): trong danh muc, hoac ten mang dau hieu % (oee_pct, "OEE %", *_percent, *_rate)."""
    c = str(cot or "")
    return c in _COT_TY_LE or "%" in c or c.endswith(("_pct", "_percent", "_rate"))


def _la_cot_cong(cot: Any) -> bool:
    return str(cot or "") in _COT_CONG and not la_cot_ty_le(cot)


# ------------------------------------------------------------------ dinh dang so
def _fmt(v: Optional[float], le: int = 2) -> str:
    if v is None:
        return "—"
    if float(v).is_integer() and abs(v) < 1e15:
        return "{:,}".format(int(v))
    return "{:,.{}f}".format(v, le).rstrip("0").rstrip(".")


def _kq(loai: str, lang: str) -> Dict[str, Any]:
    return {"loai": loai, "ket_qua": [], "cong_thuc": "", "ghi_chu": [], "khong_tinh_duoc": None, "lang": lang}


def _khong(out: Dict[str, Any], ly_do: str) -> Dict[str, Any]:
    out["khong_tinh_duoc"] = ly_do
    out["ket_qua"] = []
    return out


def _nhan(r: dict, i: int, lang: str) -> str:
    for k in _COT_NHAN:
        v = r.get(k)
        if isinstance(v, dict):
            v = v.get("code") or v.get("name")
        s = _sach(v) if isinstance(v, str) else (str(v) if isinstance(v, (int, float)) and not isinstance(v, bool)
                                                   else "")
        if s:
            return s[:_MAX_DAI_NHAN]
    return _t(lang, "dòng %d" % i, "row %d" % i)


def _tim_dong(rows: List[dict], nhan: str) -> List[int]:
    k = _khoa(nhan)
    if not k:
        return []
    out = []
    for i, r in enumerate(rows):
        for c in _COT_NHAN:
            v = r.get(c)
            if isinstance(v, dict):
                v = v.get("code") or v.get("name")
            if v is not None and not isinstance(v, bool) and _khoa(v) == k:
                out.append(i)
                break
    return out


def _doc_cot(rows: List[dict], cot: str, lang: str) -> Tuple[Optional[List[float]], str]:
    """So cua cot `cot` o moi dong; mot dong thieu / khong doc duoc -> (None, ly do). Khong doc thanh 0."""
    vals: List[float] = []
    for i, r in enumerate(rows, 1):
        raw = r.get(cot)
        v = chi_so.so(raw)
        if v is None:
            if raw in (None, ""):
                return None, _t(lang, "dòng %d (%s) thiếu số ở cột %s" % (i, _nhan(r, i, lang), _ten_cot(cot, lang)),
                                "row %d (%s) has no value in column %s" % (i, _nhan(r, i, "en"), _ten_cot(cot, "en")))
            return None, _t(lang, "dòng %d (%s) cột %s không đọc được số (%r)" % (i, _nhan(r, i, lang), _ten_cot(cot, lang), raw),
                            "row %d (%s) column %s is not a readable number (%r)" % (i, _nhan(r, i, "en"), _ten_cot(cot, "en"), raw))
        vals.append(v)
    return vals, ""


def _tong_huu_han(vals: Iterable[float]) -> Optional[float]:
    try:
        t = math.fsum(vals)
    except (OverflowError, ValueError):
        return None
    return t if math.isfinite(t) else None


def _cot_dau(rows: List[dict], cots: Sequence[str]) -> Optional[str]:
    """Cot dau tien theo uu tien co mat o MOI dong (khong tron hai cot ten khac nhau giua cac dong)."""
    for c in cots:
        if rows and all(r.get(c) not in (None, "") for r in rows):
            return c
    return None


def _chon_cot_cong(rows: List[dict], cot: Optional[str], lang: str) -> Tuple[Optional[str], str]:
    if cot:
        if la_cot_ty_le(cot):
            return None, _t(lang, "cột %s là tỷ lệ (%%) — không cộng/chia tỷ lệ theo dòng; hỏi 'trung bình' để gộp "
                                  "Σtử ÷ Σmẫu" % _ten_cot(cot, lang),
                            "column %s is a rate (%%) — rates are not added; ask for the 'average' to pool "
                            "Σnumerator ÷ Σdenominator" % _ten_cot(cot, "en"))
        if cot in _COT_TRUNG_BINH_SAN:
            return None, _t(lang, "cột %s đã là trung bình của nhóm — không cộng/lấy trung bình lại" % _ten_cot(cot, lang),
                            "column %s is already a group average — not summed or re-averaged" % _ten_cot(cot, "en"))
        if cot not in _COT_CONG:
            return None, _t(lang, "chưa biết cột %s có cộng được không — không tính" % _ten_cot(cot, lang),
                            "not sure column %s can be added — not computed" % _ten_cot(cot, "en"))
        if not any(cot in r for r in rows):
            return None, _t(lang, "bảng không có cột %s" % _ten_cot(cot, lang), "the table has no column %s" % _ten_cot(cot, "en"))
        return cot, ""
    co = [c for c in _COT_CONG if any(c in r for r in rows)]
    if len(co) == 1:
        return co[0], ""
    if not co:
        return None, _t(lang, "bảng không có cột số cộng được", "the table has no additive numeric column")
    return None, _t(lang, "chưa rõ tính trên cột nào (%s)" % _nhieu_cot(co, lang),
                    "unclear which column to use (%s)" % _nhieu_cot(co, "en"))


def _loc_dong(rows: List[dict], dong: Optional[List[str]], lang: str) -> Tuple[Optional[List[dict]], str]:
    if not dong:
        return rows, ""
    chon: List[int] = []
    for d in dong:
        idx = _tim_dong(rows, d)
        if not idx:
            return None, _t(lang, "không thấy dòng '%s' trong bảng" % _sach(d)[:_MAX_DAI_NHAN],
                            "row '%s' is not in the table" % _sach(d)[:_MAX_DAI_NHAN])
        for i in idx:
            if i not in chon:
                chon.append(i)
    return [rows[i] for i in chon], ""


def _ly_do_cat(lang: str, n: int) -> str:
    return _t(lang, "bảng chỉ có %d dòng đầu (bị cắt) — tính trên cả bảng sẽ sai, cần lấy đủ dữ liệu" % n,
              "the table holds only the first %d rows (truncated) — a whole-table result would be wrong" % n)


# ------------------------------------------------------------------ cac phep
def _tong(out, rows, spec, lang, cat):
    if cat:
        return _khong(out, _ly_do_cat(lang, len(rows)))
    cot, ld = _chon_cot_cong(rows, spec.get("cot"), lang)
    if cot is None:
        return _khong(out, ld)
    vals, ld = _doc_cot(rows, cot, lang)
    if vals is None:
        return _khong(out, ld)
    t = _tong_huu_han(vals)
    if t is None:
        return _khong(out, _t(lang, "tổng không hữu hạn", "the total is not finite"))
    am = [i for i, v in enumerate(vals, 1) if v < 0]
    if am:
        out["ghi_chu"].append(_t(lang, "có số âm ở dòng %s — số bất thường, vẫn cộng đúng như dữ liệu" % am,
                                 "negative values in rows %s — abnormal, summed as given" % am))
    out["ket_qua"].append({"nhan": _t(lang, "tổng %s (%d dòng)" % (_ten_cot(cot, lang), len(rows)), "total %s (%d rows)" % (_ten_cot(cot, "en"), len(rows))),
                           "gia_tri": t, "don_vi": _COT_CONG.get(cot, "")})
    out["cong_thuc"] = "Σ %s" % _ten_cot(cot, lang)
    return out


def _trung_binh(out, rows, spec, lang, cat):
    if cat:
        return _khong(out, _ly_do_cat(lang, len(rows)))
    cot = spec.get("cot")
    if cot and la_cot_ty_le(cot):
        ten = _COT_TY_LE.get(cot)
        if ten is None:
            return _khong(out, _t(lang, "cột %s là tỷ lệ không có tử/mẫu trong bảng — không lấy trung bình cộng %%" % _ten_cot(cot, lang),
                                  "column %s is a rate without numerator/denominator — no plain average of %%" % _ten_cot(cot, "en")))
        g = chi_so.gop(rows, ten)
        if not g.get("gop"):
            return _khong(out, _t(lang, "không gộp được %s: %s" % (_ten_cot(cot, lang), _ly_do_gop(g.get("ly_do"), lang)),
                                  "cannot pool %s: %s" % (_ten_cot(cot, "en"), _ly_do_gop(g.get("ly_do"), "en"))))
        out["ket_qua"].append({"nhan": _t(lang, "%s gộp %d dòng" % (_ten_cot(cot, lang), len(rows)), "%s pooled over %d rows" % (_ten_cot(cot, "en"), len(rows))),
                               "gia_tri": g["gia_tri"], "don_vi": "%"})
        _cg = g.get("cach_gop") or chi_so.CACH_GOP
        if lang == "en":
            _cg = _cg.replace(chi_so.CACH_GOP, "Σnumerator ÷ Σdenominator").replace(", mỗi phần ", ", each part ")
        out["cong_thuc"] = _cg
        out["ghi_chu"].append(_t(lang, "gộp Σtử ÷ Σmẫu, không lấy trung bình cộng các %",
                                 "pooled Σnumerator ÷ Σdenominator, not a plain average of %"))
        return out
    cot, ld = _chon_cot_cong(rows, cot, lang)
    if cot is None:
        return _khong(out, ld)
    vals, ld = _doc_cot(rows, cot, lang)
    if vals is None:
        return _khong(out, ld)
    t = _tong_huu_han(vals)
    if t is None:
        return _khong(out, _t(lang, "tổng không hữu hạn", "the total is not finite"))
    out["ket_qua"].append({"nhan": _t(lang, "trung bình %s mỗi dòng (%d dòng)" % (_ten_cot(cot, lang), len(vals)),
                                      "average %s per row (%d rows)" % (_ten_cot(cot, "en"), len(vals))),
                           "gia_tri": round(t / len(vals), 2), "don_vi": _COT_CONG.get(cot, "")})
    out["cong_thuc"] = "Σ %s ÷ %d" % (_ten_cot(cot, lang), len(vals))
    return out


def _ty_trong(out, rows, spec, lang, cat):
    if cat:
        return _khong(out, _ly_do_cat(lang, len(rows)))
    cot, ld = _chon_cot_cong(rows, spec.get("cot"), lang)
    if cot is None:
        return _khong(out, ld)
    vals, ld = _doc_cot(rows, cot, lang)
    if vals is None:
        return _khong(out, ld)
    if any(v < 0 for v in vals):
        return _khong(out, _t(lang, "cột %s có số âm — tỷ trọng không có nghĩa" % _ten_cot(cot, lang),
                              "column %s has negative values — share is meaningless" % _ten_cot(cot, "en")))
    t = _tong_huu_han(vals)
    if t is None or t <= 0:
        return _khong(out, _t(lang, "tổng %s = %s — không chia được" % (_ten_cot(cot, lang), _fmt(t)),
                              "total %s = %s — cannot divide" % (_ten_cot(cot, "en"), _fmt(t))))
    chon, ld = _loc_dong(rows, spec.get("dong"), lang)
    if chon is None:
        return _khong(out, ld)
    for r in chon:
        i = next(j for j, x in enumerate(rows) if x is r)
        out["ket_qua"].append({"nhan": _nhan(r, i + 1, lang), "gia_tri": round(chi_so.ty_le(vals[i], t), 2),
                               "don_vi": "%"})
    out["cong_thuc"] = "%s ÷ Σ %s (Σ = %s)" % (_ten_cot(cot, lang), _ten_cot(cot, lang), _fmt(t))
    return out


def _tren(out, rows, spec, lang, cat, he_so: str):
    chon, ld = _loc_dong(rows, spec.get("dong"), lang)
    if chon is None:
        return _khong(out, ld)
    c_loi, c_sl = _cot_dau(chon, _LOI), _cot_dau(chon, _SL)
    if c_loi is None or c_sl is None:
        return _khong(out, _t(lang, "bảng thiếu cột số lỗi (%s) hoặc sản lượng (%s)" % (_ds_gach(_LOI, lang), _ds_gach(_SL, lang)),
                              "the table lacks a defect column (%s) or an output column (%s)"
                              % (_ds_gach(_LOI, "en"), _ds_gach(_SL, "en"))))

    def mot(loi, sl):
        if he_so == "ppm":
            return chi_so.ppm(loi, sl)
        v = chi_so.ty_le(loi, sl)
        return None if v is None else round(v * 10, 3)

    for i, r in enumerate(chon, 1):
        v = mot(r.get(c_loi), r.get(c_sl))
        out["ket_qua"].append({"nhan": _nhan(r, i, lang), "gia_tri": v, "don_vi": he_so})
        if v is None:
            out["ghi_chu"].append(_t(lang, "%s: %s = %r — không tính được" % (_nhan(r, i, lang), _ten_cot(c_sl, lang), r.get(c_sl)),
                                     "%s: %s = %r — not computable" % (_nhan(r, i, "en"), _ten_cot(c_sl, "en"), r.get(c_sl))))
    if len(chon) > 1:
        if cat and not spec.get("dong"):
            out["ghi_chu"].append(_ly_do_cat(lang, len(rows)))
        else:
            g = chi_so.gop(chon, "defect")
            if g.get("gop"):
                tong = mot(g["tu"], g["mau"])
                out["ket_qua"].append({"nhan": _t(lang, "gộp %d dòng" % len(chon), "pooled %d rows" % len(chon)),
                                       "gia_tri": tong, "don_vi": he_so})
            else:
                out["ghi_chu"].append(_t(lang, "không gộp được: %s" % _ly_do_gop(g.get("ly_do"), lang),
                                         "cannot pool: %s" % _ly_do_gop(g.get("ly_do"), "en")))
    out["cong_thuc"] = "%s ÷ %s × %s" % (_ten_cot(c_loi, lang), _ten_cot(c_sl, lang), "1.000.000" if he_so == "ppm" else "1.000")
    return out


def _chenh_lech(out, rows, spec, lang, cat):
    cot = spec.get("cot")
    if not cot:
        return _khong(out, _t(lang, "chưa rõ so cột nào", "unclear which column to compare"))
    if not any(cot in r for r in rows):
        return _khong(out, _t(lang, "bảng không có cột %s" % _ten_cot(cot, lang), "the table has no column %s" % _ten_cot(cot, "en")))
    dong = spec.get("dong") or []
    if not dong and len(rows) == 2:
        idx = [0, 1]
    elif len(dong) == 2:
        idx = []
        for d in dong:
            tim = _tim_dong(rows, d)
            if len(tim) != 1:
                ld = (_t(lang, "không thấy dòng '%s'" % _sach(d)[:_MAX_DAI_NHAN], "row '%s' not found" % _sach(d)[:_MAX_DAI_NHAN])
                      if not tim else
                      _t(lang, "'%s' khớp %d dòng — không đoán" % (_sach(d)[:_MAX_DAI_NHAN], len(tim)),
                         "'%s' matches %d rows — not guessing" % (_sach(d)[:_MAX_DAI_NHAN], len(tim))))
                if not tim and cat:
                    ld += "; " + _ly_do_cat(lang, len(rows))
                return _khong(out, ld)
            idx.append(tim[0])
    else:
        return _khong(out, _t(lang, "cần đúng 2 dòng để so (đang có %d)" % (len(dong) or len(rows)),
                              "exactly 2 rows are needed (got %d)" % (len(dong) or len(rows))))
    a, b = rows[idx[0]], rows[idx[1]]
    va, vb = chi_so.so(a.get(cot)), chi_so.so(b.get(cot))
    if va is None or vb is None:
        return _khong(out, _t(lang, "cột %s không đọc được số ở một trong hai dòng (%r, %r)" % (_ten_cot(cot, lang), a.get(cot), b.get(cot)),
                              "column %s is unreadable in one of the rows (%r, %r)" % (_ten_cot(cot, "en"), a.get(cot), b.get(cot))))
    d = va - vb
    if not math.isfinite(d):
        return _khong(out, _t(lang, "hiệu không hữu hạn", "the difference is not finite"))
    na, nb = _nhan(a, idx[0] + 1, lang), _nhan(b, idx[1] + 1, lang)
    don_vi = _t(lang, "điểm %", "pct points") if la_cot_ty_le(cot) else _COT_CONG.get(cot, "")
    out["ket_qua"].append({"nhan": _t(lang, "%s − %s (%s)" % (na, nb, _ten_cot(cot, lang)), "%s − %s (%s)" % (na, nb, _ten_cot(cot, "en"))), "gia_tri": round(d, 2), "don_vi": don_vi})
    out["cong_thuc"] = "%s[%s] − %s[%s] = %s − %s" % (_ten_cot(cot, lang), na, _ten_cot(cot, lang), nb, _fmt(va), _fmt(vb))
    return out


# Cot KY cua bang theo thoi gian (adapter dat ten theo chieu nhom). Thu tu = uu tien.
_COT_KY = ("month", "week", "quarter", "year", "date", "period", "planMonth", "plan_month", "planDate", "plan_date",
           "workDate", "work_date")


def cot_ky(rows: Any) -> Optional[str]:
    """Cot ky co mat (khong rong) o MOI dong, hoac None. Mot cot -> bang co the so giua cac ky."""
    ds = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    if len(ds) < 2:
        return None
    for c in _COT_KY:
        if all(isinstance(r.get(c), (str, int)) and not isinstance(r.get(c), bool) and _sach(str(r.get(c)))
               for r in ds):
            return c
    return None


_SO_RE = re.compile(r"(\d{1,18})")


def _thu_tu_ky(k: str):
    """Khoa sap xep ky: so so theo gia tri ("2026-W5" < "2026-W10"), chu so theo chu."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in _SO_RE.split(k) if x]


def la_ten_ky(rows: Any, dong: Any) -> bool:
    """Moi ten trong `dong` la mot gia tri cua cot ky ("2026-07") -> bo chon dang goi ten ky, khong goi ten line."""
    c = cot_ky(rows)
    if not c or not isinstance(dong, list) or not dong:
        return False
    co = {_khoa(str(r.get(c))) for r in rows if isinstance(r, dict)}
    return all(_khoa(str(d)) in co for d in dong)


def la_bang_ky(rows: Any) -> bool:
    """Bang co >= 2 ky khac nhau (moi dong mot ky, hoac nhieu dong mot ky)."""
    c = cot_ky(rows)
    return bool(c) and len({_khoa(str(r.get(c))) for r in rows if isinstance(r, dict)}) >= 2


def _chenh_ky(out, rows, spec, lang, cat):
    """Ky sau − ky truoc (va % thay doi) tren MOT cot. Thu tu ky theo gia tri cot ky (ISO: 2026-07 < 2026-08), khong
    theo thu tu dong (adapter tra thang moi nhat truoc). >2 ky: ky cuoi so ky lien truoc (cau "giam bao nhieu" tiep
    sau mot bang theo ky hoi buoc thay doi gan nhat) — ghi ro hai ky da so."""
    ck = cot_ky(rows)
    if ck is None:
        return _khong(out, _t(lang, "bảng không có cột kỳ (tháng/tuần/ngày) ở mọi dòng — không so giữa các kỳ",
                              "the table has no period column (month/week/date) on every row"))
    cot = spec.get("cot")
    mac_dinh = False
    if not cot:
        cot = _cot_dau(rows, _SL)
        mac_dinh = cot is not None
        if cot is None:
            co = [c for c in _COT_CONG if all(r.get(c) not in (None, "") for r in rows)]
            if len(co) != 1:
                return _khong(out, _t(lang, "chưa rõ so cột nào (%s)" % (_nhieu_cot(co, lang) or "không có cột số"),
                                      "unclear which column to compare (%s)" % (_nhieu_cot(co, "en") or "no numeric column")))
            cot = co[0]
    ty_le = la_cot_ty_le(cot)
    if not ty_le and cot not in _COT_CONG:
        return _khong(out, _t(lang, "chưa biết cột %s có so được không — không tính" % _ten_cot(cot, lang),
                              "not sure column %s can be compared — not computed" % _ten_cot(cot, "en")))
    # Gom theo ky: moi ky mot dong (ty le) hoac cong cac dong cung ky (cot cong duoc)
    ky: Dict[str, List[dict]] = {}
    ten_ky: Dict[str, str] = {}
    for r in rows:
        k = _khoa(str(r.get(ck)))
        ky.setdefault(k, []).append(r)
        ten_ky.setdefault(k, _sach(str(r.get(ck)))[:_MAX_DAI_NHAN])
    if len(ky) < 2:
        return _khong(out, _t(lang, "bảng chỉ có 1 kỳ — không có gì để so", "only one period in the table"))
    nhieu_dong = any(len(v) > 1 for v in ky.values())
    if nhieu_dong and (ty_le or cat):
        return _khong(out, _t(lang, "mỗi kỳ có nhiều dòng%s — không gộp được để so giữa các kỳ" %
                              (" và bảng bị cắt" if cat else " (cột tỷ lệ)"),
                              "several rows per period%s — cannot pool to compare periods" %
                              (" and the table is truncated" if cat else " (rate column)")))
    dong = spec.get("dong") or []
    if dong:
        if len(dong) != 2:
            return _khong(out, _t(lang, "cần đúng 2 kỳ để so (đang có %d)" % len(dong),
                                  "exactly 2 periods are needed (got %d)" % len(dong)))
        chon = []
        for d in dong:
            k = _khoa(d)
            if k not in ky:
                return _khong(out, _t(lang, "không thấy kỳ '%s' trong bảng" % _sach(d)[:_MAX_DAI_NHAN],
                                      "period '%s' is not in the table" % _sach(d)[:_MAX_DAI_NHAN]))
            chon.append(k)
        if chon[0] == chon[1]:
            return _khong(out, _t(lang, "hai kỳ trùng nhau", "the two periods are the same"))
        truoc, sau = sorted(chon, key=_thu_tu_ky)
    else:
        if cat:
            return _khong(out, _ly_do_cat(lang, len(rows)))
        thu_tu = sorted(ky, key=_thu_tu_ky)
        truoc, sau = thu_tu[-2], thu_tu[-1]
        if len(thu_tu) > 2:
            out["ghi_chu"].append(_t(lang, "bảng có %d kỳ — so kỳ cuối (%s) với kỳ liền trước (%s); muốn so hai kỳ "
                                           "khác thì nêu tên kỳ" % (len(thu_tu), ten_ky[sau], ten_ky[truoc]),
                                     "%d periods in the table — comparing the last (%s) with the one before (%s)"
                                     % (len(thu_tu), ten_ky[sau], ten_ky[truoc])))

    def gia_tri(k):
        vals, ld = _doc_cot(ky[k], cot, lang)
        if vals is None:
            return None, ld
        t = _tong_huu_han(vals)
        return t, ("" if t is not None else _t(lang, "tổng không hữu hạn", "the total is not finite"))

    vt, ld = gia_tri(truoc)
    if vt is None:
        return _khong(out, ld)
    vs, ld = gia_tri(sau)
    if vs is None:
        return _khong(out, ld)
    d = vs - vt
    if not math.isfinite(d):
        return _khong(out, _t(lang, "hiệu không hữu hạn", "the difference is not finite"))
    nt, ns = ten_ky[truoc], ten_ky[sau]
    chieu = (_t(lang, "tăng", "up") if d > 0 else _t(lang, "giảm", "down") if d < 0
             else _t(lang, "không đổi", "unchanged"))
    if ty_le:
        out["ket_qua"].append({"nhan": _t(lang, "%s → %s (%s, %s)" % (nt, ns, _ten_cot(cot, lang), chieu),
                                          "%s → %s (%s, %s)" % (nt, ns, _ten_cot(cot, "en"), chieu)),
                               "gia_tri": round(d, 2), "don_vi": _t(lang, "điểm %", "pct points")})
        out["ghi_chu"].append(_t(lang, "cột tỷ lệ: hiệu tính bằng điểm %, không phải % thay đổi",
                                 "rate column: difference in percentage points, not a % change"))
    else:
        dv = _COT_CONG.get(cot, "")
        out["ket_qua"].append({"nhan": _t(lang, "%s → %s (%s, %s)" % (nt, ns, _ten_cot(cot, lang), chieu),
                                          "%s → %s (%s, %s)" % (nt, ns, _ten_cot(cot, "en"), chieu)),
                               "gia_tri": round(d, 2), "don_vi": dv})
        # % thay doi = hieu / ky truoc qua chi_so.ty_le (mau <= 0 -> None, khong chia)
        pct = chi_so.ty_le(abs(d), vt) if vt > 0 else None
        if pct is not None:
            out["ket_qua"].append({"nhan": _t(lang, "%% thay đổi so với %s" % nt, "%% change vs %s" % nt),
                                   "gia_tri": round(pct if d >= 0 else -pct, 2), "don_vi": "%"})
        else:
            out["ghi_chu"].append(_t(lang, "kỳ %s = %s — không tính được %% thay đổi" % (nt, _fmt(vt)),
                                     "period %s = %s — no %% change" % (nt, _fmt(vt))))
        if nhieu_dong:
            out["ghi_chu"].append(_t(lang, "mỗi kỳ cộng các dòng cùng kỳ", "rows of the same period are summed"))
    out["cong_thuc"] = "%s[%s] − %s[%s] = %s − %s (%s → %s)" % (_ten_cot(cot, lang), ns, _ten_cot(cot, lang), nt, _fmt(vs), _fmt(vt), _fmt(vt), _fmt(vs))
    if mac_dinh:
        out["ghi_chu"].append(_t(lang, "câu không nêu chỉ số — dùng cột %s (thực tế); muốn chỉ số khác thì nêu tên" % _ten_cot(cot, lang),
                                 "no metric named — used column %s (actual); name another metric if needed" % _ten_cot(cot, "en")))
    return out


def _dem(out, rows, spec, lang, cat):
    if cat:
        return _khong(out, _ly_do_cat(lang, len(rows)))
    cot = spec.get("cot")
    if cot:
        if not any(cot in r for r in rows):
            return _khong(out, _t(lang, "bảng không có cột %s" % _ten_cot(cot, lang), "the table has no column %s" % _ten_cot(cot, "en")))
        # Dem gia tri KHAC NHAU: bang noi nhieu dong cung mot line khong duoc dem line hai lan
        ds = {_khoa(r.get(cot)) for r in rows if r.get(cot) not in (None, "")} - {""}
        out["ket_qua"].append({"nhan": _t(lang, "số giá trị khác nhau của %s" % _ten_cot(cot, lang), "distinct values of %s" % _ten_cot(cot, "en")),
                               "gia_tri": len(ds), "don_vi": ""})
        out["cong_thuc"] = _t(lang, "đếm khác nhau(%s)" % _ten_cot(cot, lang), "distinct count(%s)" % _ten_cot(cot, "en"))
        return out
    out["ket_qua"].append({"nhan": _t(lang, "số dòng", "row count"), "gia_tri": len(rows), "don_vi": ""})
    out["cong_thuc"] = _t(lang, "đếm dòng", "row count")
    return out


def _tt_kh(chon: List[dict], muc_tieu: Optional[float], lang: str) -> Tuple[Optional[float], Optional[float], str]:
    """(thuc te, ke hoach/muc tieu) cong qua cac dong. Thieu / khong doc / am -> (None, None, ly do)."""
    c_sl = _cot_dau(chon, _SL)
    if c_sl is None:
        return None, None, _t(lang, "bảng thiếu cột sản lượng (%s)" % _ds_gach(_SL, lang),
                              "the table lacks an output column (%s)" % _ds_gach(_SL, "en"))
    sl, ld = _doc_cot(chon, c_sl, lang)
    if sl is None:
        return None, None, ld
    if muc_tieu is not None:
        kh = muc_tieu
    else:
        c_kh = _cot_dau(chon, _KH)
        if c_kh is None:
            return None, None, _t(lang, "bảng không có cột kế hoạch và người dùng không nêu mục tiêu",
                                  "the table has no plan column and no target was given")
        khs, ld = _doc_cot(chon, c_kh, lang)
        if khs is None:
            return None, None, ld
        kh = _tong_huu_han(khs)
    tt = _tong_huu_han(sl)
    if tt is None or kh is None:
        return None, None, _t(lang, "tổng không hữu hạn", "the total is not finite")
    if kh <= 0:
        # Phong thu ca hai phia: KH <= 0 thi "con thieu" / "% KH" deu vo nghia
        return None, None, _t(lang, "kế hoạch = %s — không tính phần còn thiếu" % _fmt(kh),
                              "plan = %s — remaining not computed" % _fmt(kh))
    return tt, kh, ""


def _con_thieu(out, rows, spec, lang, cat, ky_mo):
    chon, ld = _loc_dong(rows, spec.get("dong"), lang)
    if chon is None:
        return _khong(out, ld)
    if cat and not spec.get("dong"):
        return _khong(out, _ly_do_cat(lang, len(rows)))
    tt, kh, ld = _tt_kh(chon, spec.get("muc_tieu"), lang)
    if tt is None:
        return _khong(out, ld)
    thieu = kh - tt
    nguon = _t(lang, "mục tiêu người dùng nêu", "user target") if spec.get("muc_tieu") is not None else \
        _t(lang, "kế hoạch", "plan")
    out["ket_qua"].append({"nhan": _t(lang, "thực tế", "actual"), "gia_tri": tt, "don_vi": "sp"})
    out["ket_qua"].append({"nhan": nguon, "gia_tri": kh, "don_vi": "sp"})
    if thieu > 0:
        out["ket_qua"].append({"nhan": _t(lang, "còn thiếu", "remaining"), "gia_tri": thieu, "don_vi": "sp"})
    else:
        out["ket_qua"].append({"nhan": _t(lang, "vượt", "above by"), "gia_tri": -thieu, "don_vi": "sp"})
    out["ket_qua"].append({"nhan": _t(lang, "đạt % " + ("mục tiêu" if spec.get("muc_tieu") is not None else "KH"),
                                      "% of " + ("target" if spec.get("muc_tieu") is not None else "plan")),
                           "gia_tri": chi_so.ty_le_dat(tt, kh), "don_vi": "%"})
    out["cong_thuc"] = "%s − %s" % (nguon, _t(lang, "thực tế", "actual"))
    if ky_mo:
        out["ghi_chu"].append(_t(lang, "kỳ chưa kết thúc — số tính đến lúc lấy dữ liệu",
                                 "the period is still open — figures are as of data time"))
    return out


def _can_moi_ngay(out, rows, spec, lang, cat, ky_mo, so_ngay):
    if not ky_mo:
        return _khong(out, _t(lang, "kỳ đã đóng — không còn ngày để chia", "the period is closed — no days left"))
    n = chi_so.so(so_ngay)
    if n is None or n <= 0 or n != int(n) or n > _MAX_SO_NGAY:
        return _khong(out, _t(lang, "chưa rõ còn bao nhiêu ngày làm việc (%r)" % (so_ngay,),
                              "unknown number of working days left (%r)" % (so_ngay,)))
    _con_thieu(out, rows, spec, lang, cat, ky_mo)
    if out["khong_tinh_duoc"]:
        return out
    thieu = next((k["gia_tri"] for k in out["ket_qua"] if k["nhan"] in ("còn thiếu", "remaining")), None)
    if thieu is None:
        out["ghi_chu"].append(_t(lang, "đã đạt/vượt — không cần thêm mỗi ngày", "already reached — nothing needed per day"))
        out["cong_thuc"] = "—"
        return out
    # Lam tron LEN: lam tron xuong thi lam du so ngay van thieu vai sp
    out["ket_qua"].append({"nhan": _t(lang, "cần mỗi ngày (%d ngày còn lại)" % int(n),
                                      "needed per day (%d days left)" % int(n)),
                           "gia_tri": math.ceil(thieu / n), "don_vi": "sp"})
    out["cong_thuc"] = _t(lang, "⌈còn thiếu ÷ %d ngày⌉", "⌈remaining ÷ %d days⌉") % int(n)
    return out


def _du_bao(out, rows, spec, lang, cat, nha_may, ky_dang_chay, lich):
    nm = str(nha_may or "").strip().upper()
    if nm not in NHA_MAY_DU_BAO:
        return _khong(out, _t(lang, "dự báo cuối ca chỉ làm cho TMS (nhà máy %s chưa có)" % (nm or "?"),
                              "end-of-shift forecast is TMS only (factory %s not covered)" % (nm or "?")))
    if not ky_dang_chay:
        return _khong(out, _t(lang, "dự báo chỉ cho ngày SX đang chạy — kỳ này không phải hôm nay",
                              "forecast only for the running production day — this period is not today"))
    if not isinstance(lich, dict):
        return _khong(out, _t(lang, "không có lịch ca hôm nay (thiếu quyền MD01010203 hoặc MES không trả)",
                              "no shift calendar for today (no MD01010203 access or MES returned none)"))
    for g in lich.get("ghi_chu") or []:
        if isinstance(g, str):
            out["ghi_chu"].append(g)
    if not lich.get("ca_hien_tai"):
        return _khong(out, _t(lang, "đang ngoài ca — không dự báo", "outside shift hours — no forecast"))
    da_qua, tong = chi_so.so(lich.get("da_qua")), chi_so.so(lich.get("tong"))
    if da_qua is None or tong is None or da_qua <= 0 or tong <= 0:
        return _khong(out, _t(lang, "chưa có phút làm việc nào trôi qua (%s/%s phút) — không dự báo"
                              % (_fmt(da_qua), _fmt(tong)),
                              "no working minutes elapsed yet (%s/%s min) — no forecast" % (_fmt(da_qua), _fmt(tong))))
    if tong < da_qua:
        return _khong(out, _t(lang, "tổng phút (%s) nhỏ hơn phút đã qua (%s) — lịch lạ, không dự báo"
                              % (_fmt(tong), _fmt(da_qua)),
                              "total minutes (%s) below elapsed (%s) — odd calendar, no forecast"
                              % (_fmt(tong), _fmt(da_qua))))
    chon, ld = _loc_dong(rows, spec.get("dong"), lang)
    if chon is None:
        return _khong(out, ld)
    if cat and not spec.get("dong"):
        return _khong(out, _ly_do_cat(lang, len(rows)))
    c_sl = _cot_dau(chon, _SL)
    if c_sl is None:
        return _khong(out, _t(lang, "bảng thiếu cột sản lượng (%s)" % _ds_gach(_SL, lang),
                              "the table lacks an output column (%s)" % _ds_gach(_SL, "en")))
    sl, ld = _doc_cot(chon, c_sl, lang)
    if sl is None:
        return _khong(out, ld)
    tt = _tong_huu_han(sl)
    if tt is None:
        return _khong(out, _t(lang, "tổng không hữu hạn", "the total is not finite"))
    if tt < 0:
        return _khong(out, _t(lang, "sản lượng âm (%s) — không dự báo" % _fmt(tt),
                              "negative output (%s) — no forecast" % _fmt(tt)))
    db = round(tt * tong / da_qua)
    nhan = NHAN_DU_BAO_EN if lang == "en" else NHAN_DU_BAO_VI
    ca = str(lich.get("ca_hien_tai"))
    out["ket_qua"].append({"nhan": _t(lang, "thực tế đến giờ", "actual so far"), "gia_tri": tt, "don_vi": "sp"})
    out["ket_qua"].append({"nhan": _t(lang, "%s đến cuối ca %s" % (nhan, ca), "%s to end of %s" % (nhan, ca)),
                           "gia_tri": db, "don_vi": "sp"})
    out["cong_thuc"] = _t(lang, "%s: thực tế × tổng phút ÷ phút đã qua; đã qua %s/%s phút làm việc"
                          % (nhan, _fmt(da_qua, 1), _fmt(tong, 1)),
                          "%s: actual × total minutes ÷ elapsed minutes; elapsed %s/%s working minutes"
                          % (nhan, _fmt(da_qua, 1), _fmt(tong, 1)))
    return out


def _ly_do_spec(ly_do, lang):
    lo = "en" if str(lang or "").lower().startswith("en") else "vi"
    if not isinstance(ly_do, str):
        return ly_do
    try:
        return _ly_do_spec_trong(ly_do, lo)
    except Exception:  # noqa: BLE001
        return ly_do


def _ly_do_spec_trong(ly_do, lo):
    en = lo == "en"
    m = re.match(r"^cột '?(.*?)'? không có trong bảng$", ly_do)
    if m:
        khoa = m.group(1)
        lab = _nhan_sach(khoa, lo)
        if en:
            return "column %s is not in the table" % lab
        return "cột %s không có trong bảng" % lab
    return ly_do


def _kiem_spec(spec, cot_co=None, lang=None):
    """Than kiem spec; lang=None -> cau log cu (tieng Viet, giu khoa tho)."""
    if not isinstance(spec, dict):
        if lang is None:
            return None, "spec không phải dict"
        en = str(lang or "").lower().startswith("en")
        return None, ("spec is not a dict" if en else "spec không phải dict")
    loai = spec.get("loai")
    if not isinstance(loai, str) or loai.strip() not in LOAI:
        if lang is None:
            return None, "loại phép ngoài danh mục: %r" % (loai,)
        en = str(lang or "").lower().startswith("en")
        if en:
            return None, "operation type is not supported"
        return None, "loại phép ngoài danh mục"
    out = {"loai": loai.strip()}
    cot = spec.get("cot")
    if cot not in (None, ""):
        if not isinstance(cot, str):
            if lang is None:
                return None, "cột không phải chuỗi: %r" % (cot,)
            en = str(lang or "").lower().startswith("en")
            if en:
                return None, "column name has the wrong type"
            return None, "tên cột sai kiểu"
        cot = _sach(cot)
        co = {str(c) for c in (cot_co or [])}
        if cot not in co:
            if lang is None:
                return None, "cột %r không có trong bảng" % cot
            en = str(lang or "").lower().startswith("en")
            lab = _nhan_sach(cot, "en" if en else "vi")
            if en:
                return None, "column %s is not in the table" % lab
            return None, "cột %s không có trong bảng" % lab
        out["cot"] = cot
    dong = spec.get("dong")
    if dong not in (None, "", []):
        if isinstance(dong, str):
            dong = [dong]
        if not isinstance(dong, list) or len(dong) > _MAX_DONG_SPEC:
            if lang is None:
                return None, "dòng sai kiểu hoặc quá nhiều"
            en = str(lang or "").lower().startswith("en")
            if en:
                return None, "row filter has the wrong type or too many rows"
            return None, "dòng sai kiểu hoặc quá nhiều"
        sach = []
        for d in dong:
            if isinstance(d, bool) or not isinstance(d, (str, int)):
                if lang is None:
                    return None, "tên dòng sai kiểu: %r" % (d,)
                en = str(lang or "").lower().startswith("en")
                if en:
                    return None, "row name has the wrong type"
                return None, "tên dòng sai kiểu"
            t = _sach(str(d))
            if not t or len(t) > _MAX_DAI_NHAN:
                if lang is None:
                    return None, "tên dòng rỗng hoặc quá dài"
                en = str(lang or "").lower().startswith("en")
                if en:
                    return None, "row name is empty or too long"
                return None, "tên dòng rỗng hoặc quá dài"
            sach.append(t)
        out["dong"] = sach
    mt = spec.get("muc_tieu")
    if mt not in (None, ""):
        v = chi_so.so(mt)
        if v is None or v <= 0:
            if lang is None:
                return None, "mục tiêu không hợp lệ: %r" % (mt,)
            en = str(lang or "").lower().startswith("en")
            if en:
                return None, "target is not valid"
            return None, "mục tiêu không hợp lệ"
        out["muc_tieu"] = v
    return out, ""


# ------------------------------------------------------------------ kiem spec (tang 1 / LLM gui)
def kiem_spec(spec: Any, cot_co: Optional[Iterable[Any]] = None) -> Tuple[Optional[Dict[str, Any]], str]:
    """Spec phep tinh (khong vot): loai ngoai danh muc."""
    return _kiem_spec(spec, cot_co, None)


# ------------------------------------------------------------------ cua vao
def tinh(spec: Any, rows: Any, *, bang_cat: bool = False, ky_mo: bool = False, lang: str = "vi",
         nha_may: Optional[str] = None, ky_dang_chay: bool = False, lich: Optional[Dict[str, Any]] = None,
         so_ngay_con_lai: Any = None) -> Dict[str, Any]:
    """Tinh phep `spec` (da qua kiem_spec, hoac dict tho — kiem lai o day) tren bang `rows`.

    bang_cat: bang chi co N dong dau. ky_mo: ky chua ket thuc. nha_may / ky_dang_chay / lich (ket qua
    lich_ca.phut_lam): chi cho du_bao_cuoi_ca. so_ngay_con_lai: chi cho can_moi_ngay (nguoi goi tinh tu lich).
    """
    lang = "en" if str(lang or "").lower().startswith("en") else "vi"
    ds = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    cot_co = {k for r in ds for k in r}
    loai_tho = spec.get("loai") if isinstance(spec, dict) else None
    sach, _ld_log = _kiem_spec(spec, cot_co, None)
    if sach is None:
        sach, ly_do = _kiem_spec(spec, cot_co, lang)
    if sach is None:
        out = _kq(str(loai_tho) if isinstance(loai_tho, str) else "?", lang)
        if not (isinstance(loai_tho, str) and loai_tho.strip() in LOAI):
            ten = _TEN_LOAI_EN if lang == "en" else _TEN_LOAI_VI
            return _khong(out, _t(lang, "chưa tính được: phép này chưa có. Các phép có: %s" % ", ".join(ten.values()),
                                  "not computed yet: this operation is not supported. Available: %s"
                                  % ", ".join(ten.values())))
        return _khong(out, _t(lang, "chưa tính được: %s" % ly_do, "not computed: %s" % ly_do))
    out = _kq(sach["loai"], lang)
    if not ds:
        return _khong(out, _t(lang, "bảng rỗng — không có gì để tính", "the table is empty — nothing to compute"))
    loai = sach["loai"]
    try:
        if loai in ("tong", "trung_binh", "dem"):
            # Nguoi dung goi ten dong -> chi tinh tren cac dong do; bang cat khong lam sai neu dong do co mat
            chon, ld = _loc_dong(ds, sach.get("dong"), lang)
            if chon is None:
                return _khong(out, ld + ("; " + _ly_do_cat(lang, len(ds)) if bang_cat else ""))
            ham = {"tong": _tong, "trung_binh": _trung_binh, "dem": _dem}[loai]
            ham(out, chon, sach, lang, bang_cat and not sach.get("dong"))
        elif loai == "ty_trong":
            _ty_trong(out, ds, sach, lang, bang_cat)
        elif loai in ("tren_1000", "ppm"):
            _tren(out, ds, sach, lang, bang_cat, "ppm" if loai == "ppm" else "‰")
        elif loai == "chenh_lech":
            _chenh_lech(out, ds, sach, lang, bang_cat)
        elif loai == "chenh_ky":
            _chenh_ky(out, ds, sach, lang, bang_cat)
        elif loai == "con_thieu_ke_hoach":
            _con_thieu(out, ds, sach, lang, bang_cat, ky_mo)
        elif loai == "can_moi_ngay":
            _can_moi_ngay(out, ds, sach, lang, bang_cat, ky_mo, so_ngay_con_lai)
        else:
            _du_bao(out, ds, sach, lang, bang_cat, nha_may, ky_dang_chay, lich)
    except Exception as e:  # noqa: BLE001 — phep tinh hong khong duoc lam hong cau tra loi
        logger.warning("[PhepTinh] %s loi %s", loai, type(e).__name__)
        return _khong(out, _t(lang, "lỗi khi tính — không đưa số", "error while computing — no figure given"))
    if ky_mo and loai not in ("con_thieu_ke_hoach", "can_moi_ngay", "du_bao_cuoi_ca") and not out["khong_tinh_duoc"]:
        out["ghi_chu"].append(_t(lang, "kỳ chưa kết thúc — số tính đến lúc lấy dữ liệu",
                                 "the period is still open — figures are as of data time"))
    return out


def _van_ban_nhan(text: Any, lang: str) -> Any:
    lo = "en" if str(lang or "").lower().startswith("en") else "vi"
    if not isinstance(text, str):
        return text
    ra = text
    co = set(list(_COT_CONG) + list(_COT_TY_LE) + list(_COT_TRUNG_BINH_SAN) + list(_COT_NHAN)
             + list(_SL) + list(_KH) + list(_LOI) + list(_COT_KY)
             + ["work_minutes", "loss_minutes", "operating_minutes", "ideal_minutes"])
    for k in sorted(co, key=len, reverse=True):
        if not k:
            continue
        try:
            lab = _nhan_sach(k, lo)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(lab, str) or lab.strip() == "" or lab == k:
            continue
        ra = _thay_khoa(ra, k, lab)
    return ra


def khoi_van_ban(kq: Any, lang: Optional[str] = None) -> str:
    """Khoi KET QUA PHEP TINH dua vao prompt QA (LLM chi chep lai, khong tinh). Toi da GIOI_HAN_KHOI ky tu (413)."""
    if not isinstance(kq, dict):
        return ""
    lang = lang or kq.get("lang") or "vi"
    ten = (_TEN_LOAI_EN if lang == "en" else _TEN_LOAI_VI).get(kq.get("loai"), str(kq.get("loai")))
    dong = [_t(lang, "KẾT QUẢ PHÉP TÍNH (%s):" % ten, "CALCULATION RESULT (%s):" % ten)]
    if kq.get("khong_tinh_duoc"):
        dong.append(_t(lang, "- chưa tính được: %s", "- not computed: %s") % _van_ban_nhan(kq["khong_tinh_duoc"], lang))
    for k in kq.get("ket_qua") or []:
        dv = (" " + k["don_vi"]) if k.get("don_vi") and k["don_vi"] not in ("%",) else (k.get("don_vi") or "")
        dong.append("- %s: %s%s" % (_van_ban_nhan(k.get("nhan"), lang), _fmt(k.get("gia_tri")), dv))
    if kq.get("cong_thuc"):
        dong.append(_t(lang, "- cách tính: %s", "- method: %s") % _van_ban_nhan(kq["cong_thuc"], lang))
    for g in kq.get("ghi_chu") or []:
        dong.append(_t(lang, "- ghi chú: %s", "- note: %s") % _van_ban_nhan(g, lang))
    txt = "\n".join(dong)
    if len(txt) > GIOI_HAN_KHOI:
        txt = txt[:GIOI_HAN_KHOI - 1].rstrip() + "…"
    return txt


# ------------------------------------------------------------------ tu khoa du phong (chi khi tang 1 khong tra spec)
_DUONG_DAN_YAML = os.path.join(os.path.dirname(__file__), "..", "config", "phep_tinh.yaml")
_MAX_DAI_CAU = 500
_mau_cache: Optional[List[Tuple[str, List["re.Pattern[str]"]]]] = None


def bo_dau(s: Any) -> str:
    """Chu thuong, bo dau tieng Viet (d/D gach -> d), bo ky tu an, gop khoang trang; cat _MAX_DAI_CAU ky tu."""
    t = _sach(s)[:_MAX_DAI_CAU].replace("đ", "d").replace("Đ", "D")
    t = "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn")
    return t.casefold()


def nap_tu_khoa(path: Optional[str] = None) -> List[Tuple[str, List["re.Pattern[str]"]]]:
    """[(loai, [regex...])] theo thu tu uu tien trong yaml. File thieu / hong / regex sai -> bo phan do, log."""
    try:
        import yaml
        with open(path or _DUONG_DAN_YAML, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning("Khong doc duoc phep_tinh.yaml (%s) -> khong co tu khoa du phong", type(e).__name__)
        return []
    ds = doc.get("tu_khoa") if isinstance(doc, dict) else None
    out: List[Tuple[str, List[re.Pattern]]] = []
    for muc in ds if isinstance(ds, list) else []:
        if not isinstance(muc, dict) or muc.get("loai") not in LOAI:
            continue
        mau = []
        for khoa in _KIEU_MAU:
            for m in muc.get(khoa) or []:
                try:
                    mau.append((khoa, re.compile(str(m))))
                except re.error:
                    logger.warning("phep_tinh.yaml: regex sai cua %s bi bo", muc.get("loai"))
        if mau:
            out.append((muc["loai"], mau))
    return out


# mau: tren cau bo dau. mau_giu_dau: tren cau giu dau (chu thuong). mau_khong_dau: tren cau bo dau, CHI khi nguoi
# dung go hoan toan khong dau (bo dau lam "ca" trung "cả": "hết cả tháng" khong phai "het ca").
_KIEU_MAU = ("mau", "mau_giu_dau", "mau_khong_dau")
# Phu dinh dung TRUOC tu khoa trong cung menh de -> nguoi dung tu choi phep do (H-437: khong du bao khi khong hoi).
# So tren cau GIU DAU: "đừng" khac "dùng" / "đúng". Dang khong dau chi nhan khi go khong dau: "dung" (tru "su dung"),
# "khoi can" (khong "khoi" tron: trung "khối lượng"). "không" tron KHONG la phu dinh ("sao không dự báo?" la hoi).
_PHU_DINH = re.compile(
    r"(?<!\w)(?:đừng|khỏi|không cần|ko cần|k cần|chẳng cần|chưa cần|không muốn|"
    r"(?<!su )dung|khoi can|khong can|ko can|chang can|chua can|khong muon|"
    r"no|not|don't|dont|do not|without|skip)(?!\w)")
# Ranh menh de: dau cau / lien tu doi y
_RANH_MENH_DE = re.compile(r"[,.;:!?\n]|(?<!\w)(?:nhưng|nhung|mà|but|chỉ|chi|only)(?!\w)")


def _bo_dau_1(ch: str) -> str:
    """Bo dau MOT ky tu, giu dung 1 ky tu (de vi tri cau bo dau = vi tri cau giu dau)."""
    if ch in "đĐ":
        return "d"
    s = "".join(c for c in unicodedata.normalize("NFD", ch) if unicodedata.category(c) != "Mn")
    return s[0] if s else ch


def _hai_ban(cau: Any) -> Tuple[str, str]:
    """(giu dau, bo dau) cung do dai, chu thuong, da sach ky tu an; cat _MAX_DAI_CAU."""
    # Cat chuoi tho TRUOC khi lam sach: _sach tren cau 100k ky tu ton ~50 ms moi lan goi (4 lop goi moi cau)
    tho = cau[:_MAX_DAI_CAU * 4] if isinstance(cau, str) else cau
    g = unicodedata.normalize("NFC", _sach(tho)[:_MAX_DAI_CAU]).lower()
    return g, "".join(_bo_dau_1(ch) for ch in g)


def _bi_phu_dinh_tai(g: str, vi_tri: int) -> bool:
    truoc = g[:vi_tri]
    cuoi = 0
    for m in _RANH_MENH_DE.finditer(truoc):
        cuoi = m.end()
    return _PHU_DINH.search(truoc[cuoi:]) is not None


def _cac_khop(cau: Any, mau: List[Tuple[str, List[Tuple[str, "re.Pattern[str]"]]]]):
    """[(loai, phu_dinh)] cho moi lan khop, theo thu tu yaml."""
    g, t = _hai_ban(cau)
    if not t.strip():
        return []
    khong_dau = g == t
    out = []
    for loai, ds in mau:
        for kieu, m in ds:
            if kieu == "mau_khong_dau" and not khong_dau:
                continue
            for k in m.finditer(g if kieu == "mau_giu_dau" else t):
                out.append((loai, _bi_phu_dinh_tai(g, k.start())))
    return out


def _mau(path: Optional[str]):
    global _mau_cache
    if path is not None:
        return nap_tu_khoa(path)
    if _mau_cache is None:
        _mau_cache = nap_tu_khoa()
    return _mau_cache


def co_phu_dinh(cau: Any) -> bool:
    """Cau co tu phu dinh o bat ky menh de nao (dung khi lop cau khong co vi tri tu khoa: hoi_muc_doi)."""
    try:
        g, _t2 = _hai_ban(cau)
        return _PHU_DINH.search(g) is not None
    except Exception:  # noqa: BLE001
        return False


def bi_phu_dinh(cau: Any, loai: Any, path: Optional[str] = None) -> bool:
    """True khi cau co tu khoa cua `loai` ma it nhat mot lan bi phu dinh ("đừng dự báo, ... cuối ca") — nguoi dung
    da tu choi phep do; spec cua bo chon cho loai nay cung bo (H-437)."""
    try:
        return any(l == loai and pd for l, pd in _cac_khop(cau, _mau(path)))
    except Exception as e:  # noqa: BLE001 — khong chac -> khong lam: mac dinh bi phu dinh
        logger.warning("[PhepTinh] bi_phu_dinh loi %s", type(e).__name__)
        return True


def doan_loai(cau: Any, path: Optional[str] = None, bo_loai: Iterable[str] = ()) -> Optional[str]:
    """Loai phep tu cau tu do — DU PHONG khi tang 1 khong tra spec. Muc dau tien khop (theo thu tu yaml), bo qua loai
    co bat ky lan khop nao bi phu dinh, va cac loai trong `bo_loai` (nguoi goi da biet khong hop bang / cau)."""
    khop = _cac_khop(cau, _mau(path))
    bo = {l for l, pd in khop if pd} | set(bo_loai or ())
    for l, _pd in khop:
        if l not in bo:
            return l
    return None


# ------------------------------------------------------------------ B65-3e: so voi ke hoach / chi so nguoi hoi
_phu_cache: Optional[Dict[str, Any]] = None


def _nap_phu(path: Optional[str] = None) -> Dict[str, Any]:
    """{"so_kh": [regex], "cot": [(cot..., [regex])]} tu phep_tinh.yaml. Hong / thieu -> rong (khong doi gi)."""
    try:
        import yaml
        with open(path or _DUONG_DAN_YAML, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning("Khong doc duoc phep_tinh.yaml (%s)", type(e).__name__)
        return {"so_kh": [], "cot": [], "db_can_g": [], "db_can": [], "db_tru": []}

    def dich(ds):
        out = []
        for m in ds if isinstance(ds, list) else []:
            try:
                out.append(re.compile(str(m)))
            except re.error:
                logger.warning("phep_tinh.yaml: regex sai bi bo")
        return out

    doc = doc if isinstance(doc, dict) else {}
    cot = []
    for muc in doc.get("cot_theo_cau") or []:
        if isinstance(muc, dict) and isinstance(muc.get("cot"), list) and muc["cot"]:
            m = dich(muc.get("mau"))
            if m:
                cot.append(([str(c) for c in muc["cot"]], m))
    db = doc.get("du_bao_ca") if isinstance(doc.get("du_bao_ca"), dict) else {}
    return {"so_kh": dich(doc.get("so_voi_ke_hoach")), "cot": cot, "db_can_g": dich(db.get("can_giu_dau")),
            "db_can": dich(db.get("can")), "db_tru": dich(db.get("loai_tru"))}


def _phu(path: Optional[str]):
    global _phu_cache
    if path is not None:
        return _nap_phu(path)
    if _phu_cache is None:
        _phu_cache = _nap_phu()
    return _phu_cache


def _khop_cau(cau: Any, ds, hai: Optional[Tuple[str, str]] = None) -> bool:
    # Ca hai ban: mau khong dau tren ban bo dau, mau tieng Han tren ban giu dau (bo dau tach Hangul thanh jamo)
    g, t = hai or _hai_ban(cau)
    return bool(t.strip()) and any(m.search(t) or m.search(g) for m in ds)


def so_voi_ke_hoach(cau: Any, path: Optional[str] = None) -> bool:
    """Cau so thuc te voi ke hoach / muc tieu ("giảm bao nhiêu so với kế hoạch") — khong phai thay doi giua ky."""
    try:
        return _khop_cau(cau, _phu(path)["so_kh"])
    except Exception:  # noqa: BLE001
        return False


def la_du_bao_ca(cau: Any, path: Optional[str] = None) -> bool:
    """Cau du bao cuoi ca / hom nay cua ky dang chay (tang phep tinh lo, H-437) — khong phai du bao tuong lai /
    nhu cau (van ngoai pham vi). Yaml hong -> False (giu luat ngoai pham vi nhu cu)."""
    try:
        p = _phu(path)
        g, t = _hai_ban(cau)
        if not t.strip():
            return False
        can = any(m.search(g) for m in p["db_can_g"]) or any(m.search(t) for m in p["db_can"])
        return can and not any(m.search(t) for m in p["db_tru"])
    except Exception:  # noqa: BLE001
        return False


def cot_theo_cau(cau: Any, rows: Any, path: Optional[str] = None) -> Optional[str]:
    """Cot cua chi so nguoi hoi ("tỷ lệ đạt giảm bao nhiêu" -> plan_attainment_percent). Cau nhac chi so ma bang
    khong co cot nao -> tra ten cot dau danh sach (phep tinh se bao "bảng không có cột", khong lang le doi chi so).
    Khong nhac chi so nao -> None (phep tu chon cot thuc te)."""
    try:
        ds = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        hai = _hai_ban(cau)
        for cots, mau in _phu(path)["cot"]:
            if _khop_cau(cau, mau, hai):
                for c in cots:
                    if ds and all(r.get(c) not in (None, "") for r in ds):
                        return c
                return cots[0]
    except Exception:  # noqa: BLE001
        return None
    return None
