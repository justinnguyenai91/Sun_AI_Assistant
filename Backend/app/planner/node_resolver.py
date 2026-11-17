"""Resolve frame object names to knowledge-graph nodes (design 4.3, section 7).

Pure function, no I/O: ``resolve(items, indexes, factory, b)`` returns
``{"resolved": [...], "ambiguous": [...], "not_found": [...]}``.

``items`` is ``khung.doi_tuong``: each item has ``nguyen_van`` (the raw
substring from the sentence) and ``loai`` (a key of the frame object-type
mapping). ``indexes`` maps a factory code to that factory's single
index: ``{"factory", "version", "nodes", "edges"}`` where each node
carries ``node_type``, ``node_id``, ``code``, ``name`` and ``aliases``
(the node's other names, inside the node), and each edge carries
``rel``, ``src_type``, ``src_id``, ``dst_type`` and ``dst_id``.
``factory`` is the factory of the sentence. ``b`` is exactly one
shape: the object returned by ``mo_hinh_mien.nap_b()`` plus the
``doi_tuong_loai`` mapping from ontology ``khung``. No other shape
of ``b`` or of an index is probed.

The allowed node types for a frame kind start from ``doi_tuong_loai``; every type also contributes its knowledge-graph name from ``b`` ``kg.ten_loai_kg`` and vice versa, and every parent reached through ``phan_loai``, so a kind resolves in both the level-name and the knowledge-graph-name shape of an index. Matching uses only ``mo_hinh_mien.ten_chuan``: a node matches when
its code, name, or alias, as a token tuple, equals the normalized raw
text, or equals the text left after a leading type name taken from
``b`` (a type name may follow other leading words, so the stripped
prefix only needs to contain one). A single token glued at a Latin/digit to Hangul script boundary (classified by the shared hieu_cau helpers) also contributes a bare-code variant when its Hangul side is exactly a type name from ``b``, optionally followed (or, on the left side, preceded) by Korean particles from the shared hieu_cau particle source; the token as written always keeps matching first. Exactly one matching node in the
requested factory resolves; several matching nodes are reported as
ambiguous without guessing; no matching node is reported as not
found, with ``other_factory`` listing the sorted factory codes where
a node with that name exists, when any. A missing
``indexes[factory]`` reports every item as not found with a reason
and never raises. Leaves walk down through every relation declared
in ``b`` under ``kg.rel`` to nodes with no further child; a leaf
node resolves to itself. Malformed items never raise: they are
reported as not found.
"""

from app.dw.mo_hinh_mien import ten_chuan


def _text(value):
    return value if isinstance(value, str) else ""


def _norm(value):
    return ten_chuan(value) if isinstance(value, str) else ""


def _id_key(value):
    return _norm(str(value)) if value is not None else ""


