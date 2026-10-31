# -*- coding: utf-8 -*-
"""Cross-review test for MUSE-43-G1-V2 (reviewer M3, package MUSE-R-43-G1-V2).

Behaviour test only: calls app.planner.node_resolver.resolve with the
section-7 contract (indexes = {factory code: one-factory index}, b = the
real mo_hinh_mien.nap_b() plus ontology khung.doi_tuong_loai) and indexes
whose names/codes/aliases/edges come from the repo fixture
tests/du_lieu/kg_gia_43.json (hand-written fake KG, FAC01 only here).
Expectations are hand-written from the design contract (design 4.3
section 2: one frame kind can map to several node types; the acceptance
contract pins vat_tu -> material | material_group) and from
mo_hinh_mien.ten_kg, which maps the level type material_master to the
KG node type material (equipment_id -> equipment, equipment_code ->
equipment_class). Two index shapes are exercised for materials:
  - KG shape: node types exactly as core.kg_node stores them
    (material / material_group), i.e. the fixture verbatim;
  - section-7 shape: node types are the level names of B
    (material_master / material_group).
A correct resolver must resolve material items in both shapes; the
other cases are controls that already pass on the reviewed code.

Run (from Backend, on the reviewed code):
  python3 tests/test_rv_43_G1_V2.py
Expected on MUSE-43-G1-V2 code: HONG - 6 loi / 10 ca (the vat_tu cases).
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def load_b():
    from app.dw import mo_hinh_mien
    import yaml
    b = mo_hinh_mien.nap_b()
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"),
              encoding="utf-8") as f:
        ontology = yaml.safe_load(f)
    b["doi_tuong_loai"] = ontology["khung"]["doi_tuong_loai"]
    return b


with open(os.path.join(HERE, "du_lieu", "kg_gia_43.json"), encoding="utf-8") as f:
    FIXTURE = json.load(f)

_LEVEL = {"equipment": "equipment_id", "equipment_class": "equipment_code",
          "material": "material_master"}


_KG = {v: k for k, v in _LEVEL.items()}


def _fac01_rows():
    # The fixture is either flat (rows carry "factory", KG type names) or
    # per factory ({code: {nodes, edges}}, B level type names, section 7).
    if "nodes" in FIXTURE:
        nodes = [n for n in FIXTURE["nodes"] if n.get("factory") == "FAC01"]
        edges = [e for e in FIXTURE["edges"] if e.get("factory") == "FAC01"]
    else:
        nodes, edges = FIXTURE["FAC01"]["nodes"], FIXTURE["FAC01"]["edges"]
    return nodes, edges


def build_index(level_names):
    mapping = _LEVEL if level_names else _KG
    nodes, edges = [], []
    src_nodes, src_edges = _fac01_rows()
    for n in src_nodes:
        n = dict(n)
        n["node_type"] = mapping.get(n["node_type"], n["node_type"])
        nodes.append(n)
    for e in src_edges:
        e = dict(e)
        e["src_type"] = mapping.get(e["src_type"], e["src_type"])
        e["dst_type"] = mapping.get(e["dst_type"], e["dst_type"])
        edges.append(e)
    return {"factory": "FAC01", "version": 1, "nodes": nodes, "edges": edges}


KG_INDEXES = {"FAC01": build_index(False)}
S7_INDEXES = {"FAC01": build_index(True)}
try:
    B = load_b()
    from app.planner.node_resolver import resolve
    ERR = None
except Exception as exc:  # noqa: BLE001
    B, resolve, ERR = None, None, "%s: %s" % (type(exc).__name__, exc)


def call(text, loai, indexes):
    if resolve is None:
        raise RuntimeError("resolver/B unavailable: %s" % ERR)
    return resolve([{"nguyen_van": text, "loai": loai}], indexes, "FAC01", B)


def leaf_set(entry):
    out = set()
    for lf in (entry or {}).get("leaves") or []:
        if isinstance(lf, dict):
            out.add((lf.get("node_type"), lf.get("node_id")))
    return out


def expect_resolved(name, text, loai, indexes, node_type, node_id, leaves):
    try:
        r = call(text, loai, indexes)
        got = [e for e in r.get("resolved") or [] if e.get("nguyen_van") == text]
        ok = (len(got) == 1 and got[0].get("node_type") == node_type
              and got[0].get("node_id") == node_id
              and leaf_set(got[0]) == set(leaves)
              and not r.get("ambiguous"))
        check(name, ok, r)
    except Exception as exc:  # noqa: BLE001
        check(name, False, "%s: %s" % (type(exc).__name__, exc))


# Controls (pass on the reviewed code; they prove the harness).
expect_resolved("control KG material leaf", "Lower Gasket", "vat_tu",
                KG_INDEXES, "material", 701, {("material", 701)})
expect_resolved("control S7 line A leaves", "Line A", "line", S7_INDEXES,
                "line", 101, {("equipment_id", 301), ("equipment_id", 302),
                              ("equipment_id", 321), ("equipment_id", 332)})
expect_resolved("control S7 Korean group alias", "에어리크", "may", S7_INDEXES,
                "equipment_group", 401, {("equipment_id", 301),
                                         ("equipment_id", 302)})
try:
    r = call("camera tester", "may", S7_INDEXES)
    amb = r.get("ambiguous") or []
    cand = {(c.get("node_type"), c.get("node_id"))
            for c in (amb[0].get("candidates") or [])} if amb else set()
    check("control S7 camera tester ambiguous",
          len(amb) == 1 and cand == {("equipment_id", 321),
                                     ("equipment_id", 322)}
          and not r.get("resolved"), r)
except Exception as exc:  # noqa: BLE001
    check("control S7 camera tester ambiguous", False,
          "%s: %s" % (type(exc).__name__, exc))

# Error 1 (THAT): vat_tu never reaches the material group, and in the
# section-7 shape it does not even reach the material leaf.
expect_resolved("vat_tu KG group", "Sealing Materials", "vat_tu", KG_INDEXES,
                "material_group", 702, {("material", 701)})
expect_resolved("vat_tu KG group with vi type name",
                "nhóm vật tư Sealing Materials", "vat_tu", KG_INDEXES,
                "material_group", 702, {("material", 701)})
expect_resolved("vat_tu S7 leaf", "Lower Gasket", "vat_tu", S7_INDEXES,
                "material_master", 701, {("material_master", 701)})
expect_resolved("vat_tu S7 group", "Sealing Materials", "vat_tu", S7_INDEXES,
                "material_group", 702, {("material_master", 701)})
expect_resolved("vat_tu S7 leaf with vi type name", "vật tư Lower Gasket",
                "vat_tu", S7_INDEXES, "material_master", 701,
                {("material_master", 701)})
expect_resolved("vat_tu S7 leaf with ko type name", "자재 Lower Gasket",
                "vat_tu", S7_INDEXES, "material_master", 701,
                {("material_master", 701)})

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
