# -*- coding: utf-8 -*-
"""E138-C0: defect rate / defect count by dimension (the CT-1111 class).

Rules under test, stated from the brief (not from product code):
  (i) A template's provides claim is truthful: a ratio metric (ontology
      rollup "ratio" with formula + depends_on) is claimable only when
      every dependency is also in the template's own provides (or its
      measure var, or the provides of its computed steps). No raw
      defect-record template claims defect_percent: the rate is answered
      by the computed path that joins production (steps defect_count +
      actual_production_qty). The invariant scan below fails the suite
      if any template claims a ratio it cannot supply itself.
  (ii) Grouping follows the plan entity: production keeps the existing
      order aggregation; defect counts defect records per line from the
      record's declared measure field; an entity with no aggregation gets a
      clear error, never another entity's columns or a null lineCode row.
  Matrix: decide() entity {defect, production} x group_by {line, model,
  processType, none} x frame_metrics {None, [], [defect_percent],
  [defect_count]}, plus the templates scan and the grouping cases.
  Mutations: M1 make the routing trust any template (_template_provides_metric
  always True) -> the frame plan falls off the computed path;
  M2 disable the entity dispatch -> the defect grouping case breaks.
Pure Python, synthetic data only. Run: python tests/test_e138c0_loi_line.py
Last line "DAT — 0 loi / N ca"."""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DW_READ_ENABLED", "0")

from app.planner import decision_engine as de  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402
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


def scan_violations(templates):
    """Rule (i) applied to a template list: [(template_id, metric, missing_deps)]."""
    metrics = (_load("ontology.yaml") or {}).get("metrics") or {}
    by_id = {t.get("id"): t for t in templates if isinstance(t, dict)}
    out = []
    for t in templates:
        if not isinstance(t, dict):
            continue
        provides = [str(x) for x in (t.get("provides") or [])]
        avail = set(provides)
        meas = t.get("measure")
        if isinstance(meas, dict) and meas.get("var"):
            avail.add(str(meas["var"]))
        for step in t.get("steps") or []:
            st = by_id.get((step or {}).get("template_id")) or {}
            avail |= {str(x) for x in (st.get("provides") or [])}
        for m in provides:
            mdef = metrics.get(m) or {}
            if mdef.get("rollup") != "ratio":
                continue
            deps = [str(d) for d in (mdef.get("depends_on") or [])]
            if not deps:
                continue
            missing = [d for d in deps if d not in avail]
            if missing:
                out.append((t.get("id"), m, missing))
    return out


# ---------------------------------------------------------------- scan (i)
_templates = (_load("templates.yaml") or {}).get("templates") or []
_by_id_t = {t.get("id"): t for t in _templates if isinstance(t, dict)}
_unrouted = []
for _tid, _m, _missing in scan_violations(_templates):
    _t = _by_id_t.get(_tid) or {}
    _beyond = de._metrics_beyond_default(str(_t.get("entity") or ""), str(_t.get("action") or "statistic"),
                                         _t.get("group_by"), [_m])
    if _beyond != [_m]:
        _unrouted.append((_tid, _m, _beyond))
check("scan: every non-self-contained ratio claim is routed beyond its template",
      _unrouted == [], _unrouted)
check("scan: no template claims a ratio metric it cannot supply itself",
      scan_violations(_templates) == [], scan_violations(_templates))
# Mutation: a false defect_percent claim re-added to a raw template
# must turn the scan red.
_mut = copy.deepcopy(_templates)
for _t in _mut:
    if _t.get("id") == "quality.defect.symptom.line":
        _t["provides"] = list(_t.get("provides") or []) + ["defect_percent"]
        break
check("scan mutation: false defect_percent claim on a raw template is caught",
      any(v[0] == "quality.defect.symptom.line" and v[1] == "defect_percent"
          for v in scan_violations(_mut)), scan_violations(_mut))

# ------------------------------------------------------- decide() matrix
_DEC = de.DecisionEngine()


def _decide(entity, group_by, frame_metrics):
    sp = {"entity": entity, "intent": "statistic", "_from_schema": True, "raw_query": "x",
          "params": {"group_by": group_by, "_frame_metrics": frame_metrics,
                     "from": "2026-11-10", "to": "2026-11-10"}}
    return _DEC.decide(sp)


