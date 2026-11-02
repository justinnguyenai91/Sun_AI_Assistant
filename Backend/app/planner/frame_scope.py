"""Tier 2 frame scope (design 5.1 section 3.2): pure function over a tier 1 frame.

check(metrics, nodes, b, loc_theo_cap) decides, for each metric and each
resolved node, whether the metric can be read at that node and how:
direct, api_filter, row_filter, rollup, blocked, or unknown.

The level order comes only from the containment edges of B
(vai_tro_canh.chua) plus the classification edges (vai_tro_canh.phan_loai,
which map a classification level to the contained level of its children)
and the knowledge-graph spelling map (kg.ten_loai_kg). No level name
and no metric name appears in this module: every string constant is a
contract key or a structural config key (see the ratchet in
tests/test_51_frame_scope.py).

Nodes are the resolved entries of node_resolver.resolve: each carries
node_type and node_id, and may carry ancestors, a list of
{node_type, node_id} nearest first, so a row_filter run can name the
ancestor node it is filtered through. Without ancestors the run still
names via_level from the containment chain, with via_node_id None.

Result shape: runs is one entry per (metric, node) that can be read,
blocked one entry per (metric, node) that cannot, unknown one entry
per metric with no level information. A metric with no node at all
yields one run for the whole branch, with node_id None.
"""


def _to_level(raw, kg_map, class_map):
    """Map a node type spelling to a B level: KG spelling first, then a
    classification level to its contained level, else the spelling itself."""
    if not isinstance(raw, str):
        return None
    if raw in kg_map:
        return kg_map[raw]
    if raw in class_map:
        return class_map[raw]
    return raw


def _chains(edges):
    """Containment edges -> (parent map, set of levels on a chain)."""
    parent = {}
    levels = set()
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        cha = edge.get("cha")
        con = edge.get("con")
        if isinstance(cha, str) and isinstance(con, str):
            parent[con] = cha
            levels.add(cha)
            levels.add(con)
    return parent, levels


def _chain(level, parent):
    """Ancestor chain of a level, root first; empty when off-chain."""
    if level is None:
        return []
    chain = []
    seen = set()
    current = level
    while isinstance(current, str) and current not in seen:
        seen.add(current)
        chain.append(current)
        current = parent.get(current)
    chain.reverse()
    return chain


def _class_map(edges, levels):
    """Classification levels -> the single contained level reached by
    following classification edges, when exactly one exists."""
    children = {}
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        cha = edge.get("cha")
        con = edge.get("con")
        if isinstance(cha, str) and isinstance(con, str):
            children.setdefault(cha, []).append(con)
    mapping = {}
    for start in children:
        found = set()
        stack = list(children.get(start) or [])
        seen = set()
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            if current in levels:
                found.add(current)
            else:
                stack.extend(children.get(current) or [])
        if len(found) == 1:
            mapping[start] = next(iter(found))
    return mapping


def _metric_item(chi_so, metric):
    """The B item whose metrics list holds the metric, else None."""
    for item, spec in chi_so.items():
        if isinstance(spec, dict) and metric in (spec.get("metrics") or []):
            return spec
    return None


def _api_ancestor(node, chain, api, kg_map, class_map):
    """Nearest api ancestor of a node: from its supplied ancestors first
    (so via_node_id is known), else from its containment chain."""
    if isinstance(node, dict):
        ancestors = node.get("ancestors")
        if isinstance(ancestors, list):
            for entry in ancestors:
                if not isinstance(entry, dict):
                    continue
                level = _to_level(entry.get("node_type"), kg_map, class_map)
                if level in api:
                    return level, entry.get("node_id")
    for level in reversed(chain[:-1]):
        if level in api:
            return level, None
    return None, None


