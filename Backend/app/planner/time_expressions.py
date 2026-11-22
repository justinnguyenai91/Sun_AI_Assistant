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
from functools import lru_cache
import hashlib
import logging
import os
import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.yaml_chat import nap_chat

from app.dw import gio_vn  # B64-0: "hom nay" chi tu mot cho (ngay VN, +07)

logger = logging.getLogger(__name__)

_CONFIG = Path(__file__).resolve().parents[1] / "config" / "time_expressions.yaml"
_LANGS = ("vi", "en", "ko")

_CACHE: Dict[str, Any] = {"stamp": None, "entries": [], "anchors": [], "hints": [], "guard": {}, "groups": {},
                          "khung": [], "khung_tu_ngay": [], "khung_gio_le": [], "buoi_sau": [], "buoi_truoc": [],
                          "don_vi_sau": [], "don_vi_moc": [], "buoi_le": [], "gioi_tu_moc": [], "day_part_today": frozenset(),
                          "time_settings": {}}

# B65-8 L1 vong 2: cung mot cau thuong bi quet nhieu lan (find roi hieu_thoi_gian; kiem_so goi hieu_thoi_gian 3
# lan tren cung van ban) va moi lan chay lai ~200 mau tren ca chuoi -> chuoi rac 20 KB mat 0,2 s moi lan. Nho cac
# MAU KHONG KHOP cau do de lan sau bo qua. Chi nho "khong khop" (tinh chat thuan cua regex tren chuoi, search None
# <=> finditer rong), khong nho ket qua: test thay _compute/_load gia van thay dung hanh vi. Khoa la doi tuong mau
# (giu song doi tuong) nen YAML nap lai -> mau moi -> khong dung nham.
_KK_TOI_DA = 4
_KHONG_KHOP: Dict[str, set] = {}


def _env_int(name: str, default: int) -> int:
    # Env override for a module constant, like TOOL_SCHEMA_CACHE_TTL in
    # tool_selector.py: a missing or unparsable value keeps the default
    # instead of breaking the import, and a non-positive value is ignored.
    try:
        value = int(os.getenv(name, "") or default)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


# E884: longest single input find() may scan, in characters. Basis: the
# longest real question measured in the fixtures is 109 chars
# (hoi_quy_chat_that.yaml, luot d1769bc3bc0944fa), and 2000 matches the
# _CHO_KY_LUU_TOI_DA truncation app.py already applies before find() on
# its own paths, so no real question is near the cap. Override with the
# MAX_TIME_SCAN_CHARS env var.
MAX_TIME_SCAN_CHARS = _env_int("MAX_TIME_SCAN_CHARS", 2000)


def _mau_khong_khop(t: str) -> set:
    s = _KHONG_KHOP.get(t)
    if s is None:
        s = set()
        try:
            while len(_KHONG_KHOP) >= _KK_TOI_DA:
                _KHONG_KHOP.pop(next(iter(_KHONG_KHOP)), None)
        except (RuntimeError, StopIteration):    # luong khac vua sua dict: chi mat bo nho dem, khong sai ket qua
            pass
        _KHONG_KHOP[t] = s
    return s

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
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4,
          # B65-8 L1: so thu tu tieng Anh "3rd quarter"
          "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "first": 1, "second": 2, "third": 3, "fourth": 4}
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
    with _CONFIG.open("r", encoding="utf-8") as f:
        doc = nap_chat(f) or {}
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
    def _theo_ngon_ngu(ten: str) -> list:
        ds = []
        for lang in _LANGS:
            for p in ((doc.get(ten) or {}).get(lang) or []):
                for k, v in macros.items():
                    p = p.replace("@%s@" % k, v)
                try:
                    ds.append((lang, re.compile(p, re.IGNORECASE)))
                except re.error as ex:
                    logger.error("[ThoiGian] regex sai o %s (%s): %s", ten, lang, ex)
        return ds

    _gioi = []
    for _lang in _LANGS:
        for _w in ((doc.get("gioi_tu_moc") or {}).get(_lang) or []):
            _t = unicodedata.normalize("NFKD", str(_w or "")).replace("\u0111", "d").replace("\u0110", "D")
            _t = "".join(_c for _c in _t if unicodedata.category(_c) != "Mn").casefold().strip()
            if _t and _t not in _gioi:
                _gioi.append(_t)
    _CACHE.update(stamp=stamp, entries=entries, anchors=doc.get("prompt_anchors") or [], hints=hints,
                  gioi_tu_moc=_gioi,
                  guard=guard, groups=_load_groups(doc.get("group_units") or {}), khung=_theo_ngon_ngu("time_window"),
                  khung_tu_ngay=_theo_ngon_ngu("time_window_tu_ngay"),
                  khung_gio_le=_theo_ngon_ngu("time_window_gio_le"),
                  buoi_sau=_theo_ngon_ngu("time_window_buoi_sau"), buoi_truoc=_theo_ngon_ngu("time_window_buoi_truoc"),
                  buoi_le=_theo_ngon_ngu("time_window_buoi_le"),
                   day_part_today=frozenset(" ".join(str(_x).split()).lower() for _lg in _LANGS for _x in ((doc.get("day_part_today") or {}).get(_lg) or [])),
                   compare_connectors={_lg: tuple(" ".join(str(_w).split()).lower()
                                         for _w in ((doc.get("compare_connectors") or {}).get(_lg) or []))
                                      for _lg in _LANGS},
                   bare_day_after_join=_theo_ngon_ngu("bare_day_after_join"),
                  don_vi_sau=_theo_ngon_ngu("time_window_don_vi_sau"),
                  don_vi_moc=_theo_ngon_ngu("time_window_don_vi_moc"),
                  time_settings=doc.get("time_settings") or {})
    return _CACHE


def latest_data_lookback_days() -> int:
    """How many days back "the latest day with data" may look (GS E249).

    Read from time_expressions.yaml (time_settings.latest_day_lookback_days),
    the only source of the number; a missing or invalid value is a config
    error, not a silent default."""
    n = int((_load().get("time_settings") or {}).get("latest_day_lookback_days") or 0)
    if n <= 0:
        raise ValueError("time_settings_latest_day_lookback_days_invalid")
    return n


def latest_data_lookback_window(today):
    """The search window (today - N days, today) for "the latest day with
    data" (GS E249). The ONLY place this window is computed (B64-1 part 4:
    no period length is hard-coded anywhere else). The actual day is known
    only once data arrives (the planner narrows to the latest day with rows)."""
    return today - timedelta(days=latest_data_lookback_days()), today


def gioi_tu_moc() -> frozenset:
    """B102c1v8: tap DONG gioi tu dung truoc moc thoi gian (YAML gioi_tu_moc),
    da _fold (khong dau, chu thuong). YAML loi / thieu khoa -> tap rong (khong
    bo qua token nao, ten la van bao)."""
    try:
        return frozenset(_load().get("gioi_tu_moc") or ())
    except Exception:
        return frozenset()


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
    # Standalone frequency words (group_units.standalone): one f_<key> group
    # per unit, combining vi/en spellings. Word boundaries around each
    # spelling; ko spellings, if ever added, stay bare (no reliable \b
    # when glued to the next syllable block) — see the YAML note.
    for u in g.get("standalone") or []:
        k = str(u.get("key") or "")
        if not re.fullmatch(r"[a-z]+", k):
            continue
        _alts = [r"\b(?:%s)\b" % p for lang in ("vi", "en") for p in (u.get(lang) or [])]
        _alts += [p for p in (u.get("ko") or [])]
        if _alts:
            parts.append("(?P<f_%s>%s)" % (k, "|".join(_alts)))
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
    if what == "tomorrow":
        d = today + timedelta(days=1)
        return d, d
    if what == "day_after_tomorrow":
        d = today + timedelta(days=2)
        return d, d
    if what == "next_week":
        a = _week_start(today) + timedelta(days=7)
        return a, a + timedelta(days=6)
    if what == "next_month":
        p = _shift_months(today.replace(day=1), 1)
        return _month_range(p.year, p.month)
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
    if what == "year_before_last":
        return date(today.year - 2, 1, 1), date(today.year - 2, 12, 31)
    if what == "next_year":
        return date(today.year + 1, 1, 1), date(today.year + 1, 12, 31)
    return None


def _nam_tu_nhom(g: dict, today: date) -> Optional[int]:
    """Nam tuong doi tu nhom ten cua macro NAM_TD (ynay/ytruoc/ykia/ysau, ban en them hau to _en); khong co -> None.

    Mot cho doc cho moi muc (khoang thang, khoang quy, nua nam, N thang dau): truoc moi muc tu viet
    "ynay -> nam nay, ytruoc -> nam ngoai" va quen nam sau / nam kia."""
    for k, lech in (("ynay", 0), ("ykia", -2), ("ytruoc", -1), ("ysau", 1)):
        if g.get(k) or g.get(k + "_en"):
            return today.year + lech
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
        # B65-8: "0 ngay gan nhat", "최근 0일", "지난 0개월": 0 don vi la khong co ky; truoc last_n_range nang len 1
        # (lang le ra hom nay / 1 thang). Khong doan -> hoi lai.
        if g.get("n") is not None and int(g["n"]) == 0:
            return _HOI_LAI
        return last_n_range(int(g.get("n") or 1), params.get("unit"), today)

    if rule == "latest_day_with_data":
        # KHOAN-GAN-NHAT (GS E249): "the latest day with data" = a look-back window of at
        # most N days (N from config, see latest_data_lookback_window); the actual day is
        # known only once data arrives (the planner narrows to the latest day with rows).
        return latest_data_lookback_window(today)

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
        if "m1" not in g and "mn1" not in g:
            m1 = m2                               # B65-8 "01-31/08/2026": mau khong co thang dau = cung thang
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
        y2 = _year4(g.get("y2")) or _year4(g.get("y")) or _nam_tu_nhom(g, today)
        if params.get("abbr") and not (y1 or y2):
            # "T2-T6" trong xuong la thu 2 den thu 6: chi nhan la thang khi co dau
            # hieu thang (T1/T8..T12 khong phai thu, "T02" khong ai viet cho thu).
            # B65-8: xet ca cac thang GIUA ("T2 T8 T3"): co T8 thi ca chuoi la thang; thu tu lon xon do
            # _tach_liet_ke danh hoi lai (truoc bo ca chuoi, muc "T8" le lay mot thang).
            ends = (str(g.get("m1") or ""), str(g.get("m2") or "")) + tuple(re.findall(r"\d+", g.get("giua") or ""))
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
        y = int(g.get("yt") or 0) or _nam_tu_nhom(g, today) or 0   # B65-8 "... den het quy 4 nam nay / nam sau"
        if g.get("thua") or not (1 <= q1 <= q2 <= 4) or not _nam_hop_le(y):
            return _HOI_LAI
        if g.get("noi") and _NOI_LIET_KE_RE.search(g["noi"]) and q2 != q1 + 1:
            # B65-8 (H34): "nam 2026 quy 1 va 3" — liet ke hai quy KHONG lien; dau sau chi la so tran nen khong tach
            # duoc tung ky (_tach_liet_ke can dau hieu quy o moi dau). Khong gop thanh Q1..Q3 -> hoi lai.
            return _HOI_LAI
        return _quarter_range(y, q1)[0], _quarter_range(y, q2)[1]

    if rule == "n_thang_dau":
        # B64-5c "N thang dau/cuoi nam Y". Khong co nam -> nam nao (nay? vua xong?) khong chac -> hoi lai;
        # N ngoai 1..12 khong phai mot phan cua nam -> hoi lai, khong cat bot.
        n = int(g.get("n") or 0)
        y = int(g.get("year") or 0) or _nam_tu_nhom(g, today) or 0
        if not y and g.get("nam_vang") is not None:
            y = today.year                        # B65-8b: "6 thang dau nam" (vi) khong nam = nam nay (chu SP S2)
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
        if params.get("huong") == "toi":
            # B65-8b "thang 12 toi": tinh VE SAU tu hom nay. Thang sau thang hien tai -> nam nay; thang hien tai hoac
            # da qua -> nam sau (dang thang 10, "thang 10 toi" la 10/2027, khong phai thang dang chay).
            return _month_range(today.year if m > today.month else today.year + 1, m)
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

    if rule == "half":
        h = str(g.get("h") or "").lower()
        n = 1 if h[:1] in ("1", "f", "d", "đ", "상") else 2
        y = g.get("year") or g.get("year2") or _nam_tu_nhom(g, today)
        # Chua co nam: NAM NAY (B65-8b, chu SP S2: "nua dau nam" = H1 nam nay, khop luat "dau nam"). Truoc lay nua gan nhat
        # da bat dau; nay nua chua toi cung la nam nay (ky tuong lai thi co tuong_lai, lop goi cat tai hom nay theo H67).
        # Cum co nam tuong doi ("nam ngoai") duoc _ky_nam_tuong_doi doi nam; cum khong nam ma khong thuoc dang
        # "nua dau/cuoi nam" / 상반기 van bi chuyen thanh hoi lai o do.
        yy = int(y) if y else today.year
        return date(yy, 6 * n - 5, 1), _month_range(yy, 6 * n)[1]

    if rule == "day":
        d = int(g.get("day") or 0)
        m = _MONTH_NAMES.get(str(g.get("month_name") or "").lower()) or int(g.get("month") or 0)
        if params.get("gach") and d <= m:
            return _HOI_LAI                       # B65-8b "ngay 5-9": ngay 5 thang 9 hay ngay 5 den ngay 9? -> hoi lai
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


# B65-8 L2: "nay" dung rieng chi la hom nay khi cau CO DAU tieng Viet (muc YAML params can_dau). Cau khong dau
# thi "nay" thuong la "nay" chua go dau ("may nay loi gi") -> giu nhu cu (khong moc).
_CO_DAU_VIET = re.compile("[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ̀-ͯ]", re.I)  # + dau to hop: cau dan tu nguon NFD
# Tu dung TRUOC "nay" lam cum KHONG phai hom nay: tu nay / den nay / toi nay (ca "toi" khong dau: "toi nay" chua go
# dau co the la "toi nay" hay "tới nay" -> khong chac, khong bat), xua / lau / truoc nay (tu truoc toi gio), hien
# nay (muc "now" lo), dao nay, ngay nay (thoi nay), may / bay nay (may hom nay -> nhieu ngay, khong ro ky).
_TRUOC_NAY_KHONG_PHAI = frozenset({"từ", "tu", "đến", "den", "tới", "toi", "xưa", "xua", "lâu", "lau", "trước",
                                   "truoc", "hiện", "hien", "dạo", "dao", "ngày", "ngay", "mấy", "may", "bấy", "bay"})
_SAU_NAY_KHONG_PHAI = frozenset({"mai"})            # "nay mai" = sap toi
_TU_CUOI = re.compile(r"([^\W\d_]+)[\s​-‍⁠﻿ ]*$")
_TU_DAU = re.compile(r"[\s​-‍⁠﻿ ]*([^\W\d_]+)")


def _bo_nay_rieng(t: str, m) -> bool:
    """True = cum "nay" vua khop KHONG phai hom nay (theo tu dung ngay truoc / sau)."""
    import unicodedata
    # cat 40 ky tu truoc: mau neo "$" tren ca chuoi dai la ReDoS
    a = _TU_CUOI.search(t[max(0, m.start() - 40):m.start()])
    if a and unicodedata.normalize("NFC", a.group(1)).lower() in _TRUOC_NAY_KHONG_PHAI:
        return True
    b = _TU_DAU.match(t, m.end())
    return bool(b and unicodedata.normalize("NFC", b.group(1)).lower() in _SAU_NAY_KHONG_PHAI)


def _bo_khop(e: dict, t: str, m, co_dau: Optional[bool]) -> bool:
    """Muc can_dau: bo khop khi cau khong dau hoac "nay" nam trong cum khac nghia (xem _bo_nay_rieng)."""
    if not (e.get("params") or {}).get("can_dau"):
        return False
    return not co_dau or _bo_nay_rieng(t, m)


