# -*- coding: utf-8 -*-
"""4.4 ACCEPTANCE (written BEFORE the G1/G2 code; the G1/G2 coders must NOT edit this file):
two-source scan sweep, design 4.4 sections 4 (G1 scan_compare), 5 (G2 dw_reader.raw_serials)
and 7 (invariants), lane M3, MUSE-44-ACC.

Deterministic, synchronous, no real warehouse / MES / network:
  - G1 is a pure module (app.planner.scan_compare): compare / split_period / merge_parts are
    called directly with hand-written inputs; every expectation below is written from the
    design text, never derived by calling the code under test.
  - G2 (dw_reader.raw_serials) runs on a fake warehouse in the style of
    tests/test_kg_index_reader.py: the fake connection replaces dw_reader.asyncpg.connect,
    answers the snapshot statement with a fixed version and EMULATES any SQL that reads
    eq.thong_so from hand-written rows (distinct serials across the whole equipment set,
    half-open [t0, t1), NULL/empty serials unlabeled, per-factory isolation). Any other SQL
    raises, so a query built by string concatenation is caught by the parameter checks.
  - The suite sets DW_READ_ENABLED itself, like the kg reader suite.

CONTRACT PINNED HERE (design 4.4):
  - compare output keys are exactly: node, source1, source2, source2_reason, gap, gap_pct,
    partial_no_machine, verdict. gap = source2.serials - source1.serials (signed, also 0);
    gap_pct = round(100 * gap / source1.serials, 1), None when a source is missing or
    source1.serials == 0. C1: node without machine -> source2 None + reason no_machine +
    gap/gap_pct None, and a non-None source2 for such a node is a ValueError. C2: machine
    node with source2 None -> reason unavailable (never 0). C3: source1 None -> source2
    still returned, gap None. C5: negative / NaN / Infinity / bool / string serials ->
    ValueError; 0 is valid. C6: verdict is always None and no other key anywhere in the
    result carries a pass/fail meaning. partial_no_machine keeps the input order.
  - split_period returns [{src, t0, t1}] half-open parts: t1 <= cutoff -> one dw part;
    t0 >= cutoff -> one api part; straddling -> dw then api; cutoff None -> one api part.
    t0 >= t1 and any naive datetime -> ValueError. Instants compare across timezones.
  - merge_parts sums the numeric fields (NO de-duplication across parts), keeps the input
    parts, boundary is None for one part and the first part's t1 otherwise; overlapping
    or gapped parts -> ValueError.
  - raw_serials returns exactly {serials, by_equipment, unlabeled, cutoff, snapshot}:
    serials counts DISTINCT serial_no over the WHOLE equipment set (never the sum of
    by_equipment); unlabeled counts rows whose serial_no is NULL or empty (they never
    enter serials); empty equipment list -> ValueError; reader disabled -> DwUnavailable
    before any connection; SQL is parameterized (no argument value appears in the SQL
    text) and its text counts with count(DISTINCT ... serial_no); no serial value is
    ever logged.
  - Round-2 pins (design section 8, C7-C11): C7 cutoff comes from the table comment
    'cutoff=<ISO 8601 with +07:00>' written at load time and read with obj_description
    in the SAME statement; a missing comment or one that does not match the pattern
    gives cutoff None, and the SQL never computes the cutoff with max( over the view.
    C8 the SQL_RAW_SERIALS rows carry exactly the columns is_total (GROUPING = 1 on the
    total row), equipment_id, serials, unlabeled, cutoff (raw comment string) and
    snapshot; the fake warehouse below answers in exactly that shape. C9 one call runs
    exactly ONE SQL statement, the one touching eq.thong_so (comment reads included).
    C10 the C5 serial validation applies on every node and every missing-source
    combination. C11 partial_no_machine is [] for a node without machines, and
    merge_parts([]) raises ValueError.
  - Round-3 pins (cross-review MUSE-R-44-ACC-V2): the fake warehouse applies ONLY the
    filters whose condition is present in the SQL text it received (factory =,
    equipment_id = ANY(...), thoi_gian_vn >=, thoi_gian_vn <), never the call arguments
    alone, so dropping any one WHERE condition from the statement changes the rows a
    real database would return and turns this suite red. split_period validation is
    unconditional: naive t0/t1 and t0 >= t1 raise ValueError even when cutoff is None.
  - Section 7: scan_compare imports no error/OEE/loss module or imported NAME (AST),
    and neither new part (scan_compare module, raw_serials function) holds a string
    with Vietnamese diacritics.

MUTATIONS FOR THE GRADER (each must turn this suite red against a correct reference):
  1. raw_serials totals by summing by_equipment instead of DISTINCT over the whole set.
  2. compare returns a verdict other than None.
  3. split_period treats the cutoff boundary as closed on the api side (t1 == cutoff
     yields an api part, or t0 == cutoff yields a dw part).
  4. compare fills gap with 0 instead of None for a no-machine node.
  5. raw_serials runs a second statement (a separate snapshot/comment query) instead
     of the single C9 statement.
  6. compare validates serials only when both sources are present (C5 skipped for a
     no-machine node or when a source is missing).
  7. raw_serials SQL counts serial_no without DISTINCT (count(serial_no)).
  8. raw_serials takes the cutoff from a max(thoi_gian_vn) scan of the view instead
     of the table comment.

Run (from Backend): python tests/test_44_acceptance.py
"""
import ast
import asyncio
import inspect
import io
import logging
import math
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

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
UTC = timezone.utc
def make_node(has_machine=True, stations=()):
    return {"node_type": "line", "code": "LINE-X", "has_machine": has_machine,
            "stations_without_machine": list(stations)}


