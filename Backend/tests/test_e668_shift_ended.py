# -*- coding: utf-8 -*-
"""E668 (GS E668 (2)): current_shift when the asked day has no calendar
and the previous day's shift has already ended.

Owner laws 4.5 + H69 (docs/kho-du-lieu-MES.md): a previous-day shift that
has ended (asked time past its segment end) and no shift of the asked day
starting at or before the asked time means NO shift is running now — the
answer must not stretch the previous night's shift over a 24.5-hour window.
Only when the previous-day shift is still running at the asked time (e.g.
02:00 with a 20:00-05:00 night shift) does current_shift keep it.

Expectations are hand-written from the brief (de-bai.md) and the owner laws,
never copied from product code. Direct current_shift_frame calls only:
language (vi/en/ko) is irrelevant, only the time marks matter. No LLM, no
MES, no DB, no docker. Run from Backend: python3 tests/test_e668_shift_ended.py
"""
import io
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import shift_frame  # noqa: E402

PREV = date(2026, 11, 15)
DAY = date(2026, 11, 16)
NEXT = date(2026, 11, 17)
FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m)


def row(shift, start, end, line_id="CA01", day=PREV, factory_code="TMS"):
    return {"factory_code": factory_code, "line_id": line_id, "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


def frame(rows, day, hhmm, factory="TMS", mode="current"):
    return shift_frame.current_shift_frame(rows, factory=factory, day=day,
                                           now=at(day, hhmm), mode=mode)


def no_shift(f):
    return (f["source"], f["start"], f["end"], f["segment_end"], f["name"],
            f["per_line"], f["factory"]) == ("khong_co_ca", None, None, None,
                                              None, {}, None)


# Previous day (15th) only: SHIFT 1 08:00-17:00, SHIFT 2 20:00-05:00.
NIGHT_PREV = [row("SHIFT 1", "2026-11-15 08:00", "2026-11-15 17:00"),
              row("SHIFT 2", "2026-11-15 20:00", "2026-11-16 05:00")]
# Previous day only: one evening shift ending 23:00.
EVENING_PREV = [row("SHIFT 2", "2026-11-15 15:00", "2026-11-15 23:00")]
# Previous day only: overnight shift 18:00-06:00.
OVERNIGHT_PREV = [row("SHIFT 2", "2026-11-15 18:00", "2026-11-16 06:00")]

# --- A: asked day missing, previous night shift ended -> no running shift ---
for _hhmm in ("09:00", "15:00", "20:30", "05:01"):
    check("A ended night shift, asked %s: no shift running" % _hhmm,
          no_shift(frame(NIGHT_PREV, DAY, _hhmm)),
          frame(NIGHT_PREV, DAY, _hhmm))
# The segment end itself is exclusive: at 05:00 the 20:00-05:00 shift is over.
check("A ended night shift, asked 05:00: no shift running",
      no_shift(frame(NIGHT_PREV, DAY, "05:00")), frame(NIGHT_PREV, DAY, "05:00"))

# --- B: previous-day shift still running -> keep it ---
for _hhmm in ("02:00", "04:59"):
    _f = frame(NIGHT_PREV, DAY, _hhmm)
    check("B night shift still running, asked %s: PREV 20:00" % _hhmm,
          (_f["source"], _f["start"], _f["end"], _f["segment_end"], _f["name"], _f["level"])
          == ("lich", at(PREV, "20:00"), at(DAY, "05:00"), at(DAY, "05:00"), "SHIFT 2", "line"), _f)

# --- C: previous-day shift ending 23:00, asked 23:30 next day -> none ---
check("C prev shift ended 23:00, asked 23:30 next day: no shift running",
      no_shift(frame(EVENING_PREV, DAY, "23:30")), frame(EVENING_PREV, DAY, "23:30"))
# Contrast: the same shift asked on its own day after it ended keeps its
# counting frame (4.5 (4)) — only a previous-day resolution is no-shift.
_f = frame(EVENING_PREV, PREV, "23:30")
check("C same-day ended shift, asked 23:30: keeps 15:00 SHIFT 2",
      (_f["source"], _f["start"], _f["end"], _f["segment_end"], _f["name"])
      == ("lich", at(PREV, "15:00"), at(PREV, "23:00"), at(PREV, "23:00"), "SHIFT 2"), _f)

# --- D: overnight shift crossing midnight, still running at 02:00 ---
_f = frame(OVERNIGHT_PREV, DAY, "02:00")
check("D overnight 18:00-06:00, asked 02:00: PREV 18:00",
      (_f["source"], _f["start"], _f["name"]) == ("lich", at(PREV, "18:00"), "SHIFT 2"), _f)

# --- E: one line has today's calendar, the other does not ---
MIXED = NIGHT_PREV + [row("SHIFT 2", "2026-11-15 20:00", "2026-11-16 05:00", line_id="CA02"),
                       row("SHIFT 1", "2026-11-16 08:00", "2026-11-16 17:00", line_id="CA02", day=DAY),
                       row("SHIFT 2", "2026-11-16 20:00", "2026-11-17 05:00", line_id="CA02", day=DAY)]
_f = frame(MIXED, DAY, "09:00")
check("E mixed lines, asked 09:00: CA02 today 08:00, CA01 absent",
      (_f["source"], _f["start"], _f["name"], sorted(_f["per_line"]), _f["factory"])
      == ("lich", at(DAY, "08:00"), "SHIFT 1", ["CA02"], None), _f)
_f = frame(MIXED, DAY, "02:00")
check("E mixed lines, asked 02:00: both lines PREV 20:00",
      (_f["source"], _f["start"], _f["name"], sorted(_f["per_line"]))
      == ("lich", at(PREV, "20:00"), "SHIFT 2", ["CA01", "CA02"]), _f)

# --- F: factory-level calendar ---
FAC_PREV = [row("SHIFT 2", "2026-11-15 20:00", "2026-11-16 05:00", line_id=None)]
check("F factory prev night ended, asked 09:00: no shift running",
      no_shift(frame(FAC_PREV, DAY, "09:00")), frame(FAC_PREV, DAY, "09:00"))
FAC_TODAY = FAC_PREV + [row("SHIFT 1", "2026-11-16 06:00", "2026-11-16 18:00", line_id=None, day=DAY)]
_f = frame(FAC_TODAY, DAY, "10:00")
check("F factory today 06:00, asked 10:00: factory SHIFT 1",
      (_f["source"], _f["start"], _f["name"], _f["level"], _f["per_line"])
      == ("lich", at(DAY, "06:00"), "SHIFT 1", "factory", {}), _f)

# --- G: no calendar on either day -> K1 default, unchanged ---
_f = frame([], DAY, "09:00")
check("G no rows at all, asked 09:00: K1 06:00 mac_dinh",
      (_f["source"], _f["start"], _f["name"]) == ("mac_dinh", at(DAY, "06:00"), "SHIFT 1"), _f)
NEXT_ONLY = [row("SHIFT 1", "2026-11-17 08:00", "2026-11-17 17:00", day=NEXT)]
_f = frame(NEXT_ONLY, DAY, "09:00")
check("G rows only for the next day, asked 09:00: K1 06:00 mac_dinh",
      (_f["source"], _f["start"], _f["name"]) == ("mac_dinh", at(DAY, "06:00"), "SHIFT 1"), _f)

# --- H/I: modes 'first' and 'het' unchanged ---
_f = frame(NIGHT_PREV, DAY, "09:00", mode="first")
check("H mode first, asked day missing: K1 06:00 mac_dinh (unchanged)",
      (_f["source"], _f["start"], _f["name"]) == ("mac_dinh", at(DAY, "06:00"), "SHIFT 1"), _f)
check("I mode het, prev night ended, asked 09:00: None (unchanged)",
      frame(NIGHT_PREV, DAY, "09:00", mode="het") is None,
      frame(NIGHT_PREV, DAY, "09:00", mode="het"))

# --- J: shift_at (reading assignment, law 4.5) is NOT changed ---
_r = shift_frame.shift_at(NIGHT_PREV, at(DAY, "09:00"))
check("J shift_at still assigns 09:00 to PREV 20:00 SHIFT 2",
      (_r["status"], _r["shift"], _r["start"], _r["work_date"])
      == ("ok", "SHIFT 2", at(PREV, "20:00"), "2026-11-15"), _r)
_r = shift_frame.shift_at(NIGHT_PREV, at(DAY, "02:00"))
check("J shift_at still assigns 02:00 to PREV 20:00 SHIFT 2",
      (_r["status"], _r["shift"], _r["start"], _r["work_date"])
      == ("ok", "SHIFT 2", at(PREV, "20:00"), "2026-11-15"), _r)

print(("DAT" if not FAILS else "HONG") + " - %d loi / %d ca" % (len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)
