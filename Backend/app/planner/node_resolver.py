"""Resolve frame object names to knowledge-graph nodes (design 4.3, section 2).

Pure function, no I/O: ``resolve(items, index, factory, b)`` returns
``{"resolved": [...], "ambiguous": [...], "not_found": [...]}``.

``items`` is ``khung.doi_tuong``: each item has ``nguyen_van`` (the raw
substring from the sentence) and ``loai`` (a key of the frame object-type
mapping). ``factory`` is the factory of the sentence. ``b`` is the
hand-written model: it carries the object-type mapping under
``doi_tuong_loai`` (directly, or under ``khung`` / ``ontology``), the
type names under ``ten_loai`` (each type maps to ``ten_vi`` / ``ten_en``
/ ``ten_ko`` lists), the classification edges under
``vai_tro_canh.phan_loai``, and the table-to-graph type mapping under
``kg.ten_loai_kg``. Every mapping comes from configuration; this module
holds no name table of its own.

``index`` is the loaded graph index (design 4.3, section 3):

- ``nodes``: ``{"factory", "node_type", "node_id", "code", "name"}``
  entries, optionally with an ``aliases`` list of other names for the
  node. Nodes without a factory inherit the requested factory.
- ``edges``: ``{"src_id", "dst_id", "rel"}`` entries. ``rel`` is
  ``chua`` or ``phan_loai`` (edges without a relation are treated as
  ``chua``); other relations do not expand leaves.
- ``aliases``: ``{"factory", "node_id", "alias"}`` entries, or a mapping
  from node id to alias names. Aliases are matched per factory.

Matching uses only ``mo_hinh_mien.ten_chuan``: a node matches when its
code, name, or alias equals the normalized raw text, or equals the
text left after a leading type name from ``b`` (a type name may follow
other leading words, so the stripped prefix only needs to contain one).
The longest matching variant wins. Exactly one matching node in the
requested factory resolves; several matching nodes are reported as
ambiguous without guessing; no matching node is reported as not found,
with ``other_factory`` listing the factories where a node with that
name exists, when any. A group or class node resolves to the leaf
nodes reachable from it through the index edges; a leaf node resolves
to itself. Malformed items never raise: they are reported as not
found.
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


def _mapping(b):
    if not isinstance(b, dict):
        return {}
    if isinstance(b.get("doi_tuong_loai"), dict):
        return b["doi_tuong_loai"]
    for parent in ("khung", "ontology"):
        inner = b.get(parent)
        if isinstance(inner, dict) and isinstance(inner.get("doi_tuong_loai"), dict):
            return inner["doi_tuong_loai"]
    return {}


def _kg_type_map(b):
    if not isinstance(b, dict):
        return {}
    kg = b.get("kg")
    if isinstance(kg, dict) and isinstance(kg.get("ten_loai_kg"), dict):
        return kg["ten_loai_kg"]
    if isinstance(b.get("ten_loai_kg"), dict):
        return b["ten_loai_kg"]
    return {}


def _to_kg_type(value, kg_map):
    return kg_map.get(value, value)


def _base_types(loai, b, index_types):
    mapping = _mapping(b)
    kg_map = _kg_type_map(b)
    if loai in mapping:
        raw = mapping[loai]
        if raw is None:
            return []
        if isinstance(raw, (list, tuple)):
            return [_to_kg_type(v, kg_map) for v in raw if isinstance(v, str) and v]
        if isinstance(raw, str) and raw:
            return [_to_kg_type(raw, kg_map)]
        return []
    if loai in kg_map:
        return [kg_map[loai]]
    if loai in kg_map.values():
        return [loai]
    ten_loai = b.get("ten_loai") if isinstance(b, dict) else None
    if isinstance(ten_loai, dict) and loai in ten_loai:
        return [_to_kg_type(loai, kg_map)]
    if loai in index_types:
        return [loai]
    return []


def _expand_types(base_types, b):
    kg_map = _kg_type_map(b)
    parents = {}
    vai = b.get("vai_tro_canh") if isinstance(b, dict) else None
    edges = vai.get("phan_loai") if isinstance(vai, dict) else None
    if isinstance(edges, (list, tuple)):
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            parent = _to_kg_type(_text(edge.get("cha")), kg_map)
            child = _to_kg_type(_text(edge.get("con")), kg_map)
            if parent and child:
                parents.setdefault(child, []).append(parent)
    ordered = []
    seen = set()
    queue = list(base_types)
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        ordered.append(current)
        queue.extend(parents.get(current, []))
    return ordered


def _type_name_tokens(b):
    tokens = set()
    ten_loai = b.get("ten_loai") if isinstance(b, dict) else None
    if isinstance(ten_loai, dict):
        for entry in ten_loai.values():
            if isinstance(entry, dict):
                names = []
                for key in ("ten_vi", "ten_en", "ten_ko"):
                    names.extend(_string_list(entry.get(key)))
            else:
                names = _string_list(entry)
            for name in names:
                norm = _norm(name)
                if norm:
                    tokens.add(tuple(norm.split()))
    if isinstance(b, dict):
        for name in _string_list(b.get("type_names")):
            norm = _norm(name)
            if norm:
                tokens.add(tuple(norm.split()))
    return tokens


def _parse_index(index, default_factory):
    nodes = []
    alias_by_id = {}
    if isinstance(index, dict):
        raw_nodes = index.get("nodes")
        raw_edges = index.get("edges")
        raw_aliases = index.get("aliases")
        index_factory = _text(index.get("factory"))
    elif isinstance(index, (list, tuple)):
        raw_nodes, raw_edges, raw_aliases, index_factory = index, [], [], ""
    else:
        raw_nodes, raw_edges, raw_aliases, index_factory = [], [], [], ""
    if isinstance(raw_aliases, dict):
        for node_id, names in raw_aliases.items():
            alias_by_id.setdefault(_id_key(node_id), []).extend(_string_list(names))
    elif isinstance(raw_aliases, (list, tuple)):
        for entry in raw_aliases:
            if not isinstance(entry, dict):
                continue
            node_id = entry.get("node_id")
            if node_id is None:
                node_id = entry.get("id")
            names = _string_list(entry.get("alias"))
            names.extend(_string_list(entry.get("name")))
            names.extend(_string_list(entry.get("aliases")))
            if node_id is not None and names:
                alias_by_id.setdefault(_id_key(node_id), []).extend(names)
    if isinstance(raw_nodes, (list, tuple)):
        for raw in raw_nodes:
            if not isinstance(raw, dict):
                continue
            node_type = _text(raw.get("node_type")) or _text(raw.get("type"))
            node_id = raw.get("node_id")
            if node_id is None:
                node_id = raw.get("id")
            code = raw.get("code")
            if code is None:
                code = raw.get("ma")
            name = raw.get("name")
            if name is None:
                name = raw.get("ten")
            if not node_type or (node_id is None and code is None and name is None):
                continue
            if node_id is None:
                node_id = code
            factory = _text(raw.get("factory")) or index_factory or default_factory
            names = set()
            for value in (code, name):
                norm = _norm(value)
                if norm:
                    names.add(norm)
            for alias in _string_list(raw.get("aliases")):
                norm = _norm(alias)
                if norm:
                    names.add(norm)
            for alias in alias_by_id.get(_id_key(node_id), []):
                norm = _norm(alias)
                if norm:
                    names.add(norm)
            nodes.append({"factory": factory, "factory_norm": _norm(factory),
                          "node_type": node_type, "node_id": node_id,
                          "code": code, "names": names})
    children = {}
    if isinstance(raw_edges, (list, tuple)):
        for raw in raw_edges:
            if not isinstance(raw, dict):
                continue
            rel = _norm(raw.get("rel")) or _norm(raw.get("vai"))
            if rel and rel not in ("chua", "phan_loai"):
                continue
            src = raw.get("src_id")
            if src is None:
                src = raw.get("src")
            if src is None:
                src = raw.get("cha")
            if src is None:
                src = raw.get("parent")
            if src is None:
                src = raw.get("source")
            dst = raw.get("dst_id")
            if dst is None:
                dst = raw.get("dst")
            if dst is None:
                dst = raw.get("con")
            if dst is None:
                dst = raw.get("child")
            if dst is None:
                dst = raw.get("target")
            if src is None or dst is None:
                continue
            src_type = _text(raw.get("src_type"))
            dst_type = _text(raw.get("dst_type"))
            edge_factory = _norm(raw.get("factory"))
            src_key, dst_key = _id_key(src), _id_key(dst)
            parents = [i for i, node in enumerate(nodes)
                       if _id_key(node["node_id"]) == src_key
                       and (not src_type or node["node_type"] == src_type)
                       and (not edge_factory or node["factory_norm"] == edge_factory)]
            kids = [i for i, node in enumerate(nodes)
                    if _id_key(node["node_id"]) == dst_key
                    and (not dst_type or node["node_type"] == dst_type)
                    and (not edge_factory or node["factory_norm"] == edge_factory)]
            for parent in parents:
                for kid in kids:
                    if nodes[parent]["factory_norm"] and nodes[kid]["factory_norm"] \
                            and nodes[parent]["factory_norm"] != nodes[kid]["factory_norm"]:
                        continue
                    if kid not in children.setdefault(parent, []):
                        children[parent].append(kid)
    return nodes, children


def _variants(query, type_tokens):
    tokens = query.split()
    variants = []
    for start in range(len(tokens)):
        if start == 0:
            variants.append(query)
            continue
        prefix = tokens[:start]
        found = False
        for name_tokens in type_tokens:
            if len(name_tokens) > len(prefix):
                continue
            for i in range(len(prefix) - len(name_tokens) + 1):
                if prefix[i:i + len(name_tokens)] == list(name_tokens):
                    found = True
                    break
            if found:
                break
        if found:
            variants.append(" ".join(tokens[start:]))
    return variants


def _public(node):
    return {"node_type": node["node_type"], "node_id": node["node_id"],
            "code": node["code"]}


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


def resolve(items, index, factory, b):
    factory_norm = _norm(factory)
    nodes, children = _parse_index(index, _text(factory))
    index_types = {node["node_type"] for node in nodes}
    type_tokens = _type_name_tokens(b)
    resolved, ambiguous, not_found = [], [], []
    if not isinstance(items, (list, tuple)):
        items = []
    for item in items:
        raw_text = item.get("nguyen_van") if isinstance(item, dict) else None
        loai = item.get("loai") if isinstance(item, dict) else None
        text = raw_text if isinstance(raw_text, str) else ""
        query = _norm(text)
        allowed = _expand_types(_base_types(_norm(loai), b, index_types), b)
        if not query or not allowed:
            not_found.append({"nguyen_van": text})
            continue
        matches = None
        other_factories = set()
        for variant in _variants(query, type_tokens):
            found = []
            found_keys = set()
            for pos, node in enumerate(nodes):
                if node["node_type"] not in allowed or variant not in node["names"]:
                    continue
                if factory_norm and node["factory_norm"] \
                        and node["factory_norm"] != factory_norm:
                    other_factories.add(node["factory"])
                    continue
                key = (node["factory_norm"], node["node_type"], _id_key(node["node_id"]))
                if key not in found_keys:
                    found_keys.add(key)
                    found.append(pos)
            if found:
                matches = found
                break
        if matches is None:
            entry = {"nguyen_van": text}
            if other_factories:
                entry["other_factory"] = sorted(other_factories, key=_norm)
            not_found.append(entry)
        elif len(matches) == 1:
            node = nodes[matches[0]]
            resolved.append({"nguyen_van": text, "node_type": node["node_type"],
                             "node_id": node["node_id"], "code": node["code"],
                             "leaves": _leaves(matches[0], nodes, children)})
        else:
            ambiguous.append({"nguyen_van": text,
                              "candidates": [_public(nodes[pos]) for pos in matches]})
    return {"resolved": resolved, "ambiguous": ambiguous, "not_found": not_found}
