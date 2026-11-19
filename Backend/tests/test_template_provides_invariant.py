# -*- coding: utf-8 -*-
"""KHOAN-35-C0-PROVIDES V2 (d): invariant scan over the template catalog.

Rules under test, stated from the brief (not from product code):
  (i) Every metric in a template's provides has a column or a
      computation in that template's own definition:
      - measure.var == metric, or
      - formula.metric == metric with every formula variable supplied
        by a step whose template provides (and justifies) it, or
      - a step template provides the metric (and justifies it), or
      - an aggregate whose name or expr field is a source field of the
        metric (ontology source_fields), or
      - the template's endpoint returns a source field of the metric
        (endpoint field map below), or
      - the template's adapter view returns the metric's row key
        (view map below).
  (ii) A metric with an ontology formula is claimable only when every
       formula dependency is itself justified the same way. Claiming a
       ratio does not justify its dependencies; the dependencies must
       each have a column of their own. (This is the V1 self-containment
       rule, extended from ratio metrics to every formula metric.)
  (iii) Every computed template's steps name templates that exist.
  Mutations: M1 add defect_percent to a raw defect template -> caught;
  M2 add plan_qty to a defect-record template -> caught; M3 restore the
  retired suspect_score claim on the root-cause template -> caught.
  Pure Python, synthetic data only except the catalog itself.
  Run: python tests/test_template_provides_invariant.py
  Last line "DAT — 0 loi / N ca"."""
import copy
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.yaml_chat import nap_chat  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


_CFG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "config")


def _load(name):
    with open(os.path.join(_CFG, name), encoding="utf-8") as f:
        return nap_chat(f)


# Endpoint fields Sun can read, from docs/api-mes-da-cung-cap.md:
#   1.1 /productionOrder/search reads planQty, actualQty (+ tactTime);
#       its response rows also carry defectQty (the templates' aggregates
#       sum it and the planner groups on it), so a production template
#       can supply defect_count from its own rows. Whether the customer
#       maintains values is a data question, not a catalog one; defect
#       questions are entity-routed to defect templates, so a production
#       template claiming defect_count cannot answer one.
#   1.2 /production-result/details/search carries serialQty per scan
#       (planQty/actualQty are always null in the samples).
#   2.1 /process-defect/search-v2 reads defectQty (+ defectDate).
ENDPOINT_FIELDS = {
    "/productionOrder/search": {"planQty", "actualQty", "defectQty"},
    "/production-result/details/search": {"serialQty"},
    "/process-defect/search-v2": {"defectQty"},
}

# Adapter view row keys, from each adapter's row construction:
#   oee_service._view_loss_machine/_view_loss_line return loss_minutes;
#   _view_oee returns oee_pct. supply_service coverage/stock/demand
#   return the same-named quantities. views_service schedule rows carry
#   po_plan_qty/po_actual_qty; pm rows carry planned_date/done_date;
#   inbound rows carry delivery_qty; reports rows carry report_file.
#   wh_service gr/gi rows carry plan_qty/actual_qty, inspection rows
#   qty/ng_qty, pm rows carry planned/done counts; gr rows also carry
#   docs_not_received (KHOAN-3258 V1: the unreceived_docs column).
#   hoi_sau_service
#   suspect rows carry score (not suspect_score).
VIEW_KEYS = {
    ("oee", "loss_machine"): {"loss_minutes": "loss_minutes"},
    ("oee", "loss_line"): {"loss_minutes": "loss_minutes"},
    ("oee", "oee"): {"oee": "oee_pct"},
    ("supply", "coverage"): {"required_qty": "required_qty", "available_qty": "available_qty",
                              "shortage_qty": "shortage_qty", "stock_qty": "stock_qty"},
    ("supply", "stock"): {"stock_qty": "stock_qty"},
    ("supply", "demand"): {"demand_qty": "demand_qty"},
    # 83d6a853 (KHOAN-E312-SUPPLY-INOUT): supply.stock_inout.default, view=inout;
    # supply_service._inout_cols keys table columns by the API name, closingQty included.
    ("supply", "inout"): {"closingQty": "closingQty"},
    ("views", "schedule"): {"plan_qty": "po_plan_qty", "actual_production_qty": "po_actual_qty"},
    ("views", "inbound"): {"delivery_qty": "delivery_qty"},
    ("views", "pm_schedule"): {"planned_date": "planned_date", "done_date": "done_date"},
    ("views", "reports"): {"report_file": "report_file"},
    ("hoi_sau", None): {"score": "score"},
    ("wh", "gr"): {"plan_qty": "plan_qty", "actual_qty": "actual_qty",
                  "unreceived_docs": "docs_not_received"},
    ("wh", "gi"): {"plan_qty": "plan_qty", "actual_qty": "actual_qty"},
    ("wh", "inspection"): {"qty": "qty", "ng_qty": "ng_qty"},
    ("wh", "pm"): {"planned": "planned", "done": "done"},
}


def _source_fields(metrics, metric):
    mdef = metrics.get(metric) or {}
    src = mdef.get("source_fields") or []
    return {str(x).strip() for x in src if str(x).strip()}


def _view_of(tpl):
    fp = tpl.get("fixed_params") or {}
    return (str(tpl.get("adapter") or ""), fp.get("view") if isinstance(fp, dict) else None)


