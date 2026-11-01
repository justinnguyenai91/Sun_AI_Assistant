# -*- coding: utf-8 -*-
"""4.5 lead merge — the G3 gate must reach the G2 warehouse reader.

G2 landed dw_reader.shift_calendar(factory, line_id, work_date) as an async
reader keyed by the integer line_id; G3's gate loader originally looked for
a synchronous shift_calendar_rows(factory, line_code, work_date_iso). This
suite pins the merged contract with hand-written fixtures: the loader
bridges name, date type, line code -> line_id (through the dim_org catalog
cache) and async -> sync; an unmappable line or a failing reader yields
"__loader_failed__" (the gate keeps the block, never a guessed frame); and
a night question resolves end to end to the calendar night frame.

Run: python tests/test_45_lead_merge.py (from Backend). No Groq / MES / DB.
"""
import asyncio
import io
import json
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-lead45", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokLead45-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://lead45:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.planner import nhieu_line_noi  # noqa: E402

fails = []
total = [0]


def check(name, cond):
    total[0] += 1
    if not cond:
        fails.append(name)
        print("SAI:", name)


def row(shift, start, end):
    return {"factory_code": "FAC01", "line_id": 7, "process_id": None, "date": "2026-10-29",
            "shift": shift, "fixed_start_at": start, "fixed_end_at": end,
            "fixed_is_valid": True, "is_valid": True, "excluded": False}


ROWS = [
    row("D001001", "2026-10-29 06:00", "2026-10-29 18:00"),
    row("D001002", "2026-10-29 18:00", "2026-10-30 06:00"),
]
CALLS = []


async def fake_shift_calendar(factory, line_id, work_date):
    CALLS.append((factory, line_id, work_date))
    return [dict(r) for r in ROWS]


async def boom_shift_calendar(factory, line_id, work_date):
    raise RuntimeError("warehouse down")


Q_NIGHT = "sản lượng ca đêm ngày 29/10/2026 line MO01"
Q_DAY = "sản lượng ca ngày 29/10/2026 line MO01"
PLAN = {"kind": "data", "args": {}}

real_reader = dw_reader.shift_calendar
real_sync = getattr(dw_reader, "shift_calendar_rows", None)
real_cache = nhieu_line_noi._PK_CACHE.get("FAC01")
if real_sync is not None:
    del dw_reader.shift_calendar_rows
dw_reader.shift_calendar = fake_shift_calendar
nhieu_line_noi._PK_CACHE["FAC01"] = (time.monotonic() + 600, [
    {"line_code": "MO01", "line_id": 7, "line_state": "ACTIVE"},
    {"line_code": "MO02", "line_id": 8, "line_state": "ACTIVE"},
])

