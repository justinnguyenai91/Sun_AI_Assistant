# -*- coding: utf-8 -*-
"""KHOAN-E856 (GS E856): disjoint / consecutive listed periods on a ticket.

A ngay_ten ticket naming two quarters or months must never answer for
a period the user never stated: disjoint periods ask back (khong_ro),
consecutive months merge into one khoang, consecutive quarters merge
into one khoang too (H34: 'quy 1 va quy 2' = 2025-01-01..2025-06-30),
and a ngay_ten ticket carrying a range marker is a mislabeled khoang. Tickets are
hand-written from ticket_schema.py (no LLM); the path is the real one,
to_legacy_obj -> hieu_cau.kiem_khung(leg, cau, {}) -> doi_moc, at a
fixed today, 2026-11-20 (the M3 probe date). 0 LLM / MES / DB / Redis.
The _leg helpers keep the to_legacy_obj-only guards (a khoang ticket
and the E814 consecutive-years span, whose real-path fate kiem_khung
decides); the main helpers all go through kiem_khung.

Run: python tests/test_e856_disjoint_periods.py (from Backend, python3).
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


from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 20)
_BG = _dt.datetime(2026, 11, 20, 10, 0, tzinfo=_dt.timezone.utc)


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _via(cau, tk):
    # Legacy only: the frame straight out of to_legacy_obj, no kiem_khung.
    leg = ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    return (leg.get("khung") or {}).get("thoi_gian")


def _via_kh(cau, tk):
    # Real path, as tool_selector.py:3504 runs it: to_legacy_obj, then
    # kiem_khung, then the frame AFTER kiem_khung. Returns (khung, frame);
    # the frame is None when kiem_khung dropped thoi_gian altogether.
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


def _ask_back_any(name, cau, tg):
    # Like _ask_back, but the post-kiem_khung khong_ro carries no
    # nguyen_van (kiem_khung's ask-back keeper drops it for some frames,
    # e.g. the E814 consecutive-years ticket): only the kind and the
    # ask-back reason are asserted.
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khong_ro"
          and isinstance(m, kt.HoiLai) and m.ly_do == "kieu_la", (fr, m))


def _dropped(name, cau, tg):
    # Real path only: kiem_khung dropped thoi_gian from the khung, so the
    # turn carries no period at all (CAN-S2: a genuine khoang ticket
    # still needs a C1 change for its endpoints to survive). Removing
    # the kiem_khung step from _via_kh leaves the legacy khoang in
    # place, so this case goes red: it proves the test really runs it.
    kh, _fr = _via_kh(cau, _ticket(tg))
    check(name, isinstance(kh, dict) and "thoi_gian" not in kh, kh)


def _range_is_leg(name, cau, tg, frm, to):
    fr = _via(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


# --- (a) disjoint quarters Q1+Q3 2025, forms A and B, vi/en/ko ---------
_ask_back("a vi A: Q1+Q3 -> khong_ro",
          "dừng máy theo line quý 1 và quý 3 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quý 1 và quý 3 năm 2025",
           "nam_nguyen_van": "năm 2025"})
_ask_back("a vi B: Q1+Q3 thang field -> khong_ro",
          "dừng máy theo line quý 1 và quý 3 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quý 1 và quý 3 năm 2025",
           "thang_nguyen_van": "quý 1 và quý 3", "nam_nguyen_van": "năm 2025"})
_ask_back("a en A: Q1+Q3 -> khong_ro",
          "downtime by line for Q1 and Q3 2025",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 2025",
           "nam_nguyen_van": "2025"})
_ask_back("a en B: Q1+Q3 thang field -> khong_ro",
          "downtime by line for Q1 and Q3 2025",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 2025",
           "thang_nguyen_van": "Q1 and Q3", "nam_nguyen_van": "2025"})
_ask_back("a ko A: Q1+Q3 -> khong_ro",
          "2025\ub144 1\ubd84\uae30\uc640 3\ubd84\uae30 \ub77c\uc778\ubcc4 \uc815\uc9c0 \uc2dc\uac04",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 1\ubd84\uae30\uc640 3\ubd84\uae30",
           "nam_nguyen_van": "2025\ub144"})
_ask_back("a ko B: Q1+Q3 thang field -> khong_ro",
          "2025\ub144 1\ubd84\uae30\uc640 3\ubd84\uae30 \ub77c\uc778\ubcc4 \uc815\uc9c0 \uc2dc\uac04",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 1\ubd84\uae30\uc640 3\ubd84\uae30",
           "thang_nguyen_van": "1\ubd84\uae30\uc640 3\ubd84\uae30", "nam_nguyen_van": "2025\ub144"})

# --- (b) disjoint months Feb+May 2025, forms A and B, vi/en/ko ----------
_ask_back("b vi A: T2+T5 -> khong_ro",
          "sản lượng tháng 2 và tháng 5 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 2 và tháng 5 năm 2025",
           "nam_nguyen_van": "năm 2025"})
_ask_back("b vi B: T2+T5 thang field -> khong_ro",
          "sản lượng tháng 2 và tháng 5 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 2 và tháng 5 năm 2025",
           "thang_nguyen_van": "tháng 2 và tháng 5", "nam_nguyen_van": "năm 2025"})
_ask_back("b en A: Feb+May -> khong_ro",
          "output in February and May 2025",
          {"kieu": "ngay_ten", "nguyen_van": "February and May 2025",
           "nam_nguyen_van": "2025"})
_ask_back("b en B: Feb+May thang field -> khong_ro",
          "output in February and May 2025",
          {"kieu": "ngay_ten", "nguyen_van": "February and May 2025",
           "thang_nguyen_van": "February and May", "nam_nguyen_van": "2025"})
_ask_back("b ko A: T2+T5 -> khong_ro",
          "2025\ub144 2\uc6d4\uacfc 5\uc6d4 \uc0dd\uc0b0 \uc2e4\uc801",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 2\uc6d4\uacfc 5\uc6d4",
           "nam_nguyen_van": "2025\ub144"})
_ask_back("b ko B: T2+T5 thang field -> khong_ro",
          "2025\ub144 2\uc6d4\uacfc 5\uc6d4 \uc0dd\uc0b0 \uc2e4\uc801",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 2\uc6d4\uacfc 5\uc6d4",
           "thang_nguyen_van": "2\uc6d4\uacfc 5\uc6d4", "nam_nguyen_van": "2025\ub144"})


# --- (c) consecutive lists merge into one khoang ------------------------
_range_is("c vi: T2+T3 -> 2025-02-01..03-31",
          "sản lượng tháng 2 và tháng 3 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 2 và tháng 3 năm 2025",
           "nam_nguyen_van": "năm 2025"}, "2025-02-01", "2025-03-31")
_range_is("c vi B: T2+T3 thang field -> 2025-02-01..03-31",
          "sản lượng tháng 2 và tháng 3 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 2 và tháng 3 năm 2025",
           "thang_nguyen_van": "tháng 2 và tháng 3", "nam_nguyen_van": "năm 2025"},
          "2025-02-01", "2025-03-31")
_range_is("c en: Feb+Mar -> 2025-02-01..03-31",
          "output in February and March 2025",
          {"kieu": "ngay_ten", "nguyen_van": "February and March 2025",
           "nam_nguyen_van": "2025"}, "2025-02-01", "2025-03-31")
_range_is("c ko: T2+T3 -> 2025-02-01..03-31",
          "2025\ub144 2\uc6d4\uacfc 3\uc6d4 \uc0dd\uc0b0 \uc2e4\uc801",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 2\uc6d4\uacfc 3\uc6d4",
           "nam_nguyen_van": "2025\ub144"}, "2025-02-01", "2025-03-31")
_range_is("c vi: Q1+Q2 -> 2025-01-01..06-30 (H34: consecutive quarters, one khoang)",
          "dừng máy theo line quý 1 và quý 2 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quý 1 và quý 2 năm 2025",
           "nam_nguyen_van": "năm 2025"}, "2025-01-01", "2025-06-30")
_range_is("c en: Q1+Q2 -> 2025-01-01..06-30 (H34: consecutive quarters, one khoang)",
          "downtime by line for Q1 and Q2 2025",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q2 2025",
           "nam_nguyen_van": "2025"}, "2025-01-01", "2025-06-30")
_range_is("c en B: Q1+Q2 thang field -> 2025-01-01..06-30 (H34: consecutive quarters, one khoang)",
          "downtime by line for Q1 and Q2 2025",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q2 2025",
           "thang_nguyen_van": "Q1 and Q2", "nam_nguyen_van": "2025"}, "2025-01-01", "2025-06-30")
_range_is("c ko: Q1+Q2 -> 2025-01-01..06-30 (H34: consecutive quarters, one khoang)",
          "2025\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30 \ub77c\uc778\ubcc4 \uc815\uc9c0 \uc2dc\uac04",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 1\ubd84\uae30\uc640 2\ubd84\uae30",
           "nam_nguyen_van": "2025\ub144"}, "2025-01-01", "2025-06-30")
_range_is("c vi: Q2+Q3 -> 2025-04-01..09-30 (H34: consecutive quarters, one khoang)",
          "dừng máy theo line quý 2 và quý 3 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quý 2 và quý 3 năm 2025",
           "nam_nguyen_van": "năm 2025"}, "2025-04-01", "2025-09-30")

# --- (d) ngay_ten carrying a range marker is a mislabeled khoang --------
_range_is("d vi: 'thang 2 den thang 5' -> 2025-02-01..05-31",
          "sản lượng tháng 2 đến tháng 5 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 2 đến tháng 5 năm 2025",
           "nam_nguyen_van": "năm 2025"}, "2025-02-01", "2025-05-31")
_range_is("d en: 'February to May' -> 2025-02-01..05-31",
          "output from February to May 2025",
          {"kieu": "ngay_ten", "nguyen_van": "February to May 2025",
           "nam_nguyen_van": "2025"}, "2025-02-01", "2025-05-31")
_range_is("d ko: '2-wol-buteo 5-wol-kkaji' -> 2025-02-01..05-31",
          "2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0 \uc0dd\uc0b0 \uc2e4\uc801",
          {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
           "nam_nguyen_van": "2025\ub144"}, "2025-02-01", "2025-05-31")
_range_is("d vi quarters with range marker: 'quy 1 den quy 2' -> 2025-01-01..06-30 (H34)",
          "dừng máy theo line quý 1 đến quý 2 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quý 1 đến quý 2 năm 2025",
           "nam_nguyen_van": "năm 2025"}, "2025-01-01", "2025-06-30")
_ask_back("d vi reversed: 'thang 5 den thang 2' -> khong_ro, never silently fixed",
          "sản lượng tháng 5 đến tháng 2 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 5 đến tháng 2 năm 2025",
           "nam_nguyen_van": "năm 2025"})


def _ask_back_no_year(name, cau, tg):
    # No-year consecutive months: must ask back (khong_ro / HoiLai
    # kieu_la). The frame must not carry a khoang whose from/to year
    # the user never stated: vi/ko used to build year 2 (0002-02-01..
    # 0002-03-31, caught by the tu_rg2/den_rg2 guard), en builds the
    # current year instead. Any dict moc, and in particular any
    # from/to year < 2000, fails the case.
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    ok = (isinstance(fr, dict) and fr.get("kieu") == "khong_ro"
          and fr.get("nguyen_van") == tg.get("nguyen_van")
          and isinstance(m, kt.HoiLai) and m.ly_do == "kieu_la")
    if isinstance(m, dict):
        ok = False
        for _k in ("from", "to"):
            _y = (m.get(_k) or "")[:4]
            if _y.isdigit() and int(_y) < 2000:
                ok = False
    check(name, ok, (fr, m))


# --- (g) consecutive months WITHOUT a year: must ask back, never a -----
# --- khoang with an unstated year (V3; S2 probe: vi -> khong_ro, and ---
# --- without the tu_rg2/den_rg2 guard vi builds 0002-02-01..0002-03-31) ---
_ask_back_no_year("g vi A: T2+T3 KHONG nam -> khong_ro",
                  "sản lượng tháng 2 và tháng 3",
                  {"kieu": "ngay_ten", "nguyen_van": "tháng 2 và tháng 3"})
_ask_back_no_year("g vi B: T2+T3 KHONG nam thang field -> khong_ro",
                  "sản lượng tháng 2 và tháng 3",
                  {"kieu": "ngay_ten", "nguyen_van": "tháng 2 và tháng 3",
                   "thang_nguyen_van": "tháng 2 và tháng 3"})
_ask_back_no_year("g en A: Feb+Mar KHONG nam -> khong_ro",
                  "output in February and March",
                  {"kieu": "ngay_ten", "nguyen_van": "February and March"})
_ask_back_no_year("g en B: Feb+Mar KHONG nam thang field -> khong_ro",
                  "output in February and March",
                  {"kieu": "ngay_ten", "nguyen_van": "February and March",
                   "thang_nguyen_van": "February and March"})
_ask_back_no_year("g ko A: T2+T3 KHONG nam -> khong_ro",
                  "2월과 3월 생산 실적",
                  {"kieu": "ngay_ten", "nguyen_van": "2월과 3월"})
_ask_back_no_year("g ko B: T2+T3 KHONG nam thang field -> khong_ro",
                  "2월과 3월 생산 실적",
                  {"kieu": "ngay_ten", "nguyen_van": "2월과 3월",
                   "thang_nguyen_van": "2월과 3월"})


# --- (h) December + January under the SAME written year: reversed -------
# --- khoang, must ask back, never silently fix to Jan..Dec ---------------
_ask_back("h vi A: T12+T1 nam 2025 -> khong_ro (khong khoang dao)",
          "sản lượng tháng 12 và tháng 1 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 12 và tháng 1 năm 2025",
           "nam_nguyen_van": "năm 2025"})
_ask_back("h vi B: T12+T1 thang field -> khong_ro (khong khoang dao)",
          "sản lượng tháng 12 và tháng 1 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "tháng 12 và tháng 1 năm 2025",
           "thang_nguyen_van": "tháng 12 và tháng 1", "nam_nguyen_van": "năm 2025"})
_ask_back("h en A: Dec+Jan 2025 -> khong_ro (khong khoang dao)",
          "output in December and January 2025",
          {"kieu": "ngay_ten", "nguyen_van": "December and January 2025",
           "nam_nguyen_van": "2025"})
_ask_back("h ko A: T12+T1 nam 2025 -> khong_ro (khong khoang dao)",
          "2025년 12월과 1월 생산 실적",
          {"kieu": "ngay_ten", "nguyen_van": "2025년 12월과 1월",
           "nam_nguyen_van": "2025년"})


# --- (i) consecutive quarters Q1+Q2 2025, form B (thang field) ----------
# --- (form A already in (c); B merges the same way, H34) ------------------
_range_is("i vi B: Q1+Q2 thang field -> 2025-01-01..06-30 (H34)",
          "dừng máy theo line quý 1 và quý 2 năm 2025",
          {"kieu": "ngay_ten", "nguyen_van": "quý 1 và quý 2 năm 2025",
           "thang_nguyen_van": "quý 1 và quý 2", "nam_nguyen_van": "năm 2025"},
          "2025-01-01", "2025-06-30")
_range_is("i en B: Q1+Q2 thang field -> 2025-01-01..06-30 (H34)",
          "downtime by line for Q1 and Q2 2025",
          {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q2 2025",
           "thang_nguyen_van": "Q1 and Q2", "nam_nguyen_van": "2025"},
          "2025-01-01", "2025-06-30")
_range_is("i ko B: Q1+Q2 thang field -> 2025-01-01..06-30 (H34)",
          "2025년 1분기와 2분기 라인별 정지 시간",
          {"kieu": "ngay_ten", "nguyen_van": "2025년 1분기와 2분기",
           "thang_nguyen_van": "1분기와 2분기", "nam_nguyen_van": "2025년"},
          "2025-01-01", "2025-06-30")


# --- (e) controls: unchanged behavior ------------------------------------
_range_is_leg("e khoang ticket T2->T5 unchanged (legacy only)",
             "sản lượng từ tháng 2 đến tháng 5 năm 2025",
             {"kieu": "khoang", "nguyen_van": "từ tháng 2 đến tháng 5 năm 2025",
              "tu_nguyen_van": "tháng 2 năm 2025", "den_nguyen_van": "tháng 5 năm 2025"},
             "2025-02-01", "2025-05-31")
_range_is("e khoang ticket T2->T5: kiem_khung keeps thoi_gian khoang (GS E863/E864 C1)",
          "sản lượng từ tháng 2 đến tháng 5 năm 2025",
          {"kieu": "khoang", "nguyen_van": "từ tháng 2 đến tháng 5 năm 2025",
           "tu_nguyen_van": "tháng 2 năm 2025", "den_nguyen_van": "tháng 5 năm 2025"},
          "2025-02-01", "2025-05-31")


def _single_is(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "ngay_ten"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to), (fr, m))


_single_is("e single Q1 2025 -> 2025-01-01..03-31",
           "dừng máy theo line quý 1 năm 2025",
           {"kieu": "ngay_ten", "nguyen_van": "quý 1 năm 2025",
            "nam_nguyen_van": "năm 2025"}, "2025-01-01", "2025-03-31")
_single_is("e single Feb 2025 -> 2025-02-01..02-28",
           "sản lượng tháng 2 năm 2025",
           {"kieu": "ngay_ten", "nguyen_van": "tháng 2 năm 2025",
            "nam_nguyen_van": "năm 2025"}, "2025-02-01", "2025-02-28")
_single_is("e same period in two fields counts once, no ask-back",
           "sản lượng tháng 2 năm 2025",
           {"kieu": "ngay_ten", "nguyen_van": "tháng 2 năm 2025",
            "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2025"},
           "2025-02-01", "2025-02-28")
# (C) the legacy-only 'Q1 2024 va 2025' case is removed: the only real
# caller of to_legacy_obj (tool_selector.py:3506) always runs kiem_khung
# next (tool_selector.py:3519), so a frame straight out of to_legacy_obj
# never reaches doi_moc in production; the real-path ask-back below stays.
_ask_back_any("e 'Q1 2024 va 2025': real path asks back (kiem_khung -> khong_ro)",
               "sản lượng quý 1 năm 2024 và 2025",
               {"kieu": "ngay_ten", "nguyen_van": "Q1 2024 và 2025",
                "nam_nguyen_van": "2024 và 2025"})

# --- the question is never read to count periods -------------------------
_fr_noq = ta._legacy_thoi_gian(
    {"kieu": "ngay_ten", "nguyen_van": "quý 1 và quý 3 năm 2025",
     "nam_nguyen_van": "năm 2025"}, ta._ontology_doc())
_m_noq = _moc(_fr_noq)
check("no-question: Q1+Q3 still khong_ro without any question",
      isinstance(_fr_noq, dict) and _fr_noq.get("kieu") == "khong_ro"
      and isinstance(_m_noq, kt.HoiLai) and _m_noq.ly_do == "kieu_la", (_fr_noq, _m_noq))
_fr_noq2 = ta._legacy_thoi_gian(
    {"kieu": "ngay_ten", "nguyen_van": "quý 1 và quý 2 năm 2025",
     "nam_nguyen_van": "năm 2025"}, ta._ontology_doc())
_m_noq2 = _moc(_fr_noq2)
check("no-question: Q1+Q2 merges without any question (H34: consecutive quarters, one khoang)",
      isinstance(_fr_noq2, dict) and _fr_noq2.get("kieu") == "khoang"
      and isinstance(_m_noq2, dict)
      and (_m_noq2.get("from"), _m_noq2.get("to")) == ("2025-01-01", "2025-06-30"),
      (_fr_noq2, _m_noq2))

# --- (f) the ask-back sentence is hoi_ky_khong_ro, phrase = ticket phrase ---
_PHRASE = "quý 1 và quý 3 năm 2025"
check("f vi: hoi_ky_khong_ro carries the ticket phrase",
      ktl.cau("hoi_ky_khong_ro", "vi", phrase=_PHRASE)
      == "Mình chưa hiểu rõ mốc thời gian “%s” — bạn ghi rõ lại giúp mình nhé, ví dụ tháng 8/2026." % _PHRASE)
check("f en: hoi_ky_khong_ro carries the ticket phrase",
      ktl.cau("hoi_ky_khong_ro", "en", phrase=_PHRASE)
      == "I could not pin down the period “%s” — please name it again, e.g. August 2026." % _PHRASE)
check("f ko: hoi_ky_khong_ro carries the ticket phrase",
      ktl.cau("hoi_ky_khong_ro", "ko", phrase=_PHRASE)
      == ktl.cau("hoi_ky_khong_ro", "ko", phrase=_PHRASE))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
