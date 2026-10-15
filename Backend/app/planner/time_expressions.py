"""Doc MOC THOI GIAN trong cau hoi — xac dinh, mot nguon duy nhat.

Moi cach noi (Viet / Anh / Han) nam trong `config/time_expressions.yaml`. File
nay chi co MOT viec: khop cau voi danh sach do va tinh ra khoang ngay. Moi lop
khac cua Sun (chon cong cu, loi nhac LLM, quyet dinh hoi lai, luong du phong)
deu goi vao day, nen them mot cach noi o YAML la moi lop cung hieu.

Vi sao khong de LLM tu tinh ngay: 18/09 "hom nay ... may line" ra dung ngay 18,
19/09 cung cau do LLM bo trong va Sun lay ca thang. Ngay thang phai dung 100%.

Kiem thu: python tests/test_time_expressions.py
"""
from __future__ import annotations

import calendar
import logging
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from app.dw import gio_vn  # B64-0: "hom nay" chi tu mot cho (ngay VN, +07)

logger = logging.getLogger(__name__)

_CONFIG = Path(__file__).resolve().parents[1] / "config" / "time_expressions.yaml"
_LANGS = ("vi", "en", "ko")

_CACHE: Dict[str, Any] = {"stamp": None, "entries": [], "anchors": [], "hints": [], "guard": {}, "groups": {}}

_MONTH_NAMES = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
# Thu trong tuan -> 0 = thu 2 ... 6 = chu nhat
_WEEKDAYS = {
    "2": 0, "hai": 0, "3": 1, "ba": 1, "4": 2, "tư": 2, "tu": 2, "5": 3, "năm": 3, "nam": 3,
    "6": 4, "sáu": 4, "sau": 4, "7": 5, "bảy": 5, "bay": 5,
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    "월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6,
}
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
# Moc khop nhung tu mau thuan ("T9-T7" khong nam = 11 thang?): dung tim, tra None de
# hoi lai. Neu chi bo qua, muc mot thang phia duoi lay rieng "T9" -> lang le sai ky.
_HOI_LAI = object()


def today_vn() -> date:
    # Goi qua thuoc tinh module (khong "from gio_vn import hom_nay"): test gia gio_vn.hom_nay
    # / bay_gio thi moi noi doc thoi gian cung thay, khong ai giu ban chep mui gio rieng.
    return gio_vn.hom_nay()


# ------------------------------------------------------------------ nap cau hinh
def _load() -> Dict[str, Any]:
    try:
        st = _CONFIG.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return _CACHE
    if _CACHE["stamp"] == stamp:
        return _CACHE
    doc = yaml.safe_load(_CONFIG.read_text(encoding="utf-8")) or {}
    macros = {str(k): str(v) for k, v in (doc.get("macros") or {}).items()}
    entries = []
    for e in doc.get("expressions") or []:
        pats = []
        for lang in _LANGS:
            for p in ((e.get("patterns") or {}).get(lang) or []):
                for k, v in macros.items():
                    p = p.replace("@%s@" % k, v)
                try:
                    pats.append((lang, re.compile(p, re.IGNORECASE)))
                except re.error as ex:
                    logger.error("[ThoiGian] regex sai o muc %s (%s): %s", e.get("key"), lang, ex)
        entries.append({"key": e.get("key"), "rule": e.get("rule"),
                        "params": e.get("params") or {}, "patterns": pats})
    hints = []
    for lang in _LANGS:
        for p in ((doc.get("unmatched_hints") or {}).get(lang) or []):
            try:
                hints.append(re.compile(p, re.IGNORECASE))
            except re.error:
                pass
    guard = {}
    for k, p in (doc.get("range_guard") or {}).items():
        p = str(p)
        for mk, mv in macros.items():
            p = p.replace("@%s@" % mk, mv)
        try:
            guard[str(k)] = re.compile(p, re.IGNORECASE)
        except re.error as ex:
            logger.error("[ThoiGian] regex sai o range_guard %s: %s", k, ex)
    _CACHE.update(stamp=stamp, entries=entries, anchors=doc.get("prompt_anchors") or [], hints=hints,
                  guard=guard, groups=_load_groups(doc.get("group_units") or {}))
    return _CACHE


def _alt(ps) -> str:
    return "|".join("(?:%s)" % p for p in ps if p)


def _load_groups(g: dict) -> dict:
    """Bien muc group_units cua YAML thanh regex. Loi regex -> bo chia nhom (khong lam hong find)."""
    leaders = [p for lang in _LANGS for p in ((g.get("leaders") or {}).get(lang) or [])]
    suffixes = [p for lang in _LANGS for p in ((g.get("suffixes") or {}).get(lang) or [])]
    pre, suf = [], []
    for u in g.get("units") or []:
        k = str(u.get("key") or "")
        if not re.fullmatch(r"[a-z]+", k):
            continue
        vi_en = [p for lang in ("vi", "en") for p in (u.get(lang) or [])]
        if vi_en:
            pre.append("(?P<u_%s>%s)" % (k, _alt(vi_en)))
        if u.get("ko"):
            suf.append("(?P<k_%s>%s)" % (k, _alt(u.get("ko"))))
    parts = []
    if leaders and pre:
        # \s+ giua tu dan va don vi: tuyen tinh, khong long nhom lap -> khong ReDoS
        parts.append(r"\b(?:%s)\s+(?:%s)\b" % (_alt(leaders), "|".join(pre)))
    if suffixes and suf:
        parts.append(r"(?:%s)\s*(?:%s)" % ("|".join(suf), _alt(suffixes)))
    moc = [p for lang in _LANGS for p in ((g.get("moc_after_unit") or {}).get(lang) or [])]
    ts = g.get("tan_suat_sau") or {}
    ts_sau = [p for lang in _LANGS for p in (ts.get(lang) or [])]
    try:
        return {
            "ts_dan": re.compile(r"(?:%s)\b" % _alt(ts.get("leaders")), re.IGNORECASE)
            if ts.get("leaders") and ts_sau else None,
            "ts_sau": re.compile(_alt(ts_sau), re.IGNORECASE) if ts_sau else None,
            "re": re.compile("|".join(parts), re.IGNORECASE) if parts else None,
            "not_unit": re.compile(_alt(g.get("not_units") or []), re.IGNORECASE) if g.get("not_units") else None,
            "noi": re.compile(r"(?:%s)\b\s*" % _alt(g.get("connectors")), re.IGNORECASE)
            if g.get("connectors") else None,
            "moc": re.compile(_alt(moc), re.IGNORECASE) if moc else None,
        }
    except re.error as ex:
        logger.error("[ThoiGian] regex sai o group_units: %s", ex)
        return {}


