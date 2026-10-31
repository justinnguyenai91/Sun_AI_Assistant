# -*- coding: utf-8 -*-
"""4.4 round 2 (G4): all-process scan table + dw_reader.scan_all_serials.

Expectations come from the round-2 design (kem/thiet-ke-4.4-vong2-g3-g4.md)
and the task statement, never from the code under test:
  - the new table keeps every process step: its filter is the scan filter
    WITHOUT final_yn, while the old fact_production_scan filter keeps it;
  - the reader counts DISTINCT serials over the whole station set (a serial
    scanned at two stations counts once), only serial rows (qty = 1) enter
    serials, manual rows (qty > 1) stay separate, unlabeled and dropped rows
    are counted on their own, the window is half-open, and the cutoff comes
    from the build-time table comment inside the same single query.
The fake warehouse applies ONLY the filters whose condition is present in
the SQL text it receives, so dropping a WHERE condition turns this red.
Run (from Backend): python tests/test_44v2_g4_scan_all.py
"""
import asyncio
import io
import os
import sys
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
os.environ["DW_READ_ENABLED"] = "true"
os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
os.environ["DW_READ_TIMEOUT_S"] = "3"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.dw import build_core as bc  # noqa: E402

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

# (factory, station, serial, qty, hour offset from T0 in hours)
ROWS = [
    ("FAC01", "WS1", "S1", 1, 4),
    ("FAC01", "WS1", "S1", 1, 5),
    ("FAC01", "WS1", "S2", 1, 6),
    ("FAC01", "WS2", "S2", 1, 4.5),
    ("FAC01", "WS2", "S3", 1, 17),
    ("FAC01", "WS1", None, 1, 6.5),
    ("FAC01", "WS1", "", 1, 6.75),
    ("FAC01", "WS1", "S9", 5, 7),
    ("FAC01", "WS1", "S8", 0, 7.5),
    ("FAC01", "WS1", "S5", 1, 0),
    ("FAC01", "WS1", "S4", 1, 24),
    ("DJVN1", "WS1", "S7", 1, 4),
]
CUTOFF_COMMENT = "cutoff=2026-10-28T23:59:00+07:00"


class FakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    async def fetch(self, sql, *args):
        w = self.warehouse
        if sql != dw_reader.SQL_SCAN_ALL_SERIALS:
            raise ValueError("unexpected SQL (not the fixed scan_all statement)")
        w.fetches += 1
        w.last_args = args
        if w.mode == "bad":
            return [{"serials": -1, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
                     "dropped_rows": 0, "cutoff": CUTOFF_COMMENT, "snapshot": "raw_tms_20260918"}]
        fac, codes, t0, t1 = args
        t0n = t0.astimezone(VN7).replace(tzinfo=None)
        t1n = t1.astimezone(VN7).replace(tzinfo=None)
        base = T0.replace(tzinfo=None)
        picked = []
        for fac_r, station, serial, qty, off in ROWS:
            when = base + timedelta(hours=off)
            if "factory =" in sql and fac_r != fac:
                continue
            if "workstation_code = ANY" in sql and station not in codes:
                continue
            if "scan_time_vn >=" in sql and when < t0n:
                continue
            if "scan_time_vn <" in sql and when >= t1n:
                continue
            picked.append((serial, qty))
        serials = {s for s, q in picked if q == 1 and s}
        return [{"serials": len(serials),
                 "unlabeled": sum(1 for s, q in picked if q == 1 and not s),
                 "manual_rows": sum(1 for s, q in picked if q is not None and q > 1),
                 "manual_qty": sum(q for s, q in picked if q is not None and q > 1),
                 "dropped_rows": sum(1 for s, q in picked if q is None or q <= 0),
                 "cutoff": CUTOFF_COMMENT, "snapshot": "raw_tms_20260918"}]

    async def close(self):
        return None

    def terminate(self):
        return None


class FakeWarehouse:
    def __init__(self):
        self.fetches = 0
        self.connects = 0
        self.mode = "ok"
        self.last_args = None

    async def connect(self, dsn, **kw):
        self.connects += 1
        return FakeConn(self)


WAREHOUSE = FakeWarehouse()
dw_reader.asyncpg.connect = WAREHOUSE.connect

