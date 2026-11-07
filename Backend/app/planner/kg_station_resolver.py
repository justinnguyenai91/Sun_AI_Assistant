"""Shared KG resolver for stations / machines / lines (E46, E47, E50).

One module every tool calls; no tool resolves a station or machine name on
its own. The source is the KG index (``dw_reader.kg_index``: nodes line /
process / work_station / equipment (level spelling ``equipment_id``),
``chua`` edges); there is no
 hand-written name table and no per-station rule here. Matching is by code,
name or alias from the index, plus stdlib string similarity (``difflib``)
for near names. A machine resolves up to its parent station; a station
resolves down to the machines placed at it, from the data.

``resolve`` returns a plain dict with ``status`` one of ``single``,
``grouped`` (several matches sharing one parent: same process, same line
ancestor, or the same station name), ``ambiguous`` (several matches with
no common parent: the caller lists them for the user to pick),
``suggest`` (no exact match, near names found), ``stations_only`` (the
user said "machine" but only stations matched) or ``not_found``.
"""
import difflib
import re
import unicodedata

STATION = "work_station"
EQUIPMENT = "equipment_id"
PROCESS = "process"
LINE = "line"
_NODE_TYPES = (LINE, PROCESS, STATION, EQUIPMENT)
_GENERIC = frozenset({"may", "tram", "thiet", "bi", "line", "cong", "doan", "machine", "station", "equipment", "process", "the", "a", "an", "one", "cua", "o", "tai"})