def make_source(serials, unlabeled=0, manual_rows=0, manual_qty=0, dropped_rows=0):
    return {"serials": serials, "unlabeled": unlabeled, "manual_rows": manual_rows,
            "manual_qty": manual_qty, "dropped_rows": dropped_rows, "parts": []}


COMPARE_KEYS = {"node", "source1", "source2", "source2_reason", "gap", "gap_pct",
                "partial_no_machine", "verdict"}
FORBIDDEN_KEYS = {"passed", "pass", "ok", "is_ok", "normal", "abnormal", "is_abnormal",
                  "acceptable", "within_threshold", "anomaly", "alert", "status_ok",
                  "dat", "khong_dat", "result_ok", "verdict_text", "verdict_value"}


def all_keys(obj):
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k))
            out |= all_keys(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= all_keys(v)
    return out


def compare_cases():
    if scan_compare is None:
        check("G1 scan_compare importable (app/planner/scan_compare.py must exist)", False, SC_ERR)
        return
    cmp_ = scan_compare.compare
    node = make_node(True, ["ST-B", "ST-A", "ST-C"])
    s1, s2 = make_source(100), make_source(90)
    r = cmp_(node, s1, s2)
    check("compare output keys are exactly the section-4.2 keys", set(r) == COMPARE_KEYS, sorted(r))
    check("compare echoes the node unchanged", r["node"] == node, r["node"])
    check("compare echoes both sources", r["source1"] == s1 and r["source2"] == s2)
    check("compare negative gap is source2 - source1", r["gap"] == -10, r["gap"])
    check("compare negative gap_pct", r["gap_pct"] == -10.0, r["gap_pct"])
    check("compare full sources give reason None", r["source2_reason"] is None, r["source2_reason"])
    check("compare verdict is None", r["verdict"] is None, r["verdict"])
    check("partial_no_machine keeps the input order", r["partial_no_machine"] == ["ST-B", "ST-A", "ST-C"], r["partial_no_machine"])
    r = cmp_(make_node(True), make_source(100), make_source(115))
    check("compare positive gap and gap_pct", r["gap"] == 15 and r["gap_pct"] == 15.0, (r["gap"], r["gap_pct"]))
    r = cmp_(make_node(True), make_source(40), make_source(40))
    check("compare zero gap is returned, not None", r["gap"] == 0 and r["gap_pct"] == 0.0, (r["gap"], r["gap_pct"]))
    r = cmp_(make_node(True), make_source(3), make_source(4))
    check("gap_pct rounds to 1 decimal (33.3)", r["gap_pct"] == 33.3, r["gap_pct"])
    r = cmp_(make_node(True), make_source(6), make_source(5))
    check("gap_pct rounds to 1 decimal (-16.7)", r["gap_pct"] == -16.7, r["gap_pct"])
    r = cmp_(make_node(True), make_source(0), make_source(5))
    check("source1 serials 0 keeps the gap but gap_pct is None", r["gap"] == 5 and r["gap_pct"] is None, (r["gap"], r["gap_pct"]))
    r = cmp_(make_node(True), make_source(0), make_source(0))
    check("both sources 0 give gap 0 and gap_pct None", r["gap"] == 0 and r["gap_pct"] is None, (r["gap"], r["gap_pct"]))
    # C1: node without machine
    r = cmp_(make_node(False), make_source(12), None)
    check("C1 no-machine node: source2 None and reason no_machine", r["source2"] is None and r["source2_reason"] == "no_machine", (r["source2"], r["source2_reason"]))
    check("C1 no-machine node: gap and gap_pct are None, not 0", r["gap"] is None and r["gap_pct"] is None, (r["gap"], r["gap_pct"]))
    check("C1 no-machine node: source1 still returned", r["source1"] is not None and r["source1"]["serials"] == 12, r["source1"])
    expect_value_error("C1 no-machine node with a source2 raises ValueError",
                       lambda: cmp_(make_node(False), make_source(12), make_source(3)))
    r = cmp_(make_node(False, ["ST-A", "ST-B"]), make_source(12), None)
    check("C11 no-machine node: partial_no_machine is [] even when stations are listed",
          r["partial_no_machine"] == [], r["partial_no_machine"])
    # C2: machine node, source2 missing
    r = cmp_(make_node(True), make_source(12), None)
    check("C2 missing source2: reason unavailable, gap None (never 0)", r["source2_reason"] == "unavailable" and r["gap"] is None and r["gap_pct"] is None, (r["source2_reason"], r["gap"]))
    # C3: source1 missing
    r = cmp_(make_node(True), None, make_source(7))
    check("C3 missing source1: source2 still returned, gap None", r["source1"] is None and r["source2"]["serials"] == 7 and r["gap"] is None and r["gap_pct"] is None, r)
    check("C3 missing source1: reason stays None when source2 exists", r["source2_reason"] is None, r["source2_reason"])
    r = cmp_(make_node(True), None, None)
    check("both sources missing on a machine node: reason unavailable, gap None", r["source2_reason"] == "unavailable" and r["gap"] is None, (r["source2_reason"], r["gap"]))
    r = cmp_(make_node(False), None, None)
    check("no-machine node without source1: reason no_machine wins", r["source2_reason"] == "no_machine" and r["gap"] is None, r["source2_reason"])
    # C5: invalid serials
    for label, bad in (("negative", -1), ("NaN", math.nan), ("Infinity", math.inf),
                       ("-Infinity", -math.inf), ("bool", True), ("string", "12")):
        expect_value_error("C5 source1 serials %s raises ValueError" % label,
                           lambda b=bad: cmp_(make_node(True), make_source(b), make_source(1)))
        expect_value_error("C5 source2 serials %s raises ValueError" % label,
                           lambda b=bad: cmp_(make_node(True), make_source(1), make_source(b)))
    # C10 (round 2): C5 applies on every node and every missing-source combination.
    for label, bad in (("negative", -1), ("NaN", math.nan), ("Infinity", math.inf),
                       ("-Infinity", -math.inf), ("bool", True), ("string", "12")):
        expect_value_error("C10 invalid source1 serials %s on a no-machine node raises ValueError" % label,
                           lambda b=bad: cmp_(make_node(False), make_source(b), None))
        expect_value_error("C10 invalid source1 serials %s with source2 missing raises ValueError" % label,
                           lambda b=bad: cmp_(make_node(True), make_source(b), None))
        expect_value_error("C10 invalid source2 serials %s with source1 missing raises ValueError" % label,
                           lambda b=bad: cmp_(make_node(True), None, make_source(b)))
    # C6: no pass/fail key anywhere, verdict always None
    for args in ((make_node(True), make_source(5), make_source(5)),
                 (make_node(True), make_source(5), make_source(9)),
                 (make_node(False), make_source(5), None),
                 (make_node(True), None, make_source(5))):
        r = cmp_(*args)
        keys = all_keys(r)
        bad_keys = {k for k in keys if k.lower() in FORBIDDEN_KEYS or ("verdict" in k.lower() and k != "verdict")}
        check("C6 verdict None and no pass/fail key (has_machine=%s)" % args[0]["has_machine"],
              r["verdict"] is None and not bad_keys, bad_keys)


def at(day, hour, tz=VN):
    return datetime(2026, 10, day, hour, 0, tzinfo=tz)


def split_cases():
    if scan_compare is None:
        check("G1 split_period importable (scan_compare missing)", False, SC_ERR)
        return
    sp = scan_compare.split_period
    t0, t1, cut = at(1, 6), at(2, 6), at(1, 18)
    parts = sp(t0, at(1, 12), cut)
    check("split entirely before cutoff is one dw part", parts == [{"src": "dw", "t0": t0, "t1": at(1, 12)}], parts)
    parts = sp(at(1, 20), t1, cut)
    check("split entirely after cutoff is one api part", parts == [{"src": "api", "t0": at(1, 20), "t1": t1}], parts)
    parts = sp(t0, t1, cut)
    check("split straddling cutoff is dw then api at the cutoff",
          parts == [{"src": "dw", "t0": t0, "t1": cut}, {"src": "api", "t0": cut, "t1": t1}], parts)
    check("split part keys are exactly src/t0/t1", all(set(p) == {"src", "t0", "t1"} for p in parts), parts)
    parts = sp(t0, cut, cut)
    check("split boundary t1 == cutoff is a single dw part", parts == [{"src": "dw", "t0": t0, "t1": cut}], parts)
    parts = sp(cut, t1, cut)
    check("split boundary t0 == cutoff is a single api part", parts == [{"src": "api", "t0": cut, "t1": t1}], parts)
    parts = sp(t0, t1, None)
    check("split cutoff None is a single api part", parts == [{"src": "api", "t0": t0, "t1": t1}], parts)
    naive_none = datetime(2026, 10, 1, 6, 0)
    expect_value_error("split naive t0 with cutoff None raises ValueError", lambda: sp(naive_none, t1, None))
    expect_value_error("split naive t1 with cutoff None raises ValueError", lambda: sp(t0, naive_none, None))
    expect_value_error("split t0 == t1 with cutoff None raises ValueError", lambda: sp(t0, t0, None))
    expect_value_error("split t0 > t1 with cutoff None raises ValueError", lambda: sp(t1, t0, None))
    cut_utc = cut.astimezone(UTC)
    parts = sp(t0, t1, cut_utc)
    check("split cutoff in another timezone at the same instant still cuts there",
          len(parts) == 2 and parts[0]["src"] == "dw" and parts[0]["t1"] == cut and parts[1]["t0"] == cut and parts[1]["t1"] == t1, parts)
    parts = sp(t0.astimezone(UTC), t1.astimezone(UTC), cut)
    check("split period bounds in UTC give the same two parts",
          len(parts) == 2 and parts[0]["t0"] == t0 and parts[1]["t1"] == t1, parts)
    expect_value_error("split t0 == t1 raises ValueError", lambda: sp(t0, t0, cut))
    expect_value_error("split t0 > t1 raises ValueError", lambda: sp(t1, t0, cut))
    naive = datetime(2026, 10, 1, 6, 0)
    expect_value_error("split naive t0 raises ValueError", lambda: sp(naive, t1, cut))
    expect_value_error("split naive t1 raises ValueError", lambda: sp(t0, naive, cut))
    expect_value_error("split naive cutoff raises ValueError", lambda: sp(t0, t1, naive))


def make_part(src, a, b, serials, unlabeled=0, manual_rows=0, manual_qty=0, dropped_rows=0):
    return {"src": src, "t0": a, "t1": b, "serials": serials, "unlabeled": unlabeled,
            "manual_rows": manual_rows, "manual_qty": manual_qty, "dropped_rows": dropped_rows}


def merge_cases():
    if scan_compare is None:
        check("G1 merge_parts importable (scan_compare missing)", False, SC_ERR)
        return
    mp = scan_compare.merge_parts
    a, b, c = at(1, 6), at(1, 18), at(2, 6)
    p1 = make_part("dw", a, b, 10, unlabeled=1, manual_rows=2, manual_qty=3, dropped_rows=1)
    r = mp([p1])
    check("merge output keys are the source keys plus parts and boundary",
          set(r) == {"serials", "unlabeled", "manual_rows", "manual_qty", "dropped_rows", "parts", "boundary"}, sorted(r))
    check("merge one part keeps its numbers", r["serials"] == 10 and r["unlabeled"] == 1 and r["manual_rows"] == 2 and r["manual_qty"] == 3 and r["dropped_rows"] == 1, r)
    check("merge one part has boundary None and keeps the parts", r["boundary"] is None and r["parts"] == [p1], r["boundary"])
    p2 = make_part("api", b, c, 10, unlabeled=2, manual_rows=1, manual_qty=4, dropped_rows=0)
    r = mp([p1, p2])
    check("merge sums serials with NO de-duplication across parts (10 + 10 = 20)", r["serials"] == 20, r["serials"])
    check("merge sums the other numeric fields", r["unlabeled"] == 3 and r["manual_rows"] == 3 and r["manual_qty"] == 7 and r["dropped_rows"] == 1, r)
    check("merge two parts: boundary is the first part t1 and parts are kept in order",
          r["boundary"] == b and r["parts"] == [p1, p2], r["boundary"])
    p3 = make_part("api", c, at(2, 12), 5)
    r = mp([p1, p2, p3])
    check("merge three parts: boundary is still the first part t1", r["boundary"] == b and r["serials"] == 25, (r["boundary"], r["serials"]))
    expect_value_error("merge overlapping parts raises ValueError",
                       lambda: mp([p1, make_part("api", at(1, 12), c, 1)]))
    expect_value_error("merge gapped parts raises ValueError",
                       lambda: mp([p1, make_part("api", at(1, 20), c, 1)]))
    expect_value_error("merge out-of-order parts raises ValueError",
                       lambda: mp([p2, p1]))
    expect_value_error("C11 merge_parts of an empty list raises ValueError", lambda: mp([]))


# ---------------------------------------------------------------- G2 fake warehouse
T0 = datetime(2026, 10, 20, 6, 0, tzinfo=VN)
T1 = datetime(2026, 10, 21, 6, 0, tzinfo=VN)
TRACE_SERIAL = "SN-TRACE-XYZ"
# (factory, equipment_id, serial_no, thoi_gian_vn); expectations below are hand-counted from this table.
RAW_ROWS = [
    ("FAC01", 101, "SN-A", T0),                                   # at t0: inside (half-open start)
    ("FAC01", 101, "SN-B", datetime(2026, 10, 20, 10, 0, tzinfo=VN)),
    ("FAC01", 101, "SN-A", datetime(2026, 10, 20, 11, 0, tzinfo=VN)),  # same serial, same machine
    ("FAC01", 102, "SN-A", datetime(2026, 10, 20, 12, 0, tzinfo=VN)),  # same serial, second machine
    ("FAC01", 102, "SN-C", datetime(2026, 10, 20, 13, 0, tzinfo=VN)),
    ("FAC01", 102, TRACE_SERIAL, datetime(2026, 10, 20, 13, 30, tzinfo=VN)),
    ("FAC01", 101, None, datetime(2026, 10, 20, 14, 0, tzinfo=VN)),     # unlabeled
    ("FAC01", 101, "", datetime(2026, 10, 20, 15, 0, tzinfo=VN)),       # unlabeled
    ("FAC01", 101, "SN-OUT", T1),                                  # at t1: outside (half-open end)
    ("FAC01", 101, "SN-EARLY", T0 - timedelta(hours=1)),           # before the window
    ("FAC01", 999, "SN-OTHER-EQ", datetime(2026, 10, 20, 12, 0, tzinfo=VN)),  # machine not requested
    ("FAC01", 101, "SN-LATE", datetime(2026, 10, 25, 9, 0, tzinfo=VN)),  # factory max -> cutoff
    ("DJVN1", 101, "SN-DJ", datetime(2026, 10, 20, 12, 0, tzinfo=VN)),   # other factory
    ("DJVN1", 101, "SN-DJ-LATE", datetime(2026, 10, 22, 8, 0, tzinfo=VN)),
]
FACTORY_ALIASES = {"TMS": "FAC01", "FAC01": "FAC01", "DJVN": "DJVN1", "DJVN1": "DJVN1"}
SNAPSHOT_VERSION = "raw_tms_20261020"


def _norm_factory(value):
    return FACTORY_ALIASES.get(str(value).strip().upper(), str(value))


class FakeRawWarehouse:
    def __init__(self):
        self.connects = 0
        self.queries = []  # (sql, args) in call order
        # C7: the load-time table comment per factory (raw string, as obj_description
        # would return it); a test may replace a value with None or a bad pattern.
        self.comments = {"FAC01": "cutoff=2026-10-25T09:00:00+07:00",
                         "DJVN1": "cutoff=2026-10-22T08:00:00+07:00"}

    async def connect(self, dsn, **kw):
        self.connects += 1
        return FakeRawConn(self)


class FakeRawConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    def _answer(self, sql, args):
        w = self.warehouse
        w.queries.append((sql, args))
        if sql == dw_reader.SQL_SNAPSHOT:
            return [(SNAPSHOT_VERSION,)]
        if "thong_so" not in sql:
            raise ValueError("unexpected SQL (not the snapshot or the core.thong_so read): %r" % (sql,))
        factory = next((_norm_factory(a) for a in args if isinstance(a, str)), None)
        ids = []
        for a in args:
            if isinstance(a, (list, tuple)) and a and all(isinstance(x, int) and not isinstance(x, bool) for x in a):
                ids = list(a)
        stamps = [a for a in args if isinstance(a, datetime)]
        # Round 3: like a real database, the fake applies ONLY the filters whose
        # condition is present in the SQL text it received -- never the call arguments
        # alone. Dropping factory =, equipment_id = ANY(...), thoi_gian_vn >= or
        # thoi_gian_vn < from the statement therefore changes the returned rows.
        sql_low = " ".join(sql.lower().split())
        rows = list(RAW_ROWS)
        if "factory =" in sql_low or "factory in" in sql_low:
            rows = [r for r in rows if r[0] == factory]
        if "equipment_id = any" in sql_low or "equipment_id in" in sql_low or "equipment_id = $" in sql_low:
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
        in_window = rows
        labeled = [r for r in in_window if r[2]]
        per_eq = {}
        for eq in ids:
            serials = {r[2] for r in labeled if r[1] == eq}
            if serials:
                per_eq[eq] = len(serials)
        total = len({r[2] for r in labeled})
        unlabeled = len(in_window) - len(labeled)
        # C8 row shape: is_total / equipment_id / serials / unlabeled / cutoff (the RAW
        # comment string of this factory) / snapshot, one row per equipment present in
        # the window plus the GROUPING total row (is_total = 1, equipment_id None).
        comment = w.comments.get(factory)
        present = []
        for r in in_window:
            if r[1] not in present:
                present.append(r[1])
        out = [{"is_total": 0, "equipment_id": eq, "serials": per_eq.get(eq, 0),
                "unlabeled": sum(1 for r in in_window if r[1] == eq and not r[2]),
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


class _CaptureLogs(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        try:
            self.messages.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


def run(coro):
    return asyncio.run(coro)


def raw_cases():
    if RAW_SERIALS is None:
        check("G2 dw_reader.raw_serials exists (design section 5)", False, "no attribute raw_serials")
        return
    warehouse = FakeRawWarehouse()
    real_connect = dw_reader.asyncpg.connect
    saved = {k: os.environ.get(k) for k in ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    handler = _CaptureLogs()
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.DEBUG)
    try:
        os.environ["DW_READ_ENABLED"] = "true"
        dw_reader.asyncpg.connect = warehouse.connect
        r = run(RAW_SERIALS("FAC01", [101, 102], T0, T1))
        check("raw_serials result keys are exactly the section-5 keys",
              set(r) == {"serials", "by_equipment", "unlabeled", "cutoff", "snapshot"}, sorted(r))
        check("raw_serials serials is DISTINCT over the whole equipment set (4)", r["serials"] == 4, r["serials"])
        by_eq = {int(k): v for k, v in dict(r["by_equipment"]).items()}
        check("raw_serials by_equipment counts DISTINCT per machine", by_eq == {101: 2, 102: 3}, by_eq)
        check("raw_serials serials is NOT the sum of by_equipment (4 != 5)",
              r["serials"] != sum(by_eq.values()), (r["serials"], by_eq))
        check("raw_serials unlabeled counts NULL and empty serial rows", r["unlabeled"] == 2, r["unlabeled"])
        check("C7 raw_serials cutoff is parsed from the table comment, not scanned from the view",
              r["cutoff"] == datetime(2026, 10, 25, 9, 0, tzinfo=VN), r["cutoff"])
        check("raw_serials snapshot follows the other readers (dd/mm)", r["snapshot"] == "20/10", r["snapshot"])
        check("C9 one raw_serials call runs exactly one SQL statement, touching core.thong_so once",
              len(warehouse.queries) == 1 and "core.thong_so" in warehouse.queries[0][0], warehouse.queries)
        r_dj = run(RAW_SERIALS("DJVN1", [101], T0, T1))
        check("raw_serials other factory is isolated (1 serial, its own cutoff)",
              r_dj["serials"] == 1 and r_dj["cutoff"] == datetime(2026, 10, 22, 8, 0, tzinfo=VN), r_dj)
        saved_comment = warehouse.comments.get("FAC01")
        warehouse.comments["FAC01"] = None
        r_nc = run(RAW_SERIALS("FAC01", [101, 102], T0, T1))
        check("C7 missing table comment: cutoff None and the counts are still returned",
              r_nc["cutoff"] is None and r_nc["serials"] == 4, r_nc)
        warehouse.comments["FAC01"] = "loaded nightly, no marker"
        r_bc = run(RAW_SERIALS("FAC01", [101, 102], T0, T1))
        check("C7 comment without the cutoff pattern: cutoff None", r_bc["cutoff"] is None, r_bc["cutoff"])
        warehouse.comments["FAC01"] = "cutoff=not-a-date"
        r_mc = run(RAW_SERIALS("FAC01", [101, 102], T0, T1))
        check("C7 malformed cutoff value in the comment: cutoff None", r_mc["cutoff"] is None, r_mc["cutoff"])
        warehouse.comments["FAC01"] = saved_comment
        raw_sql = [sql for sql, _ in warehouse.queries if "thong_so" in sql]
        check("raw_serials reads core.thong_so in parameterized SQL",
              bool(raw_sql) and all("$" in sql for sql in raw_sql), raw_sql)
        # A string-built query changes text with its arguments; calls above differ in factory, ids and
        # comment, so a parameterized statement has ONE text. Fixed factory->schema constants (C9) may
        # appear in that text; serial values never may.
        leaked = [sql for sql in raw_sql if TRACE_SERIAL in sql or "SN-A" in sql]
        check("raw_serials SQL text holds no argument value (no string-built query)",
              not leaked and len(set(raw_sql)) == 1, leaked or sorted(set(raw_sql)))
        check("raw_serials SQL counts serials with count(DISTINCT ... serial_no) in the statement text",
              bool(raw_sql) and all(re.search(r"count\s*\(\s*distinct\s+(nullif\s*\(\s*)?[\w.]*serial_no", " ".join(sql.lower().split())) for sql in raw_sql), raw_sql)
        check("C7 raw_serials SQL never takes the cutoff from a max( scan of the view",
              bool(raw_sql) and all("max(" not in sql.lower().replace(" ", "") for sql in raw_sql), raw_sql)
        check("raw_serials never logs a serial value",
              not any(TRACE_SERIAL in m or "SN-A" in m for m in handler.messages), handler.messages[:3])
        connects_before = warehouse.connects
        try:
            run(RAW_SERIALS("FAC01", [], T0, T1))
            check("raw_serials empty equipment list raises ValueError", False, "no exception")
        except ValueError:
            check("raw_serials empty equipment list raises ValueError", True)
        except Exception as e:  # noqa: BLE001
            check("raw_serials empty equipment list raises ValueError", False, type(e).__name__)
        check("raw_serials empty equipment list opens no connection", warehouse.connects == connects_before, warehouse.connects)
        os.environ["DW_READ_ENABLED"] = "false"
        connects_before = warehouse.connects
        try:
            run(RAW_SERIALS("FAC01", [101], T0, T1))
            check("raw_serials disabled reader raises DwUnavailable", False, "no exception")
        except dw_reader.DwUnavailable:
            check("raw_serials disabled reader raises DwUnavailable", True)
        except Exception as e:  # noqa: BLE001
            check("raw_serials disabled reader raises DwUnavailable", False, type(e).__name__)
        check("raw_serials disabled reader opens no connection", warehouse.connects == connects_before, warehouse.connects)
    finally:
        dw_reader.asyncpg.connect = real_connect
        logging.getLogger().removeHandler(handler)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------- section 7 invariants
def _has_diacritics(text):
    nfd = unicodedata.normalize("NFD", text)
    if any(unicodedata.combining(ch) for ch in nfd):
        return True
    return any(ch in "\u0111\u0110" for ch in text)  # d with stroke does not decompose


def invariant_cases():
    if scan_compare is None:
        check("section 7: scan_compare present for the AST import scan", False, SC_ERR)
    else:
        path = inspect.getsourcefile(scan_compare)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        tree = ast.parse(text)
        imported = []
        for node_ in ast.walk(tree):
            if isinstance(node_, ast.Import):
                imported += [a.name for a in node_.names] + [a.asname for a in node_.names if a.asname]
            elif isinstance(node_, ast.ImportFrom):
                imported.append(node_.module or "")
                imported += [a.name for a in node_.names] + [a.asname for a in node_.names if a.asname]  # imported NAMES too (round 2)
        bad = [m for m in imported if any(w in m.lower() for w in ("loss", "oee", "error", "defect", "downtime"))]
        check("section 7: scan_compare imports no error/OEE/loss module or name (AST)", not bad, bad)
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        check("section 7: no scan_compare string holds Vietnamese diacritics",
              not any(_has_diacritics(s) for s in strings),
              [s for s in strings if _has_diacritics(s)][:2])
    if RAW_SERIALS is None:
        check("section 7: raw_serials present for the diacritics scan", False, "no attribute raw_serials")
    else:
        src = inspect.getsource(RAW_SERIALS)
        strings = [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        check("section 7: no raw_serials string holds Vietnamese diacritics",
              not any(_has_diacritics(s) for s in strings),
              [s for s in strings if _has_diacritics(s)][:2])


def main():
    compare_cases()
    split_cases()
    merge_cases()
    raw_cases()
    invariant_cases()
    print("%d/%d cases correct" % (total - fails, total))
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
