"""MUSE-44-G1: pure two-source scan comparison (design 4.4, section 4).

Hand-written small numbers only; expectations come from the section-4
contract, not from the code under test. Mutation-sensitive checks:
swapping the gap sign goes red, replacing a missing source by 0 goes
red, dropping a verdict key goes red, and deduplicating merged serials
across the boundary goes red.

Run: cd Backend && python3 tests/test_44_g1_scan_compare.py
"""
import ast
import math
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
from app.planner.scan_compare import compare, merge_parts, split_period  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def raises_valueerror(name, fn):
    try:
        fn()
    except ValueError:
        check(name, True)
    except Exception as exc:  # noqa: BLE001 - any other error is wrong
        check(name, False, "wrong exception %r" % (exc,))
    else:
        check(name, False, "no error raised")


def _node(has_machine=True, stations=None):
    return {"node_type": "line", "code": "A", "has_machine": has_machine,
            "stations_without_machine": list(stations or [])}


def _source(serials, unlabeled=0, manual_rows=0, manual_qty=0, dropped=0):
    return {"serials": serials, "unlabeled": unlabeled,
            "manual_rows": manual_rows, "manual_qty": manual_qty,
            "dropped_rows": dropped, "parts": []}


EXPECTED_KEYS = {"node", "source1", "source2", "source2_reason", "gap",
                 "gap_pct", "partial_no_machine", "verdict"}

# compare: both sources present, signed gap, exact keys, verdict None (C4, C6).
r = compare(_node(), _source(100), _source(110))
check("both present: exact keys", set(r) == EXPECTED_KEYS, r)
check("both present: node copied", r["node"] == _node(), r)
check("both present: sources copied", r["source1"]["serials"] == 100
      and r["source2"]["serials"] == 110, r)
check("positive gap", r["gap"] == 10 and r["gap_pct"] == 10.0, r)
check("verdict always None", r["verdict"] is None, r)
check("no verdict-like key", not (EXPECTED_KEYS & {"pass", "fail", "abnormal"}))
r = compare(_node(), _source(100), _source(90))
check("negative gap (source2 smaller)", r["gap"] == -10
      and r["gap_pct"] == -10.0, r)
r = compare(_node(), _source(50), _source(50))
check("zero gap is returned, not hidden", r["gap"] == 0
      and r["gap_pct"] == 0.0, r)
r = compare(_node(), _source(3), _source(4))
check("gap_pct rounds to 1 decimal", r["gap"] == 1
      and r["gap_pct"] == 33.3, r)
# compare: zero serials are valid, but gap_pct is None then (C5, section 4.2).
r = compare(_node(), _source(0), _source(5))
check("source1 zero: gap kept, pct None", r["gap"] == 5
      and r["gap_pct"] is None, r)
r = compare(_node(), _source(0), _source(0))
check("both zero: gap 0, pct None", r["gap"] == 0
      and r["gap_pct"] is None, r)
# compare: C1 no-machine node.
r = compare(_node(has_machine=False, stations=["WS-X"]), _source(40), None)
check("C1: source2 None, reason no_machine", r["source2"] is None
      and r["source2_reason"] == "no_machine", r)
check("C1: gap and pct None", r["gap"] is None and r["gap_pct"] is None, r)
check("C1: not partial, wholly no-machine", r["partial_no_machine"] == [], r)
check("C1: source1 kept", r["source1"]["serials"] == 40, r)
raises_valueerror("C1: source2 present for no-machine node raises",
                   lambda: compare(_node(has_machine=False), _source(40),
                                     _source(1)))
# compare: C2 unavailable, C3 source1 missing; neither is replaced by 0.
r = compare(_node(), _source(70), None)
check("C2: source2 None -> unavailable", r["source2"] is None
      and r["source2_reason"] == "unavailable", r)
check("C2: gap None, source1 not zeroed", r["gap"] is None
      and r["source1"]["serials"] == 70, r)
r = compare(_node(), None, _source(80))
check("C3: source1 None still returns source2", r["source2"]["serials"] == 80
      and r["source2_reason"] is None, r)
check("C3: gap and pct None", r["gap"] is None and r["gap_pct"] is None, r)
r = compare(_node(), None, None)
check("both missing: unavailable, gap None", r["source2_reason"] == "unavailable"
      and r["gap"] is None and r["gap_pct"] is None, r)
# compare: partial stations only inside a node that has a machine.
r = compare(_node(stations=["WS-X", "WS-Y"]), _source(10), _source(9))
check("partial stations copied", r["partial_no_machine"] == ["WS-X", "WS-Y"], r)
# compare: C5 invalid numbers raise ValueError naming the bad key.
for bad in (-1, True, "10", 10.5, math.nan, math.inf):
    raises_valueerror("C5: bad source1 serials %r raises" % (bad,),
                       lambda bad=bad: compare(_node(), _source(bad), None))
    raises_valueerror("C5: bad source2 serials %r raises" % (bad,),
                       lambda bad=bad: compare(_node(), _source(1),
                                                 _source(bad)))
raises_valueerror("C5: negative unlabeled raises",
                   lambda: compare(_node(), _source(1, unlabeled=-1), None))
raises_valueerror("C5: bool manual_qty raises",
                   lambda: compare(_node(), _source(1, manual_qty=True), None))
raises_valueerror("C5: NaN manual_qty raises",
                   lambda: compare(_node(), _source(1, manual_qty=math.nan),
                                     None))
raises_valueerror("bad node_type raises",
                   lambda: compare({"node_type": "factory", "code": "A",
                                      "has_machine": True}, None, None))
