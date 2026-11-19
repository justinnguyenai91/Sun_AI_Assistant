# -*- coding: utf-8 -*-
"""E719 law C wiring (GS E719, follows E715) -- the two production
callers of shift_frame now pass the next day's K1 start.

Hand-written expectations from the ticket and the laws it cites. E715
added next_day_k1_start to _counting_bounds / resolve_shift_frame /
shift_at, but no production caller passed it, so law C had no effect:
app.py _shift_resolution_from_rows (named-shift gate) and
dw/truy_vet_serial.shift_and_workers (reading assignment). Both now
take the Factory Configuration day start as the (hour, source) pair of
dem_serial_service.factory_day_start -- the same source
current_shift_start uses -- and, only when the day after the frame has
no calendar, compute the K1 start through shift_frame.law_c_k1_start
(k1_frame_start, the E703 rule) and pass it on. No factory
configuration -> nothing is passed and the owner law of 31/10 stands.

(a) goes through the app function with a window-legal night calendar
(20:00 -> 06:00). GS E726 (E722(2)): a frame ending after the 06:00
workday window keeps its real calendar end -- only the start must lie
in the window -- so the ticket's 20:00 -> 08:00 calendar resolves ok
in (a2) with counting frame [20:00 D-1, 08:00 D), and the same frame
is exercised for real through the serial trace in (d), whose caller
assigns readings through shift_at.
(e) Neither wired function reads question text (the app function
receives a selector and a work date, the trace receives a moment), so
this ticket has no en/ko text surface and no language case applies.

Run: python3 tests/test_e719_noi_day_luat_c.py (from Backend).
No network, no MES, no LLM, no DB.
"""
import io
import json
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e719", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokE719-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e719:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.dw import truy_vet_serial as tvs  # noqa: E402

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
DEFAULT_PAIR = ("06:00", "mac_dinh")


def row(shift, start, end, day=PREV, excluded=False):
    return {"factory_code": "TMS", "line_id": "L1", "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": excluded}


# ------------------------------------------------------------- app path
# Window-legal D-1 calendar: day shift + night shift 20:00 -> 06:00.
CAL_APP = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
           row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 06:00")]
CAL_APP_NEXT = CAL_APP + [row("SHIFT 1", "2026-11-19 06:00", "2026-11-19 14:00", day=DAY)]
CAL_APP_2008 = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
                row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00")]


def resolve_app(rows, **kw):
    out = {"status": "not_applicable", "selector": {"kind": "night"},
           "work_date": PREV.isoformat(), "line": "L1", "frame": None, "loader_used": False}
    return appmod._shift_resolution_from_rows(out, {"kind": "night"}, PREV.isoformat(),
                                              "L1", "TMS", rows, **kw)


# (a) D has no calendar + Factory Configuration 06:00: the night frame
# stops at its own end 06:00 D instead of counting over the K1 day.
r = resolve_app(CAL_APP, next_day_has_calendar=False, day_start=CFG)
check("(a) app night frame with next-day K1 is [20:00 D-1, 06:00 D)",
      r["status"] == "ok" and r["frame"]["shift"] == "SHIFT 2"
      and r["frame"]["start"] == "2026-11-18T20:00:00" and r["frame"]["end"] == "2026-11-19T06:00:00", r)

# (b) Same calendar, NO Factory Configuration: owner law 31/10, the
# bound stretches to 00:00 D+1. A default-sourced pair is not a factory
# configuration either.
r = resolve_app(CAL_APP, next_day_has_calendar=False)
check("(b) app night frame without factory configuration ends 00:00 D+1",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)
r = resolve_app(CAL_APP, next_day_has_calendar=False, day_start=DEFAULT_PAIR)
check("(b) default-sourced day start is not a factory configuration: ends 00:00 D+1",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)

