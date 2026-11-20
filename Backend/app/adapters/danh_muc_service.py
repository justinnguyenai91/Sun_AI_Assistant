"""Catalogue questions answered from the KG (KHOAN-DANH-MUC).

One factory, no figures, no period: the question names a station, a
line, a machine or nothing at all, and the answer is read from the KG
index (dw_reader.kg_index) through the shared resolver
(app.planner.kg_station_resolver, E46/E47/E50). The form of the answer
follows the type of the resolved node, never a keyword list:

- a station -> the line it belongs to;
- a line (or a process) -> its stations, each with its machines;
- a machine -> the station it is placed at (and its line, when known);
- no node named -> the lines of the factory, with their list.

Several matches sharing one parent are one grouped answer (E47);
several matches with no common parent are listed for the user to
pick; a named thing with no match is M9 (not in the catalogue).

E138-R3: when the plan carries the LLM frame (``khung``), names are
read ONLY from the phrases the model extracted — the frame object
phrases (``khung.doi_tuong``) and the ``parent`` / ``list`` args of
the danh_muc contract. The question text is never tokenised or
resolved in that mode, so an ordinary word of the question cannot
pose as a node name, and a listing question with no object phrase
lists by ``list`` level instead of asking back.

E312: a plan with no frame is answered the same way, as an empty
frame: only the ticket fields (``parent`` / ``list`` / node code
args) and the filters decide the answer. A frameless plan naming
no ticket object at all asks back (DmClarify ``missing_object``)
instead of guessing from the question. ``plan['text']`` stays in
the plan dict for compatibility but is never read here.
"""

import re

from app.adapters import dw_reader
from app.ai import khung_tra_loi as ktl
from app.planner import kg_station_resolver as _kg

_CODE_LIKE = re.compile(r"[A-Za-z]{2,5}-?\d{2,5}(?:-\d{2,5})?")


def _lang(locale):
    """App language code from ktl (BAI 56: language is decided in ONE place)."""
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]


class DmClarify(Exception):
    """The catalogue question cannot be answered as asked."""

    def __init__(self, reason, text=None):
        super().__init__(reason)
        self.reason = reason
        self._text = text

    def text(self, locale="vi"):
        if self._text is not None:
            return self._text
        return ktl.cau("dm_" + self.reason, _lang(locale))


def _ntype(node):
    text = str(node.get("node_type") or "").strip()
    return "equipment_id" if text == "equipment" else text


def _code_tokens(index, phrases):
    """Nodes whose code is named by a ticket object phrase (codes come from the KG)."""
    wanted = {}
    for node in (index or {}).get("nodes") or []:
        code = str(node.get("code") or "").strip()
        if code:
            wanted.setdefault(code.upper(), node)
    out = []
    for phrase in phrases or []:
        for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", str(phrase or "")):
            node = wanted.get(token.upper())
            if node is not None and node not in out:
                out.append(node)
    return out


def _named_node_asked(phrases, index):
    """True when a ticket object phrase types a station/machine name the KG lacks.

    The ticket object phrases (khung.doi_tuong nguyen_van) are the only
    source. A phrase that resolves in the KG is not asked about; a typed
    name from extract_typed_name counts; so does any type marker — except
    the factory phrase, whose "may" is not a machine marker at all. Strip
    that phrase from the phrase (the pattern covers its accented forms)
    and see whether a real marker remains. A list noun ("danh muc",
    "danh sach") has no marker and is not a named node; no phrase at all
    means nothing was named.
    """
    phrases = [str(p or "").strip() for p in (phrases or []) if str(p or "").strip()]
    for phrase in phrases:
        if _code_tokens(index, [phrase]):
            continue
        if _kg.resolve(index, phrase)["status"] in ("single", "grouped", "ambiguous"):
            continue
        if _kg.extract_typed_name(phrase, index) is not None:
            return True
        if not _kg.has_type_marker(phrase):
            continue
        stripped = re.sub(r"\bnh[\u00e0\u00e1\u1ea3\u00e3\u1ea1]\s+m[\u00e1\u00e0\u1ea3\u00e3\u1ea1]y\b", " ", phrase, count=1,
                       flags=re.IGNORECASE)
        if stripped != phrase:
            if _kg.has_type_marker(stripped):
                return True
            continue
        return True
    return False


def _row(kind, node, parent=None, line=None, machines=""):
    row = {"kind": kind, "code": str(node.get("code") or ""),
           "name": str(node.get("name") or "")}
    if parent is not None:
        row["parent_code"] = str(parent.get("code") or "")
        row["parent_name"] = str(parent.get("name") or "")
    if line is not None:
        row["line_code"] = str(line.get("code") or "")
    if machines:
        row["machines"] = machines
    return row


