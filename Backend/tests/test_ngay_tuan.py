# -*- coding: utf-8 -*-
"""Weekday inside a week (KHOAN-NGAY-TUAN-TAI-HIEN, M4 round 1, test only).

Reproduces the bug where "thu 7 tuan truoc" resolves to 7 weeks instead of
the single Saturday of last week, and pins the expected post-fix behaviour
(GS E472 #4: new ngay_tuan field on ky_lich, enum thu2..chu_nhat, only with
don_vi tuan + vi_tri truoc/nay; _la_khoang_dem blocked when the frame
carries ngay_tuan) plus the anti-overblock guard for real counted spans
(GS E472 #2: "N ngay qua / last N days" = N days INCLUDING today).

Reference day D = 2026-10-13 (Tuesday). Last week is Mon 2026-10-05 ..
Sun 2026-10-11; this week is Mon 2026-10-12 .. Sun 2026-10-18.

Only doi_moc is called, with hand-written tickets and hand-written
expectations. No find() call, no LLM, no MES, no DB, no network.

Groups: A) bug repro on base (all HONG on base, the DO cases for the fix
round). B) post-fix ticket shape (ngay_tuan): B1/B2/B3 HONG on base (the
field does not exist yet, so doi_moc ignores it; they run and fail loudly,
never skipped); B4 UNDECIDED (CAN-S2, no law yet); B5 regression pins of
the current behaviour for bare "thu 7". C) anti-overblock: real counted
spans must still resolve as gan_day. C1/C2 DAT on base; C3/C4 HONG on
base only on the range (doi_moc uses today-n, GS #2 decides
today-(n-1)..today; the kind gan_day:ngay already holds).

Do NOT add this file to run_all.py while it is red on base; the fix round
adds the one line once it turns green (CAN-S2 for that round).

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

SAT_LAST_WEEK = ("2026-10-10", "2026-10-10")
MON_LAST_WEEK = ("2026-10-05", "2026-10-05")
SUN_LAST_WEEK = ("2026-10-11", "2026-10-11")
WEEK_7 = ("2026-08-25", "2026-10-13")  # today minus 7 weeks .. today
DAYS_3_INCL_TODAY = ("2026-10-11", "2026-10-13")  # GS #2: today-2..today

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


def _undecided(name, group, frame, note):
    """Run the case, report the actual result, assert nothing.

    Used when no existing open-period law decides the expectation: the
    case is counted as CAN-S2, never silently skipped and never given an
    invented expectation.
    """
    got = KT.doi_moc(frame, D, NOW, LOAI_SO)
    UNDECIDED.append(name)
    print("CAN-S2 %s -> %s (%s)" % (name, got, note))


def main():
    # ---- Group A: bug repro on base (all HONG on base) ----
    # A1: the named bug. _la_khoang_dem reads the 7 as a count and the
    # frame goes to gan_day for 7 weeks instead of one day.
    _check("A1 vi thu-7-tuan-truoc", "A",
           _frame("thu 7 tuan truoc", "tuan", "truoc"), SAT_LAST_WEEK,
           "bug: 7 weeks, not 1 day")
    # A2/A3: no digit to misread, so the frame falls through to the whole
    # last week instead of the single Saturday.
    _check("A2 en last-Saturday", "A",
           _frame("last Saturday", "tuan", "truoc"), SAT_LAST_WEEK,
           "bug: whole last week, not 1 day")
    _check("A3 ko last-Saturday", "A",
           _frame(KO_LAST_SATURDAY, "tuan", "truoc"), SAT_LAST_WEEK,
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
    # B4: Friday of THIS week (2026-10-16) is still ahead of D. No existing
    # open-period law decides a single future weekday: cat_ky_mo only cuts
    # ranges at today. No expectation is chosen here; S2 must decide
    # (return 2026-10-16 as-is / ask back / most recent Friday).
    _undecided("B4 tuan-nay thu6", "B",
               _frame("thu 6 tuan nay", "tuan", "nay", "thu6"),
               "future weekday in current week; no law yet")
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