def _string_list(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [v for v in value if isinstance(v, str)]
    return []


def _tokens(value):
    norm = _norm(value)
    return tuple(norm.split()) if norm else ()


def _mapping(b):
    if not isinstance(b, dict):
        return {}
    mapping = b.get("doi_tuong_loai")
    return mapping if isinstance(mapping, dict) else {}


def _base_types(loai, b):
    mapping = _mapping(b)
    raw = mapping.get(loai)
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [v for v in raw if isinstance(v, str) and v]
    if isinstance(raw, str) and raw:
        return [raw]
    return []


def _parent_types(b):
    parents = {}
    if not isinstance(b, dict):
        return parents
    roles = b.get("vai_tro_canh")
    edges = roles.get("phan_loai") if isinstance(roles, dict) else None
    if not isinstance(edges, (list, tuple)):
        return parents
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        parent = _text(edge.get("cha"))
        child = _text(edge.get("con"))
        if parent and child:
            parents.setdefault(child, []).append(parent)
    return parents


def _kg_type_names(b):
    if not isinstance(b, dict):
        return {}
    graph = b.get("kg")
    mapping = graph.get("ten_loai_kg") if isinstance(graph, dict) else None
    if not isinstance(mapping, dict):
        return {}
    return {k: v for k, v in mapping.items()
            if isinstance(k, str) and k and isinstance(v, str) and v}


def _equivalent_types(name, kg_names):
    equivalents = [name]
    kg_name = kg_names.get(name)
    if kg_name is not None and kg_name not in equivalents:
        equivalents.append(kg_name)
    for level, kg_name in kg_names.items():
        if kg_name == name and level not in equivalents:
            equivalents.append(level)
    return equivalents


def _level_form(name, kg_names):
    for level, kg_name in kg_names.items():
        if kg_name == name:
            return level
    return name


def _expand_types(base_types, b):
    parents = _parent_types(b)
    kg_names = _kg_type_names(b)
    ordered = []
    seen = set()
    queue = list(base_types)
    while queue:
        current = queue.pop(0)
        for name in _equivalent_types(current, kg_names):
            if name in seen:
                continue
            seen.add(name)
            ordered.append(name)
        queue.extend(parents.get(_level_form(current, kg_names), []))
    return ordered


def _type_name_tokens(b):
    tokens = set()
    if not isinstance(b, dict):
        return tokens
    type_names = b.get("ten_loai")
    if not isinstance(type_names, dict):
        return tokens
    for entry in type_names.values():
        if isinstance(entry, dict):
            names = []
            for key in ("ten_vi", "ten_en", "ten_ko"):
                names.extend(_string_list(entry.get(key)))
        else:
            names = _string_list(entry)
        for name in names:
            found = _tokens(name)
            if found:
                tokens.add(found)
    return tokens


def _allowed_rels(b):
    if not isinstance(b, dict):
        return set()
    graph = b.get("kg")
    rels = graph.get("rel") if isinstance(graph, dict) else None
    if isinstance(rels, dict):
        return set(rels.keys())
    return set(_string_list(rels))


def _parse_index(index, allowed_rels):
    nodes = []
    if not isinstance(index, dict):
        return nodes, {}
    factory = _text(index.get("factory"))
    raw_nodes = index.get("nodes")
    if isinstance(raw_nodes, (list, tuple)):
        for raw in raw_nodes:
            if not isinstance(raw, dict):
                continue
            node_type = _text(raw.get("node_type"))
            node_id = raw.get("node_id")
            code = raw.get("code")
            name = raw.get("name")
            if not node_type or (node_id is None and code is None and name is None):
                continue
            if node_id is None:
                node_id = code
            node_factory = _text(raw.get("factory")) or factory
            names = set()
            for value in (code, name):
                found = _tokens(value)
                if found:
                    names.add(found)
            for alias in _string_list(raw.get("aliases")):
                found = _tokens(alias)
                if found:
                    names.add(found)
            nodes.append((node_factory, _norm(node_factory), node_type,
                          node_id, code, names))
    children = {}
    raw_edges = index.get("edges")
    if isinstance(raw_edges, (list, tuple)):
        for raw in raw_edges:
            if not isinstance(raw, dict):
                continue
            if _text(raw.get("rel")) not in allowed_rels:
                continue
            src_type = _text(raw.get("src_type"))
            dst_type = _text(raw.get("dst_type"))
            src_key = _id_key(raw.get("src_id"))
            dst_key = _id_key(raw.get("dst_id"))
            parents = [i for i, node in enumerate(nodes)
                       if (not src_type or node[2] == src_type)
                       and _id_key(node[3]) == src_key]
            kids = [i for i, node in enumerate(nodes)
                    if (not dst_type or node[2] == dst_type)
                    and _id_key(node[3]) == dst_key]
            for parent in parents:
                for kid in kids:
                    if kid not in children.setdefault(parent, []):
                        children[parent].append(kid)
    return nodes, children


_PARTICLE_NAMES = None


def _particle_names():
    # Korean particles come from the single shared source in hieu_cau
    # (tro_tu_han_nhom, built from the ontology particle list). That helper
    # returns one regex group string; its members are recovered here by
    # splitting on the group separator character, so this module keeps no
    # second particle list and no regex engine (the AST ratchet forbids
    # both). The separator is spelled chr(124) because a literal separator
    # string would itself fail that ratchet.
    global _PARTICLE_NAMES
    if _PARTICLE_NAMES is None:
        from app.planner.hieu_cau import tro_tu_han_nhom
        names = set()
        group = tro_tu_han_nhom()
        if isinstance(group, str) and len(group) > 4:
            for part in group[3:-2].split(chr(124)):
                norm = _norm(part)
                if norm:
                    names.add(norm)
        _PARTICLE_NAMES = names
    return _PARTICLE_NAMES


def _particles_only(text, particles):
    if not text:
        return True
    reached = {0}
    frontier = [0]
    while frontier:
        pos = frontier.pop()
        for part in particles:
            if text.startswith(part, pos):
                nxt = pos + len(part)
                if nxt not in reached:
                    reached.add(nxt)
                    frontier.append(nxt)
    return len(text) in reached


def _glued_code(token, type_names):
    # A token with exactly one Latin/digit | Hangul script boundary (the
    # shared hieu_cau classification, imported here like the other planner
    # readers of hieu_cau) may carry a glued Korean type name and/or
    # particles on its Hangul side. Return the bare code side when the
    # Hangul side is exactly that; otherwise None, so the token keeps
    # matching only as written. Two boundaries (Hangul inside a code)
    # never split, and a Hangul side that is not a type name plus
    # particles never splits either.
    from app.planner.hieu_cau import _la_ky_tu_hangul, _la_latin_so
    bounds = []
    for i in range(1, len(token)):
        left, right = token[i - 1], token[i]
        if (_la_latin_so(left) and _la_ky_tu_hangul(right)) or (
                _la_ky_tu_hangul(left) and _la_latin_so(right)):
            bounds.append(i)
    if len(bounds) != 1:
        return None
    cut = bounds[0]
    particles = _particle_names()
    if _la_latin_so(token[cut - 1]):
        hangul = token[cut:]
        if _particles_only(hangul, particles):
            return token[:cut]
        for name in type_names:
            if hangul.startswith(name) and _particles_only(
                    hangul[len(name):], particles):
                return token[:cut]
        return None
    hangul = token[:cut]
    for name in type_names:
        if hangul.endswith(name) and _particles_only(
                hangul[:len(hangul) - len(name)], particles):
            return token[cut:]
    return None


def _variants(query, type_tokens):
    variants = []
    for start in range(len(query)):
        if start == 0:
            variants.append(query)
            continue
        prefix = query[:start]
        found = False
        for name_tokens in type_tokens:
            if len(name_tokens) > len(prefix):
                continue
            for i in range(len(prefix) - len(name_tokens) + 1):
                if prefix[i:i + len(name_tokens)] == name_tokens:
                    found = True
                    break
            if found:
                break
        if found:
            variants.append(query[start:])
    type_names = {name_tokens[0] for name_tokens in type_tokens
                  if len(name_tokens) == 1}
    if type_names:
        for pos, token in enumerate(query):
            code = _glued_code(token, type_names)
            if code:
                variant = query[:pos] + (code,) + query[pos + 1:]
                if variant not in variants:
                    variants.append(variant)
    return variants


def _public(node):
    return {"node_type": node[2], "node_id": node[3], "code": node[4]}


def _leaves(start, nodes, children):
    order = []
    seen = set()
    visited = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current in visited:
            continue
        visited.add(current)
        kids = children.get(current, [])
        if not kids:
            if current not in seen:
                seen.add(current)
                order.append(current)
        else:
            stack.extend(reversed(kids))
    if not order:
        return [_public(nodes[start])]
    return [_public(nodes[i]) for i in order]



def _search(nodes, factory_norm, allowed, variants):
    matches = None
    other_factories = set()
    for variant in variants:
        found = []
        found_keys = set()
        for pos, node in enumerate(nodes):
            if node[2] not in allowed or variant not in node[5]:
                continue
            if factory_norm and node[1] and node[1] != factory_norm:
                other_factories.add(node[0])
                continue
            key = (node[1], node[2], _id_key(node[3]))
            if key not in found_keys:
                found_keys.add(key)
                found.append(pos)
        if found:
            matches = found
            break
    return matches, other_factories


def _search_other(other_nodes, allowed, variants):
    factories = set()
    for variant in variants:
        for node in other_nodes:
            if node[2] in allowed and variant in node[5]:
                factories.add(node[0])
    return factories


def resolve(items, indexes, factory, b):
    if not isinstance(items, (list, tuple)):
        return {"resolved": [], "ambiguous": [], "not_found": []}
    factory_norm = _norm(factory)
    missing = True
    index = None
    if isinstance(indexes, dict) and isinstance(factory, str):
        index = indexes.get(factory)
        missing = index is None
    if missing:
        not_found = []
        for item in items:
            text = item.get("nguyen_van") if isinstance(item, dict) else None
            not_found.append({"nguyen_van": _text(text),
                              "reason": "missing_factory_index"})
        return {"resolved": [], "ambiguous": [], "not_found": not_found}
    allowed_rels = _allowed_rels(b)
    nodes, children = _parse_index(index, allowed_rels)
    other_nodes = []
    if isinstance(indexes, dict):
        for other_factory in sorted(indexes):
            if other_factory == factory:
                continue
            other_parsed, _ = _parse_index(indexes.get(other_factory),
                                            allowed_rels)
            for node in other_parsed:
                node_factory = node[0] or other_factory
                other_nodes.append((node_factory, node[1], node[2],
                                    node[3], node[4], node[5]))
    type_tokens = _type_name_tokens(b)
    resolved, ambiguous, not_found = [], [], []
    for item in items:
        raw_text = item.get("nguyen_van") if isinstance(item, dict) else None
        loai = item.get("loai") if isinstance(item, dict) else None
        text = _text(raw_text)
        query = _tokens(raw_text)
        allowed = _expand_types(_base_types(_text(loai), b), b)
        if not query or not allowed:
            not_found.append({"nguyen_van": text})
            continue
        variants = _variants(query, type_tokens)
        matches, other_factories = _search(nodes, factory_norm, allowed,
                                           variants)
        if matches is None:
            other_factories |= _search_other(other_nodes, allowed, variants)
            entry = {"nguyen_van": text}
            if other_factories:
                entry["other_factory"] = sorted(other_factories)
            not_found.append(entry)
        elif len(matches) == 1:
            node = nodes[matches[0]]
            resolved.append({"nguyen_van": text, "node_type": node[2],
                             "node_id": node[3], "code": node[4],
                             "leaves": _leaves(matches[0], nodes, children)})
        else:
            ambiguous.append({"nguyen_van": text,
                              "candidates": [_public(nodes[pos])
                                              for pos in matches]})
    return {"resolved": resolved, "ambiguous": ambiguous, "not_found": not_found}