def _station_items(index, stations):
    """'Station (CODE): Machine (CODE), ...' items for a line/process listing."""
    items = []
    for station, machines in _kg.stations_with_machines(index, stations):
        item = _kg.describe(station)
        if machines:
            item += ": " + ", ".join(_kg.describe(m) for m in machines)
        items.append(item)
    return items


def _station_part(index, nodes, lang):
    parts, rows = [], []
    by_line, order = {}, []
    for node in nodes:
        line = _kg.line_ancestor_of(index, node)
        key = str(line.get("code") or "") if line else ""
        if key not in by_line:
            by_line[key] = (line, [])
            order.append(key)
        by_line[key][1].append(node)
    for key in order:
        line, stations = by_line[key]
        for station in stations:
            rows.append(_row("station", station, line=line))
        if line is None:
            for station in stations:
                parts.append(ktl.cau("dm_station_noline", lang, station=_kg.describe(station)))
        elif len(stations) == 1:
            parts.append(ktl.cau("dm_station_line", lang, station=_kg.describe(stations[0]),
                                  line=_kg.describe(line)))
        else:
            parts.append(ktl.cau("dm_station_line_grouped", lang,
                                  stations=", ".join(_kg.describe(s) for s in stations),
                                  line=_kg.describe(line)))
    return parts, rows


def _line_part(index, nodes, lang):
    parts, rows = [], []
    for line in nodes:
        stations = _kg.stations_of(index, [line])
        for station, machines in _kg.stations_with_machines(index, stations):
            rows.append(_row("station", station, line=line,
                              machines=", ".join(str(m.get("code") or "") for m in machines)))
        if not stations:
            parts.append(ktl.cau("dm_line_empty", lang, line=_kg.describe(line)))
        else:
            parts.append(ktl.cau("dm_line_stations", lang, line=_kg.describe(line),
                                  n=len(stations), stations="; ".join(_station_items(index, stations))))
    return parts, rows


def _process_part(index, nodes, lang):
    parts, rows = [], []
    for process in nodes:
        stations = _kg.stations_of(index, [process])
        for station, machines in _kg.stations_with_machines(index, stations):
            rows.append(_row("station", station, parent=process,
                              machines=", ".join(str(m.get("code") or "") for m in machines)))
        if not stations:
            parts.append(ktl.cau("dm_process_empty", lang, process=_kg.describe(process)))
        else:
            parts.append(ktl.cau("dm_process_stations", lang, process=_kg.describe(process),
                                  n=len(stations), stations="; ".join(_station_items(index, stations))))
    return parts, rows


def _machine_part(index, nodes, lang):
    parts, rows = [], []
    for node in nodes:
        stations = _kg.stations_of(index, [node])
        station = stations[0] if stations else None
        line = _kg.line_ancestor_of(index, node)
        rows.append(_row("machine", node, parent=station, line=line))
        if station is None:
            parts.append(ktl.cau("dm_machine_nostation", lang, machine=_kg.describe(node)))
        elif line is None:
            parts.append(ktl.cau("dm_machine_station_noline", lang, machine=_kg.describe(node),
                                  station=_kg.describe(station)))
        else:
            parts.append(ktl.cau("dm_machine_station", lang, machine=_kg.describe(node),
                                  station=_kg.describe(station), line=_kg.describe(line)))
    return parts, rows


def _answer_nodes(index, nodes, factory, lang):
    parts, rows = [], []
    by_type = {}
    for node in nodes:
        by_type.setdefault(_ntype(node), []).append(node)
    for key, part_fn in ((_kg.STATION, _station_part), (_kg.LINE, _line_part),
                         (_kg.PROCESS, _process_part), (_kg.EQUIPMENT, _machine_part)):
        group = by_type.get(key) or []
        if group:
            sub_parts, sub_rows = part_fn(index, group, lang)
            parts.extend(sub_parts)
            rows.extend(sub_rows)
    return {"chat_text": "\n".join(parts), "rows": rows,
            "result": {"kind": "catalogue", "rows": rows}}


def _song(node):
    """A live catalogue node: anything whose state is not DELETED."""
    return str(node.get("state") or "").strip().upper() != "DELETED"


def _index_song(index):
    """The index restricted to live nodes (edges are kept whole: the
    resolver only follows edges whose ends are in the node set)."""
    return {"factory": (index or {}).get("factory"), "version": (index or {}).get("version"),
            "nodes": [n for n in (index or {}).get("nodes") or [] if isinstance(n, dict) and _song(n)],
            "edges": (index or {}).get("edges") or []}


def _cum_doi_tuong(plan):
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


def _dedup_ma(nodes):
    """One node per code (a code repeated in the KG is one catalogue entry)."""
    out, seen = [], set()
    for node in nodes or []:
        code = str(node.get("code") or "").strip().upper()
        if code:
            if code in seen:
                continue
            seen.add(code)
        out.append(node)
    return out


