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

from app.ai import khung_tra_loi as ktl
from app.planner import chi_so as _chi_so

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
    if isinstance(v, str):
        t = v.strip().replace(" ", "")
        if _SO_CHAM_MO_HO.match(t):
            # "1.234": kieu VN la 1234, kieu EN la 1,234 -> lech 1000 lan; khong doan, bo dong (dem vao so bo qua).
            # Dat TRUOC chi_so.so (no doc "1.234" = 1.234 cho so lieu API) de chi_ra_top giu dung hanh vi cu.
            return None
    elif v is not None and not isinstance(v, (bool, int, float, decimal.Decimal)):
        # Kieu la (dict, list, numpy...): truoc day khong doc -> giu nguyen None, khong ep kieu doan
        return None
    # B65-2: con lai cung mot luat voi moi duong (chi_so.so): "95,5" = 95.5 (truoc day None), "1,234" = 1234,
    # "1,234.5" = 1234.5; bool / Decimal sNaN / int qua lon / NaN / inf -> None nhu cu
    return _chi_so.so(v)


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


def _ma_sach(v: Any) -> Optional[str]:
    """Lam sach MOT gia tri ma (lop 1 de-bai MUSE-C13): str/int (khong bool), dict lay 1 tang "code"."""
    if isinstance(v, dict):
        v = v.get("code")
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        v = str(v)
    if not isinstance(v, str):
        return None
    s = "".join(c for c in v if unicodedata.category(c) != "Cf").strip()
    if not s:
        return None
    for c in s:
        if unicodedata.category(c) == "Cc" or c in ("\u2028", "\u2029"):
            return None
    return s


def _ma_cot(r: dict, cots: Tuple[str, ...]) -> Optional[str]:
    """Duyet cot theo thu tu uu tien; cot hong/rong -> roi qua cot sau."""
    for c in cots:
        if c not in r:
            continue
        m = _ma_sach(r.get(c))
        if m is not None:
            return m
    return None


def _ten_sach(v: Any) -> Optional[str]:
    """Lam sach TEN dung chung (lop 2 de-bai MUSE-C13)."""
    if not isinstance(v, str):
        return None
    s = "".join(c for c in v if unicodedata.category(c) not in ("Cf", "Cs"))
    s = "".join(" " if (unicodedata.category(c) == "Cc" or c in ("\u2028", "\u2029") or c.isspace()) else c
                for c in s)
    s = re.sub(r" +", " ", s).strip()
    if not s:
        return None
    if len(s) > 80:
        s = s[:80].rstrip()
        if not s:
            return None
    return s


def _ten_cot(r: dict, cots: Tuple[str, ...]) -> Optional[str]:
    for c in cots:
        if c not in r:
            continue
        t = _ten_sach(r.get(c))
        if t is not None:
            return t
    return None


def _ma_line(r: dict) -> Optional[str]:
    return _ma_cot(r, _COT_LINE)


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


def _bo_qua(n: int, loc: Any, ly_do: str) -> str:
    """Ghi chu "bo qua n dong"; ly_do = MA cau ly do o khung_tra_loi (cr_ly_*). loc = locale (cau do ktl chon)."""
    if not n:
        return ""
    return ktl.cau("cr_bo_qua", loc, n=n, s="" if n == 1 else "s", ly=ktl.cau(ly_do, loc))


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


def _ghi_nguon(kq: Optional[str]) -> Optional[str]:
    """B65-2b: cau tat dinh do ma tinh tu rows (hieu "giam 20.758", tong theo line "313 loi") -> ghi lam nguon cho
    tang 7. Thieu buoc nay kiem_so coi so do la so la (H03.3, H11.2 eval 9869) du so khong qua LLM."""
    if isinstance(kq, str) and kq:
        try:
            from app.ai import kiem_so
            kiem_so.ghi_nguon(van_ban=kq)
        except Exception:  # noqa: BLE001 — tang log khong duoc lam hong cau tra loi
            pass
    return kq


