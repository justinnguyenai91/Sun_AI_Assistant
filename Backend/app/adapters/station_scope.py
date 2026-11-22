"""Station / machine scope for loi and dung_may (E46, E47, E50, M2 V2).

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
# A station / machine name is resolved by the shared resolver
# (kg_station_resolver.resolve) from a ticket frame object phrase;
# the question text is never scanned. This module only ever reads the plan.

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


def _lang(locale: Any) -> str:
    # BAI 56 H1: the language is decided in ONE place (ktl.ngon_ngu).
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]


_DOI_TUONG_LOAI_KEYS: Optional[frozenset] = None


def _doi_tuong_loai_keys() -> frozenset:
    """Kind keys of ontology khung.doi_tuong_loai, cached; unreadable -> empty."""
    global _DOI_TUONG_LOAI_KEYS
    if _DOI_TUONG_LOAI_KEYS is not None:
        return _DOI_TUONG_LOAI_KEYS
    keys = set()
    try:
        from app.yaml_chat import nap_chat
        with open(_ONTOLOGY_PATH, encoding="utf-8") as handle:
            doc = nap_chat(handle) or {}
        khung = doc.get("khung") if isinstance(doc, dict) else None
        mapping = khung.get("doi_tuong_loai") if isinstance(khung, dict) else None
        if isinstance(mapping, dict):
            keys = {str(k).strip() for k in mapping if isinstance(k, str) and str(k).strip()}
    except Exception:
        keys = set()
    _DOI_TUONG_LOAI_KEYS = frozenset(keys)
    return _DOI_TUONG_LOAI_KEYS


def _cum_doi_tuong(plan: Dict[str, Any]):
    """Object phrases the LLM extracted, for kinds the ontology does not know.

    khung.doi_tuong nguyen_van items (or a plain plan['doi_tuong'] list),
    order kept, duplicates dropped. Only dict items whose ``loai`` is not
    a known ontology kind count here: a known kind is already handled by
    station_query (station / machine kinds) or is no station signal at
    all (line / model / process / ...), and a bare string or a non-list
    doi_tuong is malformed, not a phrase. The 40c-era generic kind
    (``doi_tuong`` itself, not an ontology key) still resolves.
    """
    known = _doi_tuong_loai_keys()
    out = []
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    for src in (khung.get("doi_tuong"), plan.get("doi_tuong")):
        if not isinstance(src, (list, tuple)):
            continue
        for item in src:
            if not isinstance(item, dict):
                continue
            if str(item.get("loai") or "").strip() in known:
                continue
            value = str(item.get("nguyen_van") or "").strip()
            if value and value not in out:
                out.append(value)
    return out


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

def _running_equipment_codes(index, nodes):
    """Codes of the scope machines whose KG node state is RUNNING.

    E942 V4: kg.equipment_of covers every machine linked to the station,
    including DELETED / HIDDEN ones, so a zero-loss machine must only
    count towards the station total while it is still running. The state
    is read off the KG node itself (dw_reader.kg_index stores it).
    """
    out = []
    for node in kg.equipment_of(index, nodes):
        code = str(node.get("code") or "").strip()
        if code and str(node.get("state") or "").strip().upper() == "RUNNING":
            out.append(code)
    return out


def _parent_station_fields(index, nodes):
    """Parent-station fields of a resolved scope (E959). A machine scope
    carries its parent station(s) from the KG edges (kg.stations_of:
    the station node itself, or the parent station of a machine node);
    a station scope carries itself. Callers answer a machine question
    with the parent station's figures from these fields, without a
    second filter."""
    parents = kg.stations_of(index, nodes)
    return {
        "parent_station_nodes": parents,
        "parent_station_codes": [str(n.get("code")) for n in parents
                                 if str(n.get("code") or "").strip()],
        "station_equipment_codes": kg.equipment_codes(index, parents),
        "parent_running_equipment_codes": _running_equipment_codes(index, parents),
    }


def is_machine_scope(scope):
    """True when a scope names machines only (E959): every resolved node
    is an equipment node and no node is a station."""
    if not isinstance(scope, dict) or scope.get("kind") != "scope":
        return False
    nodes = [n for n in scope.get("nodes") or [] if isinstance(n, dict)]
    return bool(nodes) and all(n.get("node_type") == "equipment_id" for n in nodes)


def has_parent_station(scope):
    """True when a scope has a parent station to climb to (E959)."""
    if not isinstance(scope, dict):
        return False
    parents = scope.get("parent_station_nodes")
    if isinstance(parents, list):
        return bool(parents)
    return bool(scope.get("station_codes"))


def parent_station_nodes(scope):
    """Station nodes a scope answers with (E959): the parent stations
    of a machine scope, the stations themselves otherwise."""
    if not isinstance(scope, dict):
        return []
    parents = scope.get("parent_station_nodes")
    if isinstance(parents, list) and parents:
        return parents
    return [n for n in scope.get("nodes") or []
            if isinstance(n, dict) and n.get("node_type") == "work_station"]


def parent_station_label(scope):
    """(name, code) of the first parent station of a scope, or (None, None)."""
    for n in parent_station_nodes(scope):
        if not isinstance(n, dict):
            continue
        name = str(n.get("name") or "").strip() or None
        code = str(n.get("code") or "").strip() or None
        return name, code
    return None, None


# E959 sentence keys, proposed for ontology.yaml khung.cau_chung (S2
# adds them at merge, GS E946). The test monkeypatches ktl._CAU with
# the triples; until a key exists the guard skips the note instead of
# raising KeyError (ktl.cau raises for a missing key), numbers stay
# correct. The metric word itself is a ktl key too, so no language
# literal lives in code.
_MACHINE_TO_STATION_KEY = "may_len_tram"
_MACHINE_NO_PARENT_KEY = "may_khong_tram_cha"
_MACHINE_TO_STATION_METRIC_KEYS = {
    "san_luong": "may_len_tram_chi_so_san_luong",
    "loi": "may_len_tram_chi_so_loi",
    "oee": "may_len_tram_chi_so_oee",
}


def _machine_name(scope):
    typed = scope.get("typed") if isinstance(scope, dict) else None
    if isinstance(typed, str) and typed.strip():
        return typed.strip()
    codes = scope.get("equipment_codes") if isinstance(scope, dict) else None
    if codes:
        return str(codes[0])
    return ""


def note_machine_to_station(scope, metric):
    """First-note that a machine question is answered with its parent
    station's figures (E959, metric san_luong / loi / oee). Skipped when
    the scope is not a machine scope, has no parent station, or the
    sentence key is not in the catalogue yet."""
    if not is_machine_scope(scope) or not has_parent_station(scope):
        return False
    metric_key = _MACHINE_TO_STATION_METRIC_KEYS.get(metric)
    if metric_key is None or _MACHINE_TO_STATION_KEY not in ktl._CAU \
            or metric_key not in ktl._CAU:
        return False
    name, code = parent_station_label(scope)
    data_notes.ghi_cau(_MACHINE_TO_STATION_KEY, tram=name or code or "",
                       may=_machine_name(scope),
                       chi_so=lambda lg, k=metric_key: ktl.cau(k, lg), dau=True)
    return True


def note_machine_no_parent(scope):
    """First-note that a named machine has no parent station (E959):
    the proposed sentence when its key exists, otherwise the existing
    M9 sentence (kg_not_in_catalog), so the answer still ends with no
    line figures either way."""
    if not is_machine_scope(scope) or has_parent_station(scope):
        return False
    if _MACHINE_NO_PARENT_KEY in ktl._CAU:
        data_notes.ghi_cau(_MACHINE_NO_PARENT_KEY, may=_machine_name(scope), dau=True)
    else:
        data_notes.ghi_cau("kg_not_in_catalog", dau=True)
    return True


# E959: "Machine downtime by %(muc)s %(ten)s." (proposed key, S2 adds
# it at merge, GS E946); the level word is a ktl key too.
_LOSS_LEVEL_KEY = "dung_may_theo_muc"
_LOSS_LEVEL_KIND_KEYS = {
    "cong_doan": "dung_may_muc_cong_doan",
    "line": "dung_may_muc_line",
}


def loss_level(plan):
    """(kind, name) of the process / line a loss_machine question asks
    about (E959), from the ticket fields only: a khung.doi_tuong object
    of kind cong_doan / line first, then a line / process value in
    filters / args. None when the ticket names neither level."""
    if not isinstance(plan, dict):
        return None
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    items = khung.get("doi_tuong") if isinstance(khung.get("doi_tuong"), list) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("loai") or "").strip()
        if kind in ("cong_doan", "process"):
            kind = "cong_doan"
        elif kind != "line":
            continue
        value = item.get("nguyen_van")
        if isinstance(value, str) and value.strip():
            return kind, value.strip()
    for container in (plan.get("filters"), plan.get("args")):
        if not isinstance(container, dict):
            continue
        for key in ("line", "lineCode", "line_code"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return "line", value.strip()
        for key in ("process", "processCode", "process_code"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return "cong_doan", value.strip()
    return None


def note_loss_level(plan):
    """First-note naming the level a loss_machine table is about (E959).
    Skipped when the ticket names neither level or the sentence key is
    not in the catalogue yet."""
    level = loss_level(plan)
    if level is None:
        return False
    kind, name = level
    kind_key = _LOSS_LEVEL_KIND_KEYS.get(kind)
    if kind_key is None or _LOSS_LEVEL_KEY not in ktl._CAU or kind_key not in ktl._CAU:
        return False
    data_notes.ghi_cau(_LOSS_LEVEL_KEY,
                       muc=lambda lg, k=kind_key: ktl.cau(k, lg), ten=name, dau=True)
    return True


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
        scope = {"kind": "scope", "status": res["status"], "nodes": res["nodes"],
                 "station_codes": kg.station_codes(index, res["nodes"]),
                 "equipment_codes": kg.equipment_codes(index, res["nodes"]),
                 "running_equipment_codes": _running_equipment_codes(index, res["nodes"]),
                 "process_codes": kg.process_codes(index, res["nodes"]),
                 "typed": query}
        # E959: a machine scope also carries its parent station (and that
        # station's machines), so callers can answer with station figures.
        scope.update(_parent_station_fields(index, res["nodes"]))
        return scope
    if res["status"] == "ambiguous":
        options = [kg.describe(n) for n in res["nodes"][:5]]
        return {"kind": "clarify", "reason": "ambiguous", "typed": query, "options": options,
                "text": ktl.cau("kg_ask_choose", lang, typed=query, options=", ".join(options))}
    if res["status"] == "suggest":
        suggestions = [kg.describe(n) for n in res["suggestions"]]
        return {"kind": "clarify", "reason": "suggest", "typed": query, "suggestions": suggestions,
                "text": ktl.cau("kg_station_suggest", lang, typed=query, suggestion=", ".join(suggestions))}
    if explicit:
        # M9 law (GS E796): the KG is last night's snapshot, so a typed
        # name it misses gets one shared live-catalogue check with the
        # ticket's own span before the M9 sentence. A hit returns a scope
        # built from the API node itself; a catalogue error is a source
        # error, never 'not in the catalogue'.
        _fb = await dw_reader.catalog_fallback(factory, query, ("work_station", "equipment_id"))
        if _fb.get("found"):
            # E942 V4: the catalogue answer carries no state, so a machine
            # from the API counts as RUNNING unless the answer says
            # otherwise; a station node has no equipment under it here.
            _node = {"node_type": _fb["node_type"], "code": _fb["code"],
                     "name": _fb.get("name") or _fb["code"],
                     "state": _fb.get("state") or "RUNNING"}
            _scope = {"kind": "scope", "status": "single", "nodes": [_node],
                      "station_codes": kg.station_codes(index, [_node]),
                      "equipment_codes": kg.equipment_codes(index, [_node]),
                      "running_equipment_codes": _running_equipment_codes(index, [_node]),
                      "process_codes": kg.process_codes(index, [_node]),
                      "typed": query}
            _scope.update(_parent_station_fields(index, [_node]))
            return _scope
        if not _fb.get("available"):
            # V2 rule 1: one source-error line, then the old M9 output
            # (the pre-E797 clarify for an explicit not_found), never
            # the error line instead of it.
            return {"kind": "clarify", "reason": "mes_unreachable", "typed": query,
                    "text": ktl.cau_loi_mes_unreachable(lang)
                    + "\n" + ktl.cau("kg_not_in_catalog", lang)}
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
    elif reason == "mes_unreachable":
        # The catalogue source itself failed: note the source-error
        # sentence in all three languages (no new sentence key), then
        # the old M9 sentence (V2 rule 1: the error never drops the old
        # output, so a downstream M9 check still sees it).
        data_notes.mark_note(ktl.cau_loi_mes_unreachable("vi"),
                             ktl.cau_loi_mes_unreachable("en"),
                             ktl.cau_loi_mes_unreachable("ko"), dau=True)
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
