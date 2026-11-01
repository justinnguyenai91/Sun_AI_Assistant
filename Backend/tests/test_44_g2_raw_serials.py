# -*- coding: utf-8 -*-
"""Design 4.4 (MUSE-44-G2): raw_serials warehouse reader with a fake warehouse.

No database, no MES, no network. The fake connection answers the single
fixed SQL statement only; any other SQL raises, so a second query (for
example a separate cutoff or snapshot lookup) fails instead of passing.
"""
import asyncio
import io
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
os.environ["DW_READ_ENABLED"] = "true"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.dw import load_eq as le  # noqa: E402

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


T0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
T1 = datetime(2026, 10, 2, tzinfo=timezone.utc)
VN7 = timezone(timedelta(hours=7))

ROWS_MAIN = [
    {"is_total": 1, "equipment_id": None, "serials": 3, "unlabeled": 2,
     "cutoff": "cutoff=2026-10-28T23:59:00+07:00", "snapshot": "raw_tms_20260918"},
    {"is_total": 0, "equipment_id": 10, "serials": 2, "unlabeled": 1,
     "cutoff": "cutoff=2026-10-28T23:59:00+07:00", "snapshot": "raw_tms_20260918"},
    {"is_total": 0, "equipment_id": 20, "serials": 2, "unlabeled": 1,
     "cutoff": "cutoff=2026-10-28T23:59:00+07:00", "snapshot": "raw_tms_20260918"},
]


class FakeWarehouse:
    def __init__(self):
        self.reset()

    def reset(self):
        self.rows = [dict(r) for r in ROWS_MAIN]
        self.connects = 0
        self.fetches = 0
        self.last_args = None

    async def connect(self, dsn, **kw):
        self.connects += 1
        return FakeConn(self)


class FakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    async def fetch(self, sql, *args):
        w = self.warehouse
        if sql != dw_reader.SQL_RAW_SERIALS:
            raise ValueError("unexpected SQL (not the fixed raw_serials statement)")
        w.fetches += 1
        w.last_args = args
        return [dict(r) for r in w.rows]

    async def close(self):
        return None

    def terminate(self):
        return None


WAREHOUSE = FakeWarehouse()
REAL_CONNECT = dw_reader.asyncpg.connect


def total_row(cutoff, snapshot):
    return [{"is_total": 1, "equipment_id": None, "serials": 0, "unlabeled": 0,
             "cutoff": cutoff, "snapshot": snapshot}]


def shape_cases():
    WAREHOUSE.reset()
    dw_reader._sem = None
    out = run(dw_reader.raw_serials("TMS", [10, 20], T0, T1))
    check("result keys are exactly the contract", set(out) == {"serials", "by_equipment", "unlabeled", "cutoff", "snapshot"})
    check("total is the DISTINCT count over the whole set, not the sum", out["serials"] == 3)
    check("by_equipment holds one DISTINCT count per equipment", out["by_equipment"] == {10: 2, 20: 2})
    check("unlabeled comes from the total row", out["unlabeled"] == 2)
    check("cutoff parses the parent-table comment", out["cutoff"] == datetime(2026, 10, 28, 23, 59, tzinfo=VN7))
    check("snapshot is the schema comment in dd/mm form", out["snapshot"] == "18/09")
    check("exactly one fetch for one call", WAREHOUSE.fetches == 1)
    check("factory is mapped to the warehouse code and window passed through",
          WAREHOUSE.last_args[0] == "FAC01" and list(WAREHOUSE.last_args[1]) == [10, 20]
          and WAREHOUSE.last_args[2] == T0 and WAREHOUSE.last_args[3] == T1)
    check("SQL is registered for _run", dw_reader.SQL_RAW_SERIALS in dw_reader.ALL_SQL)
    check("SQL touches core.thong_so with GROUPING SETS and DISTINCT (round 7 group 3: core.* only)",
          "core.thong_so" in dw_reader.SQL_RAW_SERIALS and "FROM eq." not in dw_reader.SQL_RAW_SERIALS
          and "GROUPING SETS" in dw_reader.SQL_RAW_SERIALS
          and "count(DISTINCT" in dw_reader.SQL_RAW_SERIALS)
    check("SQL window is half-open [t0, t1)", "thoi_gian_vn >= $3 AND thoi_gian_vn < $4" in dw_reader.SQL_RAW_SERIALS)
    check("SQL reads the cutoff comment and never scans for max", "obj_description" in dw_reader.SQL_RAW_SERIALS
          and "max(" not in dw_reader.SQL_RAW_SERIALS)
    check("SQL filters factory and equipment by parameter only", "factory = $1" in dw_reader.SQL_RAW_SERIALS
          and "equipment_id = ANY($2" in dw_reader.SQL_RAW_SERIALS)
    check("SQL cutoff CASE covers exactly the mapped factory branches",
          "WHEN 'FAC01' THEN obj_description('eq_tms.thong_so'" in dw_reader.SQL_RAW_SERIALS
          and "WHEN 'DJVN1' THEN obj_description('eq_djvn.thong_so'" in dw_reader.SQL_RAW_SERIALS)
    WAREHOUSE.reset()
    WAREHOUSE.rows = [
        {"is_total": 1, "equipment_id": None, "serials": 1, "unlabeled": 0,
         "cutoff": "cutoff=2026-10-28T16:59:00+00:00", "snapshot": "15/09"},
        {"is_total": 0, "equipment_id": 30, "serials": 1, "unlabeled": 0,
         "cutoff": "cutoff=2026-10-28T16:59:00+00:00", "snapshot": "15/09"},
    ]
    dw_reader._sem = None
    out = run(dw_reader.raw_serials("DJVN", [30], T0, T1))
    check("DJVN maps to its own warehouse code", WAREHOUSE.last_args[0] == "DJVN1" and out["by_equipment"] == {30: 1})
    check("cutoff in another timezone still parses as aware", out["cutoff"] is not None
          and out["cutoff"].utcoffset() == timedelta(0))
    check("snapshot already in dd/mm form passes through", out["snapshot"] == "15/09")

