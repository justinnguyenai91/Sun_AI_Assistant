# -*- coding: utf-8 -*-
"""Weekday inside a week (KHOAN-NGAY-TUAN-TAI-HIEN, M4 round 1, test only).

Reproduces the bug where "thu 7 tuan truoc" resolves to 7 weeks instead of
the single Saturday of last week, and pins the expected post-fix behaviour
(GS E472 #4: new ngay_tuan field on ky_lich, enum thu2..chu_nhat, only with
don_vi tuan + vi_tri truoc/nay/sau/sau_nua; the ngay_tuan branch runs BEFORE
_la_khoang_dem, so the digit inside "thu 7" is a weekday, never a count)
plus the anti-overblock guard for real counted spans
(GS E472 #2: "N ngay qua / last N days" = N days INCLUDING today) and the
future rule (GS E472 #5 / B4: a weekday still ahead, or a whole period
with vi_tri sau/sau_nua, is HoiLai "tuong_lai", never guessed data).

Reference day D = 2026-10-13 (Tuesday). Last week is Mon 2026-10-05 ..
Sun 2026-10-11; this week is Mon 2026-10-12 .. Sun 2026-10-18.

Only doi_moc is called, with hand-written tickets and hand-written
expectations. No find() call, no LLM, no MES, no DB, no network.

Groups: A) bug repro (all HONG on base). The frames now carry the
post-fix ticket field ngay_tuan: TAI-HIEN wrote them field-less because
the field did not exist on base; the fix round teaches the LLM to emit it
(ontology + schema + examples), so the repro frames carry it, and the
mutation "drop the ngay_tuan branch" still turns A1-A3/B1-B3 red. B)
post-fix ticket shape (ngay_tuan): B1/B2/B3 HONG on base; B4 asserts
HoiLai "tuong_lai" per law B4; B4b pins today-being-that-weekday;
B6 pins sau/sau_nua as future; B7 pins ngay_tuan dropped on don_vi
thang; B8/B9 add en/ko week-boundary weekdays; B5 regression pins of
the current behaviour for bare "thu 7". C) anti-overblock: real counted
spans must still resolve as gan_day. C1/C2 DAT on base; C3/C4 HONG on
base only on the range (doi_moc uses today-n, GS #2 decides
today-(n-1)..today; the kind gan_day:ngay already holds).

The fix round (KHOAN-NGAY-TUAN-SUA-V1-L2) turned this file green and
added its one line to run_all.py, right after test_ko_buoi_phieu_sua.py.

Run: cd Backend && python3 tests/test_ngay_tuan.py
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
LOAI_SO = "san_xuat"  # cat_ky_mo True: open periods are cut at today

# Korean for "last-week Saturday" (\u escapes; no raw Hangul in this file).
KO_LAST_SATURDAY = "\uc9c0\ub09c\uc8fc \ud1a0\uc694\uc77c"
KO_LAST_SUNDAY = "\uc9c0\ub09c\uc8fc \uc77c\uc694\uc77c"

SAT_LAST_WEEK = ("2026-10-10", "2026-10-10")
MON_LAST_WEEK = ("2026-10-05", "2026-10-05")
SUN_LAST_WEEK = ("2026-10-11", "2026-10-11")
WEEK_7 = ("2026-08-26", "2026-10-13")  # GS E483: today minus 7 weeks + 1 day .. today
DAYS_3_INCL_TODAY = ("2026-10-11", "2026-10-13")  # GS #2: today-2..today
LAST_MONTH = ("2026-09-01", "2026-09-30")

COUNTS = {"A": [0, 0], "B": [0, 0], "C": [0, 0]}  # group -> [ok, total]
FAILURES = []
UNDECIDED = []


def _frame(nguyen_van, don_vi, vi_tri, ngay_tuan=None):
    frame = {"kieu": "ky_lich", "don_vi": don_vi, "vi_tri": vi_tri,
             "nguyen_van": nguyen_van}
    if ngay_tuan is not None:
        frame["ngay_tuan"] = ngay_tuan
    return frame


def _check(name, group, frame, want, note=""):
    """Assert doi_moc(frame) == want (from, to); print actual kind too."""
    COUNTS[group][1] += 1
    got = KT.doi_moc(frame, D, NOW, LOAI_SO)
    if isinstance(got, dict):
        actual = (got.get("from"), got.get("to"))
        kind = got.get("do_chi_tiet")
    else:
        actual, kind = None, repr(got)
    ok = actual == want
    if ok:
        COUNTS[group][0] += 1
        print("OK   %s -> %s..%s (%s)%s" % (name, actual[0], actual[1],
                                            kind, (" " + note) if note else ""))
    else:
        FAILURES.append(name)
        print("SAI  %s -> %s (%s), want %s..%s%s" % (
            name, actual, kind, want[0], want[1],
            (" " + note) if note else ""))


def _check_hoi_lai(name, group, frame, ly_do, note=""):
    """Assert doi_moc(frame) is HoiLai(ly_do)."""
    COUNTS[group][1] += 1
    got = KT.doi_moc(frame, D, NOW, LOAI_SO)
    ok = type(got).__name__ == "HoiLai" and getattr(got, "ly_do", None) == ly_do
    if ok:
        COUNTS[group][0] += 1
        print("OK   %s -> HoiLai(%s)%s" % (name, ly_do, (" " + note) if note else ""))
    else:
        FAILURES.append(name)
        print("SAI  %s -> %s, want HoiLai(%s)%s" % (name, got, ly_do,
                                                     (" " + note) if note else ""))


def main():
    # ---- Group A: bug repro on base (all HONG on base) ----
    # A1: the named bug. _la_khoang_dem reads the 7 as a count and the
    # frame goes to gan_day for 7 weeks instead of one day. The frame
    # carries ngay_tuan (post-fix ticket shape; see module docstring).
    _check("A1 vi thu-7-tuan-truoc", "A",
           _frame("thu 7 tuan truoc", "tuan", "truoc", "thu7"), SAT_LAST_WEEK,
           "bug: 7 weeks, not 1 day")
    # A2/A3: no digit to misread, so the frame falls through to the whole
    # last week instead of the single Saturday.
    _check("A2 en last-Saturday", "A",
           _frame("last Saturday", "tuan", "truoc", "thu7"), SAT_LAST_WEEK,
           "bug: whole last week, not 1 day")
    _check("A3 ko last-Saturday", "A",
           _frame(KO_LAST_SATURDAY, "tuan", "truoc", "thu7"), SAT_LAST_WEEK,
           "bug: whole last week, not 1 day")

    # ---- Group B: post-fix ticket shape (ngay_tuan) ----
    _check("B1 tuan-truoc thu7", "B",
           _frame("thu 7 tuan truoc", "tuan", "truoc", "thu7"),
           SAT_LAST_WEEK, "post-fix field, HONG on base")
    # Week-boundary weekdays of last week: Monday first, Sunday last.
    _check("B2 tuan-truoc thu2", "B",
           _frame("thu 2 tuan truoc", "tuan", "truoc", "thu2"),
           MON_LAST_WEEK, "post-fix field, HONG on base")
    _check("B3 tuan-truoc chu-nhat", "B",
           _frame("chu nhat tuan truoc", "tuan", "truoc", "chu_nhat"),
           SUN_LAST_WEEK, "post-fix field, HONG on base")
    # B4: Friday of THIS week (2026-10-16) is still ahead of D: law B4
    # (GS E476) says a weekday still ahead is an open period with no
    # actual data yet -> the existing HoiLai "tuong_lai" mechanism,
    # never a guessed date and never last week's Friday.
    _check_hoi_lai("B4 tuan-nay thu6", "B",
                   _frame("thu 6 tuan nay", "tuan", "nay", "thu6"), "tuong_lai",
                   "future weekday in current week")
    # B4b: today (Tuesday) IS the weekday named: the open period is cut
    # at today, so the day resolves to today itself.
    _check("B4b tuan-nay thu3 (= hom nay)", "B",
           _frame("thu 3 tuan nay", "tuan", "nay", "thu3"),
           ("2026-10-13", "2026-10-13"), "today is that weekday")
    # B5: bare "thu 7" with no week keeps the CURRENT behaviour. The digit
    # 7 is not a configured weekday name, so the frame falls back to the
    # plain calendar day of its vi_tri (yesterday for truoc, today for
    # nay); the named form "thu bay" still resolves via the weekday path.
    # These pins must stay green after the fix: the fix only touches
    # don_vi tuan frames carrying ngay_tuan.
    _check("B5a thu-7 ngay truoc", "B",
           _frame("thu 7", "ngay", "truoc"), ("2026-10-12", "2026-10-12"),
           "keep current behaviour")
    _check("B5b thu-7 ngay nay", "B",
           _frame("thu 7", "ngay", "nay"), ("2026-10-13", "2026-10-13"),
           "keep current behaviour")
    _check("B5c thu-bay ngay truoc", "B",
           _frame("thu bay", "ngay", "truoc"), SAT_LAST_WEEK,
           "named-weekday control")
    # B6: vi_tri sau/sau_nua (GS E472 #5) is a future period: no data is
    # guessed, the existing HoiLai "tuong_lai" mechanism answers, with
    # or without ngay_tuan.
    _check_hoi_lai("B6a tuan-sau thu2", "B",
                   _frame("thu 2 tuan sau", "tuan", "sau", "thu2"), "tuong_lai",
                   "next-week weekday is future")
    _check_hoi_lai("B6b tuan-sau", "B",
                   _frame("tuan sau", "tuan", "sau"), "tuong_lai",
                   "next week is future")
    _check_hoi_lai("B6c thang sau-nua", "B",
                   _frame("thang sau nua", "thang", "sau_nua"), "tuong_lai",
                   "month after next is future")
    # B7: ngay_tuan on a non-tuan unit is dropped (hieu_cau rule): the
    # frame resolves as a plain last month, never as a weekday of it.
    _check("B7 ngay_tuan + don_vi thang (bo truong)", "B",
           _frame("thang truoc", "thang", "truoc", "thu7"), LAST_MONTH,
           "ngay_tuan dropped, plain last month")
    # B8/B9: week-boundary weekdays in en/ko (Monday first, Sunday last).
    _check("B8 en tuan-truoc thu2", "B",
           _frame("last Monday", "tuan", "truoc", "thu2"),
           MON_LAST_WEEK, "en week-boundary Monday")
    _check("B9 ko tuan-truoc chu-nhat", "B",
           _frame(KO_LAST_SUNDAY, "tuan", "truoc", "chu_nhat"),
           SUN_LAST_WEEK, "ko week-boundary Sunday")

    # ---- Group C: anti-overblock (real counted spans stay gan_day) ----
    _check("C1 7-tuan-truoc", "C",
           _frame("7 tuan truoc", "tuan", "truoc"), WEEK_7,
           "counted span, must not be blocked")
    _check("C2 last-7-weeks", "C",
           _frame("last 7 weeks", "tuan", "truoc"), WEEK_7,
           "counted span, must not be blocked")
    # C3/C4: GS #2 decides N days INCLUDING today. On base doi_moc uses
    # today-n (one day too far); the kind is already gan_day:ngay, i.e.
    # the span is not blocked, only the range is off by one.
    _check("C3 3-ngay-qua", "C",
           _frame("3 ngay qua", "ngay", "truoc"), DAYS_3_INCL_TODAY,
           "GS #2: today-2..today")
    _check("C4 last-3-days", "C",
           _frame("last 3 days", "ngay", "truoc"), DAYS_3_INCL_TODAY,
           "GS #2: today-2..today")

    total_ok = sum(v[0] for v in COUNTS.values())
    total = sum(v[1] for v in COUNTS.values())
    for group in ("A", "B", "C"):
        ok, n = COUNTS[group]
        print("%s: %d/%d ok" % (group, ok, n))
    print("TOTAL: %d/%d ok, %d FAIL, %d CAN-S2 undecided"
          % (total_ok, total, len(FAILURES), len(UNDECIDED)))
    print("%s - %d loi / %d ca (+%d CAN-S2)"
          % ("DAT" if not FAILURES else "HONG", len(FAILURES), total,
             len(UNDECIDED)))
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()

