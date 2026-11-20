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
number of counted runs exceeds
ontology.khung.max_metrics_per_question (GS E282 L1: a computed metric
whose every base dependency runs in this plan on the same tool, with
the same period and the same filters, is not counted; otherwise it
counts like any other key); mixed_periods when any
chua_hieu item has kind ky; no_period when neither the frame nor
the prior frame carries a usable period. A period is usable when
thoi_gian is a dict whose kieu is present and is not khong_co.
A no-period plan is exempt from no_period only when this turn's
frame explicitly says it has no period (thoi_gian is a dict whose
kieu is khong_co) AND every metric it runs is exempt: either the
metric itself is period-optional (ontology
metrics.<name>.period_optional) or every entity it runs on is
period-optional (ontology entities.<name>.period_optional). Its
runs proceed with no period in args and the handler defaults the
period. A missing,
None, non-dict, khong_ro or otherwise unreadable thoi_gian is not
an explicit no-period statement, so it is never exempt: the period
may have been dropped upstream, and asking is the safe answer.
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
lists, e.g. variance_qty via plan_qty); and when a key runs on the chosen
tool (GS E282 L2: a listed key counts, even with another ontology entity),
an absorbed unlisted key is dropped instead of reported ask_separately.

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

The cap itself is read by the single shared reader
frame_metric_limit: plan_metrics enforces the value it returns and
the app startup check validates the same value through it, so the
two can never drift apart, and no other constant stands in for the
cap anywhere.
"""

from typing import Any, Dict, List, Optional

from .decision_engine import _is_computed, formula_dependencies


# The one literal for the explicit no-period kind (GS E439 / SUA-V2):
# _usable_period and _frame_says_no_period both read it from here,
# so no second copy of the string exists anywhere in this module.
_NO_PERIOD_KIND = "khong_co"


def _period_kind(frame: Any) -> Optional[str]:
    """The stripped thoi_gian kieu of a frame, or None when it is absent."""
    if not isinstance(frame, dict):
        return None
    period = frame.get("thoi_gian")
    if not isinstance(period, dict):
        return None
    kind = period.get("kieu")
    if not isinstance(kind, str):
        return None
    return kind.strip() or None


def _frame_says_no_period(frame: Any) -> bool:
    """True only when this turn's frame explicitly says it has no period."""
    return _period_kind(frame) == _NO_PERIOD_KIND


def _usable_period(frame: Any) -> Optional[Dict[str, Any]]:
    """Return the frame period dict when it is usable, else None."""
    if not isinstance(frame, dict):
        return None
    period = frame.get("thoi_gian")
    if not isinstance(period, dict):
        return None
    kind = _period_kind(frame)
    if kind is None or kind == _NO_PERIOD_KIND:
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


def _computed_exempt(key: str, metrics: Dict[str, Any], run_by_key: Dict[str, Any], mixed_periods: bool) -> bool:
    """GS E282 L1: True when a computed metric does not count toward the limit.

    Every base metric it needs (its formula dependencies, expanded through
    computed intermediates) must run in this plan on the same tool, with
    the same run args (same period and same filters: args carry thoi_gian
    and any filter entries). A mixed-period frame fails the same-period
    condition, and a plan with no usable period cannot show the base
    metrics running in the same period, so both fail.
    """
    if mixed_periods:
        return False
    definition = metrics.get(key)
    if not isinstance(definition, dict) or not _is_computed(definition):
        return False
    own = run_by_key.get(key)
    if not isinstance(own, dict) or not own.get("args"):
        return False
    base_deps: List[str] = []
    seen: set = set()
    pending = list(formula_dependencies(definition))
    while pending:
        dep = pending.pop()
        if dep in seen:
            continue
        seen.add(dep)
        dep_def = metrics.get(dep)
        if isinstance(dep_def, dict) and _is_computed(dep_def):
            pending.extend(formula_dependencies(dep_def))
        else:
            base_deps.append(dep)
    if not base_deps:
        return False
    for dep in base_deps:
        dep_run = run_by_key.get(dep)
        if not isinstance(dep_run, dict):
            return False
        if dep_run.get("tool") != own.get("tool"):
            return False
        if dep_run.get("args") != own.get("args"):
            return False
    return True


def frame_metric_limit(ontology: Any) -> int:
    """The per-question metric cap from ontology.khung.max_metrics_per_question.

    The single reader of the cap: plan_metrics enforces the returned
    value and the app startup check validates it, so both always see
    the same number. Raises ValueError naming the offending key when
    khung is missing or not a dict, or when the value is missing, a
    bool, not an int, or not positive. There is no silent default."""
    bad = frame_metric_limit_problem(ontology)
    if bad is not None:
        raise ValueError(bad)
    return ontology["khung"]["max_metrics_per_question"]


