"""MUSE-43-G1 — resolve frame object names to KG nodes (design 4.3, section 2).

Hand-written small fake index (FAC01 + DJVN1): equipment group / class /
leaf, lines A / B / C, shifts 1 / 2 / 3, stock -> zone -> bins, aliases,
a duplicate name inside one factory, and a line that exists only in
DJVN1. Expectations come from the design contract, not from the code
under test. The group-leaves, ambiguous, and other-factory checks are
the mutation-sensitive ones: returning the node itself as leaves,
picking the first candidate, or switching factory must turn them red.

Run: cd Backend && python tests/test_node_resolver.py
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
from app.planner.node_resolver import resolve  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def _names(vi, en, ko):
    return {"ten_vi": vi, "ten_en": en, "ten_ko": ko}


B = {
    "doi_tuong_loai": {"may": "equipment", "line": "line", "ca": "shift_info",
                      "kho": "stock", "khu": "zone", "bin": "bin"},
    "ten_loai": {
        "equipment_id": _names(["máy", "thiết bị"], ["machine", "equipment"],
                               ["설비", "장비"]),
        "equipment_group": _names(["nhóm máy"], ["equipment group"], ["설비그룹"]),
        "equipment_code": _names(["loại máy"], ["equipment model"], ["설비모델"]),
        "line": _names(["line", "dây chuyền"], ["line"], ["라인"]),
        "shift_info": _names(["ca"], ["shift"], ["근무조", "교대"]),
        "stock": _names(["kho"], ["storage"], ["창고"]),
        "zone": _names(["khu"], ["zone"], ["구역"]),
        "bin": _names(["ô", "bin"], ["bin"], ["빈"]),
    },
    "vai_tro_canh": {"phan_loai": [{"cha": "equipment_group", "con": "equipment_code"},
                                  {"cha": "equipment_code", "con": "equipment_id"}]},
    "kg": {"ten_loai_kg": {"equipment_id": "equipment",
                           "equipment_code": "equipment_class"}},
}


def _node(factory, node_type, node_id, code, name):
    return {"factory": factory, "node_type": node_type, "node_id": node_id,
            "code": code, "name": name}


INDEX = {
    "nodes": [
        _node("FAC01", "equipment_group", 1, "AIR", "air leak"),
        _node("FAC01", "equipment_class", 2, "AIR-T", "air leak tester"),
        _node("FAC01", "equipment", 3, "AL01", "air leak 1"),
        _node("FAC01", "equipment", 5, "T1", "tester"),
        _node("FAC01", "equipment", 6, "T2", "tester"),
        _node("FAC01", "line", 10, "A", "A"),
        _node("FAC01", "line", 11, "B", "B"),
        _node("FAC01", "line", 12, "C", "C"),
        _node("DJVN1", "line", 10, "A", "A"),
        _node("DJVN1", "line", 13, "D", "D"),
        _node("FAC01", "shift_info", 20, "1", None),
        _node("FAC01", "shift_info", 21, "2", None),
        _node("FAC01", "shift_info", 22, "3", None),
        _node("FAC01", "stock", 30, "WH1", "WH1"),
        _node("FAC01", "zone", 31, "Z1", "Z1"),
        _node("FAC01", "bin", 32, "X", "X"),
        _node("FAC01", "bin", 33, "Y", "Y"),
    ],
    "edges": [
        {"src_id": 1, "dst_id": 2, "rel": "phan_loai"},
        {"src_id": 2, "dst_id": 3, "rel": "phan_loai"},
        {"src_id": 30, "dst_id": 31, "rel": "chua"},
        {"src_id": 31, "dst_id": 32, "rel": "chua"},
        {"src_id": 31, "dst_id": 33, "rel": "chua"},
    ],
    "aliases": [{"factory": "FAC01", "node_id": 3, "alias": "air leak one"}],
}


def _resolved(result, text):
    return [r for r in result["resolved"] if r["nguyen_van"] == text]


def _not_found(result, text):
    return [r for r in result["not_found"] if r["nguyen_van"] == text]


# Group / class / leaf, with leaves expanded through the index edges.
r = resolve([{"nguyen_van": "các máy air leak", "loai": "may"}], INDEX, "FAC01", B)
check("group resolves to equipment_group", len(_resolved(r, "các máy air leak")) == 1
      and _resolved(r, "các máy air leak")[0]["node_type"] == "equipment_group"
      and _resolved(r, "các máy air leak")[0]["node_id"] == 1, r)
check("group leaves are the leaf equipment only",
      _resolved(r, "các máy air leak")[0]["leaves"] == [
          {"node_type": "equipment", "node_id": 3, "code": "AL01"}], r)
r = resolve([{"nguyen_van": "loại máy air leak tester", "loai": "may"}], INDEX, "FAC01", B)
check("class resolves and leaves are the leaf equipment",
      len(_resolved(r, "loại máy air leak tester")) == 1
      and _resolved(r, "loại máy air leak tester")[0]["node_type"] == "equipment_class"
      and _resolved(r, "loại máy air leak tester")[0]["leaves"] == [
          {"node_type": "equipment", "node_id": 3, "code": "AL01"}], r)
r = resolve([{"nguyen_van": "máy air leak 1", "loai": "may"}], INDEX, "FAC01", B)
check("leaf resolves to itself as its only leaf",
      len(_resolved(r, "máy air leak 1")) == 1
      and _resolved(r, "máy air leak 1")[0]["leaves"] == [
          {"node_type": "equipment", "node_id": 3, "code": "AL01"}], r)

# Lines, shifts, stock -> zone -> bins, in three languages.
r = resolve([{"nguyen_van": "line A", "loai": "line"},
             {"nguyen_van": "LINE B", "loai": "line"},
             {"nguyen_van": "라인 C", "loai": "line"},
             {"nguyen_van": "ca 1", "loai": "ca"},
             {"nguyen_van": "근무조 3", "loai": "ca"},
             {"nguyen_van": "kho WH1", "loai": "kho"},
             {"nguyen_van": "khu Z1", "loai": "khu"},
             {"nguyen_van": "bin X", "loai": "bin"}], INDEX, "FAC01", B)
check("line A resolves in FAC01", len(_resolved(r, "line A")) == 1
      and _resolved(r, "line A")[0]["node_id"] == 10, r)
check("upper-case line B resolves", len(_resolved(r, "LINE B")) == 1
      and _resolved(r, "LINE B")[0]["node_id"] == 11, r)
check("Korean line resolves", len(_resolved(r, "라인 C")) == 1
      and _resolved(r, "라인 C")[0]["node_id"] == 12, r)
check("shift 1 resolves by code", len(_resolved(r, "ca 1")) == 1
      and _resolved(r, "ca 1")[0]["node_type"] == "shift_info"
      and _resolved(r, "ca 1")[0]["node_id"] == 20, r)
check("Korean shift 3 resolves by code", len(_resolved(r, "근무조 3")) == 1
      and _resolved(r, "근무조 3")[0]["node_id"] == 22, r)
check("stock leaves are both bins",
      _resolved(r, "kho WH1")[0]["leaves"] == [
          {"node_type": "bin", "node_id": 32, "code": "X"},
          {"node_type": "bin", "node_id": 33, "code": "Y"}], r)
check("zone leaves are both bins",
      _resolved(r, "khu Z1")[0]["leaves"] == [
          {"node_type": "bin", "node_id": 32, "code": "X"},
          {"node_type": "bin", "node_id": 33, "code": "Y"}], r)
check("bin leaf resolves to itself",
      _resolved(r, "bin X")[0]["leaves"] == [
          {"node_type": "bin", "node_id": 32, "code": "X"}], r)

# Alias and invisible character.
r = resolve([{"nguyen_van": "máy air leak one", "loai": "may"},
             {"nguyen_van": "máy\u200b air leak", "loai": "may"}], INDEX, "FAC01", B)
check("alias resolves to the leaf", len(_resolved(r, "máy air leak one")) == 1
      and _resolved(r, "máy air leak one")[0]["node_id"] == 3, r)
check("invisible character does not break matching",
      len(_resolved(r, "máy\u200b air leak")) == 1
      and _resolved(r, "máy\u200b air leak")[0]["node_id"] == 1, r)

# Ambiguous: two leaves share one name in the same factory; no guessing.
r = resolve([{"nguyen_van": "máy tester", "loai": "may"}], INDEX, "FAC01", B)
check("duplicate name is ambiguous, not the first candidate",
      len(_resolved(r, "máy tester")) == 0
      and len(r["ambiguous"]) == 1
      and r["ambiguous"][0]["candidates"] == [
          {"node_type": "equipment", "node_id": 5, "code": "T1"},
          {"node_type": "equipment", "node_id": 6, "code": "T2"}], r)

# Not found, and a name that exists only in the other factory.
r = resolve([{"nguyen_van": "line Z", "loai": "line"},
             {"nguyen_van": "line D", "loai": "line"}], INDEX, "FAC01", B)
check("unknown line is not found without other factory",
      _not_found(r, "line Z") == [{"nguyen_van": "line Z"}], r)
check("other-factory line is not found, not auto-switched",
      len(_resolved(r, "line D")) == 0
      and _not_found(r, "line D") == [{"nguyen_van": "line D",
                                        "other_factory": ["DJVN1"]}], r)
r = resolve([{"nguyen_van": "line D", "loai": "line"}], INDEX, "DJVN1", B)
check("other-factory line resolves when that factory is requested",
      len(_resolved(r, "line D")) == 1
      and _resolved(r, "line D")[0]["node_id"] == 13, r)

# Type filter, unknown type, and garbage input never raise.
r = resolve([{"nguyen_van": "A", "loai": "may"},
             {"nguyen_van": "line A", "loai": "khong_co"}], INDEX, "FAC01", B)
check("line code does not match an equipment item",
      _not_found(r, "A") == [{"nguyen_van": "A"}], r)
check("unknown object type is not found",
      _not_found(r, "line A") == [{"nguyen_van": "line A"}], r)
try:
    r = resolve([None, {"nguyen_van": ""}, {"nguyen_van": 123},
                 {"loai": "may"}, "line A"], INDEX, "FAC01", B)
    garbage_ok = len(r["resolved"]) == 0 and len(r["ambiguous"]) == 0
    garbage_ok = garbage_ok and len(r["not_found"]) == 5
    r2 = resolve(None, None, "FAC01", None)
    garbage_ok = garbage_ok and r2 == {"resolved": [], "ambiguous": [], "not_found": []}
except Exception as exc:  # noqa: BLE001
    garbage_ok = False
    print("SAI garbage raised", repr(exc))
check("garbage input never raises and lands in not_found", garbage_ok, r if 'r' in dir() else "")

# Leaves come from the index edges: without edges a group is its own leaf.
no_edges = dict(INDEX)
no_edges["edges"] = []
r = resolve([{"nguyen_van": "các máy air leak", "loai": "may"}], no_edges, "FAC01", B)
check("without edges the group leaf is the group itself",
      _resolved(r, "các máy air leak")[0]["leaves"] == [
          {"node_type": "equipment_group", "node_id": 1, "code": "AIR"}], r)

# Ratchet: the resolver module must not import re.
with open(os.path.join(BACKEND, "app", "planner", "node_resolver.py"),
      encoding="utf-8") as f:
    tree = ast.parse(f.read())
imports = set()
for node in ast.walk(tree):
    if isinstance(node, ast.Import):
        imports.update(a.name.split(".")[0] for a in node.names)
    elif isinstance(node, ast.ImportFrom):
        imports.add((node.module or "").split(".")[0])
check("node_resolver does not import re", "re" not in imports, imports)

print("DAT — %d ca" % total if not fails else "CO LOI — %d loi (%d ca)" % (fails, total))
sys.exit(1 if fails else 0)
