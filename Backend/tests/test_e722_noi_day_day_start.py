# -*- coding: utf-8 -*-
"""E722 day-start wiring (GS E722/E723, follows E719) -- law C now
reaches its two production callers.

E719 added the day_start kwarg to app._shift_resolution_from_rows and
truy_vet_serial.shift_and_workers, but no caller passed it, so law C
had no effect in production. E722 wires the Factory Configuration day
start (dem_serial_service.factory_day_start, the (hour, source) pair)
into:
  - the async shift gate: app.py hands the request's MES service
    (get_oee_service(), the pattern of app.py's other MES reads) and
    the asker's token (_mes_user_token) to
    resolve_shift_for_question_async, which reads factory_day_start
    exactly once per turn and forwards day_start on;
  - the serial trace: dw_reader.truy_vet_serial reads factory_day_start
    once and passes day_start into serial_chain -> shift_and_workers.
The synchronous resolve_shift_for_question reads no service at all:
its day start stays None. Any failure of the auxiliary config read (or
no service) also leaves day_start as None, which is the old behaviour.

Hand-written expectations from the ticket (the ticket's relative
'last night' question is pinned here with an explicit work date so the
suite is date-independent, the pattern of test_45_g3_shift_gate):
(a) async gate with a fake config service (06:00, factory_config):
    D-1 calendar 20:00 -> 06:00, D has no calendar -> the night frame
    is [20:00 D-1, 06:00 D), not stretched to 00:00 D+1;
(b) fake service raising / returning no hour, or no service at all:
    old behaviour, the frame ends 00:00 D+1;
(c) the synchronous resolver never calls factory_day_start (count 0);
(d) the trace through the real dw_reader with a fake config service:
    a 07:00 D scan, after the night shift ended 06:00 D and D has no
    calendar, is NOT attached to the night shift; with no factory
    configuration it still attaches (old behaviour);
(e) factory_day_start is called exactly once per turn / per trace.

Run: python3 tests/test_e722_noi_day_day_start.py (from Backend).
No network, no real MES, no LLM, no DB.
"""
import asyncio
import contextlib
import io
import json
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e722", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokE722-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e722:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader, oee_service  # noqa: E402
from app.dw import truy_vet_serial as tvse  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


PREV = date(2026, 11, 18)
DAY = date(2026, 11, 19)
Q_NIGHT = "s\u1ea3n l\u01b0\u1ee3ng ca \u0111\u00eam ng\u00e0y 18/11/2026 line MO01"
PLAN = {"kind": "data", "args": {}}


def row(shift, start, end, day=PREV, excluded=False):
    return {"factory_code": "FAC01", "line_id": "MO01", "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": excluded}


# D-1 calendar: day shift + night shift 20:00 -> 06:00. MARK is a
# D-dated row that builds no frame (excluded): D was loaded and has
# no calendar.
CAL = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
       row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 06:00")]
MARK = row("SHIFT 1", "2026-11-19 06:00", "2026-11-19 14:00", day=DAY, excluded=True)


class CfgSvc:
    """Fake MES service: factory_start_hour answers like OeeService."""

    def __init__(self, hour="06:00"):
        self.hour = hour
        self.calls = 0

    async def factory_start_hour(self, routing, token=None):
        self.calls += 1
        return self.hour


class BoomSvc:
    def __init__(self):
        self.calls = 0

    async def factory_start_hour(self, routing, token=None):
        self.calls += 1
        raise RuntimeError("fake MES failure")


def resolve_async(svc=None, by_date=None, rows=None):
    if rows is not None:
        async def loader(factory, line, work_date):
            return rows
        return asyncio.run(appmod.resolve_shift_for_question_async(
            Q_NIGHT, tool_plan=dict(PLAN, args={}), saved_ctx={}, factory_code="TMS",
            rows_loader=loader, svc=svc, token="tok-e722"))
    real = appmod.load_shift_calendar_rows_async

    async def fake_loader(factory, line, work_date):
        return list((by_date or {}).get(str(work_date)[:10], []))
    appmod.load_shift_calendar_rows_async = fake_loader
    try:
        return asyncio.run(appmod.resolve_shift_for_question_async(
            Q_NIGHT, tool_plan=dict(PLAN, args={}), saved_ctx={}, factory_code="TMS",
            svc=svc, token="tok-e722"))
    finally:
        appmod.load_shift_calendar_rows_async = real


BY_DATE = {PREV.isoformat(): CAL, DAY.isoformat(): [], "2026-11-17": []}

# (a) + (e): config service -> the night frame stops at its own end
# 06:00 D, and the config is read exactly once for the turn.
svc = CfgSvc()
r = resolve_async(svc=svc, by_date=BY_DATE)
check("(a) async gate, config 06:00: frame is [20:00 D-1, 06:00 D)",
      r["status"] == "ok" and r["frame"]["shift"] == "SHIFT 2"
      and r["frame"]["start"] == "2026-11-18T20:00:00" and r["frame"]["end"] == "2026-11-19T06:00:00", r)
check("(e) factory_start_hour called exactly once for the turn", svc.calls == 1, svc.calls)