def _key(node):
    return (_ntype(node), node.get("node_id"))


def _duoi_cha(index, node, parents):
    """True when node is one of the parents, sits under one of them, or
    belongs to a parent line."""
    for parent in parents:
        if _key(parent) == _key(node):
            return True
        cover = _kg.stations_of(index, [parent]) + _kg.equipment_of(index, [parent])
        if any(_key(c) == _key(node) for c in cover):
            return True
        line = _kg.line_ancestor_of(index, node)
        if line is not None and _ntype(parent) == _kg.LINE and _key(line) == _key(parent):
            return True
    return False


async def _nodes_tu_cum(index, phrase, lang, parents=None, factory=None):
    """Resolve ONE extracted phrase against the KG (never the whole
    question). A typed name with no match gets one shared live-catalogue
    check (M9 law, GS E796) before the M9 sentence; a phrase that names
    nothing and does not look like a typed name resolves to no node."""
    res = _kg.resolve(index, phrase)
    if res["status"] == "suggest":
        raise DmClarify("node_not_found", text=ktl.cau("kg_station_suggest", lang, typed=res["query"],
                                                       suggestion=", ".join(_kg.describe(n) for n in res["suggestions"])))
    if res["status"] == "not_found":
        if _named_node_asked([phrase], index) or _CODE_LIKE.search(phrase or ""):
            if factory:
                _fb = await dw_reader.catalog_fallback(factory, phrase)
                if _fb.get("found"):
                    return [{"node_type": _fb["node_type"], "code": _fb["code"],
                             "name": _fb.get("name") or _fb["code"]}]
                if not _fb.get("available"):
                    # V2 rule 1: one source-error line, then the old M9
                    # output, never the error line instead of it.
                    raise DmClarify("node_not_found", text=ktl.cau_loi_mes_unreachable(lang)
                                      + "\n" + ktl.cau("kg_not_in_catalog", lang))
            raise DmClarify("node_not_found", text=ktl.cau("kg_not_in_catalog", lang))
        return []
    nodes = list(res["nodes"])
    if parents:
        narrowed = [n for n in nodes if _duoi_cha(index, n, parents)]
        if narrowed:
            nodes = narrowed
    if res["status"] == "ambiguous" and len(nodes) > 1 and not (parents and len(nodes) < len(res["nodes"])):
        raise DmClarify("node_ambiguous", text=ktl.cau("kg_ask_choose", lang, typed=res["query"],
                                                       options=", ".join(_kg.describe(n) for n in nodes[:5])))
    return nodes


def _liet_ke(index, factory, lang, cap):
    """Listing mode (C-5a): no object phrase — list by the contract's
    ``list`` level over live nodes only, one entry per code. The default
    level is the line, each line with its stations."""
    live = _index_song(index)
    lines = _dedup_ma(_kg.lines_of(live))
    if cap == "tram":
        stations = _dedup_ma([s for ln in lines for s in _kg.stations_of(live, [ln])])
        if stations:
            parts, rows = _station_part(live, stations, lang)
            return {"chat_text": "\n".join(parts), "rows": rows,
                    "result": {"kind": "catalogue", "rows": rows}}
    if cap == "may":
        machines = _dedup_ma(_kg.equipment_of(live, lines + [s for ln in lines
                                                             for s in _kg.stations_of(live, [ln])]))
        if machines:
            parts, rows = _machine_part(live, machines, lang)
            return {"chat_text": "\n".join(parts), "rows": rows,
                    "result": {"kind": "catalogue", "rows": rows}}
    rows = [{"kind": "line", "code": str(n.get("code") or ""), "name": str(n.get("name") or ""),
             "station_count": len(_kg.stations_of(live, [n]))} for n in lines]
    if not lines:
        return {"chat_text": ktl.cau("dm_no_lines", lang, factory=factory), "rows": [],
                "result": {"kind": "factory_lines", "lines": []}}
    parts = [ktl.cau("dm_factory_lines", lang, factory=factory, n=len(lines),
                     lines=", ".join(_kg.describe(n) for n in lines))]
    sub_parts, sub_rows = _line_part(live, lines, lang)
    return {"chat_text": "\n".join(parts + sub_parts), "rows": rows + sub_rows,
            "result": {"kind": "factory_lines", "lines": rows}}


