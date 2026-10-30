# -*- coding: utf-8 -*-
"""Reviewer test for MUSE-44-G2-L2 round 3 (MUSE-R-44-G2-L2-V3, reviewer M3).

Independent behavioural checks for dw_reader.raw_serials and the load_eq
cutoff comment writer. The fake warehouse evaluates the CASE expressions of
the single SQL statement against a catalog written from the warehouse
builder's facts, not from the code under review: build_sun_core stamps the
raw-database name (raw_<src>_<yyyymmdd>) as the COMMENT of the core_tms /
core_djvn schemas and creates the eq_tms / eq_djvn schemas with no comment,
while load_eq stamps cutoff=<ISO 8601 +07:00> as the COMMENT of each
eq_<src>.thong_so parent table. Expectations are stated from the design
(4.4 section 5 as fixed by section 8 / PHAN-HOI v2+v3) in words.

No database, no MES, no network.
"""
import asyncio
import io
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
from app.dw import load_eq  # noqa: E402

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


def expect_error(name, exc, fn):
    try:
        run(fn())
    except exc:
        check(name, True)
    except Exception:
        check(name, False)
    else:
        check(name, False)


# Independent catalog. Dates deliberately differ from the submission's own
# fixtures so a hard-coded answer fails: TMS snapshot 05/01, DJVN 31/12.
NAMESPACE_COMMENTS = {
    "core_tms": "raw_tms_20260105",
    "core_djvn": "raw_djvn_20261231",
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
    """Answers the one fixed statement from the catalog; rows are mutable
    so each probe can reshape the C8 row set."""

    def __init__(self):
        self.fetches = 0
        self.last_args = None
        self.mode = "catalog"  # catalog | preset | no_snapshot_column
        self.rows = []

    async def connect(self, dsn, **kw):
        return FakeConn(self)


class FakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    async def fetch(self, sql, *args):
        if sql != dw_reader.SQL_RAW_SERIALS:
            raise ValueError("unexpected SQL (not the fixed raw_serials statement)")
        w = self.warehouse
        w.fetches += 1
        w.last_args = args
        if w.mode == "preset":
            return [dict(r) for r in w.rows]
        fac = args[0]
        snap_ns = dict(SNAPSHOT_CASE.findall(sql)).get(fac)
        cut_table = dict(CUTOFF_CASE.findall(sql)).get(fac)
        snapshot = NAMESPACE_COMMENTS.get(snap_ns) if snap_ns else None
        cutoff = TABLE_COMMENTS.get(cut_table) if cut_table else None
        rows = [
            {"is_total": 1, "equipment_id": None, "serials": 3, "unlabeled": 2,
             "cutoff": cutoff, "snapshot": snapshot},
            {"is_total": 0, "equipment_id": 10, "serials": 2, "unlabeled": 1,
             "cutoff": cutoff, "snapshot": snapshot},
            {"is_total": 0, "equipment_id": 20, "serials": 2, "unlabeled": 1,
             "cutoff": cutoff, "snapshot": snapshot},
        ]
        if w.mode == "no_snapshot_column":
            for r in rows:
                r.pop("snapshot")
        return rows

    async def close(self):
        return None

    def terminate(self):
        return None


WAREHOUSE = FakeWarehouse()
REAL_CONNECT = dw_reader.asyncpg.connect
T0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
T1 = datetime(2026, 10, 2, tzinfo=timezone.utc)
VN7 = timezone(timedelta(hours=7))


def fresh(mode="catalog", rows=None):
    WAREHOUSE.fetches = 0
    WAREHOUSE.mode = mode
    WAREHOUSE.rows = rows or []
    dw_reader._sem = None


def catalog_cases():
    fresh()
    out = run(dw_reader.raw_serials("TMS", [10, 20], T0, T1))
    check("TMS snapshot comes from the core comment, generic date 05/01",
          out["snapshot"] == "05/01")
    check("TMS cutoff parses with +07:00 preserved",
          out["cutoff"] == datetime(2026, 10, 28, 23, 59, tzinfo=VN7))
    fresh()
    out = run(dw_reader.raw_serials("DJVN", [10, 20], T0, T1))
    check("DJVN snapshot comes from the core comment, generic date 31/12",
          out["snapshot"] == "31/12")
    check("DJVN total is not the sum of per-equipment rows",
          out["serials"] == 3 and out["by_equipment"] == {10: 2, 20: 2})
    fresh()
    out = run(dw_reader.raw_serials("tms", [10], T0, T1))
    check("lowercase routing key still maps to the TMS warehouse code",
          WAREHOUSE.last_args[0] == "FAC01" and out["snapshot"] == "05/01")


def empty_snapshot_case():
    saved = dict(NAMESPACE_COMMENTS)
    NAMESPACE_COMMENTS["core_tms"] = None
    try:
        fresh()
        out = run(dw_reader.raw_serials("TMS", [10, 20], T0, T1))
        check("genuinely empty core comment reads as empty snapshot, counts kept",
              out["snapshot"] == "" and out["serials"] == 3)
    finally:
        NAMESPACE_COMMENTS.update(saved)


def missing_snapshot_column_case():
    fresh(mode="no_snapshot_column")
    raised = False
    try:
        run(dw_reader.raw_serials("TMS", [10, 20], T0, T1))
    except Exception:
        raised = True
    check("missing snapshot column surfaces an error instead of empty snapshot",
          raised)


def total_row_cases():
    rows = [
        {"is_total": 1, "equipment_id": None, "serials": 3, "unlabeled": 2,
         "cutoff": "cutoff=2026-10-28T23:59:00+07:00", "snapshot": "raw_tms_20260918"},
        {"is_total": 0, "equipment_id": "10", "serials": 2, "unlabeled": 1,
         "cutoff": None, "snapshot": "raw_tms_19990101"},
    ]
    fresh(mode="preset", rows=rows)
    out = run(dw_reader.raw_serials("TMS", [10], T0, T1))
    check("cutoff and snapshot come from the total row only",
          out["cutoff"] is not None and out["snapshot"] == "18/09")
    check("string equipment_id is normalised to an int key",
          out["by_equipment"] == {10: 2})
    fresh(mode="preset", rows=[dict(rows[0]), dict(rows[0])])
    expect_error("duplicate total row raises DwUnavailable",
                 dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))


