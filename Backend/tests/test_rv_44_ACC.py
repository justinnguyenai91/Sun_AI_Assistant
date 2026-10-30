# -*- coding: utf-8 -*-
"""Reviewer extra cases for MUSE-44-ACC (MUSE-R-44-ACC-V2).
Cases NOT in test_44_acceptance.py. Each passes on a correct reference
(design 4.4 sections 4, 5, 8) and fails on a mutant the acceptance suite
lets through: (1) split_period validation skipped when cutoff is None,
(2) raw_serials SQL missing a WHERE filter, where the acceptance fake
filters by its arguments instead of by the SQL text.
Run (from Backend): python tests/test_rv_44_ACC.py
"""
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


def expect_value_error(name, fn):
    try:
        fn()
    except ValueError:
        check(name, True)
    except Exception as e:  # noqa: BLE001
        check(name, False, "wrong exception %s: %s" % (type(e).__name__, e))
    else:
        check(name, False, "no exception")


try:
    from app.planner import scan_compare
    SC_ERR = None
except Exception as e:  # noqa: BLE001
    scan_compare, SC_ERR = None, "%s: %s" % (type(e).__name__, e)

from app.adapters import dw_reader  # noqa: E402

RAW_SERIALS = getattr(dw_reader, "raw_serials", None)
VN = timezone(timedelta(hours=7))


def split_cases():
    if scan_compare is None:
        check("rv split importable", False, SC_ERR)
        return
    sp = scan_compare.split_period
    t0 = datetime(2026, 11, 2, 6, 0, tzinfo=VN)
    t1 = datetime(2026, 11, 3, 6, 0, tzinfo=VN)
    naive = datetime(2026, 11, 2, 6, 0)
    expect_value_error("rv split naive t0 with cutoff None raises ValueError", lambda: sp(naive, t1, None))
    expect_value_error("rv split naive t1 with cutoff None raises ValueError", lambda: sp(t0, naive, None))
    expect_value_error("rv split t0 == t1 with cutoff None raises ValueError", lambda: sp(t0, t0, None))
    expect_value_error("rv split t0 > t1 with cutoff None raises ValueError", lambda: sp(t1, t0, None))


T0 = datetime(2026, 11, 2, 6, 0, tzinfo=VN)
T1 = datetime(2026, 11, 3, 6, 0, tzinfo=VN)
RV_ROWS = [
    ("FAC01", 201, "SN-A", datetime(2026, 11, 2, 10, 0, tzinfo=VN)),
    ("FAC01", 201, "SN-B", datetime(2026, 11, 2, 11, 0, tzinfo=VN)),
    ("FAC01", 202, "SN-EQ", datetime(2026, 11, 2, 12, 0, tzinfo=VN)),
    ("FAC01", 201, "SN-TIME", datetime(2026, 11, 3, 10, 0, tzinfo=VN)),
    ("DJVN1", 201, "SN-FAC", datetime(2026, 11, 2, 12, 0, tzinfo=VN)),
    ("FAC01", 201, None, datetime(2026, 11, 2, 13, 0, tzinfo=VN)),
    ("FAC01", 201, "SN-A", datetime(2026, 11, 2, 14, 0, tzinfo=VN)),
]
SNAPSHOT_VERSION = "raw_tms_20261101"


class FakeStrictWarehouse:
    def __init__(self):
        self.queries = []
        self.comments = {"FAC01": "cutoff=2026-11-02T09:00:00+07:00", "DJVN1": "cutoff=2026-10-30T08:00:00+07:00"}

    async def connect(self, dsn, **kw):
        return FakeStrictConn(self)


class FakeStrictConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    def _answer(self, sql, args):
        w = self.warehouse
        w.queries.append((sql, args))
        if sql == dw_reader.SQL_SNAPSHOT:
            return [(SNAPSHOT_VERSION,)]
        if "thong_so" not in sql:
            raise ValueError("unexpected SQL")
        factory = next((a for a in args if a in ("FAC01", "DJVN1")), None)
        ids = []
        for a in args:
            if isinstance(a, (list, tuple)) and a and all(isinstance(x, int) and not isinstance(x, bool) for x in a):
                ids = list(a)
        stamps = [a for a in args if isinstance(a, datetime)]
        sql_low = sql.lower()
        rows = list(RV_ROWS)
        if "factory =" in sql_low and factory is not None:
            rows = [r for r in rows if r[0] == factory]
        if ("equipment_id = any" in sql_low or "equipment_id in" in sql_low or "equipment_id = $" in sql_low):
            rows = [r for r in rows if r[1] in ids]
        if ("thoi_gian_vn >=" in sql_low or "thoi_gian_vn between" in sql_low) and len(stamps) >= 2:
            rows = [r for r in rows if stamps[0] <= r[3] < stamps[1]]
        labeled = [r for r in rows if r[2]]
        per_eq = {}
        for eq in ids:
            s = {r[2] for r in labeled if r[1] == eq}
            if s:
                per_eq[eq] = len(s)
        total = len({r[2] for r in labeled})
        unlabeled = len(rows) - len(labeled)
        comment = w.comments.get(factory) if factory else None
        present = []
        for r in rows:
            if r[1] not in present:
                present.append(r[1])
        out = [{"is_total": 0, "equipment_id": eq, "serials": per_eq.get(eq, 0),
                "unlabeled": sum(1 for r in rows if r[1] == eq and not r[2]),
                "cutoff": comment, "snapshot": SNAPSHOT_VERSION} for eq in present]
        out.append({"is_total": 1, "equipment_id": None, "serials": total,
                    "unlabeled": unlabeled, "cutoff": comment, "snapshot": SNAPSHOT_VERSION})
        return out

    async def fetch(self, sql, *args):
        return self._answer(sql, args)

    async def fetchrow(self, sql, *args):
        rows = self._answer(sql, args)
        return rows[0] if rows else None

    async def fetchval(self, sql, *args):
        rows = self._answer(sql, args)
        if not rows:
            return None
        first = rows[0]
        return first[0] if isinstance(first, tuple) else next(iter(first.values()))

    async def close(self):
        return None

    def terminate(self):
        return None


def run(coro):
    return asyncio.run(coro)



def raw_cases():
    if RAW_SERIALS is None:
        check("rv raw_serials exists", False, "no attribute raw_serials")
        return
    warehouse = FakeStrictWarehouse()
    real_connect = dw_reader.asyncpg.connect
    saved = {k: os.environ.get(k) for k in ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    try:
        os.environ["DW_READ_ENABLED"] = "true"
        dw_reader.asyncpg.connect = warehouse.connect
        r = run(RAW_SERIALS("FAC01", [201], T0, T1))
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("rv raw equipment filter: FAC01 [201] gives 2 serials", r["serials"] == 2 and by_eq == {201: 2}, (r["serials"], by_eq))
        check("rv raw equipment filter: unlabeled 1", r["unlabeled"] == 1, r["unlabeled"])
        r = run(RAW_SERIALS("FAC01", [201, 202], T0, T1))
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("rv raw time filter: FAC01 [201,202] window gives 3 serials", r["serials"] == 3 and by_eq == {201: 2, 202: 1}, (r["serials"], by_eq))
        r = run(RAW_SERIALS("DJVN1", [201], T0, T1))
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("rv raw factory filter: DJVN1 [201] gives 1 serial", r["serials"] == 1 and by_eq == {201: 1}, (r["serials"], by_eq))
        check("rv raw factory filter: DJVN1 cutoff from its comment", r["cutoff"] == datetime(2026, 10, 30, 8, 0, tzinfo=VN), r["cutoff"])
    finally:
        dw_reader.asyncpg.connect = real_connect
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main():
    split_cases()
    raw_cases()
    print("%d/%d cases correct" % (total - fails, total))
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

