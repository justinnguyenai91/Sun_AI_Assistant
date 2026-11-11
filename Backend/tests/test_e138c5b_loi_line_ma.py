# -*- coding: utf-8 -*-
"""E138-C5B: defect counts by defect code x line (the CT-1111 class).

Rules under test, stated from the brief (not from product code):
  (i) The table has one row per (line, defect code) with separate columns
      line | defect code | defect name | defect count; every cell total is
      the sum of the defect quantities of its records, and the table total
      equals the defect-by-line total for the same records.
  (ii) A record whose line cannot be read is grouped under the unknown-line
      group and noted, never dropped silently; a record no dimension
      identifies stays dropped (the C-0 by-line rule).
  (iii) The template claims only what it supplies: defect_count, never
      defect_percent (the rate stays on the computed join path).
  (iv) The same matrix holds on the plain path and on the computed path
      (kpi.defect.symptom.line), for two factories, and for warehouse-shaped
      flat records (code/name/line from the daily roll-up).
  Mutations: M1 group_by line only -> the matrix assertion fails (no
      defect-code columns); M2 symptom split disabled -> the defect-name
      column disappears and the matrix assertion fails.
Pure Python, synthetic data only. Run: python tests/test_e138c5b_loi_line_ma.py
Last line "DAT - 0 loi / N ca"."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DW_READ_ENABLED", "0")

from app import columns as _columns  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.planner import entity_aggregation as _ea  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402
import app.adapters.mes_api_adapter as maa  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


_PL = Planner(None, None, maa.ApiDataAdapter())
_TPL = QueryBuilder().get_template_by_id("quality.defect.symptom.line") or {}
_TPL_LINE = QueryBuilder().get_template_by_id("quality.defect_rate.line") or {}
_PLAN = {"entity": "defect", "action": "statistic", "group_by": ["line", "symptom"],
          "dimension_fields": _TPL.get("dimension_fields"), "measure": _TPL.get("measure")}
_PLAN_LINE = {"entity": "defect", "action": "statistic", "group_by": "line",
               "dimension_fields": _TPL_LINE.get("dimension_fields"), "measure": _TPL_LINE.get("measure")}


def _rec(line, code, name, qty, factory="TMS"):
    pd = {"defectQty": qty, "defectSymptomDetail": {"code": code, "name": name}}
    if line is not None:
        pd["workStation"] = {"process": {"line": {"code": line, "name": "Line " + line}}}
    return {"processDefect": pd, "factoryCode": factory}


def _matrix(out):
    return {(r.get("lineCode"), r.get("defectCode"), r.get("defectName")): r.get("defect_count")
            for r in out.get("data") or []}


def _total(out):
    return sum((r.get("defect_count") or 0) for r in out.get("data") or [])


_BASE = [_rec("L1", "E01", "Scratch", 3), _rec("L1", "E01", "Scratch", 2),
         _rec("L1", "E02", "Crack", 4), _rec("L2", "E01", "Scratch", 1),
         _rec("L2", "E03", "Dent", 6), _rec("L2", "E03", "Dent", 2)]
_CELLS = {("L1", "E01", "Scratch"): 5, ("L1", "E02", "Crack"): 4,
          ("L2", "E01", "Scratch"): 1, ("L2", "E03", "Dent"): 8}

# ------------------------------------------------------- plain path (i)
_out = _PL._response_phase([dict(r) for r in _BASE], dict(_PLAN))
check("plain: 2 lines x 3 codes, exact cells", _matrix(_out) == _CELLS, _out)
check("plain: every row carries code + name columns",
      all(r.get("defectCode") and r.get("defectName") for r in _out.get("data") or []), _out)
check("plain: table total 18", _total(_out) == 18, _out)

# Cross-check against the defect-by-line totals for the same records.
_by_line = _PL._response_phase([dict(r) for r in _BASE], dict(_PLAN_LINE))
_got_line = {r.get("lineCode"): r.get("defect_count") for r in _by_line.get("data") or []}
check("cross-check: by-line totals match the matrix", _got_line == {"L1": 9, "L2": 9}
      and _total(_by_line) == _total(_out), (_got_line, _by_line))

# ------------------------------------------------- unknown line (ii)
_rows_u = [dict(r) for r in _BASE] + [_rec(None, "E02", "Crack", 5)]
data_notes.begin()
_out_u = _PL._response_phase(_rows_u, dict(_PLAN))
_notes = data_notes.snapshot().get("notes") or []
check("unknown line: matrix gains the unknown group, total 23",
      _matrix(_out_u) == {**_CELLS, ("__unknown__", "E02", "Crack"): 5}
      and _total(_out_u) == 23, _out_u)
check("unknown line: note names the 5 defects",
      any("5 lỗi chưa rõ line" in (vi or "") for vi, _en in _notes), _notes)
check("unknown line: no null lineCode row",
      all(r.get("lineCode") is not None for r in _out_u.get("data") or []), _out_u)
# A record no dimension identifies is still dropped (C-0 by-line rule).
_out_drop = _PL._response_phase([dict(r) for r in _BASE] + [{"processDefect": {"defectQty": 7}}],
                                dict(_PLAN_LINE))
check("unidentifiable record still dropped on the by-line plan",
      _total(_out_drop) == 18, _out_drop)

# ------------------------------------------------- two factories (iv)
_djvn = [_rec("L3", "E01", "Scratch", 2, factory="DJVN"), _rec("L3", "E02", "Crack", 3, factory="DJVN")]
_tms = _PL._response_phase([r for r in _rows_u if r.get("factoryCode") == "TMS"], dict(_PLAN))
_dj = _PL._response_phase([r for r in _djvn if r.get("factoryCode") == "DJVN"], dict(_PLAN))
_both = _PL._response_phase([dict(r) for r in _rows_u + _djvn], dict(_PLAN))
check("two factories: TMS total 23, DJVN total 5, no leak across",
      _total(_tms) == 23 and _total(_dj) == 5 and _matrix(_dj) == {("L3", "E01", "Scratch"): 2, ("L3", "E02", "Crack"): 3}
      and _total(_both) == 28, (_tms, _dj, _both))

# ------------------------------------------------- warehouse flat records (iv)
def _dw_rec(line, code, name, qty):
    return {"defectDate": "2026-08-03", "lineCode": line or "", "modelCode": "MDL1",
            "symptom": code, "defectQty": qty,
            "processDefect": {"defectSymptomDetail": {"code": code, "name": name}}}


_dw = [_dw_rec("MO01", "S1", "Tray xuoc", 5.0), _dw_rec("MO01", "S2", "Lech tam", 3.0),
       _dw_rec(None, "S1", "Tray xuoc", 2.0)]
_out_dw = _PL._response_phase([dict(r) for r in _dw], dict(_PLAN))
check("warehouse rows: code/name split, empty lineCode lands unknown, total 10",
      _matrix(_out_dw) == {("MO01", "S1", "Tray xuoc"): 5, ("MO01", "S2", "Lech tam"): 3,
                            ("__unknown__", "S1", "Tray xuoc"): 2}
      and _total(_out_dw) == 10, _out_dw)

# ------------------------------------------------- computed path (iv)
_cplan = {"type": "computed", "template_id": "kpi.defect.symptom.line", "entity": "defect",
           "action": "statistic", "group_by": ["line", "symptom"],
           "formula": {"metric": "defect_count", "formula": "defect_count",
                       "variables": {"defect_count": "defects.defect_count"}},
           "steps": [{"template_id": "quality.defect.symptom.line", "as": "defects"}]}
_cdata = {"defects": {"plan": dict(_TPL), "rows": [dict(r) for r in _rows_u]}}
data_notes.begin()
_out_c = _PL._response_phase(_cdata, _cplan)
_cnotes = data_notes.snapshot().get("notes") or []
_cgot = {(r.get("line"), r.get("defectCode"), r.get("defectName")): r.get("defect_count")
         for r in _out_c.get("data") or []}
check("computed: same matrix, separate code/name columns, total 23",
      _cgot == {("L1", "E01", "Scratch"): 5.0, ("L1", "E02", "Crack"): 4.0,
                ("L2", "E01", "Scratch"): 1.0, ("L2", "E03", "Dent"): 8.0,
                ("__unknown__", "E02", "Crack"): 5.0}, _out_c)
check("computed: symptom column keeps its combined value",
      {(r.get("line"), r.get("symptom")) for r in _out_c.get("data") or []}
      == {("L1", "E01 - Scratch"), ("L1", "E02 - Crack"), ("L2", "E01 - Scratch"),
          ("L2", "E03 - Dent"), ("__unknown__", "E02 - Crack")}, _out_c)
check("computed: unknown-line note recorded",
      any("5 lỗi chưa rõ line" in (vi or "") for vi, _en in _cnotes), _cnotes)

# ------------------------------------------------- truthful provides (iii) + titles
check("provides: symptom.line claims defect_count only",
      list(_TPL.get("provides") or []) == ["defect_count"], _TPL.get("provides"))
check("titles: defect code/name in vi/en/ko",
      _columns.nhan("defectCode", "vi") == "Mã lỗi" and _columns.nhan("defectCode", "en") == "Defect code"
      and _columns.nhan("defectCode", "ko") == "불량 코드"
      and _columns.nhan("defectName", "vi") == "Tên lỗi" and _columns.nhan("defectName", "en") == "Defect name"
      and _columns.nhan("defectName", "ko") == "불량명",
      (_columns.nhan("defectCode", "vi"), _columns.nhan("defectName", "ko")))

# ------------------------------------------------- mutations
# M1: group by line only -> no defect-code columns, the matrix check fails.
_m1 = _PL._response_phase([dict(r) for r in _BASE], dict(_PLAN, group_by=["line"]))
check("M1 line-only grouping breaks the matrix",
      not (_matrix(_m1) == _CELLS and all("defectCode" in r for r in _m1.get("data") or [])), _m1)
# M2: symptom split disabled -> the defect-name column disappears.
_real_dim = _ea._dim_value


def _no_split(row, dim, fields):
    _v, _f = _real_dim(row, dim, fields)
    return (_v, {"symptom": _v}) if dim == "symptom" else (_v, _f)


_ea._dim_value = _no_split
try:
    _m2 = _PL._response_phase([dict(r) for r in _BASE], dict(_PLAN))
    check("M2 no symptom split breaks the matrix",
          not all(r.get("defectName") for r in _m2.get("data") or []), _m2)
finally:
    _ea._dim_value = _real_dim
_out_ok = _PL._response_phase([dict(r) for r in _BASE], dict(_PLAN))
check("M2 restored -> matrix again", _matrix(_out_ok) == _CELLS, _out_ok)

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
