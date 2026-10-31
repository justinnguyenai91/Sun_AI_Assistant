# -*- coding: utf-8 -*-
"""4.5 G2 acceptance — warehouse shift-calendar read + shift-frame filter.

Expectations are hand-written from kem/thiet-ke-4.5.md section 2 tier 3
and the warehouse schema (core_50_calendar.sql): the calendar is read
by (factory, line_id, date) with bound parameters only, the shift
column holds a shift CODE (D001xxx, not a label), and numbers are
kept only inside the half-open frame [start, end) from
shift_frame.resolve_shift_frame. No network, no DB: dw_reader._run is
replaced by a fake returning dict rows, as other dw_reader tests do.

Run: python tests/test_45_g2_shift_calendar.py (from Backend).
"""
import asyncio
import io
import os
import re
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.planner import shift_frame  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, cond):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name)


def raises(kind, fn):
    try:
        fn()
    except kind:
        return True
    except Exception:
        return False
    return False


DAY = date(2026, 10, 29)
DB_ROWS = [
    {"factory": "FAC01", "line_id": 7, "process_id": 70, "date": DAY, "shift": "D001001",
     "fixed_start_at": datetime(2026, 10, 29, 6, 0), "fixed_end_at": datetime(2026, 10, 29, 18, 0),
     "fixed_is_valid": True, "is_valid": True, "excluded": False},
    {"factory": "FAC01", "line_id": 7, "process_id": 70, "date": DAY, "shift": "D001003",
     "fixed_start_at": datetime(2026, 10, 29, 18, 0), "fixed_end_at": datetime(2026, 10, 30, 6, 0),
     "fixed_is_valid": True, "is_valid": True, "excluded": False},
    {"factory": "FAC01", "line_id": 7, "process_id": 70, "date": DAY, "shift": "D001002",
     "fixed_start_at": datetime(2026, 10, 29, 10, 0), "fixed_end_at": datetime(2026, 10, 29, 12, 0),
     "fixed_is_valid": True, "is_valid": True, "excluded": True},
]

# ---- SQL constant: one table, bound parameters, no interpolation.
sql = dw_reader.SQL_SHIFT_CALENDAR
check("calendar SQL is registered for _run", sql in dw_reader.ALL_SQL)
check("calendar SQL reads only core.fact_work_calendar",
      re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", sql, re.I) == ["core.fact_work_calendar"])
check("calendar SQL binds factory, line_id, date in order",
      "factory = $1 AND line_id = $2 AND date = $3" in sql)
check("calendar SQL has no string-format placeholders", "%" not in sql and "{" not in sql)

# ---- Reader: parameters, mapping to shift_frame column names.
calls = []


async def fake_run(*queries):
    calls.extend(queries)
    return [DB_ROWS]


real_run = dw_reader._run
dw_reader._run = fake_run
try:
    rows = asyncio.run(dw_reader.shift_calendar("FAC01", 7, DAY))
finally:
    dw_reader._run = real_run
check("reader passes (factory, line_id, date) to the constant SQL",
      calls == [(sql, ("FAC01", 7, DAY))])
check("reader maps factory to factory_code and date to ISO text",
      rows[0]["factory_code"] == "FAC01" and rows[0]["date"] == "2026-10-29"
      and rows[0]["line_id"] == 7 and rows[0]["process_id"] == 70)
check("reader keeps shift codes, not labels", [r["shift"] for r in rows] == ["D001001", "D001003", "D001002"])
check("reader does not drop excluded segments (resolver filters them)",
      len(rows) == 3 and rows[2]["excluded"] is True)

# ---- Reader + resolver: the returned rows resolve a night frame.
frame = shift_frame.resolve_shift_frame(rows, work_date="2026-10-29", selector={"kind": "night"},
                                        factory_code="FAC01", line_id=7)
check("returned rows resolve the night frame 18:00 -> 06:00 next day",
      frame["status"] == "ok" and frame["shift"] == "D001003"
      and frame["start"] == datetime(2026, 10, 29, 18, 0) and frame["end"] == datetime(2026, 10, 30, 6, 0))
check("excluded shift alone resolves to no_calendar",
      shift_frame.resolve_shift_frame(rows, work_date="2026-10-29", selector={"kind": "code", "value": "D001002"},
                                      factory_code="FAC01", line_id=7)["status"] == "no_calendar")
# ---- Reader validation happens before any warehouse call.
for name, fn in (("empty factory", lambda: asyncio.run(dw_reader.shift_calendar("", 7, DAY))),
                 ("text line_id", lambda: asyncio.run(dw_reader.shift_calendar("FAC01", "x", DAY))),
                 ("float line_id", lambda: asyncio.run(dw_reader.shift_calendar("FAC01", 7.5, DAY))),
                 ("datetime work_date", lambda: asyncio.run(dw_reader.shift_calendar("FAC01", 7, datetime(2026, 10, 29, 6, 0))))):
    check("reader rejects " + name, raises(dw_reader.DwUnavailable, fn))
calls.clear()
dw_reader._run = fake_run
try:
    asyncio.run(dw_reader.shift_calendar("FAC01", "7", DAY))
finally:
    dw_reader._run = real_run
check("reader accepts a digit-string line_id as 7", calls == [(sql, ("FAC01", 7, DAY))])

# ---- Half-open filter on the night frame.
scans = [{"timestamp": datetime(2026, 10, 29, 17, 59), "qty": 1},
         {"timestamp": datetime(2026, 10, 29, 18, 0), "qty": 2},
         {"timestamp": "2026-10-30T02:00:00", "qty": 3},
         {"timestamp": datetime(2026, 10, 30, 5, 59), "qty": 4},
         {"timestamp": datetime(2026, 10, 30, 6, 0), "qty": 5},
         {"timestamp": None, "qty": 6}, {"qty": 7}, "not-a-row"]
kept = dw_reader.rows_in_shift_frame(scans, frame)
check("filter keeps [start, end): start in, end out, before out",
      [r["qty"] for r in kept] == [2, 3, 4])
check("filter preserves order and does not mutate the input", len(scans) == 8 and kept[0] is scans[1])
check("filter with a custom timestamp key", [r["qty"] for r in dw_reader.rows_in_shift_frame(
    [{"at": datetime(2026, 10, 29, 20, 0), "qty": 9}], frame, timestamp_key="at")] == [9])
for name, bad in (("no_calendar frame", {"status": "no_calendar", "start": None, "end": None}),
                  ("inverted frame", {"status": "ok", "start": datetime(2026, 10, 30, 6, 0), "end": datetime(2026, 10, 29, 18, 0)}),
                  ("missing end", {"status": "ok", "start": datetime(2026, 10, 29, 18, 0), "end": None})):
    check("filter raises on " + name, raises(ValueError, lambda b=bad: dw_reader.rows_in_shift_frame(scans, b)))

print(("CO LOI — %d loi / %d/%d ca dung" % (len(FAILS), COUNT[0] - len(FAILS), COUNT[0])) if FAILS else ("DAT — 0 loi / %d/%d ca dung" % (COUNT[0], COUNT[0])))
sys.exit(1 if FAILS else 0)
