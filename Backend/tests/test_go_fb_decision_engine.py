# -*- coding: utf-8 -*-
"""GS E564/E565: DecisionEngine.decide keeps exactly one input path, the
schema path. Every production plan is built by
tool_selector.to_semantic_plan, which always emits entity_locked=True and
_from_schema=True, intent statistic/query, and params without a metrics
key (the frame metrics ride in _frame_metrics).

INVARIANCE (the brief's main criterion): for every schema-shaped plan
below, decide must return the execution plan the pre-change code returned
for the same plan. The expected tuples were measured on the pre-change
root (goc 678eee6735fe) for these hand-written plans and state, per plan:
(entity, action, group_by, metrics, frame_metrics, template_id).
The same plan with a different raw_query must also give the identical
plan (raw_query pass-through excluded), as in the E312 test.

NON-SCHEMA PLANS (the brief's open choice): decide applies the schema
behaviour to them, it does not raise and it does not rescue them: the
entity field is taken verbatim (no canonicalization of the field text,
no known-entity acceptance, no inference from the metrics), and a plan
with no entity field still gets the noop. Reason: the resolver fallback
that produced such plans still reaches decide through the planner until
M1 removes it, so raising would break that path outright; treating it
with the schema rules keeps decide single-path.

Run: python tests/test_go_fb_decision_engine.py  (from Backend)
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
from app.planner import tool_selector as ts  # noqa: E402

DEC = DecisionEngine()
fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if info is None else repr(info)[:300])


RANGE = {"from": "2026-03-01", "to": "2026-03-31"}
RAWS = ["", "show production output listed by month",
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
        check("%s: raw variant -> identical plan" % name,
              bare(out) == bare(outs[0]), (bare(out), bare(outs[0])))
    return outs[0]


def sp(entity, intent="statistic", params=None):
    return {"entity": entity, "intent": intent, "entity_locked": True,
            "_from_schema": True, "raw_query": "schema probe",
            "params": dict(params or {})}


def base(**kw):
    d = {"factoryCode": "TMS", "time_range": dict(RANGE)}
    d.update(kw)
    return d


def expect(name, plan, want):
    out = invariant(name, plan)
    got = (out.get("entity"), out.get("action"), out.get("group_by"),
           out.get("metrics"), out.get("frame_metrics"), out.get("template_id"))
    check("%s: schema output unchanged" % name, got == want, (got, want))
    return out


# --- Schema plans: expectations measured on the pre-change root ---------
expect("stat_group_line", sp("production", params=base(group_by=["line"])),
       ("production", "statistic", ["line"], None, None, "prod.stat.line"))
expect("query_detail", sp("production", intent="query", params=base(group_by=[], _list_detail=True)),
       ("production", "query", None, None, None, "prod.query.raw"))
expect("stat_no_group", sp("production", params=base()),
       ("production", "statistic", "line", None, None, "prod.stat.line"))
expect("frame_defect_count", sp("defect", params=base(_frame_metrics=["defect_count"])),
       ("defect", "statistic", None, None, ["defect_count"], "quality.process_defect.raw"))
expect("frame_oee_nogroup", sp("oee", params=base(_frame_metrics=["oee"])),
       ("oee", "statistic", None, None, ["oee"], "oee.default"))
# (c) GS E676 / GS E589(b) (E312-XOA, approved): decide no longer invents
# defect_percent when the plan names no metric, so the expectation follows
# the new law: metrics None, template from the group_by path.
expect("defect_default_pct", sp("defect", params=base(group_by=["line"])),
       ("defect", "statistic", ["line"], None, None, "quality.defect_rate.line"))
expect("metrics_empty", sp("production", params=base(metrics=[])),
       ("production", "statistic", "line", None, None, "prod.stat.line"))
expect("metrics_oee_on_prod", sp("production", params=base(metrics=["oee", "actual_production_qty"])),
       ("production", "statistic", ["month"], ["actual_production_qty"], None, "prod.po.actual.month"))
expect("metrics_loss", sp("loss_time", params=base(metrics=["downtime_hours"])),
       ("loss_time", "statistic", None, None, None, "loss.line.default"))
out = expect("inventory_query", sp("inventory", intent="query", params={"factoryCode": "TMS"}),
       ("inventory", "statistic", None, None, None, "supply.stock.default"))
check("inventory_query: no defaulted time range", "time_defaulted" not in out, out.get("time_defaulted"))
expect("defect_symptom_pct", sp("defect", params=base(group_by=["symptom"], _frame_metrics=["defect_percent"])),
       ("defect", "statistic", ["symptom"], None, ["defect_percent"], "quality.process_defect.symptom"))
expect("stat_limit_order", sp("production", params=base(group_by=["model"], limit=5, order_by=["-actual"])),
       ("production", "statistic", ["model"], None, None, "prod.stat.model"))

# --- Real to_semantic_plan outputs (hand tickets, no LLM/MES) ------------
_t1 = {"tool": "san_luong", "entity": "production",
       "args": {"factory": "TMS", "from": "2026-03-01", "to": "2026-03-31", "group_by": ["line"]},
       "khung": {"chi_so": []}}
expect("real_tsp_stat", ts.to_semantic_plan(copy.deepcopy(_t1), "production output in March by line"),
       ("production", "statistic", ["line"], None, None, "prod.stat.line"))
_t2 = {"tool": "loi", "entity": "defect",
       "args": {"factory": "TMS", "from": "2026-03-01", "to": "2026-03-31", "detail": True},
       "khung": {"chi_so": ["defect_count"]}}
expect("real_tsp_detail", ts.to_semantic_plan(copy.deepcopy(_t2), "defect details in March"),
       ("defect", "statistic", None, None, ["defect_count"], "quality.process_defect.raw"))
_t3 = {"tool": "oee", "entity": "oee",
       "args": {"factory": "TMS", "from": "2026-03-02", "to": "2026-03-08"},
       "khung": {"chi_so": ["oee"]}}
expect("real_tsp_oee_week", ts.to_semantic_plan(copy.deepcopy(_t3), "OEE last week"),
       ("oee", "statistic", None, None, ["oee"], "oee.default"))

# --- Non-schema plans get the schema behaviour, no rescue ----------------
out = DEC.decide({"entity": "date", "intent": "statistic",
                  "params": base(metrics=["defect_count"])})
check("N1 wrong entity field stays verbatim (no metric inference)",
      out.get("entity") == "date", out.get("entity"))
out = DEC.decide({"entity": "loss time", "intent": "statistic", "params": base()})
check("N2 synonym entity text is not canonicalized",
      out.get("entity") == "loss time", out.get("entity"))
out = DEC.decide({"intent": "statistic", "params": base()})
check("N3 no entity field -> noop", out.get("entity") is None and out.get("action") == "noop",
      (out.get("entity"), out.get("action")))
out = DEC.decide({"entity": "production", "intent": "statistic",
                  "params": base(metrics=["oee", "actual_production_qty"])})
check("N4 non-schema plan takes the schema group_by path",
      out.get("group_by") == ["month"], out.get("group_by"))

# --- The fallback branch is gone from the source --------------------------
_src = open(os.path.join(os.path.dirname(__file__), "..", "app", "planner",
                         "decision_engine.py"), encoding="utf-8").read()
for _gone in ("from_selector", "inferred_entity", "canonical_entity",
              "known_entities", "metric_entity"):
    check("source: %s removed" % _gone, _gone not in _src)

print("%d/%d ca dung" % (total - fails, total))
print("DAT" if not fails else "HONG \u2014 %d loi" % fails)
raise SystemExit(1 if fails else 0)
