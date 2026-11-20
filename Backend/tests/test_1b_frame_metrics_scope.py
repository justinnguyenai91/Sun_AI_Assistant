# -*- coding: utf-8 -*-
"""1B gate F: only the frame metrics an entity is missing reach its plan (MUSE-R-1BF Q3).

Cross-review of 9a1fcc3e found (real, probed): _metrics_beyond_default returned the WHOLE frame list, so in a
multi-metric turn (runs share the turn frame) a run of one entity carried the other entity's metrics, and a metric
the default template already provides rode along with a missing one. Kept as is (prod parity, test_b93_tester
sl_vi_ok vs 76fe946a): a default without a provides list counts as not providing; period-unit grouping.
Pure Python: DecisionEngine helpers + templates.yaml, no Groq / MES / DB / Redis.
Cases:
  A1 defect + [defect_percent] -> [defect_percent]          A2 defect + [defect_count] -> None (default provides it)
  A3 defect + [actual_production_qty, defect_percent] -> [defect_percent] (other entity's metric dropped)
  A4 defect + [defect_count, defect_percent] -> [defect_percent] (provided one does not ride along)
  A5 production + [actual_production_qty] -> [actual_production_qty] (prod parity)
  A6 production + [defect_ppm] -> [defect_ppm] (no production template provides it, but the computed
       metric belongs to production: its formula depends on actual_production_qty, a production metric
       -- _metric_belongs_to_entity, decision_engine.py:420; ontology.yaml:1013-1028)
  A7 inventory + [stock_qty] -> None
  U1 one day -> date   U2 Mon..Sun -> week   U3 whole month -> month   U4 inventory metric -> None
  M  mutation: return the full frame list -> A3 red
Run: python tests/test_1b_frame_metrics_scope.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.planner import decision_engine as de  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def M(entity, metrics, group_by=None):
    return de._metrics_beyond_default(entity, "statistic", group_by, metrics)


def U(metrics, f, t, entity="defect"):
    return de._period_unit_group_by(entity, "statistic", metrics, {"time_range": {"from": f, "to": t}})


def cases():
    return {
        "A1": (M("defect", ["defect_percent"]), ["defect_percent"]),
        "A2": (M("defect", ["defect_count"]), None),
        "A3": (M("defect", ["actual_production_qty", "defect_percent"]), ["defect_percent"]),
        "A4": (M("defect", ["defect_count", "defect_percent"]), ["defect_percent"]),
        "A5": (M("production", ["actual_production_qty"]), ["actual_production_qty"]),
        "A6": (M("production", ["defect_ppm"]), ["defect_ppm"]),
        "A7": (M("inventory", ["stock_qty"]), None),
        "U1": (U(["defect_percent"], "2026-11-04", "2026-11-04"), ["date"]),
        "U2": (U(["defect_percent"], "2026-11-02", "2026-11-08"), ["week"]),
        "U3": (U(["defect_percent"], "2026-10-01", "2026-10-31"), ["month"]),
        "U4": (U(["stock_qty"], "2026-10-01", "2026-10-31", entity="inventory"), None),
    }


for name, (got, want) in cases().items():
    check(name, got == want, "got %s want %s" % (got, want))

_real = de._metrics_beyond_default
de._metrics_beyond_default = lambda e, a, g, fm: list(fm) if _real(e, a, g, fm) else None
check("M", cases()["A3"][0] != ["defect_percent"], "mutation not caught")
de._metrics_beyond_default = _real

print("Passed: %d/%d" % (CA[0] - len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