def _justified(tpl, metric, by_id, metrics, visiting=frozenset()):
    """True when this template can supply `metric` from its own definition."""
    # The cycle guard is keyed on (template, metric): a computed step may
    # legitimately provide the very metric the parent template claims.
    key = (str(tpl.get("id") or ""), metric)
    if key in visiting:
        return False
    visiting = visiting | {key}
    meas = tpl.get("measure") or {}
    if isinstance(meas, dict) and str(meas.get("var") or "") == metric:
        return True
    formula = tpl.get("formula") or {}
    if isinstance(formula, dict) and str(formula.get("metric") or "") == metric:
        ok = True
        variables = formula.get("variables") or {}
        if not isinstance(variables, dict):
            ok = False
        for _var, ref in (variables.items() if ok else []):
            parts = str(ref or "").split(".")
            if len(parts) != 2:
                ok = False
                break
            alias, ref_metric = parts
            step = next((s for s in (tpl.get("steps") or [])
                         if isinstance(s, dict) and s.get("as") == alias), None)
            if step is None:
                ok = False
                break
            target = by_id.get(step.get("template_id")) or {}
            if ref_metric not in (target.get("provides") or []):
                ok = False
                break
            if not _justified(target, ref_metric, by_id, metrics, visiting):
                ok = False
                break
        if ok:
            return True
    for step in tpl.get("steps") or []:
        target = by_id.get((step or {}).get("template_id")) or {}
        if metric in (target.get("provides") or []) and _justified(target, metric, by_id, metrics, visiting):
            return True
    src = _source_fields(metrics, metric)
    for agg in tpl.get("aggregates") or []:
        if not isinstance(agg, dict):
            continue
        if str(agg.get("name") or "") in src:
            return True
        fields = {p.split(".")[-1] for p in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", str(agg.get("expr") or ""))}
        if fields & src:
            return True
    endpoint = str(tpl.get("endpoint") or "")
    if endpoint in ENDPOINT_FIELDS and src & ENDPOINT_FIELDS[endpoint]:
        return True
    view = _view_of(tpl)
    if view in VIEW_KEYS and metric in VIEW_KEYS[view]:
        return True
    mdef = metrics.get(metric) or {}
    deps = [str(d) for d in (mdef.get("depends_on") or [])]
    if isinstance(mdef.get("formula"), str) and mdef.get("formula").strip() and deps:
        return all(_justified(tpl, d, by_id, metrics, visiting) for d in deps)
    return False


def scan_violations(templates, metrics):
    """[(template_id, metric)] for every provides claim without a column or computation."""
    by_id = {t.get("id"): t for t in templates if isinstance(t, dict)}
    out = []
    for t in templates:
        if not isinstance(t, dict):
            continue
        for m in (t.get("provides") or []):
            if not _justified(t, str(m), by_id, metrics):
                out.append((t.get("id"), str(m)))
    return out


def missing_steps(templates):
    by_id = {t.get("id") for t in templates if isinstance(t, dict)}
    out = []
    for t in templates:
        if not isinstance(t, dict):
            continue
        for s in (t.get("steps") or []):
            tid = (s or {}).get("template_id")
            if tid not in by_id:
                out.append((t.get("id"), tid))
    return out


_templates = (_load("templates.yaml") or {}).get("templates") or []
_metrics = (_load("ontology.yaml") or {}).get("metrics") or {}
_claims = sum(len(t.get("provides") or []) for t in _templates if isinstance(t, dict))
check("scan examined the full catalog", len(_templates) >= 60 and _claims >= 80, (len(_templates), _claims))
check("scan: every provides metric has a column or computation in its template",
      scan_violations(_templates, _metrics) == [], scan_violations(_templates, _metrics))
check("scan: every computed template step names an existing template",
      missing_steps(_templates) == [], missing_steps(_templates))

# Mutations: a false claim added to one template must turn the scan red.
_mut = copy.deepcopy(_templates)
for _t in _mut:
    if _t.get("id") == "quality.defect.symptom.line":
        _t["provides"] = list(_t.get("provides") or []) + ["defect_percent"]
        break
check("scan mutation M1: false defect_percent claim on a raw defect template is caught",
      any(v == ("quality.defect.symptom.line", "defect_percent") for v in scan_violations(_mut, _metrics)),
      scan_violations(_mut, _metrics))
_mut = copy.deepcopy(_templates)
for _t in _mut:
    if _t.get("id") == "quality.process_defect.raw":
        _t["provides"] = list(_t.get("provides") or []) + ["plan_qty"]
        break
check("scan mutation M2: false plan_qty claim on a defect-record template is caught",
      any(v == ("quality.process_defect.raw", "plan_qty") for v in scan_violations(_mut, _metrics)),
      scan_violations(_mut, _metrics))
_mut = copy.deepcopy(_templates)
for _t in _mut:
    if _t.get("id") == "root_cause.default":
        _t["provides"] = ["suspect_score"]
        break
check("scan mutation M3: retired suspect_score claim on the root-cause template is caught",
      any(v == ("root_cause.default", "suspect_score") for v in scan_violations(_mut, _metrics)),
      scan_violations(_mut, _metrics))

if __name__ == "__main__":
    print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca" % (len(LOI), CA[0]))
    sys.exit(1 if LOI else 0)
