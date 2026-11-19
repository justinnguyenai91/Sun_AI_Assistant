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
from pathlib import Path

from app.dw.mo_hinh_mien import ten_chuan

STATION = "work_station"
EQUIPMENT = "equipment_id"
PROCESS = "process"
LINE = "line"
_NODE_TYPES = (LINE, PROCESS, STATION, EQUIPMENT)
_GENERIC = frozenset({"may", "tram", "thiet", "bi", "line", "cong", "doan", "machine", "station", "equipment", "process", "the", "a", "an", "one", "cua", "o", "tai"})


def normalize(text):
    """Lower-case, diacritic-stripped, single-spaced text (Korean kept).

    MHM-P1 v4: Unicode normalisation / casefold lives only in
    ``mo_hinh_mien.ten_chuan``; this module never builds its own
    normaliser, it calls the shared one with diacritics stripped so a
    name typed without diacritics compares equal to the accented name.
    """
    return ten_chuan(str(text or ""), strip_diacritics=True)


def _tokens(text):
    return [t for t in re.findall(r"[^\W_]+", normalize(text), flags=re.UNICODE) if t not in _GENERIC]


def _selector_tokens(text):
    """Number / single-letter tokens of a phrase (GS E666 (2), E672).

    A pure-digit token, or one Latin letter, only selects inside a group
    already matched by name words; it never names a station on its own.
    Generic words are NOT dropped here: a letter such as ``A`` in
    ``Core pressing A`` is a selector even though ``a`` is a generic word
    for matching. A single non-Latin character (one Korean syllable) is a
    word, not a letter selector, so only ASCII letters count."""
    return [t for t in re.findall(r"[^\W_]+", normalize(text), flags=re.UNICODE)
            if t.isdigit() or (len(t) == 1 and t.isascii() and t.isalpha())]


def _name_tokens(node):
    """Tokens of a node's name and aliases (GS E672: the number must be
    in the name / alias of the node, never in its code)."""
    out = set()
    for value in [node.get("name")] + list(node.get("aliases") or []):
        out.update(re.findall(r"[^\W_]+", normalize(value), flags=re.UNICODE))
    return out


def _node_has_selectors(node, selectors):
    """True when every selector token occurs in the node's name / alias."""
    toks = _name_tokens(node)
    return all(s in toks for s in selectors)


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
    matched = _dedup([node for score, node in scored if score >= tier])
    # GS E672: a number / single letter only selects inside the group the
    # name words already matched. When exactly the nodes carrying it stay,
    # a number in one name singles that node out ("air leak test 1" ->
    # "Air leak test M/C 1"); when no node of the group carries it, the
    # whole group is kept so resolve() can yield it (ambiguous) instead of
    # letting the number invent a single ("may plasma 1" -> the one
    # "Plasma cleaning M/C" node, whose name holds no "1").
    selectors = _selector_tokens(text)
    if selectors:
        picked = [node for node in matched if _node_has_selectors(node, selectors)]
        if picked:
            return _dedup(picked)
    return matched


def _dedup(nodes):
    out, seen = [], set()
    for node in nodes:
        if _key(node) not in seen:
            seen.add(_key(node))
            out.append(node)
    return out