def frame_metric_limit_problem(ontology: Any) -> Optional[str]:
    """The key frame_metric_limit would reject ("khung" or
    "max_metrics_per_question"), or None when the cap is valid.

    Lets the app startup check validate the cap with the same rule
    without wrapping the reader in try/except (BAI 54 ratchet R4)."""
    if not isinstance(ontology, dict):
        return "khung"
    khung = ontology.get("khung")
    if not isinstance(khung, dict):
        return "khung"
    limit = khung.get("max_metrics_per_question")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        return "max_metrics_per_question"
    return None


def period_optional_entities(ontology: Any) -> set:
    """Entities whose questions need no period (ontology entities.<name>.period_optional).

    The single reader of the flag: plan_metrics exempts a no-period plan only
    when every entity it would run on is in this set, and app.py builds its
    _PERIOD_OPTIONAL_ENTITIES from the same flag, so the two can never drift
    apart. Only a literal `true` counts; a missing or non-bool value means the
    entity still needs a period. A missing or non-dict document yields an empty
    set (the old behaviour: ask the period)."""
    if not isinstance(ontology, dict):
        return set()
    entities = ontology.get("entities")
    if not isinstance(entities, dict):
        return set()
    return {str(name).strip() for name, definition in entities.items()
            if isinstance(definition, dict) and definition.get("period_optional") is True and str(name).strip()}


def load_period_optional_entities() -> set:
    """The period-optional entity set from the live ontology document.

    Read through the domain registry (the same pattern as
    prompt_build._real_ontology_doc and node_filters._ontology_khung): the
    registry already parsed ontology.yaml, so no path or file literal is
    needed here. A registry failure yields an empty set (the old behaviour:
    ask the period); the startup config check still fails fast on a broken
    ontology file."""
    try:
        from .domain_registry import get_registry

        doc = get_registry()._doc or {}
    except Exception:  # noqa: BLE001 - import-time load; see docstring
        return set()
    return period_optional_entities(doc)


def period_optional_metrics(ontology: Any) -> set:
    """Metrics whose questions need no period (ontology metrics.<name>.period_optional).

    The metric-level counterpart of period_optional_entities: a status
    metric (e.g. unreceived_docs, the count of planned documents not yet
    received even once) is a current state, so its tool keeps its period
    while the metric alone never asks for one. Only a literal `true`
    counts; a missing or non-bool value means the metric still needs a
    period. A missing or non-dict document yields an empty set (the old
    behaviour: ask the period).
    """
    if not isinstance(ontology, dict):
        return set()
    metrics = ontology.get("metrics")
    if not isinstance(metrics, dict):
        return set()
    return {str(name).strip() for name, definition in metrics.items()
            if isinstance(definition, dict) and definition.get("period_optional") is True and str(name).strip()}


def load_period_optional_metrics() -> set:
    """The period-optional metric set from the live ontology document.

    Read through the domain registry, exactly like
    load_period_optional_entities: the registry already parsed
    ontology.yaml, so no path or file literal is needed here. A registry
    failure yields an empty set (the old behaviour: ask the period).
    """
    try:
        from .domain_registry import get_registry

        doc = get_registry()._doc or {}
    except Exception:  # noqa: BLE001 - import-time load; see docstring
        return set()
    return period_optional_metrics(doc)


def _tool_entity(tools: Any, tool_name: Any) -> Optional[str]:
    """Entity of a tool by name, else None."""
    if not isinstance(tools, list) or not isinstance(tool_name, str) or not tool_name.strip():
        return None
    tool_name = tool_name.strip()
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        if str(tool.get("name") or "").strip() != tool_name:
            continue
        entity = tool.get("entity")
        return entity.strip() if isinstance(entity, str) and entity.strip() else None
    return None


def _entity_for_key(key: str, metrics: Dict[str, Any], tools: Any, chosen_tool: Any, chosen_entity: Any) -> Optional[str]:
    """Entity a metric key belongs to: its ontology metric entity first; else the
    entity of the tool serving it; else the chosen tool's entity when the key IS
    the chosen tool (a tool without ontology metrics, e.g. ton_kho). None when
    the key cannot be placed on any entity: the plan must still ask the period."""
    definition = metrics.get(key) if isinstance(metrics, dict) else None
    if isinstance(definition, dict):
        entity = definition.get("entity")
        if isinstance(entity, str) and entity.strip():
            return entity.strip()
    tool_name = _tool_for_metric(tools, key, None)
    if tool_name is not None:
        entity = _tool_entity(tools, tool_name)
        if entity is not None:
            return entity
    if isinstance(chosen_tool, str) and key == chosen_tool.strip() and isinstance(chosen_entity, str) and chosen_entity.strip():
        return chosen_entity.strip()
    return None


