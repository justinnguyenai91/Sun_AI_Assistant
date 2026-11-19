# -*- coding: utf-8 -*-
"""E722(2)/E694 — a night shift crossing the 06:00 workday boundary keeps
its real calendar end (GS E722(2), docs/kho-du-lieu-MES.md H59).

Hand-written expectations from the ticket, not copied from product code:
the shift belongs to the workday of its start, so a frame starting inside
[06:00 D, 06:00 D+1) but ending after 06:00 D+1 is valid and keeps its
real end (never trimmed to 06:00, never ambiguous). A frame starting
outside the window, a broken frame, or two matching night frames still
ask back. Run: python3 tests/test_e722_cua_so_ca_dem.py (from Backend).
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


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


def row(shift, start, end, day="2026-11-19"):
    return {"factory_code": "FAC01", "line_id": 7, "process_id": 70,
            "date": day, "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


def resolve(rows, selector):
    return shift_frame.resolve_shift_frame(rows, work_date="2026-11-19", selector=selector, factory_code="FAC01", line_id=7)


# (a) Night shift 20:00 D -> 08:00 D+1, the ticket case.
CAL_A = [row("K1", "2026-11-19 08:00", "2026-11-19 20:00"),
         row("K2", "2026-11-19 20:00", "2026-11-20 08:00")]
f = resolve(CAL_A, {"kind": "night"})
check("(a) night 20:00->08:00 is ok, keeps the real end 08:00 D+1",
      f["status"] == "ok" and f["shift"] == "K2" and f["start"] == datetime(2026, 11, 19, 20, 0) and f["end"] == datetime(2026, 11, 20, 8, 0), f)
# End reason: K2 is the last shift, there is no later shift and the next
# day's calendar was not loaded, so _counting_bounds keeps its own segment
# end (the Law C cap only applies when next_day_k1_start is passed).

# (b) Same calendar, by code and by ordinal.
for selector in ({"kind": "code", "value": "K2"}, {"kind": "ordinal", "value": 2}):
    f = resolve(CAL_A, selector)
    check("(b) %s resolves the same night frame" % (selector,),
          f["status"] == "ok" and f["shift"] == "K2" and f["start"] == datetime(2026, 11, 19, 20, 0) and f["end"] == datetime(2026, 11, 20, 8, 0), f)

# (c) Day shift on the same calendar is unchanged.
f = resolve(CAL_A, {"kind": "day"})
check("(c) day is K1 08:00-20:00", f["status"] == "ok" and f["shift"] == "K1" and f["start"] == datetime(2026, 11, 19, 8, 0) and f["end"] == datetime(2026, 11, 19, 20, 0), f)

# (d) The 06:00-boundary calendar is unchanged.
CAL_B = [row("K1", "2026-11-19 06:00", "2026-11-19 18:00"),
         row("K2", "2026-11-19 18:00", "2026-11-20 06:00")]
f = resolve(CAL_B, {"kind": "night"})
check("(d) night 18:00->06:00 is unchanged", f["status"] == "ok" and f["shift"] == "K2" and f["end"] == datetime(2026, 11, 20, 6, 0), f)
f = resolve(CAL_B, {"kind": "day"})
check("(d) day 06:00-18:00 is unchanged", f["status"] == "ok" and f["shift"] == "K1" and f["start"] == datetime(2026, 11, 19, 6, 0) and f["end"] == datetime(2026, 11, 19, 18, 0), f)

# (e) A broken frame (end <= start) never resolves to a frame. Note: such
# a segment is dropped by _row_usable before the guard in
# resolve_shift_frame, so the observable status is no_calendar; the guard
# stays as defence for a merged frame (see CAN-S2).
for start, end in (("2026-11-19 08:00", "2026-11-19 08:00"), ("2026-11-19 08:00", "2026-11-19 07:00")):
    f = resolve([row("X1", start, end)], {"kind": "code", "value": "X1"})
    check("(e) broken frame %s->%s never resolves" % (start[11:], end[11:]), f["status"] != "ok" and f["start"] is None, f)

# (f) SP 02/11 21:0x, docs/kho-du-lieu-MES.md H59 'Nhieu line' line 141
# ('line ca 05:00 tinh tu 05:00'), GS E728/E729: the shift belongs to
# its registered day, and the safety window is [00:00 D, 06:00 D+1),
# so a frame of D starting 05:00 is valid at its real start. End 13:00:
# the only frame, no later shift, next day not loaded, so
# _counting_bounds keeps its own segment end.
f = resolve([row("E1", "2026-11-19 05:00", "2026-11-19 13:00")], {"kind": "code", "value": "E1"})
check("(f) frame starting 05:00 is ok at its real start 05:00, ends 13:00",
      f["status"] == "ok" and f["shift"] == "E1" and f["start"] == datetime(2026, 11, 19, 5, 0) and f["end"] == datetime(2026, 11, 19, 13, 0), f)

# (g) Two night frames still ask back.
CAL_G = [row("K1", "2026-11-19 08:00", "2026-11-19 20:00"),
         row("K2", "2026-11-19 20:00", "2026-11-20 08:00"),
         row("K3", "2026-11-19 22:00", "2026-11-20 06:00")]
f = resolve(CAL_G, {"kind": "night"})
check("(g) two night frames are still ambiguous", f["status"] == "ambiguous" and f["start"] is None, f)

# (h) mode 'first' on calendar (a): _resolve_scope no longer returns None
# for the ambiguous night frame, so current_shift_frame keeps the calendar
# K1 frame (08:00, source lich) instead of falling back to the 06:00
# default K1.
f = shift_frame.current_shift_frame(CAL_A, factory="FAC01", day="2026-11-19", now=datetime(2026, 11, 19, 20, 30), mode="first")
check("(h) first mode keeps the calendar K1 frame 08:00, source lich",
      f is not None and f.get("name") == "K1" and f.get("start") == datetime(2026, 11, 19, 8, 0) and f.get("source") == "lich", f)

print(("CO LOI - %d loi / %d/%d ca dung" % (len(FAILS), COUNT[0] - len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