def count_cases():
    def one(serials):
        return [{"is_total": 1, "equipment_id": None, "serials": serials,
                 "unlabeled": 0, "cutoff": None, "snapshot": ""}]
    fresh(mode="preset", rows=one(True))
    expect_error("boolean serials raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    fresh(mode="preset", rows=one(2.5))
    expect_error("fractional serials raises DwUnavailable", dw_reader.DwUnavailable,
                 lambda: dw_reader.raw_serials("TMS", [10], T0, T1))
    fresh(mode="preset", rows=one(4.0))
    out = run(dw_reader.raw_serials("TMS", [10], T0, T1))
    check("integral float serials reads as that integer", out["serials"] == 4)


def cutoff_text_cases():
    def one(comment):
        return [{"is_total": 1, "equipment_id": None, "serials": 1,
                 "unlabeled": 0, "cutoff": comment, "snapshot": ""}]
    fresh(mode="preset", rows=one("cutoff=2026-10-28T23:59:00+07:00 trailing"))
    out = run(dw_reader.raw_serials("TMS", [10], T0, T1))
    check("cutoff comment with trailing extra token gives None", out["cutoff"] is None)
    fresh(mode="preset", rows=one(" cutoff=2026-10-28T23:59:00+07:00 "))
    out = run(dw_reader.raw_serials("TMS", [10], T0, T1))
    check("cutoff comment padded with spaces still parses",
          out["cutoff"] == datetime(2026, 10, 28, 23, 59, tzinfo=VN7))


def load_eq_cases():
    sql = load_eq.cutoff_comment_sql("TMS", datetime(2026, 10, 28, 23, 59))
    check("naive load cutoff is stamped in +07:00",
          "cutoff=2026-10-28T23:59:00+07:00" in sql)
    raised = False
    try:
        load_eq.cutoff_comment_sql("TMS", 12345)
    except load_eq.LoadError:
        raised = True
    except Exception:
        raised = False
    check("non-date load cutoff raises LoadError", raised)


def main():
    saved = {k: os.environ.get(k) for k in ("DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    dw_reader.asyncpg.connect = WAREHOUSE.connect
    try:
        catalog_cases()
        empty_snapshot_case()
        missing_snapshot_column_case()
        total_row_cases()
        count_cases()
        cutoff_text_cases()
        load_eq_cases()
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