# ------------------------------------------------------------------ khung gio (B65-8 L2)
def _gio_phut(h, mi, ap, b) -> Optional[tuple]:
    """(gio, phut) 24h tu nhom regex; sai (25h, 19:75, 13pm) -> None."""
    try:
        h = int(h)
        mi = int(mi) if mi else 0
    except (TypeError, ValueError):
        return None
    ap = (ap or "").lower().replace(".", "")[:1] or {"오후": "p", "오전": "a"}.get(b or "", "")
    if ap:
        if not 1 <= h <= 12:
            return None
        h = (h % 12) + (12 if ap == "p" else 0)
    if not (0 <= h <= 24 and 0 <= mi <= 59) or (h == 24 and mi):
        return None
    return h, mi


# B65-8d: don vi DO LUONG dung sat sau ve cuoi chua co don vi gio ("0.25-8 mm", "7.00-9 kg", "5.30-8 độ",
# "2.45-3 m/s", "1.20-3 USD", "0.25-8mm") -> day la dai so do, khong phai khung gio. Theo lop don vi, khong theo
# cau. Bo tu 1 chu mo ho trong cau tieng Viet/Anh ("a", "s", "l", "n", "in", "do") de khong nuot khung that.
_DON_VI_DO = re.compile(
    r"[\s ​]*(?:[µμu]m|nm|mm|cm|dm|km|m[23²³]?|mg|kg|t[aấ]n|tons?|lbs?|%|‰|ppm|ppb|°c?|℃|độ|ml|lít|lit"
    r"|mv|kv|v|ma|kn|kpa|mpa|gpa|pa|bar|psi|hz|khz|kw|w|rpm|pcs|ea|c[aá]i|chi[eế]c|t[aấ]m|cu[oộ]n|usd|vnd|vnđ|krw"
    r"|won|원|개|giây|gi[aâ]y|sec|ph[uú]t|mins?|inch|ft)(?![^\W\d_])",
    re.IGNORECASE)

_BUOI_KO = {"오전": "a", "아침": "a", "새벽": "a", "오후": "p", "저녁": "t"}
_BUOI = {"sang": "a", "am": "a", "morning": "a", "inthemorning": "a", "chieu": "p", "pm": "p", "afternoon": "p",
         "intheafternoon": "p", "toi": "t", "evening": "t", "intheevening": "t", "trua": "tr"}


def _lop_buoi(w: str) -> str:
    """Tu buoi -> "a" (sang/am), "p" (chieu/pm), "t" (toi), "tr" (trua), "?" (dem/khuya/night/밤: mo ho)."""
    w = (w or "").strip().lower()
    if w in _BUOI_KO:
        return _BUOI_KO[w]                       # Han: NFD tach jamo, tra truoc khi bo dau
    w = unicodedata.normalize("NFD", w.replace("đ", "d"))
    w = "".join(c for c in w if not unicodedata.combining(c) and c.isalnum())
    if w.startswith("buoi"):
        w = w[4:]
    return _BUOI.get(w, "?")


def _theo_buoi(hm: tuple, lop: str) -> Optional[tuple]:
    """Ap buoi cho mot ve CHUA co am/pm; gio trai buoi ("13h sang", "12h toi" = nua dem?) -> None (hoi lai)."""
    h, mi = hm
    if lop == "a":
        return hm if h < 12 else None
    if lop in ("p", "t"):
        if 1 <= h <= 11:
            return h + 12, mi
        if h == 12:
            return hm if lop == "p" else None
        return hm if 13 <= h <= 23 else None
    if lop == "tr":
        if 10 <= h <= 14:
            return hm
        return (h + 12, mi) if h in (1, 2) else None
    return None


def _khung_tu_khop(lang: str, g: dict, buoi: Optional[str] = None):
    """Khop regex time_window -> ((h1, m1), (h2, m2)), _HOI_LAI (gio sai / khong chac) hoac None (khong phai khung
    gio). buoi = lop tu _lop_buoi cua tu buoi dung sat truoc/sau cum (ap cho ca hai ve)."""
    if buoi == "!":                              # don vi that co buoi + con moc ngay/ky: buoi khong bo im lang (vong 3)
        return _HOI_LAI
    ap1, ap2 = g.get("ap1"), g.get("ap2")
    b1, b2 = g.get("b1"), g.get("b2")
    m1, m2 = g.get("m1") or g.get("m1c"), g.get("m2") or g.get("m2c")
    hoi = False
    if "u1" in g:
        # Mau vi "mot ve thieu don vi" (vong sua 3). Ca hai ve tran ("line 7-9") -> khong phai gio.
        don1, don2 = g.get("u1") or g.get("s1"), g.get("u2") or g.get("s2")
        # B65-8e: tu buoi sat cum ("sang 7-9", "7-9 toi", "7-9 in the morning") la don vi gio cua ca cum: hai ve
        # tran van la khung gio, doc theo buoi o duoi. Khong co buoi thi "line 7-9" / "7-9 hom qua" giu nhu cu.
        tran_ca_hai = not don1 and not don2
        if tran_ca_hai and not buoi:
            return None
        for h, don, dau, mc in ((g.get("h1"), don1, g.get("s1"), g.get("m1c")),
                                (g.get("h2"), don2, g.get("s2"), g.get("m2c"))):
            if (not don or don.lower() == "g") and int(h) > 24:
                # "50-60g", "30-40": so dem / khoi luong. Co buoi sat cum ("sang 30-40") thi khong chac -> hoi lai,
                # khong roi ve ca ngay im lang.
                return _HOI_LAI if tran_ca_hai else None
            if dau == ".":
                if int(mc) > 59:
                    return None                  # "0.85-0.90": so thap phan
                if 1 <= int(mc) <= 12:
                    return None                  # "19.04-20.04": ngay dd.mm (test_b65_8 M_KHONG), de muc ngay doc
        # B65-8d: "h.mm" voi phut khac 00 ("0.25", "1.30", "2.45") giong so thap phan hon gio. Chi coi la gio khi
        # ve kia CHAC la gio (h/gio/g/":"/".00") hoac cung dang cham ("8.30-9.30": hai ve cung kieu, phut <= 59).
        # "0.xx" gan nhu luon la ty le. Khong chac -> khong phai khung gio (giu hanh vi cu: ca ngay, dai so con nguyen).
        ves = [(g.get("h1"), g.get("u1"), g.get("s1"), g.get("m1c")), (g.get("h2"), g.get("u2"), g.get("s2"), g.get("m2c"))]
        for i, (h, don, dau, mc) in enumerate(ves):
            if dau != "." or mc == "00":
                continue
            if int(h) == 0:
                return None
            _h, don_k, dau_k, _mc = ves[1 - i]
            if not (don_k or dau_k == ":" or dau_k == "." or buoi):
                return None                      # "1.30-2", "0.25 -> 8": ve kia tran; "7.30-9 am" co buoi -> gio
        noi = g.get("noi") or ""
        if (not don1 or not don2) and noi[:1].isalpha():
            hoi = True                           # "7 den 9h": ve tran noi bang chu, de lan voi "ngay 7 den ..."
    if lang == "en":
        # moi ve phai co ":" phut hoac am/pm; ve dau tran chi duoc khi ve sau co am/pm ("7-8pm" = 19h-20h)
        if not (ap2 or g.get("m2c")) or not (ap1 or g.get("m1c") or ap2):
            return None
        if not ap1 and not g.get("m1c"):
            ap1 = ap2
    if lang == "ko" and b1 and not b2:
        b2 = b1                                  # "오후 7시~8시": ve sau cung buoi chieu
    a = _gio_phut(g.get("h1"), m1, ap1, b1)
    b = _gio_phut(g.get("h2"), m2, ap2, b2)
    if hoi or a is None or b is None or a == (24, 0):
        return _HOI_LAI
    if buoi:
        kq = []
        for hm, ap, bb in ((a, ap1, b1), (b, ap2, b2)):
            co = (ap or "").lower().replace(".", "")[:1] or {"오후": "p", "오전": "a"}.get(bb or "", "")
            if co:                               # ve da co am/pm: buoi phai cung nua ngay, trai -> hoi lai
                if buoi == "?" or (co == "a") != (buoi == "a"):
                    return _HOI_LAI
                kq.append(hm)
                continue
            hm = _theo_buoi(hm, buoi)
            if hm is None:
                return _HOI_LAI
            kq.append(hm)
        a, b = kq
    return a, b


def _g_tach_roi(m) -> bool:
    """B65-8e: "2-5 g" — don vi "g" DUY NHAT, dung tach bang khoang trang, khong phut, ve kia tran: "g" o day giong
    gram hon gio -> hoi lai. Viet dinh ("7-9g", "7g-9", "7g30-9g") la cach viet gio da nhan o vong 3, giu nguyen."""
    g = m.groupdict()
    if "u1" not in g or any(g.get(x) for x in ("m1", "m2", "m1c", "m2c", "s1", "s2")):
        return False
    dv = [(x, (g.get(x) or "").lower()) for x in ("u1", "u2")]
    co = [x for x, v in dv if v]
    if len(co) != 1 or g.get(co[0]).lower() != "g":
        return False
    i = m.start(co[0])
    return i > 0 and m.string[i - 1].isspace()


_SAU_MOC = [0]                                   # do sau de quy: _don_vi_mo_dau_moc -> hieu_thoi_gian -> _buoi_cua_khung


@lru_cache(maxsize=4096)
def _doc_duoi_moc(duoi: str, ue: int) -> bool:
    """Bo doc ngay/ky co san (hieu_thoi_gian) tren phan duoi bat dau tu chu don vi (<= 80 ky tu): co moc/hoi_lai
    bat dau trong chinh chu don vi ("thang nay", "ngay 15/10", "thang 10": span tu 0) khong. Moc dung SAU chu don
    vi ("7-9 phut hom qua") la moc rieng cua don vi that, khong tinh."""
    return any(x["loai"] in ("moc", "hoi_lai") and x["key"] != "time_window" and x["span"][0] <= ue
               for x in hieu_thoi_gian(duoi, today_vn()))


def _don_vi_mo_dau_moc(duoi: str, ue: int, lang: str, cfg: dict) -> bool:
    """Chu don vi sau "7-9" ("ngay", "thang", "tuan", "day"...) co MO DAU mot moc ngay/ky khong ("ngay hom qua",
    "ngay 15", "tuan sau", "day before yesterday")? Co -> "7-9" van la khung gio gan moc do (nhu truoc B65-8f),
    khong -> don vi that ("7-9 ngay", "7-9 phut hom qua": khoang ngay/thoi luong). Thu bang CHINH cac mau ngay/ky
    co san, deu khop tai dau `duoi`: (1) bo doc hieu_thoi_gian, (2) time_window_tu_ngay (ngay mai/ngay 15/day
    before...), (3) time_window_don_vi_moc (don vi + tu chi ky: tuan sau/thang nay/ngay hom qua). Mau (2)(3) chi
    xet cung ngon ngu voi chu don vi; "ko" khong co (3) vi chu don vi Han dung SAU so."""
    if _SAU_MOC[0] >= 2:                         # chan de quy: khung long trong duoi -> coi la khong moc (nhu cu)
        return False
    _SAU_MOC[0] += 1
    try:
        if _doc_duoi_moc(duoi, ue):
            return True
        return any(l == lang and p.match(duoi) for ten in ("khung_tu_ngay", "don_vi_moc")
                   for l, p in cfg.get(ten) or [])
    finally:
        _SAU_MOC[0] -= 1


@lru_cache(maxsize=4096)
def _co_moc_duoi(duoi: str, chi_moc: bool) -> bool:
    """Doan van ngan (<= 120 ky tu) co moc ngay/ky khong -> buoi bi bo se de lai ca ngay/ky im lang. chi_moc: chi
    tinh moc that, khong tinh hoi_lai ("9월" la thang 9; "9개월" la thoi luong, khong). Dem _SAU_MOC chan de quy."""
    _SAU_MOC[0] += 1
    try:
        return any(x["loai"] == "moc" or (x["loai"] == "hoi_lai" and not chi_moc)
                   for x in hieu_thoi_gian(duoi, today_vn()) if x["key"] != "time_window")
    finally:
        _SAU_MOC[0] -= 1


def _bo_buoi_con_moc(t: str, m, en: int) -> bool:
    """Khung la don vi that + co buoi (da biet) ma ve sau gan don vi ("9월") hoac phan sau don vi ("hom qua") van
    ra mot moc ngay/ky: bo buoi se de lai ca ngay/ky -> phai hoi lai (vong 3)."""
    if _SAU_MOC[0]:
        return False
    h2 = m.start("h2") if "h2" in m.groupdict() and m.group("h2") else en
    return _co_moc_duoi(t[en:en + 120], False) or _co_moc_duoi(t[h2:en + 8], True)


def _buoi_cua_khung(t: str, m, cfg: dict, phu: bytearray) -> tuple:
    """_buoi_quanh cho mot khop khung: B65-8f — ve cuoi tran + dung sat don vi ngay/thang/thoi luong
    ("sang 7-9 thang 10", "오후 7-9월", "7-9 ngay"): "7-9" la thang/ngay/so luong, buoi khong lam no thanh gio ->
    nhu truoc B65-8e (khong buoi). Chi xet mau "u1" (hai ve thieu don vi) va ve dau khong co don vi/":"/".":
    "7:30-9 ngay 15/10" co ve dau chac la gio nen van la khung. Ve sau co "h"/"시" la gio that."""
    g, en = m.groupdict(), m.end()
    if "u1" in g and not (g.get("u1") or g.get("s1") or g.get("u2") or g.get("s2")):
        ue, lg = next(((x.end(), l) for l, p in cfg.get("don_vi_sau") or [] for x in [p.match(t, en)] if x), (None, ""))
        # Vong 2: chu don vi MO DAU mot moc ngay/ky doc duoc ("sang 7-9 ngay hom qua", "chieu 1-3 ngay 15/10",
        # "7-9 sang thang nay") la phan chi ngay cua khung gio, khong phai "7-9 ngay": giu buoi nhu truoc B65-8f
        # (khung gan moc hoac hoi lai), khong de roi ve ca ngay/ky im lang.
        if ue is not None and not _don_vi_mo_dau_moc(t[en:en + 80].lstrip(), ue - en - (len(t[en:en + 80]) - len(t[en:en + 80].lstrip())), lg, cfg):
            # Vong 3: don vi that co BUOI ("sang 7-9 phut hom qua", "오후 7-9일 어제"): buoi bi bo, ma phan con lai van ra
            # mot moc ngay/ky -> ket qua la ca ngay/ky im lang bo buoi -> hoi lai ("!"). Khong buoi / khong moc nao
            # ("sang 7-9 ngay") giu nhu vong 2.
            lop, s2, en2 = _buoi_quanh(t, m.start(), en, cfg, phu)
            if lop is not None and _bo_buoi_con_moc(t, m, en):
                return "!", s2, en2
            return None, m.start(), en
    return _buoi_quanh(t, m.start(), en, cfg, phu)


def _buoi_quanh(t: str, s: int, en: int, cfg: dict, phu: bytearray) -> tuple:
    """Tu buoi sat sau / sat truoc cum khung -> (lop, s, en) voi span da noi them tu buoi; khong co -> (None, s, en).
    Truoc va sau khac buoi ("sang 7h-9h toi") -> lop "?" (hoi lai)."""
    lop, s2, en2 = None, s, en
    for _lang, pat in cfg.get("buoi_sau") or []:
        m = pat.match(t, en)
        if m and m.end() > en and not any(phu[en:m.end()]):
            lop, en2 = _lop_buoi(m.group("w")), m.end()
            break
    for _lang, pat in cfg.get("buoi_truoc") or []:
        m = pat.search(t, max(0, s - 40), s)
        if m and m.start() < s and not any(phu[m.start():s]):
            gd = m.groupdict()
            l2 = _lop_buoi(gd.get("w") or gd.get("w2"))
            lop = l2 if lop in (None, l2) else "?"
            s2 = m.start()
            break
    return lop, s2, en2


