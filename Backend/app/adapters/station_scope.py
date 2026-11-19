"""Station / machine scope for loi and dung_may (E46, E47, E50, M2 V2), and line scope for san_luong (E683, M1).

The shared KG resolver (app.planner.kg_station_resolver) is the only place
that maps a typed station / machine name to KG nodes. This module is the
thin adapter-side bridge for the two tools whose station is optional:

- find the signal in the plan (an equipment value the planner already
extracted into the ticket fields, or a station / machine frame object
in khung.doi_tuong the LLM filled); E312: the raw question text is
never read here, so the same ticket always resolves the same way.
- resolve it against the factory KG index;
- return a scope (station / equipment / process codes to filter rows by),
a clarify outcome (near name / several matches / not in the catalogue),
or None (no station was named: the caller leaves whole-factory rows
alone).

A warehouse failure never breaks the question: it fails open to None.
No per-station rule lives here; the KG data decides.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any, Dict, Optional, Tuple

from app.adapters import data_notes, dw_reader
from app.ai import khung_tra_loi as ktl
from app.planner import kg_station_resolver as kg

# No marker word list, no stop-word list and no name regex live here.
# Reading a station / machine name out of question text belongs to the
# shared resolver (kg_station_resolver.extract_typed_name), whose marker
# words come from the ontology and whose name boundary is decided by the
# KG itself. This module only ever reads the plan.

_ONTOLOGY_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "ontology.yaml")

# Frame kinds that name a station or a machine, read from the ontology
# (khung.doi_tuong_loai) and cached after the first load. A kind counts
# when the ontology maps it to a station node (work_station) or a
# machine node (equipment_id / equipment); every other kind (line,
# model, process, ...) is not a station signal here. When the ontology
# cannot be read, the two kinds it maps that way today are the fallback,
# so a missing config file never turns a station question into None.
_STATION_FRAME_KINDS: Optional[frozenset] = None
_FALLBACK_STATION_FRAME_KINDS = frozenset({"tram", "may"})
_LITERAL_STATION_KINDS = frozenset({"work_station", "equipment_id"})


def _station_frame_kinds() -> frozenset:
    global _STATION_FRAME_KINDS
    if _STATION_FRAME_KINDS is not None:
        return _STATION_FRAME_KINDS
    kinds = set(_FALLBACK_STATION_FRAME_KINDS) | set(_LITERAL_STATION_KINDS)
    try:
        from app.yaml_chat import nap_chat
        with open(_ONTOLOGY_PATH, encoding="utf-8") as handle:
            doc = nap_chat(handle) or {}
        khung = doc.get("khung") if isinstance(doc, dict) else None
        mapping = khung.get("doi_tuong_loai") if isinstance(khung, dict) else None
        if isinstance(mapping, dict):
            kinds = set(_LITERAL_STATION_KINDS)
            for kind, value in mapping.items():
                target = value[0] if isinstance(value, (list, tuple)) and value else value
                if isinstance(kind, str) and kind and isinstance(target, str):
                    canon = "equipment_id" if target.strip() == "equipment" else target.strip()
                    if canon in ("work_station", "equipment_id"):
                        kinds.add(kind.strip())
    except Exception:
        kinds = set(_FALLBACK_STATION_FRAME_KINDS) | set(_LITERAL_STATION_KINDS)
    _STATION_FRAME_KINDS = frozenset(kinds)
    return _STATION_FRAME_KINDS


# Frame kinds that name a line, read from the ontology the same way as
# _station_frame_kinds above: a kind counts when the ontology maps it to
# a line node; every other kind is not a line signal here. When the
# ontology cannot be read, the kind it maps that way today is the
# fallback, so a missing config file never turns a line question into None.
_LINE_FRAME_KINDS: Optional[frozenset] = None
_FALLBACK_LINE_FRAME_KINDS = frozenset({"line"})
_LITERAL_LINE_KINDS = frozenset({"line"})


def _line_frame_kinds() -> frozenset:
    global _LINE_FRAME_KINDS
    if _LINE_FRAME_KINDS is not None:
        return _LINE_FRAME_KINDS
    kinds = set(_FALLBACK_LINE_FRAME_KINDS) | set(_LITERAL_LINE_KINDS)
    try:
        from app.yaml_chat import nap_chat
        with open(_ONTOLOGY_PATH, encoding="utf-8") as handle:
            doc = nap_chat(handle) or {}
        khung = doc.get("khung") if isinstance(doc, dict) else None
        mapping = khung.get("doi_tuong_loai") if isinstance(khung, dict) else None
        if isinstance(mapping, dict):
            kinds = set(_LITERAL_LINE_KINDS)
            for kind, value in mapping.items():
                target = value[0] if isinstance(value, (list, tuple)) and value else value
                if isinstance(kind, str) and kind and isinstance(target, str):
                    if target.strip() == "line":
                        kinds.add(kind.strip())
    except Exception:
        kinds = set(_FALLBACK_LINE_FRAME_KINDS) | set(_LITERAL_LINE_KINDS)
    _LINE_FRAME_KINDS = frozenset(kinds)
    return _LINE_FRAME_KINDS



def _frame_station_query(plan: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    """(typed value, explicit) from khung.doi_tuong, or None.

    The frame is the ticket the LLM filled (ticket_adapter._build_frame
    copies ticket doi_tuong into plan khung verbatim): each item carries
    ``loai`` (the frame kind) and ``nguyen_van`` (the name the LLM
    wrote). Only an item whose kind names a station or a machine under
    the ontology counts; other kinds are skipped in order, so a line or
    a model named beside a station never scopes the question to that
    station. A non-dict frame, a non-list doi_tuong and a non-dict item
    are treated as no signal instead of raising.
    """
    khung = plan.get("khung")
    if not isinstance(khung, dict):
        return None
    items = khung.get("doi_tuong")
    if not isinstance(items, (list, tuple)):
        return None
    kinds = _station_frame_kinds()
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("loai") or "").strip() not in kinds:
            continue
        value = item.get("nguyen_van")
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    return None


def _frame_line_query(plan: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    """(typed value, explicit) from khung.doi_tuong, or None.

    Same shape as _frame_station_query, but only an item whose kind
    names a line under the ontology counts; a station or a machine named
    beside a line never scopes the question to that line.
    """
    khung = plan.get("khung")
    if not isinstance(khung, dict):
        return None
    items = khung.get("doi_tuong")
    if not isinstance(items, (list, tuple)):
        return None
    kinds = _line_frame_kinds()
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("loai") or "").strip() not in kinds:
            continue
        value = item.get("nguyen_van")
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    return None



def _lang(locale: Any) -> str:
    # BAI 56 H1: the language is decided in ONE place (ktl.ngon_ngu).
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]


def station_query(plan: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    """(typed value, explicit) from the plan, or None.

    Only the plan speaks here: first the equipment / equipmentCode
    filter and the equipment / node_code arguments, which the planner /
    LLM set, then the frame object (khung.doi_tuong) the LLM filled
    with a station / machine kind (tram / may under the ontology).
    The typed value is resolved against the KG by the shared resolver
    (kg_station_resolver.resolve); no station name is ever read out of
    the question text (E312). A non-dict ``filters`` / ``args`` (the
    B57 case, where ``filters`` may be a list or a string) is treated
    as no station signal instead of raising.
    """
    filters = plan.get("filters")
    if not isinstance(filters, dict):
        filters = {}
    for key in ("equipment", "equipmentCode"):
        value = filters.get(key)
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    args = plan.get("args")
    if not isinstance(args, dict):
        args = {}
    for key in ("equipment", "node_code"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    return _frame_station_query(plan)

async def resolve_scope(factory: str, query: str, explicit: bool, line_code: Any = None,
                        index_loader: Any = None, locale: Any = "vi", index: Any = None) -> Optional[Dict[str, Any]]:
    """Resolve one typed name against one factory KG index.

    None = no scope (leave rows unfiltered). A scope dict carries the
    resolver nodes plus station / equipment / process codes. A clarify
    dict carries the reason and the sentence (in ``locale``) to show.
    A warehouse failure fails open to None; other errors propagate.
    """
    if index is None:
        loader = index_loader or dw_reader.kg_index
        try:
            loaded = loader(factory)
            index = await loaded if asyncio.iscoroutine(loaded) else loaded
        except dw_reader.DwUnavailable:
            return None
    lang = _lang(locale)
    res = kg.resolve(index, query, line_code=line_code)
    if res["status"] in ("single", "grouped"):
        return {"kind": "scope", "status": res["status"], "nodes": res["nodes"],
                "station_codes": kg.station_codes(index, res["nodes"]),
                "equipment_codes": kg.equipment_codes(index, res["nodes"]),
                "process_codes": kg.process_codes(index, res["nodes"]),
                "typed": query}
    if res["status"] == "ambiguous":
        options = [kg.describe(n) for n in res["nodes"][:5]]
        return {"kind": "clarify", "reason": "ambiguous", "typed": query, "options": options,
                "text": ktl.cau("kg_ask_choose", lang, typed=query, options=", ".join(options))}
    if res["status"] == "suggest":
        suggestions = [kg.describe(n) for n in res["suggestions"]]
        return {"kind": "clarify", "reason": "suggest", "typed": query, "suggestions": suggestions,
                "text": ktl.cau("kg_station_suggest", lang, typed=query, suggestion=", ".join(suggestions))}
    if explicit:
        return {"kind": "clarify", "reason": "not_found", "typed": query,
                "text": ktl.cau("kg_not_in_catalog", lang)}
    return None


async def resolve_for_plan(plan: Dict[str, Any], index_loader: Any = None) -> Optional[Dict[str, Any]]:
    """Resolve the station signal of one adapter plan, or None.

    E312: only the ticket fields speak here (station_query: filters
    equipment / equipmentCode, args equipment / node_code, from
    tools.yaml common_args and the ontology station mapping, then the
    frame object khung.doi_tuong whose kind the ontology maps to a
    station / machine). When the
    ticket names no station, the result is None: the raw question text
    is never read and the KG index is never loaded, so the same ticket
    always resolves the same way whatever the raw text says. A
    non-dict ``filters`` (B57) is treated as empty, never read with
    ``.get``. A warehouse failure fails open to None; other errors
    propagate. T6 (no index load for a station-less question) now holds
    for every ticket without a station field.
    """
    filters = plan.get("filters")
    if not isinstance(filters, dict):
        filters = {}
    factory = str(filters.get("factoryCode") or plan.get("factoryCode") or "").strip()
    if not factory:
        return None
    locale = plan.get("locale") or "vi"
    line_code = str(filters.get("lineCode") or "").strip() or None
    found = station_query(plan)
    if found is None:
        text = str(plan.get("raw_query") or plan.get("text") or "")
        if not text.strip():
            return None
        # T6: no type marker, no index load. The marker scan needs no
        # index, and without a marker (or with the marker last, so no
        # name can follow) extract_typed_name cannot return a name.
        if not kg.has_type_marker(text):
            return None
        loader = index_loader or dw_reader.kg_index
        try:
            loaded = loader(factory)
            index = await loaded if asyncio.iscoroutine(loaded) else loaded
        except dw_reader.DwUnavailable:
            return None
        found = kg.extract_typed_name(text, index)
        if found is None:
            return None
        query, explicit = found
        return await resolve_scope(factory, query, explicit, line_code=line_code,
                                   locale=locale, index=index)
    query, explicit = found
    return await resolve_scope(factory, query, explicit, line_code=line_code,
                               index_loader=index_loader, locale=locale)


def line_query(plan: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    """(typed value, explicit) of the named line of a plan, or None.

    Only the plan speaks here: first the line / lineCode filter and the
    line / lineCode arguments, which the planner / LLM set, then the
    frame object (khung.doi_tuong) the LLM filled with a line kind. The
    typed value is resolved against the KG by the shared resolver
    (kg_station_resolver.resolve); no line name is ever read out of the
    question text. A non-dict ``filters`` / ``args`` is treated as no
    line signal instead of raising.
    """
    filters = plan.get("filters")
    if not isinstance(filters, dict):
        filters = {}
    for key in ("lineCode", "line"):
        value = filters.get(key)
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    args = plan.get("args")
    if not isinstance(args, dict):
        args = {}
    for key in ("line", "lineCode"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    return _frame_line_query(plan)


async def resolve_line_for_plan(plan: Dict[str, Any], index_loader: Any = None) -> Optional[Dict[str, Any]]:
    """Resolve the line signal of one adapter plan, or None.

    Same outcome shapes as resolve_for_plan (a scope dict, a clarify
    dict, or None): single / grouped -> scope; ambiguous / suggest /
    not_found -> clarify; no line named -> None. A warehouse failure
    fails open to None; other errors propagate. Unlike
    resolve_for_plan there is no raw-text fallback: a line is only ever
    named by the ticket fields, never read out of the question text.
    """
    filters = plan.get("filters")
    if not isinstance(filters, dict):
        filters = {}
    factory = str(filters.get("factoryCode") or plan.get("factoryCode") or "").strip()
    if not factory:
        return None
    locale = plan.get("locale") or "vi"
    line_code = str(filters.get("lineCode") or "").strip() or None
    found = line_query(plan)
    if found is None:
        return None
    query, explicit = found
    return await resolve_scope(factory, query, explicit, line_code=line_code,
                               index_loader=index_loader, locale=locale)



def note_clarify(scope: Dict[str, Any]) -> None:
    """Attach the clarify sentence as the first data note of the answer."""
    reason = scope.get("reason")
    if reason == "suggest":
        data_notes.ghi_cau("kg_station_suggest", typed=scope.get("typed"),
                           suggestion=", ".join(scope.get("suggestions") or []), dau=True)
    elif reason == "ambiguous":
        data_notes.ghi_cau("kg_ask_choose", typed=scope.get("typed"),
                           options=", ".join(scope.get("options") or []), dau=True)
    elif reason == "not_found":
        data_notes.ghi_cau("kg_not_in_catalog", dau=True)


def filter_rows(rows, scope, station_key="workstation_code", equipment_key="equipment_code",
                process_key=""):
    """Keep the rows of a scope dict (no KG index needed: the scope already
    carries the resolved codes). A row matches on any dimension given.
    When no row carries any of the given dimensions at all, the rows are
    returned unchanged: the source has no station column, so filtering
    would turn "cannot filter" into zero."""
    if not isinstance(scope, dict) or scope.get("kind") != "scope":
        return rows
    st = {str(c).upper() for c in scope.get("station_codes") or []}
    eq = {str(c).upper() for c in scope.get("equipment_codes") or []}
    proc = {str(c).upper() for c in scope.get("process_codes") or []}
    keys = [k for k in (station_key, equipment_key, process_key) if k]
    if not keys or not any(isinstance(r, dict) and any(r.get(k) for k in keys) for r in rows or []):
        return rows
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        if station_key and str(r.get(station_key) or "").upper() in st:
            out.append(r)
        elif equipment_key and str(r.get(equipment_key) or "").upper() in eq:
            out.append(r)
        elif process_key and str(r.get(process_key) or "").upper() in proc:
            out.append(r)
    return out