def tra_loi(spec: Any, rows: Any, locale: Any = "vi", ky: Any = None, _ra: Optional[list] = None) -> Optional[str]:
    """Cau tra loi 1-2 cau tu rows, hoac None (de roi ve LLM). ky = (from, to) cua ke hoach da chay."""
    return _ghi_nguon(_tra_loi(spec, rows, locale, ky, _ra))


def _tra_loi(spec: Any, rows: Any, locale: Any = "vi", ky: Any = None, _ra: Optional[list] = None) -> Optional[str]:
    if not isinstance(spec, dict) or spec.get("kind") != "line":
        return None
    order, metric = spec.get("order"), spec.get("metric")
    if order not in ("asc", "desc") or metric not in ("dat_ke_hoach", "giam", "san_luong"):
        return None
    # Ngon ngu do ktl.ngon_ngu quyet (C24L: la -> en); moi locale deu co cau, khong con roi ve LLM vi locale
    if not isinstance(rows, list):
        return None
    real = [r for r in rows if isinstance(r, dict)]
    if not real or not any(_ma_line(r) for r in real):
        return None
    ten: Dict[str, str] = {}
    for r in real:
        ma, t = _ma_line(r), _ten_cot(r, _COT_TEN)
        if ma and t:
            ten.setdefault(ma, t)
    if metric == "giam":
        return _tra_loi_giam(real, order, locale, ky, ten, _ra)
    return _tra_loi_tong(real, order, metric, locale, ten, _ra)


def _tra_loi_tong(real: List[dict], order: str, metric: str, loc: Any, ten: Dict[str, str],
                  _ra: Optional[list] = None) -> Optional[str]:
    vi = ktl.ngon_ngu(loc) == 0  # chi de dinh dang so (dau cham / phay); cau do ktl dung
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
        # B65-1: cung phep chia voi moi duong khac (chi_so); tong tran float -> None, loai o vong duoi
        gia_tri = {m: _chi_so.ty_le(tt[m], kh[m]) for m in kh}
        le = 2
    else:
        gia_tri = dict(tt)
        le = 0
    # Tong vuot float (1e308 + 1e308 = inf) -> khong xep hang duoc tren gia tri do
    for ma in [m for m in gia_tri if gia_tri[m] is None or not (math.isfinite(gia_tri[m]) and math.isfinite(tt[m])
                                         and math.isfinite(kh.get(m, 0.0)))]:
        bo += so_dong[ma]
        gia_tri.pop(ma)
    top = _chon(gia_tri, order, le)
    if not top:
        return None
    if _ra is not None:
        _ra.extend(top)
    du = _bo_qua(bo, loc, "cr_ly_kh" if can_kh else "cr_ly_so")

    def mo_ta(m: str) -> str:
        if can_kh:
            pct = _fmt(round(gia_tri[m], 2), vi, 2) + "%"
            return ktl.cau("cr_mo_ta_kh", loc, nhan=_nhan(m, ten), tt=_fmt(tt[m], vi), kh=_fmt(kh[m], vi), pct=pct)
        return "%s: %s" % (_nhan(m, ten), _fmt(tt[m], vi))

    cs = ktl.cau("cr_tong_" + ("kh" if can_kh else "sl") + "_" + order, loc)
    if len(top) == 1:
        return ktl.cau("cr_tong_mot", loc, cs=cs, mt=mo_ta(top[0]), du=du)
    return ktl.cau("cr_tong_nhieu", loc, n=len(top), cs=cs, ds="; ".join(mo_ta(m) for m in top), du=du)