# ------------------------------------------------------------------ tien ich ngay
def _month_range(y: int, m: int) -> tuple:
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _shift_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _quarter_range(y: int, q: int) -> tuple:
    a = date(y, 3 * (q - 1) + 1, 1)
    return a, _month_range(y, 3 * (q - 1) + 3)[1]


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _year4(v: Optional[str]) -> Optional[int]:
    if not v:
        return None
    n = int(v)
    # Chi nam 2 so ("T9/26") moi cong 2000; "0000" viet du 4 so la nam 0 (go nham) -> de luat 1900..2100
    # hoi lai, truoc B64-5c bi doi lang le thanh nam 2000.
    return n + 2000 if n < 100 and len(str(v).strip()) <= 2 else n


_THU_TU_QUY = {"first": 1, "second": 2, "third": 3, "fourth": 4}


def _so_quy(v) -> int:
    # 0 = khong doc duoc / khong ton tai -> rule quarter_span hoi lai
    s = str(v or "").strip().lower()
    if s in _ROMAN or s in _THU_TU_QUY:
        return _ROMAN.get(s) or _THU_TU_QUY[s]
    s = re.sub(r"(?:st|nd|rd|th)$", "", s)
    return int(s) if s.isdigit() and len(s) <= 3 else 0


def _nam_hop_le(y) -> bool:
    # Cung khoang voi muc "year": nam ngoai 1900..2100 ("nam 0000", 9999) la go nham, khong doan.
    try:
        return 1900 <= int(y) <= 2100
    except (TypeError, ValueError):
        return False