def _computed_steps(plan):
    from app.planner.planner import Planner
    import app.adapters.mes_api_adapter as maa

    conv = Planner(None, None, maa.ApiDataAdapter())._maybe_build_dynamic_computed_plan(dict(plan))
    if conv.get("type") != "computed":
        return None
    return {(s.get("template_metric"), s.get("entity")) for s in conv.get("steps") or []}


_JOIN = {("defect_count", "defect"), ("actual_production_qty", "production")}
_DIMS = (["line"], ["model"], ["processType"], None)
for _gb in _DIMS:
    _p = _decide("defect", _gb, ["defect_percent"])
    check("defect %s frame defect_percent -> computed join" % (_gb,),
          _p.get("metrics") == ["defect_percent"] and _computed_steps(_p) == _JOIN,
          (_p.get("metrics"), _computed_steps(_p)))
    _p = _decide("defect", _gb, ["defect_count"])
    check("defect %s frame defect_count -> plain plan" % (_gb,),
          _p.get("metrics") is None and _p.get("template_id") is not None
          and _computed_steps(_p) is None, (_p.get("metrics"), _p.get("template_id")))
    _p = _decide("defect", _gb, [])
    check("defect %s empty frame -> plain plan" % (_gb,),
          _p.get("metrics") is None and _computed_steps(_p) is None, _p.get("metrics"))
    _p = _decide("production", _gb, ["defect_percent"])
    check("production %s frame defect_percent stays production-provided" % (_gb,),
          _p.get("metrics") == ["defect_percent"], _p.get("metrics"))
    _p = _decide("production", _gb, None)
    check("production %s no frame -> no defect default" % (_gb,),
          _p.get("metrics") is None, _p.get("metrics"))
# E300 (GS E589(b), KHOAN-E312-DECISION-ENGINE-XOA-V1): the D1 default is
# removed -- decide never invents defect_percent, with or without a frame;
# a metric-less defect plan runs the plain defect-count template.
for _gb in (["line"], ["model"], ["processType"]):
    _p = _decide("defect", _gb, None)
    check("defect %s no frame -> no invented metric (D1 removed)" % (_gb,),
          _p.get("metrics") is None and _p.get("template_id") is not None
          and _computed_steps(_p) is None, (_p.get("metrics"), _p.get("template_id")))
_p = _decide("defect", None, None)
check("defect no dim no frame -> no default", _p.get("metrics") is None, _p.get("metrics"))

# M1 (decide level): routing that trusts any template (always True)
# -> the frame plan falls off the computed path onto the raw template.
_real_tpm = de._template_provides_metric
de._template_provides_metric = lambda qb, tpl, m: True
try:
    _p = _decide("defect", ["line"], ["defect_percent"])
    check("M1 decide falls back to raw template", _p.get("metrics") is None
          and _p.get("template_id") == "quality.defect_rate.line", (_p.get("metrics"), _p.get("template_id")))
finally:
    de._template_provides_metric = _real_tpm
_p = _decide("defect", ["line"], ["defect_percent"])
check("M1 restored -> computed join again", _p.get("metrics") == ["defect_percent"], _p.get("metrics"))

# ------------------------------------------------------------ grouping (ii)
from app.planner import entity_aggregation  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
import app.adapters.mes_api_adapter as maa  # noqa: E402

_PL = Planner(None, None, maa.ApiDataAdapter())
_TPL = QueryBuilder().get_template_by_id("quality.defect_rate.line") or {}
_DPLAN = {"entity": "defect", "action": "statistic", "group_by": "line",
          "dimension_fields": _TPL.get("dimension_fields"), "measure": _TPL.get("measure")}


def _rec(code, name, qty, **extra):
    pd = {"defectQty": qty, "workStation": {"process": {"line": {"code": code, "name": name}}}}
    pd.update(extra)
    return {"processDefect": pd}


_ROWS = [_rec("L1", "Line 1", 3), _rec("L1", "Line 1", 2), _rec("L2", "Line 2", 5),
         _rec("L3", "Line 3", 1), {"processDefect": {"defectQty": 7}}]
