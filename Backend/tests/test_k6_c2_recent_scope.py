# -*- coding: utf-8 -*-
"""KHOAN-K6-C2-GAN-DAY-SUA-V1 (M1 round 1): scope of the E483 +1 day.

GS E541 Q2, clarified by GS E628 (KHOAN-E628-D10M-GAN-DAY-V2): E483
(+1 day) is the standard for EVERY counted span 'N units past or
recent' ('N ngay/tuan/thang qua' / 'gan nhat'). A direct gan_day frame
is itself that counted scope (the ontology examples for gan_day are
all 'N ... past / last N'), so it gets the +1 with or without a vi_tri
field; a ky_lich counted span reaches _doi_gan_day through the
_la_khoang_dem bridge and gets the same result. Outside the counted
scope there is no +1: a bare calendar period ('thang truoc' = the
whole last month, E473) and a counted day span (today counted, E472
#2) keep their own rules.

Companion fix in the same round: a ngay_ten frame naming today ('hom nay'
/ 'today' / the Korean today word, vi_tri nay) resolves to today itself
instead of HoiLai ngay_ten_la (test_khoan_nhom2 C3).

Only doi_moc is called, with hand-written frames and hand-written
expectations. No find() call, no LLM, no MES, no DB, no network.

Reference day D = 2026-10-13 (Tuesday). Groups: A) E483 +1 in scope
(vi/en/ko counted spans); B) bare last month, whole period, no +1;
C) direct gan_day frames are the counted scope too (E300 GS E541 Q2:
direct gan_day frame is the counted N-units scope); D) ngay_ten
today in vi/en/ko, plus a yesterday control that must still ask back.

Run: cd Backend && python3 tests/test_k6_c2_recent_scope.py
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = timezone(timedelta(hours=7))
D = date(2026, 10, 13)  # Tuesday
NOW = datetime(2026, 10, 13, 10, 30, tzinfo=VN)
D31 = date(2026, 3, 31)
NOW31 = datetime(2026, 3, 31, 10, 30, tzinfo=VN)
LOAI_SO = "san_xuat"

# Korean phrases as \u escapes; no raw Hangul in this file.
KO_7_DAYS = "\uc9c0\ub09c 7\uc77c"          # last 7 days
KO_7_MONTHS = "\ucd5c\uadfc 7\uac1c\uc6d4"  # recent 7 months
KO_LAST_MONTH = "\uc9c0\ub09c\ub2ec"         # last month
KO_TODAY = "\uc624\ub298"                     # today

DAYS_7 = ("2026-10-07", "2026-10-13")   # today-6..today (E472 #2 / E483)
WEEK_7 = ("2026-08-26", "2026-10-13")   # today minus 7 weeks + 1 day (E483)
MONTHS_7 = ("2026-03-14", "2026-10-13")  # shift 7 months (03-13) + 1 day
LAST_MONTH = ("2026-09-01", "2026-09-30")  # whole last month (E473)
TODAY = ("2026-10-13", "2026-10-13")
SHIFT_1M = ("2026-03-01", "2026-03-31")  # 31/3 back 1 month -> 28/2, +1 day (E483)
WEEKS_2_NEW = ("2026-09-30", "2026-10-13")  # today-13, +1 (E483 counted scope)

COUNTS = {"A": [0, 0], "B": [0, 0], "C": [0, 0], "D": [0, 0]}
FAILURES = []


def _calendar_frame(raw_text, unit, position="truoc"):
    return {"kieu": "ky_lich", "nguyen_van": raw_text,
            "don_vi": unit, "vi_tri": position}


def _recent_frame(raw_text, unit, count_text, position=None):
    frame = {"kieu": "gan_day", "nguyen_van": raw_text,
             "don_vi": unit, "so_nguyen_van": count_text}
    if position is not None:
        frame["vi_tri"] = position
    return frame


def _named_day_frame(raw_text, position="nay"):
    return {"kieu": "ngay_ten", "nguyen_van": raw_text, "vi_tri": position}


def _check(name, group, frame, want, note="", hom_nay=D, now=NOW):
    COUNTS[group][1] += 1
    r = KT.doi_moc(frame, hom_nay, now, LOAI_SO)
    got = (r.get("from"), r.get("to")) if isinstance(r, dict) else getattr(r, "ly_do", r)
    if got == want:
        COUNTS[group][0] += 1
        print("OK   %s -> %s..%s (%s)" % (name, want[0], want[1], note))
    else:
        FAILURES.append(name)
        print("SAI  %s want %r got %r" % (name, want, got))


def _check_hoi_lai(name, group, frame, want_ly_do, note=""):
    COUNTS[group][1] += 1
    r = KT.doi_moc(frame, D, NOW, LOAI_SO)
    got = getattr(r, "ly_do", None) if not isinstance(r, dict) else None
    if got == want_ly_do:
        COUNTS[group][0] += 1
        print("OK   %s -> HoiLai %s (%s)" % (name, want_ly_do, note))
    else:
        FAILURES.append(name)
        print("SAI  %s want HoiLai %r got %r" % (name, want_ly_do, r))


def main():
    # ---- Group A: E483 +1 inside the counted past/recent scope ----
    _check("A1 7-ngay-qua", "A", _calendar_frame("7 ngay qua", "ngay"), DAYS_7,
           "counted days include today")
    _check("A2 last-7-days", "A", _calendar_frame("last 7 days", "ngay"), DAYS_7,
           "en counted days")
    _check("A3 ko 7-ngay-qua", "A", _calendar_frame(KO_7_DAYS, "ngay"), DAYS_7,
           "ko counted days")
    _check("A4 7-tuan-truoc", "A", _calendar_frame("7 tuan truoc", "tuan"), WEEK_7,
           "E483: today minus 7 weeks + 1 day")
    _check("A5 last-7-weeks", "A", _calendar_frame("last 7 weeks", "tuan"), WEEK_7,
           "en counted weeks")
    _check("A6 7-thang-qua", "A", _calendar_frame("7 thang qua", "thang"), MONTHS_7,
           "E483: shift 7 months + 1 day")
    _check("A7 last-7-months", "A", _calendar_frame("last 7 months", "thang"), MONTHS_7,
           "en counted months")
    _check("A8 ko 7-thang-qua", "A", _calendar_frame(KO_7_MONTHS, "thang"), MONTHS_7,
           "ko counted months")

    # ---- Group B: bare last month is the whole calendar month (E473) ----
    _check("B1 thang-truoc", "B", _calendar_frame("thang truoc", "thang"), LAST_MONTH,
           "no count: whole last month")
    _check("B2 last-month", "B", _calendar_frame("last month", "thang"), LAST_MONTH,
           "en whole last month")
    _check("B3 ko thang-truoc", "B", _calendar_frame(KO_LAST_MONTH, "thang"), LAST_MONTH,
           "ko whole last month")
    # ---- Group C: direct gan_day IS the counted N-units scope (E483) ----
    _check("C1 31/3 lui 1 thang", "C",
           _recent_frame("x", "thang", "1 thang"), SHIFT_1M,
           "E300 GS E541 Q2: direct gan_day frame is the counted N-units scope",
           hom_nay=D31, now=NOW31)
    _check("C2 gan_day 2 tuan khong vi_tri", "C",
           _recent_frame("x", "tuan", "2 tuan"), WEEKS_2_NEW,
           "E300 GS E541 Q2: direct gan_day frame is the counted N-units scope")
    _check("C3 gan_day 2 tuan vi_tri truoc", "C",
           _recent_frame("x", "tuan", "2 tuan", position="truoc"), WEEKS_2_NEW,
           "same counted scope with vi_tri: same +1 result")

    # ---- Group D: ngay_ten naming today resolves to today ----
    _check("D1 hom-nay", "D", _named_day_frame("hom nay"), TODAY, "vi today")
    _check("D2 today", "D", _named_day_frame("today"), TODAY, "en today")
    _check("D3 ko hom-nay", "D", _named_day_frame(KO_TODAY), TODAY, "ko today")
    _check_hoi_lai("D4 hom-qua van hoi lai", "D", _named_day_frame("hom qua", "truoc"),
                    "ngay_ten_la", "yesterday is not the today branch")

    total_ok = sum(v[0] for v in COUNTS.values())
    total = sum(v[1] for v in COUNTS.values())
    for group in ("A", "B", "C", "D"):
        ok, n = COUNTS[group]
        print("%s: %d/%d ok" % (group, ok, n))
    print("TOTAL: %d/%d ok, %d FAIL" % (total_ok, total, len(FAILURES)))
    print("%s - %d loi / %d ca"
          % ("DAT" if not FAILURES else "HONG", len(FAILURES), total))
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