def _safe(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _iso_week(y, w, thu: int) -> Optional[date]:
    """Ngay thu `thu` (1 = thu 2, 7 = chu nhat) cua tuan ISO w nam y; tuan khong ton tai -> None."""
    try:
        y, w = int(y), int(w)
        if not 1900 <= y <= 2100:
            return None
        return date.fromisocalendar(y, w, thu)
    except (TypeError, ValueError):
        return None


def fixed_range(what: str, today: date) -> Optional[tuple]:
    """Khoang ngay cho cac moc co ten (hom nay, tuan truoc...)."""
    if what == "today":
        return today, today
    if what == "yesterday":
        d = today - timedelta(days=1)
        return d, d
    if what == "day_before_yesterday":
        d = today - timedelta(days=2)
        return d, d
    if what == "this_week":
        a = _week_start(today)
        return a, a + timedelta(days=6)
    if what == "last_week":
        a = _week_start(today) - timedelta(days=7)
        return a, a + timedelta(days=6)
    if what == "this_month":
        return _month_range(today.year, today.month)
    if what == "last_month":
        p = _shift_months(today.replace(day=1), -1)
        return _month_range(p.year, p.month)
    q = (today.month - 1) // 3 + 1
    if what == "this_quarter":
        return _quarter_range(today.year, q)
    if what == "last_quarter":
        return _quarter_range(today.year - 1, 4) if q == 1 else _quarter_range(today.year, q - 1)
    if what == "this_year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if what == "last_year":
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    return None


_DON_VI_LAST_N = {"day": "day", "days": "day", "week": "week", "weeks": "week",
                  "month": "month", "months": "month", "year": "year", "years": "year"}


def last_n_range(n: int, unit: Optional[str], today: date) -> Optional[tuple]:
    """'N don vi gan nhat': tron N don vi LICH, ket thuc hom nay. Unit la -> None (khong doan).

    B64-1: query_builder / mes_api_adapter tung tinh thang = 30 ngay, nam = 365 ngay rieng, lech
    voi ky nguoi dung thay ("6 thang gan nhat" hut 3 ngay). Moi noi doi {value, unit} goi ham nay.
    """
    u = _DON_VI_LAST_N.get(str(unit or "").strip().lower())
    if u is None:
        return None
    try:
        n = max(1, int(n or 1))
        if u == "day":
            return today - timedelta(days=n - 1), today
        if u == "week":
            return today - timedelta(days=7 * n - 1), today
        if u == "year":
            return _shift_months(today, -12 * n) + timedelta(days=1), today
        return _shift_months(today, -n) + timedelta(days=1), today
    except (TypeError, ValueError, OverflowError):
        # value tu LLM / ngu canh cu co the la rac hoac lon toi truoc nam 1: khong doan
        return None


# ------------------------------------------------------------------ tinh theo luat
def _compute(rule: str, params: dict, g: dict, today: date) -> Optional[tuple]:
    if rule == "fixed":
        return fixed_range(str(params.get("what")), today)

    if rule == "hoi_lai":
        # cach noi co thoi gian nhung chua chot nghia ("tuan 3" tran, "truoc ngay X"):
        # chiem cho de muc sau khong lay mot phan roi doan sai ky
        return _HOI_LAI

    if rule == "week_iso":
        a = _iso_week(g.get("year"), g.get("w"), 1)
        return (a, a + timedelta(days=6)) if a else _HOI_LAI

    if rule == "week_iso_range":
        y1, y2 = _year4(g.get("y1")), _year4(g.get("y2"))
        hai_nam = bool(y1 and y2)
        y1, y2 = y1 or y2, y2 or y1
        if not y1:
            return _HOI_LAI                       # "tuan 1 den tuan 6": nam nao?
        a = _iso_week(y1, g.get("w1"), 1)
        b = _iso_week(y2, g.get("w2"), 7)
        if not a or not b:
            return _HOI_LAI                       # tuan khong ton tai (W54, W53 cua nam 52 tuan)
        if a > b:
            # ca hai dau ghi nam: chi la viet nguoc. Mot nam cho ca hai ("tuan 50 den tuan 2
            # nam 2026"): vat nam hay viet nguoc? khong chac -> hoi lai
            if not hai_nam:
                return _HOI_LAI
            a, b = _iso_week(y2, g.get("w2"), 1), _iso_week(y1, g.get("w1"), 7)
        return a, b

    if rule == "after_day":
        # H29 a: "sau ngay X" = X+1 -> hom nay. Ba cach viet X (ISO / D/M[/Y] / "D thang M [nam Y]")
        # dua ve mot (d, m, y). Nam thieu -> giong muc "day": lan gan nhat chua vuot hom nay.
        if g.get("iy"):
            d, m, ys = g.get("id"), g.get("im"), g.get("iy")
        elif g.get("tday"):
            d, m, ys = g.get("tday"), g.get("tmonth"), g.get("tyear")
        else:
            d, m, ys = g.get("day"), g.get("month"), g.get("year")
        if ys and len(ys) not in (2, 4):
            return _HOI_LAI                       # "5/9/123": nam nao?
        if ys:
            x = _safe(_year4(ys), int(m), int(d))
        else:
            x = _safe(today.year, int(m), int(d))
            if x and x > today:
                x = _safe(today.year - 1, int(m), int(d))
        if not x or x >= today:
            return _HOI_LAI                       # ngay khong ton tai, hom nay, tuong lai: khoang rong
        return x + timedelta(days=1), today

    if rule == "to_date":
        unit = params.get("unit")
        if unit == "year":
            a = date(today.year, 1, 1)
        elif unit == "quarter":
            a = _quarter_range(today.year, (today.month - 1) // 3 + 1)[0]
        elif unit == "month":
            a = today.replace(day=1)
        else:
            a = _week_start(today)
        return a, today

    if rule == "last_n":
        return last_n_range(int(g.get("n") or 1), params.get("unit"), today)

    if rule == "year":
        y = int(g.get("year") or 0)
        return (date(y, 1, 1), date(y, 12, 31)) if 1900 <= y <= 2100 else None

    if rule == "year_range":
        y1, y2 = sorted((int(g.get("y1") or 0), int(g.get("y2") or 0)))
        return (date(y1, 1, 1), date(y2, 12, 31)) if 1900 <= y1 <= 2100 and y2 <= 2100 else None

    if rule == "range":
        # B64-5c "D thang M den D thang M": muc nay chiem ca cum, tra None se de muc "thang M" phia
        # duoi lay mot thang -> sai ky lang le. Mo ho thi hoi lai thay vi bo qua.
        mo = _HOI_LAI if params.get("hoi_lai_neu_mo") else None
        y1g, y2g = _year4(g.get("y1")), _year4(g.get("y2"))
        if any(y is not None and not _nam_hop_le(y) for y in (y1g, y2g)):
            return _HOI_LAI                       # "nam 0000": khong doan thanh 2000
        m1 = _MONTH_NAMES.get(str(g.get("mn1") or "").lower()) or int(g.get("m1") or 0)
        m2 = _MONTH_NAMES.get(str(g.get("mn2") or "").lower()) or int(g.get("m2") or 0)
        d1, d2 = int(g.get("d1") or 0), int(g.get("d2") or 0)
        if y1g and y2g:
            a, b = _safe(y1g, m1, d1), _safe(y2g, m2, d2)
            if not a or not b:
                return mo
            # Du hai nam ma dau > cuoi ("20/9/2026 den 3/9/2026", ca khi khac nam): go nham hay viet nguoc?
            # Dieu phoi B64-5c vong 3: luon hoi lai, khong tu doi cho (truoc tu dao im lang).
            return (a, b) if a <= b else _HOI_LAI
        # Thieu it nhat mot nam: dau > cuoi theo (thang, ngay) la VAT NAM ("tu 20/12 den 5/1" = 20/12 nam
        # truoc -> 05/01), giong luat month_span. Truoc B64-5c bi dao thanh 05/01-20/12 cung nam (B64-5c tester).
        vat = (m1, d1) > (m2, d2)
        if vat and mo is not None:
            # Muc chu "20 thang 12 den 5 thang 1" (B64-5c vong 1, tester giu): van hoi lai khi thieu nam
            return mo
        if y1g:
            y1, y2 = y1g, y1g + vat
        elif y2g:
            y1, y2 = y2g - vat, y2g
        else:
            y2 = today.year
            y1 = y2 - vat
        a, b = _safe(y1, m1, d1), _safe(y2, m2, d2)
        if not a or not b:
            return mo
        if not (y1g or y2g) and a > today:       # chua toi -> lan gan nhat da qua
            a, b = _safe(a.year - 1, m1, d1), _safe(b.year - 1, m2, d2)
            if not a or not b:
                return mo                         # 29/02 lui ve nam thuong
        if vat and (b - a).days > 183:
            # "20/9 den 3/9": vat gan ca nam hay viet nguoc? khong chac -> hoi lai (month_span: > 6 thang)
            return _HOI_LAI
        return a, b

    if rule == "month_span":
        m1 = _MONTH_NAMES.get(str(g.get("mn1") or "").lower()) or int(g.get("m1") or 0)
        m2 = _MONTH_NAMES.get(str(g.get("mn2") or "").lower()) or int(g.get("m2") or 0)
        if not (1 <= m1 <= 12 and 1 <= m2 <= 12):
            return None
        if params.get("nam_truoc"):
            # "nam 2025 thang 9 den thang 12": nam dung truoc ap cho ca hai dau. Dao chieu (vat sang nam sau
            # hay viet nguoc?) hoac con so nam thu hai dinh sau -> khong chac, hoi lai.
            if g.get("thua") or m1 > m2:
                return _HOI_LAI
            y = int(g.get("yt") or 0)
            if not _nam_hop_le(y):
                return _HOI_LAI
            return _month_range(y, m1)[0], _month_range(y, m2)[1]
        y1 = _year4(g.get("y1"))
        if any(g.get(k) and not 1 <= _year4(g.get(k)) <= 9999 for k in ("y1", "y2", "y")):
            # "thang 9/0000": nam 0 la falsy -> se bi coi nhu KHONG ghi nam va lay nam nay im lang. Chi chan
            # nam python khong dung duoc; 9999 van doc nhu cu (cac test bien date.max dua vao)
            return _HOI_LAI
        # Nam ghi o cuoi cum ("thang 11 den thang 2 nam 2026") thuoc ve thang CUOI:
        # gan cho ca hai thi khoang vat nam bi dao nguoc.
        y2 = (_year4(g.get("y2")) or _year4(g.get("y"))
              or (today.year if g.get("ynay") else None)
              or (today.year - 1 if g.get("ytruoc") else None))
        if params.get("abbr") and not (y1 or y2):
            # "T2-T6" trong xuong la thu 2 den thu 6: chi nhan la thang khi co dau
            # hieu thang (T1/T8..T12 khong phai thu, "T02" khong ai viet cho thu).
            ends = (str(g.get("m1") or ""), str(g.get("m2") or ""))
            if not any(s.startswith("0") or int(s) == 1 or int(s) >= 8 for s in ends):
                return None
        if y1 and y2:
            # Ca hai dau da ro nam: viet nguoc ("T9/2026-T7/2026") chi la doi cho hai
            # THANG. Hoan theo (nam, thang) roi tinh lai bien; hoan NGAY da tinh se ra
            # 31/07-01/09 (B53b2 tester3).
            d1, d2 = sorted(((y1, m1), (y2, m2)))
            return _month_range(*d1)[0], _month_range(*d2)[1]
        # Tu day con it nhat mot dau phai SUY nam -> dao chieu xa la mo ho (viet nguoc
        # hay vat nam 11 thang?): hoi lai, ap cho MOI cach viet (T9-T7, "tu thang 9
        # den thang 7", "thang 9/2026 den thang 7"). "T12 va T1" (<=6 thang) van vat nam.
        if m1 > m2 and 12 - m1 + m2 + 1 > 6:
            return _HOI_LAI
        if y1 or y2:
            if m1 == m2:                          # "T8/2025 den T8": mot thang hay 13 thang?
                return _HOI_LAI
            if y1:
                y2 = y1 if m1 < m2 else y1 + 1
            else:
                y1 = y2 if m1 < m2 else y2 - 1
            return _month_range(y1, m1)[0], _month_range(y2, m2)[1]
        y2 = today.year
        y1 = y2 if m1 <= m2 else y2 - 1           # "tu thang 11 den thang 2" -> vat qua nam
        if date(y1, m1, 1) > today:               # chua toi -> lan gan nhat da qua
            y1, y2 = y1 - 1, y2 - 1
        return _month_range(y1, m1)[0], _month_range(y2, m2)[1]

    if rule == "quarter_span":
        # B64-5c vong 3 "nam 2026 quy 3 den quy 4": luat nhu month_span nam_truoc
        # vong 5: so quy co the la la ma, thu tu tieng Anh ("3rd", "fourth") hoac so bat ky (0, 5 -> hoi lai)
        q1, q2 = _so_quy(g.get("q1")), _so_quy(g.get("q2") or g.get("q2b"))
        if g.get("y1") and g.get("y2"):
            # vong 4 "Q3 2025 den Q4 2026": moi dau mot nam; nguoc -> hoi lai (nhu khoang ngay du nam)
            y1, y2 = int(g["y1"]), int(g["y2"])
            if not (_nam_hop_le(y1) and _nam_hop_le(y2) and 1 <= q1 <= 4 and 1 <= q2 <= 4) or (y1, q1) > (y2, q2):
                return _HOI_LAI
            return _quarter_range(y1, q1)[0], _quarter_range(y2, q2)[1]
        y = int(g.get("yt") or 0)
        if g.get("thua") or not (1 <= q1 <= q2 <= 4) or not _nam_hop_le(y):
            return _HOI_LAI
        return _quarter_range(y, q1)[0], _quarter_range(y, q2)[1]

    if rule == "n_thang_dau":
        # B64-5c "N thang dau/cuoi nam Y". Khong co nam -> nam nao (nay? vua xong?) khong chac -> hoi lai;
        # N ngoai 1..12 khong phai mot phan cua nam -> hoi lai, khong cat bot.
        n = int(g.get("n") or 0)
        y = int(g.get("year") or 0)
        if not 1 <= n <= 12 or not 1900 <= y <= 2100:
            return _HOI_LAI
        if str(g.get("pos") or "").lower()[:1] in ("đ", "d", "f"):
            return date(y, 1, 1), _month_range(y, n)[1]
        return date(y, 13 - n, 1), date(y, 12, 31)

    if rule == "month":
        if g.get("month_name"):
            m = _MONTH_NAMES.get(str(g["month_name"]).lower().rstrip("."))
        else:
            m = int(g.get("month") or 0)
        if not m or not 1 <= m <= 12:
            return None
        if g.get("year"):
            return _month_range(int(g["year"]), m)
        y = today.year + int(params.get("year_offset") or 0)
        a, b = _month_range(y, m)
        if params.get("year_offset") is None and a > today:   # "T12 nam nay" khong lui nam
            a, b = _month_range(y - 1, m)
        return a, b

    if rule == "since_month":
        if g.get("month_name"):
            m = _MONTH_NAMES.get(str(g["month_name"]).lower())
        else:
            m = int(g.get("month") or 0)
        if not m or not 1 <= m <= 12:
            return None
        a = date(int(g["year"]) if g.get("year") else today.year, m, 1)
        if not g.get("year") and a > today:
            a = a.replace(year=a.year - 1)
        return (a, today) if a <= today else None

    if rule == "quarter":
        raw = str(g.get("q") or "").lower()
        q = _ROMAN.get(raw) or (int(raw) if raw.isdigit() else 0)
        if not 1 <= q <= 4:
            return None
        if g.get("year"):
            return _quarter_range(int(g["year"]), q)
        a, b = _quarter_range(today.year, q)
        if a > today:
            a, b = _quarter_range(today.year - 1, q)
        return a, b

    if rule == "day":
        d = int(g.get("day") or 0)
        m = _MONTH_NAMES.get(str(g.get("month_name") or "").lower()) or int(g.get("month") or 0)
        if g.get("year"):
            x = _safe(int(g["year"]), m, d)
            return (x, x) if x else None
        x = _safe(today.year, m, d)
        if x and x > today:
            x = _safe(today.year - 1, m, d)
        return (x, x) if x else None

    if rule == "weekday":
        wd = params.get("weekday")
        if wd is None:
            wd = _WEEKDAYS.get(str(g.get("wd") or "").lower())
        if wd is None:
            return None
        start = _week_start(today) + timedelta(days=7 * int(params.get("week") or 0))
        x = start + timedelta(days=int(wd))
        return x, x

    return None


# ------------------------------------------------------------------ dau vao chinh
def _tinh(e: dict, m, today: date):
    # B64-5c: luoi an toan — mot cach viet ngay la (nam/thang tran so) khong duoc lam find() nem loi
    # len lop goi (truoc: "thang 9/0000" -> ValueError). Khong tinh duoc -> hoi lai, khong doan.
    try:
        return _compute(e["rule"], e["params"], m.groupdict(), today)
    except (ValueError, OverflowError) as ex:
        logger.warning("[ThoiGian] muc %s khong tinh duoc (%s) -> hoi lai", e.get("key"), ex)
        return _HOI_LAI


def _la_mot_dau_khoang(guard: dict, t: str, m) -> bool:
    """Thang vua khop chi la MOT dau cua cau khoang (month_span da truot)?"""
    sau, truoc = guard.get("sau"), guard.get("truoc")
    if sau and sau.match(t, m.end()):              # match(pos): neo ngay sau thang vua khop
        return True
    # cat ve truoc toi da 80 ky tu: mau neo "$" quet ca chuoi dai se cham (ReDoS)
    return bool(truoc and truoc.search(t[max(0, m.start() - 80):m.start()]))


def find(text: str, today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Moc thoi gian DAU TIEN (theo thu tu uu tien trong YAML), hoac None.

    Tra ve {"from", "to", "key", "lang", "text"}.
    """
    t = str(text or "").strip()
    if not t:
        return None
    today = today or today_vn()
    cfg = _load()
    guard = cfg.get("guard") or {}
    for e in cfg["entries"]:
        if _la_muc_yeu(e):
            continue                              # muc yeu khong bao gio la moc; khong co moc nao thi van None
        for lang, pat in e["patterns"]:
            m = pat.search(t)
            if not m:
                continue
            if e["rule"] == "month" and _la_mot_dau_khoang(guard, t, m):
                return None                       # cau dang khoang ma khong doc duoc -> hoi lai
            r = _tinh(e, m, today)
            if r is _HOI_LAI:
                return None
            if r:
                # B64-5 v3: cau co BAT KY cum hoi_lai nao thi ca ky la chua ro. Tra moc con lai ("sau ngay
                # 5/9 truoc ngay 20/9" -> 06/09..hom nay) la nuot phan nguoi dung da gioi han -> sai so lang
                # le. Chi xet khi da co moc: cau khong moc (da so) khoi ton them mot luot hieu_thoi_gian.
                hs = hieu_thoi_gian(t, today)
                if any(x["loai"] == "hoi_lai" for x in hs):
                    return None
                # B64-5 v7 (luat A): moc nam da nhuong cho moc cu the dinh sau ("cua 2026 quy 3") ->
                # khong con trong danh sach; tim tiep o cac muc sau de ra dung moc cu the do.
                if e["rule"] == "year" and not any(
                        x["loai"] == "moc" and x["key"] == e["key"] and x["text"] == m.group(0).strip()
                        for x in hs):
                    continue
                return {"from": r[0].isoformat(), "to": r[1].isoformat(),
                        "key": e["key"], "lang": lang, "text": m.group(0).strip()}
    return None


def mentions_time(text: str) -> bool:
    """Cau co nhac toi thoi gian khong (ke ca cach noi chua co trong YAML)."""
    t = str(text or "")
    return any(p.search(t) for p in _load()["hints"])


def log_if_unmatched(text: str) -> None:
    """Co dau hieu noi ve thoi gian ma khong khop muc nao -> ghi lai de bo sung YAML."""
    if find(text) is None and mentions_time(text):
        logger.info("[ThoiGian] cach noi chua co trong time_expressions.yaml: %s", str(text)[:160])


def anchors(today: Optional[date] = None) -> List[Dict[str, str]]:
    """Cac moc tinh san de dua vao loi nhac LLM (LLM chon, khong tu tinh)."""
    today = today or today_vn()
    out = []
    for a in _load()["anchors"]:
        r = fixed_range(str(a.get("what")), today)
        if r:
            out.append({"label": str(a.get("label") or a.get("what")),
                        "from": r[0].isoformat(), "to": r[1].isoformat()})
    return out


def is_open(period: Optional[Dict[str, Any]], today: Optional[date] = None) -> bool:
    """Ky con dang chay (bao gom hom nay)."""
    if not period or not period.get("to"):
        return False
    return gio_vn.ky_con_chay(str(period["to"]), today or today_vn())


# B64-4: luat co moc tinh tu HOM NAY (ket thuc / dat moc theo ngay chay). LLM viet lai cau tung tu
# quy doi nhung cum nay ra thang ("tu dau nam" -> "tu thang 1 den thang 10" = lo 18 ngay), nen
# app.py can biet cum nao phai giu nguyen van. "month"/"day"/"quarter" thieu nam chi dung hom nay
# de chon nam (ke thua ngu canh, chu SP giu) -> khong tinh.
_RULE_THEO_HOM_NAY = frozenset({"to_date", "last_n", "since_month", "fixed", "weekday", "after_day"})


def ky_theo_hom_nay(key: Optional[str]) -> bool:
    """Key (trong time_expressions.yaml) co luat tinh ky theo hom nay khong. Key la -> False."""
    if not key:
        return False
    return any(e["key"] == key and e["rule"] in _RULE_THEO_HOM_NAY for e in _load()["entries"])


# ------------------------------------------------------------------ moi cum trong cau (B64-0)
# find() chi tra cum DAU TIEN va khong noi vi tri; cac lop khac (app.py, semantic_resolver,
# tool_selector) vi the tu viet regex "theo tuan", "tuan nay"... moi noi mot kieu, lech nhau
# (B10s2b2f: "theo tuan ngoai" bi coi la xin chia). hieu_thoi_gian tra MOI cum, co vi tri va
# loai, de cac lop do (B64-1..8) doc mot cho thay vi tu doan.
_RONG_0 = frozenset(chr(c) for c in (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD))
_CHI_TIET = {"day": "ngay", "week": "tuan", "month": "thang", "quarter": "quy", "year": "nam"}


def _do_chi_tiet(a: date, b: date) -> str:
    """Khoang ngay tron mot don vi lich nao (de lop goi biet 'mot thang' hay 'khoang tuy y')."""
    if a == b:
        return "ngay"
    if a.weekday() == 0 and b == a + timedelta(days=6):
        return "tuan"
    if a.day == 1 and (a.year, a.month) == (b.year, b.month) and b == _month_range(a.year, a.month)[1]:
        return "thang"
    if a.day == 1 and a.month in (1, 4, 7, 10) and b == _quarter_range(a.year, (a.month - 1) // 3 + 1)[1]:
        return "quy"
    if a == date(a.year, 1, 1) and b == date(a.year, 12, 31):
        return "nam"
    return "khoang"


def _danh_dau(phu: bytearray, a: int, b: int) -> None:
    # Mat na vi tri da co cum: kiem chong bang lat cat O(do dai cum), khong O(so cum) —
    # cau dai toi 20.000 ky tu toan "hom nay" se thanh bac hai neu so tung cap span.
    phu[a:b] = bytes([1]) * (b - a)


def _phan_tu(t: str, s: int, e: int, lead: int, **kw) -> Dict[str, Any]:
    # span tinh tren cau GOC (truoc strip) va bo khoang trang hai dau: cau[span] == text
    g = t[s:e]
    s2 = s + len(g) - len(g.lstrip())
    e2 = e - (len(g) - len(g.rstrip()))
    d = {"span": (s2 + lead, e2 + lead), "text": t[s2:e2], "from": None, "to": None,
         "key": None, "loai": None, "do_chi_tiet": None}
    d.update(kw)
    return d


def hieu_thoi_gian(cau: str, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """MOI cum thoi gian trong cau, xep theo vi tri.

    Moi phan tu: {span, text, from, to, key, loai, do_chi_tiet}
      loai = "moc"       : mot ky co ngay (from/to ISO), do_chi_tiet ngay|tuan|thang|quy|nam|khoang
             "hoi_lai"   : co noi thoi gian ma khong doc chac (T9-T7, "theo tuan ngoai") -> from/to None
             "chia_nhom" : xin chia theo don vi ("theo tuan"), key = day..year, do_chi_tiet = don vi
    Bat bien voi find(): find() khac None -> trong ket qua co moc cung from/to/key/text.
    B64-5 v3: co phan tu hoi_lai -> find() None (ca ky chua ro, khong tra moc con lai).
    """
    raw = str(cau or "")
    t = raw.strip()
    if not t:
        return []
    lead = len(raw) - len(raw.lstrip())
    today = today or today_vn()
    cfg = _load()
    guard = cfg.get("guard") or {}
    out: List[Dict[str, Any]] = []
    phu = bytearray(len(t))
    bat_dau: Dict[int, tuple] = {}          # vi tri dau cum -> (key, loai)
    # Uu tien theo thu tu YAML (giong find), tham lam: cum da nhan thi muc sau khong chong len.
    for e in cfg["entries"]:
        if _la_muc_yeu(e):
            continue                          # muc yeu xet CUOI (_them_cum_yeu)
        for lang, pat in e["patterns"]:
            for m in pat.finditer(t):
                s, en = m.span()
                if en <= s or any(phu[s:en]):
                    continue
                if e["rule"] == "month" and _la_mot_dau_khoang(guard, t, m):
                    r = _HOI_LAI
                else:
                    r = _tinh(e, m, today)
                if not r:
                    continue                  # ngay khong ton tai (31/02): khong chiem cho, giong find
                if r is _HOI_LAI:
                    x = _phan_tu(t, s, en, lead, key=e["key"], loai="hoi_lai")
                else:
                    x = _phan_tu(t, s, en, lead, key=e["key"], loai="moc", **{
                        "from": r[0].isoformat(), "to": r[1].isoformat(), "do_chi_tiet": _do_chi_tiet(r[0], r[1])})
                out.append(x)
                _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)
                bat_dau[x["span"][0] - lead] = (e["key"], x["loai"])
    _moc_cut(t, lead, out, phu, bat_dau)
    _nam_co_duoi(t, lead, out, bat_dau)
    out.extend(_chia_nhom(t, lead, cfg.get("groups") or {}, phu, bat_dau))
    _after_day_con_can(t, lead, out)
    _them_cum_yeu(t, lead, cfg, out, phu)
    out.sort(key=lambda x: x["span"])
    return out


def _la_muc_yeu(e: dict) -> bool:
    return e.get("rule") == "hoi_lai" and bool((e.get("params") or {}).get("yeu"))


def _them_cum_yeu(t: str, lead: int, cfg: dict, out: List[Dict[str, Any]], phu: bytearray) -> None:
    # B65-4b: muc hoi_lai "yeu" (params yeu: true — "dao nay", "gan day", "thu 2" tran) chi la hoi lai khi cau
    # KHONG co moc nao khac. Co moc thi bo qua: find() giu dung moc do nhu truoc khi them muc (a2bc113), khong
    # bien cau da du ky thanh cau hoi lai. Xet SAU chia nhom: "theo tuan thu 2" van la MOT cum hoi lai cua
    # chia nhom, khong tach "thu 2" ra. Chi nhan cho chua co cum nao chiem.
    # "now" ("dang", "hien tai") khong tinh: la trang thai, khong noi ky — "dang fail KPI, tu gio den cuoi thang
    # ..." van phai hoi lai ky (dieu phoi B65-4b), khong lang le tra so hom nay.
    if any(x["loai"] == "moc" and x["key"] != "now" for x in out):
        return
    for e in cfg["entries"]:
        if not _la_muc_yeu(e):
            continue
        for _lang, pat in e["patterns"]:
            for m in pat.finditer(t):
                s, en = m.span()
                if en <= s or any(phu[s:en]):
                    continue
                x = _phan_tu(t, s, en, lead, key=e["key"], loai="hoi_lai")
                out.append(x)
                _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)


# "sau ngay X" chi co nghia X+1..hom nay khi cau KHONG noi them can nao. Sau X con "den/toi/until
# 20/9" (ngay tran khong thanh moc nen khong thay o danh sach) hay con cum thoi gian khac -> can
# tren/ky that nam o cho khac: doan hom nay la sai so lang le, nen hoi lai.
_NOI_NGAY = r"[\s,​‌‍⁠﻿­]*"
_CAN_SAU_NGAY = re.compile(
    _NOI_NGAY + r"(?:-|–|—|~|->|→)" + _NOI_NGAY + r"(?:ng[aà]y\s*)?\d", re.I)
_CAN_TU = re.compile(
    r"(?:\b(?:[dđ][eế]n|t[oớ]i|until|till|through|thru|to)\b|->|→)" + _NOI_NGAY
    + r"(?:(?:ng[aà]y|the|h[eế]t|cu[oố]i)\s*)?\d", re.I)


# B64-5 v5: moc khop NGAN hon phan thoi gian that dinh lien voi no -> moc da cat mat mot phan nguoi
# dung noi ("of 2026" trong "of 2026-13", "nam 2026" trong "thang 13 nam 2026", "of 2026" trong
# "September of 2026"). Tra moc rong hon (ca nam) la sai pham vi lang le -> hoi lai. Luat chung cho
# moi cach viet ma YAML chua bat (YAML bat cach nao thi cum da chiem cho, khong toi day).
_RONG = "[​-‍⁠﻿­]*"
# sau moc tan cung bang so: con "-so" / "/so" dinh lien (chi ky tu rong 0, khong khoang trang:
# "nam 2026 - 5 loi" la so dem, khong phai thang)
# B64-5c: moi dau gach Unicode (‒ – — ― − = U+2012..U+2015, U+2212) cung la gach: "nam 2026—5" truoc ra ca nam
_SO_DINH_SAU = re.compile(_RONG + r"[-‒-―−/]" + _RONG + r"\d+")
# truoc moc NAM: con "thang N" / "TN" / "month N" / ten thang dung ngay truoc. Neo "$" chi chay tren
# lat cat <= 40 ky tu (khong quet ca cau dai -> khong ReDoS).
_THANG_TRUOC = re.compile(
    # "\bt\d" (khong khoang trang): "dat 3, nam 2026" khong phai T3
    r"(?:(?:\bth[aá]ng|\bmonth)[\s​-‍⁠﻿]*\d{1,3}|\bt\d{1,3})[\s,​-‍⁠﻿]*$"
    r"|\b(?:january|february|march|april|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.?[\s,​-‍⁠﻿]*$", re.I)


def _moc_cut(t: str, lead: int, out: List[Dict[str, Any]], phu: bytearray, bat_dau: Dict[int, tuple]) -> None:
    for x in out:
        if x["loai"] != "moc":
            continue
        s, e = x["span"][0] - lead, x["span"][1] - lead
        # Chi moc CA NAM: moc hep hon ("T8" trong "T8-100" la ma model) dinh "-so" khong phai bi cat
        # mat thang, chan o day se hoi lai nham.
        if x["do_chi_tiet"] != "nam":
            continue
        m_sau = _SO_DINH_SAU.match(t, e) if t[s:e][-1:].isdigit() else None
        m_truoc = _THANG_TRUOC.search(t[max(0, s - 40):s])
        if not m_sau and not m_truoc:
            continue
        s2 = s - (len(t[max(0, s - 40):s]) - m_truoc.start()) if m_truoc else s
        e2 = m_sau.end() if m_sau else e
        # chi noi rong span khi phan noi chua thuoc cum khac (tranh hai cum chong nhau)
        if any(phu[s2:s]):
            s2 = s
        if any(phu[e:e2]):
            e2 = e
        x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
        x.update(_phan_tu(t, s2, e2, lead, key=x["key"], loai="hoi_lai"))
        _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)
        bat_dau.pop(s, None)
        bat_dau[x["span"][0] - lead] = (x["key"], "hoi_lai")


# B64-5 v7 (luat A, dieu phoi 13/10): moc NAM so ("cua 2026", "of 2026", "in 2026") con chu so hay
# tu thoi gian dinh ngay sau ("cua 2026.09", "cua 2026 quy 3", "of 2026 and 2025", "cua 2026 hom qua")
# -> nguoi dung noi nhieu hon mot nam; tra ca nam la nuot phan con lai. Hang rao cu chi biet "-"/"/",
# va tung dau van lot -> phan cach la BAT KY ky tu khong phai chu/so (tru het cau ?!\n).
_NAM_SO = re.compile(r"(?:19|20)\d{2}$")
# Chi moc nam sau GIOI TU (cua/of/in/trong/for/during) — dung pham vi loi da gap. "nam 2026 thang 12"
# tu 6cbb0e1 ra ca nam va bo B64-0 tester khoa hanh vi do (find cu == moi) -> khong dung toi o day.
_TIEN_TO_NAM = re.compile(r"(?:c[uủ]a|of|in|tr[oò]ng|for|during)\b", re.I)
_TIEN_TO_VI = re.compile(r"(?:c[uủ]a|tr[oò]ng)\b", re.I)
_NOI_NAM = r"[^\w?!]{0,8}"  # xuong dong cung la noi (tester v6: "of 2026\n5" -> hoi lai, khong ca nam)
_DUOI_NAM = re.compile(
    _NOI_NAM + r"(?:\d|(?:th[aá]ng|qu[yý]|tu[aầ]n|ng[aà]y|h[oô]m|n[aă]m|[dđ][eế]n|t[oớ]i|v[aà]"
    r"|months?|quarters?|weeks?|days?|years?|and|to|until|till|through|thru|today|yesterday"
    r"|january|february|march|april|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|q\d|t\d{1,2}|w\d{1,2})(?![^\W\d_]))", re.I)
# "nam 2026 thang nao cao nhat": hoi chon trong nam, khong phai moc thu hai -> nam van dung.
_DON_VI_NAO = re.compile(
    _NOI_NAM + r"(?:th[aá]ng|qu[yý]|tu[aầ]n|ng[aà]y|months?|quarters?|weeks?|days?)\s+n[aà]o\b", re.I)
_GAN_NAM = 12
# Moc dinh sau duoc COI la lam ro trong nam (thang/quy/ngay theo lich). Moc tuong doi (hom qua,
# thang truoc), tuan so, nam khac: mau thuan hoac khong chac -> hoi lai.
_LAM_RO_NAM = frozenset({"month", "month_year", "month_span", "quarter", "quarter_year",
                         "day_month", "day_text", "day_full", "date_range"})


def _nam_co_duoi(t: str, lead: int, out: List[Dict[str, Any]], bat_dau: Dict[int, tuple]) -> None:
    # tra theo vi tri dau cum (cac cum khong chong nhau nen moi vi tri mot cum): moi moc nam chi xet
    # _GAN_NAM o ke tiep -> tuyen tinh, cau 20.000 ky tu toan "of 2026/" khong thanh bac hai
    theo_dau = {y["span"][0] - lead: y for y in out if y["loai"] in ("moc", "hoi_lai")}
    bo = set()
    for x in out:
        if (x["key"] != "year" or x["loai"] != "moc" or not _NAM_SO.search(x["text"])
                or not _TIEN_TO_NAM.match(x["text"])):
            continue
        s, e = x["span"][0] - lead, x["span"][1] - lead
        y = next((theo_dau[i] for i in range(e, e + _GAN_NAM + 1) if i in theo_dau), None)
        if y is None and (not _DUOI_NAM.match(t, e) or _DON_VI_NAO.match(t, e)):
            continue
        # Nhuong cho moc cu the chi o gioi tu Viet (cua/trong): dung hanh vi 6cbb0e1 ("cua 2026 quy 3" ->
        # quy 3, cu khong co muc "cua <nam>"). Gioi tu Anh "in 2026 September" cu ra CA NAM va bo B64-0
        # tester khoa find cu == moi (duoi thoi gian khong mien tru) -> hoi lai: van khong de nam thang,
        # ma khong doi sang mot moc moi chua duoc duyet.
        if (y is not None and y["loai"] == "moc" and y["key"] in _LAM_RO_NAM and _TIEN_TO_VI.match(x["text"])
                and x["from"] <= y["from"] and y["to"] <= x["to"]):
            # moc cu the nam tron trong nam -> no thang; giu dau cho o bat_dau de "theo tuan cua 2026
            # thang 9" van la chia trong ky
            bo.add(id(x))
            bat_dau[s] = (y["key"], "moc")
        else:
            x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
            bat_dau[s] = (x["key"], "hoi_lai")
    if bo:
        out[:] = [x for x in out if id(x) not in bo]


def _after_day_con_can(t: str, lead: int, out: List[Dict[str, Any]]) -> None:
    for x in out:
        if x["key"] != "after_day" or x["loai"] != "moc":
            continue
        s, e = x["span"][0] - lead, x["span"][1] - lead
        khac = any(y is not x and y["loai"] in ("moc", "hoi_lai") for y in out)
        if khac or _CAN_SAU_NGAY.match(t, e) or _CAN_TU.search(t[:s] + " " + t[e:]):
            x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})


def _chia_nhom(t: str, lead: int, gr: dict, phu: bytearray, bat_dau: Dict[int, tuple]) -> List[Dict[str, Any]]:
    """'<tu dan> <don vi>' -> chia_nhom, hoac hoi_lai khi ngay sau don vi la tu chi moc.

    Khong chac la chia thi KHONG coi la chia: sai chieu "chia theo tuan" lang le doi bang so lieu,
    con hoi lai chi ton mot luot.
    """
    if not gr.get("re"):
        return []
    out: List[Dict[str, Any]] = []
    for m in gr["re"].finditer(t):
        ten = next((n for n, v in m.groupdict().items() if v is not None and n[:2] in ("u_", "k_")), None)
        if not ten:
            continue
        k = ten[2:]
        s, end = m.span()
        if any(phu[s:end]):
            continue                          # don vi nam trong moc ("tuan nay", "nam ngoai")
        if gr.get("not_unit") and gr["not_unit"].match(t, m.start(ten)):
            continue                          # "theo quy trinh", "theo tuan tu"
        p = end
        # bo qua ca ky tu rong 0 (ZWSP... dan tu Zalo/Excel): khong thi "tuan<ZWSP> ngoai" lot
        # qua kiem tu chi moc va thanh chia nham
        while p < len(t) and (t[p].isspace() or t[p] in _RONG_0):
            p += 1
        if gr.get("ts_sau") and gr.get("ts_dan") and gr["ts_dan"].match(t, s) and gr["ts_sau"].match(t, p):
            continue                          # "moi ngay lam 2 ca": nhip lam viec, khong xin chia
        noi =gr["noi"].match(t, p) if gr.get("noi") else None
        q = noi.end() if noi else p
        # cum moc / hoi lai bat dau ngay sau don vi (hoac sau chu noi)
        sau = next((bat_dau[i] for i in range(end, q + 1) if i in bat_dau), None)
        tu_moc = None if sau else (gr["moc"].match(t, q) if gr.get("moc") else None)
        hoi = False
        e_span = end
        if noi and sau and sau[1] == "moc" and sau[0] != "now":
            # B64-5 v4: "theo tuan cua thang 9/2026", "by month of 2026": nguoi dung da noi ro ky -> chia
            # trong ky do (nhu 6cbb0e1). Hoi lai o day la hoi thua, mat chuc nang du cau da du du kien.
            pass
        elif noi and (sau or tu_moc):
            # sau chu noi la tu mo ho ("cua tuan 3", "of now", "cua thu 2", so tran): khong chac -> hoi
            hoi, e_span = True, q
        elif sau:
            # "theo tuan hien tai": moc 'now' la mot thoi diem, khong phai ky de chia -> la "tuan nay"
            # noi kieu khac, khong chac. Moc la ky ("thang truoc", "3 thang gan nhat") -> chia trong ky.
            hoi = sau[0] == "now" or sau[1] == "hoi_lai"
        elif tu_moc:
            hoi, e_span = True, tu_moc.end()  # "tuan ngoai", "tuan thu 2", "tuan 3 nam 2026"
        if hoi:
            # khong lan sang moc dung sau ("tuan 3 nam 2026": dung truoc "nam 2026")
            ke = next((i for i in range(end, e_span) if phu[i]), e_span)
            x = _phan_tu(t, s, max(end, ke), lead, key=k, loai="hoi_lai")
        else:
            x = _phan_tu(t, s, end, lead, key=k, loai="chia_nhom", do_chi_tiet=_CHI_TIET.get(k, k))
        out.append(x)
        _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)
    return out


def co_thoi_gian(cau: str, today: Optional[date] = None) -> bool:
    """Cau co neu ky / moc thoi gian (moc hoac hoi_lai). Chi xin chia ("theo tuan") khong tinh."""
    return any(x["loai"] in ("moc", "hoi_lai") for x in hieu_thoi_gian(cau, today))


def bo_cum_thoi_gian(cau: str, today: Optional[date] = None) -> str:
    """Cau da bo cac cum moc / hoi_lai (giu cum chia nhom), gop khoang trang."""
    raw = str(cau or "")
    parts, i = [], 0
    for x in hieu_thoi_gian(raw, today):
        if x["loai"] in ("moc", "hoi_lai"):
            a, b = x["span"]
            parts.append(raw[i:a])
            i = b
    parts.append(raw[i:])
    return " ".join("".join(parts).split())