def _tra_loi_cha(index, parents, cap, factory, lang):
    """No object phrase but a parent phrase: answer at that parent, at
    the requested list level when one is named."""
    if cap == "tram":
        for types, fn in (((_kg.LINE,), _line_part), ((_kg.PROCESS,), _process_part)):
            group = [n for n in parents if _ntype(n) in types]
            if group:
                parts, rows = fn(index, group, lang)
                return {"chat_text": "\n".join(parts), "rows": rows,
                        "result": {"kind": "catalogue", "rows": rows}}
        stations = _dedup_ma([s for n in parents for s in _kg.stations_of(index, [n])])
        if stations:
            return _answer_nodes(index, stations, factory, lang)
    if cap == "may":
        machines = _kg.equipment_of(index, parents)
        if machines:
            return _answer_nodes(index, machines, factory, lang)
    if cap == "line":
        lines = []
        for node in parents:
            line = node if _ntype(node) == _kg.LINE else _kg.line_ancestor_of(index, node)
            if line is not None and line not in lines:
                lines.append(line)
        if lines:
            return _answer_nodes(index, lines, factory, lang)
    return _answer_nodes(index, parents, factory, lang)


async def _chay_theo_khung(plan, index, factory, args, lang):
    """Framed mode (E138-R3): match only the LLM's extracted phrases —
    the frame object phrases and the parent arg — never the question."""
    phrases = _cum_doi_tuong(plan)
    cap = str(args.get("list") or "").strip().lower()
    if cap not in ("line", "tram", "may"):
        cap = ""
    parents = []
    parent_phrase = str(args.get("parent") or "").strip()
    if parent_phrase:
        parents = await _nodes_tu_cum(index, parent_phrase, lang, factory=factory)
    code = str(args.get("node_code") or args.get("equipment") or args.get("line") or "").strip()
    if code:
        res = _kg.resolve(index, phrases[0] if phrases else "", node_code=code)
        if res["status"] == "suggest":
            raise DmClarify("node_not_found", text=ktl.cau("kg_not_in_catalog", lang))
        if res["status"] == "not_found":
            # M9 law (GS E796): one shared live-catalogue check with the
            # ticket's own code before the M9 sentence. The type follows
            # the arg that carried the code, else every KG node type.
            _types = ("line",) if args.get("line") else ("equipment_id",) if args.get("equipment") else None
            _fb = await dw_reader.catalog_fallback(factory, code, _types)
            if _fb.get("found"):
                return _answer_nodes(index, [{"node_type": _fb["node_type"], "code": _fb["code"],
                                              "name": _fb.get("name") or _fb["code"]}], factory, lang)
            if not _fb.get("available"):
                # V2 rule 1: one source-error line, then the old M9
                # output, never the error line instead of it.
                raise DmClarify("node_not_found", text=ktl.cau_loi_mes_unreachable(lang)
                                  + "\n" + ktl.cau("kg_not_in_catalog", lang))
            raise DmClarify("node_not_found", text=ktl.cau("kg_not_in_catalog", lang))
        if res["status"] == "ambiguous":
            raise DmClarify("node_ambiguous", text=ktl.cau("kg_ask_choose", lang, typed=res["query"],
                                                           options=", ".join(_kg.describe(n) for n in res["nodes"][:5])))
        return _answer_nodes(index, res["nodes"], factory, lang)
    nodes = []
    for phrase in phrases:
        nodes.extend(await _nodes_tu_cum(index, phrase, lang, parents, factory=factory))
    if nodes:
        return _answer_nodes(index, nodes, factory, lang)
    if parents:
        return _tra_loi_cha(index, parents, cap, factory, lang)
    return _liet_ke(index, factory, lang, cap or "line")


def _has_ticket_object(args):
    """True when the ticket names something to answer with: a parent
    phrase, a listing level, or a node code (the node_code /
    equipment / line args of the danh_muc contract)."""
    if str(args.get("parent") or "").strip():
        return True
    if str(args.get("list") or "").strip().lower() in ("line", "tram", "may"):
        return True
    return bool(str(args.get("node_code") or args.get("equipment") or args.get("line") or "").strip())


async def chay(plan, index_loader=None):
    """Entry point mirroring scan_count_service.chay: plan -> {chat_text, rows, result}.

    The question text is never read (plan['text'] is ignored): a
    framed plan is answered from its frame, a frameless plan as an
    empty frame (ticket fields only). A frameless plan with no
    ticket object asks back instead of guessing."""
    filters = plan.get("filters") or {}
    factory = str(filters.get("factoryCode") or "").strip().upper()
    args = plan.get("args") or {}
    locale = plan.get("locale") or "vi"
    if not factory:
        raise DmClarify("missing_factory")
    if index_loader is None:
        index_loader = dw_reader.kg_index
    try:
        index = await index_loader(factory)
    except dw_reader.DwUnavailable:
        raise DmClarify("warehouse_unavailable")
    lang = _lang(locale)
    if not (isinstance(plan.get("khung"), dict) or "doi_tuong" in plan) and not _has_ticket_object(args):
        raise DmClarify("missing_object")
    return await _chay_theo_khung(plan, index, factory, args, lang)
