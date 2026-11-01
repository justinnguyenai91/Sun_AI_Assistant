# -*- coding: utf-8 -*-
"""Cross-review test for MUSE-43-G1-V3 (reviewer M2).
Behaviour test only: calls app.planner.node_resolver.resolve with the
section-7 contract (indexes = {factory code: one-factory index}, b = the
real mo_hinh_mien.nap_b() plus ontology khung.doi_tuong_loai) and indexes
whose names/codes/aliases/edges come from the repo fixture
tests/du_lieu/kg_gia_43.json (FAC01 only here). Expectations are
hand-written from the design contract (section 2: one frame kind can map
to several node types; the acceptance contract pins the missing-factory
reason missing_factory_index) and from mo_hinh_mien.ten_kg, which maps
the level type equipment_id to equipment, equipment_code to
equipment_class and material_master to material. Two index shapes:
KG shape (equipment / equipment_class / material) and section-7 shape
(equipment_id / equipment_code / material_master). These cases are new:
none of them is listed in kem/XONG-43-G1-V3.txt (the article lists only
the allowed-type sets, not these sentences).
Run (from Backend): python3 tests/test_rv_43_G1_V3.py
Expected on MUSE-43-G1-V3 code: DAT - 0 loi / 14 ca.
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


def build_index(level_names):
    mapping = _LEVEL if level_names else _KG
    nodes, edges = [], []
    for n in FIXTURE["FAC01"]["nodes"]:
        n = dict(n)
        n["node_type"] = mapping.get(n["node_type"], n["node_type"])
        nodes.append(n)
    for e in FIXTURE["FAC01"]["edges"]:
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
# loai_may: base type has a KG name and a parent group.
expect_resolved("loai_may KG class", "Air Leak Tester", "loai_may", KG_INDEXES, "equipment_class", 411, {("equipment", 301), ("equipment", 302)})
expect_resolved("loai_may S7 code", "Air Leak Tester", "loai_may", S7_INDEXES, "equipment_code", 411, {("equipment_id", 301), ("equipment_id", 302)})
expect_resolved("loai_may S7 vi type name", "loại máy Air Leak Tester", "loai_may", S7_INDEXES, "equipment_code", 411, {("equipment_id", 301), ("equipment_id", 302)})
# may: base type has a KG name and climbs code -> group.
expect_resolved("may KG leaf", "Air Leak Tester 1", "may", KG_INDEXES, "equipment", 301, {("equipment", 301)})
expect_resolved("may KG group alias", "air leak machines", "may", KG_INDEXES, "equipment_group", 401, {("equipment", 301), ("equipment", 302)})
# nhom_may: no KG name of its own, same type in both shapes.
expect_resolved("nhom_may KG group", "Tester Group", "nhom_may", KG_INDEXES, "equipment_group", 402, {("equipment", 311), ("equipment", 312)})
expect_resolved("nhom_may S7 vi type name", "nhóm máy Tester Group", "nhom_may", S7_INDEXES, "equipment_group", 402, {("equipment_id", 311), ("equipment_id", 312)})
# vat_tu: group in both shapes, with ko/vi type names (new sentences).
expect_resolved("vat_tu KG group ko type name", "자재 Sealing Materials", "vat_tu", KG_INDEXES, "material_group", 702, {("material", 701)})
expect_resolved("vat_tu S7 group vi type name", "vật tư Sealing Materials", "vat_tu", S7_INDEXES, "material_group", 702, {("material_master", 701)})
# Kinds without a KG name must be unchanged.
expect_resolved("tram S7 station", "Station A1", "tram", S7_INDEXES, "work_station", 201, {("equipment_id", 301), ("equipment_id", 321)})
expect_resolved("kho S7 warehouse", "Kho Chính", "kho", S7_INDEXES, "stock", 601, {("bin", 621), ("bin", 622), ("bin", 623)})
expect_resolved("khu S7 zone", "Zone B", "khu", S7_INDEXES, "zone", 612, {("bin", 623)})
expect_resolved("cong_doan S7 process", "Process A", "cong_doan", S7_INDEXES, "process", 110, {("equipment_id", 301), ("equipment_id", 321), ("equipment_id", 302), ("equipment_id", 332)})
# Missing factory index must keep the acceptance reason.
try:
    r = resolve([{"nguyen_van": "Line A", "loai": "line"}], {}, "FAC01", B)
    check("missing factory index reason", r.get("not_found") == [{"nguyen_van": "Line A", "reason": "missing_factory_index"}], r)
except Exception as exc:  # noqa: BLE001
    check("missing factory index reason", False, "%s: %s" % (type(exc).__name__, exc))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

