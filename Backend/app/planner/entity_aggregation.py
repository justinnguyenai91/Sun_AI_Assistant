"""E138-C0: grouping by the plan's entity for Planner._response_phase.

The line grouping in _response_phase was written for production orders (it
reads order rows and emits orderCount / totalPlanQty columns). Applied to
defect records it collapsed everything into one row with a null lineCode and
columns of another entity. Grouping therefore dispatches on the plan entity:

- production (or no entity, the legacy call shape): the caller keeps its
  existing production aggregation; this module returns None.
- defect: count defect records per dimension, the quantity read from the
  plan's declared measure fields and the dimension values read from the
  plan's declared dimension_fields (falling back to the flat field shapes
  the existing line extractor already accepts). A record whose line cannot
  be read is never emitted as a null-lineCode row: when another dimension
  still identifies it (E138-C5B: its defect code) it lands in the
  unknown-line group instead. The symptom dimension also carries its
  defect code and defect name as separate output fields, while the
  grouping key stays the single symptom value as before.
- any other entity: a clear error result, never a table carrying another
  entity's columns.
"""
from typing import Any, Dict, List, Optional

from . import chi_so as _chi_so

_FALLBACK_QTY_FIELDS = (
    "processDefect.defectQty",
    "processDefect.defect_qty",
    "defectQty",
    "defect_qty",
    "defect_count",
    "qty",
    "quantity",
)

# E138-C5B: grouping key for defect records whose line cannot be read.
# Same marker the production line aggregation in planner.py uses for an
# unreadable line, so no null-lineCode row is ever emitted.
_UNKNOWN_LINE = "__unknown__"


def _get_path(obj: Any, path: str):
    if obj is None or not path:
        return None
    cur = obj
    for part in str(path).split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _first_path(row: Dict[str, Any], paths: Any, want_name: bool):
    """First value along the declared paths whose leaf reads as a name (want_name) or as a code."""
    if not isinstance(paths, list):
        return None
    for p in paths:
        if not isinstance(p, str) or not p:
            continue
        leaf = p.rsplit(".", 1)[-1].lower()
        is_name = leaf.endswith("name")
        if is_name != want_name:
            continue
        v = _get_path(row, p)
        if v is not None and not isinstance(v, (dict, list)):
            return v
    return None


def _line_ident(row: Dict[str, Any], fields: Dict[str, Any]):
    """(code, name) of a row's line: declared dimension paths first, then the flat shapes the
    existing production extractor accepts (line object / lineCode / line_code)."""
    paths = fields.get("line") if isinstance(fields, dict) else None
    code = _first_path(row, paths, want_name=False)
    name = _first_path(row, paths, want_name=True)
    line_obj = row.get("line")
    if isinstance(line_obj, dict):
        pk = line_obj.get("pk") if isinstance(line_obj.get("pk"), dict) else {}
        parent = line_obj.get("parentCode")
        if code is None and isinstance(parent, dict):
            code = parent.get("code") or parent.get("value")
        if code is None:
            code = line_obj.get("code") or pk.get("code") or pk.get("id") or line_obj.get("id")
        if name is None:
            name = line_obj.get("name")
    if code is None:
        code = row.get("lineCode") or row.get("line_code") or row.get("lineId")
    if name is None:
        name = row.get("lineName") or row.get("line_name")
    return code, name


def _date_value(row: Dict[str, Any], fields: Dict[str, Any]):
    paths = fields.get("date") if isinstance(fields, dict) else None
    v = _first_path(row, paths, want_name=False)
    if v is None:
        for k in ("defectDate", "defectTime", "date", "planDate"):
            if row.get(k):
                v = row.get(k)
                break
    if v is None:
        return None
    s = str(v)
    return s[:10] if len(s) >= 10 and s[4] == "-" and s[7] == "-" else None


def _dim_value(row: Dict[str, Any], dim: str, fields: Dict[str, Any]):
    """(key, output fields) for one dimension of a defect record, or (None, {}) when unreadable."""
    if dim == "line":
        code, name = _line_ident(row, fields)
        return code, {"lineCode": code, "lineName": name}
    if dim in ("date", "month", "year", "quarter", "week"):
        d = _date_value(row, fields)
        if d is None:
            return None, {}
        if dim == "date":
            return d, {"date": d}
        if dim == "month":
            return d[:7], {"month": d[:7]}
        if dim == "year":
            return int(d[:4]), {"year": int(d[:4])}
        if dim == "quarter":
            q = (int(d[5:7]) - 1) // 3 + 1
            return "%s-Q%d" % (d[:4], q), {"quarter": "%s-Q%d" % (d[:4], q)}
        from datetime import datetime

        iso_year, iso_week, _ = datetime.fromisoformat(d).isocalendar()
        w = "%04d-W%02d" % (iso_year, iso_week)
        return w, {"week": w}
    if dim == "model":
        paths = fields.get("model") if isinstance(fields, dict) else None
        code = _first_path(row, paths, want_name=False)
        name = _first_path(row, paths, want_name=True)
        if code is None:
            code = row.get("modelCode") or row.get("model_code")
        if name is None:
            name = row.get("modelName") or row.get("model_name")
        return code or name, {"modelCode": code, "modelName": name}
    if dim == "processType":
        paths = None
        if isinstance(fields, dict):
            paths = fields.get("processType") or fields.get("process")
        code = _first_path(row, paths, want_name=False)
        name = _first_path(row, paths, want_name=True)
        proc = row.get("process")
        if isinstance(proc, dict):
            if code is None:
                code = proc.get("code")
            if name is None:
                name = proc.get("name")
        if code is None:
            code = row.get("processTypeCode") or row.get("processType")
        if name is None:
            name = row.get("processTypeLabel")
        return code or name, {"processTypeCode": code, "processTypeLabel": name or code}
    if dim == "symptom":
        paths = fields.get("symptom") if isinstance(fields, dict) else None
        code = _first_path(row, paths, want_name=False)
        name = _first_path(row, paths, want_name=True)
        value = code or name or row.get("symptom")
        if isinstance(value, dict):
            value = value.get("code") or value.get("name")
        # E138-C5B: the table shows the defect code and the defect name as
        # separate columns; the grouping key stays the single symptom
        # value (code when present, else name), so grouping is unchanged.
        return value, {"symptom": value, "defectCode": code, "defectName": name}
    return None, {}


