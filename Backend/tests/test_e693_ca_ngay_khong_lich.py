# -*- coding: utf-8 -*-
"""E693 (GS E693(3) + E694 choice C) — a day with no shift calendar.

Hand-written expectations from the ticket and the owner laws it cites
(kho-du-lieu-MES.md: the last shift of the previous day ends at its own
calendar end; after that, a day with no calendar resolves through the K1
frame from the factory configuration, and the answer says there is no
calendar). The S2 measurement on 19/11: line L1 had SHIFT 1 08:00-20:00
and SHIFT 2 20:00-08:00 on 18/11 and no calendar on 19/11, yet the
current frame stayed SHIFT 2 of 18/11 all day, so a count "from the
start of the shift until now" at 20:30 spanned 24.5 hours.

Run: python3 tests/test_e693_ca_ngay_khong_lich.py (from Backend).
No network, no DB.
"""
import io
import os
import sys
from datetime import date, datetime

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


def row(shift, start, end, line_id="L1", day=PREV):
    return {"factory_code": "TMS", "line_id": line_id, "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m)


def frame(rows, day, hhmm, **kw):
    kw.setdefault("day_start", CFG)
    return shift_frame.current_shift_frame(rows, factory="TMS", day=day,
                                           now=at(day, hhmm), **kw)


# ------------------------------------------------ S2 scenario: night shift
# on 18/11, no calendar at all on 19/11.
CAL_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
            row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00")]
for t in ("05:50", "07:30"):
    f = frame(CAL_PREV, DAY, t)
    check("19/11 %s before the night shift ends: still SHIFT 2 of 18/11" % t,
          f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 18, 20, 0)
          and f["end"] == datetime(2026, 11, 19, 8, 0) and f["source"] == "lich", f)
# GS E703: K1 starts at the previous night shift end (replaces E693 06:00)
for t in ("08:00", "09:00", "15:00", "20:30"):
    f = frame(CAL_PREV, DAY, t)
    check("19/11 %s at/after the night shift end 08:00: K1 of 19/11" % t,
          f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 8, 0)
          and f["source"] == "factory_config" and f["level"] == "k1", f)

# ------------------------------------------------ last shift has no end in
# the calendar (open-ended start only): it stops at today's day start.
OPEN_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
             {"factory_code": "TMS", "line_id": "L1", "process_id": None,
              "date": PREV.isoformat(), "shift": "SHIFT 2",
              "fixed_start_at": datetime(2026, 11, 18, 20, 0),
              "fixed_end_at": None, "open_end": True,
              "is_valid": True, "fixed_is_valid": True, "excluded": False}]
f = frame(OPEN_PREV, DAY, "05:50")
check("open-ended night shift at 05:50 (before day start): still running",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 18, 20, 0)
      and f["source"] == "lich", f)
f = frame(OPEN_PREV, DAY, "09:00")
check("open-ended night shift at 09:00: stopped at day start -> K1 06:00",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 6, 0)
      and f["source"] == "factory_config", f)
f = frame(OPEN_PREV, DAY, "04:30", day_start=("05:00", "factory_config"))
check("day_start 05:00, open-ended shift at 04:30: still running",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 18, 20, 0), f)
f = frame(OPEN_PREV, DAY, "05:30", day_start=("05:00", "factory_config"))
check("day_start 05:00 (not hardcoded 06:00): 05:30 -> K1 starts 05:00",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 5, 0)
      and f["source"] == "factory_config", f)
f = frame(OPEN_PREV, DAY, "05:30", day_start=None)
check("no day_start given, open-ended shift at 05:30: still running (default 06:00)",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 18, 20, 0), f)
f = frame(OPEN_PREV, DAY, "06:30", day_start=None)
check("no day_start given: 06:30 -> K1 at the default 06:00, source mac_dinh",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 6, 0)
      and f["source"] == "mac_dinh", f)

# ------------------------------------------------ previous day has no
# night shift at all: its day shift ended on 18/11, so 19/11 is K1 all day.
DAY_ONLY_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00")]
f = frame(DAY_ONLY_PREV, DAY, "05:50")
check("no night shift yesterday, 05:50: K1 (started 18/11 06:00), not lich",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 18, 6, 0)
      and f["source"] == "factory_config", f)
f = frame(DAY_ONLY_PREV, DAY, "09:00")
check("no night shift yesterday, 09:00: K1 of 19/11",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 6, 0)
      and f["source"] == "factory_config", f)

