# -*- coding: utf-8 -*-
"""E312 (GS E554): DecisionEngine.decide must read the semantic plan's own
fields, never the raw question text, on the fallback path (no _tool_plan).

Field sources (hand-written plans, shaped like SemanticResolver.resolve and
tool_selector.to_semantic_plan output):
  entity  <- semantic_plan["entity"], verbatim (GS E564: the schema path
             locks the field; the canonicalize / known-entity / metric
             inference fallback is removed, see section G)
  action  <- semantic_plan["intent"] through the existing action mapping;
             an empty/unknown intent keeps decide's own default (statistic)
  group_by <- semantic_plan["params"]["group_by"] only; absent -> None

MAIN INVARIANT: the same semantic_plan with a different (or empty)
raw_query yields the identical execution plan (the plan's own "raw_query"
pass-through field excluded), for _from_schema False and True alike.
The raw variants below are factory questions a user can type whose words
name OTHER entities / listing verbs / dimensions than the plan's fields.

Run: python tests/test_e312_decision_engine_fields.py  (from Backend)
"""
import copy
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
logging.disable(logging.CRITICAL)

from app.planner.decision_engine import DecisionEngine  # noqa: E402

DEC = DecisionEngine()
fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if info is None else repr(info)[:300])


RANGE = {"from": "2026-03-01", "to": "2026-03-31"}
RAWS = ["",
        "nh\u1eadp kho th\u00e1ng 8 li\u1ec7t k\u1ec3 chi ti\u1ebft theo th\u00e1ng",
        "show production output listed by month",
        "2026\ub144 3\uc6d4 \uc7ac\uace0 \ubcf4\uc5ec\uc918"]


def bare(plan):
    p = copy.deepcopy(plan)
    p.pop("raw_query", None)
    return p


def invariant(name, plan):
    outs = []
    for raw in RAWS:
        sp = copy.deepcopy(plan)
        sp["raw_query"] = raw
        outs.append(DEC.decide(sp))
    for raw, out in zip(RAWS[1:], outs[1:]):
        check("%s: raw variant %r -> identical plan" % (name, raw[:24]),
              bare(out) == bare(outs[0]), (bare(out), bare(outs[0])))
    return outs[0]


# --- A: entity / intent / group_by all from fields (fallback path) -------
plan_a = {"entity": "defect", "intent": "statistic",
          "params": {"group_by": ["line"], "factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("A fallback defect/line", plan_a)
check("A entity from field", out.get("entity") == "defect", out.get("entity"))
check("A action from intent", out.get("action") == "statistic", out.get("action"))
check("A group_by from params", out.get("group_by") == ["line"], out.get("group_by"))
# --- B: same fields on the schema path (no entity_locked) ----------------
plan_b = dict(plan_a, _from_schema=True)
plan_b["params"] = dict(plan_a["params"])
out = invariant("B schema defect/line", plan_b)
check("B entity from field", out.get("entity") == "defect", out.get("entity"))
check("B group_by from params", out.get("group_by") == ["line"], out.get("group_by"))

# --- C: intent field decides the action, listing/statistic words do not --
plan_c1 = {"entity": "production", "intent": "query",
           "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("C1 intent=query", plan_c1)
check("C1 action stays query", out.get("action") == "query", out.get("action"))
plan_c2 = {"entity": "production", "intent": "statistic",
           "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("C2 intent=statistic", plan_c2)
check("C2 action stays statistic", out.get("action") == "statistic", out.get("action"))
plan_c3 = {"entity": "production", "intent": "report",
           "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("C3 intent=report", plan_c3)
check("C3 report maps to statistic", out.get("action") == "statistic", out.get("action"))

# --- D: unknown / missing intent -> decide's text-free default -----------
for label, extra in (("unknown", {"intent": "unknown"}), ("missing", {})):
    plan_d = {"entity": "production",
              "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
    plan_d.update(extra)
    out = invariant("D intent " + label, plan_d)
    check("D %s intent -> statistic default" % label,
          out.get("action") == "statistic", out.get("action"))

# --- E: no group_by field -> None, period words are not dimensions ------
plan_e = {"entity": "defect", "intent": "statistic",
          "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("E no group_by field", plan_e)
check("E group_by stays None", out.get("group_by") is None, out.get("group_by"))

# --- F: entity field alone: canonical name with underscore ---------------
plan_f = {"entity": "loss_time", "intent": "statistic",
          "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("F loss_time field", plan_f)
check("F entity loss_time kept", out.get("entity") == "loss_time", out.get("entity"))

# --- G: RETIRED (E300, GS E564) metric inference --------------------------
# The old case pinned the fallback branch: a wrong entity field ("date")
# was rescued by inferring the entity from the metrics. That branch is
# removed (decide keeps only the schema path, KHOAN-GO-FB-DE-ENGINE-V1),
# so the field now stands verbatim; the raw-invariance still applies.
plan_g = {"entity": "date", "intent": "statistic",
          "params": {"factoryCode": "TMS", "time_range": dict(RANGE),
                     "metrics": ["defect_count"]}}
out = invariant("G entity from metrics", plan_g)
check("G entity verbatim, metric inference retired", out.get("entity") == "date", out.get("entity"))

# --- H: locked entity is verbatim, raw cannot override -------------------
plan_h = {"entity": "inventory", "entity_locked": True, "intent": "statistic",
          "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("H locked inventory", plan_h)
check("H entity locked", out.get("entity") == "inventory", out.get("entity"))

# --- I: no entity anywhere -> noop default, raw words do not rescue ------
plan_i = {"intent": "statistic",
          "params": {"factoryCode": "TMS", "time_range": dict(RANGE)}}
out = invariant("I no entity", plan_i)
check("I noop without entity field", out.get("entity") is None and out.get("action") == "noop",
      (out.get("entity"), out.get("action")))

print("%d/%d ca dung" % (total - fails, total))
print("DAT" if not fails else "HONG — %d loi" % fails)
raise SystemExit(1 if fails else 0)
