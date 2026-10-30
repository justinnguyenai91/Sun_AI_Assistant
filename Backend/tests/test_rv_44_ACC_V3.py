# -*- coding: utf-8 -*-
"""Reviewer extra cases for MUSE-44-ACC (MUSE-R-44-ACC-V3, reviewer M2).

Cases NOT in test_44_acceptance.py and NOT in the round-2 reviewer suite.
Each case passes on a correct reference (design 4.4 sections 4, 5, 8) and
fails on a raw_serials mutant that the round-3 acceptance suite lets
through: the equipment filter written as a scalar equality or as a
literal IN list instead of a parameterized ANY / IN list.

Why the acceptance suite lets those mutants through: its fake applies
the equipment filter whenever the SQL text contains the pattern
"equipment_id = $" (test_44_acceptance.py, FakeRawConn._answer), so a
scalar equality fed with a list, and a literal IN list, both get the
caller's equipment list from the arguments instead of from the SQL.
Its leaked-value check only looks for factory and serial values, never
for numeric equipment ids. A real database would reject
"equipment_id = $2" with a list argument, and would answer a literal
IN list with the hardcoded machines, not the requested ones.

This suite's fake is therefore stricter in exactly that place: the
equipment filter is applied ONLY when the SQL binds the list through a
placeholder ("equipment_id = ANY($..." or "equipment_id IN ($...").
Anything else leaves the rows unfiltered, so the counts below go wrong.
The SQL-text check at the end makes the same point directly: no
requested equipment id may appear as a literal in the statement text.

Run (from Backend): python tests/test_rv_44_ACC.py
"""
import asyncio
import os
import re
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


try:
    from app.planner import scan_compare
    SC_ERR = None
except Exception as e:  # noqa: BLE001
    scan_compare, SC_ERR = None, "%s: %s" % (type(e).__name__, e)

from app.adapters import dw_reader  # noqa: E402

RAW_SERIALS = getattr(dw_reader, "raw_serials", None)
VN = timezone(timedelta(hours=7))

T0 = datetime(2026, 11, 10, 6, 0, tzinfo=VN)
T1 = datetime(2026, 11, 11, 6, 0, tzinfo=VN)
# (factory, equipment_id, serial_no, thoi_gian_vn); hand-counted below.
RV3_ROWS = [
    ("FAC01", 301, "SN-R1", datetime(2026, 11, 10, 10, 0, tzinfo=VN)),
    ("FAC01", 301, "SN-R2", datetime(2026, 11, 10, 11, 0, tzinfo=VN)),
    ("FAC01", 301, "SN-R1", datetime(2026, 11, 10, 12, 0, tzinfo=VN)),
    ("FAC01", 302, "SN-R1", datetime(2026, 11, 10, 13, 0, tzinfo=VN)),
    ("FAC01", 302, "SN-R3", datetime(2026, 11, 10, 14, 0, tzinfo=VN)),
    ("FAC01", 301, None, datetime(2026, 11, 10, 15, 0, tzinfo=VN)),
    ("FAC01", 301, "SN-OUT", T1),
    ("FAC01", 999, "SN-OTHER", datetime(2026, 11, 10, 12, 0, tzinfo=VN)),
    ("DJVN1", 301, "SN-DJ", datetime(2026, 11, 10, 12, 0, tzinfo=VN)),
    ("FAC01", 301, "SN-EARLY", datetime(2026, 11, 10, 5, 0, tzinfo=VN)),
]
SNAPSHOT_VERSION = "raw_tms_20261109"