def _tra_loi_giam(real: List[dict], order: str, loc: Any, ky: Any, ten: Dict[str, str],
                  _ra: Optional[list] = None) -> Optional[str]:
    vi = ktl.ngon_ngu(loc) == 0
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
        return ktl.cau("cr_giam_mot_thang", loc, m=_ten_thang(m1, vi))
    thieu = [m for m in (m1, m2) if m not in hien]
    if thieu:
        # Ca thang vang mat trong bang = thieu du lieu, khong phai moi line giam ve 0: noi ro, khong doan
        return ktl.cau("cr_giam_thieu_thang", loc, ds=", ".join(_ten_thang(m, vi) for m in thieu))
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
    du = _bo_qua(bo, loc, "cr_ly_so")
    tu, den = _ten_thang(m1, vi), _ten_thang(m2, vi)
    # Ca thang bang 0 o moi line: buoc dien ky thieu (B09d2c) chen dong 0 cho thang khong co du lieu ->
    # khong phan biet duoc "khong san xuat" voi "thieu so" -> noi ro, khong tuyen bo line nao giam het.
    rong = [m for m, d in ((m1, dau), (m2, cuoi)) if not any(v > 0 for v in d.values())]
    if rong:
        return ktl.cau("cr_giam_rong", loc, ds=", ".join(_ten_thang(m, vi) for m in rong), du=du)
    giam = {k: dau[k] - cuoi[k] for k in dau}
    for k in [k for k, v in giam.items() if not math.isfinite(v)]:
        giam.pop(k)
    giam_duong = {k: v for k, v in giam.items() if v > 0}
    if not giam_duong:
        return ktl.cau("cr_giam_khong", loc, tu=tu, den=den, du=du)
    top = _chon(giam_duong, order, 0)
    if _ra is not None:
        _ra.extend(top)

    def mo_ta(m: str) -> str:
        return ktl.cau("cr_giam_mo_ta", loc, nhan=_nhan(m, ten), dau=_fmt(dau[m], vi), cuoi=_fmt(cuoi[m], vi),
                       giam=_fmt(giam[m], vi))

    cs = ktl.cau("cr_giam_" + order, loc)
    if len(top) == 1:
        return ktl.cau("cr_giam_mot", loc, cs=cs, tu=tu, den=den, mt=mo_ta(top[0]), du=du)
    return ktl.cau("cr_giam_nhieu", loc, n=len(top), cs=cs, tu=tu, den=den, ds="; ".join(mo_ta(m) for m in top), du=du)


# ================================================================================================ B53e1
# "may nao dung lau nhat?" (H04.2/H10.2/H14.2), "line nao bi loi nhieu nhat?" (H11.2), "line nao thap nhat?" tren
# bang OEE (H12.2): Sun chi dung top nhung LLM viet them "may tiep theo / khuyen nghi MO01" -> nguoi doc lai thay
# ca bang. Cau hoi o day thuong KHONG neu chi so (H10.2 "may nao nhieu nhat?") -> chi so suy tu entity cua ke hoach
# da chay, khong tu cau. Moi do mo ho (chieu, chi so, gioi han them) -> None, app.py giu duong LLM nhu cu.

_VI_HOI_MAY = re.compile(r"\b(?:may|thiet\s+bi)\s+nao\b")
_EN_HOI_MAY = re.compile(r"\b(?:which|what)\s+(?:machine|equipment)\b")