def check(metrics, nodes, b, loc_theo_cap=None):
    """Decide runs / blocked / unknown for metrics at nodes, from B only."""
    if not isinstance(b, dict) or not isinstance(metrics, (list, tuple)) or not isinstance(nodes, (list, tuple)):
        raise ValueError("invalid_frame_scope_input")
    chi_so = b.get("chi_so")
    if not isinstance(chi_so, dict):
        chi_so = {}
    vai = b.get("vai_tro_canh")
    if not isinstance(vai, dict):
        vai = {}
    chua = vai.get("chua")
    if not isinstance(chua, list):
        chua = []
    phan = vai.get("phan_loai")
    if not isinstance(phan, list):
        phan = []
    kg = b.get("kg")
    if not isinstance(kg, dict):
        kg = {}
    ten_loai_kg = kg.get("ten_loai_kg")
    if not isinstance(ten_loai_kg, dict):
        ten_loai_kg = {}
    kg_map = {}
    for level, spelling in ten_loai_kg.items():
        if isinstance(level, str) and isinstance(spelling, str):
            kg_map[spelling] = level
    parent, levels = _chains(chua)
    class_map = _class_map(phan, levels)
    loc = {}
    if isinstance(loc_theo_cap, dict):
        for key, value in loc_theo_cap.items():
            if value is not None and isinstance(key, str):
                loc[_to_level(key, kg_map, class_map)] = value
    seen = set()
    ordered = []
    for metric in metrics:
        if isinstance(metric, str) and metric not in seen:
            seen.add(metric)
            ordered.append(metric)
    runs = []
    blocked = []
    unknown = []
    for metric in ordered:
        spec = _metric_item(chi_so, metric)
        lowest = []
        if spec is not None:
            raw_lowest = spec.get("cap_thap_nhat")
            if isinstance(raw_lowest, list):
                lowest = [x for x in raw_lowest if isinstance(x, str)]
        if spec is None or not lowest:
            unknown.append({"metric": metric, "reason": "no_level_info"})
            continue
        api = set(x for x in (spec.get("cap_loc_api") or []) if isinstance(x, str))
        if not nodes:
            root = None
            deepest = -1
            for candidate in lowest:
                chain = _chain(candidate, parent)
                if chain and len(chain) > deepest:
                    deepest = len(chain)
                    root = chain[0]
            runs.append({"metric": metric, "node_id": None, "level": root if root is not None else lowest[0], "mode": "direct"})
            continue
        for node in nodes:
            if not isinstance(node, dict):
                continue
            level = _to_level(node.get("node_type"), kg_map, class_map)
            node_id = node.get("node_id")
            if level not in levels:
                blocked.append({"metric": metric, "node_id": node_id, "level": level, "reason": "not_on_branch", "lowest": list(lowest)})
                continue
            chain = _chain(level, parent)
            root = chain[0] if chain else None
            same_branch = []
            for candidate in lowest:
                candidate_chain = _chain(candidate, parent)
                if candidate_chain and candidate_chain[0] == root:
                    same_branch.append(candidate)
            if not same_branch:
                blocked.append({"metric": metric, "node_id": node_id, "level": level, "reason": "not_on_branch", "lowest": list(lowest)})
                continue
            if level in same_branch:
                if level in api:
                    runs.append({"metric": metric, "node_id": node_id, "level": level, "mode": "api_filter"})
                else:
                    via_level, via_node_id = _api_ancestor(node, chain, api, kg_map, class_map)
                    if via_level is not None:
                        entry = {"metric": metric, "node_id": node_id, "level": level, "mode": "row_filter", "via_level": via_level, "via_node_id": via_node_id}
                        runs.append(entry)
                    else:
                        runs.append({"metric": metric, "node_id": node_id, "level": level, "mode": "direct"})
                continue
            if any(candidate in chain for candidate in same_branch):
                blocked.append({"metric": metric, "node_id": node_id, "level": level, "reason": "below_lowest_level", "lowest": list(lowest)})
                continue
            if any(level in _chain(candidate, parent) for candidate in same_branch):
                if level in api:
                    runs.append({"metric": metric, "node_id": node_id, "level": level, "mode": "api_filter"})
                elif level == root or level in loc:
                    runs.append({"metric": metric, "node_id": node_id, "level": level, "mode": "direct"})
                else:
                    runs.append({"metric": metric, "node_id": node_id, "level": level, "mode": "rollup"})
                continue
            blocked.append({"metric": metric, "node_id": node_id, "level": level, "reason": "not_on_branch", "lowest": list(lowest)})
    return {"runs": runs, "blocked": blocked, "unknown": unknown}
