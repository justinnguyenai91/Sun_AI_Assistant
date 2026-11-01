"""Compare scan counts from two sources for one node (design 4.4, section 4).

Pure module: no I/O, no LLM, no configuration reading, and no imports
from error, OEE, or loss modules. The only app import is
app.planner.chi_so, the single source for ratio arithmetic (law B65-1:
no division outside chi_so); the design 4.4 contract for gap_pct is
kept by rounding chi_so.ty_le to 1 decimal here.

``serials`` is already a DISTINCT count produced by the caller (an
adapter or a counting function); this module never adds counts of
child nodes, because one serial scanned at several stations counts
once at the parent level. ``verdict`` is always None: no threshold
exists yet, so every level of difference is reported, never judged.

``partial_no_machine`` lists stations without a machine only inside
a node that has a machine. A node without any machine is not
partial: it is wholly without a machine, which ``source2_reason``
(``"no_machine"``) already states, so its partial list is empty.

``merge_parts`` sums the serials of the parts of one source. A
serial scanned on both sides of the dw/api boundary is therefore
counted once per side; the boundary is kept in the output so the
reader of the answer knows the merged number is not deduplicated
across the boundary. No deduplication is guessed between dw and api.
"""

import math
from datetime import datetime

from app.planner import chi_so

_NODE_TYPES = ("line", "process", "work_station", "equipment_id")
_INT_COUNT_KEYS = ("serials", "unlabeled", "manual_rows", "dropped_rows")


def _fail(key, detail):
    raise ValueError("invalid %s: %s" % (key, detail))


def _int_count(container, key):
    if key not in container:
        _fail(key, "missing")
    value = container[key]
    if type(value) is not int or value < 0:
        _fail(key, "must_be_non_negative_int")
    return value


def _number(container, key):
    if key not in container:
        _fail(key, "missing")
    value = container[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(key, "must_be_number")
    if not math.isfinite(value) or value < 0:
        _fail(key, "must_be_finite_non_negative")
    return value


def _validate_source(source, name):
    if source is None:
        return None
    if not isinstance(source, dict):
        _fail(name, "must_be_dict_or_none")
    _int_count(source, "serials")
    for key in ("unlabeled", "manual_rows", "dropped_rows"):
        if key in source:
            _int_count(source, key)
    if "manual_qty" in source:
        _number(source, "manual_qty")
    if "parts" in source and not isinstance(source["parts"], list):
        _fail("parts", "must_be_list")
    return source


def _validate_node(node):
    if not isinstance(node, dict):
        _fail("node", "must_be_dict")
    if node.get("node_type") not in _NODE_TYPES:
        _fail("node_type", "must_be_known_node_type")
    if not isinstance(node.get("code"), str):
        _fail("code", "must_be_string")
    if type(node.get("has_machine")) is not bool:
        _fail("has_machine", "must_be_bool")
    stations = node.get("stations_without_machine", [])
    if not isinstance(stations, (list, tuple)):
        _fail("stations_without_machine", "must_be_list_of_codes")
    for code in stations:
        if not isinstance(code, str):
            _fail("stations_without_machine", "every_code_must_be_string")
    return node, list(stations)


def _validate_datetime(value, key):
    if not isinstance(value, datetime):
        _fail(key, "must_be_datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        _fail(key, "must_be_timezone_aware")
    return value

def compare(node, source1, source2):
    """Compare two scan-count sources for one node (section 4.2, C1-C6)."""
    node, stations = _validate_node(node)
    source1 = _validate_source(source1, "source1")
    source2 = _validate_source(source2, "source2")
    has_machine = node["has_machine"]
    if not has_machine and source2 is not None:
        _fail("source2", "must_be_none_without_machine")
    if not has_machine:
        reason = "no_machine"
        source2_out = None
    elif source2 is None:
        reason = "unavailable"
        source2_out = None
    else:
        reason = None
        source2_out = dict(source2)
    if source1 is not None and source2_out is not None:
        gap = source2_out["serials"] - source1["serials"]
        pct = chi_so.ty_le(gap, source1["serials"])
        gap_pct = float(round(pct, 1)) if pct is not None else None
    else:
        gap = None
        gap_pct = None
    return {
        "node": dict(node),
        "source1": dict(source1) if source1 is not None else None,
        "source2": source2_out,
        "source2_reason": reason,
        "gap": gap,
        "gap_pct": gap_pct,
        "partial_no_machine": stations if has_machine else [],
        "verdict": None,
    }


def split_period(t0, t1, cutoff):
    """Split [t0, t1) at the dw cutoff (section 4.3, rule L7)."""
    _validate_datetime(t0, "t0")
    _validate_datetime(t1, "t1")
    if t0 >= t1:
        _fail("period", "t0_must_be_before_t1")
    if cutoff is None:
        return [{"src": "api", "t0": t0, "t1": t1}]
    _validate_datetime(cutoff, "cutoff")
    if t1 <= cutoff:
        return [{"src": "dw", "t0": t0, "t1": t1}]
    if t0 >= cutoff:
        return [{"src": "api", "t0": t0, "t1": t1}]
    return [{"src": "dw", "t0": t0, "t1": cutoff},
            {"src": "api", "t0": cutoff, "t1": t1}]


def merge_parts(parts):
    """Merge the parts of one source (section 4.4)."""
    if not isinstance(parts, list):
        _fail("parts", "must_be_list")
    if not parts:
        _fail("parts", "must_not_be_empty")
    totals = {key: 0 for key in _INT_COUNT_KEYS}
    totals["manual_qty"] = 0
    previous_t1 = None
    for part in parts:
        if not isinstance(part, dict):
            _fail("part", "must_be_dict")
        if part.get("src") not in ("dw", "api"):
            _fail("src", "must_be_dw_or_api")
        _validate_datetime(part.get("t0"), "t0")
        _validate_datetime(part.get("t1"), "t1")
        if part["t0"] >= part["t1"]:
            _fail("part", "t0_must_be_before_t1")
        if previous_t1 is not None and part["t0"] != previous_t1:
            _fail("parts", "parts_must_be_contiguous")
        previous_t1 = part["t1"]
        for key in _INT_COUNT_KEYS:
            totals[key] += _int_count(part, key)
        totals["manual_qty"] += _number(part, "manual_qty")
    totals["parts"] = [dict(part) for part in parts]
    totals["boundary"] = None if len(parts) == 1 else parts[0]["t1"]
    return totals