def _defect_qty(row: Dict[str, Any], measure: Dict[str, Any]):
    fields = measure.get("field") if isinstance(measure, dict) else None
    candidates: List[str] = []
    if isinstance(fields, str) and fields.strip():
        candidates.append(fields)
    elif isinstance(fields, list):
        candidates.extend(str(f) for f in fields if isinstance(f, str) and f)
    candidates.extend(f for f in _FALLBACK_QTY_FIELDS if f not in candidates)
    for f in candidates:
        v = _get_path(row, f)
        if v is not None:
            return _chi_so.so(v)
    return None


def group_defect_rows(rows: Any, plan: Dict[str, Any], group_by: Any) -> Dict[str, Any]:
    """Count defect records per group_by dimension from the plan's declared measure."""
    dims = [group_by] if isinstance(group_by, str) else list(group_by or [])
    dims = [str(d).strip() for d in dims if str(d).strip()]
    fields = plan.get("dimension_fields") if isinstance(plan.get("dimension_fields"), dict) else {}
    measure = plan.get("measure") if isinstance(plan.get("measure"), dict) else {}
    var = str(measure.get("var") or "defect_count")
    assume_one = measure.get("assume_one_if_missing") is True
    data = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    agg: Dict[Any, Dict[str, Any]] = {}
    for row in data:
        key_parts = []
        out_fields: Dict[str, Any] = {}
        dim_values = [_dim_value(row, dim, fields) for dim in dims]
        line_idx = dims.index("line") if "line" in dims else -1
        if line_idx >= 0:
            line_value = dim_values[line_idx][0]
            if line_value is None or line_value == "":
                # E138-C5B: a record whose line cannot be read is grouped
                # under the unknown-line marker when another dimension
                # still identifies it (e.g. its defect code); a record no
                # dimension identifies is dropped as before, never emitted
                # as a null-lineCode row.
                if any(v is not None and v != ""
                       for i, (v, _f) in enumerate(dim_values) if i != line_idx):
                    dim_values[line_idx] = (_UNKNOWN_LINE, {"lineCode": _UNKNOWN_LINE, "lineName": None})
                else:
                    continue
        for _value, dim_fields in dim_values:
            key_parts.append(_value)
            out_fields.update(dim_fields)
        key = tuple(key_parts)
        if key not in agg:
            agg[key] = dict(out_fields)
            agg[key][var] = 0.0
        qty = _defect_qty(row, measure)
        if qty is None:
            qty = 1.0 if assume_one else 0.0
        agg[key][var] += qty
    result = []
    for item in agg.values():
        v = item[var]
        item[var] = int(v) if float(v).is_integer() else v
        result.append(item)
    return {"data": result, "count": len(result)}


def group_by_entity(rows: Any, plan: Any, group_by: Any) -> Optional[Dict[str, Any]]:
    """Grouped result for a plan whose entity has its own aggregation; an error result for an
    entity with none; None when the caller should use the production aggregation (production
    plans and entity-less legacy plans)."""
    if not isinstance(plan, dict):
        return None
    entity = str(plan.get("entity") or "").strip().lower()
    if entity in ("", "production"):
        return None
    if entity == "defect":
        dims = [group_by] if isinstance(group_by, str) else list(group_by or [])
        if "line" in [str(d).strip() for d in dims]:
            # Defect grouping by line reads the line from each record. When no
            # record carries a line at all, the rows are not defect records to
            # group (e.g. an already-totalled answer whose plan only inherited
            # the line grain from its template): the caller's existing
            # aggregation stands, so the totals are not dropped.
            fields = plan.get("dimension_fields") if isinstance(plan.get("dimension_fields"), dict) else {}
            data = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
            if not any(_line_ident(r, fields)[0] not in (None, "") for r in data):
                # E138-C5B: no line anywhere still falls back to the
                # caller's aggregation when no row carries any other
                # dimension either (grouping would emit nothing); rows
                # another dimension identifies go to the unknown-line
                # group in group_defect_rows instead of being dropped.
                _other = [d for d in dims if d != "line"]
                if not any(_dim_value(r, d, fields)[0] not in (None, "")
                           for r in data for d in _other):
                    return None
        return group_defect_rows(rows, plan, group_by)
    return {"data": [], "count": 0, "error": "khong_cach_gop", "entity": entity}