# (c) D has a calendar: nothing changes, with or without configuration;
# the bound stays the next shift's start 06:00 D.
r = resolve_app(CAL_APP_NEXT, next_day_has_calendar=True, day_start=CFG)
check("(c) app night frame, next day has calendar + K1 pair: end is next shift start 06:00 D",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-19T06:00:00", r)
r = resolve_app(CAL_APP_NEXT, next_day_has_calendar=True)
check("(c) app night frame, next day has calendar, no pair: end is next shift start 06:00 D",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-19T06:00:00", r)

# (a2) The ticket's 20:00 -> 08:00 calendar through the resolver is ok
# (GS E726, E722(2)): H59 takes the frame from the registered calendar
# and the night shift belongs to the workday of its start, so the end
# past next 06:00 keeps the real 08:00 end; E703 puts the next day's K1
# start at max(config 06:00, this shift's 08:00 end), so Law C caps the
# counting frame at that real end 08:00 D instead of stretching it.
r = resolve_app(CAL_APP_2008, next_day_has_calendar=False, day_start=CFG)
check("(a2) app 20:00-08:00 calendar resolves ok with frame [20:00, 08:00)",
      r["status"] == "ok" and r["frame"] is not None and r["frame"]["shift"] == "SHIFT 2"
      and r["frame"]["start"] == "2026-11-18T20:00:00" and r["frame"]["end"] == "2026-11-19T08:00:00", r)


# ------------------------------------------------------- serial trace
# The real 20:00 -> 08:00 night calendar. MARK is a D-dated row that
# builds no frame (excluded): D was loaded and has no calendar.
CAL_TV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
          row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00")]
MARK = [row("SHIFT 1", "2026-11-19 06:00", "2026-11-19 14:00", day=DAY, excluded=True)]
WF = [{"process_id": 7, "work_date": PREV, "shift_code": "SHIFT 2",
       "worker_code": "W1", "worker_name": "An"}]

# (d) 07:00 D is inside the night shift (counting frame ends 08:00 D):
# still attached to it, workers included.
r = tvs.shift_and_workers(CAL_TV + MARK, WF, datetime(2026, 11, 19, 7, 0),
                          line_id="L1", process_id=7, day_start=CFG)
check("(d) trace 07:00 D still attaches to the D-1 night shift and its workers",
      r["status"] == "ok" and r["shift"] == "SHIFT 2" and r["work_date"] == "2026-11-18"
      and r["worker_status"] == "ok" and [w["worker_code"] for w in r["workers"]] == ["W1"], r)

# (d) 09:00 D is after the night shift's real end and D has no calendar
# but a K1 frame: it is NOT attached to the D-1 night shift.
r = tvs.shift_and_workers(CAL_TV + MARK, WF, datetime(2026, 11, 19, 9, 0),
                          line_id="L1", process_id=7, day_start=CFG)
check("(d) trace 09:00 D with next-day K1 is not attached to the D-1 night shift",
      r["status"] == "no_calendar" and r["shift"] is None and r["work_date"] is None
      and r["workers"] == [] and r["worker_status"] == "no_calendar", r)

# (d) Without a factory configuration (nothing passed, or only a
# default-sourced pair) the owner law is unchanged: 09:00 D still
# attaches to the night shift whose counting bound stretches on.
r = tvs.shift_and_workers(CAL_TV + MARK, WF, datetime(2026, 11, 19, 9, 0),
                          line_id="L1", process_id=7)
check("(d) trace 09:00 D without day_start still attaches to the night shift (owner law)",
      r["status"] == "ok" and r["shift"] == "SHIFT 2" and r["work_date"] == "2026-11-18", r)
r = tvs.shift_and_workers(CAL_TV + MARK, WF, datetime(2026, 11, 19, 9, 0),
                          line_id="L1", process_id=7, day_start=DEFAULT_PAIR)
check("(d) trace 09:00 D with default-sourced pair still attaches to the night shift",
      r["status"] == "ok" and r["shift"] == "SHIFT 2" and r["work_date"] == "2026-11-18", r)
r = tvs.shift_and_workers(CAL_TV + MARK, WF, datetime(2026, 11, 19, 7, 0),
                          line_id="L1", process_id=7)
check("(d) trace 07:00 D without day_start attaches to the night shift (unchanged)",
      r["status"] == "ok" and r["shift"] == "SHIFT 2" and r["work_date"] == "2026-11-18", r)

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
