"""MUSE-R-44-G1 cross-review probes for MUSE-44-G1 (design 4.4, section 4).

Independent cases not listed in the reviewed article's own test file.
Expectations come from the section-4 contract itself, with small
 hand-written numbers only. On the reviewed code every case passes;
these probes were written to try to break the code and did not.

Run (with the MUSE-44-G1 patch applied):
  cd Backend && python3 tests/test_rv_44_G1.py
"""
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


def _node(node_type, code, has_machine=True, stations=None):
    return {"node_type": node_type, "code": code,
            "has_machine": has_machine,
            "stations_without_machine": list(stations or [])}


def _source(serials):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0,
            "manual_qty": 0, "dropped_rows": 0, "parts": []}


def _part(src, t0, t1, serials):
    return {"src": src, "t0": t0, "t1": t1, "serials": serials,
            "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0}


# 1. Process node, signed gap, partial stations inside a node with a machine.
r = compare(_node("process", "P1", True, ["WS-1"]),
              _source(200), _source(190))
check("rv process gap signed", r["gap"] == -10 and r["gap_pct"] == -5.0, r)
check("rv process partial kept", r["partial_no_machine"] == ["WS-1"], r)
# 2. Work-station node without a machine: only source1, reason stated.
r = compare(_node("work_station", "WS-9", False, ["WS-9"]),
              _source(30), None)
check("rv workstation no-machine reason", r["source2"] is None
      and r["source2_reason"] == "no_machine" and r["gap"] is None, r)
# 3. Equipment node, small counts, gap_pct to one decimal.
r = compare(_node("equipment_id", "EQ-7"), _source(7), _source(8))
check("rv equipment gap_pct", r["gap"] == 1 and r["gap_pct"] == 14.3, r)
# 4. Production-day split: 06:00-14:00 cut at 10:00 -> dw then api.
T0 = datetime(2026, 10, 29, 6, 0, tzinfo=timezone.utc)
T8 = datetime(2026, 10, 29, 8, 0, tzinfo=timezone.utc)
CUT = datetime(2026, 10, 29, 10, 0, tzinfo=timezone.utc)
T12 = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc)
T14 = datetime(2026, 10, 29, 14, 0, tzinfo=timezone.utc)
check("rv split production day", split_period(T0, T14, CUT) == [
    {"src": "dw", "t0": T0, "t1": CUT},
    {"src": "api", "t0": CUT, "t1": T14}])
# 5. Merge of three contiguous parts: sum, boundary is the first part's t1.
m = merge_parts([_part("dw", T0, T8, 5), _part("dw", T8, CUT, 6),
                 _part("api", CUT, T12, 7)])
check("rv merge three parts sum", m["serials"] == 18, m)
check("rv merge three parts boundary", m["boundary"] == T8, m)
# 6. Source1 missing on a process node: source2 kept, gap not zeroed.
r = compare(_node("process", "P2"), None, _source(80))
check("rv source1 missing keeps source2", r["source2"]["serials"] == 80
      and r["source2_reason"] is None and r["gap"] is None, r)
# 7. Rounding of gap_pct to one decimal.
r = compare(_node("line", "L1"), _source(6), _source(7))
check("rv rounding 6 to 7", r["gap_pct"] == 16.7, r)
# 8. Contradictory input (source2 for a no-machine node) is rejected.
raises_valueerror("rv no-machine with source2 raises",
                   lambda: compare(_node("line", "L2", False),
                                 _source(10), _source(1)))
# 9. A gap between merged parts is rejected, not silently summed.
raises_valueerror("rv merge gapped parts raises",
                   lambda: merge_parts([_part("dw", T0, T8, 5),
                                         _part("api", CUT, T12, 7)]))

print("%s - %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)
