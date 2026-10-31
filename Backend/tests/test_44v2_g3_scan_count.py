# -*- coding: utf-8 -*-
"""4.4 round 2 (G3): scan_count_service with injected fake readers.

Expectations are written from the design (kem/thiet-ke-4.4-vong2-g3-g4.md)
and rules L2-L7, with hand-written numbers: both sources and the signed gap
are always reported, verdict is always None, a missing source is never
turned into zero, a node without a machine is never read from source (ii),
a straddling period merges warehouse + API parts and keeps the boundary,
and the production-day axis is 06:00 -> 06:00 unless the caller passes a
different factory day-start hour.
Run (from Backend): python tests/test_44v2_g3_scan_count.py
"""
import ast
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader, eq_raw_api, scan_count_service as scs  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def run(coro):
    return asyncio.run(coro)


VN7 = timezone(timedelta(hours=7))
T0 = datetime(2026, 10, 1, 6, 0, tzinfo=VN7)
T1 = datetime(2026, 10, 2, 6, 0, tzinfo=VN7)
MID = datetime(2026, 10, 1, 18, 0, tzinfo=VN7)
NODE = {"node_type": "line", "code": "L1", "has_machine": True, "stations_without_machine": ["WS2"]}


def counted(serials, cutoff, unlabeled=0, manual_rows=0, manual_qty=0, dropped=0):
    return {"serials": serials, "unlabeled": unlabeled, "manual_rows": manual_rows,
            "manual_qty": manual_qty, "dropped_rows": dropped, "cutoff": cutoff, "snapshot": "x"}


def dw_of(value):
    async def _fn(a, b):
        return value
    return _fn


def api_of(value):
    async def _fn(a, b):
        return {"serials": value, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0}
    return _fn


def window_cases():
    a, b = scs.production_day_window(date(2026, 10, 1))
    check("production day window is 06:00 -> next 06:00 VN", (a, b) == (T0, T1))
    a, b = scs.production_day_window(date(2026, 10, 1), 0)
    check("caller day-start hour is honoured", a.hour == 0 and b.hour == 0 and (b - a).days == 1)
    try:
        scs.production_day_window(date(2026, 10, 1), 24)
        check("hour 24 raises ValueError", False)
    except ValueError:
        check("hour 24 raises ValueError", True)


def both_sources_cases():
    out = run(scs.count_scans("FAC01", NODE, ["WS1", "WS2"], [10], T0, T1,
                              source1_dw=dw_of(counted(100, T1)), source2_dw=dw_of(counted(97, T1))))
    check("both sources are returned", out["source1"]["serials"] == 100 and out["source2"]["serials"] == 97)
    check("gap is signed (source2 - source1)", out["gap"] == -3)
    check("gap_pct is rounded to 1 decimal", out["gap_pct"] == -3.0)
    check("verdict is always None", out["verdict"] is None)
    check("no boundary inside the warehouse period", out["boundaries"] == {"source1": None, "source2": None})
    txt = scs.render(out, "vi")
    check("render states the 06:00 axis", "06:00" in txt)
    check("render prints both numbers", "100 serial" in txt and "97 serial" in txt)
    check("render names the station without a machine", "WS2" in txt)
    check("render has no pass/fail wording", "đạt" not in txt and "không đạt" not in txt)


def unavailable_cases():
    out = run(scs.count_scans("FAC01", NODE, ["WS1"], [10], T0, T1,
                              source1_dw=dw_of(counted(50, T1)), source2_dw=dw_of(counted(0, T0))))
    check("period after the cutoff with no API answer -> source2 None, never 0",
          out["source2"] is None and out["source2_reason"] == "unavailable" and out["gap"] is None)
    txt = scs.render(out, "vi")
    check("render says source (ii) has no figure", "không có số" in txt)
    check("render still prints source (i)", "50 serial" in txt)
    try:
        run(eq_raw_api.fetch_raw_serials("FAC01", [10], T0, T1))
        check("eq_raw_api raises unavailable while the shape is unrecorded", False)
    except eq_raw_api.EqRawApiUnavailable:
        check("eq_raw_api raises unavailable while the shape is unrecorded", True)


def no_machine_cases():
    calls = {"n": 0}

    async def spy(a, b):
        calls["n"] += 1
        return counted(1, T1)

    node = {"node_type": "process", "code": "P9", "has_machine": False, "stations_without_machine": []}
    out = run(scs.count_scans("FAC01", node, ["WS9"], [], T0, T1,
                              source1_dw=dw_of(counted(12, T1)), source2_dw=spy))
    check("source (ii) reader is never called for a node without a machine", calls["n"] == 0)
    check("reason is no_machine and gap is None", out["source2_reason"] == "no_machine" and out["gap"] is None)
    check("render says only source (i) applies", "không có máy" in scs.render(out, "vi"))


def straddle_cases():
    out = run(scs.count_scans("FAC01", NODE, ["WS1"], [10], T0, T1,
                              source1_dw=dw_of(counted(10, MID)), source1_api=api_of(5),
                              source2_dw=dw_of(counted(20, MID)), source2_api=api_of(1)))
    check("straddling source merges warehouse + API parts", out["source1"]["serials"] == 15 and out["source2"]["serials"] == 21)
    check("boundary is the cutoff", out["boundaries"]["source1"] == MID and out["boundaries"]["source2"] == MID)
    check("render states the boundary", "mốc kho" in scs.render(out, "vi"))
    out2 = run(scs.count_scans("FAC01", NODE, ["WS1"], [10], T0, T1,
                               source1_dw=dw_of(counted(10, MID)),
                               source2_dw=dw_of(counted(20, T1))))
    check("straddling source with no API part is unavailable, not the partial count",
          out2["source1"] is None and out2["source1_reason"] == "unavailable")


def validation_cases():
    try:
        run(scs.count_scans("FAC01", NODE, ["WS1"], [10], datetime(2026, 10, 1, 6, 0), T1,
                            source1_dw=dw_of(counted(1, T1)), source2_dw=dw_of(counted(1, T1))))
        check("naive t0 raises ValueError (no timezone guessing)", False)
    except ValueError:
        check("naive t0 raises ValueError (no timezone guessing)", True)
    tree = ast.parse(open(os.path.join(BACKEND, "app", "adapters", "scan_count_service.py"), encoding="utf-8").read())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    check("service imports no error/OEE/downtime module (L5)",
          not any(any(k in name for k in ("oee", "loss", "defect", "dung_may")) for name in imported))


def warehouse_down_cases():
    async def down_index(factory):
        raise dw_reader.DwUnavailable("dw off")
    try:
        run(scs.chay({"filters": {"factoryCode": "FAC01"}, "args": {"node_code": "WS1", "day": "2026-10-01"},
                      "text": "scan count WS1 2026-10-01", "locale": "en"}, index_loader=down_index))
        check("warehouse down raises ScanClarify, not a raw error", False)
    except scs.ScanClarify as e:
        check("warehouse down raises ScanClarify, not a raw error", e.reason == "warehouse_unavailable")
        check("warehouse-down text renders in en", "not reachable" in e.text("en"))


window_cases()
both_sources_cases()
unavailable_cases()
no_machine_cases()
straddle_cases()
validation_cases()
warehouse_down_cases()
print("DAT — 0 loi / %d/%d ca dung" % (n, n) if fails == 0 else "CO LOI — %d loi / %d/%d ca dung" % (fails, n - fails, n))
sys.exit(1 if fails else 0)

