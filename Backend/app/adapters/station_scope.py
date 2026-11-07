"""Station / machine scope for loi and dung_may (E46, E47, E50, M2 V2).

The shared KG resolver (app.planner.kg_station_resolver) is the only place
that maps a typed station / machine name to KG nodes. This module is the
thin adapter-side bridge for the two tools whose station is optional:

- find the signal in the plan (an equipment value the planner already
extracted, or a may / tram / machine / station phrase followed by a name
or code in the question text);
- resolve it against the factory KG index;
- return a scope (station / equipment / process codes to filter rows by),
a clarify outcome (near name / several matches / not in the catalogue),
or None (no station was named: the caller leaves whole-factory rows
alone).

A warehouse failure never breaks the question: it fails open to None.
No per-station rule lives here; the KG data decides.
"""
from __future__ import annotations

import inspect
import re
from typing import Any, Dict, Optional, Tuple

from app.adapters import data_notes, dw_reader
from app.ai import khung_tra_loi as ktl
from app.planner import kg_station_resolver as kg

_MARKER = re.compile(
    r"(?:máy|may|trạm|tram|machine|station|equipment|thiết\s*bị|thiet\s*bi|설비|스테이션)"
    r"\s*[:=]?\s*([^\s,;]+(?:\s+[^\s,;]+){0,4})",
    re.IGNORECASE,
)
_TAIL = frozenset({
    "hom", "qua", "nay", "ngay", "thang", "tuan", "nam", "sang", "chieu",
    "toi", "luc", "tu", "den", "trong", "vua", "roi", "dung", "bao", "lau",
    "nhieu", "co", "la", "thi", "va", "o", "tai", "cho", "cua",
})
_CODE_LIKE = re.compile(r"^[A-Z]{2,5}-\d{2,4}-\d{2,5}$|^[A-Z]{2,5}\d{3,6}$", re.IGNORECASE)


def _lang(locale: Any) -> str:
    loc = str(locale or "vi").strip().lower()
    if loc.startswith("ko"):
        return "ko"
    if loc.startswith("en"):
        return "en"
    return "vi"


def station_query(plan: Dict[str, Any]) -> Optional[Tuple[str, bool]]:
    """(typed name or code, explicit) or None when no station is named.

    Explicit means the caller already pinned a value (planner equipment
    filter / arg) or the text names a code-like token: an unresolved
    explicit value is "not in the catalogue". A bare name found in the
    question text is not explicit: when it matches nothing and suggests
    nothing, the question simply named no station, so the caller must not
    filter (or clarify) on it -- "co may loi" ("may" = how many) must never
    become a station filter.
    """
    filters = plan.get("filters") or {}
    for key in ("equipment", "equipmentCode"):
        value = filters.get(key)
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    args = plan.get("args") or {}
    for key in ("equipment", "node_code"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return (value.strip(), True)
    text = str(plan.get("raw_query") or plan.get("text") or "")
    match = _MARKER.search(text)
    if not match:
        return None
    words = match.group(1).split()
    for i, word in enumerate(words):
        if i and kg.normalize(word) == "line":
            words = words[:i]
            break
    if not words:
        return None
    if _CODE_LIKE.match(words[0]):
        return (words[0], True)
    while words and kg.normalize(words[-1]) in _TAIL:
        words.pop()
    if not words:
        return None
    return (" ".join(words), False)

async def resolve_scope(factory: str, query: str, explicit: bool, line_code: Any = None,
                        index_loader: Any = None, locale: Any = "vi") -> Optional[Dict[str, Any]]:
    """Resolve one typed name against one factory KG index.

    None = no scope (leave rows unfiltered). A scope dict carries the
    resolver nodes plus station / equipment / process codes. A clarify
    dict carries the reason and the sentence (in ``locale``) to show.
    A warehouse failure fails open to None; other errors propagate.
    """
    loader = index_loader or dw_reader.kg_index
    try:
        loaded = loader(factory)
        if inspect.isawaitable(loaded):
            index = await loaded
        else:
            index = loaded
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
    """Resolve the station signal of one adapter plan, or None."""
    filters = plan.get("filters") or {}
    factory = str(filters.get("factoryCode") or plan.get("factoryCode") or "").strip()
    if not factory:
        return None
    found = station_query(plan)
    if found is None:
        return None
    query, explicit = found
    line_code = str(filters.get("lineCode") or "").strip() or None
    return await resolve_scope(factory, query, explicit, line_code=line_code,
                               index_loader=index_loader, locale=plan.get("locale") or "vi")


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
