# -*- coding: utf-8 -*-
"""KHOAN-E940 (GS E940 (ii) B1): a khoang quarter endpoint whose year is
relative (this year / last year and the vi/ko equivalents) survives
kiem_khung.

Before: the E863 composed-endpoint split only knew a digit year, so
'Q1 this year'..'Q2 this year' lost the whole time frame (prod:
plan.time_result null). Now the split asks the shared time engine to
read the endpoint value on its own: exactly one quarter_year anchor
means the year is inferred by the engine, never computed in hieu_cau.
The digit-year gates (a)/(b)/(c) of E863 are unchanged.

Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc. Today
is fixed at 2026-11-20 through the existing gio_vn.hom_nay hook (the
same hook test_thoi_gian_chung uses). Hangul is written as \\u escapes.

Run: python tests/test_e940_b1_relative_year_quarter.py (from Backend).
"""
import copy
import datetime as _dt
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false",
                   "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.dw import gio_vn as _gv  # noqa: E402
from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 20)
_BG = _dt.datetime(2026, 11, 20, 10, 0, tzinfo=_dt.timezone.utc)
_gv.hom_nay = lambda now=None: _HN


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _via_kh(cau, tk):
    leg = _ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get("thoi_gian")


def _moc(fr):
    return _kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _khoang(whole, tu, den):
    return {"kieu": "khoang", "nguyen_van": whole,
            "tu_nguyen_van": tu, "den_nguyen_van": den}


def _no_composed(fr, cau):
    cc = _hc._chuan(cau)
    bd = _hc._bo_dau(cc)
    stack = [fr]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, str) and k.endswith("_nguyen_van"):
                    if _hc._la_chuoi_con(v, cc, bd) is None:
                        return False
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend(node)
    return True


def _range_is(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to)
          and _no_composed(fr, cau), (fr, m))


def _rejected(name, cau, tg):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, not (isinstance(fr, dict) and fr.get("kieu") == "khoang"
                     and isinstance(m, dict)), (fr, m))


def _via_kh_direct(cau, frame):
    dummy = _ticket({"kieu": "khoang", "nguyen_van": "tu thang 2 den thang 5 nam 2025",
                     "tu_nguyen_van": "thang 2 nam 2025",
                     "den_nguyen_van": "thang 5 nam 2025"})
    leg = _ta.to_legacy_obj(copy.deepcopy(dummy),
                            question="san luong tu thang 2 den thang 5 nam 2025")
    leg["khung"]["thoi_gian"] = frame
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get("thoi_gian")


def _range_is_direct(name, cau, frame, frm, to):
    _kh, fr = _via_kh_direct(cau, frame)
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to)
          and _no_composed(fr, cau), (fr, m))


# --- (a) relative this-year quarters, en / vi / ko ----------------------
_range_is("a en repeated: Q1..Q2 this year",
          "output from Q1 this year to Q2 this year for line A",
          _khoang("from Q1 this year to Q2 this year", "Q1 this year", "Q2 this year"),
          "2026-01-01", "2026-06-30")
_range_is("a en composed: Q1 and Q2 this year (prod shape)",
          "output in Q1 and Q2 this year for line A",
          _khoang("Q1 and Q2 this year", "Q1 this year", "Q2 this year"),
          "2026-01-01", "2026-06-30")
_range_is_direct("a en direct subframes: Q1..Q2 this year",
          "output in Q1 and Q2 this year",
          {"kieu": "khoang", "nguyen_van": "Q1 and Q2 this year",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "Q1 this year"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "Q2 this year"}},
          "2026-01-01", "2026-06-30")
_range_is("a vi repeated: quy 1..quy 2 nam nay",
          "san luong tu quy 1 nam nay den quy 2 nam nay cua line A",
          _khoang("tu quy 1 nam nay den quy 2 nam nay", "quy 1 nam nay", "quy 2 nam nay"),
          "2026-01-01", "2026-06-30")
_range_is("a vi shared year: quy 1..quy 2 nam nay",
          "san luong tu quy 1 den quy 2 nam nay cua line A",
          _khoang("tu quy 1 den quy 2 nam nay", "quy 1 nam nay", "quy 2 nam nay"),
          "2026-01-01", "2026-06-30")
_range_is("a ko repeated: olhae 1..2 bungi",
          "\uc0dd\uc0b0\ub7c9 \uc62c\ud574 1\ubd84\uae30\ubd80\ud130 \uc62c\ud574 2\ubd84\uae30\uae4c\uc9c0",
          _khoang("\uc62c\ud574 1\ubd84\uae30\ubd80\ud130 \uc62c\ud574 2\ubd84\uae30\uae4c\uc9c0", "\uc62c\ud574 1\ubd84\uae30", "\uc62c\ud574 2\ubd84\uae30"),
          "2026-01-01", "2026-06-30")
