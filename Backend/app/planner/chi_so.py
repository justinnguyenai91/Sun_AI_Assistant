"""B65-1 (tang 2a) — MOT nguon cho moi phep tinh chi so ty le cua Sun.

Truoc day moi duong (enrich_rows, chi_ra_top, oee_service, synthesis...) tu chia lay %, moi cho mot kieu
lam tron / mot kieu bat mau 0 -> cung mot bang ra hai so khac nhau. Tu nay moi duong goi ham o day.

Luat chu SP:
  - H40 a: "hieu suat" / performance = OP cua OEE (khong phai thuc te / ke hoach).
  - H42 b: gop nhieu dong = TONG tu / TONG mau. KHONG BAO GIO lay trung binh cong cac %.
    Bang thieu cot tu / mau (vd chi co cot "OEE %") -> tra "khong gop" kem ly do, khong doan.
  - Luat 21/09 (kho-du-lieu-MES.md): OEE line lay lich process cuoi; trung binh OEE chi danh cho OEE MAY
    (oee_trung_binh_may), hien chua noi nao goi.

Chi dung stdlib. Moi ham khong nem loi voi dau vao rac (chuoi, None, NaN, inf, am, mau 0): khong chac -> None.
"""
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# Ky tu vo hinh hay lot vao so dan tu Excel / web: ZWSP, ZWNJ, ZWJ, BOM, NBSP, NNBSP, thin space
_KY_TU_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿    \t\r\n"), None)
_SO_NGUYEN = re.compile(r"^\d+$")
_PHAY_THAP_PHAN = re.compile(r"^\d+,\d+$")
# Nhom nghin (1.234.567 / 1,234,567): chi nhan khi moi nhom sau dung 3 chu so; lech -> khong chac -> None
_NGHIN = {".": re.compile(r"^\d{1,3}(?:\.\d{3})+$"), ",": re.compile(r"^\d{1,3}(?:,\d{3})+$")}
# "1,234" mo ho: nhom nghin EN hay thap phan VN. Nhom nghin khong bao gio mo dau bang 0 -> "0,125" khong khop.
_NGHIN_EN_MO_HO = re.compile(r"^[1-9]\d{0,2},\d{3}$")