# Danh sach tu DUOC PHEP: cau co tu nao ngoai danh sach (trieu chung "tray day", nguyen nhan "hong khuon", ca, model,
# "va", "bao nhieu", "moi nhat"...) co the gioi han / doi y cau hoi ma bang dang co khong tach duoc -> khong bat.
# Hep hon la an toan: roi ve LLM chi la hanh vi cu.
_TU_CHUNG = frozenset((
    "line", "nao", "which", "what", "la", "cua", "co", "has", "have", "had", "is", "was", "are", "were", "the",
    "a", "an", "of", "in", "on", "at", "for", "during", "by", "trong", "o", "tai", "thi", "vay", "the", "nhi", "nhe",
    "day", "nhat", "thang", "nam", "quy", "tuan", "ngay", "ky", "nay", "do", "truoc", "qua", "vua", "roi", "gan",
    "month", "year", "week", "quarter", "period", "this", "that", "last", "previous", "nhamay", "factory", "plant",
    "tms", "djvn", "djvn1", "fac01", "dongjin", "con", "cai", "bi", "duoc", "tu", "den", "from", "to", "cho",
    "toi", "minh", "em", "anh", "chi", "biet", "xem", "hoi", "please", "tell", "me", "show", "so", "tong",
    "total", "number", "muc", "it", "its", "did", "does", "do", "ra", "khi",
    # "may" (thang 5) co y khong dua vao: trung "may" (thiet bi), chi cho phep o bang dung may
    "january", "february", "march", "april", "june", "july", "august", "september", "october",
    "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    # tu chi chieu: chieu doc rieng bang _CS_GIAM / _CS_TANG / _CS_MO_HO
    "cao", "thap", "nhieu", "lon", "nho", "lau", "dai", "ngan", "kem", "te", "xau", "yeu", "tot",
    "highest", "lowest", "most", "least", "largest", "smallest", "biggest", "greatest", "maximum", "minimum",
    "longest", "shortest", "fewest", "worst", "poorest", "best",
))
_TU_LOSS = frozenset((
    "may", "thiet", "equipment", "machine", "dung", "ngung", "downtime", "stop", "stops", "stopped", "stopping",
    "stoppage", "stoppages", "loss", "losses", "thoi", "gian", "phut", "gio", "minute", "minutes", "hour", "hours",
    "time", "duration", "lan", "times", "count", "often", "frequently", "su",
))
_TU_LOI = frozenset(("loi", "defect", "defects", "defective", "ng"))
_TU_OEE = frozenset(("oee", "chi"))
_TU_THEO_ENTITY = {"loss_time": _TU_LOSS, "defect": _TU_LOI, "oee": _TU_OEE}

_TU_KY = re.compile(r"^(?:\d+(?:[/.-]\d+)*|t(?:1[0-2]|0?[1-9])|q[1-4])$")
_TACH_TU = re.compile(r"[a-z0-9]+(?:[/.-][a-z0-9]+)*")

# Tieng Viet hay chen danh tu giua: "nhieu loi nhat", "it lan nhat" -> cho toi da 2 tu o giua (nhu tool_selector).
_CS_GIAM = re.compile(
    r"\b(?:(?<!bao\s)cao(?:\s+\w+){0,2}\s+nhat|(?:nhieu|lon|lau|dai)(?:\s+\w+){0,2}\s+nhat|"
    r"highest|most|largest|biggest|greatest|maximum|longest)\b")
_CS_TANG = re.compile(
    r"\b(?:(?:thap|nho|ngan|it)(?:\s+\w+){0,2}\s+nhat|lowest|least|smallest|fewest|minimum|shortest)\b")
# kem/tot: chieu phu thuoc chi so cao la tot hay xau -> chi OEE (cao la tot) moi doc duoc
_CS_MO_HO_THAP = re.compile(r"\b(?:(?:kem|xau|yeu)(?:\s+\w+){0,2}\s+nhat|te\s+nhat|worst|poorest)\b")
_CS_MO_HO_CAO = re.compile(r"\b(?:tot(?:\s+\w+){0,2}\s+nhat|best)\b")
# "it nhat 3 ngay" / "at least" / "toi da 5" la dieu kien, khong phai chieu xep hang
_CS_DIEU_KIEN = re.compile(r"\b(?:(?:it|nhieu)\s+nhat\s*\d|toi\s+(?:thieu|da)|at\s+(?:least|most))\b")

_CS_LAN = re.compile(r"\b(?:lan|times|count|often|frequently)\b")
_CS_PHUT = re.compile(r"\b(?:lau|dai|thoi\s+gian|phut|gio|minutes?|hours?|duration|longest|shortest|time)\b")