def reader_cases():
    dw_reader._sem = None
    out = run(dw_reader.scan_all_serials("TMS", ["WS1", "WS2"], T0, T1))
    check("result keys are exactly the source contract plus cutoff/snapshot",
          set(out) == {"serials", "unlabeled", "manual_rows", "manual_qty", "dropped_rows", "cutoff", "snapshot"})
    check("serials is DISTINCT over the whole station set (S1,S2,S3,S5)", out["serials"] == 4)
    check("unlabeled counts serial rows without a label", out["unlabeled"] == 2)
    check("manual rows stay separate", out["manual_rows"] == 1 and out["manual_qty"] == 5)
    check("dropped counts non-positive qty rows", out["dropped_rows"] == 1)
    check("cutoff parses the build-time comment", out["cutoff"] == datetime(2026, 10, 28, 23, 59, tzinfo=VN7))
    check("exactly one fetch for one call", WAREHOUSE.fetches == 1)
    check("factory mapped and stations passed as parameters",
          WAREHOUSE.last_args[0] == "FAC01" and list(WAREHOUSE.last_args[1]) == ["WS1", "WS2"])
    sql = dw_reader.SQL_SCAN_ALL_SERIALS
    check("SQL counts DISTINCT serial_no", "count(DISTINCT" in sql and "serial_no" in sql)
    check("SQL never computes cutoff with max(", "max(" not in sql.lower())
    check("SQL reads the comment in the same statement", "obj_description" in sql)
    check("no station code (a caller value) appears in the SQL text", "WS1" not in sql and "WS2" not in sql)

    try:
        run(dw_reader.scan_all_serials("TMS", [], T0, T1))
        check("empty station list raises ValueError", False)
    except ValueError:
        check("empty station list raises ValueError", True)
    WAREHOUSE.mode = "bad"
    try:
        run(dw_reader.scan_all_serials("TMS", ["WS1"], T0, T1))
        check("negative count raises DwUnavailable", False)
    except dw_reader.DwUnavailable:
        check("negative count raises DwUnavailable", True)
    WAREHOUSE.mode = "ok"
    real_enabled = dw_reader.enabled
    dw_reader.enabled = lambda: False
    connects_before = WAREHOUSE.connects
    try:
        run(dw_reader.scan_all_serials("TMS", ["WS1"], T0, T1))
        check("disabled reader raises DwUnavailable", False)
    except dw_reader.DwUnavailable:
        check("disabled reader raises DwUnavailable before any connection", WAREHOUSE.connects == connects_before)
    dw_reader.enabled = real_enabled


def build_cases():
    check("new table filter drops final_yn", "final_yn" not in bc.SCAN_ALL_FILTER)
    check("old scan filter keeps final_yn", "final_yn" in bc.SCAN_FILTER)
    check("new filter keeps live/cancel/reflect conditions",
          "i_cancel_time IS NULL" in bc.SCAN_ALL_FILTER and "i_reflect = 'Y'" in bc.SCAN_ALL_FILTER
          and "i_state" in bc.SCAN_ALL_FILTER)
    check("new table is in ALL_TABLES but not in FACT_TABLES",
          bc.SCAN_ALL_TABLE in bc.ALL_TABLES and bc.SCAN_ALL_TABLE not in bc.FACT_TABLES)
    check("kg tables are still the last two of ALL_TABLES", bc.ALL_TABLES[-2:] == bc.KG_TABLES)
    check("fact_filter applies the go-live cut for DJVN",
          bc.fact_filter(bc.SCAN_ALL_TABLE, "DJVN1").startswith(bc.SCAN_ALL_FILTER)
          and "2026-06-01" in bc.fact_filter(bc.SCAN_ALL_TABLE, "DJVN1"))
    check("fact_filter for TMS is the plain filter", bc.fact_filter(bc.SCAN_ALL_TABLE, "FAC01") == bc.SCAN_ALL_FILTER)
    path = os.path.join(BACKEND, "app", "dw", "sql", "core_21_scan_all.sql")
    sql = open(path, encoding="utf-8").read()
    check("load SQL uses the shared filter variable", ":scan_all_filter" in sql)
    check("load SQL takes the serial from the label join", "serial_label_id" in sql and "label_no" in sql)
    check("load SQL joins the label on the (serial_label_id, serial_label_factory_code) pair",
          "lb.label_id = s.serial_label_id AND lb.i_factory_code = s.serial_label_factory_code" in sql
          and "lb.i_factory_code = s.i_factory_code" not in sql)
    check("load SQL converts scan time to Vietnam time", "interval '7 hours'" in sql)
    check("load SQL has no final_yn condition", "final_yn" not in sql)
    check("load SQL indexes the reader access paths",
          "(factory, scan_time_vn)" in sql and "(workstation_code, scan_time_vn)" in sql)
    check("load SQL stamps the cutoff comment at build time", "COMMENT ON TABLE" in sql and "cutoff=" in sql)


reader_cases()
build_cases()
print("DAT — 0 loi / %d/%d ca dung" % (n, n) if fails == 0 else "CO LOI — %d loi / %d/%d ca dung" % (fails, n - fails, n))
sys.exit(1 if fails else 0)