def _line_code_score(query_code, line_code):
    """Similarity of two line codes, or 0.0.

    A line code is a fixed-length identifier, so a near code is one
    single-character substitution in a code of the SAME length
    (``CA02`` vs ``CA01``: one digit differs, difflib 0.75, below
    the 0.8 near-name threshold for stations / machines, which must
    not move). A code that gains or loses a character (``CA011``,
    ``XCA01``) may be a different line, so it scores 0 here; a
    shorter code (``A1B``) likewise. The score is 1 - 1/len, i.e.
    0.75 for a 4-character code, so a line suggestion always sorts
    after a station / machine suggestion (>= 0.8) in ``suggest``.
    """
    q = "".join(ch for ch in normalize(query_code) if ch.isalnum())
    c = "".join(ch for ch in normalize(line_code) if ch.isalnum())
    if len(q) < 4 or len(q) != len(c):
        return 0.0
    diffs = sum(1 for a, b in zip(q, c) if a != b)
    if diffs == 0:
        return 1.0
    if diffs == 1:
        return 1.0 - 1.0 / len(q)
    return 0.0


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
    # Line codes, from the KG index only (code + name + aliases of a
    # line node, compared by _line_code_score above). Fail open: a KG
    # with no line node, or an unreadable line entry, keeps the
    # station / machine suggestions as they were, never raises.
    try:
        for node in graph.nodes:
            if _ntype(node) != LINE:
                continue
            best = 0.0
            for name in _names(node):
                for qtok in qtoks:
                    best = max(best, _line_code_score(qtok, name))
            if best >= 0.75:
                scored.append((best, node))
    except Exception:
        pass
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
    # GS E672: the number rule also covers an exact (compact-substring)
    # match, where _text_matches never ran: a selector the matched group
    # does not carry must not create or keep a single. A match by code, or
    # a full name that is the query itself, is exact by definition, so the
    # rule skips it; a code is resolved through node_code, not through text.
    # Yield value: "ambiguous" with the whole matched group. giai_may
    # (dem_serial_service, KG loop) takes only status "single", so an
    # ambiguous result falls through to the catalogue branch, which lists
    # the group (many) instead of guessing one machine.
    number_mismatch = False
    if not node_code and text and matches:
        selectors = _selector_tokens(text)
        if selectors:
            query_norm = normalize(query)
            exact = any(str(n.get("code") or "").strip().upper() == query.strip().upper()
                        or any(normalize(name) == query_norm for name in _names(n))
                        for n in matches)
            if not exact:
                picked = [n for n in matches if _node_has_selectors(n, selectors)]
                if picked:
                    matches = picked
                else:
                    number_mismatch = True
    if line_code and len(matches) > 1:
        narrowed = [n for n in matches if str(n.get("code") or "").upper() == str(line_code).upper()
                     or (graph.line_ancestor(n) is not None and str(graph.line_ancestor(n).get("code") or "").upper() == str(line_code).upper())]
        if narrowed:
            matches = narrowed
    if number_mismatch and matches:
        pruned = _prune_descendants(graph, matches)
        return {"status": "ambiguous", "nodes": pruned, "stations": stations_of(index, pruned),
                "equipment": equipment_of(index, pruned), "suggestions": [], "parent": None, "query": query}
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


_CODE_LIKE = re.compile(r"^[A-Z]{2,5}-\d{2,4}-\d{2,5}$|^[A-Z]{2,5}\d{3,6}$", re.IGNORECASE)

_TYPE_MARKERS = None


def _type_markers():
    """Station / machine type names as (folded, stripped) token tuples,
    from the shared ``ten_loai`` section of ``config/mo_hinh_mien.yaml``
    (work_station and equipment_id, vi/en/ko). Cached; an unreadable
    file yields no markers, so extraction finds nothing (fail open).
    No word list lives in this module: the ontology data decides which
    words mark a typed station / machine name."""
    global _TYPE_MARKERS
    if _TYPE_MARKERS is None:
        names = []
        try:
            from app.yaml_chat import nap_chat as _nap_chat
            with open(Path(__file__).resolve().parents[1] / "config" / "mo_hinh_mien.yaml",
                      encoding="utf-8") as f:
                doc = _nap_chat(f)
            ten = (doc or {}).get("ten_loai") or {}
            for level in (STATION, EQUIPMENT):
                entry = ten.get(level) or {}
                for key in ("ten_vi", "ten_en", "ten_ko"):
                    for name in entry.get(key) or []:
                        names.append(str(name))
        except Exception:
            names = []
        markers = set()
        for name in names:
            words = [w for w in str(name).split() if w]
            folded = tuple(ten_chuan(w) for w in words)
            stripped = tuple(ten_chuan(w, strip_diacritics=True) for w in words)
            if folded and all(folded) and stripped and all(stripped):
                markers.add((folded, stripped))
        _TYPE_MARKERS = sorted(markers, key=lambda pair: len(pair[0]), reverse=True)
    return _TYPE_MARKERS


def _question_tokens(text):
    """One (folded, stripped) pair per word of the question text.
    Punctuation around a word is dropped; a code such as TMS-029-0001
    stays one token because only its edges are trimmed."""
    out = []
    for raw in str(text or "").split():
        tok = re.sub(r"^[^\w]+|[^\w]+$", "", raw, flags=re.UNICODE)
        if not tok:
            continue
        out.append((ten_chuan(tok), ten_chuan(tok, strip_diacritics=True)))
    return out


def _marker_len(tokens, pos, markers):
    """Length of the type-name marker starting at tokens[pos], or 0.
    A folded marker matches the folded form; a stripped marker only
    matches tokens that were already diacritic-free, so the question
    word for "how many" never poses as the word for "machine"."""
    best = 0
    for folded, stripped in markers:
        k = len(folded)
        if pos + k > len(tokens):
            continue
        if all(tokens[pos + j][0] == folded[j] for j in range(k)):
            best = max(best, k)
        elif all(tokens[pos + j][1] == stripped[j] and tokens[pos + j][1] == tokens[pos + j][0]
                 for j in range(k)):
            best = max(best, k)
    return best


