# -*- coding: utf-8 -*-
"""KHOAN-E900 (GS E895, E899M1): quarter khoang ranges, vi/en/ko.

(a) The 16 M4 cases on the real path, flat ticket ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc, today
fixed at 2026-11-21: C0 keeps working; Q1 vi/en/ko answer
2025-01-01..2025-09-30; Q2 vi/en/ko answer 2025-10-01..2026-11-21;
Y1/Y2/Y3 vi/en/ko keep the E895 bare-year behaviour
2025-01-01..2026-11-21. One extra line prints the Q2-vi result after
decision_engine._clamp_time_range under the current cut law (the law
itself is unchanged; G2 owns the SP decision).
(b) A lone ngay_ten quarter is its quarter, never the whole year:
verbatim-only 'quy 3 nam 2025', split {token, nam}, and the slash
'quy 4/2025' through the range reader.
(c) No silent wrong answer: an unreadable quarter endpoint (quy 5),
a reversed range, and split Q2/Q3 endpoints through the composed
(_split) guard all ask back, never the whole year. A flat quarter
borrower is different: (C) lends the shared year to any real quarter
token, so a flat Q2/Q3 endpoint answers (the Q1-tu/Q4-den guard
governs the composed path only); Q1-ko den 3bungi needs that loan.
(d) Counter-checks are the suites in the de-bai, run separately.
(e) 'thang 4/2025' and '4/2025' carry no quarter token and keep the
old month reading (April 2025).

Real path, no LLM / MES / DB / Redis. Hangul here is written as \\u escapes.

Run: python tests/test_e900_quarter_range.py (from Backend, python3).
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
from app.planner import decision_engine as _de  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 21)
_BG = _dt.datetime(2026, 11, 21, 12, 0, tzinfo=_dt.timezone.utc)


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


def _khoang_la(name, cau, tg):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, _kt.HoiLai) and getattr(m, "ly_do", None) == "khoang_la", (fr, m))


def _rejected(name, cau, tg):
    # Never answered: the frame is dropped, or doi_moc asks back
    # (khoang_la / khung_dao / khong_ro), never a wrong range.
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, not (isinstance(fr, dict) and fr.get("kieu") == "khoang"
                     and isinstance(m, dict)), (fr, m))


def _rg_is(name, frame, frm, to):
    try:
        rg = _kt._ngay_ten_range(frame, _HN, False)
    except Exception as e:  # noqa: BLE001 - a raising reader still fails the check
        rg = "ERR %s" % type(e).__name__
    check(name, isinstance(rg, tuple) and rg[0].isoformat() == frm
          and rg[1].isoformat() == to, rg)


def _single_is(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "ngay_ten"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


# --- (a) the 16 M4 cases -----------------------------------------------
_range_is("a C0: 3/11..9/11 keeps working",
          "tu 3/11 den 9/11",
          _khoang("tu 3/11 den 9/11", "3/11", "9/11"),
          "2026-11-03", "2026-11-09")
_range_is("a Q1-vi: quy 1..quy 3 nam 2025",
          "tu quy 1 den quy 3 nam 2025",
          _khoang("tu quy 1 den quy 3 nam 2025", "quy 1", "quy 3 nam 2025"),
          "2025-01-01", "2025-09-30")
_range_is("a Q1-en: Q1..Q3 2025",
          "from Q1 to Q3 2025",
          _khoang("from Q1 to Q3 2025", "Q1", "Q3 2025"),
          "2025-01-01", "2025-09-30")
_range_is("a Q1-ko: 2025nyun 1bungi..3bungi",
          "2025\ub144 1\ubd84\uae30\uc5d0\uc11c 3\ubd84\uae30\uae4c\uc9c0",
          _khoang("2025\ub144 1\ubd84\uae30\uc5d0\uc11c 3\ubd84\uae30\uae4c\uc9c0", "2025\ub144 1\ubd84\uae30", "3\ubd84\uae30"),
          "2025-01-01", "2025-09-30")
_range_is("a Q2-vi: quy 4/2025..nay",
          "quy 4/2025 den nay",
          _khoang("quy 4/2025 den nay", "quy 4/2025", "nay"),
          "2025-10-01", "2026-11-21")
_range_is("a Q2-en: Q4 2025..now",
          "Q4 2025 to now",
          _khoang("Q4 2025 to now", "Q4 2025", "now"),
          "2025-10-01", "2026-11-21")
_range_is("a Q2-ko: 2025nyun 4bungi..jigeum",
          "2025\ub144 4\ubd84\uae30\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0",
          _khoang("2025\ub144 4\ubd84\uae30\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "2025\ub144 4\ubd84\uae30", "\uc9c0\uae08"),
          "2025-10-01", "2026-11-21")
_range_is("a Y1-vi: nam 2025..nam 2026",
          "tu nam 2025 den nam 2026",
          _khoang("tu nam 2025 den nam 2026", "nam 2025", "nam 2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y1-en: 2025..2026",
          "from 2025 to 2026",
          _khoang("from 2025 to 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y1-ko: 2025nyun..2026nyun",
          "2025\ub144\uc5d0\uc11c 2026\ub144\uae4c\uc9c0",
          _khoang("2025\ub144\uc5d0\uc11c 2026\ub144\uae4c\uc9c0", "2025\ub144", "2026\ub144"),
          "2025-01-01", "2026-11-21")
_range_is("a Y2-vi: nam 2025 va 2026",
          "nam 2025 va 2026",
          _khoang("nam 2025 va 2026", "nam 2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y2-en: 2025 and 2026",
          "2025 and 2026",
          _khoang("2025 and 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y2-ko: 2025nyun-gwa 2026nyun",
          "2025\ub144\uacfc 2026\ub144",
          _khoang("2025\ub144\uacfc 2026\ub144", "2025\ub144", "2026\ub144"),
          "2025-01-01", "2026-11-21")
_range_is("a Y3-vi: tu 2025 den 2026",
          "tu 2025 den 2026",
          _khoang("tu 2025 den 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y3-en: from 2025 to 2026",
          "from 2025 to 2026",
          _khoang("from 2025 to 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y3-ko: 2025-buteo 2026-kkaji",
          "2025\ubd80\ud130 2026\uae4c\uc9c0",
          _khoang("2025\ubd80\ud130 2026\uae4c\uc9c0", "2025", "2026"),
          "2025-01-01", "2026-11-21")

# One line: the Q2-vi result after the current cut law (unchanged).
_q2kh, _q2fr = _via_kh("quy 4/2025 den nay",
                      _ticket(_khoang("quy 4/2025 den nay", "quy 4/2025", "nay")))
_q2m = _moc(_q2fr)
if isinstance(_q2m, dict):
    _q2plan = {"entity": "production",
               "filters": {"from": _q2m.get("from"), "to": _q2m.get("to")}}
    _q2clamped = _de._clamp_time_range(_q2plan)
    check("a CLAMP Q2-vi: cut law runs and returns a range",
          isinstance(_q2clamped, dict)
          and isinstance(_q2clamped.get("filters"), dict)
          and _q2clamped["filters"].get("from") and _q2clamped["filters"].get("to"),
          _q2clamped)
    print("CLAMP Q2-vi: %s..%s -> %s..%s (range_clamped=%s)"
          % (_q2m.get("from"), _q2m.get("to"),
             _q2clamped["filters"].get("from"), _q2clamped["filters"].get("to"),
             _q2clamped.get("range_clamped")))
else:
    check("a CLAMP Q2-vi: cut law runs and returns a range", False, _q2m)


# --- (b) a lone quarter is its quarter, never the whole year -----------
_rg_is("b verbatim: 'quy 3 nam 2025' alone is Q3",
       {"kieu": "ngay_ten", "nguyen_van": "quy 3 nam 2025"},
       "2025-07-01", "2025-09-30")
_rg_is("b split: {quy 3, nam 2025} is Q3",
       {"kieu": "ngay_ten", "nguyen_van": "quy 3", "nam_nguyen_van": "nam 2025"},
       "2025-07-01", "2025-09-30")
_rg_is("b slash verbatim: 'quy 4/2025' is Q4",
       {"kieu": "ngay_ten", "nguyen_van": "quy 4/2025"},
       "2025-10-01", "2025-12-31")
_rg_is("b slash split: {quy 4, 2025} is Q4",
       {"kieu": "ngay_ten", "nguyen_van": "quy 4", "nam_nguyen_van": "2025"},
       "2025-10-01", "2025-12-31")
_rg_is("b ko split: {3bungi, 2025nyun} is Q3",
       {"kieu": "ngay_ten", "nguyen_van": "3\ubd84\uae30", "nam_nguyen_van": "2025\ub144"},
       "2025-07-01", "2025-09-30")
_rg_is("b en split: {Q3, 2025} is Q3",
       {"kieu": "ngay_ten", "nguyen_van": "Q3", "nam_nguyen_van": "2025"},
       "2025-07-01", "2025-09-30")
# A lone verbatim quarter asks back on the E856 list path (base
# behaviour); the acceptance is base-or-correct, never the whole year.
def _single_not_whole_year(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    answered = (isinstance(fr, dict) and fr.get("kieu") in ("ngay_ten", "khoang")
                and isinstance(m, dict))
    check(name, (not answered) or (m.get("from"), m.get("to")) == (frm, to), (fr, m))


_single_not_whole_year("b single full path: 'quy 3 nam 2025' alone is Q3 or asks back, never the whole year",
                       "san luong quy 3 nam 2025",
                       {"kieu": "ngay_ten", "nguyen_van": "quy 3 nam 2025"},
                       "2025-07-01", "2025-09-30")
_single_is("b single split full path: {quy 3, nam 2025} alone is Q3",
           "san luong quy 3 nam 2025",
           {"kieu": "ngay_ten", "nguyen_van": "quy 3", "nam_nguyen_van": "nam 2025"},
           "2025-07-01", "2025-09-30")

# --- (e) no quarter token: slash keeps the old month reading ------------
_rg_is("e 'thang 4/2025' is April 2025",
       {"kieu": "ngay_ten", "nguyen_van": "thang 4/2025"},
       "2025-04-01", "2025-04-30")
_rg_is("e '4/2025' is April 2025",
       {"kieu": "ngay_ten", "nguyen_van": "4/2025"},
       "2025-04-01", "2025-04-30")
_range_is("e vi flat: thang 4/2025..thang 5/2025",
          "san luong tu thang 4/2025 den thang 5/2025",
          _khoang("tu thang 4/2025 den thang 5/2025", "thang 4/2025", "thang 5/2025"),
          "2025-04-01", "2025-05-31")

# --- (c) no silent wrong answer -----------------------------------------
_khoang_la("c flat: quy 1..quy 2 with no year asks back",
           "tu quy 1 den quy 2",
           _khoang("tu quy 1 den quy 2", "quy 1", "quy 2"))
_khoang_la("c flat: quy 1..quy 5 nam 2025 asks back (no Q5)",
           "san luong tu quy 1 den quy 5 nam 2025",
           _khoang("tu quy 1 den quy 5 nam 2025", "quy 1", "quy 5 nam 2025"))
_rejected("c composed: quy 5 nam 2025 as den asks back (no Q5)",
          "san luong tu quy 1 den quy 5 nam 2025",
          _khoang("tu quy 1 den quy 5 nam 2025", "quy 1 nam 2025", "quy 5 nam 2025"))
_rejected("c reversed: Q3 2025..Q1 2025 never answers",
          "san luong tu quy 3 nam 2025 den quy 1 nam 2025",
          _khoang("tu quy 3 nam 2025 den quy 1 nam 2025", "quy 3 nam 2025", "quy 1 nam 2025"))
_rejected("c composed: split Q2 as tu asks back (E863 guard)",
          "san luong tu quy 2 den quy 3 nam 2025",
          _khoang("tu quy 2 den quy 3 nam 2025", "quy 2 nam 2025", "quy 3 nam 2025"))
_rejected("c composed ko: split Q3 as den asks back (E863 guard)",
          "1\ubd84\uae30\ubd80\ud130 3\ubd84\uae30\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
          _khoang("1\ubd84\uae30\ubd80\ud130 3\ubd84\uae30\uae4c\uc9c0 2025\ub144", "1\ubd84\uae30 2025\ub144", "3\ubd84\uae30 2025\ub144"))
_range_is("c flat: Q3 2025..Q4 answers (borrowed year, true bound)",
          "san luong tu quy 3 nam 2025 den quy 4",
          _khoang("tu quy 3 nam 2025 den quy 4", "quy 3 nam 2025", "quy 4"),
          "2025-07-01", "2025-12-31")
_range_is("c flat: Q2..Q3 2025 answers (borrowed year)",
          "san luong tu quy 2 den quy 3 nam 2025",
          _khoang("tu quy 2 den quy 3 nam 2025", "quy 2", "quy 3 nam 2025"),
          "2025-04-01", "2025-09-30")

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
