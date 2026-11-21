# -*- coding: utf-8 -*-
"""KHOAN-E949-A1Q2 (GS E944 / H34, follow-up of the E947 A1Q report):
a ky_lich ticket listing contiguous quarters whose year rides in the
separate nam_nguyen_van field.

Law (docs/kho-du-lieu-MES.md, H34): listed contiguous quarters merge
into ONE khoang and never ask back. The flat ticket schema allows
nam_nguyen_van on every kind, but ky_lich owns no year field, so the
adapter's stray-value check used to fire on that field before the
listed-period merge could consume it: the same question with the year
inside nguyen_van merged, with the year in its own field it asked
back. The fix exempts, for a ticket the listed-period frame actually
settles, only the value fields that frame's own reader consumes
(nguyen_van / thang_nguyen_van / nam_nguyen_van, the fields
_listed_periods reads). Everything else is unchanged: a single
ky_lich period with a year field in the question still asks back,
disjoint quarters still ask back, a listed run with no year still
asks back, listed months on ky_lich still ask back, and a value field
the listed frame does not consume (a named day) still makes the
ticket ask back even when the quarters would merge.

Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc. Today
is fixed at 2026-12-31 through the existing gio_vn.hom_nay hook, as in
test_e940. Hangul is written as unicode escapes.

Run: python tests/test_e949_ky_lich_year_field.py (from Backend).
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


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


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


# --- (a) ky_lich Q1 + Q2, year only in the separate field, vi/en/ko -----
_range_is("a vi ky_lich: Q1+Q2, nam rieng -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2",
           "nam_nguyen_van": "nam 2026"}, "2026-01-01", "2026-06-30")
_range_is("a en ky_lich: Q1+Q2, nam rieng -> 2026-01-01..06-30",
          "output for Q1 and Q2 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 and Q2",
           "nam_nguyen_van": "2026"}, "2026-01-01", "2026-06-30")
_range_is("a ko ky_lich: Q1+Q2, nam rieng -> 2026-01-01..06-30",
          "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ky_lich", "don_vi": "quy",
           "nguyen_van": "1\ubd84\uae30\uc640 2\ubd84\uae30",
           "nam_nguyen_van": "2026\ub144"}, "2026-01-01", "2026-06-30")

# --- (b) year in nguyen_van AND in the separate field, vi/en/ko ---------
_range_is("b vi ky_lich: Q1+Q2, nam ca hai cho -> 2026-01-01..06-30",
          "san luong quy 1 va quy 2 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2 nam 2026",
           "nam_nguyen_van": "nam 2026"}, "2026-01-01", "2026-06-30")
_range_is("b en ky_lich: Q1+Q2, nam ca hai cho -> 2026-01-01..06-30",
          "output for Q1 and Q2 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 and Q2 2026",
           "nam_nguyen_van": "2026"}, "2026-01-01", "2026-06-30")
_range_is("b ko ky_lich: Q1+Q2, nam ca hai cho -> 2026-01-01..06-30",
          "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30 \uc0dd\uc0b0\ub7c9",
          {"kieu": "ky_lich", "don_vi": "quy",
           "nguyen_van": "2026\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30",
           "nam_nguyen_van": "2026\ub144"}, "2026-01-01", "2026-06-30")

# --- (c) cross-year + separate year field: pinned ROOT behavior --------
# _listed_periods reads per-token years, but _period_list_frame builds
# both endpoints from the single shared year_text (the ticket's
# nam_nguyen_van) whenever that field is present; the per-token year
# segments are only used when the ticket carries NO year field. So no
# shape with a separate year field can build both cross-year endpoints,
# and the ticket asks back exactly as on the root (verified on the
# root and after the fix; recorded in XONG.txt for S2). Cross-year
# WITHOUT the separate field merges, as test_e940 (c) pins.
_range_is("c vi ky_lich: Q4 2025 + Q1 2026, nam rieng -> one range (A1Q3 (3b), GS E950)",
          "san luong quy 4 nam 2025 va quy 1 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy",
           "nguyen_van": "quy 4 nam 2025 va quy 1 nam 2026",
           "nam_nguyen_van": "nam 2025"}, "2025-10-01", "2026-03-31")
_range_is("c en ky_lich: Q4 2025 + Q1 2026, nam rieng -> one range (A1Q3 (3b), GS E950)",
          "output for Q4 2025 and Q1 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q4 2025 and Q1 2026",
           "nam_nguyen_van": "2025"}, "2025-10-01", "2026-03-31")

# --- (d) single ky_lich period + year field in the question: as root ----
_ask_back("d vi ky_lich don: quy 2 + truong nam -> khong_ro nhu goc",
          "san luong quy 2 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 2",
           "nam_nguyen_van": "nam 2026"})
_ask_back("d vi ky_lich don: tuan truoc + truong nam -> khong_ro nhu goc",
          "san luong tuan truoc nam 2026",
          {"kieu": "ky_lich", "don_vi": "tuan", "nguyen_van": "tuan truoc",
           "nam_nguyen_van": "nam 2026"})

# --- (e) disjoint quarters + year field: as root; no year: ask back -----
_ask_back("e vi ky_lich: Q1+Q3 2026 khong lien ke + nam rieng -> khong_ro",
          "san luong quy 1 va quy 3 nam 2026",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 3",
           "nam_nguyen_van": "nam 2026"})
_ask_back("e vi ky_lich: Q1+Q2 khong nam -> khong_ro",
          "san luong quy 1 va quy 2",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2"})

# --- (f) listed months on ky_lich + year field: as root (ask back) ------
_range_is("f vi ky_lich: thang 2+3 liet ke + nam rieng -> one range (H34, A1Q3 GS E950)",
          "san luong thang 2 va thang 3 nam 2026",
          {"kieu": "ky_lich", "don_vi": "thang", "nguyen_van": "thang 2 va thang 3",
           "nam_nguyen_van": "nam 2026"}, "2026-02-01", "2026-03-31")

# --- (g) a value field the listed frame does NOT consume stays stray ---
_ask_back("g vi ky_lich: Q1+Q2 + ngay rieng khong tieu thu -> khong_ro",
          "san luong quy 1 va quy 2 nam 2026 ngay 15 thang 3",
          {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "quy 1 va quy 2",
           "nam_nguyen_van": "nam 2026", "ngay_nguyen_van": "ngay 15 thang 3"})

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