raises_valueerror("has_machine as int 1 raises (bool True as number case)",
                   lambda: compare({"node_type": "line", "code": "A",
                                      "has_machine": 1}, None, None))
raises_valueerror("node not a dict raises",
                   lambda: compare("line", None, None))
raises_valueerror("source not a dict raises",
                   lambda: compare(_node(), "x", None))
# split_period: section 4.3, half-open [t0, t1), cutoff boundaries.
T0 = datetime(2026, 10, 29, 6, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 10, 29, 10, 0, tzinfo=timezone.utc)
CUT = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc)
LATE = datetime(2026, 10, 29, 14, 0, tzinfo=timezone.utc)
check("split: fully before cutoff is dw only",
      split_period(T0, T1, CUT) == [{"src": "dw", "t0": T0, "t1": T1}])
check("split: fully after cutoff is api only",
      split_period(CUT, LATE, CUT) == [{"src": "api", "t0": CUT, "t1": LATE}])
check("split: straddling cutoff splits at cutoff",
      split_period(T0, LATE, CUT) == [{"src": "dw", "t0": T0, "t1": CUT},
                                     {"src": "api", "t0": CUT, "t1": LATE}])
check("split: t1 == cutoff is dw only (boundary)",
      split_period(T0, CUT, CUT) == [{"src": "dw", "t0": T0, "t1": CUT}])
check("split: t0 == cutoff is api only (boundary)",
      split_period(CUT, LATE, CUT) == [{"src": "api", "t0": CUT, "t1": LATE}])
check("split: cutoff None is api only",
      split_period(T0, T1, None) == [{"src": "api", "t0": T0, "t1": T1}])
raises_valueerror("split: t0 == t1 raises",
                   lambda: split_period(T0, T0, CUT))
raises_valueerror("split: t0 after t1 raises",
                   lambda: split_period(T1, T0, CUT))
raises_valueerror("split: naive t0 raises",
                   lambda: split_period(T0.replace(tzinfo=None), T1, CUT))
raises_valueerror("split: naive cutoff raises",
                   lambda: split_period(T0, T1, CUT.replace(tzinfo=None)))
# merge_parts: section 4.4, sums, boundary, contiguity.
def _part(src, t0, t1, serials, unlabeled=0, manual_rows=0, manual_qty=0,
          dropped=0):
    return {"src": src, "t0": t0, "t1": t1, "serials": serials,
            "unlabeled": unlabeled, "manual_rows": manual_rows,
            "manual_qty": manual_qty, "dropped_rows": dropped}

P1 = _part("dw", T0, CUT, 10, unlabeled=1, manual_rows=2, manual_qty=1.5)
P2 = _part("api", CUT, LATE, 10, unlabeled=2, manual_rows=1, manual_qty=2.5,
           dropped=1)
m = merge_parts([P1])
check("merge: single part sums itself", m["serials"] == 10
      and m["unlabeled"] == 1 and m["manual_rows"] == 2
      and m["manual_qty"] == 1.5 and m["dropped_rows"] == 0, m)
check("merge: single part boundary None", m["boundary"] is None, m)
check("merge: single part keeps parts", m["parts"] == [P1], m)
m = merge_parts([P1, P2])
check("merge: serials sum, not deduplicated across boundary",
      m["serials"] == 20, m)
check("merge: other counts sum", m["unlabeled"] == 3
      and m["manual_rows"] == 3 and m["manual_qty"] == 4.0
      and m["dropped_rows"] == 1, m)
check("merge: boundary is first part t1", m["boundary"] == CUT, m)
check("merge: parts kept in order", m["parts"] == [P1, P2], m)
check("merge: exact output keys",
      set(m) == {"serials", "unlabeled", "manual_rows", "manual_qty",
                 "dropped_rows", "parts", "boundary"}, m)
raises_valueerror("merge: overlapping parts raise",
                   lambda: merge_parts([P1, _part("api", T1, LATE, 1)]))
raises_valueerror("merge: gapped parts raise",
                   lambda: merge_parts([P1, _part("api", datetime(
                       2026, 10, 29, 13, 0, tzinfo=timezone.utc), LATE, 1)]))
raises_valueerror("merge: empty list raises",
                   lambda: merge_parts([]))
raises_valueerror("merge: negative serials raise",
                   lambda: merge_parts([_part("dw", T0, CUT, -1)]))
raises_valueerror("merge: bool serials raise",
                   lambda: merge_parts([_part("dw", T0, CUT, True)]))
raises_valueerror("merge: NaN manual_qty raises",
                   lambda: merge_parts([_part("dw", T0, CUT, 1,
                                              manual_qty=math.nan)]))
raises_valueerror("merge: unknown src raises",
                   lambda: merge_parts([_part("db", T0, CUT, 1)]))
raises_valueerror("merge: naive datetime raises",
                   lambda: merge_parts([_part("dw", T0.replace(tzinfo=None),
                                                 CUT, 1)]))

# Ratchet (section 7, amended round 7 per S2 ruling: common law B65-1 wins over the
# design's stdlib-only invariant): pure module, no error/OEE/loss/yaml/LLM imports;
# the single allowed app import is app.planner.chi_so (the one ratio source).
with open(os.path.join(BACKEND, "app", "planner", "scan_compare.py"),
      encoding="utf-8") as f:
    tree = ast.parse(f.read())
imports = set()
for node in ast.walk(tree):
    if isinstance(node, ast.Import):
        imports.update(a.name.split(".")[0] for a in node.names)
    elif isinstance(node, ast.ImportFrom):
        imports.add((node.module or "").split(".")[0])
check("scan_compare imports stdlib datetime/math + app.planner.chi_so only",
      imports <= {"datetime", "math", "app"}, imports)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)
