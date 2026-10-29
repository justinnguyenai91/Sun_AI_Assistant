"""MUSE-43-G1-V2: resolve frame object names to KG nodes (design 4.3, section 7).

Hand-written small fake indexes in the section-7 shape: indexes maps a
factory code to that factory's single index, aliases live inside each
node, and edges carry rel. B is the section-7 shape: nap_b() plus the
ontology khung.doi_tuong_loai mapping. Expectations come from the
design contract, not from the code under test. The mutation-sensitive
checks: group leaves go through phan_loai edges only (a chua-only
leaves walk goes red), picking the first candidate goes red on the
ambiguous case, switching factory goes red on the other-factory case,
an edge whose rel is outside B kg.rel does not expand leaves, and a
missing indexes[factory] reports a reason.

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
    "doi_tuong_loai": {"may": "equipment_id", "tram": "work_station",
                      "cong_doan": "process", "line": "line",
                      "ca": "shift_info", "kho": "stock", "khu": "zone",
                      "bin": "bin", "nhom_may": "equipment_group",
                      "loai_may": "equipment_code"},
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
        "work_station": _names(["trạm"], ["workstation", "station"],
                                 ["작업장", "스테이션"]),
        "process": _names(["công đoạn"], ["process"], ["공정"]),
    },
    "vai_tro_canh": {"phan_loai": [{"cha": "equipment_group", "con": "equipment_code"},
                                  {"cha": "equipment_code", "con": "equipment_id"},
                                  {"cha": "material_group", "con": "material_master"}]},
    "kg": {"rel": {"chua": {}, "phan_loai": {}}},
}


def _node(factory, node_type, node_id, code, name, aliases=None):
    return {"factory": factory, "node_type": node_type, "node_id": node_id,
            "code": code, "name": name, "aliases": aliases or []}


FAC01 = {
    "factory": "FAC01", "version": 1,
    "nodes": [
        _node("FAC01", "equipment_group", 1, "AIR", "air leak"),
        _node("FAC01", "equipment_code", 2, "AIR-T", "air leak tester"),
        _node("FAC01", "equipment_id", 3, "AL01", "air leak 1", ["air leak one"]),
        _node("FAC01", "equipment_id", 5, "T1", "tester"),
        _node("FAC01", "equipment_id", 6, "T2", "tester"),
        _node("FAC01", "line", 10, "A", "A"),
        _node("FAC01", "line", 11, "B", "B"),
        _node("FAC01", "line", 12, "C", "C"),
        _node("FAC01", "shift_info", 20, "1", None),
        _node("FAC01", "shift_info", 21, "2", None),
        _node("FAC01", "shift_info", 22, "3", None),
        _node("FAC01", "stock", 30, "WH1", "WH1"),
        _node("FAC01", "zone", 31, "Z1", "Z1"),
        _node("FAC01", "bin", 32, "X", "X"),
        _node("FAC01", "bin", 33, "Y", "Y"),
        _node("FAC01", "zone", 35, "REF", "Ref Zone"),
        _node("FAC01", "work_station", 201, "WS-A1", "Station A1"),
        _node("FAC01", "work_station", 202, "WS-B1", "Station B1"),
        _node("FAC01", "process", 110, "PR-A", "Process A"),
        _node("FAC01", "process", 111, "PR-B", "Process B"),
    ],
    "edges": [
        {"rel": "phan_loai", "src_type": "equipment_group", "src_id": 1,
         "dst_type": "equipment_code", "dst_id": 2},
        {"rel": "phan_loai", "src_type": "equipment_code", "src_id": 2,
         "dst_type": "equipment_id", "dst_id": 3},
        {"rel": "chua", "src_type": "stock", "src_id": 30,
         "dst_type": "zone", "dst_id": 31},
        {"rel": "chua", "src_type": "zone", "src_id": 31,
         "dst_type": "bin", "dst_id": 32},
        {"rel": "chua", "src_type": "zone", "src_id": 31,
         "dst_type": "bin", "dst_id": 33},
        {"rel": "tham_chieu", "src_type": "stock", "src_id": 30,
         "dst_type": "zone", "dst_id": 35},
    ],
}

DJVN1 = {
    "factory": "DJVN1", "version": 1,
    "nodes": [
        _node("DJVN1", "line", 10, "A", "A"),
        _node("DJVN1", "line", 13, "D", "D"),
        _node("DJVN1", "work_station", 251, "WS-C1", "Station C1"),
        _node("DJVN1", "process", 161, "PR-C", "Process C"),
    ],
    "edges": [],
}

AAA01 = {
    "factory": "AAA01", "version": 1,
    "nodes": [_node("AAA01", "line", 13, "D", "D")],
    "edges": [],
}

INDEXES = {"FAC01": FAC01, "DJVN1": DJVN1, "AAA01": AAA01}


def _resolved(result, text):
    return [r for r in result["resolved"] if r["nguyen_van"] == text]


def _not_found(result, text):
    return [r for r in result["not_found"] if r["nguyen_van"] == text]

# Group / class / leaf, with leaves expanded through phan_loai edges.
r = resolve([{"nguyen_van": "các máy air leak", "loai": "may"}], INDEXES, "FAC01", B)
check("group resolves to equipment_group", len(_resolved(r, "các máy air leak")) == 1
      and _resolved(r, "các máy air leak")[0]["node_type"] == "equipment_group"
      and _resolved(r, "các máy air leak")[0]["node_id"] == 1, r)
check("group leaves are the leaf equipment only (phan_loai walk)",
      _resolved(r, "các máy air leak")[0]["leaves"] == [
          {"node_type": "equipment_id", "node_id": 3, "code": "AL01"}], r)
r = resolve([{"nguyen_van": "loại máy air leak tester", "loai": "may"}], INDEXES, "FAC01", B)
check("class resolves and leaves are the leaf equipment",
      len(_resolved(r, "loại máy air leak tester")) == 1
      and _resolved(r, "loại máy air leak tester")[0]["node_type"] == "equipment_code"
      and _resolved(r, "loại máy air leak tester")[0]["leaves"] == [
          {"node_type": "equipment_id", "node_id": 3, "code": "AL01"}], r)
r = resolve([{"nguyen_van": "máy air leak 1", "loai": "may"}], INDEXES, "FAC01", B)
check("leaf resolves to itself as its only leaf",
      len(_resolved(r, "máy air leak 1")) == 1
      and _resolved(r, "máy air leak 1")[0]["leaves"] == [
          {"node_type": "equipment_id", "node_id": 3, "code": "AL01"}], r)

# Lines, shifts, stock -> zone -> bins, in three languages.
r = resolve([{"nguyen_van": "line A", "loai": "line"},
             {"nguyen_van": "LINE B", "loai": "line"},
             {"nguyen_van": "라인 C", "loai": "line"},
             {"nguyen_van": "ca 1", "loai": "ca"},
             {"nguyen_van": "근무조 3", "loai": "ca"},
             {"nguyen_van": "kho WH1", "loai": "kho"},
             {"nguyen_van": "khu Z1", "loai": "khu"},
             {"nguyen_van": "bin X", "loai": "bin"}], INDEXES, "FAC01", B)
check("line A resolves in FAC01", len(_resolved(r, "line A")) == 1
      and _resolved(r, "line A")[0]["node_id"] == 10, r)
check("LINE B resolves case-insensitively", len(_resolved(r, "LINE B")) == 1
      and _resolved(r, "LINE B")[0]["node_id"] == 11, r)
check("Korean line C resolves", len(_resolved(r, "라인 C")) == 1
      and _resolved(r, "라인 C")[0]["node_id"] == 12, r)
check("shift 1 resolves", len(_resolved(r, "ca 1")) == 1
      and _resolved(r, "ca 1")[0]["node_id"] == 20, r)
check("Korean shift 3 resolves", len(_resolved(r, "근무조 3")) == 1
      and _resolved(r, "근무조 3")[0]["node_id"] == 22, r)
check("stock resolves to both bins as leaves",
      len(_resolved(r, "kho WH1")) == 1
      and _resolved(r, "kho WH1")[0]["leaves"] == [
          {"node_type": "bin", "node_id": 32, "code": "X"},
          {"node_type": "bin", "node_id": 33, "code": "Y"}], r)
check("zone resolves to both bins as leaves",
      len(_resolved(r, "khu Z1")) == 1
      and _resolved(r, "khu Z1")[0]["leaves"] == [
          {"node_type": "bin", "node_id": 32, "code": "X"},
          {"node_type": "bin", "node_id": 33, "code": "Y"}], r)
check("bin resolves to itself", len(_resolved(r, "bin X")) == 1
      and _resolved(r, "bin X")[0]["leaves"] == [
          {"node_type": "bin", "node_id": 32, "code": "X"}], r)

# Aliases live inside the node; a top-level aliases key is not read.
r = resolve([{"nguyen_van": "máy air leak one", "loai": "may"}], INDEXES, "FAC01", B)
check("in-node alias resolves", len(_resolved(r, "máy air leak one")) == 1
      and _resolved(r, "máy air leak one")[0]["node_id"] == 3, r)
no_alias = dict(FAC01)
no_alias["nodes"] = [dict(n, aliases=[]) if n["node_id"] == 3 else n
                     for n in FAC01["nodes"]]
no_alias["aliases"] = [{"factory": "FAC01", "node_id": 3, "alias": "air leak one"}]
r = resolve([{"nguyen_van": "máy air leak one", "loai": "may"}],
            {"FAC01": no_alias}, "FAC01", B)
check("top-level aliases key is ignored (section 7 shape only)",
      _not_found(r, "máy air leak one") == [{"nguyen_van": "máy air leak one"}], r)
r = resolve([{"nguyen_van": "máy\u200b air leak", "loai": "may"}], INDEXES, "FAC01", B)
check("invisible character does not break matching",
      len(_resolved(r, "máy\u200b air leak")) == 1
      and _resolved(r, "máy\u200b air leak")[0]["node_id"] == 1, r)


# Ambiguous: two leaves share one name in the same factory; no guessing.
r = resolve([{"nguyen_van": "máy tester", "loai": "may"}], INDEXES, "FAC01", B)
check("duplicate name is ambiguous, not the first candidate",
      len(_resolved(r, "máy tester")) == 0
      and len(r["ambiguous"]) == 1
      and r["ambiguous"][0]["candidates"] == [
          {"node_type": "equipment_id", "node_id": 5, "code": "T1"},
          {"node_type": "equipment_id", "node_id": 6, "code": "T2"}], r)

# Not found, and a name that exists only in other factories, sorted.
r = resolve([{"nguyen_van": "line Z", "loai": "line"},
             {"nguyen_van": "line D", "loai": "line"}], INDEXES, "FAC01", B)
check("unknown line is not found without other factory",
      _not_found(r, "line Z") == [{"nguyen_van": "line Z"}], r)
check("other-factory line is not found, not auto-switched, sorted",
      len(_resolved(r, "line D")) == 0
      and _not_found(r, "line D") == [{"nguyen_van": "line D",
                                        "other_factory": ["AAA01", "DJVN1"]}], r)
r = resolve([{"nguyen_van": "line D", "loai": "line"}], INDEXES, "DJVN1", B)
check("other-factory line resolves when that factory is requested",
      len(_resolved(r, "line D")) == 1
      and _resolved(r, "line D")[0]["node_id"] == 13, r)

# Section-7 review cases: station and process map through the ontology.
r = resolve([{"nguyen_van": "Station A1", "loai": "tram"},
             {"nguyen_van": "Station B1", "loai": "tram"},
             {"nguyen_van": "Process A", "loai": "cong_doan"},
             {"nguyen_van": "Process B", "loai": "cong_doan"}], INDEXES, "FAC01", B)
check("tram Station A1 resolves to work_station", len(_resolved(r, "Station A1")) == 1
      and _resolved(r, "Station A1")[0]["node_type"] == "work_station"
      and _resolved(r, "Station A1")[0]["node_id"] == 201, r)
check("tram Station B1 resolves to work_station", len(_resolved(r, "Station B1")) == 1
      and _resolved(r, "Station B1")[0]["node_id"] == 202, r)
check("cong_doan Process A resolves to process", len(_resolved(r, "Process A")) == 1
      and _resolved(r, "Process A")[0]["node_type"] == "process"
      and _resolved(r, "Process A")[0]["node_id"] == 110, r)
check("cong_doan Process B resolves to process", len(_resolved(r, "Process B")) == 1
      and _resolved(r, "Process B")[0]["node_id"] == 111, r)
r = resolve([{"nguyen_van": "Station C1", "loai": "tram"},
             {"nguyen_van": "Process C", "loai": "cong_doan"}], INDEXES, "DJVN1", B)
check("tram Station C1 resolves in DJVN1", len(_resolved(r, "Station C1")) == 1
      and _resolved(r, "Station C1")[0]["node_id"] == 251, r)
check("cong_doan Process C resolves in DJVN1", len(_resolved(r, "Process C")) == 1
      and _resolved(r, "Process C")[0]["node_id"] == 161, r)

# Type filter, unknown type, and garbage input never raise.
r = resolve([{"nguyen_van": "A", "loai": "may"},
             {"nguyen_van": "line A", "loai": "khong_co"}], INDEXES, "FAC01", B)
check("line code does not match an equipment item",
      _not_found(r, "A") == [{"nguyen_van": "A"}], r)
check("unknown object type is not found",
      _not_found(r, "line A") == [{"nguyen_van": "line A"}], r)
try:
    r = resolve([None, {"nguyen_van": ""}, {"nguyen_van": 123},
                 {"loai": "may"}, "line A"], INDEXES, "FAC01", B)
    garbage_ok = len(r["resolved"]) == 0 and len(r["ambiguous"]) == 0
    garbage_ok = garbage_ok and len(r["not_found"]) == 5
    r2 = resolve(None, None, "FAC01", None)
    garbage_ok = garbage_ok and r2 == {"resolved": [], "ambiguous": [], "not_found": []}
except Exception as exc:  # noqa: BLE001
    garbage_ok = False
    print("SAI garbage raised", repr(exc))
check("garbage input never raises and lands in not_found", garbage_ok, r if 'r' in dir() else "")

# Leaves come from the index edges: without edges a group is its own leaf.
no_edges = dict(FAC01)
no_edges["edges"] = []
r = resolve([{"nguyen_van": "các máy air leak", "loai": "may"}],
            {"FAC01": no_edges}, "FAC01", B)
check("without edges the group leaf is the group itself",
      _resolved(r, "các máy air leak")[0]["leaves"] == [
          {"node_type": "equipment_group", "node_id": 1, "code": "AIR"}], r)

# Missing indexes[factory]: every item is not found with a reason.
r = resolve([{"nguyen_van": "line A", "loai": "line"},
             {"nguyen_van": "ca 1", "loai": "ca"}], INDEXES, "ZZZ", B)
check("missing factory index is not found with a reason, never raises",
      len(r["resolved"]) == 0 and len(r["ambiguous"]) == 0
      and _not_found(r, "line A") == [{"nguyen_van": "line A", "reason": "missing_factory_index"}]
      and _not_found(r, "ca 1") == [{"nguyen_van": "ca 1", "reason": "missing_factory_index"}], r)
r = resolve([{"nguyen_van": "line A", "loai": "line"}], None, "FAC01", B)
check("indexes None is a missing index with a reason",
      _not_found(r, "line A") == [{"nguyen_van": "line A", "reason": "missing_factory_index"}], r)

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

print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)

