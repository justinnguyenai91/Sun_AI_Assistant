# -*- coding: utf-8 -*-
"""B105 - the single answer builder for a plan with NO data route.

The mismatch kind is decided ONLY by QueryBuilder.diagnose and carried with the
error (MesChuaCoApi.mismatch); this module only reads that list to pick a
sentence, never re-derives a reason from text, from an empty group_by, or from a
metric name. That is what kept the old answer wrong: it blamed the dimensions
(line + month) when the real mismatch was the metric (takt_time).

  - "dimension" -> unsupported for this entity by the requested dimensions
  - "metric"    -> the requested figure is unsupported for this entity
  - "action"    -> this request is unsupported for this entity
  - anything else (empty / unknown) -> None: the caller must use the generic
    sentence, and must not claim anything about a dimension or a metric.

Every user-visible word comes from the shared source (ontology.yaml: the
`labels` labels and the `khung.cau_chung` sentences, loaded through
yaml_chat.nap_chat). A missing label falls back to the shared generic phrase,
never to a technical key. No numbers are produced here: the only numbers that
can appear are the ones inside a label, and labels contain none.
No LLM / MES / DB calls."""
import logging
import os
from typing import Dict, List, Optional, Tuple

from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)

_LOCALES = ("vi", "en", "ko")
MISMATCH_KINDS = ("action", "metric", "dimension")
# Suggestion examples when the metric itself is unclear: only entities that
# actually have templates and labels.
_SUGGESTED_ENTITIES = ("production", "defect", "oee", "loss_time")

_doc = None


def _ontology() -> Dict:
    global _doc
    if _doc is None:
        try:
            path = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
            with open(path, encoding="utf-8") as handle:
                doc = nap_chat(handle)
            _doc = doc if isinstance(doc, dict) else {}
        except Exception:
            logger.exception("[UnsupportedReason] cannot load ontology")
            _doc = {}
    return _doc


def _generic_sentence(key: str) -> Dict[str, str]:
    entry = (((_ontology().get("khung") or {}).get("cau_chung") or {}).get(key)) or {}
    return entry if isinstance(entry, dict) else {}


def _label_table(group: str) -> Dict[str, dict]:
    labels = _ontology().get("labels") or {}
    table = labels.get(group) if isinstance(labels, dict) else None
    return table if isinstance(table, dict) else {}


def label(group: str, key, i: int) -> Optional[str]:
    """Locale-i label of a key in ontology.labels.<group>; missing -> None."""
    value = _label_table(group).get(str(key)) if key else None
    text = value.get(_LOCALES[i]) if isinstance(value, dict) else None
    return str(text) if text and str(text).strip() else None


def _locale_index(locale) -> int:
    from app.ai import khung_tra_loi as _ktl
    return _ktl.ngon_ngu(locale)


def _fields(obj):
    # BAI 54: no dynamic attribute access. A dict is read by key; an error
    # object is read only through its fixed attributes (entity, mismatch,
    # dimensions). Only a dict can carry "reason" (the missing_metric case).
    if isinstance(obj, dict):
        return obj.get("reason"), obj.get("entity"), obj.get("mismatch"), obj.get("dimensions")
    return None, obj.entity, obj.mismatch, obj.dimensions


def _group_by_values(value) -> Optional[Tuple[str, ...]]:
    if isinstance(value, list):
        parts = tuple(str(v).strip() for v in value if str(v).strip())
        return parts or None
    if isinstance(value, str) and value.strip():
        return tuple(p.strip() for p in value.split(",") if p.strip()) or None
    return None

def _all_templates() -> List[dict]:
    from app.planner.query_builder import QueryBuilder

    QueryBuilder()  # load templates.yaml once
    return [t for t in QueryBuilder._mau() if isinstance(t, dict)]


def supported_group_bys(entity: str) -> List[Tuple[str, ...]]:
    """Group-by sets (in templates.yaml order, deduplicated) that have a template
    for this entity."""
    out: List[Tuple[str, ...]] = []
    for template in _all_templates():
        if str(template.get("entity") or "") != str(entity):
            continue
        group = _group_by_values(template.get("group_by"))
        if group and group not in out:
            out.append(group)
    return out


def _dimension_text(group, i: int, generic: str) -> str:
    """"line + month"; a dimension without a label uses the generic phrase."""
    return " + ".join(label("dimension", c, i) or generic for c in group)


def answer_text(obj, locale) -> Optional[str]:
    """One fixed sentence in the request locale for a no-route plan, or None when
    the reason is unknown (caller uses the generic sentence). Never a number,
    never a technical key."""
    i = _locale_index(locale)
    lang = _LOCALES[i]
    reason, entity, mismatch, dimensions = _fields(obj)
    if reason == "missing_metric":
        entities = {str(t.get("entity")) for t in _all_templates()}
        examples = ", ".join(x for x in (label("metric", k, i) for k in _SUGGESTED_ENTITIES if k in entities) if x)
        template_text = _generic_sentence("unsupported_missing_metric").get(lang)
        if not template_text:
            return None
        return template_text % {"examples": examples}
    kinds = [k for k in (mismatch or []) if k in MISMATCH_KINDS]
    if not kinds:
        return None
    name = label("metric", entity, i) or _generic_sentence("unsupported_metric_generic").get(lang) or ""
    if not name:
        return None
    dimensions = dimensions or []
    if isinstance(dimensions, str):
        dimensions = [c.strip() for c in dimensions.split(",") if c.strip()]
    generic_dimension = _generic_sentence("unsupported_dimension_generic").get(lang) or ""
    if "dimension" in kinds and dimensions:
        key = "unsupported_dimension"
        args = {"name": name, "dimensions": _dimension_text(dimensions, i, generic_dimension)}
    elif "metric" in kinds:
        key = "unsupported_metric"
        args = {"name": name}
    else:
        key = "unsupported_action"
        args = {"name": name}
    template_text = _generic_sentence(key).get(lang)
    if not template_text:
        return None
    sentence = template_text % args
    available = [x for x in (_dimension_text(g, i, generic_dimension) for g in supported_group_bys(str(entity or ""))) if x]
    if available:
        available_template = _generic_sentence("unsupported_available").get(lang)
        if available_template:
            sentence += available_template % {"name": name, "capitalized_name": name[:1].upper() + name[1:], "available": ", ".join(available)}
    return sentence