_out = _PL._response_phase([dict(r) for r in _ROWS], dict(_DPLAN))
_by = {r.get("lineCode"): r for r in _out.get("data") or []}
check("defect by line: 3 lines, totals, no null lineCode",
      _out.get("count") == 3 and set(_by) == {"L1", "L2", "L3"}
      and _by["L1"].get("defect_count") == 5 and _by["L2"].get("defect_count") == 5
      and _by["L3"].get("defect_count") == 1 and _by["L1"].get("lineName") == "Line 1"
      and all("orderCount" not in r and "totalPlanQty" not in r for r in _by.values()), _out)

_tot = [{"defectQty": 7317, "totalDefectQty": 7317}]
_out = _PL._response_phase([dict(r) for r in _tot], dict(_DPLAN))
check("defect rows with no line anywhere: totals are not dropped",
      _out.get("count") == 1 and (_out.get("data") or [{}])[0].get("totalDefectQty") == 7317, _out)

_flat = [{"lineCode": "L1", "defectQty": 4}, {"lineCode": "L1", "defectQty": 1}, {"lineCode": "L2", "defectQty": 2}]
_out = _PL._response_phase([dict(r) for r in _flat], dict(_DPLAN))
_by = {r.get("lineCode"): r.get("defect_count") for r in _out.get("data") or []}
check("defect by line: flat rows", _by == {"L1": 5, "L2": 2}, _out)

_mplan = dict(_DPLAN)
_mplan["group_by"] = ["month", "line"]
_mrows = [_rec("L1", "Line 1", 3, defectDate="2026-08-05"), _rec("L2", "Line 2", 5, defectDate="2026-08-06"),
          _rec("L1", "Line 1", 2, defectDate="2026-09-01")]
_out = _PL._response_phase(_mrows, _mplan)
_got = {(r.get("month"), r.get("lineCode")): r.get("defect_count") for r in _out.get("data") or []}
check("defect by month+line", _got == {("2026-08", "L1"): 3, ("2026-08", "L2"): 5, ("2026-09", "L1"): 2}, _out)

_out = _PL._response_phase([dict(r) for r in _ROWS],
                           {"entity": "inventory", "action": "statistic", "group_by": "line"})
check("entity without aggregation -> clear error, no foreign columns",
      _out.get("data") == [] and bool(_out.get("error")), _out)

_prow = [{"lineCode": "L1", "planQty": 10, "actualQty": 8}, {"lineCode": "L1", "planQty": 5, "actualQty": 5},
         {"lineCode": "L2", "planQty": 7, "actualQty": 6}]
_out = _PL._response_phase([dict(r) for r in _prow],
                           {"entity": "production", "action": "statistic", "group_by": "line"})
_by = {r.get("lineCode"): r for r in _out.get("data") or []}
check("production by line unchanged",
      _by.get("L1", {}).get("orderCount") == 2 and _by.get("L1", {}).get("totalPlanQty") == 15
      and _by.get("L1", {}).get("totalActualQty") == 13 and _by.get("L2", {}).get("orderCount") == 1, _out)

_srows = [_rec("L1", "Line 1", 3), _rec("L2", "Line 2", 5)]
_out = _PL._response_phase([dict(r) for r in _srows],
                           {"entity": "defect", "action": "statistic", "group_by": "symptom"})
check("defect by symptom (no line) untouched by the line dispatch",
      _out.get("count") == 2 and all("orderCount" not in r for r in _out.get("data") or []), _out)

# M2: dispatch disabled -> defect rows fall into the production aggregation.
_real_group = entity_aggregation.group_by_entity
entity_aggregation.group_by_entity = lambda rows, plan, gb: None
try:
    _out = _PL._response_phase([dict(r) for r in _ROWS], dict(_DPLAN))
    _mut_rows = _out.get("data") or []
    check("M2 no-dispatch breaks the defect table",
          not (_out.get("count") == 3 and all("defect_count" in r for r in _mut_rows)), _out)
finally:
    entity_aggregation.group_by_entity = _real_group
_out = _PL._response_phase([dict(r) for r in _ROWS], dict(_DPLAN))
check("M2 restored -> defect table again", _out.get("count") == 3, _out)

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
