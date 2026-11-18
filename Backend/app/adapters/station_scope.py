"""Station / machine scope for loi and dung_may (E46, E47, E50, M2 V2).

The shared KG resolver (app.planner.kg_station_resolver) is the only place
that maps a typed station / machine name to KG nodes. This module is the
thin adapter-side bridge for the two tools whose station is optional:

- find the signal in the plan (an equipment value the planner already
extracted, or a may / tram / machine / station phrase followed by a name
or a ticket frame object phrase);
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
from typing import Any, Dict, Optional, Tuple

from app.adapters import data_notes, dw_reader
from app.ai import khung_tra_loi as ktl
from app.planner import kg_station_resolver as kg

# No marker word list, no stop-word list and no name regex live here.
# A station / machine name is resolved by the shared resolver
# (kg_station_resolver.resolve) from a ticket frame object phrase;
# the question text is never scanned. This module only ever reads the plan.


def _lang(locale: Any) -> str:
    # BAI 56 H1: the language is decided in ONE place (ktl.ngon_ngu).
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]


def _cum_doi_tuong(plan: Dict[str, Any]):
    """Object phrases the LLM extracted: khung.doi_tuong nguyen_van items
    (or a plain plan['doi_tuong'] list). Order kept, duplicates dropped."""
    out = []
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    for src in (khung.get("doi_tuong"), plan.get("doi_tuong")):
        for item in src or []:
            value = item.get("nguyen_van") if isinstance(item, dict) else item
            value = str(value or "").strip()
            if value and value not in out:
                out.append(value)
    return out


def station_query(plan: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    """(typed value, explicit) from the plan, or None.

    Only the plan speaks here: the equipment / equipmentCode filter
    and the equipment / node_code arguments, which the planner / LLM
    set, plus the ticket frame object phrases (see resolve_for_plan).
    This module never reads a station name out of the question text.
    A non-dict ``filters`` / ``args`` (the B57
    case, where ``filters`` may be a list or a string) is treated as
    no station signal instead of raising.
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
    return None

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

    The plan signal first; else the ticket frame object phrases
    (khung.doi_tuong nguyen_van), read by the shared resolver against
    the factory KG index (loaded once here and handed to resolve_scope
    already loaded). A non-dict ``filters`` (B57) is treated as empty,
    never read with ``.get``. A warehouse failure fails open to None;
    other errors propagate. T6: the index is loaded only when the
    ticket names an object phrase, so a station-less question (B09d3,
    BAI 54) never pays for a KG index it cannot use. The question text
    is never scanned for a station / machine name.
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
        phrases = _cum_doi_tuong(plan)
        if not phrases:
            return None
        loader = index_loader or dw_reader.kg_index
        try:
            loaded = loader(factory)
            index = await loaded if asyncio.iscoroutine(loaded) else loaded
        except dw_reader.DwUnavailable:
            return None
        for phrase in phrases:
            scope = await resolve_scope(factory, phrase, True, line_code=line_code,
                                        locale=locale, index=index)
            if scope is not None:
                return scope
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