# (a) same through a custom async rows_loader (D marker row in rows).
svc = CfgSvc()
r = resolve_async(svc=svc, rows=CAL + [MARK])
check("(a) async gate via rows_loader, config 06:00: frame ends 06:00 D",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-19T06:00:00", r)
check("(e) rows_loader path also reads the config exactly once", svc.calls == 1, svc.calls)

# (b) service failure / no configured hour / no service: old law.
r = resolve_async(svc=BoomSvc(), by_date=BY_DATE)
check("(b) async gate, service raises: frame ends 00:00 D+1 (old behaviour)",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)
r = resolve_async(svc=CfgSvc(hour=None), by_date=BY_DATE)
check("(b) async gate, no configured hour: frame ends 00:00 D+1",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)
r = resolve_async(svc=None, by_date=BY_DATE)
check("(b) async gate, no service: frame ends 00:00 D+1",
      r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)

# (c) the synchronous resolver never touches factory_day_start.
_calls = [0]
_real_fds = dss.factory_day_start


async def _counting_fds(svc_, routing, token=None):
    _calls[0] += 1
    return await _real_fds(svc_, routing, token)


dss.factory_day_start = _counting_fds
try:
    r = appmod.resolve_shift_for_question(Q_NIGHT, tool_plan=dict(PLAN, args={}), saved_ctx={},
                                          factory_code="TMS", rows_loader=lambda f, l, d: CAL + [MARK])
    check("(c) sync resolver keeps the old frame (ends 00:00 D+1)",
          r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)
    check("(c) sync resolver called factory_day_start 0 times", _calls[0] == 0, _calls[0])
    r = resolve_async(svc=None, by_date=BY_DATE)
    check("(c) async without a service also calls factory_day_start 0 times", _calls[0] == 0, _calls[0])
    svc = CfgSvc()
    r = resolve_async(svc=svc, by_date=BY_DATE)
    check("(e) async with a service calls factory_day_start exactly once per turn",
          _calls[0] == 1 and r["frame"]["end"] == "2026-11-19T06:00:00", (_calls[0], r))
finally:
    dss.factory_day_start = _real_fds


# ------------------------------------------------------------ trace (d)
def _run(sql, params):
    """Execute one SQL string of the serial-trace library on hand data."""
    p = list(params)
    if sql == tvse.sql_scans():
        return [(datetime(2026, 11, 19, 7, 0), 101, "ST-A", 201, "P1", 11, "CA01", 900, "261118001", "scan")]
    if sql == tvse.sql_po_core():
        return [(900, "PO-E722", "MOD-E722", "CA01")]
    if sql == tvse.sql_po_count():
        return [(5,)]
    if sql == tvse.sql_equipment():
        return [(101, "EQ-A", "May A")]
    if sql == tvse.sql_calendar():
        rows = [(date(2026, 11, 18), "SHIFT 1", datetime(2026, 11, 18, 8, 0), datetime(2026, 11, 18, 20, 0), True, True, False, 11, None),
                (date(2026, 11, 18), "SHIFT 2", datetime(2026, 11, 18, 20, 0), datetime(2026, 11, 19, 6, 0), True, True, False, 11, None),
                (date(2026, 11, 19), "SHIFT 1", datetime(2026, 11, 19, 6, 0), datetime(2026, 11, 19, 14, 0), True, True, True, 11, None)]
        return [t for t in rows if p[2] <= t[0] <= p[3]]
    if sql == tvse.sql_workforce():
        return [(201, date(2026, 11, 18), "SHIFT 2", "W1", "An")]
    raise AssertionError("SQL outside the serial-trace library: %r" % (sql,))


class FakeConn:
    async def fetch(self, sql, *params):
        return _run(sql, list(params))


def trace_with(svc):
    real_kn = dw_reader._ket_noi
    real_get = oee_service.get_oee_service
    conn = FakeConn()

    @contextlib.asynccontextmanager
    async def fake_kn():
        yield conn
    dw_reader._ket_noi = fake_kn
    oee_service.get_oee_service = lambda: svc
    try:
        return asyncio.run(dw_reader.truy_vet_serial("FAC01", "ST-E722-1"))
    finally:
        dw_reader._ket_noi = real_kn
        oee_service.get_oee_service = real_get


svc = CfgSvc()
out = trace_with(svc)
step = (out.get("steps") or [{}])[0].get("shift") or {}
check("(d) trace via dw_reader, config 06:00: 07:00 D scan is not attached to the night shift",
      out.get("status") == "ok" and step.get("status") == "no_calendar" and step.get("shift") is None
      and step.get("workers") == [], out)
check("(e) trace reads the config exactly once", svc.calls == 1, svc.calls)
out = trace_with(CfgSvc(hour=None))
step = (out.get("steps") or [{}])[0].get("shift") or {}
check("(d) trace via dw_reader, no configuration: 07:00 D still attaches to the night shift (old behaviour)",
      out.get("status") == "ok" and step.get("status") == "ok" and step.get("shift") == "SHIFT 2"
      and [w["worker_code"] for w in step.get("workers") or []] == ["W1"], out)

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
