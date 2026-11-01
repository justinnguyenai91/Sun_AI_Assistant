# -*- coding: utf-8 -*-
"""4.5 round 5 — assign a reading to its shift (owner law, 31/10).

Expectations are hand-written from PHAN-HOI-v5, not from product code:
a reading belongs to the nearest shift whose start is <= the reading
time, on the same line, looking back at most one calendar day; when no
such shift exists it belongs to the first shift of the reading's own
day. A segment flagged invalid (is_valid / fixed_is_valid false) is
still a shift segment — only excluded segments leave the calendar.
The counting frame of a shift is [its start, the next shift's start);
the last shift of a day whose next day has no calendar runs until
00:00 two days later, and the first shift of a day whose previous day
has no calendar starts at 00:00 of its own day (readings on the
previous day never belong to it: the look-back is one day from the
reading's own date).

Run: python tests/test_45_v5_shift_assignment.py (from Backend).
"""
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import shift_frame  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, cond):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name)


def row(factory, line, day, shift, start, end, **kw):
    base = {"factory_code": factory, "line_id": line, "process_id": None,
            "date": day, "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}
    base.update(kw)
    return base


def two_shift_day(factory, line, day):
    """Owner example calendar: shift 1 06:00-14:00, shift 2 15:00-23:00."""
    return [row(factory, line, day, "D001001", day + " 06:00", day + " 14:00"),
            row(factory, line, day, "D001002", day + " 15:00", day + " 23:00")]


D0, D, D1 = "2026-10-28", "2026-10-29", "2026-10-30"
CAL = two_shift_day("FAC01", 7, D0) + two_shift_day("FAC01", 7, D)


def at(rows, moment, **kw):
    return shift_frame.shift_at(rows, moment, factory_code="FAC01", line_id=7, **kw)


# ---- The four owner cases on the 06-14 / 15-23 calendar.
r = at(CAL, "2026-10-29 05:50")
check("05:50 with a previous-day calendar -> last shift of the previous day",
      r["status"] == "ok" and r["shift"] == "D001002" and r["work_date"] == D0)
r = at(two_shift_day("FAC01", 7, D), "2026-10-29 05:50")
check("05:50 without a previous-day calendar -> first shift of the current day",
      r["status"] == "ok" and r["shift"] == "D001001" and r["work_date"] == D)
r = at(CAL, "2026-10-29 10:00")
check("10:00 inside shift 1 -> shift 1", r["shift"] == "D001001" and r["work_date"] == D)
r = at(CAL, "2026-10-29 14:30")
check("14:30 in the gap between shifts -> nearest previous shift (shift 1)",
      r["shift"] == "D001001" and r["work_date"] == D)
r = at(CAL, "2026-10-29 23:30")
check("23:30 after the last shift -> last shift", r["shift"] == "D001002" and r["work_date"] == D)
r = at(CAL, "2026-10-30 03:00")
check("03:00 next morning -> last shift of the previous day",
      r["shift"] == "D001002" and r["work_date"] == D)

# ---- Look back at most one day: Saturday has a calendar, Sunday does
# not, Monday 05:50 must fall to Monday shift 1, never to Saturday.
SAT, MON = "2026-10-31", "2026-11-02"
cal_sat_mon = two_shift_day("FAC01", 7, SAT) + two_shift_day("FAC01", 7, MON)
r = at(cal_sat_mon, "2026-11-02 05:50")
check("look-back stops at one day (Sat calendar, Sun none, Mon 05:50 -> Mon shift 1)",
      r["status"] == "ok" and r["shift"] == "D001001" and r["work_date"] == MON)
# ---- Counting frames: [start of the shift, start of the next shift).
cal_with_next = two_shift_day("FAC01", 7, D) + two_shift_day("FAC01", 7, D1)
f = shift_frame.resolve_shift_frame(cal_with_next, work_date=D, selector={"kind": "ordinal", "value": 1},
                                    factory_code="FAC01", line_id=7)
check("shift 1 counting frame covers the gap up to shift 2 start",
      f["status"] == "ok" and f["start"] == datetime(2026, 10, 29, 6, 0) and f["end"] == datetime(2026, 10, 29, 15, 0))
f = shift_frame.resolve_shift_frame(cal_with_next, work_date=D, selector={"kind": "ordinal", "value": 2},
                                    factory_code="FAC01", line_id=7)
check("last shift counting frame ends at the first shift start of the next day",
      f["status"] == "ok" and f["start"] == datetime(2026, 10, 29, 15, 0) and f["end"] == datetime(2026, 10, 30, 6, 0))
f = shift_frame.resolve_shift_frame(two_shift_day("FAC01", 7, D), work_date=D,
                                    selector={"kind": "ordinal", "value": 2},
                                    factory_code="FAC01", line_id=7, next_day_has_calendar=False)
check("last shift with no next-day calendar runs until 00:00 two days later",
      f["status"] == "ok" and f["end"] == datetime(2026, 10, 31, 0, 0))
f = shift_frame.resolve_shift_frame(two_shift_day("FAC01", 7, D), work_date=D,
                                    selector={"kind": "ordinal", "value": 1},
                                    factory_code="FAC01", line_id=7, prev_day_has_calendar=False)
check("first shift with no previous-day calendar starts at 00:00 of its own day",
      f["status"] == "ok" and f["start"] == datetime(2026, 10, 29, 0, 0) and f["end"] == datetime(2026, 10, 29, 15, 0))
f = shift_frame.resolve_shift_frame(CAL, work_date=D, selector={"kind": "ordinal", "value": 1},
                                    factory_code="FAC01", line_id=7)
check("first shift with a previous-day calendar keeps its own start",
      f["status"] == "ok" and f["start"] == datetime(2026, 10, 29, 6, 0))
f = shift_frame.resolve_shift_frame(two_shift_day("FAC01", 7, D), work_date=D,
                                    selector={"kind": "ordinal", "value": 2},
                                    factory_code="FAC01", line_id=7)
check("next day not loaded -> last shift keeps its own end (nothing invented)",
      f["status"] == "ok" and f["end"] == datetime(2026, 10, 29, 23, 0))

# ---- Invalid segments still build the shift (DJVN1 line 41, 30/10:
# day shift 06:00-14:30 valid + 14:30-18:00 fixed_is_valid=false).
djvn = [row("DJVN1", 41, "2026-10-30", "D001001", "2026-10-30 06:00", "2026-10-30 14:30"),
        row("DJVN1", 41, "2026-10-30", "D001001", "2026-10-30 14:30", "2026-10-30 18:00",
            fixed_is_valid=False)]
f = shift_frame.resolve_shift_frame(djvn, work_date="2026-10-30", selector={"kind": "code", "value": "D001001"},
                                    factory_code="DJVN1", line_id=41)
check("invalid segment extends the day-shift frame to 18:00",
      f["status"] == "ok" and f["start"] == datetime(2026, 10, 30, 6, 0) and f["end"] == datetime(2026, 10, 30, 18, 0))
r = shift_frame.shift_at(djvn, "2026-10-30 16:00", factory_code="DJVN1", line_id=41)
check("16:00 inside the invalid segment belongs to the day shift",
      r["status"] == "ok" and r["shift"] == "D001001" and r["work_date"] == "2026-10-30")
# ---- An excluded segment never builds a shift.
djvn_ex = [row("DJVN1", 41, "2026-10-30", "D001001", "2026-10-30 06:00", "2026-10-30 14:30"),
           row("DJVN1", 41, "2026-10-30", "D001009", "2026-10-30 14:30", "2026-10-30 18:00", excluded=True),
           row("DJVN1", 41, "2026-10-30", "D001002", "2026-10-30 18:00", "2026-10-30 23:00")]
r = shift_frame.shift_at(djvn_ex, "2026-10-30 16:00", factory_code="DJVN1", line_id=41)
check("16:00 over an excluded segment belongs to the previous real shift",
      r["status"] == "ok" and r["shift"] == "D001001")
check("excluded shift code resolves to no_calendar",
      shift_frame.resolve_shift_frame(djvn_ex, work_date="2026-10-30", selector={"kind": "code", "value": "D001009"},
                                      factory_code="DJVN1", line_id=41)["status"] == "no_calendar")

# ---- Night shift crossing midnight (FAC01 style, 18:00-06:00).
night = [row("FAC01", 7, "2026-10-28", "D001003", "2026-10-28 18:00", "2026-10-29 06:00"),
         row("FAC01", 7, "2026-10-29", "D001003", "2026-10-29 18:00", "2026-10-30 06:00"),
         row("FAC01", 7, "2026-10-30", "D001003", "2026-10-30 18:00", "2026-10-31 06:00")]
r = at(night, "2026-10-30 03:00")
check("03:00 belongs to the night shift started the previous day",
      r["status"] == "ok" and r["shift"] == "D001003" and r["work_date"] == "2026-10-29")
r = at(night, "2026-10-29 20:00")
check("20:00 belongs to that day's night shift", r["shift"] == "D001003" and r["work_date"] == "2026-10-29")
r = at(night, "2026-10-29 17:00")
check("17:00 in the daytime gap belongs to the previous night shift",
      r["shift"] == "D001003" and r["work_date"] == "2026-10-28")

# ---- No calendar anywhere near -> no_calendar, never a guessed shift.
check("no rows -> no_calendar", at([], "2026-10-29 10:00")["status"] == "no_calendar")
check("bad moment -> ambiguous", at(CAL, "not-a-time")["status"] == "ambiguous")
check("other factory rows -> no_calendar",
      shift_frame.shift_at(two_shift_day("DJVN1", 7, D), "2026-10-29 10:00",
                           factory_code="FAC01", line_id=7)["status"] == "no_calendar")

print(("CO LOI \u2014 %d loi / %d/%d ca dung" % (len(FAILS), COUNT[0] - len(FAILS), COUNT[0])) if FAILS else ("DAT \u2014 0 loi / %d/%d ca dung" % (COUNT[0], COUNT[0])))
sys.exit(1 if FAILS else 0)