def _all_period_optional(keys: Any, metrics: Dict[str, Any], tools: Any, runs: Any, chosen_tool: Any, optional: Any) -> bool:
    """True when the plan runs on at least one metric and every metric it
    runs is exempt: either the metric itself is period-optional
    (ontology metrics.<name>.period_optional) or its entity is
    period-optional. Runs contribute their tool's entity unless their
    metric is period-optional; keys contribute their entity unless the
    metric is period-optional; a plan with no keys and no runs (tier 1
    dropped every metric key, e.g. ton_kho) falls back to the chosen
    tool's entity. An unplaceable key or run, or no entity at all, means
    False: the period is still asked."""
    chosen_entity = _tool_entity(tools, chosen_tool)
    found = set()
    seen = False
    for run in runs or []:
        if isinstance(run, dict):
            definition = metrics.get(run.get("metric")) if isinstance(metrics, dict) else None
            if isinstance(definition, dict) and definition.get("period_optional") is True:
                seen = True
                continue
        entity = _tool_entity(tools, run.get("tool")) if isinstance(run, dict) else None
        if entity is None:
            return False
        found.add(entity)
        seen = True
    for key in keys or []:
        definition = metrics.get(key) if isinstance(metrics, dict) else None
        if isinstance(definition, dict) and definition.get("period_optional") is True:
            seen = True
            continue
        entity = _entity_for_key(key, metrics, tools, chosen_tool, chosen_entity)
        if entity is None:
            return False
        found.add(entity)
        seen = True
    if not seen:
        if chosen_entity is not None:
            found.add(chosen_entity)
        return bool(found) and found <= set(optional or set())
    return not found or found <= set(optional or set())


def plan_metrics(frame: Any, ontology: Any, tools: Any, prior_frame: Any = None, runnable_entities: Any = None, chosen_tool: Any = None) -> Dict[str, Any]:
    """Plan one tool run per distinct metric key that has a tool."""
    if not isinstance(ontology, dict):
        raise ValueError("metrics")
    limit = frame_metric_limit(ontology)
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
    # GS E282 L2 extends GS E264 (#3258 type): when a metric runs on the
    # chosen tool, an unlisted key absorbed by the chosen tool (a computed metric one
    # of whose dependencies the chosen tool lists - variance_qty depends on
    # plan_qty, which nhap_kho lists) is a mistagged companion of the same
    # question, not a separate question: it is dropped, not ask_separately.
    # GS E282 L2 (extends E264): a listed key counts as running on the
    # chosen tool when it actually runs there in this plan: the chosen
    # tool is active and runnable, so a listed key's planned tool is the
    # chosen tool itself. Its ontology entity no longer has to equal the
    # chosen tool's entity (e.g. plan_qty, entity production, listed by
    # and running on nhap_kho).
    chosen_exclusive_runs = False
    if chosen_name is not None and chosen_entity:
        chosen_runnable = True
        if runnable_entities is not None:
            runnable = {str(x).strip() for x in runnable_entities if isinstance(x, str) and str(x).strip()} if isinstance(runnable_entities, (list, tuple, set, frozenset)) else set()
            chosen_runnable = chosen_entity in runnable
        if chosen_runnable:
            for key in keys:
                if key in chosen_metrics:
                    chosen_exclusive_runs = True
                    break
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
    period = _usable_period(frame_dict)
    if period is None:
        period = _usable_period(prior_frame)
    if period is not None:
        for run in runs:
            run["args"] = {"thoi_gian": dict(period)}
    # GS E282 L1: counted runs exclude computed metrics exempt under
    # _computed_exempt; the limit itself is unchanged.
    run_by_key = {run.get("metric"): run for run in runs}
    counted = sum(1 for run in runs if not _computed_exempt(run.get("metric"), metrics, run_by_key, mixed))
    if counted > limit:
        return {"runs": [], "unsupported": [], "clarify": "too_many_metrics"}
    if mixed:
        return {"runs": [], "unsupported": [], "clarify": "mixed_periods"}
    # GS E439 / SUA-V2: a plan whose every metric is exempt - the metric
    # itself period-optional (ontology metrics.<name>.period_optional) or
    # every entity period-optional (ontology
    # entities.<name>.period_optional) - needs no period ONLY when this
    # turn's frame explicitly says it has no period (kieu khong_co):
    # its runs proceed with no period in args and the handler defaults the
    # period (current stock for inventory). A period lost upstream leaves
    # thoi_gian None / missing, which must still ask: a dropped period is
    # not a statement that there is no period. Any other metric or entity,
    # or no entity at all, still asks.
    if period is None and not (_frame_says_no_period(frame_dict) and _all_period_optional(keys, metrics, tools, runs, chosen_tool, period_optional_entities(ontology))):
        return {"runs": [], "unsupported": [], "clarify": "no_period"}
    for name in unknown:
        unsupported.append({"name": name, "reason": "not_recognized"})
    return {"runs": runs, "unsupported": unsupported, "clarify": None}