def _contributes(word, nodes):
    """True when one typed word resembles a name of one of the nodes: a
    near word (>= 0.8, the suggest threshold) or a word inside the
    compact name, as in _text_matches. A trailing question word
    contributes to nothing, so it is trimmed from the typed name.
    (Named ``word``, not ``token``: this is a word of the question,
    not an auth token -- BAI 54 v5 Q3 only allows a token parameter
    to be passed down, never branched on.)"""
    if len(word) < 3:
        return False
    for node in nodes or []:
        for name in _names(node):
            if not name:
                continue
            if word in normalize(name).replace(" ", ""):
                return True
            for tok in _tokens(name):
                if len(tok) >= 3 and difflib.SequenceMatcher(None, word, tok).ratio() >= 0.8:
                    return True
    return False


def _marker_words(text):
    """Words after the first station / machine type marker, or None.

    The no-index half of extract_typed_name: the marker words come
    from the shared ontology (see _type_markers) and no KG index is
    read here, so a caller can decide whether loading the index is
    even worth it. None when no marker occurs, or when the marker is
    the last word, so no name can follow it (a bare "dung may"
    question types no station or machine at all).
    """
    tokens = _question_tokens(text)
    markers = _type_markers()
    if not tokens or not markers:
        return None
    for pos in range(len(tokens)):
        k = _marker_len(tokens, pos, markers)
        if not k:
            continue
        words = [tok[1] for tok in tokens[pos + k:pos + k + 5]]
        return words or None
    return None


def has_type_marker(text):
    """True when the text types a station / machine name after a type
    word (ontology marker with at least one word after it). No KG
    index is read: this is the marker scan alone, before the KG
    decides where the name ends."""
    return _marker_words(text) is not None


def extract_typed_name(text, index):
    """(typed name, explicit) named after a station / machine type word
    in the question text, or None when no such name is typed.

    The only place that reads a station / machine name out of question
    text: the marker words come from the shared ontology (see
    _type_markers), and which words belong to the name is decided by
    the KG itself -- the longest leading run that matches a node
    exactly, else the longest leading run whose every word contributes
    to a near name (so a near name keeps its words and trailing
    question words fall away, with no stop-word list). A code-like
    first word is explicit (an unresolved explicit value is "not in
    the catalogue"); a bare name is not. The marker scan itself needs
    no index (see _marker_words); only the name boundary below does.
    """
    words = _marker_words(text)
    if not words:
        return None
    graph = _Graph(index)
    if _CODE_LIKE.match(words[0]):
        return (words[0], True)
    for end in range(len(words), 0, -1):
        cand = " ".join(words[:end])
        if _exact_matches(graph, cand):
            return (cand, False)
    for end in range(len(words), 0, -1):
        cand = " ".join(words[:end])
        near = suggest(index, cand)
        if near and all(_contributes(w, near) for w in words[:end]):
            return (cand, False)
    return None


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


def lines_of(index):
    """Line nodes of the factory, sorted by code (the factory-lines listing)."""
    graph = _Graph(index)
    lines = [n for n in graph.nodes if _ntype(n) == LINE]
    return sorted(lines, key=lambda n: (str(n.get("code") or ""), str(n.get("name") or "")))


def stations_with_machines(index, stations):
    """[(station, [machine nodes placed at it])] for the given stations,
    sorted by station code. The grouping comes from the KG parent edges,
    not from a name table."""
    graph = _Graph(index)
    by_parent = {}
    for node in graph.nodes:
        if _ntype(node) != EQUIPMENT:
            continue
        parent = graph.parent.get(_key(node))
        if parent is not None:
            by_parent.setdefault(parent, []).append(node)
    out = []
    for station in _dedup(list(stations or [])):
        machines = sorted(by_parent.get(_key(station), []),
                          key=lambda n: (str(n.get("code") or ""), str(n.get("name") or "")))
        out.append((station, machines))
    out.sort(key=lambda pair: (str(pair[0].get("code") or ""), str(pair[0].get("name") or "")))
    return out


def line_ancestor_of(index, node):
    """Line ancestor of a node, or None (public wrapper over the graph)."""
    return _Graph(index).line_ancestor(node)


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