class FakeStrictWarehouse:
    def __init__(self):
        self.queries = []
        self.comments = {"FAC01": "cutoff=2026-11-09T08:00:00+07:00",
                         "DJVN1": "cutoff=2026-11-08T08:00:00+07:00"}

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
        factory = next((a for a in args if isinstance(a, str)), None)
        ids = []
        for a in args:
            if isinstance(a, (list, tuple)) and a and all(isinstance(x, int) and not isinstance(x, bool) for x in a):
                ids = list(a)
        stamps = [a for a in args if isinstance(a, datetime)]
        sql_low = " ".join(sql.lower().split())
        rows = list(RV3_ROWS)
        if "factory =" in sql_low or "factory in" in sql_low:
            rows = [r for r in rows if r[0] == factory]
        # STRICT (the point of this suite): the equipment list counts only
        # when it is bound through a placeholder. A scalar "= $" form or a
        # literal IN list gets no equipment filter here, unlike the
        # acceptance fake, so those mutants return the wrong counts.
        if "equipment_id = any($" in sql_low or "equipment_id in ($" in sql_low:
            rows = [r for r in rows if r[1] in ids]
        if len(stamps) >= 2:
            t0, t1 = stamps[0], stamps[1]
            if "thoi_gian_vn between" in sql_low:
                rows = [r for r in rows if t0 <= r[3] <= t1]
            else:
                if "thoi_gian_vn >=" in sql_low:
                    rows = [r for r in rows if r[3] >= t0]
                elif "thoi_gian_vn >" in sql_low:
                    rows = [r for r in rows if r[3] > t0]
                if "thoi_gian_vn <=" in sql_low:
                    rows = [r for r in rows if r[3] <= t1]
                elif "thoi_gian_vn <" in sql_low:
                    rows = [r for r in rows if r[3] < t1]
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
        check("rv3 raw_serials exists", False, "no attribute raw_serials")
        return
    warehouse = FakeStrictWarehouse()
    real_connect = dw_reader.asyncpg.connect
    saved = {k: os.environ.get(k) for k in ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    try:
        os.environ["DW_READ_ENABLED"] = "true"
        dw_reader.asyncpg.connect = warehouse.connect
        r = run(RAW_SERIALS("FAC01", [301], T0, T1))
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("rv3 one machine: FAC01 [301] gives 2 serials", r["serials"] == 2 and by_eq == {301: 2}, (r["serials"], by_eq))
        check("rv3 one machine: unlabeled 1", r["unlabeled"] == 1, r["unlabeled"])
        check("rv3 one machine: cutoff from its comment", r["cutoff"] == datetime(2026, 11, 9, 8, 0, tzinfo=VN), r["cutoff"])
        r = run(RAW_SERIALS("FAC01", [301, 302], T0, T1))
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("rv3 two machines: DISTINCT total 3, not the sum 4", r["serials"] == 3 and by_eq == {301: 2, 302: 2}, (r["serials"], by_eq))
        check("rv3 two machines: unlabeled 1", r["unlabeled"] == 1, r["unlabeled"])
        r = run(RAW_SERIALS("DJVN1", [301], T0, T1))
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("rv3 other factory: DJVN1 [301] gives 1 serial", r["serials"] == 1 and by_eq == {301: 1}, (r["serials"], by_eq))
        check("rv3 other factory: cutoff from its comment", r["cutoff"] == datetime(2026, 11, 8, 8, 0, tzinfo=VN), r["cutoff"])
        sql_text = " ".join(sql for sql, _ in warehouse.queries if "thong_so" in sql)
        literal_ids = [str(i) for i in (301, 302, 999) if re.search(r"(?<!\d)%d(?!\d)" % i, sql_text)]
        check("rv3 SQL text holds no requested equipment id as a literal", not literal_ids, literal_ids)
        check("rv3 SQL binds the equipment list through a placeholder",
              "equipment_id = any($" in " ".join(sql_text.lower().split()) or "equipment_id in ($" in " ".join(sql_text.lower().split()), sql_text[:200])
    finally:
        dw_reader.asyncpg.connect = real_connect
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main():
    if scan_compare is None:
        check("rv3 split importable", False, SC_ERR)
    else:
        t0 = datetime(2026, 11, 2, 6, 0, tzinfo=VN)
        t1 = datetime(2026, 11, 3, 6, 0, tzinfo=VN)
        parts = scan_compare.split_period(t0, t1, None)
        check("rv3 split cutoff None is a single api part", parts == [{"src": "api", "t0": t0, "t1": t1}], parts)
    raw_cases()
    print("%d/%d cases correct" % (total - fails, total))
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