def _khung_gio(t: str, lead: int, cfg: dict, out: List[Dict[str, Any]], phu: bytearray,
               bat_dau: Dict[int, tuple]) -> List[Dict[str, Any]]:
    """Nhan cac cum khung gio TRUOC moi muc expressions (de "19" / "20" cua gio khong thanh ngay)."""
    ks = []
    tran = []                                     # khung doc duoc ma khong co am/pm/buoi nao
    for lang, pat in cfg.get("khung") or []:
        for m in pat.finditer(t):
            s, en = m.span()
            if en <= s or any(phu[s:en]):
                continue
            g = m.groupdict()
            # Ve cuoi ket thuc bang so tran (khong h/gio/pm/phut) ma theo sau la don vi do -> dai so do, bo qua
            if lang != "ko" and t[en - 1].isdigit() and not g.get("u2") and not g.get("m2") \
                    and _DON_VI_DO.match(t, en):
                # Vong 3: co buoi dinh khung ("sang 7-9 phut hom qua") + con moc -> khong bo buoi im lang: hoi lai.
                # Vong 4 (QUYET S1): ca don vi DO (kg/mm/do/%...) - "sang 2-5 kg hom qua" cung la buoi bi bo im lang -> hoi lai.
                lop0, s0, e0 = _buoi_quanh(t, s, en, cfg, phu)
                if lop0 is not None and not _SAU_MOC[0] and _co_moc_duoi(t[en:en + 120], False):
                    x = _phan_tu(t, s0, e0, lead, key="time_window", loai="hoi_lai")
                    out.append(x)
                    ks.append(x)
                    _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)
                continue
            lop, s2, en2 = _buoi_cua_khung(t, m, cfg, phu)
            r = _HOI_LAI if lop == "!" else _khung_tu_khop(lang, g, lop)
            if r is None:
                continue
            if lop is None and r is not _HOI_LAI and _g_tach_roi(m):
                r = _HOI_LAI
            s, en = s2, en2
            if r is _HOI_LAI:
                x = _phan_tu(t, s, en, lead, key="time_window", loai="hoi_lai")
            else:
                x = _phan_tu(t, s, en, lead, key="time_window", loai="moc", do_chi_tiet="ngay",
                             gio_tu="%02d:%02d" % r[0], gio_den="%02d:%02d" % r[1])
                if lop is None and not any(g.get(k) for k in ("ap1", "ap2", "b1", "b2")) and \
                        min(r[0][0], r[1][0]) <= 12:
                    tran.append(x)
            out.append(x)
            ks.append(x)
            _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)
    # Vong 3: "오전 7-9시간 어제" — khung ko 시 loai "시간" (thoi luong) nen khong khop o tren, buoi roi mat va chi con
    # "어제" -> ca ngay im lang. Co buoi sat truoc + con moc phia sau -> hoi lai.
    for m in _KO_THOI_LUONG.finditer(t):
        if _SAU_MOC[0] or any(phu[m.start():m.end()]):
            continue
        lop0, s0, e0 = _buoi_quanh(t, m.start(), m.end(), cfg, phu)
        if lop0 is not None and _co_moc_duoi(t[m.end():m.end() + 120], False):
            x = _phan_tu(t, s0, e0, lead, key="time_window", loai="hoi_lai")
            out.append(x)
            ks.append(x)
            _danh_dau(phu, x["span"][0] - lead, x["span"][1] - lead)
    # Vong sua 3: tu buoi nam NGOAI cum ("toi hom qua 7h-9h") ma khung chua co buoi -> khong chac 7h la sang hay
    # toi; doc 07:00 la so sai im lang -> hoi lai.
    if tran and any(not all(phu[m.start():m.end()]) for _lang, pat in cfg.get("buoi_le") or []
                    for m in pat.finditer(t) if m.end() > m.start()):
        for x in tran:
            x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
    for x in ks:
        bat_dau[x["span"][0] - lead] = ("time_window", x["loai"])
    return ks


def _gio_le(t: str, lead: int, cfg: dict, out: List[Dict[str, Any]], phu: bytearray, bat_dau: Dict[int, tuple],
            ks: List[Dict[str, Any]]) -> None:
    """>= 2 moc gio le NGOAI moi cum da doc ("tu 7h hom qua den 9h"): nguoi dung noi khung gio ma mau khong doc
    duoc. Bo gio di thi so la ca ngay -> sai ky lang le; moi moc gio le thanh mot cum hoi_lai. Mot moc le giu nhu cu
    (thuong la ten model/line "7h"). Chay SAU cac muc ngay de cum ngay xen giua ("hom qua") van doc duoc."""
    le = []
    for _lang, pat in cfg.get("khung_gio_le") or []:
        for m in pat.finditer(t):
            s, en = m.span()
            if en > s and not any(phu[s:en]):
                le.append((s, en))
                _danh_dau(phu, s, en)             # en/vi cung khop "9:10" -> danh dau ngay, khong dem hai lan
    if len(le) < 2:
        for s, en in le:
            phu[s:en] = bytes(en - s)             # tra lai cho trong: mot moc le khong phai cum
        return
    for s, en in le:
        x = _phan_tu(t, s, en, lead, key="time_window", loai="hoi_lai")
        out.append(x)
        ks.append(x)
        bat_dau[s] = ("time_window", "hoi_lai")


def _con_tu_ngay_chua_doc(t: str, lead: int, cfg: dict, out: List[Dict[str, Any]], phu: bytearray,
                         ks: List[Dict[str, Any]]) -> bool:
    """Con tu chi ngay/thu (bang time_window_tu_ngay) nam ngoai moi cum da doc khong."""
    la_khung = {id(x) for x in ks}
    vung = [(x["span"][0] - lead, x["span"][1] - lead) for x in out if id(x) not in la_khung]
    for _lang, pat in cfg.get("khung_tu_ngay") or []:
        for m in pat.finditer(t):
            s, en = m.span()
            if en <= s:
                continue
            if all(phu[s:en]) and any(a <= s and en <= b for a, b in vung):
                continue
            # vong sua 3: "7 - 9" / "7.00" nam TRONG chinh cum khung ("7 - 9 h", "7.00-9.00") la gio, khong phai ngay
            if any(x["span"][0] - lead <= s and en <= x["span"][1] - lead for x in ks):
                continue
            return True
    return False


def _gan_ngay_khung(ks: List[Dict[str, Any]], out: List[Dict[str, Any]], today: date, t: str = "", lead: int = 0,
                    cfg: Optional[dict] = None, phu: Optional[bytearray] = None) -> None:
    """Ngay cua khung gio: moc MOT ngay khac trong cau, khong co thi hom nay. Khong chac -> hoi lai."""
    if not ks:
        return
    la_khung = {id(x) for x in ks}               # so theo id: "x not in ks" so dict tung cai -> O(n^2) cau dai
    khac = [x for x in out if x["loai"] == "moc" and id(x) not in la_khung and x["key"] != "now"]

    def _hoi(x):
        x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})

    # Vong sua 2: cau con tu chi ngay chua doc ("7h-9h ngay mai", "7h-9h thu hai", "7h-9h 10/10") -> ngay cua
    # khung la ngay do chu khong phai hom nay; khong doc duoc thi hoi lai, khong bao gio ngam hieu hom nay.
    if len(ks) == 1 and cfg is not None and phu is not None and _con_tu_ngay_chua_doc(t, lead, cfg, out, phu, ks):
        for x in ks:
            if x["loai"] == "moc":
                _hoi(x)
        return
    if len(ks) > 1 or len(khac) > 1 or (khac and khac[0]["from"] != khac[0]["to"]):
        for x in ks:                              # >= 2 khung / moc nhieu ngay: gio ap cho ngay nao?
            if x["loai"] == "moc":
                _hoi(x)
        return
    x = ks[0]
    if x["loai"] != "moc":
        return
    if khac and khac[0]["key"] in ("tomorrow", "day_after_tomorrow"):
        # B65-8b: "7h-9h ngay mai" truoc la hoi lai (ngay mai chua doc duoc); nay ngay mai la ky doc duoc nhung khung gio
        # cua ngay CHUA TOI chua co luat (khong co so de dua) -> van hoi lai nhu cu, khong doi thanh khung tuong lai.
        _hoi(x)
        x["tuong_lai"] = True                     # B76: lop goi noi "khung ngay mai chua toi", khong "thieu khung"
        return
    if x["gio_den"] <= x["gio_tu"]:
        _hoi(x)                                   # qua nua dem ("22h-2h"): chua co luat ngay nao -> hoi lai
        # B76: lop goi noi dung ly do, khong "thieu khung": chieu/toi -> sang = vat nua dem ("22h-2h"); con lai
        # ("20:04 -> 19:04", "9h-7h") la gio DAO (nguoi go nguoc), khong doan la qua dem.
        if x["gio_tu"] >= "12:00" and x["gio_den"] < "12:00":
            x["qua_nua_dem"] = True
        else:
            x["dao"] = True
        return
    ngay = date.fromisoformat(khac[0]["from"]) if khac else today
    bay_gio = gio_vn.bay_gio()
    if ngay == bay_gio.date() and x["gio_tu"] > "%02d:%02d" % (bay_gio.hour, bay_gio.minute):
        _hoi(x)                                   # gio dau chua toi: chua co so lieu, khong tra 0 gia
        x["chua_toi"] = True                      # B74: lop goi hoi lai NGAY (khung hom nay chua toi), khong "thieu khung"
        return
    x["from"] = x["to"] = ngay.isoformat()


def _danh_dau_tuong_lai(d: Optional[Dict[str, Any]], today: date) -> None:
    # B65-8 L2: ky HOAN TOAN o tuong lai (from > hom nay) -> co tuong_lai (chi dat khi True, cac lop cu khong doi).
    # Lop goi (app.py) dung co nay de noi "ky chua toi" thay vi di lay so roi ra 0 gia.
    if d and d.get("from") and str(d["from"])[:10] > today.isoformat():
        d["tuong_lai"] = True


# Ky tuong lai TUONG DOI moi them o B65-8 (truoc do find khong doc, nen ra ky khac trong cau).
_TUONG_LAI_TUONG_DOI = frozenset({"next_year"})


def _nhuong_ky_da_qua(kq: Dict[str, Any], hs: List[Dict[str, Any]], t: str, cfg: dict,
                      today: date) -> Dict[str, Any]:
    """B65-8 L2 vong sua 2: cau tron ky tuong lai tuong doi + ky da qua/dang chay ("nam sau va nam nay") -> find giu
    moc nhu truoc L1 (khi "nam sau" chua doc duoc, find ra "nam nay"). Lop goi chi bao "ky chua toi" khi MOI cum deu
    o tuong lai. Ky tuyet doi ("nam 2027 voi nam 2026") giu nguyen nhu cu. Moc thay lay tu hieu_thoi_gian (bat bien)."""
    if kq["key"] not in _TUONG_LAI_TUONG_DOI or str(kq["from"]) <= today.isoformat():
        return kq
    x = next((x for x in hs if x["loai"] == "moc" and x["key"] != "now" and x.get("from")
              and str(x["from"]) <= today.isoformat()), None)
    if x is None:
        return kq
    a, b = x["span"]
    lang = kq["lang"]
    for e in cfg["entries"]:                      # ngon ngu = mau khop dung cum do
        for lg, pat in e["patterns"]:
            m = pat.match(t, a)
            if m is not None and m.end() == b:
                lang = lg
                break
        else:
            continue
        break
    return {"from": x["from"], "to": x["to"], "key": x["key"], "lang": lang, "text": x["text"]}