# ------------------------------------------------ several lines: L1 has a
# calendar today, L2 does not.
MULTI = CAL_PREV + [row("SHIFT 1", "2026-11-19 08:00", "2026-11-19 20:00", day=DAY)] + [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00", line_id="L2"), row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00", line_id="L2")]
f = frame(MULTI, DAY, "09:00")
check("multi-line 09:00: L1 keeps today's calendar frame 08:00",
      f["per_line"].get("L1", {}).get("start") == datetime(2026, 11, 19, 8, 0)
      and f["per_line"]["L1"]["name"] == "SHIFT 1", f)
check("multi-line 09:00: L2 has no frame (its caller falls back to K1 for L2)",
      "L2" not in f["per_line"], f)
check("multi-line 09:00: top frame is L1's calendar frame, source lich",
      f["start"] == datetime(2026, 11, 19, 8, 0) and f["source"] == "lich", f)
f = frame(MULTI, DAY, "07:30")
check("multi-line 07:30: both lines still on the previous night shift",
      f["per_line"].get("L1", {}).get("start") == datetime(2026, 11, 18, 20, 0)
      and f["per_line"].get("L2", {}).get("start") == datetime(2026, 11, 18, 20, 0), f)

# ------------------------------------------------ a day WITH a calendar is
# unchanged, including the gap/tail readings of law 4.5 (3)-(4).
CAL_DAY = CAL_PREV + [row("SHIFT 1", "2026-11-19 08:00", "2026-11-19 20:00", day=DAY), row("SHIFT 2", "2026-11-19 20:00", "2026-11-20 08:00", day=DAY)]
f = frame(CAL_DAY, DAY, "05:50")
check("calendar day 05:50: previous night shift still running",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 18, 20, 0)
      and f["source"] == "lich", f)
f = frame(CAL_DAY, DAY, "09:00")
check("calendar day 09:00: SHIFT 1 of today",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 8, 0)
      and f["source"] == "lich", f)
f = frame(CAL_DAY, DAY, "20:30")
check("calendar day 20:30: SHIFT 2 of today",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 19, 20, 0)
      and f["source"] == "lich", f)
GAP_DAY = date(2026, 11, 20)
GAP = [row("SHIFT 1", "2026-11-20 06:00", "2026-11-20 14:00", day=GAP_DAY), row("SHIFT 2", "2026-11-20 15:00", "2026-11-20 23:00", day=GAP_DAY)]
f = frame(GAP, GAP_DAY, "14:30")
check("calendar day, gap 14:30: nearest previous shift (SHIFT 1), no K1",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 20, 6, 0)
      and f["source"] == "lich", f)
f = frame(GAP, GAP_DAY, "23:30")
check("calendar day, after the last shift 23:30: last shift (SHIFT 2), no K1",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 20, 15, 0)
      and f["source"] == "lich", f)

# ------------------------------------------------ Monday morning, Sunday
# has no calendar: never reach back to Saturday.
SAT, MON = date(2026, 11, 21), date(2026, 11, 23)
SAT_MON = [row("SHIFT 1", "2026-11-21 06:00", "2026-11-21 14:00", day=SAT), row("SHIFT 2", "2026-11-21 15:00", "2026-11-21 23:00", day=SAT), row("SHIFT 1", "2026-11-23 06:00", "2026-11-23 18:00", day=MON)]
f = frame(SAT_MON, MON, "05:50")
check("Mon 05:50, Sun no calendar: Monday SHIFT 1, never Saturday",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 23, 6, 0)
      and f["source"] == "lich", f)

# ------------------------------------------------ modes first/het and the
# calendar-error path are unchanged.
FIRST_DAY = [row("SHIFT 1", "2026-11-19 08:00", "2026-11-19 20:00", day=DAY), row("SHIFT 2", "2026-11-19 20:00", "2026-11-20 06:00", day=DAY)]
f = frame(FIRST_DAY, DAY, "20:30", mode="first")
check("first mode on a calendar day: first shift 08:00",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 8, 0), f)
f = frame(CAL_PREV, DAY, "05:50", mode="het")
check("het mode 05:50: previous night shift still containing now wins",
      f is not None and f["start"] == datetime(2026, 11, 18, 20, 0), f)
f = frame(CAL_PREV, DAY, "09:00", mode="het")
check("het mode 09:00 on a no-calendar day: no frame (ask back, never K1)",
      f is None, f)
f = shift_frame.current_shift_frame(None, factory="TMS", day=DAY, now=at(DAY, "10:00"), day_start=("07:00", "factory_config"))
check("calendar read failure: K1 hour with source loi_lich, as before",
      f["start"] == datetime(2026, 11, 19, 7, 0) and f["source"] == "loi_lich", f)

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
