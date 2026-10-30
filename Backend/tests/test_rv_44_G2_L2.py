# -*- coding: utf-8 -*-
"""Reviewer test for MUSE-44-G2-L2 (MUSE-R-44-G2-L2).

Checks the snapshot column of raw_serials the way a real warehouse would
answer it: the fake connection evaluates the two CASE expressions of the
single SQL statement against an independent catalog, instead of returning
preset snapshot values. Catalog facts come from the warehouse builder, not
from the code under review: build_sun_core writes the raw-database name
(e.g. raw_tms_20260918) as the COMMENT of the core_tms/core_djvn schemas,
while the eq_tms/eq_djvn schemas are created without any comment. A reader
that points its snapshot CASE at the eq schema therefore answers snapshot
'' on a real database, while the other readers (which read the core schema
comment) answer dd/mm.

No database, no MES, no network.
"""
import asyncio
import io
import os
import re
import sys
from datetime import datetime, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
os.environ["DW_READ_ENABLED"] = "true"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402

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


# Independent catalog: schema -> comment, table -> comment.
NAMESPACE_COMMENTS = {
    "core_tms": "raw_tms_20260918",
    "core_djvn": "raw_djvn_20260918",
    "eq_tms": None,
    "eq_djvn": None,
}
TABLE_COMMENTS = {
    "eq_tms.thong_so": "cutoff=2026-10-28T23:59:00+07:00",
    "eq_djvn.thong_so": "cutoff=2026-10-28T23:59:00+07:00",
}

SNAPSHOT_CASE = re.compile(
    r"WHEN '([^']+)' THEN obj_description\(to_regnamespace\('([^']+)'\)")
CUTOFF_CASE = re.compile(
    r"WHEN '([^']+)' THEN obj_description\('([^']+)'::regclass")


class FakeWarehouse:
    def __init__(self):
        self.fetches = 0

    async def connect(self, dsn, **kw):
        return FakeConn(self)


class FakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    async def fetch(self, sql, *args):
        if sql != dw_reader.SQL_RAW_SERIALS:
            raise ValueError("unexpected SQL (not the fixed raw_serials statement)")
        self.warehouse.fetches += 1
        fac = args[0]
        snap_ns = dict(SNAPSHOT_CASE.findall(sql)).get(fac)
        cut_table = dict(CUTOFF_CASE.findall(sql)).get(fac)
        snapshot = NAMESPACE_COMMENTS.get(snap_ns) if snap_ns else None
        cutoff = TABLE_COMMENTS.get(cut_table) if cut_table else None
        return [
            {"is_total": 1, "equipment_id": None, "serials": 3, "unlabeled": 2,
             "cutoff": cutoff, "snapshot": snapshot},
            {"is_total": 0, "equipment_id": 10, "serials": 2, "unlabeled": 1,
             "cutoff": cutoff, "snapshot": snapshot},
            {"is_total": 0, "equipment_id": 20, "serials": 2, "unlabeled": 1,
             "cutoff": cutoff, "snapshot": snapshot},
        ]

    async def close(self):
        return None

    def terminate(self):
        return None


WAREHOUSE = FakeWarehouse()
REAL_CONNECT = dw_reader.asyncpg.connect
T0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
T1 = datetime(2026, 10, 2, tzinfo=timezone.utc)


def main():
    saved = {k: os.environ.get(k) for k in ("DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    dw_reader.asyncpg.connect = WAREHOUSE.connect
    try:
        for factory in ("TMS", "DJVN"):
            dw_reader._sem = None
            WAREHOUSE.fetches = 0
            out = run(dw_reader.raw_serials(factory, [10, 20], T0, T1))
            check("%s snapshot is the core-schema comment in dd/mm form" % factory,
                  out["snapshot"] == "18/09")
            check("%s cutoff still parses from the parent-table comment" % factory,
                  out["cutoff"] is not None)
            check("%s serials and by_equipment are unchanged" % factory,
                  out["serials"] == 3 and out["by_equipment"] == {10: 2, 20: 2})
            check("%s uses exactly one fetch" % factory, WAREHOUSE.fetches == 1)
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