def find(text: str, today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Moc thoi gian DAU TIEN (theo thu tu uu tien trong YAML), hoac None.

    Tra ve {"from", "to", "key", "lang", "text"}; them "tuong_lai": True khi ca ky sau hom nay (B65-8 L2), them
    "gio_tu"/"gio_den" khi la khung gio (key time_window).

    E884: an input longer than MAX_TIME_SCAN_CHARS is never read at all
    (no truncation: reading only the head could return an anchor from the
    middle of the sentence = a wrong period). None makes the caller ask
    back for the period (rule 6). Only the length is logged, never the
    question text.
    """
    if len(str(text or "")) > MAX_TIME_SCAN_CHARS:
        logger.debug("[ThoiGian] find: input too long, no anchor read: %s",
                     safe_log_text(text))
        return None
    today = today or today_vn()
    r = _find(text, today)
    if r is not None:
        _danh_dau_tuong_lai(r, today)
        return r
    try:
        from app.planner import thoi_gian_ghep as _tgb

        if not _tgb.bat():
            return None  # co tat: y het hanh vi cu (khong thu moc ghep)
    except Exception:
        return None
    # P4-GHEP: moc ghep chi them khi bo doc cu khong ra moc nao (giu nguyen moi hanh vi cu
    # khi da co moc). Neu co cum hoi_lai thi van None theo luat B64-5 v3.
    try:
        hs = hieu_thoi_gian(text, today)
    except Exception:
        hs = []
    if any(x.get("loai") == "hoi_lai" for x in hs):
        return None
    g = next((x for x in hs if x.get("ghep") and x.get("loai") == "moc"), None)
    if g is None:
        return None
    return {"from": g["from"], "to": g["to"], "key": g["key"], "lang": g.get("lang"),
            "text": g["text"], "gio_tu": g.get("gio_tu"), "gio_den": g.get("gio_den"),
            "ghep": True, "neo_dau": g.get("neo_dau"), "moc_cuoi": g.get("moc_cuoi")}


def la_moc_thoi_gian_tron(tu: str, today: Optional[date] = None) -> bool:
    """BAI59-dong: CA token (khong phai chuoi con) la mot moc thoi gian?

    Dung find() nhung chi nhan khi doan khop == ca token (cum 2 token ghep "nam nay + nhan luc" khong phai moc), cong them cac tu moc
    ontology.khung.moc_thoi_gian_them (chua co khoang ngay). Tang thoi gian la noi duy nhat tra loi cau nay.
    """
    t = str(tu or "").strip()
    if not t:
        return False
    from app.planner.hieu_cau import moc_thoi_gian_them
    if t in moc_thoi_gian_them():
        return True
    try:
        r = find(t, today)
    except Exception:
        return False
    return bool(r) and str(r.get("text") or "").strip() == t


# KHOAN-KOEN-SERIAL-GIO-V4-V1 item 1: day-part phrases V3 added to the today
# entry ('this morning/afternoon/evening', '오늘 오전/오후/아침/저녁'). Alone they
# read as today; with an hour range they must not swallow the range into a
# whole day (base behaviour: no period, ask back).
def _day_part_today():
    """Day-part phrases that read as today, from time_expressions.yaml.

    The Korean phrases live in the config (key day_part_today, ratchet-exempt
    data); this module holds no Korean literal for them. _load() refreshes
    the set when the config file changes; a missing key keeps the English
    phrases only.
    """
    return _load().get("day_part_today") or frozenset({"this morning", "this afternoon", "this evening"})


def _has_bare_time_window(t: str, cfg: dict) -> bool:
    """True when a shared time_window pattern matches anywhere in the text.

    The patterns alone do not decide the window (_khung_tu_khop still rejects
    bare en hours without am/pm or minutes); this only reports that an hour
    range shape is present, so a day-part today match must not swallow it."""
    return any(pat.search(t) for _lang, pat in cfg.get("khung") or [])


# KHOAN-KOEN-SERIAL-GIO-V5-V1 item 1: an anchor / bound word next to a V3
# day-part phrase ('since/from/until/before/after this morning', ko
# '오늘 오전부터/까지' and the like) means the phrase is only one bound of
# the question's time anchor, not the whole anchor: 'since this morning'
# runs from the morning until now, so reading it as the whole day would
# silently include the night hours 00-06. Only a day-part that IS the
# whole time anchor reads as today.
_ANCHOR_BEFORE_DAY_PART = re.compile(
    r"\b(?:since|from|until|till|before|after)\b(?:\s+[a-z]+)?\s*$", re.IGNORECASE)
_ANCHOR_AFTER_DAY_PART = re.compile(
    r"^\s*(?:until|till|before|after)\b|^\s*(?:\uBD80\uD130|\uAE4C\uC9C0|\uC804\uC5D0|\uC774\uD6C4|\uD6C4\uC5D0|\uC804\b|\uD6C4\b)", re.IGNORECASE)


def _has_day_part_anchor(t: str, m) -> bool:
    """True when a V3 day-part match is bound by an anchor word: one right
    before it (en 'since/from/... this morning', one filler word allowed,
    e.g. 'since early this morning') or right after it (en 'this morning
    until now', ko 'oneul achim-buteo/kkaji' (today morning, from/until))."""
    return bool(_ANCHOR_BEFORE_DAY_PART.search(t[:m.start()])
                or _ANCHOR_AFTER_DAY_PART.match(t[m.end():]))


def _find(text: str, today: date) -> Optional[Dict[str, Any]]:
    t = str(text or "").strip()
    if not t:
        return None
    today = today or today_vn()
    cfg = _load()
    guard = cfg.get("guard") or {}
    hs_cache: List[List[Dict[str, Any]]] = []
    bo_qua = False
    blocked: List[tuple] = []  # spans of V3 day-part matches the V4/V5 guard skipped
    kk = _mau_khong_khop(t)

    def _hs() -> List[Dict[str, Any]]:
        if not hs_cache:
            hs_cache.append(hieu_thoi_gian(t, today))
        return hs_cache[0]

    # B65-8 L2: cau co khung gio -> doc tu hieu_thoi_gian (khung da gan ngay + kiem gio); cac muc ngay ben duoi
    # khong biet khung, tim rieng se ra "19" la ngay hoac bo mat gio.
    # B65-8e: kem buoi sat cum nhu _khung_gio, khong thi "sang 7-9" (hai ve tran) bi bo qua o day va roi ve ca ngay.
    trong = bytearray(len(t))
    lang_k = next((lang for lang, pat in cfg.get("khung") or [] for m in pat.finditer(t)
                   if _khung_tu_khop(lang, m.groupdict(), _buoi_cua_khung(t, m, cfg, trong)[0])
                   is not None), None)
    if lang_k:
        hs = _hs()
        k = next((x for x in hs if x["key"] == "time_window"), None)
        if k is not None:
            if any(x["loai"] == "hoi_lai" for x in hs):
                return None
            return {"from": k["from"], "to": k["to"], "key": "time_window", "lang": lang_k, "text": k["text"],
                    "gio_tu": k["gio_tu"], "gio_den": k["gio_den"]}
    co_dau = bool(_CO_DAU_VIET.search(t))

    for e in cfg["entries"]:
        if _la_muc_yeu(e):
            continue                              # muc yeu khong bao gio la moc; khong co moc nao thi van None
        for lang, pat in e["patterns"]:
            if pat in kk:
                continue
            if (e.get("params") or {}).get("can_dau"):
                # "nay" dau tien co the la "tu nay" (bo) -> xet tung khop, lay khop dau tien hop le
                if not co_dau:
                    continue
                m = next((x for x in pat.finditer(t) if not _bo_khop(e, t, x, co_dau)), None)
                if m is None:
                    continue
            else:
                m = pat.search(t)
            if not m:
                kk.add(pat)
                continue
            if any(a < m.end() and m.start() < b for a, b in blocked):
                continue                  # inside a day-part span the V4/V5 guard skipped
            if e["rule"] == "month" and _la_mot_dau_khoang(guard, t, m):
                return None                       # cau dang khoang ma khong doc duoc -> hoi lai
            r = _tinh(e, m, today)
            if r is _HOI_LAI:
                # B65-8: cum hoi lai co the bi hieu_thoi_gian bo sau khi xet ca cau ("ma Q1-Q2" kem ngay ro) -> khi
                # do khong con gi chua ro, tim tiep moc that. Con cum hoi lai nao thi van None nhu cu.
                # ("ma Q1-Q2" nhung muc khoang quy mo ho cung khop "Q1-Q2" truoc muc ngay).
                # Chi xay ra khi cau co ma (muc params ma) VA co ngay/thang ro (_bo_ma_quy) -> loc re truoc, khong
                # chay them mot luot hieu_thoi_gian cho moi cau hoi lai (chuoi dai "Q3-Q3-..." x2 thoi gian).
                if _CO_THE_BO_MA.search(t) and _co_muc_ma(cfg, t) and not any(x["loai"] == "hoi_lai" for x in _hs()):
                    bo_qua = True
                    break
                return None
            if r:
                # B64-5 v3: cau co BAT KY cum hoi_lai nao thi ca ky la chua ro. Tra moc con lai ("sau ngay
                # 5/9 truoc ngay 20/9" -> 06/09..hom nay) la nuot phan nguoi dung da gioi han -> sai so lang
                # le. Chi xet khi da co moc: cau khong moc (da so) khoi ton them mot luot hieu_thoi_gian.
                hs = _hs()
                if any(x["loai"] == "hoi_lai" for x in hs):
                    return None
                if e["key"] == "today" and " ".join(m.group(0).split()).lower() in _day_part_today() \
                        and (_has_bare_time_window(t, cfg) or _has_day_part_anchor(t, m)):
                    # V4 item 1: 'between 7 and 9 this evening' — the day-part
                    # phrase alone would read as the whole day and hide the
                    # hour range the shared layer cannot combine yet. Skip this
                    # match (base behaviour: no period, ask back) and keep
                    # searching later entries. A window the shared layer already
                    # combined returns through the khung path above.
                    # V5 item 1: same skip when an anchor word bounds the
                    # phrase ('since this morning', ko '오늘 아침부터'): the
                    # phrase is only one bound of the anchor, not the whole
                    # anchor, so the whole day would silently include the
                    # night hours 00-06 before the morning. Block the span
                    # too: the same entry's short ko pattern ('오늘') would
                    # otherwise match inside it and return today anyway.
                    # Unlike the V4 window case, an anchor-bound day-part
                    # returns None outright: the anchor's other bound
                    # ('now', ko '지금') matches a later 'now' entry for
                    # the same whole day, so skipping alone would still
                    # return a whole-day period for the same question.
                    blocked.append(m.span())
                    if _has_day_part_anchor(t, m):
                        return None
                    continue
                if bo_qua and not any(x["loai"] == "moc" and x["span"][0] <= m.start() and m.end() <= x["span"][1]
                                      for x in hs):
                    break                         # "Q1" trong ma "Q1-Q2" da bi bo: khong phai moc, tim tiep
                # B65-8 (H34): moc nay chi la mot dau cua ky lien da gop ("Q3 va Q4 nam 2026": muc quy le khop
                # "Q4 nam 2026") -> tra ca khoang gop, khong mot quy.
                gop = next((x for x in hs if x.get("nhom") == "lien"
                            and x["span"][0] <= m.start() and m.end() <= x["span"][1]), None)
                # B65-8 L1: "nam nay" / "quy 3" vua khop da duoc _ky_nam_tuong_doi gop thanh "quy 3 nam nay" ->
                # tra cum gop (Q3/2026), khong phai ca nam / quy 3 nam doan.
                if gop is None and (e["key"] in _NAM_TUONG_DOI or e["key"] in _DOI_NAM_DUOC) and not any(
                        x["key"] == e["key"] and x["text"] == m.group(0).strip() for x in hs):
                    gop = next((x for x in hs if x["loai"] == "moc"
                                and x["span"][0] <= m.start() and m.end() <= x["span"][1]), None)
                if gop is not None:
                    kq = {"from": gop["from"], "to": gop["to"], "key": gop["key"], "lang": lang, "text": gop["text"]}
                    return _nhuong_ky_da_qua(kq, hs, t, cfg, today)
                # B64-5 v7 (luat A): moc nam da nhuong cho moc cu the dinh sau ("cua 2026 quy 3") ->
                # khong con trong danh sach; tim tiep o cac muc sau de ra dung moc cu the do.
                if e["rule"] == "year" and not any(
                        x["loai"] == "moc" and x["key"] == e["key"] and x["text"] == m.group(0).strip()
                        for x in hs):
                    continue
                kq = {"from": r[0].isoformat(), "to": r[1].isoformat(),
                      "key": e["key"], "lang": lang, "text": m.group(0).strip()}
                return _nhuong_ky_da_qua(kq, hs, t, cfg, today)
    return None


def mentions_time(text: str) -> bool:
    """Cau co nhac toi thoi gian khong (ke ca cach noi chua co trong YAML)."""
    t = str(text or "")
    return any(p.search(t) for p in _load()["hints"])


def safe_log_text(text: Any) -> str:
    """Safe log form of a raw user question: length plus short hash, no content.

    Two log lines for the same question share the hash, so occurrences can
    still be correlated, but no character of the question ever reaches a log.
    """
    raw = str(text or "")
    digest = hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:8]
    return "len=%d sha256=%s" % (len(raw), digest)


def log_if_unmatched(text: str) -> None:
    """Co dau hieu noi ve thoi gian ma khong khop muc nao -> ghi lai de bo sung YAML."""
    if find(text) is None and mentions_time(text):
        logger.info("[ThoiGian] cach noi chua co trong time_expressions.yaml: %s", safe_log_text(text))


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
_RULE_THEO_HOM_NAY = frozenset({"to_date", "last_n", "since_month", "fixed", "weekday", "after_day", "latest_day_with_data"})


def ky_theo_hom_nay(key: Optional[str]) -> bool:
    """Key (trong time_expressions.yaml) co luat tinh ky theo hom nay khong. Key la -> False."""
    if not key:
        return False
    if key == "time_window":
        # B65-8 L2: khung gio (muc time_window rieng, khong trong expressions) mac dinh la gio cua HOM NAY; LLM viet
        # lai tung bo "tu luc 19h04 den 20h04" va them "thang 1/2026" -> app.py phai tra nguyen van khung gio.
        return True
    return any(e["key"] == key and e["rule"] in _RULE_THEO_HOM_NAY for e in _load()["entries"])


# ------------------------------------------------------------------ moi cum trong cau (B64-0)
# find() chi tra cum DAU TIEN va khong noi vi tri; cac lop khac (app.py,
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


# B65-8g (QUYET S1): cau co BUOI ma ket qua cuoi la moc CA NGAY/KY thi buoi da bi bo im lang -> hoi lai. Sun chua co
# so theo buoi va khong tu anh xa buoi -> ca/khung gio. Dat o MOT cho (cuoi hieu_thoi_gian) thay vi va tung dang cau:
# dai so thap phan ("sang 0.5-1.5 kg hom qua"), buoi dung rieng/sau moc ("sang hom qua", "hom qua buoi sang"),
# khong dau ("toi 7-9 hom qua"). Buoi da nam trong mot cum (khung gio, gio le...) thi phu[] da danh dau -> bo qua.
# Luat chon tu KHONG DAU: "sang"/"toi"/"dem" co nhieu nghia ("chuyen sang", "toi muon", "toi uu", "sang tuan sau")
# nen chi la buoi khi (a) dung sat MOT SO (gio) hoac (b) ngay sau la moc hom nay/hom qua/bua/nay ("sang hom qua").
# "chieu"/"trua" khong dau chi bi loai khi la chieu dai/rong/cao...; "ca sang/ca toi" la ten ca, khong phai buoi.
_BUOI_RO_VI = re.compile(
    r"(?<![^\W\d_])(?:bu[oổ]i\s*)?(?P<w>s[aá]ng(?!\s*(?:t[aạ]o|ki[eế]n|su[oố]t|s[uủ]a|t[oỏ]|l[aậ]p|ch[eế]|t[aá]c)(?![^\W\d_]))|tr[uư]a|chi[eề]u|t[oố]i|[dđ][eê]m|khuya)(?![^\W\d_])"
    r"(?!\s*(?:[dđ]a|thi[eể]u|[uư]u)(?![^\W\d_]))"
    r"(?!\s*(?:d[aà]i|r[oộ]ng|cao|s[aâ]u|ngang|d[oọ]c|d[aà]y|k[ií]ch)(?![^\W\d_]))", re.IGNORECASE)
_BUOI_RO_EN = re.compile(r"(?<![a-z])(?:morning|afternoon|evening|night)(?![a-z])", re.IGNORECASE)
_BUOI_RO_KO = re.compile(r"오전|오후|아침|저녁|새벽|밤")
_KHONG_DAU_MO_HO = {"sang", "toi", "dem"}         # khong dau + nhieu nghia: can them dieu kien dung sat so / moc
_MOC_NGAY_SAU_BUOI = re.compile(r"\s*(?:h[oô]m|hom|b[uữ]a|nay)(?![^\W\d_])", re.IGNORECASE)


# Khong dau + so dung sau ("dem 5 loi", "sang 2 may") la DEM so luong, khong phai buoi. Chi tinh la GIO khi: co h/g/gio/":",
# hoac so 1-12 ma ngay sau la het cau / "den|-|toi" / moc ngay. Khong chac -> khong coi la buoi (giu duong cu).
_SO_GIO_RO = re.compile(r"\s*\d{1,2}(?:[.,]\d+)?\s*(?:h|g|gi[oờ]|:\d)", re.IGNORECASE)
_SO_GIO_TRAN = re.compile(
    r"\s*(?:[1-9]|1[0-2])(?:[.,]\d+)?(?!\d)\s*(?:$|[-–—~,.?!;]|(?:[dđ][eếê]n|t[oớ]i)(?![^\W\d_])|h[oô]m|b[uữ]a|nay(?![^\W\d_]))",
    re.IGNORECASE)


def _so_la_gio(t: str, e: int) -> bool:
    return bool(_SO_GIO_RO.match(t, e) or _SO_GIO_TRAN.match(t, e))


_NGAY_MAI_KIA = re.compile(r"[\s​-‍⁠﻿]*ng[aà]y[\s​-‍⁠﻿]*(?:mai|kia|m[ố]t)(?![^\W\d_])", re.I)


def _so_roi_don_vi(t: str, e: int, cfg: dict) -> bool:
    """Sau tu buoi (vi tri e) la dai so roi den don vi lich/thoi luong/do ("7-9 ngay", "2-5 kg")?"""
    m = re.match(r"\s*[\d.,:h\-–~—\s]{1,24}", t[e:e + 40])
    if not m:
        return False
    k = e + m.end()
    if _NGAY_MAI_KIA.match(t, k):
        # B65-8b: "sang 7-9 ngay mai" — "ngay mai/kia/mot" nay la ky doc duoc (khong con la hoi lai yeu); "ngay" o day
        # mo dau moc, khong phai don vi dem ("7-9 ngay"). Coi la don vi that thi buoi bi bo im lang -> ra ca ngay mai.
        return False
    return bool(_DON_VI_DO.match(t, k) or any(p.match(t, k) for _l, p in cfg.get("don_vi_sau") or []))


def _buoi_bi_bo(t: str, lead: int, out: List[Dict[str, Any]], phu: bytearray, cfg: dict) -> None:
    """Cau co buoi nam ngoai moi cum + con it nhat mot moc ngay/ky that -> them hoi_lai (key time_window)."""
    if _SAU_MOC[0] or not any(x["loai"] == "moc" and x["key"] != "time_window" for x in out):
        return
    if any(x["loai"] == "hoi_lai" for x in out):
        return                                    # da hoi lai roi, khong them cum thua
    for rx in (_BUOI_RO_VI, _BUOI_RO_EN, _BUOI_RO_KO):
        for m in rx.finditer(t):
            s, e = m.span()
            if any(phu[s:e]):
                continue
            if rx is _BUOI_RO_EN and re.search(r"(?<![a-z])last\s*$", t[max(0, s - 8):s], re.IGNORECASE):
                continue                          # "last night": cum co nghia rieng (hoi ky o luot 1), khong phai buoi roi
            if rx is _BUOI_RO_VI:
                w = m.group("w")
                if re.search(r"(?<![^\W\d_])ca\s*$", t[max(0, s - 6):s], re.IGNORECASE):
                    continue                      # "ca sang", "ca toi": ten ca lam viec
                if w.lower() in _KHONG_DAU_MO_HO:
                    if any(x["key"] == "time_window" for x in out) or re.search(
                            r"(?<![^\W\d_])(?:cho|giup|gui|bao|voi|cua|ve|de)\s*$", t[max(0, s - 8):s], re.IGNORECASE):
                        continue                  # da co khung gio ("cho toi 7h-9h hom qua"), hoac "toi" = toi/minh
                    sat_so = _so_la_gio(t, e) or re.search(r"\d\s*$", t[max(0, s - 4):s])
                    sau_moc = w.lower() == "sang" and re.search(r"h[oô]m\s*(?:qua|nay|kia)\s*$", t[max(0, s - 12):s],
                                                              re.IGNORECASE)   # "7-9 hom qua sang"
                    # B65-8b: "7-9 ngay mai sang/toi" — ngay mai/kia la ky doc duoc nen buoi sau no cung bi bo im lang
                    sau_moc = sau_moc or re.search(r"ng[aà]y\s*(?:mai|kia)\s*$", t[max(0, s - 12):s], re.IGNORECASE)
                    if not (sat_so or sau_moc or _MOC_NGAY_SAU_BUOI.match(t, e)):
                        continue
                    if not _MOC_NGAY_SAU_BUOI.match(t, e) and _so_roi_don_vi(t, e, cfg):
                        continue                  # "sang 7-9 ngay hom qua": khong dau + don vi that -> khong doan buoi
            if any(x["loai"] == "moc" and x["key"] == "today" and (0 <= x["span"][0] - lead - e <= 1
                                                                  or 0 <= s - (x["span"][1] - lead) <= 1)
                   for x in out):
                continue                          # "sang nay", "오늘 아침": thoi quen hang ngay, giu hanh vi cu (ngay nay)
            x = _phan_tu(t, s, e, lead, key="time_window", loai="hoi_lai")
            out.append(x)
            return


def hieu_thoi_gian(cau: str, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """MOI cum thoi gian trong cau, xep theo vi tri.

    Moi phan tu: {span, text, from, to, key, loai, do_chi_tiet}
      loai = "moc"       : mot ky co ngay (from/to ISO), do_chi_tiet ngay|tuan|thang|quy|nam|khoang
             "hoi_lai"   : co noi thoi gian ma khong doc chac (T9-T7, "theo tuan ngoai") -> from/to None
             "chia_nhom" : xin chia theo don vi ("theo tuan"), key = day..year, do_chi_tiet = don vi
    Bat bien voi find(): find() khac None -> trong ket qua co moc cung from/to/key/text.
    B64-5 v3: co phan tu hoi_lai -> find() None (ca ky chua ro, khong tra moc con lai).
    B65-8 (H34) them truong "nhom" (chi co o cac phan tu duoi):
      nhom = "lien": moc gop tu nhieu ky lien nhau ("Q3 va Q4 nam 2026" -> 01/07..31/12), key month_span.
      nhom = "roi" : mot trong cac ky KHONG lien ("Q1 va Q3"): loai = "hoi_lai" nhung VAN co from/to/do_chi_tiet
                     cua rieng ky do. Tam hoi lai (find() None, lop goi da biet hoi lai) cho toi khi lop chon cong
                     cu biet lay rieng tung ky (B65-8 L4); de "moc" thi lop goi thay find() None se ke thua ky cu.
    E915: an input longer than MAX_TIME_SCAN_CHARS is never read at all
    (no truncation: reading only the head could return an anchor from the
    middle of the sentence = a wrong period), exactly like find()
    (time_expressions.py:1215, same constant). The empty list makes the
    caller ask back for the period, as with find() returning None.
    Only the length is logged, never the question text.
    """
    raw = str(cau or "")
    if len(raw) > MAX_TIME_SCAN_CHARS:
        logger.debug("[ThoiGian] hieu_thoi_gian: input too long, no anchor read: %s",
                     safe_log_text(raw))
        return []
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
    kk = _mau_khong_khop(t)
    co_dau = bool(_CO_DAU_VIET.search(t))
    ks = _khung_gio(t, lead, cfg, out, phu, bat_dau)
    # Uu tien theo thu tu YAML (giong find), tham lam: cum da nhan thi muc sau khong chong len.
    for e in cfg["entries"]:
        if _la_muc_yeu(e):
            continue                          # muc yeu xet CUOI (_them_cum_yeu)
        for lang, pat in e["patterns"]:
            if pat in kk:
                continue
            khop = False
            for m in pat.finditer(t):
                khop = True
                s, en = m.span()
                if en <= s or any(phu[s:en]) or _bo_khop(e, t, m, co_dau):
                    continue
                if e["key"] == "today" and " ".join(m.group(0).split()).lower() in _day_part_today() \
                        and (_has_bare_time_window(t, cfg) or _has_day_part_anchor(t, m)):
                    # V5 item 1 (GS E326): a day-part phrase bound by an anchor
                    # word ("since this morning", "\uC624\uB298 \uC544\uCE68\uBD80\uD130 ...") is not a
                    # today marker; it must ask back. Mark the span so a shorter
                    # pattern of the same entry cannot claim inside it, then skip.
                    # E875B: when the phrase is blocked only by a bare hour window
                    # (not by an anchor word), emit one ask-back element so the
                    # day-part is not lost silently; anchor-bound phrases keep
                    # the V5 behaviour above with no element emitted here.
                    if not _has_day_part_anchor(t, m):
                        x = _phan_tu(t, s, en, lead, key="today", loai="hoi_lai")
                        out.append(x)
                        bat_dau[x["span"][0] - lead] = (e["key"], x["loai"])
                    _danh_dau(phu, s, en)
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
            if not khop:
                kk.add(pat)
    _bo_ma_quy(cfg, out)
    _moc_cut(t, lead, out, phu, bat_dau)
    _nam_co_duoi(t, lead, out, bat_dau)
    # cum chia nhom ("theo ngày") chua tach o buoc nay: chay thu tren BAN CHEP phu / bat_dau (khong chiem cho)
    _since_month_duoi(t, lead, out, bat_dau,
                      lambda: _chia_nhom(t, lead, cfg.get("groups") or {}, bytearray(phu), dict(bat_dau)))
    _tach_liet_ke(t, lead, out, bat_dau)
    _gop_ky_rieng(t, lead, out, phu, bat_dau)
    _nam_liet_ke(t, lead, out, phu, bat_dau)
    _ky_nam_tuong_doi(t, lead, out, phu, bat_dau)
    out.extend(_chia_nhom(t, lead, cfg.get("groups") or {}, phu, bat_dau))
    _after_day_con_can(t, lead, out)
    _gio_le(t, lead, cfg, out, phu, bat_dau, ks)
    _gan_ngay_khung(ks, out, today, t, lead, cfg, phu)
    # P4-GHEP: danh dau vung cum ghep truoc khi _buoi_bi_bo xet, de 'sang' trong cum
    # khong bi them thanh hoi_lai time_window (nguyen nhan B94 chan). Chi them moc ghep
    # khi chua co moc co ngay nao: moc cu da du ky cho lop ngay, them moc nua chi gay
    # trung lap. Gio trong from/to chi de cong _co_khung_gio (app.py) nhan ra khung
    # co gio; lop ngay cat [:10], gio that cua dau_ca do dem_serial_service giai qua lich.
    _ghep = None
    try:
        from app.planner import thoi_gian_ghep as _tg

        _ghep = _tg.parse(t, today) if _tg.bat() else None
    except Exception:
        _ghep = None
    if _ghep is not None:
        _danh_dau(phu, _ghep["span"][0], _ghep["span"][1])
    _them_cum_yeu(t, lead, cfg, out, phu)
    _buoi_bi_bo(t, lead, out, phu, cfg)
    for x in out:
        if x["loai"] == "moc":
            _danh_dau_tuong_lai(x, today)
    if _ghep is not None and not any(x["loai"] == "moc" and x.get("from") and x.get("to") for x in out):
        try:
            from app.planner import thoi_gian_ghep as _tg2

            _gio_tu = _ghep["gio_dau"] or _tg2.gio_mac_dinh()
        except Exception:
            _gio_tu = ""
        _gio_den = _ghep["gio_cuoi"] or gio_vn.bay_gio().strftime("%H:%M")
        _ngay = _ghep["ngay"].isoformat()
        _s, _e = _ghep["span"]
        out.append(_phan_tu(t, _s, _e, lead, key="ghep", loai="moc", lang=_ghep["lang"],
                            **{"from": "%sT%s" % (_ngay, _gio_tu),
                               "to": "%sT%s" % (_ngay, _gio_den),
                               "do_chi_tiet": "ngay", "ghep": True,
                               "neo_dau": _ghep["neo_dau"], "moc_cuoi": _ghep["moc_cuoi"],
                               "gio_dau": _ghep["gio_dau"], "gio_cuoi": _ghep["gio_cuoi"],
                               "gio_tu": _gio_tu, "gio_den": _gio_den}))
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
# B65-8: moi dau gach Unicode (nhu macro GACH cua YAML), khong chi - – — ~
_CAN_SAU_NGAY = re.compile(
    _NOI_NGAY + r"(?:->|[\-‐-―−~～〜]|→)" + _NOI_NGAY + r"(?:ng[aà]y\s*)?\d", re.I)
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
        # B65-8 L1 vong 2: nam TUONG DOI sau mot thang da doc duoc ("thang 3 nam truoc nua", "thang 1 nam sau") khong
        # phai bi cat: _ky_nam_tuong_doi ghep thanh thang cua nam do. Cho truoc con trong ("thang 13 nam sau": thang
        # sai khong thanh cum) thi van hoi lai nhu cu.
        if (not m_sau and x["key"] in _NAM_TUONG_DOI
                and any(phu[s - (len(t[max(0, s - 40):s]) - m_truoc.start()):s])):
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


# B79 v4 (MUSE-C26): sau cum "tu dau thang N" / "N월 초부터" / "since (early) <Month>" chi giu ky 01/N..hom nay khi PHAN SAU
# la DUOI VO HAI theo DANH SACH TRANG (khong liet ke duoi cam — ba lan truoc liet ke/nhan chung chung deu lot lop moi):
#   1. het cau / dau cau;  2. cum "toi nay / den gio / hien tai / tro lai day / vua roi / 지금(까지) / 현재(까지) / to date /
#   so far" (CO Y khong co "until now / till today / up to now": chu SP quyet hoi lai);  3. toan tu dem / hoi / noi / ten chi so /
#   ten nha may, va MA THUC THE chi hop le NGAY SAU danh tu thuc the ("line 2", "line A3", "model G5592-RA0-CW").
# Moi thu con lai (gio, 7d, FY25, H1, Q3, thu, ca + gio, ngay le, den/toi khac, tru/except, so tran, chu HOA la, ma dung mot
# minh) -> HOI LAI. Chu HOA khong co nhanh rieng: chi ten trong _DUOI_DEM (TMS, DJVN, OEE...) moi qua.
_GAN_SINCE = 200
_TOI_NAY_DUOI = re.compile(
    r"\s*(?:[,;:]\s*)?(?:(?:(?:cho\s+)?(?:t[oớ]i|[dđ][eế]n)\s+)(?:nay|gi[oờ]|b[aâ]y\s*gi[oờ]|hi[eệ]n\s*t[aạ]i|h[oô]m\s*nay)"
    r"|tr[oở]\s*l[aạ]i\s*[dđ][aâ]y|hi[eệ]n\s*t[aạ]i|b[aâ]y\s*gi[oờ]|v[uừ]a\s*r[oồ]i"
    r"|(?:지금|현재)\s*까지|지금|현재"
    r"|to\s+date|so\s+far)"
    r"(?![^\W\d_])", re.IGNORECASE)
_KO_HET_NAY = re.compile(r"(?:지금|현재)\s*$")
_TU_DUOI = re.compile(r"[^\W_]+(?:[-./][^\W_]+)*")
_DUOI_DEM = frozenset((
    # vi: tu dem / hoi / noi
    "nhé", "nhe", "nha", "ạ", "à", "ơi", "vậy", "vay", "thế", "đi", "nhỉ", "nhi", "hả", "là", "la", "bao", "nhiêu",
    "nhieu", "nào", "nao", "ra", "sao", "gì", "gi", "được", "duoc", "rồi", "roi", "không", "khong", "chưa", "chua", "của",
    "cua", "cho", "ở", "o", "tại", "tai", "theo", "và", "va", "với", "voi", "em", "anh", "chị", "mình", "minh",
    "tôi", "toi", "xem", "giúp", "giup", "xin", "tổng", "tong", "toàn", "bộ", "các", "cac", "những", "nhung",
    # vi: thuc the / chi so
    "line", "máy", "may", "model", "mã", "ma", "sản", "san", "lượng", "luong", "lỗi", "loi", "oee", "tồn", "ton", "kho",
    "ca", "tổ", "xưởng", "xuong", "nhà", "nha", "công", "cong", "đoạn", "doan", "hàng", "hang", "kế", "ke", "hoạch",
    "hoach", "tỷ", "ty", "tỉ", "lệ", "le", "đạt", "dat", "po", "lot", "nhập", "nhap", "xuất", "xuat", "vật", "vat", "tư",
    "phẩm", "pham", "số", "so", "liệu", "lieu", "dữ", "du", "báo", "cáo", "cao", "bảng", "bang", "ng", "ok", "kpi",
    # ten nha may (chi ten da biet moi la chu HOA hop le)
    "tms", "djvn", "fac01", "djvn1",
    # en
    "please", "pls", "thanks", "thank", "you", "for", "on", "of", "at", "the", "a", "an", "and", "what", "how", "much",
    "many", "is", "are", "was", "were", "show", "me", "total", "output", "defect", "defects", "line", "lines", "machine",
    "machines", "shift", "factory", "plant", "production", "rate", "yield", "inventory", "stock", "plan", "report",
    # ko (bo tro tu cuoi tu truoc khi so)
    "라인", "생산량", "생산", "불량", "불량률", "얼마", "몇", "개", "알려", "알려줘", "보여", "보여줘", "줘", "주세요", "요",
    "공장", "설비", "모델", "재고", "계획", "달성률",
))
# danh tu thuc the: ma / so chi hop le NGAY SAU no ("line 2", "ca 3", "máy 5"); "cho tới 20", "at 5", "for 2025" -> hoi lai
_DUOI_TRUOC_SO = frozenset(("line", "lines", "máy", "may", "ca", "tổ", "xưởng", "xuong", "model", "po", "lot",
                            "shift", "machine", "mã", "ma", "라인", "설비", "모델"))
# ma dang thoi gian (khong phai thuc the): thu tu 5th, T7, Q3, H1, W42, FY25, CN, 10/2026
_MA_THOI_GIAN = re.compile(r"\d+(?:st|nd|rd|th)|[tqhwf]\d|fy\d{1,4}|w\d{1,2}|cn|\d+(?:[-./]\d+)+", re.IGNORECASE)
# ten ca sau "ca": "ca sáng / chiều / tối / đêm / ngày" (ten ca, khong kem gio -> khong doi ky)
_SAU_CA = frozenset(("sáng", "sang", "chiều", "chieu", "tối", "toi", "đêm", "dem", "ngày", "ngay", "trưa", "trua", "day", "night"))


def _bo_tro_ko(wl: str) -> str:
    """Bo chuoi tro tu Han o cuoi tu ("라인은" -> "라인"). BAI 45: MOT nguon ontology.khung.tro_tu_han (qua
    hieu_cau), truoc day danh sach rieng o day. Tu khong co Hangul giu nguyen."""
    if not re.search(r"[가-힣]", wl):
        return wl
    from app.planner.hieu_cau import tro_tu_han_nhom
    g = tro_tu_han_nhom()
    return re.sub(g + "$", "", wl, count=1) if g else wl


def _ma_thuc_the(wl: str, truoc: str) -> bool:
    """wl la ma/so thuc the hop le: ngay sau danh tu thuc the, hoac ten nha may (nhom _DUOI_DEM da xu ly)."""
    if truoc not in _DUOI_TRUOC_SO:
        return False
    if wl.isdigit():
        return not (len(wl) == 4 and wl[:2] in ("19", "20"))       # "line 2026" la nam, khong phai line
    # ma co chu lan so phai BAT DAU bang chu (G5592, HE01, L01, A3); "8h", "7d", "3w", "30days" bat dau bang so = thoi gian
    return bool(re.search(r"\d", wl)) and wl[0].isalpha() and not _MA_THOI_GIAN.fullmatch(wl)


def _duoi_since_hop_le(t: str, s: int, e: int, nhom: List[tuple]) -> Optional[int]:
    """None = duoi la (hoi lai); so = vi tri tuyet doi het cum toi-nay (moc nam trong cum do la CHINH no, khong tinh la duoi)."""
    # cum chia nhom sau do ("theo ngày", "by week") la xin chia, khong doi ky -> bo khoi duoi truoc khi xet
    # (cat theo noi dung that, khong theo do dai tho: 20.000 khoang trang roi "x" khong duoc lot)
    duoi = list(t[e:])
    for a, b in nhom:
        for i in range(max(a, e), b):
            duoi[i - e] = " "
    duoi = "".join(duoi)
    if len(duoi.strip()) > _GAN_SINCE:
        return None
    het = 0
    if _KO_HET_NAY.search(t[s:e]) and re.match(r"\s*까지(?![가-힣])", duoi):
        het = re.match(r"\s*까지", duoi).end()
    m = _TOI_NAY_DUOI.match(duoi, het)
    if m:
        het = m.end()
    duoi = duoi[het:]
    truoc = ""
    for w in _TU_DUOI.findall(duoi):
        wl = w.lower()
        k = _bo_tro_ko(wl)
        if wl in _DUOI_DEM or (k and k in _DUOI_DEM) or (truoc == "ca" and wl in _SAU_CA) or _ma_thuc_the(wl, truoc):
            truoc = wl
        else:
            return None
    return e + het


# B79b: PHAN DAU cau (truoc cum since_month) cung theo DANH SACH TRANG cua duoi: chi so / nha may / thuc the + ma / tu hoi /
# tu dem -> giu 01/N..hom nay; con bat ky gio, ky khac, loai tru ("trừ CN", "excluding weekends", "8h", "FY26", "tuần 42",
# "hôm qua", "Q4", "주말 제외") -> HOI LAI. Them cho dau cau: tu hoi / dong tu xem va ten chi so hay dung o dau cau hoi.
_DAU_DEM = frozenset((
    "hãy", "hay", "tính", "tinh", "thống", "thong", "kê", "hiệu", "hieu", "suất", "suat", "dừng", "dung", "chạy", "chay",
    "tình", "trạng", "trang", "kiểm", "kiem", "tra", "trung", "bình", "binh", "cao", "nhất", "nhat", "thấp", "thap",
    "bao", "nhiêu", "downtime", "uptime", "list", "give", "tell", "get", "count", "sum", "average", "avg", "top",
    "best", "worst", "highest", "lowest", "oa", "op", "qa", "fpy", "ppm", "efficiency", "availability", "utilization",
    "생산성", "가동률", "합계", "평균", "총",
))


def _dau_since_hop_le(t: str, s: int, nhom: List[tuple]) -> bool:
    dau = list(t[:s])
    for a, b in nhom:
        for i in range(max(a, 0), min(b, s)):
            dau[i] = " "
    dau = "".join(dau)
    if len(dau.strip()) > _GAN_SINCE:
        return False
    truoc = ""
    for w in _TU_DUOI.findall(dau):
        wl = w.lower()
        k = _bo_tro_ko(wl)
        hop_le = (wl in _DUOI_DEM or wl in _DAU_DEM or (k and (k in _DUOI_DEM or k in _DAU_DEM))
                  or (truoc == "ca" and wl in _SAU_CA) or _ma_thuc_the(wl, truoc)
                  # ma thuc the dung mot minh o dau cau ("tổng sản lượng g5592-ra0-cw"): bat dau bang chu, co so, khong la ma
                  # thoi gian (FY26, Q4, T7, W42, H1, 5th)
                  or (re.search(r"\d", wl) and wl[0].isalpha() and not _MA_THOI_GIAN.fullmatch(wl)
                      and not re.fullmatch(r"[a-z]\d{1,2}", wl)))
        if not hop_le:
            return False
        truoc = wl
    return True


def _since_month_duoi(t: str, lead: int, out: List[Dict[str, Any]], bat_dau: Dict[int, tuple], thu_nhom: Any = None) -> None:
    if not any(x["key"] == "since_month" and x["loai"] == "moc" for x in out):
        return
    sau = sorted((y["span"][0] - lead) for y in out if y["loai"] in ("moc", "hoi_lai"))
    try:
        nhom = [(y["span"][0] - lead, y["span"][1] - lead) for y in (thu_nhom() if thu_nhom else [])
                if y["loai"] == "chia_nhom"]
    except Exception:  # noqa: BLE001 — chay thu hong thi coi nhu khong co cum chia nhom (huong hoi lai)
        nhom = []
    for x in out:
        if x["key"] != "since_month" or x["loai"] != "moc":
            continue
        s, e = x["span"][0] - lead, x["span"][1] - lead
        het = _duoi_since_hop_le(t, s, e, nhom)
        if het is None or any(het <= i for i in sau) or not _dau_since_hop_le(t, s, nhom):
            x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
            bat_dau[s] = (x["key"], "hoi_lai")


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


# B65-8 L1 (dieu phoi 16/10): "quy 3 nam nay", "Q1 last year", "올해 3분기", "nua dau nam nay" — don vi trong nam
# KHONG kem nam so + nam TUONG DOI ke ben. Truoc: hai cum rieng, find() ra muc dung truoc trong YAML la CA nam
# (so sai lang le). Thang da dung nho muc YAML rieng ("thang 3 nam nay", "작년 3월"); o day lam CHUNG cho
# quy / nua nam / thang (ca thu tu nguoc "nam nay thang 3", "this year's Q3") thay vi them mau cho tung cach noi.
_NAM_TUONG_DOI = frozenset({"this_year", "last_year", "next_year", "year_before_last"})  # vong 2: + nam sau / nam kia
# don vi doi duoc nam: ky lich co dinh trong nam (khong vat nam) -> giu thang/ngay, chi thay nam
_DOI_NAM_DUOC = {"quarter": "quarter_year", "month": None, "half_year": "half_year"}
# GS E508: a current month/quarter named with the deictic word ('this month',
# 'this quarter') plus a last-year phrase is that same period last year, as a
# whole period. Only the -1 offset qualifies: any other relative year keeps
# the ask-back path below, and a current week never shifts this way.
_THIS_UNIT_LAST_YEAR_KEY = {"this_month": "month_last_year", "this_quarter": "quarter_year"}
# chi khoang trang / dau phay / gioi tu / "'s" giua hai cum ("quy 3, nam nay"); "va", "so voi" = hai ky khac
# nhau -> khong ghep
_KT_LOP_SOM = "\\s\u200b-\u200d\u2060\ufeff\u00a0"   # = _KT_LOP (khai bao sau trong file)
_GIUA_NAM_TD = re.compile(
    r"[%s,]*(?:(?:of|in|c[uủ]a|tr[oò]ng|['’]s)(?![^\W\d_])[%s]*)?" % (_KT_LOP_SOM, _KT_LOP_SOM), re.I)
_NAM_SO_TRONG = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_NAM_SAU_KHONG_DAU = re.compile(r"(?:nam\W*(?:sau|toi|ke\W*tiep|tiep\W*theo)|sang\W*nam)", re.I)
# nam tuong doi PHIA SAU tu dau/cuoi/sau cua nua nam: "nua nam sau" tran (khong co nam) khong duoc tinh la "nam sau"
_NAM_TD_TRONG = re.compile(r"(?:[dđ][aầ]u|cu[oố]i|sau)\W*(?:c[uủ]a\W*)?n[aă]m\W*(?:nay|ngo[aá]i|tr[uư][oớ]c|kia|sau|t[oớ]i"
                           r"|k[eế]\W*ti[eế]p|ti[eế]p\W*theo|v[uừ]a\W*(?:qua|r[oồ]i)|hi[eệ]n\W*(?:t[aạ]i|nay))"
                           r"(?![^\W\d_])", re.I)
# don vi nho hon nam ma la ky TUONG DOI / so thu tu khong chac ("quy nay nam ngoai", "tuan 3 nam nay",
# "thang nay nam ngoai"): khong doan -> hoi lai
_CHI_TIET_NHO = frozenset({"ngay", "tuan", "thang", "quy"})
# B65-8b: "nua dau/cuoi nam", "상반기/하반기" TRAN (khong nam) = nua cua NAM NAY (chu SP S2), khong hoi lai. "nua nam sau"
# (nua cuoi nam? hay nua nam nua?), "first half of the year", H1/H2 tran van hoi lai.
_NUA_NAM_TRAN = re.compile(r"(?:n[uửứ]a[\s\u200b-\u200d\u2060\ufeff]*(?:[dđ][aầ]u|cu[oố]i|sau)[\s\u200b-\u200d\u2060\ufeff]*n[aă]m|[상하]반기)", re.I)


def _ky_nam_tuong_doi(t: str, lead: int, out: List[Dict[str, Any]], phu: bytearray,
                      bat_dau: Dict[int, tuple]) -> None:
    ds = sorted((x for x in out if x["loai"] in ("moc", "hoi_lai")), key=lambda x: x["span"])
    bo, them = set(), []
    for i, y in enumerate(ds):
        if y["key"] not in _NAM_TUONG_DOI or y["loai"] != "moc" or id(y) in bo:
            continue
        for j in (i - 1, i + 1):              # uu tien cum dung TRUOC ("quy 3 nam nay"), roi cum sau ("올해 3분기")
            if not 0 <= j < len(ds) or id(ds[j]) in bo:
                continue
            x = ds[j]
            a, b = (x, y) if j < i else (y, x)
            s_giua, e_giua = a["span"][1] - lead, b["span"][0] - lead
            if e_giua - s_giua > 12 or not _GIUA_NAM_TD.fullmatch(t, s_giua, e_giua):
                continue
            if _NAM_SO_TRONG.search(x["text"]) or x["key"] in _NAM_TUONG_DOI or x["key"] in ("year", "year_range"):
                break                          # da co nam rieng: khong chong hai nam
            s, e = a["span"][0] - lead, b["span"][1] - lead
            if x["loai"] == "moc" and x["key"] in _THIS_UNIT_LAST_YEAR_KEY and y["key"] == "last_year":
                nam = int(y["from"][:4])
                f, to = date.fromisoformat(x["from"]), date.fromisoformat(x["to"])
                f2, to2 = date(nam, f.month, 1), _month_range(nam, to.month)[1]
                z = _phan_tu(t, s, e, lead, key=_THIS_UNIT_LAST_YEAR_KEY[x["key"]], loai="moc", **{
                    "from": f2.isoformat(), "to": to2.isoformat(), "do_chi_tiet": _do_chi_tiet(f2, to2)})
            elif x["loai"] == "moc" and x["key"] in _DOI_NAM_DUOC:
                nam = int(y["from"][:4])
                f, to = date.fromisoformat(x["from"]), date.fromisoformat(x["to"])
                f2, to2 = date(nam, f.month, 1), _month_range(nam, to.month)[1]
                key = _DOI_NAM_DUOC[x["key"]] or ("month_last_year" if y["key"] == "last_year" else "month_year")
                z = _phan_tu(t, s, e, lead, key=key, loai="moc", **{
                    "from": f2.isoformat(), "to": to2.isoformat(), "do_chi_tiet": _do_chi_tiet(f2, to2)})
            elif x["loai"] == "hoi_lai" or x.get("do_chi_tiet") in _CHI_TIET_NHO:
                z = _phan_tu(t, s, e, lead, key=x["key"], loai="hoi_lai")
            else:
                break
            bo |= {id(x), id(y)}
            bat_dau.pop(x["span"][0] - lead, None)
            bat_dau.pop(y["span"][0] - lead, None)
            bat_dau[s] = (z["key"], z["loai"])
            _danh_dau(phu, s, e)
            them.append(z)
            break
    if bo:
        out[:] = [x for x in out if id(x) not in bo] + them
        _noi_sau_gop(t, lead, out, phu, bat_dau, them)
    # "nam sau" / "sang nam" KHONG dau dung rieng: co the la "nằm sau" ("IDX nam sau CREATE TABLE") -> khong chac la
    # nam 2027 -> hoi lai. Da ghep voi quy/thang ("quy 4 nam sau") thi o tren da thanh cum khac, khong toi day.
    for x in out:
        if x["key"] == "next_year" and x["loai"] == "moc" and _NAM_SAU_KHONG_DAU.fullmatch(x["text"]):
            x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
            bat_dau[x["span"][0] - lead] = (x["key"], "hoi_lai")
    # nua nam khong co nam nao (ca so lan tuong doi): khong doan nam -> hoi lai
    for x in out:
        if (x["key"] == "half_year" and x["loai"] == "moc" and not _NAM_SO_TRONG.search(x["text"])
                and not _NAM_TD_TRONG.search(x["text"]) and not _NUA_NAM_TRAN.fullmatch(x["text"])
                and not any(x is z for z in them)):
            x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
            bat_dau[x["span"][0] - lead] = (x["key"], "hoi_lai")


def _noi_sau_gop(t: str, lead: int, out: List[Dict[str, Any]], phu: bytearray, bat_dau: Dict[int, tuple],
                 them: List[Dict[str, Any]]) -> None:
    # Cum vua gop ("quy 3 nam nay") chay SAU _gop_ky_rieng nen chua duoc xet noi voi ky khac. Xet lai o day theo
    # cung luat H34, thien ve hoi lai: "va"/"," + ky khac -> lien (gop) hoac roi; "den"/"-" + ky khac hay "den nay"
    # -> hoi lai (khoang qua nam tuong doi chua chac, khong lang le lay mot dau).
    xs = sorted((x for x in out if x["loai"] in ("moc", "hoi_lai")), key=lambda x: x["span"])
    moi = {id(z) for z in them}
    for i, x in enumerate(xs):
        if id(x) not in moi or x["loai"] != "moc":
            continue
        for j in (i - 1, i + 1):
            if not 0 <= j < len(xs):
                continue
            a, b = (xs[j], x) if j < i else (x, xs[j])
            khe = t[a["span"][1] - lead:b["span"][0] - lead]
            if len(khe) > _KHE_TOI_DA:
                continue
            if _GAP_LIET_KE.fullmatch(khe) and a["loai"] == "moc" and b["loai"] == "moc" and a.get("from"):
                fa, ta = date.fromisoformat(a["from"]), date.fromisoformat(a["to"])
                fb, tb = date.fromisoformat(b["from"]), date.fromisoformat(b["to"])
                if ta + timedelta(days=1) == fb:
                    _thanh_lien(t, lead, out, phu, bat_dau, [a, b], None, b["span"][1] - lead, fa, tb)
                else:
                    _thanh_roi(a, (fa, ta), bat_dau, lead)
                    _thanh_roi(b, (fb, tb), bat_dau, lead)
                return                         # danh sach out da doi: dung (mot cau thuong chi mot cap)
            if _GAP_KHOANG.fullmatch(khe) and khe.strip():
                _thanh_hoi_lai(a, bat_dau, lead)
                _thanh_hoi_lai(b, bat_dau, lead)
                return
        e = x["span"][1] - lead
        m = _GAP_KHOANG.match(t, e)
        if m and m.end() > e and t[e:m.end()].strip() and _SAU_KHOANG_TG.match(t, m.end()):
            _thanh_hoi_lai(x, bat_dau, lead)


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
        ten = next((n for n, v in m.groupdict().items() if v is not None and n[:2] in ("u_", "k_", "f_")), None)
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


# ------------------------------------------------------------------ ky lien / ky roi (B65-8, H34)
# Chu SP 14/10 (H34=a): "Q3 va Q4 nam 2026", "thang 7 va thang 8" la MOT khoang lien; hai ky KHONG lien ("Q1 va Q3")
# khong gop thanh Q1..Q3 ma lay rieng tung ky. Truoc day moi quy la mot moc rieng va find() tra moc dau theo thu tu
# YAML (Q4 2026, mat Q3); thang thi month_span gop "thang 1 va thang 3" thanh 1..3 (lay ca thang 2 lang le).
# Lam o day (sau khi da co moi cum, biet vi tri) thay vi them regex liet ke cho tung cach viet: moi cach viet mot ky
# (quy/Q/quarter/분기, thang/T/ten thang/월, co hay khong nam) da co muc rieng — chi can noi chung lai.
_KT_LOP = "\\s\u200b-\u200d\u2060\ufeff\u00a0"
_KT_CHUOI = " \t\r\n\u200b\u200c\u200d\u2060\ufeff\u00a0"
_GACH_LOP = "\\-\u2010-\u2015\u2212~\uff5e\u301c"
_KO_THOI_LUONG = re.compile(r"(?<![\d:/.,])\d{{1,2}}[ \t]*[{g}][ \t]*\d{{1,2}}[ \t]*시간".format(g=_GACH_LOP))
# noi LIET KE giua hai ky (ca dau phay + "va", Han 와/과/및 dinh sau so)
_NOI_LIET_KE_RE = re.compile(r"(?:,|&|\bv[aà]\b|\band\b|\bv[oớ]i\b|\bvs\b|와|과|및|이랑|하고)", re.I)
_GAP_LIET_KE = re.compile(
    r"[{k}]*(?:(?:,|&|\bv[aà]\b|\band\b|\bso[{k}]+v[oớ]i\b|\bv[oớ]i\b|\bvs\b\.?|와|과|및|이랑|하고)[{k}]*)+".format(k=_KT_LOP),
    re.I)
_GAP_TRANG = re.compile(r"[{k}]+".format(k=_KT_LOP))
# noi KHOANG; "den het"/"toi cuoi" = den het ky sau
_NOI_KHOANG_RE = re.compile(
    r"(?:-+>|→|[{g}]|\b(?:[dđ][eế]n|t[oớ]i|to|until|through|thru)\b|에서|부터)".format(g=_GACH_LOP), re.I)
_GAP_KHOANG = re.compile(
    r"[{k}]*(?:-+>|→|[{g}]|\b(?:[dđ][eế]n|t[oớ]i|to|until|through|thru)\b|에서|부터)(?:[{k}]*\b(?:h[eế]t|cu[oố]i)\b)?[{k}]*"
    .format(k=_KT_LOP, g=_GACH_LOP), re.I)
# sau noi khoang la mot moc thoi gian (khong tinh so tran: "Q3 - 50 may" la so dem)
_SAU_KHOANG_TG = re.compile(
    r"(?:qu[yý]|quarter|q\d|th[aá]ng|month|t\d|\d{{1,2}}[{k}]*/[{k}]*\d|\d{{4}}-\d|ng[aà]y|tu[aầ]n|week|h[oô]m|today|yesterday"
    r"|nay\b|gi[oờ]\b|hi[eệ]n|now\b|\d{{1,2}}\s*(?:월|분기)"
    r"|january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)".format(k=_KT_LOP), re.I)
# nam dinh SAU ca chuoi ky ("quy 3 va quy 4 2026"); 까지 (Han: "... den")
_DUOI_NAM_KY = re.compile(
    r"[{k}]*(?:(?:,|/|n[aă]m|of|in|year)[{k}]*)?(?P<y>(?:19|20)\d{{2}})(?!\d)".format(k=_KT_LOP), re.I)
_DUOI_KAJI = re.compile(r"[{k}]*까지".format(k=_KT_LOP))
# dau hieu mot ky trong cum (tach cum khoang/liet ke thanh tung ky)
_TOK_QUY = re.compile(
    r"(?:qu[yý][{k}]*|quarter[{k}]*|(?<![a-z0-9])q)(?P<n>\d{{1,2}}|iv|v|i{{1,3}})(?!\w)|(?<!\d)(?P<nk>\d{{1,2}})\s*분기"
    .format(k=_KT_LOP), re.I)
_TOK_THANG = re.compile(
    r"(?:th[aá]ng[{k}]*|(?<![a-z0-9])t)(?P<n>1[0-2]|0?[1-9])(?!\d)|(?<!\d)(?P<nk>1[0-2]|0?[1-9])\s*월"
    r"|\b(?P<ten>january|february|march|april|may|june|july|august|september|october|november|december)\b"
    r"|(?<![\d/.])(?P<ns>1[0-2]|0?[1-9])(?=/(?:19|20)\d{{2}}(?!\d))"   # "11/2025 va 02/2026"
    .format(k=_KT_LOP), re.I)
# bo phan nam dinh vao mot dau ("T7/2025 va", "thang 9 nam 2026 ->") truoc khi xet dau noi (gach cua "-2025" khong
# phai noi khoang)
_NAM_TRONG_KHE = re.compile(
    # khoang trang chi duoc sau mot dau "/ - nam": "[k]*" dung dau mau se quet lai ca dai trang o MOI vi tri (O(n^2),
    # "thang 9" + 10000 dau cach mat 5 s)
    r"(?:(?:/|[{g}]|n[aă]m)[{k}]*)?(?:\d{{4}}|nay\b|ngo[aá]i\b|tr[uư][oớ]c\b)".format(k=_KT_LOP, g=_GACH_LOP), re.I)
# "3분기~2026년 1분기": gach dung TRUOC nam cua dau sau la noi khoang (khe chi con gach + nam), khong phai "T8-2025"
_GACH_TRUOC_NAM = re.compile(r"[{k}]*[{g}][{k}]*(?:19|20)\d{{2}}(?!\d)[{k}]*(?:년)?[{k}]*".format(k=_KT_LOP, g=_GACH_LOP))
# nam dinh ngay sau mot ky trong cum ("T8/2025", "thang 8 nam 2025", "T8-2025")
_NAM_SAU_TOK = re.compile(
    r"(?:[{k}]*(?:/|[{g}]|n[aă]m))?[{k}]*(?P<y>(?:19|20)\d{{2}})(?!\d)".format(k=_KT_LOP, g=_GACH_LOP), re.I)
_DUOI_NOI_RE = re.compile(
    r"(?:[{k},&]|\bv[aà]\b|\band\b|\bso\b|\bv[oớ]i\b|\bvs\b\.?|와|과|및)+$".format(k=_KT_LOP), re.I)
_KEY_QUY = frozenset({"quarter", "quarter_year"})
_KEY_THANG = frozenset({"month", "month_year", "month_last_year"})
_KEY_NAM_RO = frozenset({"quarter_year", "month_year", "month_last_year"})
_KEY_NAM_DUOI = frozenset({"this_year", "last_year", "next_year", "year_before_last", "year"})
# toi da ky tu giua hai ky trong cung mot chuoi ("Q3 , va Q4"): dai hon thi khong phai mot cum
_KHE_TOI_DA = 24


_BETWEEN_TRUOC = re.compile(r"\bbetween[{k}]*$".format(k=_KT_LOP), re.I)


# ------------------------------------------------------------------ KHOAN-E917A-V2 (GS E916 (A))
# A ticket naming two periods joined by a comparison connector, or two
# distinct days joined as a list, is two numbers, never one range: the
# caller asks back. Both helpers read only the given phrase (never the
# question) and reuse this module's own reader; no regex lives outside it.
_COMPARE_GAP = {"stamp": None, "re": None}


def _compare_gap_re():
    cfg = _load()
    if _COMPARE_GAP["stamp"] == cfg.get("stamp") and _COMPARE_GAP["re"] is not None:
        return _COMPARE_GAP["re"]
    words = []
    for lang in _LANGS:
        for w in (cfg.get("compare_connectors") or {}).get(lang) or []:
            if w and w not in words:
                words.append(w)
    words.sort(key=len, reverse=True)
    pat = (re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE)
           if words else None)
    _COMPARE_GAP.update(stamp=cfg.get("stamp"), re=pat)
    return pat


def is_compare_gap(text):
    """True when the phrase joins two periods with a comparison connector
    from compare_connectors in the yaml (a bare list word is not one)."""
    if not isinstance(text, str) or not text.strip():
        return False
    pat = _compare_gap_re()
    if pat is None:
        return False
    return pat.search(" ".join(text.split()).lower()) is not None


# Bare Korean day after a list join: the yaml reader needs a month group,
# so a bare day in "9-wol 1-il wa 15-il" never becomes an element.
# The scan below only runs after a day element, and takes that day's year
# and month. The join between that day and this bare day is checked with
# _GAP_LIET_KE (the single list-join source, shared with _NOI_LIET_KE),
# not a second list here. The day shape itself lives in
# time_expressions.yaml under bare_day_after_join and is read through the
# shared loader, so no day-unit character appears in this file in any
# form (literal, escape, codepoint, or a chr call). The yaml pattern also carries
# the guard after the unit (neither a digit nor a Hangul syllable may
# follow), so a duration and a range head stay unread. No nested
# quantifier there.
_BARE_DAY = {"stamp": None, "re": None}


def _bare_day_re():
    cfg = _load()
    if _BARE_DAY["stamp"] == cfg.get("stamp") and _BARE_DAY["re"] is not None:
        return _BARE_DAY["re"]
    pats = [p for _l, p in (cfg.get("bare_day_after_join") or [])]
    pat = pats[0] if pats else None
    _BARE_DAY.update(stamp=cfg.get("stamp"), re=pat)
    return pat


def is_disjoint_day_list(text, today=None):
    """True when the phrase names >= 2 distinct single days joined as a
    list (a range join between the same days is not a list). Only day-rule
    elements (from == to, key day*) count; a lone day stays False."""
    if not isinstance(text, str) or not text.strip():
        return False
    try:
        items = hieu_thoi_gian(text, today or today_vn())
    except Exception:
        return False
    days = []
    seen = set()
    for x in items:
        if x.get("loai") != "moc" or not x.get("from") or x.get("from") != x.get("to"):
            continue
        if not str(x.get("key") or "").startswith("day"):
            continue
        if (x.get("from"), x.get("to")) in seen:
            continue
        seen.add((x.get("from"), x.get("to")))
        days.append(x)
    days.sort(key=lambda x: x["span"])
    bare = _bare_day_re()
    if bare is not None:
        for m in bare.finditer(text):
            start = m.start("day")
            if any(a["span"][0] <= start < a["span"][1] for a in days):
                continue
            prev = [a for a in days if a["span"][1] <= start]
            if not prev:
                continue
            if not _GAP_LIET_KE.fullmatch(text[prev[-1]["span"][1]:start]):
                continue
            base = date.fromisoformat(prev[-1]["from"])
            cand = _safe(base.year, base.month, int(m.group("day")))
            if cand is None:
                continue
            days.append({"loai": "moc", "key": "day", "span": (start, m.end()),
                         "from": cand.isoformat(), "to": cand.isoformat()})
            days.sort(key=lambda x: x["span"])
    for a, b in zip(days, days[1:]):
        if a["from"] == b["from"]:
            continue
        if _GAP_LIET_KE.fullmatch(text[a["span"][1]:b["span"][0]]):
            return True
    return False



def _LA_BETWEEN(t: str, s: int, g: str) -> bool:
    # en "between X and Y": "and" la noi KHOANG, khong phai liet ke
    return bool(re.match(r"between\b", g, re.I) or _BETWEEN_TRUOC.search(t[max(0, s - 16):s]))


def _bo_noi_cuoi(doan: str) -> str:
    # bo dau noi o cuoi mot ky ("T1 va " -> "T1"). Khong chay regex "(...)+$" tren ca doan: dai trang dai -> O(n^2).
    doan = doan.rstrip(_KT_CHUOI)
    duoi = doan[-_KHE_TOI_DA:]
    return doan[:len(doan) - len(duoi)] + _DUOI_NOI_RE.sub("", duoi)


# dau hieu cau co ngay / thang ro (dieu kien de _bo_ma_quy bo ma "Q1-Q2"); thua cung duoc, chi la loc nhanh
_CO_THE_BO_MA = re.compile(
    r"\d\s*[/.\-]\s*\d|th[aá]ng|month|월|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)


def _co_muc_ma(cfg: dict, t: str) -> bool:
    return any(pat.search(t) for e in cfg["entries"] if (e.get("params") or {}).get("ma") for _l, pat in e["patterns"])


def _bo_ma_quy(cfg: dict, out: List[Dict[str, Any]]) -> None:
    # "loi ma Q1-Q2 ngay 5/10/2026": cau da co ngay / thang co nam ro thi "Q1-Q2" viet lien la ma, khong phai ky.
    # Khong co ngay ro thi van hoi lai (muc quarter_ma). Chi bo phan tu, de mat na phu: khong muc nao lay lai cho do.
    ma = {e["key"] for e in cfg["entries"] if (e.get("params") or {}).get("ma")}
    if not ma or not any(x["key"] in ma for x in out):
        return
    if any(x["loai"] == "moc" and x["key"] in ("day_full", "day_text", "day_month", "date_range", "month_year")
           for x in out):
        out[:] = [x for x in out if x["key"] not in ma]


def _so_ky(m, don_vi: str) -> int:
    if don_vi == "thang" and m.group("ten"):
        return _MONTH_NAMES[m.group("ten").lower()]
    v = (m.group("n") or m.group("nk") or (m.groupdict().get("ns")) or "").lower()
    return _ROMAN.get(v) or (int(v) if v.isdigit() else 0)


def _ky_cua(d: date, don_vi: str) -> int:
    return d.month if don_vi == "thang" else (d.month - 1) // 3 + 1


def _khoang_ky(don_vi: str, y: int, n: int) -> tuple:
    return _month_range(y, n) if don_vi == "thang" else _quarter_range(y, n)


def _ke_tiep(a: tuple, b: tuple, don_vi: str) -> bool:
    # (nam, so ky) b ngay sau a: cung nam +1, hoac cuoi nam -> dau nam sau
    toi_da = 12 if don_vi == "thang" else 4
    return b == (a[0], a[1] + 1) or (a[1] == toi_da and b == (a[0] + 1, 1))


def _thanh_hoi_lai(x: Dict[str, Any], bat_dau: Dict[int, tuple], lead: int) -> None:
    x.update({"loai": "hoi_lai", "from": None, "to": None, "do_chi_tiet": None})
    x.pop("nhom", None)
    bat_dau[x["span"][0] - lead] = (x["key"], "hoi_lai")


def _thanh_roi(x: Dict[str, Any], r: tuple, bat_dau: Dict[int, tuple], lead: int) -> None:
    x.update({"loai": "hoi_lai", "nhom": "roi", "from": r[0].isoformat(), "to": r[1].isoformat(),
              "do_chi_tiet": _do_chi_tiet(r[0], r[1])})
    bat_dau[x["span"][0] - lead] = (x["key"], "hoi_lai")


def _tach_liet_ke(t: str, lead: int, out: List[Dict[str, Any]], bat_dau: Dict[int, tuple]) -> None:
    """Mot cum month_span (regex da gop) la LIET KE nhieu ky: lien -> giu, khong lien -> tach thanh tung ky roi.

    "thang 1 va thang 3" -> roi T1, T3; "T8 T9 T10" -> giu 8..10; "T2 T8 T3" (lon xon) -> hoi lai. Cum KHOANG ("T7 den
    T9") giu nguyen: hai dau la khoang. Khoang lan liet ke 3+ ky ("T7-T9 va T11") -> khong chac, hoi lai.
    """
    moi: List[Dict[str, Any]] = []
    for x in out:
        if x["loai"] != "moc" or x["key"] != "month_span":
            continue
        s, e = x["span"][0] - lead, x["span"][1] - lead
        g = t[s:e]
        don_vi, toks = "quy", list(_TOK_QUY.finditer(g))
        if len(toks) < 2:
            don_vi, toks = "thang", list(_TOK_THANG.finditer(g))
        if len(toks) < 2:
            continue
        khe = [_NAM_TRONG_KHE.sub(" ", g[toks[i].end():toks[i + 1].start()]) for i in range(len(toks) - 1)]
        if len(toks) == 2 and _LA_BETWEEN(t, s, g):
            continue                                # "between November and February" = khoang
        co_khoang = [bool(_NOI_KHOANG_RE.search(k)) or bool(_GACH_TRUOC_NAM.fullmatch(g[toks[i].end():toks[i + 1].start()]))
                     for i, k in enumerate(khe)]
        chi_lien = False
        if any(co_khoang):
            if len(toks) == 2:
                continue
            if not all(co_khoang):
                _thanh_hoi_lai(x, bat_dau, lead)
            else:
                chi_lien = True                     # "T8 -> T9 -> T10": chuoi khoang chi nhan khi lien
            if not chi_lien:
                continue
        a, b = date.fromisoformat(x["from"]), date.fromisoformat(x["to"])
        so = [_so_ky(m, don_vi) for m in toks]
        nam = []
        for m in toks:
            my = _NAM_SAU_TOK.match(g, m.end())
            nam.append(int(my.group("y")) if my else None)
        if all(v is not None for v in nam):
            # moi ky ghi nam ("T8/2025 va T9/2026", "T9/2026 va T7/2026"): lay dung nam tung ky, xep theo thoi gian
            day_ky = list(zip(nam, so))
            thu_tu = sorted(set(day_ky))
        else:
            # Gan nam bang cach di tu ky dau: ky sau nho hon ky truoc = sang nam sau (thang; quy khong vat nam).
            # Ky cuoi phai trung dau cuoi rule da tinh, neu khong thu tu lon xon -> hoi lai. Ky lap lai ("T8 va
            # T8") = mot ky.
            day_ky = [(a.year, so[0])]
            for n in so[1:]:
                py, pn = day_ky[-1]
                day_ky.append((py, n) if n >= pn else (py + 1, n) if don_vi == "thang" else (0, 0))
            if so[0] != _ky_cua(a, don_vi) or day_ky[-1] != (b.year, _ky_cua(b, don_vi)) or (0, 0) in day_ky \
                    or any(v is not None and v != y for v, (y, _n) in zip(nam, day_ky)):
                _thanh_hoi_lai(x, bat_dau, lead)
                continue
            thu_tu = sorted(set(day_ky))
        if all(_ke_tiep(thu_tu[i], thu_tu[i + 1], don_vi) for i in range(len(thu_tu) - 1)):
            # liet ke lien = mot khoang; tinh lai hai dau (rule gop theo vi tri, "T9/2026 va T8/2026" van dung)
            a2, b2 = _khoang_ky(don_vi, *thu_tu[0])[0], _khoang_ky(don_vi, *thu_tu[-1])[1]
            x.update({"from": a2.isoformat(), "to": b2.isoformat(), "do_chi_tiet": _do_chi_tiet(a2, b2)})
            if not chi_lien:
                x["nhom"] = "lien"
            continue
        if chi_lien:
            _thanh_hoi_lai(x, bat_dau, lead)
            continue
        bat_dau.pop(s, None)
        for i, m in enumerate(toks):
            s_i = s if i == 0 else s + m.start()
            if i == len(toks) - 1:
                e_i = e
            else:
                doan = g[(0 if i == 0 else m.start()):toks[i + 1].start()]
                e_i = s_i + len(_bo_noi_cuoi(doan))
            y = _phan_tu(t, s_i, e_i, lead, key=x["key"], loai="moc")
            _thanh_roi(y, _khoang_ky(don_vi, *day_ky[i]), bat_dau, lead)
            moi.append(y)
        x["_bo"] = True
    if moi or any(x.get("_bo") for x in out):
        out[:] = [x for x in out if not x.get("_bo")] + moi


def _don_vi_le(x: Dict[str, Any]) -> Optional[str]:
    if x["loai"] != "moc":
        return None
    if x["key"] in _KEY_QUY and x["do_chi_tiet"] == "quy":
        return "quy"
    if x["key"] in _KEY_THANG and x["do_chi_tiet"] == "thang":
        return "thang"
    return None


def _nam_dung_truoc(x: Dict[str, Any], don_vi: str) -> bool:
    # "2026년 3분기", "nam 2026 thang 9", "2026 Q1": nam viet TRUOC ky -> ap cho ca cac ky sau trong chuoi
    y = re.search(r"(?:19|20)\d{2}", x["text"])
    k = (_TOK_QUY if don_vi == "quy" else _TOK_THANG).search(x["text"])
    return bool(y and k and y.start() < k.start())


def _gop_ky_rieng(t: str, lead: int, out: List[Dict[str, Any]], phu: bytearray, bat_dau: Dict[int, tuple]) -> None:
    """Chuoi ky le (moi ky mot moc) noi nhau bang noi liet ke / noi khoang -> mot moc lien, cac ky roi, hoac hoi lai.

    Va chan mot dau (nhu range_guard cua thang): ky le dinh "den/-" + moc thoi gian khac ma khong gop duoc
    ("Q3 nam 2026 den 15/11") -> hoi lai, khong lang le lay mot dau.
    """
    xs = sorted(out, key=lambda x: x["span"])
    i = 0
    while i < len(xs):
        u = _don_vi_le(xs[i])
        if not u:
            i += 1
            continue
        chuoi, kieu, j = [xs[i]], [], i
        while j + 1 < len(xs) and _don_vi_le(xs[j + 1]):
            khe = t[xs[j]["span"][1] - lead:xs[j + 1]["span"][0] - lead]
            if len(khe) > _KHE_TOI_DA:
                break
            if _GAP_LIET_KE.fullmatch(khe):
                k = "lk"
            elif _GAP_KHOANG.fullmatch(khe):
                k = "kh"
            elif _GAP_TRANG.fullmatch(khe) and _don_vi_le(xs[j + 1]) == u:
                k = "lk"                            # "Q3 Q4 2026": chi cach khoang trang, cung don vi
            else:
                break
            chuoi.append(xs[j + 1])
            kieu.append(k)
            j += 1
        if len(chuoi) >= 2:
            _xu_ly_chuoi(t, lead, out, phu, bat_dau, chuoi, kieu)
        else:
            x = xs[i]
            e = x["span"][1] - lead
            m = _GAP_KHOANG.match(t, e)
            if m and m.end() > e and _SAU_KHOANG_TG.match(t, m.end()):
                _thanh_hoi_lai(x, bat_dau, lead)
        i = j + 1


def _xu_ly_chuoi(t, lead, out, phu, bat_dau, chuoi, kieu) -> None:
    dv = [_don_vi_le(x) for x in chuoi]
    so = [_ky_cua(date.fromisoformat(x["from"]), d) for x, d in zip(chuoi, dv)]
    nam_ro = [int(x["from"][:4]) if x["key"] in _KEY_NAM_RO else None for x in chuoi]
    # nam dinh sau ca chuoi: moc nam ke ben ("quy 3 va quy 4 nam nay" khi chua muc nao an) hoac so nam tran
    cuoi = chuoi[-1]["span"][1] - lead
    y_duoi, nuot = None, None
    sau = next((y for y in out if y["span"][0] - lead >= cuoi and y["loai"] == "moc" and y["key"] in _KEY_NAM_DUOI
                and _GAP_TRANG.fullmatch(t[cuoi:y["span"][0] - lead] or " ")), None)
    if sau is not None and sau["span"][0] - lead - cuoi <= 3:
        y_duoi, nuot, cuoi = int(sau["from"][:4]), sau, sau["span"][1] - lead
    else:
        m = _DUOI_NAM_KY.match(t, cuoi)
        if m and not any(phu[cuoi:m.end()]) and _nam_hop_le(m.group("y")):
            y_duoi, cuoi = int(m.group("y")), m.end()
    m = _DUOI_KAJI.match(t, cuoi)
    if m and not any(phu[cuoi:m.end()]):
        cuoi = m.end()

    def hoi_lai_ca():
        for x in chuoi:
            _thanh_hoi_lai(x, bat_dau, lead)

    if len(chuoi) == 2 and kieu == ["lk"] and _LA_BETWEEN(t, chuoi[0]["span"][0] - lead, chuoi[0]["text"]):
        kieu = ["kh"]                               # "between Q1 and Q3 2026" = khoang Q1..Q3
    if len(set(kieu)) > 1:
        return hoi_lai_ca()                         # "Q1, Q2 den Q4": lan liet ke voi khoang -> khong chac
    if kieu[0] == "kh":
        # khoang hai ky le khac don vi ("Q3 nam 2026 toi thang 11") hoac regex khoang chua bat ("... den het ...")
        if len(chuoi) != 2:
            return hoi_lai_ca()
        y1, y2 = nam_ro[0], nam_ro[1] or y_duoi
        if not y1 and y2:
            y1 = y2                                 # nam viet sau ap cho ca hai dau (nhu khoang quy)
        elif y1 and not y2 and dv[0] != dv[1]:
            y2 = y1                                 # "Q3 nam 2026 toi thang 11" -> thang 11/2026 (planner B65-8)
        if not (y1 and y2):
            # thieu nam / chi dau truoc co nam cung don vi ("Q3 2025 den het Q4"): nhu khoang quy mo ho -> hoi lai
            return hoi_lai_ca()
        a = _khoang_ky(dv[0], y1, so[0])[0]
        b = _khoang_ky(dv[1], y2, so[1])[1]
        if a > b:
            return hoi_lai_ca()
        return _thanh_lien(t, lead, out, phu, bat_dau, chuoi, nuot, cuoi, a, b)
    # nam chung cho cac ky khong ghi nam (None = moi ky tu ghi nam / khong co nam chung; False = khong chac)
    if all(y is not None for y in nam_ro):
        y = None
    elif not any(y is not None for y in nam_ro):
        # khong ky nao ghi nam: nam dinh sau ca chuoi, khong thi nam cua ky DAU theo luat mot ky (lan gan nhat
        # da qua) — "quy 3 va quy 4" (hom nay 16/10/2026) = Q3..Q4/2026 (H34)
        y = y_duoi or (int(chuoi[0]["from"][:4]) if len(set(dv)) == 1 else None)
    elif nam_ro[-1] is not None and not any(v is not None for v in nam_ro[:-1]) \
            and not _nam_dung_truoc(chuoi[-1], dv[-1]) and y_duoi is None:
        y = nam_ro[-1]                              # "Q3 va Q4 nam 2026"
    elif nam_ro[0] is not None and not any(v is not None for v in nam_ro[1:]) \
            and _nam_dung_truoc(chuoi[0], dv[0]) and y_duoi is None:
        y = nam_ro[0]                               # "2026년 3분기와 4분기"
    else:
        return hoi_lai_ca()                         # "Q3 2025 va Q4": nam cua Q4? khong chac
    if len(set(dv)) > 1:
        # "Q3 va thang 11", "thang 9 va quy 4 nam 2026": hai ky khac loai = hai ky rieng. Nam chung ap cho ky khong
        # ghi nam; khong co nam chung ma hai ky roi vao hai nam khac nhau ("Q3 va thang 11" hom 11/10/2026: Q3/2026,
        # T11/2025?) -> khong chac, hoi lai. Thu tu phai tang dan.
        ky_dv = []
        for x, d_x, n_x, y_x in zip(chuoi, dv, so, nam_ro):
            if y_x is None and y:
                ky_dv.append(_khoang_ky(d_x, y, n_x))
            else:
                ky_dv.append((date.fromisoformat(x["from"]), date.fromisoformat(x["to"])))
        if (not y and not any(v is not None for v in nam_ro) and len({r[0].year for r in ky_dv}) > 1) \
                or any(ky_dv[k + 1][0] <= ky_dv[k][1] for k in range(len(ky_dv) - 1)):
            return hoi_lai_ca()
        if all((ky_dv[k + 1][0] - ky_dv[k][1]).days == 1 for k in range(len(ky_dv) - 1)):
            # "thang 9 va quy 4 nam 2026": lien nhau -> mot khoang 01/09..31/12 (H34)
            return _thanh_lien(t, lead, out, phu, bat_dau, chuoi, nuot, cuoi, ky_dv[0][0], ky_dv[-1][1])
        for x, r in zip(chuoi, ky_dv):
            _thanh_roi(x, r, bat_dau, lead)
        return None
    d = dv[0]
    if y is None:
        ky = list(zip(nam_ro, so))
        thu_tu = sorted(set(ky))                    # ky lap lai ("Q1 2026 va Q1 2026") = mot ky
    else:
        if any(so[k + 1] <= so[k] for k in range(len(so) - 1)):
            return hoi_lai_ca()                     # "quy 4 va quy 1": vat nam hay viet nguoc? khong chac
        ky = [(y, n) for n in so]
        thu_tu = ky
    if all(_ke_tiep(thu_tu[k], thu_tu[k + 1], d) for k in range(len(thu_tu) - 1)):
        a, b = _khoang_ky(d, *thu_tu[0])[0], _khoang_ky(d, *thu_tu[-1])[1]
        return _thanh_lien(t, lead, out, phu, bat_dau, chuoi, nuot, cuoi, a, b)
    for k, x in enumerate(chuoi):
        if k == len(chuoi) - 1 and cuoi > x["span"][1] - lead:
            x.update(_phan_tu(t, x["span"][0] - lead, cuoi, lead, key=x["key"], loai=x["loai"]))
        _thanh_roi(x, _khoang_ky(d, *ky[k]), bat_dau, lead)
    if nuot is not None:
        out.remove(nuot)
    _danh_dau(phu, chuoi[0]["span"][0] - lead, cuoi)
    return None


def _thanh_lien(t, lead, out, phu, bat_dau, chuoi, nuot, cuoi, a: date, b: date) -> None:
    s = chuoi[0]["span"][0] - lead
    x = _phan_tu(t, s, cuoi, lead, key="month_span", loai="moc", nhom="lien", **{
        "from": a.isoformat(), "to": b.isoformat(), "do_chi_tiet": _do_chi_tiet(a, b)})
    bo = {id(y) for y in chuoi} | ({id(nuot)} if nuot is not None else set())
    for y in chuoi[1:] + ([nuot] if nuot is not None else []):
        bat_dau.pop(y["span"][0] - lead, None)
    out[:] = [y for y in out if id(y) not in bo] + [x]
    bat_dau[x["span"][0] - lead] = (x["key"], "moc")
    _danh_dau(phu, s, cuoi)


_NAM_TRAN = re.compile(r"(?P<y>(?:19|20)\d{2})(?![\d\-/])")


def _nam_liet_ke(t: str, lead: int, out: List[Dict[str, Any]], phu: bytearray,
                 bat_dau: Dict[int, tuple]) -> None:
    """Bare second year after a year anchor joined by a list connector (H34).

    The year pattern only matches a year with a marker before it, so the
    second year of "nam 2025 va 2026" never becomes an element. When a year
    anchor is followed by a list join (_GAP_LIET_KE) and a bare year that no
    element covers yet, inherit the anchor: consecutive years (B = A + 1)
    merge into one linked span via _thanh_lien (same rule as month_span),
    other years become two split parts via _thanh_roi (same as Q1 va Q3).
    A bare year with no year anchor before it is never read (a bare number
    alone may be a quantity, not a year).
    """
    for x in list(out):
        if x["loai"] != "moc" or x["key"] != "year" or x.get("do_chi_tiet") != "nam":
            continue
        a = date.fromisoformat(x["from"])
        gap = _GAP_LIET_KE.match(t, x["span"][1] - lead)
        if gap is None:
            continue
        m = _NAM_TRAN.match(t, gap.end())
        if m is None:
            continue
        s2, e2 = m.span()
        if any(phu[s2:e2]) or any(y["span"][0] - lead < e2 and s2 < y["span"][1] - lead for y in out):
            continue
        b_nam = int(m.group("y"))
        if b_nam == a.year + 1:
            _thanh_lien(t, lead, out, phu, bat_dau, [x], None, e2,
                        date(a.year, 1, 1), date(b_nam, 12, 31))
        else:
            y = _phan_tu(t, s2, e2, lead, key="year", loai="hoi_lai", nhom="roi", **{
                "from": date(b_nam, 1, 1).isoformat(), "to": date(b_nam, 12, 31).isoformat(),
                "do_chi_tiet": "nam"})
            out.append(y)
            _danh_dau(phu, s2, e2)
            bat_dau[s2] = ("year", "hoi_lai")
            _thanh_roi(x, (date(a.year, 1, 1), date(a.year, 12, 31)), bat_dau, lead)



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
