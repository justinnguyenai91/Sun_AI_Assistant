"""
B53b2 — tra loi tat dinh cho cau "line nao ... nhat?" (H03.3, H05.4, H06.3).

Truoc day ca bang line duoc dua cho LLM viet nhan xet; LLM liet ke du moi line nen nguoi
dung khong biet line nao la dap an (va cham eval coi la "tra lai ca bang"). O day:
  - nhan_dien(cau): CHI bat khi chac chan la hoi mot line dung dau theo mot chi so ro
    (dat ke hoach / giam / san luong) va mot chieu ro (cao / thap). Mo ho -> None.
  - tra_loi(spec, rows, locale, ky): tinh HOAN TOAN tu rows (so luon tu du lieu, khong tu
    LLM), 1-2 cau chi neu line dung dau + so cua no. Khong tinh duoc -> None de app.py
    roi ve duong LLM nhu cu.
"""
from __future__ import annotations

import decimal
import math
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

# Cau hoi dai gan nhu chac co them y khac ("... va tai sao"), khong con la cau top-1 don
_CAU_TOI_DA = 300
_KHONG_RONG = re.compile("[​‌‍⁠﻿]")

_VI_HOI_LINE = re.compile(r"\bline\s+nao\b")
_EN_HOI_LINE = re.compile(r"\b(?:which|what)\s+(?:production\s+)?line\b")

# Cau co cac y nay khong con la "chi ra mot line theo mot chi so": de LLM lo
_LOAI = re.compile(
    r"\b(?:tai\s+sao|vi\s+sao|nguyen\s+nhan|why|top\s*\d+|nhung\s+line|cac\s+line|lines|"
    r"may\s+nao|machine|thiet\s+bi|equipment|loi|defect|dung\s+may|downtime|loss|oee|"
    r"tang|increase|rise|grow|ty\s+le\s+loi|model|san\s+pham|"
    # Tra loi tat dinh chi co 1-2 cau so: cau doi them ly do / loc theo ca ma tra loi nhu vay la
    # lang le bo mat phan do (bang khong co cot ca) -> de LLM lo.
    r"ly\s+do|giai\s+thich|reason\w*|explain\w*|because|"
    r"ca\s+(?:dem|ngay|sang|chieu|toi|kip|[123abc])|kip|shift\w*|night)\b")

# Phu dinh dao chieu cau hoi ("khong/chua dat ke hoach nhieu nhat" = dat THAP nhat, "missed the plan
# the most"). Doc chieu dung can hieu ca cau; doan sai thi tra nguoc y -> khong bat, de LLM lo.
_PHU_DINH = re.compile(
    r"\b(?:khong|chua|chang|ko|k|not|no|never|miss\w*|fail\w*|under\w*|short\w*|behind|below|"
    r"don\s*t|didn\s*t|doesn\s*t|isn\s*t|wasn\s*t)\b")

# "ke hoach" / "plan" dung mot minh = hoi so luong ke hoach ("line nao co ke hoach cao nhat"), khong phai
# ty le dat. Chi tinh ty le dat khi cau co chu chi muc dat.
_CO_DAT = re.compile(r"\b(?:dat|achiev\w*|attain\w*|so\s+voi|vs|versus|against|compared)\b")

_GIAM = re.compile(r"\b(?:giam|sut|drop(?:ped)?|decrease[ds]?|decline[ds]?|fell|fall)\b")
_DAT_KH = re.compile(r"\b(?:ke\s+hoach|dat|achiev\w*|attain\w*|plan|target)\b")
_SAN_LUONG = re.compile(r"\b(?:san\s+luong|san\s+xuat|output|production|produced?)\b")

_THAP = re.compile(r"\b(?:(?:thap|it|kem|te|nho|yeu|cham)\s+nhat|lowest|least|worst|smallest|fewest|minimum)\b")
_CAO = re.compile(r"\b(?:(?:cao|nhieu|lon|tot|manh|vuot)\s+nhat|highest|most|best|largest|biggest|greatest|maximum)\b")