def expect_error(name, exc, fn):
    try:
        run(fn())
    except exc:
        check(name, True)
    except Exception:
        check(name, False)
    else:
        check(name, False)


def error_cases():
    WAREHOUSE.reset()
    dw_reader._sem = None
    before = WAREHOUSE.connects
    os.environ["DW_READ_ENABLED"] = "false"
    try:
        expect_error("switch off raises DwUnavailable", dw_reader.DwUnavailable,
                     lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    finally:
        os.environ["DW_READ_ENABLED"] = "true"
    check("switch off opens no connection", WAREHOUSE.connects == before)
    expect_error("empty equipment list raises ValueError", ValueError,
                 lambda: dw_reader.raw_serials("TMS", [], T0, T1))
    expect_error("unknown factory raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("XXX", [10], T0, T1))
    WAREHOUSE.reset()
    WAREHOUSE.rows = total_row("cutoff=2026-10-28T23:59:00+07:00", "")
    WAREHOUSE.rows[0]["serials"] = -1
    expect_error("negative serials raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    WAREHOUSE.reset()
    WAREHOUSE.rows = total_row("cutoff=2026-10-28T23:59:00+07:00", "")
    WAREHOUSE.rows[0]["serials"] = "abc"
    expect_error("unreadable serials raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    WAREHOUSE.reset()
    WAREHOUSE.rows = total_row("cutoff=2026-10-28T23:59:00+07:00", "")
    WAREHOUSE.rows[0]["serials"] = math.nan
    expect_error("NaN serials raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    WAREHOUSE.reset()
    WAREHOUSE.rows = total_row("cutoff=2026-10-28T23:59:00+07:00", "")
    WAREHOUSE.rows[0]["unlabeled"] = -1
    expect_error("negative unlabeled raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    WAREHOUSE.reset()
    WAREHOUSE.rows = [{"is_total": 0, "equipment_id": 10, "serials": 1, "unlabeled": 0,
                       "cutoff": "", "snapshot": ""}]
    expect_error("missing total row raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))


def cutoff_cases():
    for comment, want_none in ((None, True), ("cutoff=not-a-date", True),
                               ("last=2026-10-28T23:59:00+07:00", True),
                               ("cutoff=2026-10-28T23:59:00", True),
                               ("cutoff=2026-10-28T23:59:00+07:00 extra", True)):
        WAREHOUSE.reset()
        WAREHOUSE.rows = total_row(comment, "")
        dw_reader._sem = None
        out = run(dw_reader.raw_serials("TMS", [10], T0, T1))
        check("cutoff comment %r gives None" % (comment,), out["cutoff"] is None if want_none else out["cutoff"] is not None)


def comment_sql_cases():
    sql = le.cutoff_comment_sql("DJVN", datetime(2026, 10, 28, 23, 59, tzinfo=timezone(timedelta(hours=9))))
    check("comment sql names the DJVN parent table", '"eq_djvn"."thong_so"' in sql)
    check("comment sql converts the value to +07:00", "cutoff=2026-10-28T21:59:00+07:00" in sql)
    check("comment sql is a single COMMENT statement", sql.startswith("COMMENT ON TABLE ") and sql.count(";") == 1)
    sql = le.cutoff_comment_sql("TMS", None)
    check("None cutoff clears the comment", '"eq_tms"."thong_so"' in sql and "IS NULL" in sql)
    sql = le.cutoff_comment_sql("DJVN", "2026-10-29 12:00:00+07")
    check("psql-style text with a bare +07 offset parses", "cutoff=2026-10-29T12:00:00+07:00" in sql)
    try:
        le.cutoff_comment_sql("XXX", None)
        check("unknown source raises LoadError", False)
    except le.LoadError:
        check("unknown source raises LoadError", True)
    try:
        le.cutoff_comment_sql("DJVN", "not-a-date")
        check("bad cutoff text raises LoadError", False)
    except le.LoadError:
        check("bad cutoff text raises LoadError", True)
    check("the view definition gains no cutoff column", "cutoff" not in le.view_sql())


# Round 3 (C8): the snapshot CASE must point at the core schemas, not the
# eq schemas. This fake evaluates the CASE expressions in the fixed SQL
# against an independent catalog instead of returning a preset snapshot,
# so pointing the CASE back at an eq schema answers "" and fails here.
SCHEMA_COMMENTS = {"core_tms": "raw_tms_20260918", "core_djvn": "raw_djvn_20260918",
                  "eq_tms": None, "eq_djvn": None}
_SNAPSHOT_CASE_RE = re.compile(r"WHEN '([^']+)' THEN obj_description\(to_regnamespace\('([^']+)'\)")


class SchemaFakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    async def fetch(self, sql, *args):
        if sql != dw_reader.SQL_RAW_SERIALS:
            raise ValueError("unexpected SQL (not the fixed raw_serials statement)")
        self.warehouse.fetches += 1
        fac = args[0]
        schema = dict(_SNAPSHOT_CASE_RE.findall(sql)).get(fac)
        snapshot = SCHEMA_COMMENTS.get(schema) if schema else None
        cutoff = "cutoff=2026-10-28T23:59:00+07:00"
        return [{"is_total": 1, "equipment_id": None, "serials": 3, "unlabeled": 2,
                 "cutoff": cutoff, "snapshot": snapshot},
                {"is_total": 0, "equipment_id": 10, "serials": 2, "unlabeled": 1,
                 "cutoff": cutoff, "snapshot": snapshot},
                {"is_total": 0, "equipment_id": 20, "serials": 2, "unlabeled": 1,
                 "cutoff": cutoff, "snapshot": snapshot}]

    async def close(self):
        return None

    def terminate(self):
        return None


class SchemaFakeWarehouse:
    def __init__(self):
        self.fetches = 0

    async def connect(self, dsn, **kw):
        return SchemaFakeConn(self)


def snapshot_schema_cases():
    warehouse = SchemaFakeWarehouse()
    check("snapshot CASE points at the core schemas, not the eq schemas",
          "WHEN 'FAC01' THEN obj_description(to_regnamespace('core_tms')" in dw_reader.SQL_RAW_SERIALS
          and "WHEN 'DJVN1' THEN obj_description(to_regnamespace('core_djvn')" in dw_reader.SQL_RAW_SERIALS)
    dw_reader.asyncpg.connect = warehouse.connect
    try:
        for factory in ("TMS", "DJVN"):
            dw_reader._sem = None
            warehouse.fetches = 0
            out = run(dw_reader.raw_serials(factory, [10, 20], T0, T1))
            check("%s snapshot is the core-schema comment in dd/mm form" % factory, out["snapshot"] == "18/09")
            check("%s cutoff still parses from the parent-table comment" % factory, out["cutoff"] is not None)
            check("%s serials and by_equipment are unchanged" % factory,
                  out["serials"] == 3 and out["by_equipment"] == {10: 2, 20: 2})
            check("%s uses exactly one fetch" % factory, warehouse.fetches == 1)
    finally:
        dw_reader.asyncpg.connect = WAREHOUSE.connect


def main():
    saved = {k: os.environ.get(k) for k in ("DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    dw_reader.asyncpg.connect = WAREHOUSE.connect
    try:
        shape_cases()
        error_cases()
        cutoff_cases()
        comment_sql_cases()
        snapshot_schema_cases()
    finally:
        dw_reader.asyncpg.connect = REAL_CONNECT
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d cases correct" % (n - fails, n))
    print("Passed: %d/%d" % (n - fails, n))
    sys.exit(1 if fails else 0)


main()