try:
    rows = appmod.load_shift_calendar_rows("FAC01", "MO01", "2026-10-29")
    check("L1 loader returns the G2 rows", rows == ROWS)
    check("L2 reader got (factory, int line_id, date)",
          CALLS == [("FAC01", 7, date(2026, 10, 29))])

    CALLS.clear()
    appmod.load_shift_calendar_rows("FAC01", "7", "2026-10-29")
    check("L3 numeric line key passes through as int", CALLS == [("FAC01", 7, date(2026, 10, 29))])

    CALLS.clear()
    out = appmod.load_shift_calendar_rows("FAC01", "ZZ99", "2026-10-29")
    check("L4 unknown line code -> loader_failed, reader untouched",
          out == "__loader_failed__" and CALLS == [])

    nhieu_line_noi._PK_CACHE["FAC01"] = (time.monotonic() + 600, [
        {"line_code": "MO01", "line_id": 7, "line_state": "ACTIVE"},
        {"line_code": "MO01", "line_id": 9, "line_state": "ACTIVE"},
    ])
    out = appmod.load_shift_calendar_rows("FAC01", "MO01", "2026-10-29")
    check("L5 ambiguous line mapping -> loader_failed, no guess", out == "__loader_failed__")
    nhieu_line_noi._PK_CACHE["FAC01"] = (time.monotonic() + 600, [
        {"line_code": "MO01", "line_id": 7, "line_state": "ACTIVE"},
    ])

    dw_reader.shift_calendar = boom_shift_calendar
    out = appmod.load_shift_calendar_rows("FAC01", "MO01", "2026-10-29")
    check("L6 reader failure -> loader_failed", out == "__loader_failed__")
    dw_reader.shift_calendar = fake_shift_calendar

    res = appmod.resolve_shift_for_question(Q_NIGHT, tool_plan=dict(PLAN, args={}), factory_code="TMS")
    check("L7 night question resolves through the default loader", res["status"] == "ok")
    check("L8 night frame is the calendar night frame 18:00 -> next 06:00",
          res["frame"] is not None and "2026-10-29" in res["frame"]["start"] and "18:00" in res["frame"]["start"]
          and "2026-10-30" in res["frame"]["end"] and "06:00" in res["frame"]["end"])

    res = appmod.resolve_shift_for_question(Q_DAY, tool_plan=dict(PLAN, args={}), factory_code="TMS")
    check("L9 day question resolves to the single day frame 06:00 -> 18:00",
          res["status"] == "ok" and "06:00" in res["frame"]["start"] and "18:00" in res["frame"]["end"]
          and "2026-10-29" in res["frame"]["end"])

    async def _in_loop():
        return appmod.resolve_shift_for_question(Q_NIGHT, tool_plan=dict(PLAN, args={}), factory_code="TMS")

    res = asyncio.run(_in_loop())
    check("L10 bridge also works while an event loop is running", res["status"] == "ok")

    CALLS.clear()
    res = appmod.resolve_shift_for_question("sản lượng ngày 29/10/2026 line MO01",
                                            tool_plan=dict(PLAN, args={}), factory_code="TMS")
    check("L11 non-shift question never calls the reader",
          res["status"] == "not_applicable" and CALLS == [])

    dw_reader.shift_calendar_rows = lambda f, l, d: [dict(r) for r in ROWS]
    CALLS.clear()
    out = appmod.load_shift_calendar_rows("FAC01", "MO01", "2026-10-29")
    check("L12 a synchronous reader, when present, wins over the bridge",
          out == ROWS and CALLS == [])
    del dw_reader.shift_calendar_rows

    # Round 3, item 1: the async request path must await the reader
    # directly. Poison the sync bridge: the async entry points must
    # never touch it (a touch raises and fails the checks below).
    real_bridge = appmod._run_coro_sync

    def _poisoned_bridge(factory):
        raise AssertionError("sync bridge used on the async path")

    appmod._run_coro_sync = _poisoned_bridge
    try:
        async def _async_path():
            rows_a = await appmod.load_shift_calendar_rows_async("FAC01", "MO01", "2026-10-29")
            res_a = await appmod.resolve_shift_for_question_async(Q_NIGHT, tool_plan=dict(PLAN, args={}), factory_code="TMS")
            return rows_a, res_a

        rows_async, res_async = asyncio.run(_async_path())
    finally:
        appmod._run_coro_sync = real_bridge
    check("L13 async loader awaits the G2 reader without the sync bridge", rows_async == ROWS)
    check("L14 async resolve returns the night frame without the sync bridge",
          res_async["status"] == "ok" and res_async["frame"] is not None and "18:00" in res_async["frame"]["start"])

    # Round 3, item 2 (R4): a declaration error raised by the catalog
    # loader must surface from the line-id mapping, sync and async,
    # instead of being swallowed into None / loader_failed.
    from app.adapters import auth_plan as _ap_lm

    real_catalog_loader = nhieu_line_noi.nap_danh_muc_line_pk

    async def _decl_boom(factory):
        raise _ap_lm.CanDangNhapMes()

    nhieu_line_noi.nap_danh_muc_line_pk = _decl_boom
    nhieu_line_noi._PK_CACHE.pop("FAC01", None)
    try:
        surfaced = False
        try:
            appmod._shift_line_id("FAC01", "MO01")
        except _ap_lm.LOI_KHAI_BAO:
            surfaced = True
        check("L15 _shift_line_id re-raises declaration errors (R4)", surfaced)
        surfaced = False
        try:
            asyncio.run(appmod._shift_line_id_async("FAC01", "MO01"))
        except _ap_lm.LOI_KHAI_BAO:
            surfaced = True
        check("L16 _shift_line_id_async re-raises declaration errors (R4)", surfaced)
    finally:
        nhieu_line_noi.nap_danh_muc_line_pk = real_catalog_loader
        nhieu_line_noi._PK_CACHE["FAC01"] = (time.monotonic() + 600, [
            {"line_code": "MO01", "line_id": 7, "line_state": "ACTIVE"},
        ])
finally:
    dw_reader.shift_calendar = real_reader
    if real_sync is not None:
        dw_reader.shift_calendar_rows = real_sync
    if real_cache is None:
        nhieu_line_noi._PK_CACHE.pop("FAC01", None)
    else:
        nhieu_line_noi._PK_CACHE["FAC01"] = real_cache
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print(("CO LOI — %d loi / %d/%d ca dung: " % (len(fails), total[0] - len(fails), total[0])) + ", ".join(fails) if fails
      else "DAT — 0 loi / %d/%d ca dung" % (total[0], total[0]))
sys.exit(1 if fails else 0)
