# -*- coding: utf-8 -*-
"""KHOAN-E940-A1Q3 (GS E950, follow-up of A1Q/A1Q2): listed contiguous
months and years.

Law (docs/kho-du-lieu-MES.md, section 'Hai ky noi bang "va"', H34):
'Q3 va Q4', 'quy 3 va quy 4', 'thang 7 va thang 8' are ONE contiguous
range, never split and never an ask-back; two periods that are not
contiguous are not merged. GS E950: the quarter-only limit of E940/E944
was a round scope, not the law, so listed contiguous months on a
ky_lich ticket merge like quarters, by real dates (the previous
period's last day + 1 day == the next period's first day, so December
2025 joins January 2026). Listed contiguous years merge the same way
through the same shared merge, and with no split context the merged
years ticket splits by the unit asked (group_by year, H34); a ticket
carrying its own split keeps it. A separate year field carrying more
than one year, or each period carrying its own year in the phrase,
gives each endpoint its own year (3b). Disjoint lists, a comparison
ticket and a list with no year keep the root behavior (ask back).

Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc. Today is
fixed at 2026-12-31 through the existing gio_vn.hom_nay hook, as in
test_e940. Hangul is written as \\u escapes.

Run: python tests/test_e940_a1q3_months_years.py (from Backend).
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


def _range_is(name, cau, tg, frm, to, chia=None):
    _leg, _kh, fr = _via_kh(cau, _ticket(tg, chia))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))
    return _leg


def _ask_back(name, cau, tg):
    _leg, _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khong_ro"
          and isinstance(m, kt.HoiLai) and m.ly_do == "kieu_la", (fr, m))

# --- (a) months 7+8 2026, ky_lich and ngay_ten, year in the phrase / ---
# --- in its own field / in both, vi/en/ko ------------------------------
for _kieu, _extra in (("ngay_ten", {}), ("ky_lich", {"don_vi": "thang"})):
    _range_is("a vi %s nam-trong-cum: T7+T8 -> 2026-07-01..08-31" % _kieu,
              "san luong thang 7 va thang 8 nam 2026",
              dict(_extra, kieu=_kieu, nguyen_van="thang 7 va thang 8 nam 2026"),
              "2026-07-01", "2026-08-31")
    _range_is("a vi %s nam-rieng: T7+T8 -> 2026-07-01..08-31" % _kieu,
              "san luong thang 7 va thang 8 nam 2026",
              dict(_extra, kieu=_kieu, nguyen_van="thang 7 va thang 8",
                   nam_nguyen_van="nam 2026"),
              "2026-07-01", "2026-08-31")
    _range_is("a vi %s ca-hai: T7+T8 -> 2026-07-01..08-31" % _kieu,
              "san luong thang 7 va thang 8 nam 2026",
              dict(_extra, kieu=_kieu, nguyen_van="thang 7 va thang 8 nam 2026",
                   nam_nguyen_van="nam 2026"),
              "2026-07-01", "2026-08-31")
    _range_is("a en %s nam-trong-cum: Jul+Aug -> 2026-07-01..08-31" % _kieu,
              "output for July and August 2026",
              dict(_extra, kieu=_kieu, nguyen_van="July and August 2026"),
              "2026-07-01", "2026-08-31")
    _range_is("a en %s nam-rieng: Jul+Aug -> 2026-07-01..08-31" % _kieu,
              "output for July and August 2026",
              dict(_extra, kieu=_kieu, nguyen_van="July and August",
                   nam_nguyen_van="2026"),
              "2026-07-01", "2026-08-31")
    _range_is("a en %s ca-hai: Jul+Aug -> 2026-07-01..08-31" % _kieu,
              "output for July and August 2026",
              dict(_extra, kieu=_kieu, nguyen_van="July and August 2026",
                   nam_nguyen_van="2026"),
              "2026-07-01", "2026-08-31")
    _range_is("a ko %s nam-trong-cum: 7+8wol -> 2026-07-01..08-31" % _kieu,
              "2026\ub144 7\uc6d4\uacfc 8\uc6d4 \uc0dd\uc0b0\ub7c9",
              dict(_extra, kieu=_kieu, nguyen_van="2026\ub144 7\uc6d4\uacfc 8\uc6d4"),
              "2026-07-01", "2026-08-31")
    _range_is("a ko %s nam-rieng: 7+8wol -> 2026-07-01..08-31" % _kieu,
              "2026\ub144 7\uc6d4\uacfc 8\uc6d4 \uc0dd\uc0b0\ub7c9",
              dict(_extra, kieu=_kieu, nguyen_van="7\uc6d4\uacfc 8\uc6d4",
                   nam_nguyen_van="2026\ub144"),
              "2026-07-01", "2026-08-31")
    _range_is("a ko %s ca-hai: 7+8wol -> 2026-07-01..08-31" % _kieu,
              "2026\ub144 7\uc6d4\uacfc 8\uc6d4 \uc0dd\uc0b0\ub7c9",
              dict(_extra, kieu=_kieu, nguyen_van="2026\ub144 7\uc6d4\uacfc 8\uc6d4",
                   nam_nguyen_van="2026\ub144"),
              "2026-07-01", "2026-08-31")

# --- (b) months across a year boundary, by real dates -------------------
_range_is("b vi ngay_ten slash: T12/2025+T1/2026 -> 2025-12-01..2026-01-31",
          "san luong thang 12/2025 va thang 1/2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 12/2025 va thang 1/2026"},
          "2025-12-01", "2026-01-31")
_range_is("b vi ky_lich slash: T12/2025+T1/2026 -> 2025-12-01..2026-01-31",
          "san luong thang 12/2025 va thang 1/2026",
          {"kieu": "ky_lich", "don_vi": "thang", "nguyen_van": "thang 12/2025 va thang 1/2026"},
          "2025-12-01", "2026-01-31")
_range_is("b vi ngay_ten chu: T12 2025 + T1 2026 -> 2025-12-01..2026-01-31",
          "san luong thang 12 nam 2025 va thang 1 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 12 nam 2025 va thang 1 nam 2026"},
          "2025-12-01", "2026-01-31")
_range_is("b en ngay_ten: Dec 2025 + Jan 2026 -> 2025-12-01..2026-01-31",
          "output for December 2025 and January 2026",
          {"kieu": "ngay_ten", "nguyen_van": "December 2025 and January 2026"},
          "2025-12-01", "2026-01-31")
_range_is("b ko ngay_ten: 12wol 2025 + 1wol 2026 -> 2025-12-01..2026-01-31",
          "2025\ub144 12\uc6d4\uacfc 2026\ub144 1\uc6d4 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 12\uc6d4\uacfc 2026\ub144 1\uc6d4"},
          "2025-12-01", "2026-01-31")

# --- (c) listed years merge; group_by year with no split context --------
_leg_c = _range_is("c vi ngay_ten: nam 2025+2026 -> 2025-01-01..2026-12-31",
                   "san luong nam 2025 va 2026",
                   {"kieu": "ngay_ten", "nguyen_van": "nam 2025 va 2026"},
                   "2025-01-01", "2026-12-31")
check("c group_by: khong boi canh -> group_by [year]",
      (_leg_c.get("args") or {}).get("group_by") == ["year"], _leg_c.get("args"))
_range_is("c en ngay_ten: 2025 and 2026 -> 2025-01-01..2026-12-31",
          "output for 2025 and 2026",
          {"kieu": "ngay_ten", "nguyen_van": "2025 and 2026"},
          "2025-01-01", "2026-12-31")
_range_is("c ko ngay_ten: 2025+2026 -> 2025-01-01..2026-12-31",
          "2025\ub144\uacfc 2026\ub144 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144\uacfc 2026\ub144"},
          "2025-01-01", "2026-12-31")
_leg_c2 = _range_is("c vi ngay_ten co chia: nam 2025+2026 -> 2025-01-01..2026-12-31",
                    "san luong nam 2025 va 2026 theo line",
                    {"kieu": "ngay_ten", "nguyen_van": "nam 2025 va 2026"},
                    "2025-01-01", "2026-12-31", chia=["line"])
check("c group_by: co boi canh chia -> giu [line], khong them year",
      (_leg_c2.get("args") or {}).get("group_by") == ["line"], _leg_c2.get("args"))

# --- (d) disjoint lists ask back, as on the root -------------------------
_ask_back("d vi ngay_ten: T1+T3 2026 -> khong_ro",
          "san luong thang 1 va thang 3 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 1 va thang 3 nam 2026",
           "nam_nguyen_van": "nam 2026"})
_ask_back("d vi ky_lich: T1+T3 2026 -> khong_ro",
          "san luong thang 1 va thang 3 nam 2026",
          {"kieu": "ky_lich", "don_vi": "thang", "nguyen_van": "thang 1 va thang 3 nam 2026"})
_ask_back("d vi ngay_ten: nam 2023+2025 -> khong_ro",
          "san luong nam 2023 va 2025",
          {"kieu": "ngay_ten", "nguyen_van": "nam 2023 va 2025"})
_ask_back("d en ngay_ten: 2023 and 2025 -> khong_ro",
          "output for 2023 and 2025",
          {"kieu": "ngay_ten", "nguyen_van": "2023 and 2025"})

# --- (e) a comparison ticket keeps the root behavior ---------------------
_ask_back("e vi C1: thang 9 so voi thang 6 -> khong_ro nhu goc",
          "san luong thang 9 so voi thang 6",
          {"kieu": "khoang", "nguyen_van": "thang 9 so voi thang 6",
           "tu_nguyen_van": "thang 6", "den_nguyen_van": "thang 9"})
_range_is("e vi C1: thang 7 so voi thang 8 (ke nhau) -> khoang nhu goc",
          "san luong thang 7 so voi thang 8 nam 2026",
          {"kieu": "khoang", "nguyen_van": "thang 7 so voi thang 8",
           "tu_nguyen_van": "thang 7", "den_nguyen_van": "thang 8"},
          "2026-07-01", "2026-08-31")

# --- (f) a listed month run with no year asks back -----------------------
_ask_back("f vi ngay_ten: T7+T8 khong nam -> khong_ro",
          "san luong thang 7 va thang 8",
          {"kieu": "ngay_ten", "nguyen_van": "thang 7 va thang 8"})
_ask_back("f vi ky_lich: T7+T8 khong nam -> khong_ro",
          "san luong thang 7 va thang 8",
          {"kieu": "ky_lich", "don_vi": "thang", "nguyen_van": "thang 7 va thang 8"})

# --- (g) cross-year with a separate year field carrying both years -------
_range_is("g vi ky_lich quy: Q4 2025+Q1 2026, truong nam 2 nam -> 2025-10-01..2026-03-31",
          "san luong quy 4 nam 2025 va quy 1 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy",
           "nguyen_van": "quy 4 nam 2025 va quy 1 nam 2026",
           "nam_nguyen_van": "nam 2025 va nam 2026"},
          "2025-10-01", "2026-03-31")
_range_is("g en ky_lich quy: Q4 2025+Q1 2026, year field 2 years -> 2025-10-01..2026-03-31",
          "output for Q4 2025 and Q1 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q4 2025 and Q1 2026",
           "nam_nguyen_van": "2025 and 2026"},
          "2025-10-01", "2026-03-31")
_range_is("g vi ky_lich thang slash: T12/2025+T1/2026, truong nam 2 nam -> 2025-12-01..2026-01-31",
          "san luong thang 12/2025 va thang 1/2026",
          {"kieu": "ky_lich", "don_vi": "thang",
           "nguyen_van": "thang 12/2025 va thang 1/2026",
           "nam_nguyen_van": "nam 2025 va nam 2026"},
          "2025-12-01", "2026-01-31")
_range_is("g vi ngay_ten thang chu: T12 2025+T1 2026, truong nam 2 nam -> 2025-12-01..2026-01-31",
          "san luong thang 12 nam 2025 va thang 1 nam 2026",
          {"kieu": "ngay_ten", "nguyen_van": "thang 12 nam 2025 va thang 1 nam 2026",
           "nam_nguyen_van": "nam 2025 va nam 2026"},
          "2025-12-01", "2026-01-31")

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
