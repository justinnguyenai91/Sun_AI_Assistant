# -*- coding: utf-8 -*-
"""KHOAN-E940-A1Q (GS E940 (i) A1, GS E944): listed contiguous quarters.

Law (docs/kho-du-lieu-MES.md:132, H34): two or more listed quarters that
are contiguous in real dates merge into ONE khoang from the first
quarter's first day to the last quarter's last day (so 'Q3 and Q4 2026'
is 2026-07-01..2026-12-31, never two periods and never an ask-back);
listing disjoint quarters asks back (:134 splits by quarter only for a
'per quarter' ask). This holds for ngay_ten and ky_lich tickets alike,
for digit years and for a relative year the shared time engine reads,
and across a year boundary (Q4 2025 + Q1 2026, GS E944: adjacency is by
real dates, previous end + 1 day == next start). Listed quarters with
no year anywhere still ask back (E856 V4), a comparison ticket keeps
the C1 behavior. GS E950 A1Q3: listed contiguous months on a ky_lich
ticket now merge like quarters (case (c) below); listed months on a
ngay_ten ticket were already merged.

Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc. Today is
fixed at 2026-12-31 through the existing gio_vn.hom_nay hook (the last
day of the year in the cases, so the open-period cut at the endpoints
cannot shorten a 2026 quarter). Hangul is written as \\u escapes.

Run: python tests/test_e940_a1q_contiguous_quarters.py (from Backend).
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
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 12, 31)
_BG = _dt.datetime(2026, 12, 31, 10, 0, tzinfo=_dt.timezone.utc)
_gv.hom_nay = lambda now=None: _HN


def _ticket(tg, chia=None):
    tk = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
          "thoi_gian": tg}
    if chia:
        tk["chia_theo"] = chia
    return tk


def _via_kh(cau, tk):
    leg = ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return leg, None, None
    return leg, kh, kh.get("thoi_gian")


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _range_is(name, cau, tg, frm, to):
    _leg, _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


def _ask_back(name, cau, tg):
    _leg, _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khong_ro"
          and isinstance(m, kt.HoiLai) and m.ly_do == "kieu_la", (fr, m))


# --- (a) Q1 + Q2 2026, ngay_ten and ky_lich, vi/en/ko -------------------
_range_is("a vi ngay_ten: Q1+Q2 2026 -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 1 va quy 2 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-01-01", "2026-06-30")
_range_is("a en ngay_ten: Q1+Q2 2026 -> 2026-01-01..06-30",
          "output for Q1 and Q2 2026",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q2 2026",
           "nam_nguyen_van": "2026"}, "2026-01-01", "2026-06-30")
_range_is("a ko ngay_ten: Q1+Q2 2026 -> 2026-01-01..06-30",
          "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30",
           "nam_nguyen_van": "2026\ub144"}, "2026-01-01", "2026-06-30")
_range_is("a vi ky_lich: Q1+Q2 2026 -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2 nam 2026"},
          "2026-01-01", "2026-06-30")
_range_is("a en ky_lich: Q1+Q2 2026 -> 2026-01-01..06-30",
          "output for Q1 and Q2 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 and Q2 2026"},
          "2026-01-01", "2026-06-30")
_range_is("a ko ky_lich: Q1+Q2 2026 -> 2026-01-01..06-30",
          "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30"},
          "2026-01-01", "2026-06-30")
# Relative year ('this year' at the fixed today 2026-12-31 is 2026): the
# adapter-level merge must survive kiem_khung on the real path (B1).
_range_is("a vi ngay_ten relative: Q1+Q2 nam nay -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam nay",
          {"kieu": "ngay_ten", "nguyen_van": "quy 1 va quy 2 nam nay",
           "nam_nguyen_van": "nam nay"}, "2026-01-01", "2026-06-30")
_range_is("a vi ky_lich relative: Q1+Q2 nam nay -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam nay",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2 nam nay"},
          "2026-01-01", "2026-06-30")
# group_by: a ticket asking to split by quarter keeps group_by quarter
# on the merged khoang (the dimension rides chia_theo, untouched here).
_leg_gb, _kh_gb, _fr_gb = _via_kh(
    "san luong quy 1 va quy 2 nam 2026 theo quy",
    _ticket({"kieu": "ngay_ten", "nguyen_van": "quy 1 va quy 2 nam 2026",
             "nam_nguyen_van": "nam 2026"}, chia=["quarter"]))
check("a group_by: merged khoang keeps group_by quarter",
      isinstance(_fr_gb, dict) and _fr_gb.get("kieu") == "khoang"
      and (_leg_gb.get("args") or {}).get("group_by") == ["quarter"],
      (_leg_gb.get("args"), _fr_gb))

# --- (b) Q3 + Q4 and a three-quarter run --------------------------------
_range_is("b vi ngay_ten: Q3+Q4 2026 -> 2026-07-01..12-31",
          "san luong quy 3 va quy 4 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 3 va quy 4 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-07-01", "2026-12-31")
_range_is("b vi ky_lich: Q3+Q4 2026 -> 2026-07-01..12-31",
          "san luong quy 3 va quy 4 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 3 va quy 4 nam 2026"},
          "2026-07-01", "2026-12-31")
_range_is("b vi ngay_ten: Q1+Q2+Q3 2026 -> 2026-01-01..09-30",
          "san luong quy 1, quy 2 va quy 3 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 1, quy 2 va quy 3 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-01-01", "2026-09-30")
_range_is("b vi ky_lich: Q1+Q2+Q3 2026 -> 2026-01-01..09-30",
          "san luong quy 1, quy 2 va quy 3 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1, quy 2 va quy 3 nam 2026"},
          "2026-01-01", "2026-09-30")

# --- (c) edges: disjoint / no year ask back; cross-year merges ----------
_ask_back("c vi ngay_ten: Q1+Q3 2026 -> khong_ro",
          "san luong quy 1 va quy 3 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 1 va quy 3 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("c en ngay_ten: Q1+Q3 2026 -> khong_ro",
          "output for Q1 and Q3 2026",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 2026",
           "nam_nguyen_van": "2026"})
_ask_back("c ko ngay_ten: Q1+Q3 2026 -> khong_ro",
          "2026\ub144 1\ubd84\uae30\uc640 3\ubd84\uae30 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 1\ubd84\uae30\uc640 3\ubd84\uae30",
           "nam_nguyen_van": "2026\ub144"})
_ask_back("c vi ky_lich: Q1+Q3 2026 -> khong_ro",
          "san luong quy 1 va quy 3 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 3 nam 2026"})
_ask_back("c vi ngay_ten: Q1+Q2 no year -> khong_ro",
          "san luong quy 1 va quy 2",
          {"kieu": "ngay_ten", "nguyen_van": "quy 1 va quy 2"})
_ask_back("c vi ky_lich: Q1+Q2 no year -> khong_ro",
          "san luong quy 1 va quy 2",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2"})
_range_is("c vi ngay_ten: Q4 2025 + Q1 2026 -> 2025-10-01..2026-03-31 (GS E944)",
          "san luong quy 4 nam 2025 va quy 1 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "quy 4 nam 2025 va quy 1 nam 2026"},
          "2025-10-01", "2026-03-31")
_range_is("c en ngay_ten: Q4 2025 + Q1 2026 -> 2025-10-01..2026-03-31 (GS E944)",
          "output for Q4 2025 and Q1 2026",
          {"kieu": "ngay_ten", "nguyen_van": "Q4 2025 and Q1 2026"},
          "2025-10-01", "2026-03-31")
_range_is("c vi ky_lich thang: T2+T3 listed months on ky_lich -> 2026-02-01..03-31 (GS E950 A1Q3)",
          "san luong thang 2 va thang 3 nam 2026",
          {"kieu": "ky_lich", "don_vi": "thang", "nguyen_van": "thang 2 va thang 3 nam 2026"},
          "2026-02-01", "2026-03-31")

# --- (d) months and the C1 comparison behavior are unchanged -----------
_range_is("d vi ngay_ten: T7+T8 2025 -> 2025-07-01..08-31 as root",
          "san luong thang 7 va thang 8 nam 2025",
          {"kieu": "ngay_ten", "nguyen_van": "thang 7 va thang 8 nam 2025",
           "nam_nguyen_van": "nam 2025"}, "2025-07-01", "2025-08-31")
_ask_back("d vi C1: thang 9 so voi thang 6 -> khong_ro as root",
          "san luong thang 9 so voi thang 6",
          {"kieu": "khoang", "nguyen_van": "thang 9 so voi thang 6",
           "tu_nguyen_van": "thang 6", "den_nguyen_van": "thang 9"})
_ask_back("d vi C1: Q3 so voi Q1 2026 -> khong_ro as root",
          "san luong Q3 so voi Q1 2026",
          {"kieu": "khoang", "nguyen_van": "Q3 so voi Q1 2026",
           "tu_nguyen_van": "Q1 2026", "den_nguyen_van": "Q3 2026"})

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