def normalize(text):
    """Lower-case, diacritic-stripped, single-spaced text (Korean kept)."""
    raw = str(text or "")
    raw = unicodedata.normalize("NFD", raw.replace("\u0111", "d").replace("\u0110", "D"))
    raw = "".join(c for c in raw if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", raw.lower()).strip()


def _tokens(text):
    return [t for t in re.findall(r"[^\W_]+", normalize(text), flags=re.UNICODE) if t not in _GENERIC]


def _canon_type(node_type):
    """Canonical KG type spelling: B (mo_hinh_mien kg.ten_loai_kg) calls a
    machine ``equipment`` in the KG while the level spelling (ontology
    doi_tuong_loai) is ``equipment_id``; both spellings name the same type
    and must key the same node. Anything else passes through unchanged."""
    text = str(node_type or "").strip()
    return "equipment_id" if text == "equipment" else text


def _ntype(node):
    return _canon_type(node.get("node_type"))


def _key(node):
    # (node_type, node_id): a node_id is unique only inside its type (the
    # real KG reuses one id for an equipment, a process and a station), so
    # a bare id would overwrite and mix types.
    return (_ntype(node), node.get("node_id"))


def _names(node):
    out = []
    for value in [node.get("code"), node.get("name")] + list(node.get("aliases") or []):
        value = str(value or "").strip()
        if value and value not in out:
            out.append(value)
    return out


class _Graph:
    def __init__(self, index):
        self.nodes = [n for n in (index or {}).get("nodes") or [] if isinstance(n, dict)]
        self.by_key = {_key(n): n for n in self.nodes}
        self.children = {}
        self.parent = {}
        for edge in (index or {}).get("edges") or []:
            if not isinstance(edge, dict) or edge.get("rel") != "chua":
                continue
            src = (_canon_type(edge.get("src_type")), edge.get("src_id"))
            dst = (_canon_type(edge.get("dst_type")), edge.get("dst_id"))
            self.children.setdefault(src, []).append(dst)
            self.parent.setdefault(dst, src)

    def descendants(self, node):
        out, seen, stack = [], set(), [_key(node)]
        while stack:
            key = stack.pop()
            if key in seen:
                continue
            seen.add(key)
            if key != _key(node) and key in self.by_key:
                out.append(self.by_key[key])
            stack.extend(self.children.get(key, []))
        return out

    def ancestors(self, node):
        out, key, seen = [], self.parent.get(_key(node)), set()
        while key is not None and key not in seen and key in self.by_key:
            seen.add(key)
            out.append(self.by_key[key])
            key = self.parent.get(key)
        return out

    def line_ancestor(self, node):
        for anc in self.ancestors(node):
            if _ntype(anc) == LINE:
                return anc
        return None


def _exact_matches(graph, query):
    norm, compact = normalize(query), normalize(query).replace(" ", "")
    out = []
    for node in graph.nodes:
        if _ntype(node) not in _NODE_TYPES:
            continue
        for name in _names(node):
            nname = normalize(name)
            if norm and (nname == norm or str(node.get("code") or "").upper() == str(query or "").strip().upper()):
                out.append(node)
                break
            # A line / process is named by its code, not by words in its
            # name (see _text_matches): a bare word must not match the
            # parent process and prune away its stations ("washing" hit
            # "Washing CA" / "Washing MO" and hid both washing stations).
            if (compact and len(compact) >= 3 and _ntype(node) in (STATION, EQUIPMENT)
                    and compact in nname.replace(" ", "")):
                out.append(node)
                break
    return _dedup(out)


def _text_matches(graph, text):
    norm, compact = normalize(text), normalize(text).replace(" ", "")
    text_toks = set(_tokens(text))
    scored = []
    for node in graph.nodes:
        # A typed name names a station or a machine; a line / process is
        # named by its code, not by words in its name (a process called
        # "Final inspection CA" must not swallow the station "final").
        if _ntype(node) not in (STATION, EQUIPMENT):
            continue
        best = 0
        for name in _names(node):
            nname, ntoks = normalize(name), set(_tokens(name))
            if nname and nname in norm:
                best = max(best, 100 + len(nname))
            elif ntoks and ntoks <= text_toks:
                best = max(best, 50 + len(nname))
            elif compact and len(compact) >= 3 and normalize(name).replace(" ", "") in compact:
                best = max(best, 40 + len(nname))
            elif any(len(tok) >= 3 and tok in normalize(name).replace(" ", "") for tok in _tokens(text)):
                # "airleak" (one token) is inside "air leak test 1" once spaces drop.
                best = max(best, 45 + len(nname))
        if best:
            scored.append((best, node))
    scored.sort(key=lambda item: -item[0])
    if not scored:
        return []
    # A verbatim name in the text beats a weak token resemblance: "Air leak
    # test 1" must not also pull in "Air leak test 2" through the shared word.
    top = scored[0][0]
    tier = 100 if top >= 100 else 50 if top >= 50 else 40
    return _dedup([node for score, node in scored if score >= tier])


def _dedup(nodes):
    out, seen = [], set()
    for node in nodes:
        if _key(node) not in seen:
            seen.add(_key(node))
            out.append(node)
    return out


def suggest(index, query, limit=3):
    """Near names in the KG for a query with no exact match (token similarity)."""
    graph, qtoks = _Graph(index), _tokens(query)
    if not qtoks:
        return []
    scored = []
    for node in graph.nodes:
        if _ntype(node) not in (STATION, EQUIPMENT):
            continue
        best = 0.0
        # Name words only, at least 3 letters a side: code fragments such as
        # "SA" must not match a question word such as "san" (XYZ99 case).
        for name in [node.get("name")] + list(node.get("aliases") or []):
            for tok in _tokens(name):
                if len(tok) < 3:
                    continue
                for qtok in qtoks:
                    if len(qtok) < 3:
                        continue
                    best = max(best, difflib.SequenceMatcher(None, qtok, tok).ratio())
            best = max(best, difflib.SequenceMatcher(None, normalize(query), normalize(name)).ratio())
        if best >= 0.8:
            scored.append((best, node))
    scored.sort(key=lambda item: (-item[0], describe(item[1])))
    return [node for _, node in scored[:limit]]


def describe(node):
    name, code = str(node.get("name") or "").strip(), str(node.get("code") or "").strip()
    if name and code and name != code:
        return "%s (%s)" % (name, code)
    return name or code


def _group_key(graph, nodes):
    parents = {graph.parent.get(_key(n)) for n in nodes}
    if len(parents) == 1 and next(iter(parents)) is not None:
        return ("parent", next(iter(parents)))
    lines = {_key(graph.line_ancestor(n)) for n in nodes if graph.line_ancestor(n) is not None}
    if len(lines) == 1:
        return ("line", next(iter(lines)))
    names = {normalize(n.get("name")) for n in nodes if str(n.get("name") or "").strip()}
    if len(names) == 1:
        return ("name", next(iter(names)))
    return None


def _parent_node(graph, key):
    return graph.by_key.get(key) if key else None


def _prune_descendants(graph, nodes):
    """Drop a matched node covered by another matched node (a machine under
    a matched station is counted through the station, not as a second hit)."""
    keys = {_key(n) for n in nodes}
    out = []
    for node in nodes:
        if not any(_key(anc) in keys for anc in graph.ancestors(node)):
            out.append(node)
    return out


def resolve(index, text, node_code=None, line_code=None, only_machine=False):
    """Resolve a typed name (or code) against one factory KG index.

    ``line_code`` narrows matches to that line's subtree. ``only_machine``
    keeps equipment matches; when only stations match it, the result is
    ``stations_only`` so the caller can say so instead of guessing.
    """
    graph = _Graph(index)
    query = str(node_code or text or "").strip()
    matches = []
    if node_code:
        matches = [n for n in graph.nodes if str(n.get("code") or "") == str(node_code).strip()]
    if not matches and query:
        matches = _exact_matches(graph, query)
    if not matches and text:
        matches = _text_matches(graph, text)
    if line_code and len(matches) > 1:
        narrowed = [n for n in matches if str(n.get("code") or "").upper() == str(line_code).upper()
                     or (graph.line_ancestor(n) is not None and str(graph.line_ancestor(n).get("code") or "").upper() == str(line_code).upper())]
        if narrowed:
            matches = narrowed
    if only_machine:
        machines = [n for n in matches if _ntype(n) == EQUIPMENT]
        if machines:
            matches = _prune_descendants(graph, machines)
        elif matches:
            return {"status": "stations_only", "nodes": _prune_descendants(graph, matches), "stations": stations_of(index, matches),
                    "equipment": [], "suggestions": [], "parent": None, "query": query}
    else:
        matches = _prune_descendants(graph, matches)
    if not matches:
        near = suggest(index, query)
        return {"status": "suggest" if near else "not_found", "nodes": [], "stations": [],
                "equipment": [], "suggestions": near, "parent": None, "query": query}
    if len(matches) == 1:
        return {"status": "single", "nodes": matches, "stations": stations_of(index, matches),
                "equipment": equipment_of(index, matches), "suggestions": [],
                "parent": _parent_node(graph, graph.parent.get(_key(matches[0]))), "query": query}
    group = _group_key(graph, matches)
    if group is not None:
        parent = _parent_node(graph, group[1]) if group[0] == "parent" else _parent_node(graph, group[1]) if group[0] == "line" else None
        return {"status": "grouped", "nodes": matches, "stations": stations_of(index, matches),
                "equipment": equipment_of(index, matches), "suggestions": [], "parent": parent,
                "group": group[0], "query": query}
    return {"status": "ambiguous", "nodes": matches, "stations": stations_of(index, matches),
            "equipment": equipment_of(index, matches), "suggestions": [], "parent": None, "query": query}


def stations_of(index, nodes):
    """Leaf stations covered by nodes: the node itself, its station
    descendants, or the parent station of a machine node."""
    graph, out = _Graph(index), []
    for node in nodes or []:
        if _ntype(node) == STATION:
            out.append(node)
        elif _ntype(node) == EQUIPMENT:
            parent = graph.by_key.get(graph.parent.get(_key(node)))
            if parent is not None and _ntype(parent) == STATION:
                out.append(parent)
        out.extend(n for n in graph.descendants(node) if _ntype(n) == STATION)
    return _dedup(out)


def equipment_of(index, nodes):
    """Machines covered by nodes: the node itself or its equipment descendants."""
    graph, out = _Graph(index), []
    for node in nodes or []:
        if _ntype(node) == EQUIPMENT:
            out.append(node)
        out.extend(n for n in graph.descendants(node) if _ntype(n) == EQUIPMENT)
    return _dedup(out)


def station_codes(index, nodes):
    return [str(n.get("code")) for n in stations_of(index, nodes) if str(n.get("code") or "").strip()]


def equipment_codes(index, nodes):
    return [str(n.get("code")) for n in equipment_of(index, nodes) if str(n.get("code") or "").strip()]


def equipment_ids(index, nodes):
    return [n.get("node_id") for n in equipment_of(index, nodes) if isinstance(n.get("node_id"), int)]


def process_codes(index, nodes):
    """Process codes covering nodes: the node itself, or the parent process
    of a station / machine node. Used to filter line-loss rows, which carry
    a process but no station code."""
    graph, out = _Graph(index), []
    for node in nodes or []:
        if _ntype(node) == PROCESS:
            out.append(node)
        elif _ntype(node) in (STATION, EQUIPMENT):
            for anc in graph.ancestors(node):
                if _ntype(anc) == PROCESS:
                    out.append(anc)
                    break
    return [str(n.get("code")) for n in _dedup(out) if str(n.get("code") or "").strip()]


def filter_rows_by_nodes(index, nodes, rows, station_key="workstation_code", equipment_key="equipment_code"):
    """Keep the rows that belong to the resolved nodes (loi / dung_may / bao_tri).

    A row matches when its station code is one of the resolved stations, or
    its equipment code / id is one of the resolved machines. A station with
    no machine therefore still filters by its station code; a machine
    filters by its equipment code, and a maintenance row (which carries only
    an equipment id, ``fact_maintenance.equipment_id``) by its equipment id
    when ``equipment_key`` is ``equipment_id``. Rows are never invented.
    """
    stations = {str(c) for c in station_codes(index, nodes)}
    eq_codes = {str(c) for c in equipment_codes(index, nodes)}
    eq_ids = {n for n in equipment_ids(index, nodes)}
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if station_key and str(row.get(station_key) or "") in stations:
            out.append(row)
        elif equipment_key and str(row.get(equipment_key) or "") in eq_codes:
            out.append(row)
        elif equipment_key == "equipment_id" and row.get(equipment_key) in eq_ids:
            out.append(row)
    return out
