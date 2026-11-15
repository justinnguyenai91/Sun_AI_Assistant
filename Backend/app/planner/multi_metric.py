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

Tool choice reads the single tool-to-metric source in tools.yaml: a key
is served by the tools whose metrics list contains it, preferring the
tool whose entity equals the key's ontology entity, else the first such
tool in tools.yaml order. Keys that are not in ontology.metrics
(including the extra keys listed under khung.chi_so_them) have no
ontology entity, so they use the first tool in that order. A key whose
chosen tool's entity is not in runnable_entities (when given) is not
run in the multi-metric path: it is reported as unsupported with reason
ask_separately, while the other runs still execute.

E264 (#3258 type): a frame key of the chosen tool's own entity does not
deactivate the rule above when every other-entity key is absorbed by the
chosen tool (a computed metric one of whose dependencies the chosen tool
lists, e.g. variance_qty via plan_qty); and when the chosen tool's
own-entity key runs, an absorbed unlisted key is dropped instead of
reported ask_separately.

Chosen tool (1B.5): when the caller passes chosen_tool, the name of the
tool the language model already chose for this turn, that tool declares
a metrics list in tools.yaml, and no key's ontology entity equals the
chosen tool's entity, the frame is about the chosen tool alone (its
keys were tagged from another entity's schema): a key its metrics list
contains runs on the chosen tool itself, and a key it does not contain
is not rerouted to another tool's entity - it is reported as
unsupported with reason ask_separately. When some key's ontology
entity does equal the chosen tool's entity the frame spans several
objects by design and the entity routing above stands unchanged. A
chosen tool that declares no metrics list is chosen by other criteria
and is skipped by this metric alignment, exactly as before, and
chosen_tool=None keeps the previous behaviour unchanged.

Configuration errors: a missing or non-dict khung, a missing or
non-dict metrics section, or a missing or non-integer
max_metrics_per_question raises ValueError naming the offending
key. There is no silent default.
"""

from typing import Any, Dict, List, Optional

from .decision_engine import _is_computed, formula_dependencies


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


def _tool_for_metric(tools: Any, key: str, entity: Any) -> Optional[str]:
    """Return the name of the tool serving a metric key, else None.

    Candidates are the tools whose tools.yaml metrics list contains the
    key, in tools.yaml order. Among them, prefer the tool whose entity
    equals the key's ontology entity; when no candidate has that entity,
    use the first candidate. A key with no candidate has no tool."""
    if not isinstance(tools, list) or not isinstance(key, str) or not key.strip():
        return None
    key = key.strip()
    wanted = entity.strip() if isinstance(entity, str) else ""
    first: Optional[str] = None
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        metrics = tool.get("metrics")
        if not isinstance(metrics, list):
            continue
        if key not in [str(m).strip() for m in metrics if isinstance(m, str)]:
            continue
        tool_name = tool.get("name")
        if not (isinstance(tool_name, str) and tool_name.strip()):
            continue
        tool_name = tool_name.strip()
        if first is None:
            first = tool_name
        tool_entity = tool.get("entity")
        if wanted and isinstance(tool_entity, str) and tool_entity.strip() == wanted:
            return tool_name
    return first


def _tool_for_entity(tools: Any, entity: str) -> Optional[str]:
    """Backward-compatible wrapper: first tool serving the entity, else None."""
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


def _absorbed(key: str, metrics: Dict[str, Any], chosen_metrics: set) -> bool:
    """True when the key is a computed metric (ontology formula) one of whose
    dependencies the chosen tool itself lists: the key was tagged from a
    schema that overlaps the chosen tool, not asked as a separate object."""
    definition = metrics.get(key)
    if not isinstance(definition, dict):
        return False
    # The ontology metric-definition keys live in decision_engine
    # (_is_computed / formula_dependencies, the shared readers): this
    # module must not name them, per the 3.5 ratchet.
    if not _is_computed(definition):
        return False
    return any(d in chosen_metrics for d in formula_dependencies(definition))


def plan_metrics(frame: Any, ontology: Any, tools: Any, prior_frame: Any = None, runnable_entities: Any = None, chosen_tool: Any = None) -> Dict[str, Any]:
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
    chosen_name: Optional[str] = None
    chosen_metrics: set = set()
    chosen_entity = ""
    if isinstance(chosen_tool, str) and chosen_tool.strip() and isinstance(tools, list):
        wanted_name = chosen_tool.strip()
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            if str(tool.get("name") or "").strip() != wanted_name:
                continue
            declared = tool.get("metrics")
            if isinstance(declared, list):
                chosen_name = wanted_name
                chosen_metrics = {str(m).strip() for m in declared if isinstance(m, str) and str(m).strip()}
                raw_entity = tool.get("entity")
                chosen_entity = raw_entity.strip() if isinstance(raw_entity, str) else ""
            break
    if chosen_name is not None and chosen_entity:
        frame_entities = set()
        for key in keys:
            definition = metrics.get(key)
            entity = definition.get("entity") if isinstance(definition, dict) else None
            if isinstance(entity, str) and entity.strip():
                frame_entities.add(entity.strip())
        if chosen_entity in frame_entities:
            # GS E264 (#3258 type): the chosen tool's own-entity key (e.g.
            # unreceived_docs on nhap_kho) does not by itself make the frame
            # multi-object. The frame spans several objects only when some
            # other key belongs to another entity AND is not absorbed by the
            # chosen tool (see _absorbed below): E07/E08/E11 keep the old
            # deactivation, the #3258 frame does not.
            shared = False
            for key in keys:
                definition = metrics.get(key)
                entity = definition.get("entity") if isinstance(definition, dict) else None
                if isinstance(entity, str) and entity.strip() == chosen_entity:
                    continue
                if not _absorbed(key, metrics, chosen_metrics):
                    shared = True
            if shared:
                chosen_name = None
                chosen_metrics = set()
    # GS E264 (#3258 type): when the chosen tool's own-entity metric runs on
    # it, an unlisted key absorbed by the chosen tool (a computed metric one
    # of whose dependencies the chosen tool lists - variance_qty depends on
    # plan_qty, which nhap_kho lists) is a mistagged companion of the same
    # question, not a separate question: it is dropped, not ask_separately.
    chosen_exclusive_runs = False
    if chosen_name is not None and chosen_entity:
        for key in keys:
            if key not in chosen_metrics:
                continue
            definition = metrics.get(key)
            entity = definition.get("entity") if isinstance(definition, dict) else None
            if isinstance(entity, str) and entity.strip() == chosen_entity:
                chosen_exclusive_runs = True
    runs: List[Dict[str, Any]] = []
    unsupported: List[Dict[str, Any]] = []
    for key in keys:
        definition = metrics.get(key)
        entity = definition.get("entity") if isinstance(definition, dict) else None
        if isinstance(entity, str):
            entity = entity.strip()
        if chosen_name is not None and key not in chosen_metrics:
            if chosen_exclusive_runs and _absorbed(key, metrics, chosen_metrics):
                continue
            unsupported.append({"name": key, "reason": "ask_separately"})
            continue
        tool_name = chosen_name if chosen_name is not None else _tool_for_metric(tools, key, entity)
        if tool_name is not None and runnable_entities is not None:
            runnable = {str(x).strip() for x in runnable_entities if isinstance(x, str) and str(x).strip()} if isinstance(runnable_entities, (list, tuple, set, frozenset)) else set()
            tool_entity = None
            for tool in tools if isinstance(tools, list) else []:
                if isinstance(tool, dict) and str(tool.get("name") or "").strip() == tool_name:
                    tool_entity = tool.get("entity")
                    break
            if not (isinstance(tool_entity, str) and tool_entity.strip() in runnable):
                unsupported.append({"name": key, "reason": "ask_separately"})
                continue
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
