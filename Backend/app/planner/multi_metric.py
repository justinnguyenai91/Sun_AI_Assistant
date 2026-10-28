"""Tier 2 multi-metric planning: pure function over a tier 1 frame.

The tier 1 frame already carries the metric keys chosen by the language
model (frame chi_so, a closed set from ontology.metrics) and the
unrecognised metric texts (frame chua_hieu items of kind chi_so).
This module never reads the user sentence and never splits it: it only
looks up each key in ontology.metrics, matches the metric entity to a
tool entity, and reports keys without a tool as unsupported.

Result shape: runs is one entry per distinct key that has a tool, in
the order the keys were given, each with the tool name and the
effective period as its args. Unsupported entries come first for keys
without a tool (reason no_tool, name is the key itself, because
ontology.metrics carries no per-language display name and the frame
carries no language), then for unrecognised texts (reason
not_recognized, name is the verbatim text). When clarify is set, runs
and unsupported are empty.

Clarify reasons, checked in this order: too_many_metrics when the
number of distinct keys that have a tool exceeds
ontology.khung.max_metrics_per_question; mixed_periods when any
chua_hieu item has kind ky; no_period when neither the frame nor
the prior frame carries a usable period. A period is usable when
thoi_gian is a dict whose kieu is present and is not khong_co.
A frame without a usable period inherits the prior frame period.

Keys that are not in ontology.metrics (including the extra keys
listed under khung.chi_so_them) have no entity, so they follow the
same no_tool path as any other key without a tool: there is no
special branch for them.

Configuration errors: a missing or non-dict khung, a missing or
non-dict metrics section, or a missing or non-integer
max_metrics_per_question raises ValueError naming the offending
key. There is no silent default.
"""

from typing import Any, Dict, List, Optional


def _usable_period(frame: Any) -> Optional[Dict[str, Any]]:
    """Return the frame period dict when it is usable, else None."""
    if not isinstance(frame, dict):
        return None
    period = frame.get("thoi_gian")
    if not isinstance(period, dict):
        return None
    kind = period.get("kieu")
    if not isinstance(kind, str):
        return None
    kind = kind.strip()
    if not kind:
        return None
    if kind == "khong_co":
        return None
    return period


def _tool_for_entity(tools: Any, entity: str) -> Optional[str]:
    """Return the name of the first tool serving the entity, else None."""
    if not isinstance(tools, list):
        return None
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        tool_entity = tool.get("entity")
        if isinstance(tool_entity, str):
            tool_entity = tool_entity.strip()
        if tool_entity != entity:
            continue
        tool_name = tool.get("name")
        if isinstance(tool_name, str) and tool_name.strip():
            return tool_name.strip()
    return None


def plan_metrics(frame: Any, ontology: Any, tools: Any, prior_frame: Any = None) -> Dict[str, Any]:
    """Plan one tool run per distinct metric key that has a tool."""
    if not isinstance(ontology, dict):
        raise ValueError("metrics")
    khung = ontology.get("khung")
    if not isinstance(khung, dict):
        raise ValueError("khung")
    limit = khung.get("max_metrics_per_question")
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("max_metrics_per_question")
    metrics = ontology.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError("metrics")
    frame_dict = frame if isinstance(frame, dict) else {}
    raw_keys = frame_dict.get("chi_so")
    keys: List[str] = []
    if isinstance(raw_keys, list):
        for raw_key in raw_keys:
            if not isinstance(raw_key, str):
                continue
            key = raw_key.strip()
            if key and key not in keys:
                keys.append(key)
    raw_unclear = frame_dict.get("chua_hieu")
    mixed = False
    unknown: List[str] = []
    if isinstance(raw_unclear, list):
        for item in raw_unclear:
            if not isinstance(item, dict):
                continue
            raw_loai = item.get("loai")
            loai = raw_loai.strip().lower() if isinstance(raw_loai, str) else ""
            if loai == "ky":
                mixed = True
            elif loai == "chi_so":
                raw_name = item.get("nguyen_van")
                if isinstance(raw_name, str) and raw_name.strip() and raw_name not in unknown:
                    unknown.append(raw_name)
    runs: List[Dict[str, Any]] = []
    unsupported: List[Dict[str, Any]] = []
    for key in keys:
        definition = metrics.get(key)
        entity = definition.get("entity") if isinstance(definition, dict) else None
        if isinstance(entity, str):
            entity = entity.strip()
        tool_name = _tool_for_entity(tools, entity) if entity else None
        if tool_name is not None:
            runs.append({"metric": key, "tool": tool_name, "args": {}})
        else:
            unsupported.append({"name": key, "reason": "no_tool"})
    if len(runs) > limit:
        return {"runs": [], "unsupported": [], "clarify": "too_many_metrics"}
    if mixed:
        return {"runs": [], "unsupported": [], "clarify": "mixed_periods"}
    period = _usable_period(frame_dict)
    if period is None:
        period = _usable_period(prior_frame)
    if period is None:
        return {"runs": [], "unsupported": [], "clarify": "no_period"}
    for run in runs:
        run["args"] = {"thoi_gian": dict(period)}
    for name in unknown:
        unsupported.append({"name": name, "reason": "not_recognized"})
    return {"runs": runs, "unsupported": unsupported, "clarify": None}