_COT_THIET_BI = ("equipment",)
_COT_TEN_THIET_BI = ("equipment_name", "equipmentName")
_COT_NHA_MAY = ("factoryCode", "factory")
# (cot, so le hien thi); don vi hien thi lay o khung_tra_loi (cr_dv_<chi so>)
_CHI_SO = {
    "loss_minutes": (("loss_minutes", "lossMinutes"), 1),
    "loss_count": (("loss_count", "lossCount"), 0),
    "defect_count": (("defect_count", "defectCount"), 0),
    "oee_pct": (("oee_pct",), 2),
}


# E138-R5B V2: chi so cua khung phieu -> metric cua module nay. Khoa lay tu ontology metrics
# (khung.chi_so cua phieu); chi so khong co metric tuong duong o day -> khong doan, tra None.
_METRIC_TU_KHUNG = {
    "plan_attainment_percent": "dat_ke_hoach",
    "variance_qty": "giam",
    "actual_production_qty": "san_luong",
    "oee": "oee_pct",
    "defect_count": "defect_count",
    "loss_minutes": "loss_minutes",
}
_METRIC_SL = ("dat_ke_hoach", "giam", "san_luong")


def nhan_dien_tu_phieu(plan: Any, entity: Any = None) -> Optional[Dict[str, str]]:
    """Spec chi-ra-top doc tu PHIEU cua luot (cung luat voi _top_order_by cua
    tool_selector), KHONG doc cau tho: khung = plan["khung"], thieu thi khung
    luot; chieu = khung.sap_xep.chieu da duoc hieu_cau kiem (tang -> asc,
    giam -> desc; mo ho / thieu -> None), metric = chi_so DUY NHAT cua khung
    anh xa duoc sang metric cua module nay, kind = line, hoac equipment khi
    args.group_by cua phieu chia theo equipment. Khong khung / khong sap_xep /
    khong dung mot chi_so anh xa duoc -> None (de LLM lo nhu cu).
    entity == "production" (hoac None voi bang san luong) -> metric san luong;
    entity con lai (loss_time / defect / oee) -> metric chi so, va nhu
    nhan_dien_chi_so: bang dung may / loi chi lam chieu giam."""
    khung = plan.get("khung") if isinstance(plan, dict) else None
    if not isinstance(khung, dict):
        from app.planner import tool_selector as _ts
        khung = _ts.khung_luot() if _ts.ENABLED else None
    if not isinstance(khung, dict):
        return None
    group_by = (plan.get("args") or {}).get("group_by") if isinstance(plan, dict) else None
    sx = khung.get("sap_xep") if isinstance(khung.get("sap_xep"), dict) else None
    chieu = sx.get("chieu") if sx else None
    if chieu not in ("tang", "giam"):
        return None
    cs = [str(m) for m in (khung.get("chi_so") or []) if isinstance(m, str) and m]
    if len(set(cs)) != 1:
        return None
    metric = _METRIC_TU_KHUNG.get(cs[0])
    if metric is None:
        return None
    order = "asc" if chieu == "tang" else "desc"
    if entity is None or entity == "production":
        if metric not in _METRIC_SL:
            return None
        return {"kind": "line", "order": order, "metric": metric}
    if entity not in _TU_THEO_ENTITY or metric in _METRIC_SL:
        return None
    if entity != "oee" and order == "asc":
        return None
    dims = [str(d) for d in group_by if isinstance(d, str)] if isinstance(group_by, (list, tuple)) else []
    # Bang loi / OEE chi co theo line (nhu nhan_dien_chi_so) -> khong co group_by thi mac dinh line
    kind = "equipment" if "equipment" in dims else "line" if "line" in dims or entity in ("defect", "oee") else None
    if kind is None or (kind == "equipment" and entity != "loss_time"):
        return None
    return {"kind": kind, "order": order, "metric": metric, "entity": entity}


