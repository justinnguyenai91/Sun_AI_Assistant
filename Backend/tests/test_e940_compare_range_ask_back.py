# -*- coding: utf-8 -*-
"""KHOAN-E940-C1 (GS E940 (iii)): a khoang ticket whose own phrase joins
two periods with a comparison connector asks back when the two periods
are not adjacent, instead of silently merging them into one range.

The bug (KHOANH K2, docs/phien/BAO-KHOANH-E935K2.md #4-#6): a khoang
ticket 'thang 9 so voi thang 6' (vi/en/ko, y_dinh so_sanh) merged into
2026-06-01..09-30 (kieu_thoi_gian.py khoang branch: frm = start of tu,
to = end of den). The E917A gate (ticket_adapter._period_list_frame,
calling time_expressions.is_compare_gap on the ticket's nguyen_van /
thang_nguyen_van) never ran for khoang: the function returns None
early for kieu not in (ngay_ten, ky_lich).

The fix (GS E940 C1, ticket_adapter only): in _legacy_thoi_gian, before
any khoang merge/read, if is_compare_gap on the ticket's own fields is
True and the two endpoints are not adjacent, return _ask_back_frame.
Adjacency is read off the real dates the shared time reader computes
for each endpoint (one end plus one day equals the other start, in
either order); no month/quarter numbers or strings are compared. When
an endpoint cannot be computed, the ticket asks back instead of
guessing. A khoang with no comparison connector is untouched, and an
adjacent comparison keeps the base range.

Tickets are hand-written from ticket_schema.py (no LLM); the path is
the real one, to_legacy_obj -> hieu_cau.kiem_khung(leg, cau, {}) ->
doi_moc, at a fixed today, 2026-11-20 (the M3 probe date). The base
frames asserted in (b)/(c) are the base outputs recorded by the probe
before the fix. 0 LLM / MES / DB / Redis.

Run: python tests/test_e940_compare_range_ask_back.py (from Backend, python3).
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


def _frame_is(name, cau, tg, frm, to, want):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, fr == want
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


def _khoang(tu, den, nv):
    return {"kieu": "khoang", "nguyen_van": nv,
            "tu_nguyen_van": tu, "den_nguyen_van": den}

# --- (a) comparison, non-adjacent: ask back, never the merged range ----
_ask_back("a vi: thang 9 so voi thang 6 -> khong_ro",
          "san luong thang 9 so voi thang 6",
          _khoang("thang 6", "thang 9", "thang 9 so voi thang 6"))
_ask_back("a en: September compared with June -> khong_ro",
          "output September compared with June",
          _khoang("June", "September", "September compared with June"))
_ask_back("a ko: 9-wol dae-bi 6-wol -> khong_ro",
          "9월 대비 6월",
          _khoang("6월", "9월", "9월 대비 6월"))
_ask_back("a vi: Q3 so voi Q1 2026 (quarter endpoints) -> khong_ro",
          "san luong Q3 so voi Q1 2026",
          _khoang("Q1 2026", "Q3 2026", "Q3 so voi Q1 2026"))
_ask_back("a vi: comparison but tu endpoint missing -> khong_ro (no guessing)",
          "san luong thang 9 so voi thang 6",
          {"kieu": "khoang", "nguyen_van": "thang 9 so voi thang 6",
           "den_nguyen_van": "thang 9"})
_ask_back("a vi: comparison but quarter endpoints carry no year -> khong_ro",
          "san luong quy 3 so voi quy 1",
          _khoang("quy 1", "quy 3", "quy 3 so voi quy 1"))

# --- (b) no comparison connector: base output, byte for byte -----------
_frame_is("b vi: tu thang 6 den thang 9 -> 2026-06-01..09-30 as base",
          "san luong tu thang 6 den thang 9",
          _khoang("thang 6", "thang 9", "tu thang 6 den thang 9"),
          "2026-06-01", "2026-09-30",
          {"kieu": "khoang", "nguyen_van": "tu thang 6 den thang 9",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "thang 6", "thang_nguyen_van": "thang 6"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "thang 9", "thang_nguyen_van": "thang 9"}})
_frame_is("b en: from June to September -> 2026-06-01..09-30 as base",
          "output from June to September",
          _khoang("June", "September", "from June to September"),
          "2026-06-01", "2026-09-30",
          {"kieu": "khoang", "nguyen_van": "from June to September",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "June", "thang_nguyen_van": "June"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "September", "thang_nguyen_van": "September"}})
_frame_is("b ko: 6-wol-bu-teo 9-wol-kka-ji -> 2026-06-01..09-30 as base",
          "6월부터 9월까지",
          _khoang("6월", "9월", "6월부터 9월까지"),
          "2026-06-01", "2026-09-30",
          {"kieu": "khoang", "nguyen_van": "6월부터 9월까지",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "6월", "thang_nguyen_van": "6월"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "9월", "thang_nguyen_van": "9월"}})


# --- (c) comparison, adjacent: base behaviour kept ----------------------
_frame_is("c vi: thang 9 so voi thang 8 -> 2026-08-01..09-30 as base",
          "san luong thang 9 so voi thang 8",
          _khoang("thang 8", "thang 9", "thang 9 so voi thang 8"),
          "2026-08-01", "2026-09-30",
          {"kieu": "khoang", "nguyen_van": "thang 9 so voi thang 8",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "thang 8", "thang_nguyen_van": "thang 8"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "thang 9", "thang_nguyen_van": "thang 9"}})
_frame_is("c en: September compared with August -> 2026-08-01..09-30 as base",
          "output September compared with August",
          _khoang("August", "September", "September compared with August"),
          "2026-08-01", "2026-09-30",
          {"kieu": "khoang", "nguyen_van": "September compared with August",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "August", "thang_nguyen_van": "August"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "September", "thang_nguyen_van": "September"}})
_frame_is("c ko: 9-wol dae-bi 8-wol -> 2026-08-01..09-30 as base",
          "9월 대비 8월",
          _khoang("8월", "9월", "9월 대비 8월"),
          "2026-08-01", "2026-09-30",
          {"kieu": "khoang", "nguyen_van": "9월 대비 8월",
           "tu": {"kieu": "ngay_ten", "nguyen_van": "8월", "thang_nguyen_van": "8월"},
           "den": {"kieu": "ngay_ten", "nguyen_van": "9월", "thang_nguyen_van": "9월"}})
# NOTE: a khoang with quarter endpoints cannot go through the full path
# yet: the adapter builds the khoang correctly, but kiem_khung drops
# thoi_gian for every quarter-endpoint khoang (BAO-KHOANH-E935K2 #2,
# Nhom B, hieu_cau.py — outside this C1 lane). The adjacency decision
# itself is therefore pinned at the adapter level, where C1 lives.
_fr = ta._legacy_thoi_gian(
    _khoang("Q2 2026", "Q3 2026", "Q3 so voi Q2 2026"), ta._ontology_doc())
_m = _moc(_fr)
check("c vi: Q3 so voi Q2 2026 (adjacent quarters) stays a khoang at adapter level",
      isinstance(_fr, dict) and _fr.get("kieu") == "khoang"
      and isinstance(_m, dict) and (_m.get("from"), _m.get("to")) == ("2026-04-01", "2026-09-30"),
      (_fr, _m))
_kh, _fr = _via_kh("san luong thang 8 so voi thang 9",
                  _ticket(_khoang("thang 9", "thang 8", "thang 8 so voi thang 9")))
_m = _moc(_fr)
check("c vi: reversed adjacent endpoints keep the base khung_dao ask-back",
      isinstance(_fr, dict) and _fr.get("kieu") == "khoang"
      and isinstance(_m, kt.HoiLai) and _m.ly_do == "khung_dao", (_fr, _m))
_range_is("c vi: 'voi' alone is a list word, not a comparison -> 2026-06-01..09-30",
          "san luong thang 9 voi thang 6",
          _khoang("thang 6", "thang 9", "thang 9 voi thang 6"),
          "2026-06-01", "2026-09-30")

# --- (d) Q1 and Q3 still ask back (E856 anchor, untouched) ---------------
_ask_back("d vi: Q1 va Q3 2026 (ky_lich) -> khong_ro",
          "san luong Q1 và Q3 2026",
          {"kieu": "ky_lich", "nguyen_van": "Q1 và Q3 2026",
           "don_vi": "quy", "nam_nguyen_van": "2026"})
_ask_back("d en: Q1 and Q3 2026 (ky_lich) -> khong_ro",
          "output Q1 and Q3 2026",
          {"kieu": "ky_lich", "nguyen_van": "Q1 and Q3 2026",
           "don_vi": "quy", "nam_nguyen_van": "2026"})
_ask_back("d ko: 2026-nyeon 1-bungi-wa 3-bungi (ngay_ten) -> khong_ro",
          "2026년 1분기와 3분기",
          {"kieu": "ngay_ten", "nguyen_van": "2026년 1분기와 3분기",
           "nam_nguyen_van": "2026년"})

# --- the ticket fields alone decide: no question needed ------------------
_fr = ta._legacy_thoi_gian(
    _khoang("thang 6", "thang 9", "thang 9 so voi thang 6"), ta._ontology_doc())
_m = _moc(_fr)
check("no-question: khoang comparison asks back without any question",
      isinstance(_fr, dict) and _fr.get("kieu") == "khong_ro"
      and isinstance(_m, kt.HoiLai) and _m.ly_do == "kieu_la", (_fr, _m))
_fr2 = ta._legacy_thoi_gian(
    _khoang("thang 6", "thang 9", "tu thang 6 den thang 9"), ta._ontology_doc())
_m2 = _moc(_fr2)
check("no-question: plain khoang keeps its range without any question",
      isinstance(_fr2, dict) and _fr2.get("kieu") == "khoang"
      and isinstance(_m2, dict) and (_m2.get("from"), _m2.get("to")) == ("2026-06-01", "2026-09-30"),
      (_fr2, _m2))


print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
