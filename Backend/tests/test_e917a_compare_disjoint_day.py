# -*- coding: utf-8 -*-
"""KHOAN-E917A (GS E916 (A)): comparison and disjoint-day tickets ask back.

A ngay_ten ticket naming two periods joined by a comparison connector
(vi 'so voi' / 'so sanh', en 'vs' / 'versus' / 'compared', ko
'd-a-e-bi' / 'bi-gyo') is two separate numbers, never one khoang (H66),
and a ticket naming >= 2 distinct days joined as a list is two separate
days, never one day and never the whole month. Tickets are hand-written
from ticket_schema.py (no LLM); the path is the real one, to_legacy_obj
-> hieu_cau.kiem_khung(leg, cau, {}) -> doi_moc, at a fixed today,
2026-11-20 (the M3 probe date). 0 LLM / MES / DB / Redis.

V2 (B64): V1 read the days with a private reader inside ticket_adapter
and dodged guard B64-0; this round the reading lives in the time reader
only. Comparison connectors come from compare_connectors in
time_expressions.yaml and are checked by is_compare_gap; disjoint days
are checked by is_disjoint_day_list on the reader's own day elements
(the yaml day_month patterns read a second slash day after a list word,
and a bare Korean day after a list join is rebuilt from the day just
before it). ticket_adapter only calls the two helpers, and adds no
pattern of its own. A timing gate at the end (not counted in the 29)
checks the new shapes stay linear: a 20000-repeat attack string and
a guard-length string must each finish in under 1s.

Controls: consecutive quarters/months joined by a plain list word still
merge into one khoang (H34, E900/E914); a single period stays; a range
marker still makes a khoang; 'voi' alone is a list word, not a comparison.

Run: python tests/test_e917a_compare_disjoint_day.py (from Backend, python3).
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
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.planner.time_expressions import is_compare_gap, is_disjoint_day_list  # noqa: E402


_HN = _dt.date(2026, 11, 20)
_BG = _dt.datetime(2026, 11, 20, 10, 0, tzinfo=_dt.timezone.utc)


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _via_kh(cau, tk):
    leg = ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get("thoi_gian")


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _ask_back(name, cau, tg):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khong_ro"
          and fr.get("nguyen_van") == tg.get("nguyen_van")
          and isinstance(m, kt.HoiLai) and m.ly_do == "kieu_la", (fr, m))


def _range_is(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


def _single_is(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "ngay_ten"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


# --- (1) comparison: two periods, never one khoang -----------------------
_ask_back("cmp vi: T9 so voi T8 -> khong_ro (S2 dot17)",
          "san luong thang 9 so voi thang 8 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 9 so voi thang 8 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("cmp vi: Q3 so voi Q4 -> khong_ro",
          "san luong quy 3 so voi quy 4 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 3 so voi quy 4 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("cmp vi: T9 so sanh voi T8 -> khong_ro",
          "san luong thang 9 so sanh voi thang 8 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 9 so sanh voi thang 8 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("cmp vi B: thang field carries the comparison -> khong_ro",
          "san luong thang 9 so voi thang 8 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 9 so voi thang 8 nam 2026",
           "thang_nguyen_van": "thang 9 so voi thang 8", "nam_nguyen_van": "nam 2026"})
_ask_back("cmp en: September versus August -> khong_ro",
          "output in September versus August 2026",
          {"kieu": "ngay_ten", "nguyen_van": "September versus August 2026",
           "nam_nguyen_van": "2026"})
_ask_back("cmp en: Q3 vs Q4 -> khong_ro",
          "output Q3 vs Q4 2026",
          {"kieu": "ngay_ten", "nguyen_van": "Q3 vs Q4 2026",
           "nam_nguyen_van": "2026"})
_ask_back("cmp en: Q3 compared to Q4 -> khong_ro",
          "output Q3 compared to Q4 2026",
          {"kieu": "ngay_ten", "nguyen_van": "Q3 compared to Q4 2026",
           "nam_nguyen_van": "2026"})
_ask_back("cmp en: August compared with September -> khong_ro",
          "output in August compared with September 2026",
          {"kieu": "ngay_ten", "nguyen_van": "August compared with September 2026",
           "nam_nguyen_van": "2026"})
_ask_back("cmp ko: 9-wol dae-bi 8-wol -> khong_ro",
          "2026\ub144 9\uc6d4 \ub300\ube44 8\uc6d4 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 9\uc6d4 \ub300\ube44 8\uc6d4",
           "nam_nguyen_van": "2026\ub144"})
_ask_back("cmp ko: trailing bi-gyo after 3/4-bungi -> khong_ro",
          "2026\ub144 3\ubd84\uae30\uc640 4\ubd84\uae30 \ube44\uad50 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 3\ubd84\uae30\uc640 4\ubd84\uae30 \ube44\uad50",
           "nam_nguyen_van": "2026\ub144"})

# --- (2) disjoint days: two days, never one day / the whole month --------
_ask_back("day vi: 1/9 va 15/9 -> khong_ro (S2)",
          "san luong ngay 1/9 va 15/9 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 va 15/9 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("day vi: ngay 1 thang 9 va ngay 15 thang 9 -> khong_ro",
          "san luong ngay 1 thang 9 va ngay 15 thang 9 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "ngay 1 thang 9 va ngay 15 thang 9 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("day vi: consecutive days 1/9 va 2/9 still ask back",
          "san luong ngay 1/9 va 2/9 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 va 2/9 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("day en: September 1 and September 15 -> khong_ro (S2)",
          "output September 1 and September 15 2026",
          {"kieu": "ngay_ten", "nguyen_van": "September 1 and September 15 2026",
           "nam_nguyen_van": "2026"})
_ask_back("day en: 1 September and 15 September -> khong_ro",
          "output 1 September and 15 September 2026",
          {"kieu": "ngay_ten", "nguyen_van": "1 September and 15 September 2026",
           "nam_nguyen_van": "2026"})
_ask_back("day ko: 9-wol 1-il-gwa 9-wol 15-il -> khong_ro (S2)",
          "2026\ub144 9\uc6d4 1\uc77c\uacfc 9\uc6d4 15\uc77c \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 9\uc6d4 1\uc77c\uacfc 9\uc6d4 15\uc77c",
           "nam_nguyen_van": "2026\ub144"})
_ask_back("day ko: shared month, bare 15-il -> khong_ro",
          "2026\ub144 9\uc6d4 1\uc77c \ubc0f 15\uc77c \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 9\uc6d4 1\uc77c \ubc0f 15\uc77c",
           "nam_nguyen_van": "2026\ub144"})
_ask_back("day vi B: thang field carries the day list -> khong_ro",
          "san luong ngay 1/9 va 15/9 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 va 15/9 nam 2026",
           "thang_nguyen_van": "1/9 va 15/9", "nam_nguyen_van": "nam 2026"})

# --- (3) controls: consecutive lists still merge, singles stay -----------
_range_is("ctl vi: T7 va T8 still merge -> 2026-07-01..08-31",
          "san luong thang 7 va thang 8 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 7 va thang 8 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-07-01", "2026-08-31")
_range_is("ctl vi: Q1 va Q2 still merge -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 1 va quy 2 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-01-01", "2026-06-30")
_range_is("ctl vi: Q3 voi Q4 ('voi' is a list word, not a comparison) -> 2025-07-01..12-31",
          "san luong quy 3 voi quy 4 nam 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quy 3 voi quy 4 nam 2025",
           "nam_nguyen_van": "nam 2025"}, "2025-07-01", "2025-12-31")
_range_is("ctl vi: thang 2 den thang 5 still a khoang",
          "san luong thang 2 den thang 5 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 2 den thang 5 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-02-01", "2026-05-31")
_single_is("ctl vi: single month stays -> 2026-09-01..09-30",
           "san luong thang 9 nam 2026",
           {"kieu": "ngay_ten", "nguyen_van": "thang 9 nam 2026",
            "nam_nguyen_van": "nam 2026"}, "2026-09-01", "2026-09-30")
_single_is("ctl vi: single day stays -> 2026-09-01..09-01",
           "san luong ngay 1/9 nam 2026",
           {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 nam 2026",
            "nam_nguyen_van": "nam 2026"}, "2026-09-01", "2026-09-01")
_single_is("ctl (C) V3: 1/9 and 15/9 tới 20/9 range head is not a 2nd disjoint day -> first day 2026-09-01",
          "san luong ngay 1/9 and 15/9 tới 20/9 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 and 15/9 tới 20/9 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-09-01", "2026-09-01")

_single_is("ctl en: single ISO day stays -> 2026-09-01..09-01",
           "output 2026-09-01",
           {"kieu": "ngay_ten", "nguyen_van": "2026-09-01",
            "nam_nguyen_van": "2026"}, "2026-09-01", "2026-09-01")
# NOTE: a month-name single day ('September 1 2026') reads as the whole
# month on the base engine (09-01..09-30); that is pre-existing engine
# behaviour outside this lane's owned files, so no case asserts it here.
# The day-list fix still asks back for that form, which is the safe side.
_ask_back("ctl vi: disjoint months still ask back (E856 anchor)",
          "san luong thang 2 va thang 5 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 2 va thang 5 nam 2026",
           "nam_nguyen_van": "nam 2026"})

# --- the ticket fields alone decide: no question needed ------------------
_fr = ta._legacy_thoi_gian(
    {"kieu": "ngay_ten", "nguyen_van": "thang 9 so voi thang 8 nam 2026",
     "nam_nguyen_van": "nam 2026"}, ta._ontology_doc())
_m = _moc(_fr)
check("no-question: comparison asks back without any question",
      isinstance(_fr, dict) and _fr.get("kieu") == "khong_ro"
      and isinstance(_m, kt.HoiLai) and _m.ly_do == "kieu_la", (_fr, _m))
_fr2 = ta._legacy_thoi_gian(
    {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 va 15/9 nam 2026",
     "nam_nguyen_van": "nam 2026"}, ta._ontology_doc())
_m2 = _moc(_fr2)
check("no-question: day list asks back without any question",
      isinstance(_fr2, dict) and _fr2.get("kieu") == "khong_ro"
      and isinstance(_m2, kt.HoiLai) and _m2.ly_do == "kieu_la", (_fr2, _m2))
# ReDoS gate (not counted in the 28): the new reader shapes must stay
# linear. A 20000-repeat attack string (past the 2000-char scan guard,
# so the helper regexes do the work) and a guard-length string (which the
# yaml day patterns really scan) must each finish in under 1s.
import time as _time

_redos = [
    ("long vi day list", "ngay 1/9 va " * 20000),
    ("long ko bare day", "2026\ub144 9\uc6d4 1\uc77c \ubc0f 15\uc77c " * 20000),
    ("long compare", "so " * 20000 + "voi thang 8 nam 2026"),
    ("guard vi day list", "va 15/9 " * 200),
    ("guard ko bare day", "2026\ub144 9\uc6d4 1\uc77c \ubc0f 15\uc77c " * 100),
]
for _name, _s in _redos:
    _t0 = _time.perf_counter()
    is_disjoint_day_list(_s, _HN)
    is_compare_gap(_s)
    _dt = _time.perf_counter() - _t0
    print("REDOS %s: %.3fs len=%d" % (_name, _dt, len(_s)))
    if _dt >= 1.0:
        fails += 1
        print("SAI redos qua 1s: %s %.3fs" % (_name, _dt))




print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