def nhan_dien_chi_so(cau: Any, entity: Any) -> Optional[Dict[str, str]]:
    """B53e1: {kind: equipment|line, order, metric, entity} cho cau "X nao ... nhat" tren bang loss_time / defect /
    oee; None khi khong chac. entity = entity cua ke hoach da chay (chi so suy tu day khi cau khong neu)."""
    if entity not in _TU_THEO_ENTITY:
        return None
    s = _chuan(cau)
    if not s or len(s) > _CAU_TOI_DA:
        return None
    # "nha may nao ..." hoi nha may, khong phai thiet bi -> gop thanh mot tu truoc khi tim "may nao"
    s = re.sub(r"\bnha\s+may\b", "nhamay", s)
    hoi_may = bool(_VI_HOI_MAY.search(s) or _EN_HOI_MAY.search(s))
    hoi_line = bool(_VI_HOI_LINE.search(s) or _EN_HOI_LINE.search(s))
    if hoi_may == hoi_line:
        return None
    kind = "equipment" if hoi_may else "line"
    # Bang loi / OEE chi co theo line
    if kind == "equipment" and entity != "loss_time":
        return None
    if _PHU_DINH.search(s) or _CS_DIEU_KIEN.search(s):
        return None
    # Sau _chuan chu Viet da la ASCII; con chu ngoai Latin (Han, Trung...) thi tach tu ben duoi bo qua am tham
    if any(c.isalpha() and ord(c) > 0x24F for c in s):
        return None
    cho_phep = _TU_CHUNG | _TU_THEO_ENTITY[entity]
    for t in _TACH_TU.findall(s):
        if t not in cho_phep and not _TU_KY.match(t):
            return None
    giam, tang = bool(_CS_GIAM.search(s)), bool(_CS_TANG.search(s))
    mo_thap, mo_cao = bool(_CS_MO_HO_THAP.search(s)), bool(_CS_MO_HO_CAO.search(s))
    if mo_thap or mo_cao:
        if entity != "oee":
            return None
        tang, giam = tang or mo_thap, giam or mo_cao
    if tang == giam:
        return None
    order = "asc" if tang else "desc"
    if entity == "oee":
        metric = "oee_pct"
    else:
        # Bang dung may / loi chi co dong cho doi tuong CO dung / CO loi: may khong dung lan nao vang mat ->
        # "dung it nhat" tinh tren bang se chi sai may. Chi lam chieu nhieu nhat.
        if order == "asc":
            return None
        if entity == "defect":
            metric = "defect_count"
        else:
            lan, phut = bool(_CS_LAN.search(s)), bool(_CS_PHUT.search(s))
            if lan and phut:
                return None
            metric = "loss_count" if lan else "loss_minutes"
    return {"kind": kind, "order": order, "metric": metric, "entity": entity}


def _lay_chuoi(r: dict, cots: Tuple[str, ...]) -> Optional[str]:
    return _ma_cot(r, cots)


def _cau_chi_so(spec: Dict[str, str], loc: Any, nhieu: bool = False) -> Tuple[str, str]:
    """(doi tuong, cum chi so) — 'Máy', 'dừng lâu nhất' / 'machine', 'the longest downtime'. nhieu: cum cho cau hoa
    (vi bo chu "có" o dau cum OEE)."""
    kind, order, metric = spec["kind"], spec["order"], spec["metric"]
    dt = ktl.cau("cr_dt_equipment" if kind == "equipment" else "cr_dt_line", loc)
    if metric == "oee_pct":
        cum = ktl.cau("cr_cum_oee_" + order + ("_n" if nhieu else ""), loc)
    else:
        cum = ktl.cau("cr_cum_" + metric, loc)
    return dt, cum


def tra_loi_chi_so(spec: Any, rows: Any, locale: Any = "vi", _ra: Optional[list] = None) -> Optional[str]:
    """B53e1: 1-2 cau tu rows cho spec cua nhan_dien_chi_so; None khi bang khong hop (de LLM lo nhu cu)."""
    return _ghi_nguon(_tra_loi_chi_so(spec, rows, locale, _ra))