_range_is("a ko shared year: olhae 1..2 bungi",
          "\uc0dd\uc0b0\ub7c9 \uc62c\ud574 1\ubd84\uae30\ubd80\ud130 2\ubd84\uae30\uae4c\uc9c0",
          _khoang("\uc62c\ud574 1\ubd84\uae30\ubd80\ud130 2\ubd84\uae30\uae4c\uc9c0", "\uc62c\ud574 1\ubd84\uae30", "\uc62c\ud574 2\ubd84\uae30"),
          "2026-01-01", "2026-06-30")

# --- (b) relative last-year quarters ------------------------------------
_range_is("b en: Q1..Q2 last year",
          "output from Q1 last year to Q2 last year for line A",
          _khoang("from Q1 last year to Q2 last year", "Q1 last year", "Q2 last year"),
          "2025-01-01", "2025-06-30")
_range_is("b vi shared year: quy 1..quy 2 nam ngoai",
          "san luong tu quy 1 den quy 2 nam ngoai cua line A",
          _khoang("tu quy 1 den quy 2 nam ngoai", "quy 1 nam ngoai", "quy 2 nam ngoai"),
          "2025-01-01", "2025-06-30")
_range_is("b ko: jaknyeon 1..2 bungi",
          "\uc0dd\uc0b0\ub7c9 \uc791\ub144 1\ubd84\uae30\ubd80\ud130 \uc791\ub144 2\ubd84\uae30\uae4c\uc9c0",
          _khoang("\uc791\ub144 1\ubd84\uae30\ubd80\ud130 \uc791\ub144 2\ubd84\uae30\uae4c\uc9c0", "\uc791\ub144 1\ubd84\uae30", "\uc791\ub144 2\ubd84\uae30"),
          "2025-01-01", "2025-06-30")

# --- (c) digit year: exactly as before ----------------------------------
_range_is("c vi numeric: Q1..Q3 2025",
          "san luong tu quy 1 den quy 3 nam 2025 cua line A",
          _khoang("tu quy 1 den quy 3 nam 2025", "quy 1 nam 2025", "quy 3 nam 2025"),
          "2025-01-01", "2025-09-30")
_kh_c, _fr_c = _via_kh("san luong tu quy 1 den quy 3 nam 2025 cua line A",
                       _ticket(_khoang("tu quy 1 den quy 3 nam 2025", "quy 1 nam 2025", "quy 3 nam 2025")))
check("c vi numeric frame byte-identical to root shape",
      _fr_c == {"kieu": "khoang", "nguyen_van": "tu quy 1 den quy 3 nam 2025",
                "tu": {"kieu": "ngay_ten", "nguyen_van": "quy 1", "nam_nguyen_van": "nam 2025"},
                "den": {"kieu": "ngay_ten", "nguyen_van": "quy 3 nam 2025", "nam_nguyen_van": "nam 2025"}}, _fr_c)
_range_is("c en numeric: Q1..Q3 2025",
          "output from Q1 to Q3 2025 for line A",
          _khoang("from Q1 to Q3 2025", "Q1 2025", "Q3 2025"),
          "2025-01-01", "2025-09-30")
_rejected("c ko numeric split Q3 den still asks back (E863 gate)",
          "1\ubd84\uae30\ubd80\ud130 3\ubd84\uae30\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
          _khoang("1\ubd84\uae30\ubd80\ud130 3\ubd84\uae30\uae4c\uc9c0 2025\ub144", "1\ubd84\uae30 2025\ub144", "3\ubd84\uae30 2025\ub144"))
_rejected("c vi numeric split Q2 tu still asks back (E863 gate)",
          "san luong tu quy 2 den quy 3 nam 2025",
          _khoang("tu quy 2 den quy 3 nam 2025", "quy 2 nam 2025", "quy 3 nam 2025"))
_rejected("c two digit years in question still reject (E863 gate b)",
          "san luong tu quy 1 nam 2024 den quy 3 nam 2025",
          _khoang("tu quy 1 nam 2024 den quy 3 nam 2025", "quy 1 nam 2025", "quy 3 nam 2025"))
_rejected("c token twice still rejects (E863 gate c)",
          "san luong tu thang 2 den thang 5 nam 2025, thang 2 tang manh",
          _khoang("tu thang 2 den thang 5 nam 2025", "thang 2 nam 2025", "thang 5 nam 2025"))

# --- (d) listings still ask back; relative token twice rejects ----------
_rejected("d listing ngay_ten: Q1 and Q3 this year asks back",
          "output in Q1 and Q3 this year for line A",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 this year"})
_rejected("d listing ky_lich: quy 1 va quy 3 nam nay asks back",
          "san luong quy 1 va quy 3 nam nay cua line A",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 3 nam nay"})
_rejected("d relative token twice rejects",
          "output from Q1 this year to Q2 this year, Q1 this year again",
          _khoang("from Q1 this year to Q2 this year", "Q1 this year", "Q2 this year"))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
