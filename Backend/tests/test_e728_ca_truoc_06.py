# -*- coding: utf-8 -*-
"""E728 — a shift registered for date D starting before 06:00 D is valid
at its real start (SP 02/11 H59 'Nhieu line', GS E728).

Hand-written expectations from the ticket, not copied from product code:
the shift belongs to the workday of its registered calendar date
(frame["date"]), not to the 06:00 window. The safety bound
[00:00 D, 06:00 D+1) only rejects a frame whose start contradicts its
registered date. Run: python3 tests/test_e728_ca_truoc_06.py (from Backend).
No network, no DB.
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
DAY = "2026-11-19"


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


def row(shift, start, end, day=DAY, line_id=7):
    return {"factory_code": "FAC01", "line_id": line_id, "process_id": 70,
            "date": day, "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


def resolve(rows, selector, line_id=7):
    return shift_frame.resolve_shift_frame(rows, work_date=DAY, selector=selector,
                                           factory_code="FAC01", line_id=line_id)


# (a) Line A, date D: K1 05:00-13:00, K2 13:00-21:00; by code and by ordinal 1.
CAL_A = [row("K1", "2026-11-19 05:00", "2026-11-19 13:00"),
         row("K2", "2026-11-19 13:00", "2026-11-19 21:00")]
for selector in ({"kind": "code", "value": "K1"}, {"kind": "ordinal", "value": 1}):
    f = resolve(CAL_A, selector)
    check("(a) %s: K1 05:00 is ok at its real start 05:00 D" % (selector,),
          f["status"] == "ok" and f["shift"] == "K1"
          and f["start"] == datetime(2026, 11, 19, 5, 0)
          and f["end"] == datetime(2026, 11, 19, 13, 0), f)

# (b) Same calendar, ordinal 2 -> K2 ok; K1's counting bound is 13:00 (checked in (a)).
f = resolve(CAL_A, {"kind": "ordinal", "value": 2})
check("(b) ordinal 2: K2 ok 13:00-21:00",
      f["status"] == "ok" and f["shift"] == "K2"
      and f["start"] == datetime(2026, 11, 19, 13, 0)
      and f["end"] == datetime(2026, 11, 19, 21, 0), f)

# (c) Two lines, same date D: A runs 05:00, B runs 06:00 — each line counts
# from its own shift start (H59 'Nhieu line').
grid = [row("K1", "2026-11-19 05:00", "2026-11-19 13:00", line_id=7),
        row("K1", "2026-11-19 06:00", "2026-11-19 14:00", line_id=8)]
f = resolve(grid, {"kind": "code", "value": "K1"}, line_id=7)
check("(c) line A: K1 starts 05:00", f["status"] == "ok" and f["start"] == datetime(2026, 11, 19, 5, 0), f)
f = resolve(grid, {"kind": "code", "value": "K1"}, line_id=8)
check("(c) line B: K1 starts 06:00", f["status"] == "ok" and f["start"] == datetime(2026, 11, 19, 6, 0), f)

# (d) Safety bound: a frame of D starting before 00:00 D or at/after
# 06:00 D+1 contradicts its registered date and stays ambiguous.
# The lower bound itself (00:00 D) is valid.
f = resolve([row("E1", "2026-11-18 23:00", "2026-11-19 07:00")], {"kind": "code", "value": "E1"})
check("(d) frame of D starting 23:00 D-1 is ambiguous", f["status"] == "ambiguous" and f["start"] is None, f)
f = resolve([row("E1", "2026-11-20 06:00", "2026-11-20 14:00")], {"kind": "code", "value": "E1"})
check("(d) frame of D starting 06:00 D+1 is ambiguous", f["status"] == "ambiguous" and f["start"] is None, f)
f = resolve([row("E1", "2026-11-19 00:00", "2026-11-19 08:00")], {"kind": "code", "value": "E1"})
check("(d) frame of D starting exactly 00:00 D is ok", f["status"] == "ok" and f["start"] == datetime(2026, 11, 19, 0, 0), f)

# (e) A broken frame (end <= start) never resolves to a frame. Note: such
# a segment is dropped by _row_usable before the guard in
# resolve_shift_frame, so the observable status is no_calendar; the guard
# stays as defence for a merged frame (same precedent as E722 (e)).
for start, end in (("2026-11-19 08:00", "2026-11-19 08:00"), ("2026-11-19 08:00", "2026-11-19 07:00")):
    f = resolve([row("X1", start, end)], {"kind": "code", "value": "X1"})
    check("(e) broken frame %s->%s never resolves" % (start[11:], end[11:]), f["status"] != "ok" and f["start"] is None, f)

# (f) Two frames matching 'day' still ask back.
f = resolve(CAL_A, {"kind": "day"})
check("(f) two day frames are still ambiguous", f["status"] == "ambiguous" and f["start"] is None, f)

# (g) Control: the 06:00/18:00 calendar and the E722(2) night shift are unchanged.
CAL_G = [row("K1", "2026-11-19 06:00", "2026-11-19 18:00"),
         row("K2", "2026-11-19 18:00", "2026-11-20 06:00")]
f = resolve(CAL_G, {"kind": "day"})
check("(g) day 06:00-18:00 is unchanged", f["status"] == "ok" and f["shift"] == "K1" and f["start"] == datetime(2026, 11, 19, 6, 0) and f["end"] == datetime(2026, 11, 19, 18, 0), f)
f = resolve(CAL_G, {"kind": "night"})
check("(g) night 18:00-06:00 D+1 is unchanged", f["status"] == "ok" and f["shift"] == "K2" and f["end"] == datetime(2026, 11, 20, 6, 0), f)
CAL_N = [row("K1", "2026-11-19 08:00", "2026-11-19 20:00"),
         row("K2", "2026-11-19 20:00", "2026-11-20 08:00")]
f = resolve(CAL_N, {"kind": "night"})
check("(g) E722(2) night 20:00-08:00 D+1 keeps its real end", f["status"] == "ok" and f["shift"] == "K2" and f["start"] == datetime(2026, 11, 19, 20, 0) and f["end"] == datetime(2026, 11, 20, 8, 0), f)

# (h) mode 'first' on calendar (a): _resolve_scope no longer returns None
# for the 05:00 first shift, so current_shift_frame keeps the calendar
# K1 frame (05:00, source lich) instead of falling back to K1.
f = shift_frame.current_shift_frame(CAL_A, factory="FAC01", day=DAY, now=datetime(2026, 11, 19, 10, 0), mode="first")
check("(h) first mode keeps the calendar K1 frame 05:00, source lich",
      f is not None and f.get("name") == "K1" and f.get("start") == datetime(2026, 11, 19, 5, 0) and f.get("source") == "lich", f)

print(("CO LOI - %d loi / %d/%d ca dung" % (len(FAILS), COUNT[0] - len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