_MA_TRONG_CAU = re.compile(r"\b[a-z]{1,6}\d{1,4}[a-z]?\b")
_KY_VIET_TAT = re.compile(r"^(?:t(?:1[0-2]|0?[1-9])|q[1-4])$")

_THANG = re.compile(r"^(\d{4})-(\d{2})")
_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}")
_SO_PHAY_NGHIN = re.compile(r"^-?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
_SO_CHAM_MO_HO = re.compile(r"^-?\d{1,3}(?:\.\d{3})+$")

_COT_LINE = ("lineCode", "line", "line_code")
_COT_TEN = ("lineName", "line_name")
# B53b5: bang computed (ke hoach plan_qty + actual_production_qty, H05.4/H06.3) dung ten metric template
# -> thieu hai ten nay thi tra_loi ra None va LLM liet ke ca bang. Ten cu dung truoc de bang tho giu nguyen.
_COT_KH = ("totalPlanQty", "planQty", "plan_qty")
_COT_TT = ("totalActualQty", "actualQty", "actual_production_qty")


def _chuan(cau: Any) -> str:
    """Thuong, bo dau, bo khoang trang la: so khop chi can mot bo mau khong dau."""
    s = unicodedata.normalize("NFC", str(cau or ""))
    s = _KHONG_RONG.sub("", s).replace(" ", " ").replace(" ", " ")
    s = s.lower().replace("đ", "d")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


def nhan_dien(cau: Any) -> Optional[Dict[str, str]]:
    """{kind: line, order: asc|desc, metric: dat_ke_hoach|giam|san_luong} hoac None khi khong chac."""
    s = _chuan(cau)
    if not s or len(s) > _CAU_TOI_DA:
        return None
    if not (_VI_HOI_LINE.search(s) or _EN_HOI_LINE.search(s)):
        return None
    if _LOAI.search(s) or _PHU_DINH.search(s):
        return None
    # "line nao giam nhieu nhat trong CA01 va MO01": cau gioi han tap line -> tinh tren ca bang se tra sai line.
    # Ma dang chu+so (tru "T8", "Q3" la ky) -> khong bat, de LLM / planner lo.
    if any(not _KY_VIET_TAT.match(m) for m in _MA_TRONG_CAU.findall(s)):
        return None
    giam, dat, sl = bool(_GIAM.search(s)), bool(_DAT_KH.search(s)), bool(_SAN_LUONG.search(s))
    # "giam so voi ke hoach" = chenh voi ke hoach hay giam theo thang? Khong chac -> khong bat
    if giam and dat:
        return None
    if dat and not _CO_DAT.search(s):
        return None
    metric = "giam" if giam else "dat_ke_hoach" if dat else "san_luong" if sl else None
    if not metric:
        return None
    thap, cao = bool(_THAP.search(s)), bool(_CAO.search(s))
    if thap == cao:
        return None
    return {"kind": "line", "order": "asc" if thap else "desc", "metric": metric}


def _so(v: Any) -> Optional[float]:
    """So huu han hoac None. Chuoi "1,234" (phay ngan cach nghin) doc duoc; NaN / inf / rac -> None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    elif isinstance(v, decimal.Decimal):
        # NUMERIC tu DB ra Decimal; nguon nao chua ep sang float (khac dw_reader) van phai doc duoc.
        # sNaN nem loi khi float() -> coi nhu rac; NaN/Infinity/qua lon -> isfinite loai ben duoi
        try:
            f = float(v)
        except (ValueError, ArithmeticError):
            return None
    elif isinstance(v, str):
        t = v.strip().replace(" ", "")
        if _SO_PHAY_NGHIN.match(t):
            t = t.replace(",", "")
        elif _SO_CHAM_MO_HO.match(t):
            # "1.234": kieu VN la 1234, kieu EN la 1,234 -> lech 1000 lan; khong doan, bo dong (dem vao so bo qua)
            return None
        try:
            f = float(t)
        except ValueError:
            return None
    else:
        return None
    return f if math.isfinite(f) else None


def _lay(r: dict, cots: Tuple[str, ...]) -> Any:
    for c in cots:
        if c in r and r.get(c) is not None:
            return r.get(c)
    return None


def _lay_so(r: dict, cots: Tuple[str, ...]) -> Optional[float]:
    """So huu han dau tien theo thu tu ten cot, None khi khong ten nao doc duoc.

    Dong computed co the con ten cu mang NaN / "inf" / rac ben canh ten moi hop le (migrate giua ky):
    chi roi qua khi gia tri la None thi dong bi loai oan -> chon sai line. So am / 0 van la so hop le
    o ten truoc, giu nguyen de buoc loc phia sau xu ly nhu cu.
    """
    for c in cots:
        f = _so(r.get(c))
        if f is not None:
            return f
    return None


def _ma_line(r: dict) -> Optional[str]:
    v = _lay(r, _COT_LINE)
    if isinstance(v, dict):
        v = v.get("code")
    s = str(v).strip() if v is not None else ""
    return s or None


def _thang(r: dict) -> Optional[str]:
    m = _THANG.match(str(r.get("month") or "").strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        return None
    return "%s-%s" % (m.group(1), m.group(2))


def _fmt(x: float, vi: bool, le: int = 0) -> str:
    if le == 0 and abs(x - round(x)) < 1e-9:
        s = "{:,.0f}".format(x)
    else:
        s = "{:,.{n}f}".format(x, n=le or 2)
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") if vi else s


def _ten_thang(m: str, vi: bool) -> str:
    y, mm = m.split("-")
    return "%s/%s" % (mm, y)


def _nhan(ma: str, ten: Dict[str, str]) -> str:
    t = (ten.get(ma) or "").strip()
    return "%s (%s)" % (ma, t) if t and t != ma else ma


def _bo_qua(n: int, vi: bool, ly_do_vi: str, ly_do_en: str) -> str:
    if not n:
        return ""
    return (" (Bỏ qua %d dòng: %s.)" % (n, ly_do_vi)) if vi else (
        " (Skipped %d row%s: %s.)" % (n, "" if n == 1 else "s", ly_do_en))


def _chon(gia_tri: Dict[str, float], order: str, le: int) -> List[str]:
    """Moi line bang nhau o gia tri dung dau (lam tron theo so le hien thi) -> hoa thi neu du."""
    if not gia_tri:
        return []
    lam = {k: round(v, le) for k, v in gia_tri.items()}
    dinh = min(lam.values()) if order == "asc" else max(lam.values())
    return sorted(k for k, v in lam.items() if v == dinh)


def _ky_thang(ky: Any) -> Optional[Tuple[str, str]]:
    if not isinstance(ky, (tuple, list)) or len(ky) != 2:
        return None
    a, b = (str(x or "").strip() for x in ky)
    if not (_NGAY.match(a) and _NGAY.match(b)):
        return None
    return (a[:7], b[:7]) if a[:7] <= b[:7] else (b[:7], a[:7])


def tra_loi(spec: Any, rows: Any, locale: Any = "vi", ky: Any = None) -> Optional[str]:
    """Cau tra loi 1-2 cau tu rows, hoac None (de roi ve LLM). ky = (from, to) cua ke hoach da chay."""
    if not isinstance(spec, dict) or spec.get("kind") != "line":
        return None
    order, metric = spec.get("order"), spec.get("metric")
    if order not in ("asc", "desc") or metric not in ("dat_ke_hoach", "giam", "san_luong"):
        return None
    loc = str(locale or "vi").lower()
    if not (loc.startswith("vi") or loc.startswith("en")):
        return None
    vi = loc.startswith("vi")
    if not isinstance(rows, list):
        return None
    real = [r for r in rows if isinstance(r, dict)]
    if not real or not any(_ma_line(r) for r in real):
        return None
    ten: Dict[str, str] = {}
    for r in real:
        ma, t = _ma_line(r), _lay(r, _COT_TEN)
        if ma and isinstance(t, str) and t.strip():
            ten.setdefault(ma, t.strip())
    if metric == "giam":
        return _tra_loi_giam(real, order, vi, ky, ten)
    return _tra_loi_tong(real, order, metric, vi, ten)


def _tra_loi_tong(real: List[dict], order: str, metric: str, vi: bool, ten: Dict[str, str]) -> Optional[str]:
    can_kh = metric == "dat_ke_hoach"
    if not any(_lay(r, _COT_TT) is not None for r in real) or (can_kh and not any(
            _lay(r, _COT_KH) is not None for r in real)):
        return None
    kh: Dict[str, float] = {}
    tt: Dict[str, float] = {}
    so_dong: Dict[str, int] = {}
    bo = 0
    for r in real:
        ma, a = _ma_line(r), _lay_so(r, _COT_TT)
        p = _lay_so(r, _COT_KH) if can_kh else 0.0
        # Thuc te am vo nghia nhu ke hoach <= 0: chan ca hai phia tu / mau, bo nguyen dong (cung mot tap)
        if not ma or a is None or p is None or a < 0:
            bo += 1
            continue
        tt[ma] = tt.get(ma, 0.0) + a
        kh[ma] = kh.get(ma, 0.0) + p
        so_dong[ma] = so_dong.get(ma, 0) + 1
    if can_kh:
        # Ke hoach <= 0 thi ty le dat vo nghia (chia 0 / am) -> bo ca line, dem so dong cua no
        for ma in [m for m, p in kh.items() if p <= 0]:
            bo += so_dong[ma]
            kh.pop(ma), tt.pop(ma)
        gia_tri = {m: tt[m] / kh[m] * 100.0 for m in kh}
        le = 2
    else:
        gia_tri = dict(tt)
        le = 0
    # Tong vuot float (1e308 + 1e308 = inf) -> khong xep hang duoc tren gia tri do
    for ma in [m for m in gia_tri if not (math.isfinite(gia_tri[m]) and math.isfinite(tt[m])
                                         and math.isfinite(kh.get(m, 0.0)))]:
        bo += so_dong[ma]
        gia_tri.pop(ma)
    top = _chon(gia_tri, order, le)
    if not top:
        return None
    if can_kh:
        ly_vi, ly_en = "kế hoạch ≤ 0 hoặc số không hợp lệ", "plan ≤ 0 or invalid numbers"
    else:
        ly_vi, ly_en = "số không hợp lệ", "invalid numbers"
    du = _bo_qua(bo, vi, ly_vi, ly_en)

    def mo_ta(m: str) -> str:
        if can_kh:
            pct = _fmt(round(gia_tri[m], 2), vi, 2) + "%"
            return ("%s: thực tế %s / kế hoạch %s = %s" if vi else "%s: actual %s / plan %s = %s") % (
                _nhan(m, ten), _fmt(tt[m], vi), _fmt(kh[m], vi), pct)
        return "%s: %s" % (_nhan(m, ten), _fmt(tt[m], vi))

    if vi:
        chi_so = ("đạt kế hoạch " if can_kh else "có sản lượng thực tế ") + ("thấp nhất" if order == "asc" else "cao nhất")
        if len(top) == 1:
            return "Line %s là %s.%s" % (chi_so, mo_ta(top[0]), du)
        return "Có %d line cùng %s: %s.%s" % (len(top), chi_so, "; ".join(mo_ta(m) for m in top), du)
    chi_so = ("the lowest" if order == "asc" else "the highest") + (
        " plan achievement" if can_kh else " actual output")
    if len(top) == 1:
        return "The line with %s is %s.%s" % (chi_so, mo_ta(top[0]), du)
    return "%d lines tie for %s: %s.%s" % (len(top), chi_so, "; ".join(mo_ta(m) for m in top), du)


def _tra_loi_giam(real: List[dict], order: str, vi: bool, ky: Any, ten: Dict[str, str]) -> Optional[str]:
    co_thang = [m for m in (_thang(r) for r in real) if m]
    if not co_thang:
        # Bang khong tach theo thang -> khong co gi de so; de LLM / luong khac lo
        return None
    if not any(_lay(r, _COT_TT) is not None for r in real):
        return None
    hien = sorted(set(co_thang))
    kt = _ky_thang(ky)
    m1, m2 = kt if kt else (hien[0], hien[-1])
    if m1 == m2:
        if vi:
            return ("Kỳ đang xem chỉ có tháng %s nên chưa so được mức giảm giữa hai tháng; "
                    "hãy nêu hai tháng cần so (ví dụ tháng 7 và tháng 8/2026)." % _ten_thang(m1, vi))
        return ("The period only covers %s, so there is no month-to-month drop to compare; "
                "please name the two months to compare." % _ten_thang(m1, vi))
    thieu = [m for m in (m1, m2) if m not in hien]
    if thieu:
        # Ca thang vang mat trong bang = thieu du lieu, khong phai moi line giam ve 0: noi ro, khong doan
        ds = ", ".join(_ten_thang(m, vi) for m in thieu)
        if vi:
            return "Dữ liệu không có số của tháng %s nên chưa tính được line nào giảm nhiều nhất." % ds
        return "There is no data for %s, so the line with the largest drop cannot be computed." % ds
    dau: Dict[str, float] = {}
    cuoi: Dict[str, float] = {}
    bo = 0
    for r in real:
        ma, m, a = _ma_line(r), _thang(r), _lay_so(r, _COT_TT)
        if m not in (m1, m2):
            continue
        if not ma or a is None or a < 0:
            bo += 1
            continue
        dau.setdefault(ma, 0.0)
        cuoi.setdefault(ma, 0.0)
        # Line khong chay thang cuoi = giam het (cung cach tinh voi dap an eval prod_drop_by_line)
        (dau if m == m1 else cuoi)[ma] += a
    du = _bo_qua(bo, vi, "số không hợp lệ", "invalid numbers")
    tu, den = _ten_thang(m1, vi), _ten_thang(m2, vi)
    # Ca thang bang 0 o moi line: buoc dien ky thieu (B09d2c) chen dong 0 cho thang khong co du lieu ->
    # khong phan biet duoc "khong san xuat" voi "thieu so" -> noi ro, khong tuyen bo line nao giam het.
    rong = [m for m, d in ((m1, dau), (m2, cuoi)) if not any(v > 0 for v in d.values())]
    if rong:
        ds = ", ".join(_ten_thang(m, vi) for m in rong)
        if vi:
            return ("Tháng %s không có sản lượng thực tế nào (toàn 0 hoặc thiếu số) nên chưa so được "
                    "line nào giảm nhiều nhất.%s" % (ds, du))
        return "%s has no actual output at all (all zero or missing), so the drop cannot be compared.%s" % (ds, du)
    giam = {k: dau[k] - cuoi[k] for k in dau}
    for k in [k for k, v in giam.items() if not math.isfinite(v)]:
        giam.pop(k)
    giam_duong = {k: v for k, v in giam.items() if v > 0}
    if not giam_duong:
        if vi:
            return "Không có line nào giảm sản lượng thực tế từ %s sang %s.%s" % (tu, den, du)
        return "No line's actual output dropped from %s to %s.%s" % (tu, den, du)
    top = _chon(giam_duong, order, 0)

    def mo_ta(m: str) -> str:
        return ("%s: %s → %s, giảm %s" if vi else "%s: %s → %s, down %s") % (
            _nhan(m, ten), _fmt(dau[m], vi), _fmt(cuoi[m], vi), _fmt(giam[m], vi))

    if vi:
        chi_so = "giảm " + ("ít nhất" if order == "asc" else "nhiều nhất")
        if len(top) == 1:
            return "Line %s từ %s sang %s là %s.%s" % (chi_so, tu, den, mo_ta(top[0]), du)
        return "Có %d line cùng %s từ %s sang %s: %s.%s" % (
            len(top), chi_so, tu, den, "; ".join(mo_ta(m) for m in top), du)
    chi_so = "the " + ("smallest" if order == "asc" else "largest") + " drop"
    if len(top) == 1:
        return "The line with %s from %s to %s is %s.%s" % (chi_so, tu, den, mo_ta(top[0]), du)
    return "%d lines tie for %s from %s to %s: %s.%s" % (
        len(top), chi_so, tu, den, "; ".join(mo_ta(m) for m in top), du)