def _tra_loi_chi_so(spec: Any, rows: Any, locale: Any = "vi", _ra: Optional[list] = None) -> Optional[str]:
    if not isinstance(spec, dict) or spec.get("metric") not in _CHI_SO or spec.get("kind") not in (
            "equipment", "line") or spec.get("order") not in ("asc", "desc"):
        return None
    loc = locale  # ngon ngu do ktl.ngon_ngu quyet (C24L: la -> en)
    vi = ktl.ngon_ngu(loc) == 0  # chi de dinh dang so
    if not isinstance(rows, list):
        return None
    dt, cum = _cau_chi_so(spec, loc)
    real = [r for r in rows if isinstance(r, dict)]
    if not real:
        return ktl.cau("cr_cs_khong_du_lieu", loc, dt=dt, dt_l=dt.lower(), cum=cum)
    cots, le = _CHI_SO[spec["metric"]]
    co_tb = any(_lay(r, _COT_THIET_BI) is not None for r in real)
    if spec["kind"] == "equipment":
        if not co_tb:
            return None
        cot_ma, cot_ten = _COT_THIET_BI, _COT_TEN_THIET_BI
    else:
        # "line nao dung lau nhat" tren bang THEO MAY: cong dung may theo line khong phai dung line -> khong lam
        if co_tb:
            return None
        cot_ma, cot_ten = _COT_LINE, _COT_TEN
    if not any(_lay_chuoi(r, cot_ma) for r in real) or not any(c in r for r in real for c in cots):
        return None
    # Bang gop hai nha may: ma line co the trung giua hai nha may -> khoa gom ca nha may, nhan ghi ro nha may
    nha_may = {_lay_chuoi(r, _COT_NHA_MAY) for r in real}
    tron = len(nha_may - {None}) > 1
    cong_duoc = spec["metric"] != "oee_pct"
    gia_tri: Dict[Tuple[Optional[str], str], float] = {}
    so_dong: Dict[Tuple[Optional[str], str], int] = {}
    ten: Dict[Tuple[Optional[str], str], str] = {}
    bo = 0
    for r in real:
        ma = _lay_chuoi(r, cot_ma)
        v = _lay_so(r, cots)
        # Phut dung / so loi / OEE am la so hong (khong co nghia) -> loai, dem vao ghi chu, khong lang le tinh 0
        if not ma or v is None or v < 0:
            bo += 1
            continue
        k = (_lay_chuoi(r, _COT_NHA_MAY) if tron else None, ma)
        t = _ten_cot(r, cot_ten)
        if t:
            ten.setdefault(k, t)
        gia_tri[k] = gia_tri.get(k, 0.0) + v
        so_dong[k] = so_dong.get(k, 0) + 1
    if not cong_duoc and any(n > 1 for n in so_dong.values()):
        # OEE la ty le: nhieu dong mot line (line x thang / ca) khong cong / trung binh duoc -> de LLM lo
        return None
    for k in [k for k, v in gia_tri.items() if not math.isfinite(v)]:
        bo += so_dong[k]
        gia_tri.pop(k)
    du = _bo_qua(bo, loc, "cr_ly_thieu")
    if not gia_tri:
        return ktl.cau("cr_cs_khong_so", loc, dt=dt, dt_l=dt.lower(), cum=cum, du=du)
    lam = {k: round(v, le) for k, v in gia_tri.items()}
    dinh = min(lam.values()) if spec["order"] == "asc" else max(lam.values())
    top = sorted((k for k, v in lam.items() if v == dinh), key=lambda k: (str(k[0]), k[1]))
    if _ra is not None:
        _ra.extend(top)

    def nhan(k: Tuple[Optional[str], str]) -> str:
        t = ten.get(k) or ""
        s = "%s (%s)" % (k[1], t) if t and t != k[1] else k[1]
        return "%s — %s" % (s, k[0]) if k[0] else s

    def so(k: Tuple[Optional[str], str]) -> str:
        x = gia_tri[k]
        if spec["metric"] == "oee_pct":
            return "OEE %s%%" % _fmt(round(x, 2), vi, 2)
        txt = _fmt(round(x, le), vi, 0 if abs(round(x, le) - round(x)) < 1e-9 else le)
        return "%s %s" % (txt, ktl.cau("cr_dv_" + spec["metric"], loc))

    if len(top) == 1:
        return ktl.cau("cr_cs_mot", loc, dt=dt, cum=cum, nhan=nhan(top[0]), so=so(top[0]), du=du)
    cum_n = _cau_chi_so(spec, loc, nhieu=True)[1]
    return ktl.cau("cr_cs_nhieu", loc, n=len(top), dt=dt, dt_l=dt.lower(), cum=cum_n,
                   ds="; ".join("%s: %s" % (nhan(k), so(k)) for k in top), du=du)


