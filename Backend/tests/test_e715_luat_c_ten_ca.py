# -*- coding: utf-8 -*-
"""E715 law C (GS E715(3), GS E717) -- the last shift of a day stops at
its own real end when the next day has a K1 frame.

Hand-written expectations from the ticket and the laws it cites. The
counting bounds come from shift_frame._counting_bounds, shared by
resolve_shift_frame (named/ordinal/code selection) and shift_at
(reading assignment). On the root, the last shift of D-1 with day D
loaded-but-calendarless counted until 00:00 D+1 (owner law 31/10,
pinned for named frames by test_45_v5): with D-1 SHIFT 2 20:00 -> 08:00
D and a K1 frame on D starting 08:00, the segment 08:00 D onward was
counted twice. Law C: when the next day has a K1 frame (its start is
passed as next_day_k1_start), the last shift's upper bound is
min(old bound, its own real end). No K1 -> owner law unchanged. Next
day with a calendar -> the bound stays the next shift's start.

Entry points used here: the 20:00 -> 08:00 calendar is exercised
through shift_at, the caller that assigns this calendar's readings in
production (resolve_shift_frame rejects a frame ending past the 06:00
workday window as ambiguous -- pre-existing law, see CAN-S2); the
ordinal/code equivalence (f) and the same-day-end case (d) are
exercised through resolve_shift_frame on window-legal calendars,
where the same cap applies.

Run: python3 tests/test_e715_luat_c_ten_ca.py (from Backend).
No network, no DB.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import shift_frame  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


PREV = date(2026, 11, 18)
DAY = date(2026, 11, 19)
CFG = ("06:00", "factory_config")


def row(shift, start, end, day=PREV, excluded=False):
    return {"factory_code": "TMS", "line_id": "L1", "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": excluded}


# D-1: day shift + night shift crossing into D. MARK is a D-dated row
# that builds no frame (excluded): it records "D was loaded and has no
# calendar", the state the neighbour loader reports for a K1 day.
CAL_A = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
         row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00")]
MARK = [row("SHIFT 1", "2026-11-19 06:00", "2026-11-19 14:00", day=DAY, excluded=True)]
K1_A = datetime(2026, 11, 19, 8, 0)
check("fixture: k1_frame_start(D) is 08:00 (E703 max rule)",
      shift_frame.k1_frame_start(CFG, DAY, datetime(2026, 11, 19, 9, 0),
                                 rows=CAL_A, line_id="L1") == K1_A)
# ------------------------------------------------ (a) D no calendar +
# K1 at 08:00: a 05:00 reading on D belongs to yesterday's night shift,
# whose counting frame is now [20:00 D-1, 08:00 D).
r = shift_frame.shift_at(CAL_A + MARK, "2026-11-19 05:00", factory_code="TMS",
                         line_id="L1", next_day_k1_start=K1_A)
check("(a) night shift with next-day K1 ends at its own end 08:00 D",
      r["status"] == "ok" and r["shift"] == "SHIFT 2" and r["work_date"] == "2026-11-18"
      and r["start"] == datetime(2026, 11, 18, 20, 0) and r["end"] == datetime(2026, 11, 19, 8, 0), r)

# ------------------------------------------------ (b) D no calendar +
# NO K1: owner law 31/10 unchanged, tail runs until 00:00 D+1.
r = shift_frame.shift_at(CAL_A + MARK, "2026-11-19 05:00", factory_code="TMS", line_id="L1")
check("(b) no K1: last shift still runs until 00:00 D+1 (owner law)",
      r["status"] == "ok" and r["start"] == datetime(2026, 11, 18, 20, 0)
      and r["end"] == datetime(2026, 11, 20, 0, 0), r)

# ------------------------------------------------ (c) D has a calendar:
# the bound stays the next shift's start, even with a K1 value passed.
CAL_C = CAL_A + [row("SHIFT 1", "2026-11-19 06:00", "2026-11-19 14:00", day=DAY),
                 row("SHIFT 2", "2026-11-19 14:00", "2026-11-19 22:00", day=DAY)]
r = shift_frame.shift_at(CAL_C, "2026-11-19 05:00", factory_code="TMS",
                         line_id="L1", next_day_k1_start=K1_A)
check("(c) next day has calendar: end is next shift start 06:00 D, unchanged",
      r["status"] == "ok" and r["shift"] == "SHIFT 2" and r["end"] == datetime(2026, 11, 19, 6, 0), r)
CAL_G = [row("SHIFT 1", "2026-11-18 06:00", "2026-11-18 18:00"),
         row("SHIFT 2", "2026-11-18 18:00", "2026-11-19 06:00"),
         row("SHIFT 1", "2026-11-19 06:00", "2026-11-19 18:00", day=DAY)]
f = shift_frame.resolve_shift_frame(CAL_G, work_date=PREV, selector={"kind": "ordinal", "value": 2},
                                    factory_code="TMS", line_id="L1", next_day_k1_start=K1_A)
check("(c) named frame, next day has calendar: end is next shift start 06:00 D",
      f["status"] == "ok" and f["end"] == datetime(2026, 11, 19, 6, 0), f)

# ------------------------------------------------ (d) last shift ends
# 23:00 the same day + D has K1 at 06:00: frame stops at 23:00.
CAL_D = [row("SHIFT 1", "2026-11-18 06:00", "2026-11-18 14:00"),
         row("SHIFT 2", "2026-11-18 14:00", "2026-11-18 23:00")]
f = shift_frame.resolve_shift_frame(CAL_D, work_date=PREV, selector={"kind": "ordinal", "value": 2},
                                    factory_code="TMS", line_id="L1", next_day_has_calendar=False,
                                    next_day_k1_start=datetime(2026, 11, 19, 6, 0))
check("(d) same-day end 23:00 + next-day K1: named frame ends 23:00 D-1",
      f["status"] == "ok" and f["start"] == datetime(2026, 11, 18, 14, 0)
      and f["end"] == datetime(2026, 11, 18, 23, 0), f)

# ------------------------------------------------ (e) the night frame
# of (a) and today's K1 frame share no minute.
night = shift_frame.shift_at(CAL_A + MARK, "2026-11-19 05:00", factory_code="TMS",
                             line_id="L1", next_day_k1_start=K1_A)
k1_lo, k1_hi = K1_A, K1_A + timedelta(days=1)
overlap = max(timedelta(0), min(night["end"], k1_hi) - max(night["start"], k1_lo))
check("(e) night frame and K1 frame overlap by 0 minutes", overlap == timedelta(0), (night, overlap))
check("(e) night frame end meets the K1 start exactly", night["end"] == k1_lo, night)

# ------------------------------------------------ (f) ordinal and code
# selectors give the same law-C frame as each other (window-legal
# night calendar: night shift 20:00 -> 06:00, K1 of D at 06:00).
CAL_F = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
         row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 06:00")]
K1_F = datetime(2026, 11, 19, 6, 0)
by_ord = shift_frame.resolve_shift_frame(CAL_F, work_date=PREV, selector={"kind": "ordinal", "value": 2},
                                         factory_code="TMS", line_id="L1", next_day_has_calendar=False,
                                         next_day_k1_start=K1_F)
by_code = shift_frame.resolve_shift_frame(CAL_F, work_date=PREV, selector={"kind": "code", "value": "SHIFT 2"},
                                          factory_code="TMS", line_id="L1", next_day_has_calendar=False,
                                          next_day_k1_start=K1_F)
check("(f) code selector frame equals ordinal frame",
      by_code["status"] == "ok" and by_code["start"] == by_ord["start"] and by_code["end"] == by_ord["end"],
      (by_ord, by_code))
check("(f) both stop at the shift's own end 06:00 D (law C via named frame)",
      by_ord["start"] == datetime(2026, 11, 18, 20, 0) and by_ord["end"] == datetime(2026, 11, 19, 6, 0), by_ord)

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
