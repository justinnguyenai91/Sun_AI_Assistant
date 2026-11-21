# -*- coding: utf-8 -*-
"""KHOAN-E863 (GS E863): C1 accepts a composed khoang endpoint when each
part is a substring of the question.

A khoang endpoint whose value is a period token plus a year (e.g. tu
'thang 2 nam 2025') is not itself a substring of the question 'san luong
tu thang 2 den thang 5 nam 2025', so kiem_khung used to drop the whole
frame. C1 splits the endpoint and keeps it only when (a) token and year
are each a substring, (b) the question carries exactly one year phrase
and it lies after the range's last period token, (c) the token occurs
exactly once. Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc, today
fixed at 2026-11-20. Hangul here is written as \\u escapes.

Run: python tests/test_e863_c1_composed_endpoint.py (from Backend, python3).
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


from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 20)
_BG = _dt.datetime(2026, 11, 20, 10, 0, tzinfo=_dt.timezone.utc)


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
    # No *_nguyen_van field in the kept frame may hold a composed string:
    # every kept verbatim value must itself occur in the question.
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
    # Dropped, asked back, or kept but unanswerable: never an answered khoang.
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, not (isinstance(fr, dict) and fr.get("kieu") == "khoang"
                     and isinstance(m, dict)), (fr, m))


def _via_kh_direct(cau, frame):
    # A hand-built LLM-shaped khoang frame (subframes, not ticket strings):
    # borrow a leg from a dummy ticket built for its own question, then
    # swap in the frame under test.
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

# --- (a) month endpoints, vi / en / ko ---------------------------------
_range_is("a vi month: Feb..May 2025",
          "san luong tu thang 2 den thang 5 nam 2025 cua line A",
          _khoang("tu thang 2 den thang 5 nam 2025", "thang 2 nam 2025", "thang 5 nam 2025"),
          "2025-02-01", "2025-05-31")
_range_is("a en month: February..May 2025",
          "output from February to May 2025 for line A",
          _khoang("from February to May 2025", "February 2025", "May 2025"),
          "2025-02-01", "2025-05-31")
_range_is("a ko month: 2wol..5wol 2025",
          "2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
          _khoang("2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0 2025\ub144", "2\uc6d4 2025\ub144", "5\uc6d4 2025\ub144"),
          "2025-02-01", "2025-05-31")

# --- (b) quarter endpoints, vi / en / ko -------------------------------
_range_is("b vi quarter: Q1..Q3 2025",
          "san luong tu quy 1 den quy 3 nam 2025 cua line A",
          _khoang("tu quy 1 den quy 3 nam 2025", "quy 1 nam 2025", "quy 3 nam 2025"),
          "2025-01-01", "2025-09-30")
_range_is("b en quarter: Q1..Q3 2025",
          "output from Q1 to Q3 2025 for line A",
          _khoang("from Q1 to Q3 2025", "Q1 2025", "Q3 2025"),
          "2025-01-01", "2025-09-30")
# A split quarter reads as the whole year (E856 V2), so a split den that is
# not Q4 asks back: 3bungi would end 2025-12-31, not 2025-09-30. Only the
# bounds that coincide with the year (Q1 as tu, Q4 as den) are kept.
_rejected("b ko quarter: 1bungi..3bungi 2025 asks back (split Q3 den)",
          "1\ubd84\uae30\ubd80\ud130 3\ubd84\uae30\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
          _khoang("1\ubd84\uae30\ubd80\ud130 3\ubd84\uae30\uae4c\uc9c0 2025\ub144", "1\ubd84\uae30 2025\ub144", "3\ubd84\uae30 2025\ub144"))
_range_is("b ko quarter: 1bungi..4bungi 2025",
          "1\ubd84\uae30\ubd80\ud130 4\ubd84\uae30\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
          _khoang("1\ubd84\uae30\ubd80\ud130 4\ubd84\uae30\uae4c\uc9c0 2025\ub144", "1\ubd84\uae30 2025\ub144", "4\ubd84\uae30 2025\ub144"),
          "2025-01-01", "2025-12-31")

# --- (c) day endpoints, vi / en / ko -----------------------------------
_range_is("c vi day: 3/2..7/2/2025",
          "san luong tu 3/2 den 7/2/2025 cua line A",
          _khoang("tu 3/2 den 7/2/2025", "3/2/2025", "7/2/2025"),
          "2025-02-03", "2025-02-07")
_range_is("c en day: February 3..7, 2025",
          "output from February 3 to February 7, 2025",
          _khoang("from February 3 to February 7, 2025", "February 3, 2025", "February 7, 2025"),
          "2025-02-03", "2025-02-07")
_range_is("c ko day: 2wol 3il..7il 2025",
          "2\uc6d4 3\uc77c\ubd80\ud130 2\uc6d4 7\uc77c\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
          _khoang("2\uc6d4 3\uc77c\ubd80\ud130 2\uc6d4 7\uc77c\uae4c\uc9c0 2025\ub144", "2\uc6d4 3\uc77c 2025\ub144", "2\uc6d4 7\uc77c 2025\ub144"),
          "2025-02-03", "2025-02-07")

# --- (d) hand-built LLM-shaped frames (subframes, no ticket strings) ----
_range_is_direct("d direct quarter subframes: Q1..Q3 2025",
          "san luong tu quy 1 den quy 3 nam 2025",
          {"kieu": "khoang", "nguyen_van": "tu quy 1 den quy 3 nam 2025",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "quy 1 nam 2025"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "quy 3 nam 2025"}},
          "2025-01-01", "2025-09-30")
_range_is_direct("d direct month split fields: Feb..May 2025",
          "san luong tu thang 2 den thang 5 nam 2025",
          {"kieu": "khoang", "nguyen_van": "tu thang 2 den thang 5 nam 2025",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "thang 2 nam 2025",
                  "thang_nguyen_van": "thang 2", "nam_nguyen_van": "nam 2025"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "thang 5 nam 2025",
                   "thang_nguyen_van": "thang 5", "nam_nguyen_van": "nam 2025"}},
          "2025-02-01", "2025-05-31")

# --- (e) guard: a contiguous relative khoang is untouched ---------------
_range_is("e guard: last week..this week still works",
          "san luong tu tuan truoc den tuan nay",
          _khoang("tu tuan truoc den tuan nay", "tuan truoc", "tuan nay"),
          "2026-11-09", "2026-11-20")

# --- (f) every condition failing still rejects, never answers wrong -----
_rejected("f two years: tu year 2025 but question has 2024 and 2025",
          "san luong tu thang 2 nam 2024 den thang 5 nam 2025",
          _khoang("tu thang 2 nam 2024 den thang 5 nam 2025", "thang 2 nam 2025", "thang 5 nam 2025"))
_rejected("f wrong year: tu 2023 not in question",
          "san luong tu thang 2 den thang 5 nam 2025",
          _khoang("tu thang 2 den thang 5 nam 2025", "thang 2 nam 2023", "thang 5 nam 2025"))
_rejected("f token absent: thang 9 not in question",
          "san luong tu thang 2 den thang 5 nam 2025",
          _khoang("tu thang 2 den thang 5 nam 2025", "thang 9 nam 2025", "thang 5 nam 2025"))
_rejected("f token twice: thang 2 occurs twice",
          "san luong tu thang 2 den thang 5 nam 2025, thang 2 tang manh",
          _khoang("tu thang 2 den thang 5 nam 2025", "thang 2 nam 2025", "thang 5 nam 2025"))
_rejected("f no year in question",
          "san luong tu thang 2 den thang 5",
          _khoang("tu thang 2 den thang 5", "thang 2 nam 2025", "thang 5 nam 2025"))
_rejected("f reversed range: May..Feb 2025 is never answered",
          "san luong tu thang 5 den thang 2 nam 2025",
          _khoang("tu thang 5 den thang 2 nam 2025", "thang 5 nam 2025", "thang 2 nam 2025"))
_rejected("f quarter tu Q2 asks back: split Q2 would start 2025-01-01, not 2025-04-01",
          "san luong tu quy 2 den quy 3 nam 2025",
          _khoang("tu quy 2 den quy 3 nam 2025", "quy 2 nam 2025", "quy 3 nam 2025"))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