# ================================================================================================ B53e2
# "may do dung bao nhieu lan?" (H10.3) / "tai sao may do ..." (H10.4): Sun phai nho DOI TUONG vua chi ra. Lay bang
# chinh ham da viet cau tra loi (qua _ra) -> ma luu khong the lech ma da noi voi nguoi dung.
_MA_DOI_TUONG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-./]{0,39}")
_METRIC_LINE = ("dat_ke_hoach", "giam", "san_luong")


def ma_doi_tuong_hop_le(ma: Any) -> bool:
    """Ma se duoc chen vao cau nguoi dung -> chi nhan dang ma MES (ASCII, khong khoang trang, <= 40 ky tu)."""
    return isinstance(ma, str) and bool(_MA_DOI_TUONG.fullmatch(ma))


def doi_tuong_top(spec: Any, rows: Any, ky: Any = None) -> Optional[Dict[str, str]]:
    """{loai: equipment|line, ma, line?, nha_may?} cua doi tuong DUY NHAT tra_loi / tra_loi_chi_so vua chi ra.
    Hoa, khong tinh duoc, bang rong, ma la -> None (khong nho gi, luot sau chay nhu cu)."""
    if not isinstance(spec, dict) or spec.get("kind") not in ("equipment", "line"):
        return None
    ra: list = []
    try:
        if spec.get("metric") in _METRIC_LINE:
            # ban noi bo: cau "vi" o day chi de lay ma, khong hien cho nguoi dung -> khong ghi nguon tang 7
            txt = _tra_loi(spec, rows, "vi", ky, _ra=ra)
        elif spec.get("metric") in _CHI_SO:
            txt = _tra_loi_chi_so(spec, rows, "vi", _ra=ra)
        else:
            return None
    except Exception:
        return None
    if not txt or len(ra) != 1:
        return None
    nha_may, ma = ra[0] if isinstance(ra[0], tuple) else (None, ra[0])
    if not ma_doi_tuong_hop_le(ma):
        return None
    loai = spec["kind"]
    out: Dict[str, str] = {"loai": loai, "ma": ma}
    cot_ma = _COT_THIET_BI if loai == "equipment" else _COT_LINE
    dong = [r for r in rows if isinstance(r, dict) and _lay_chuoi(r, cot_ma) == ma
            and (nha_may is None or _lay_chuoi(r, _COT_NHA_MAY) == nha_may)]
    if nha_may is None:
        fs = {_lay_chuoi(r, _COT_NHA_MAY) for r in dong} - {None}
        nha_may = fs.pop() if len(fs) == 1 else None
    if nha_may:
        out["nha_may"] = nha_may
    if loai == "equipment":
        # Cot "line" cua bang dung may theo may (oee_service: "?" khi khong biet). May nam tren >= 2 line -> khong chon
        lines = {_lay_chuoi(r, _COT_LINE) for r in dong} - {None, "?"}
        if len(lines) == 1:
            ln = lines.pop()
            if ma_doi_tuong_hop_le(ln):
                out["line"] = ln
    return out