def so(v: Any) -> Optional[float]:
    """So thuc huu han tu so hoac chuoi; khong chac la so nao -> None.

    So lieu API MES / kho theo kieu EN, nen luat giu nguyen moi chuoi float() doc duoc truoc day:
      - khong co dau phay, toi da mot dau cham -> float() ("1.234" = 1.234, "1e5" = 100000 nhu cu);
      - chi co dau phay: mot dau + dung 3 chu so sau, khong mo dau 0 -> nghin EN ("1,234" = 1234, Sun tu in
        "{:,}"); mot dau con lai -> thap phan VN ("95,5", "0,125", "12,50"); nhieu dau -> nhom nghin;
      - nhieu dau cham, khong phay -> nhom nghin ("1.234.567");
      - co ca cham lan phay -> dau xuat hien SAU CUNG la dau thap phan ("1.234,5" / "1,234.5");
      - nhom nghin lech 3 chu so, lap dau thap phan... -> khong chac -> None.
    Doc them "95%", ZWSP / NBSP / dau tru unicode. bool khong phai so lieu MES -> None.
    """
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            f = float(v)
        except (OverflowError, ValueError):
            return None
        return f if math.isfinite(f) else None
    if not isinstance(v, str):
        # Decimal / numpy scalar: doc qua float neu duoc; kieu la (dict, list...) -> None
        try:
            f = float(v)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    t = v.translate(_KY_TU_AN).replace("−", "-")
    if t.endswith("%"):
        t = t[:-1]
    if not t:
        return None
    if "," not in t and t.count(".") <= 1:
        # Duong cu (float) — giu y het de khong doi so cua chuoi EN nao dang doc dung
        try:
            f = float(t)
        except (ValueError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    dau = 1.0
    if t[:1] in ("-", "+"):
        dau = -1.0 if t[0] == "-" else 1.0
        t = t[1:]
    co_cham, co_phay = "." in t, "," in t
    if co_cham and co_phay:
        tp = "." if t.rfind(".") > t.rfind(",") else ","
        nguyen, _, le = t.rpartition(tp)
        nghin = "," if tp == "." else "."
        # Phan nguyen phai la nhom nghin dung kieu cua dau con lai, phan le chi chu so
        if not _NGHIN[nghin].match(nguyen) or not _SO_NGUYEN.match(le):
            return None
        f = float(nguyen.replace(nghin, "") + "." + le)
    elif co_phay and t.count(",") == 1:
        if _NGHIN_EN_MO_HO.match(t):
            # "1,234" mo ho: Sun tu in so bang "{:,}" -> doc la nghin EN. Truoc day so() doc 1.234 con so_bang
            # doc 1234 -> cung mot o ra hai so (enrich_rows "1,000"/"500" ra 50000%). Gio chi mot luat.
            f = float(t.replace(",", ""))
        elif not _PHAY_THAP_PHAN.match(t):
            return None
        else:
            f = float(t.replace(",", "."))
    else:
        sep = "," if co_phay else "."
        if not _NGHIN[sep].match(t):
            return None
        f = float(t.replace(sep, ""))
    f *= dau
    return f if math.isfinite(f) else None


# Ten cu giu lam alias: so() da gom luat "1,200" = 1200 -> moi duong doc so cung mot ket qua.
so_bang = so


def ty_le(tu: Any, mau: Any) -> Optional[float]:
    """tu / mau x 100, CHUA lam tron. Mau <= 0, tu / mau khong doc duoc hay khong huu han -> None."""
    t, m = so(tu), so(mau)
    if t is None or m is None or m <= 0:
        return None
    try:
        v = (t / m) * 100
    except (OverflowError, ZeroDivisionError):
        return None
    return v if math.isfinite(v) else None


def _tron(v: Optional[float], le: int = 2) -> Optional[float]:
    return None if v is None else round(v, le)


def ty_le_dat(thuc_te: Any, ke_hoach: Any) -> Optional[float]:
    """Ty le dat ke hoach % (lam tron 2). Thuc te am van ra so (am that la du lieu can bao, khong giau)."""
    return _tron(ty_le(thuc_te, ke_hoach))


def ty_le_loi(loi: Any, thuc_te: Any) -> Optional[float]:
    """Ty le loi % tren san luong thuc te (lam tron 2)."""
    return _tron(ty_le(loi, thuc_te))


def yield_(thuc_te: Any, loi: Any) -> Optional[float]:
    """Ty le hang tot % = (thuc te - loi) / thuc te (lam tron 2)."""
    a, d = so(thuc_te), so(loi)
    if a is None or d is None:
        return None
    return _tron(ty_le(a - d, a))


def ppm(loi: Any, tong: Any) -> Optional[float]:
    """So loi tren mot trieu (lam tron 2)."""
    v = ty_le(loi, tong)
    return None if v is None else round(v * 10000, 2)


def _ty_le_ca_am(tu: float, mau: float) -> Optional[float]:
    """Nhu ty_le nhung mau am van chia (luat 5: so vo ly van hien roi binh luan). Chi mau 0 -> None.
    Dung cho OA / OQ cua TUNG dong; gop nhieu dong (ty_le) van chan mau <= 0."""
    if mau == 0:
        return None
    try:
        v = (tu / mau) * 100
    except (OverflowError, ZeroDivisionError):
        return None
    return v if math.isfinite(v) else None


def oa(work_minutes: Any, loss_minutes: Any) -> Optional[float]:
    """OA % = (phut lich - phut dung) / phut lich, CHUA lam tron (OEE nhan tiep tren so chua tron).
    Lich am / phut dung am van ra so (giong 12273de) — nguoi goi gan ghi chu "bat thuong"."""
    w, l = so(work_minutes), so(loss_minutes)
    if w is None or l is None:
        return None
    return _ty_le_ca_am(w - l, w)


def op(ideal_minutes: Any, operating_minutes: Any) -> Optional[float]:
    """OP % (H40: day chinh la "hieu suat") = phut ly thuyet / phut van hanh, CHUA lam tron."""
    return ty_le(ideal_minutes, operating_minutes)


def oq(actual_qty: Any, defect_qty: Any) -> Optional[float]:
    """OQ % = (san luong - loi) / san luong, CHUA lam tron. San luong am van ra so (bat thuong), 0 -> None."""
    a, d = so(actual_qty), so(defect_qty)
    if a is None or d is None:
        return None
    return _ty_le_ca_am(a - d, a)


def oee(oa_pct: Any, op_pct: Any, oq_pct: Any) -> Optional[float]:
    """OEE % = OA x OP x OQ / 10000, CHUA lam tron. Thieu mot thanh phan -> None (khong gia dinh 100)."""
    a, p, q = so(oa_pct), so(op_pct), so(oq_pct)
    if a is None or p is None or q is None:
        return None
    try:
        v = a * p * q / 10000
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


# ------------------------------------------------------------------ gop nhieu dong (H42 b)
# Moi chi so: (cot tu, cot mau). Cot liet ke theo thu tu uu tien — ten tong hop truoc ten tung lenh, nhu
# enrich_rows. "_hieu" = tu tinh bang cot dau tru cot sau (yield / OQ / OA).
_SL = ("totalActualQty", "actualQty", "actual_qty")
_KH = ("totalPlanQty", "planQty", "plan_qty")
_LOI = ("totalDefectQty", "defectQty", "defect_count", "defect_qty")
_WORK = ("work_minutes",)
_LOSS = ("loss_minutes",)
_OPER = ("operating_minutes",)
_IDEAL = ("ideal_minutes",)

_TEN = {
    "plan_attainment": "plan_attainment", "plan_attainment_percent": "plan_attainment", "ty_le_dat": "plan_attainment",
    "defect": "defect", "defect_percent": "defect", "defect_rate": "defect", "ty_le_loi": "defect",
    "yield": "yield", "yield_percent": "yield", "yield_rate": "yield",
    "oa": "oa", "oa_pct": "oa", "availability_pct": "oa", "availability_rate": "oa",
    "op": "op", "op_pct": "op", "performance_rate": "op",
    "oq": "oq", "oq_pct": "oq", "quality_rate": "oq",
    "oee": "oee", "oee_pct": "oee",
}

KHONG_GOP = "không gộp"
CACH_GOP = "Σtử ÷ Σmẫu"


def _cot(r: dict, cots: Sequence[str]) -> Tuple[Optional[str], Optional[float]]:
    """(ten cot, so) cua cot dau tien DOC DUOC theo thu tu uu tien. Ten truoc co mat ma hong (NaN / rac — migrate
    giua ky con sot ten cu) thi roi qua ten sau; khong ten nao doc duoc -> (ten co mat dau tien, None)."""
    co_mat = None
    for c in cots:
        if c in r and r.get(c) not in (None, ""):
            v = so(r.get(c))
            if v is not None:
                return c, v
            co_mat = co_mat or c
    return co_mat, None


def _khong_gop(ten: str, ly_do: str, n: int) -> Dict[str, Any]:
    return {"chi_so": ten, "gop": False, "cach_gop": KHONG_GOP, "ly_do": ly_do,
            "tu": None, "mau": None, "gia_tri": None, "so_dong": n}


def _tong(rows: List[dict], ten: str, phan: Dict[str, Sequence[str]]) -> Tuple[Optional[Dict[str, float]], str]:
    """Cong tung phan qua moi dong. Dong thieu / so khong doc duoc / so am -> (None, ly do)."""
    tong = {k: 0.0 for k in phan}
    for i, r in enumerate(rows, 1):
        for k, cots in phan.items():
            c, v = _cot(r, cots)
            if c is None:
                return None, "dòng %d thiếu cột %s" % (i, "/".join(cots))
            if v is None:
                return None, "dòng %d cột %s không đọc được số (%r)" % (i, c, r.get(c))
            if v < 0:
                return None, "dòng %d cột %s âm (%s)" % (i, c, v)
            tong[k] += v
    for k, v in tong.items():
        if not math.isfinite(v):
            return None, "tổng %s không hữu hạn" % k
    return tong, ""


def _co_cot_pct(rows: List[dict]) -> bool:
    # Bang co cot ty le da tinh san (oee_pct, plan_attainment_percent, "OEE %") -> ly do phai noi ro vi sao
    # khong lay trung binh cac cot do
    def la_pct(k: Any) -> bool:
        k = str(k)
        return "%" in k or k.endswith("_pct") or k.endswith("_percent")
    return any(isinstance(r, dict) and any(la_pct(k) for k in r) for r in rows)


def _gop_mot(rows: List[dict], ten: str) -> Dict[str, Any]:
    n = len(rows)
    if ten == "plan_attainment":
        phan = {"tu": _SL, "mau": _KH}
    elif ten == "defect":
        phan = {"tu": _LOI, "mau": _SL}
    elif ten in ("yield", "oq"):
        phan = {"sl": _SL, "loi": _LOI}
    elif ten == "oa":
        phan = {"work": _WORK, "loss": _LOSS}
    elif ten == "op":
        phan = {"ideal": _IDEAL, "oper": _OPER}
    else:
        return _khong_gop(ten, "chỉ số không biết cách gộp", n)
    tong, ly_do = _tong(rows, ten, phan)
    if tong is None:
        if ly_do.startswith("dòng") and "thiếu cột" in ly_do and _co_cot_pct(rows):
            ly_do += " — bảng chỉ có cột %, không lấy trung bình cộng %"
        return _khong_gop(ten, ly_do, n)
    if ten in ("plan_attainment", "defect"):
        tu, mau = tong["tu"], tong["mau"]
    elif ten in ("yield", "oq"):
        tu, mau = tong["sl"] - tong["loi"], tong["sl"]
    elif ten == "oa":
        tu, mau = tong["work"] - tong["loss"], tong["work"]
    else:
        tu, mau = tong["ideal"], tong["oper"]
    v = ty_le(tu, mau)
    if v is None:
        return _khong_gop(ten, "tổng mẫu ≤ 0 (%s)" % mau, n)
    return {"chi_so": ten, "gop": True, "cach_gop": CACH_GOP, "ly_do": None,
            "tu": tu, "mau": mau, "gia_tri": round(v, 2), "so_dong": n}


def gop(rows: Iterable[Any], chi_so: str) -> Dict[str, Any]:
    """Gop nhieu dong thanh MOT so theo H42 b: Σtu ÷ Σmau x 100.

    Tra ve dict {chi_so, gop, cach_gop, ly_do, tu, mau, gia_tri, so_dong}; gop False -> gia_tri None + ly_do.
    OEE: gop OA / OP / OQ tu Σ phut (work / loss / operating / ideal) va Σ san luong / loi roi nhan — them
    khoa "thanh_phan". Bang chi co cot % -> khong gop (KHONG lay trung binh cong %).
    """
    ten = _TEN.get(str(chi_so or "").strip(), str(chi_so or "").strip())
    try:
        ds = [r for r in (rows or []) if isinstance(r, dict)]
    except TypeError:
        ds = []
    if not ds:
        return _khong_gop(ten, "không có dòng", 0)
    if ten != "oee":
        return _gop_mot(ds, ten)
    tp = {k: _gop_mot(ds, k) for k in ("oa", "op", "oq")}
    hong = [k for k, g in tp.items() if not g["gop"]]
    if hong:
        out = _khong_gop("oee", "; ".join("%s: %s" % (k.upper(), tp[k]["ly_do"]) for k in hong), len(ds))
        out["thanh_phan"] = tp
        return out
    # Nhan tren so CHUA lam tron nhu oee_service._view_oee, roi moi tron
    v = oee(ty_le(tp["oa"]["tu"], tp["oa"]["mau"]), ty_le(tp["op"]["tu"], tp["op"]["mau"]),
            ty_le(tp["oq"]["tu"], tp["oq"]["mau"]))
    if v is None:
        out = _khong_gop("oee", "OA × OP × OQ không hữu hạn", len(ds))
        out["thanh_phan"] = tp
        return out
    return {"chi_so": "oee", "gop": True, "cach_gop": "OA × OP × OQ, mỗi phần " + CACH_GOP, "ly_do": None,
            "tu": None, "mau": None, "gia_tri": round(v, 2), "so_dong": len(ds), "thanh_phan": tp}


def oee_trung_binh_may(gia_tri_may: Iterable[Any]) -> Optional[float]:
    """Trung binh OEE cac MAY (luat 21/09) — ngoai le duy nhat duoc lay trung binh cong. Chi dung cho OEE may,
    khong dung cho line / nha may (H42 b). Co gia tri khong doc duoc -> None, khong bo qua am tham."""
    try:
        ds = list(gia_tri_may or [])
    except TypeError:
        return None
    vals = [so(v) for v in ds]
    if not vals or any(v is None for v in vals):
        return None
    return round(sum(vals) / len(vals), 2)
