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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)

_CONFIG = Path(__file__).resolve().parents[1] / "config" / "time_expressions.yaml"
_TZ = timezone(timedelta(hours=7))
_LANGS = ("vi", "en", "ko")

_CACHE: Dict[str, Any] = {"stamp": None, "entries": [], "anchors": [], "hints": [], "guard": {}}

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
    return datetime.now(_TZ).date()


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
                  guard=guard)
    return _CACHE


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
    return n + 2000 if n < 100 else n


def _safe(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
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


# ------------------------------------------------------------------ tinh theo luat
def _compute(rule: str, params: dict, g: dict, today: date) -> Optional[tuple]:
    if rule == "fixed":
        return fixed_range(str(params.get("what")), today)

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
        n = max(1, int(g.get("n") or 1))
        unit = params.get("unit")
        if unit == "day":
            return today - timedelta(days=n - 1), today
        if unit == "week":
            return today - timedelta(days=7 * n - 1), today
        if unit == "year":
            return _shift_months(today, -12 * n) + timedelta(days=1), today
        return _shift_months(today, -n) + timedelta(days=1), today

    if rule == "year":
        y = int(g.get("year") or 0)
        return (date(y, 1, 1), date(y, 12, 31)) if 1900 <= y <= 2100 else None

    if rule == "year_range":
        y1, y2 = sorted((int(g.get("y1") or 0), int(g.get("y2") or 0)))
        return (date(y1, 1, 1), date(y2, 12, 31)) if 1900 <= y1 <= 2100 and y2 <= 2100 else None

    if rule == "range":
        y2 = _year4(g.get("y2")) or _year4(g.get("y1"))
        y1 = _year4(g.get("y1")) or y2
        explicit = bool(y1 or y2)
        y1, y2 = y1 or today.year, y2 or today.year
        a = _safe(y1, int(g["m1"]), int(g["d1"]))
        b = _safe(y2, int(g["m2"]), int(g["d2"]))
        if not a or not b:
            return None
        if not explicit and a > today:
            a, b = a.replace(year=a.year - 1), b.replace(year=b.year - 1)
        return (a, b) if a <= b else (b, a)

    if rule == "month_span":
        m1 = _MONTH_NAMES.get(str(g.get("mn1") or "").lower()) or int(g.get("m1") or 0)
        m2 = _MONTH_NAMES.get(str(g.get("mn2") or "").lower()) or int(g.get("m2") or 0)
        if not (1 <= m1 <= 12 and 1 <= m2 <= 12):
            return None
        y1 = _year4(g.get("y1"))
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
        for lang, pat in e["patterns"]:
            m = pat.search(t)
            if not m:
                continue
            if e["rule"] == "month" and _la_mot_dau_khoang(guard, t, m):
                return None                       # cau dang khoang ma khong doc duoc -> hoi lai
            r = _compute(e["rule"], e["params"], m.groupdict(), today)
            if r is _HOI_LAI:
                return None
            if r:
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
    return str(period["to"]) >= (today or today_vn()).isoformat()
