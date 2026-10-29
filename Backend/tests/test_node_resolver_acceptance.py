# -*- coding: utf-8 -*-
"""4.3 ACCEPTANCE (written BEFORE the implementation; the coder must NOT edit this file):
name resolution from a sentence frame to KG nodes, tier 2 of design 4.3
(kem/thiet-ke-4.3-phan-giai-nut.md sections 2, 3, 6 and the section-7 settlement of 29/10, lane M3).
Deterministic, no LLM / MES / DB / network:
the KG is the fake indexes in tests/du_lieu/kg_gia_43.json and B is the real hand-written domain model.

CONTRACT (design sections 2 and 7; section 7 of 29/10 settles every shape that round 1 left open.
Where the design still leaves a shape open, this suite pins it as follows):
  resolve(items, indexes, factory, b) -> {"resolved": [...], "ambiguous": [...], "not_found": [...]}
  - items: tier-1 frame objects, a list of {"nguyen_van": <text as written in the sentence>, "loai": <frame kind>}.
  - indexes: {factory code: one single-factory KG index}, as loaded from tests/du_lieu/kg_gia_43.json.
    Each index is {"factory", "version",
      "nodes": [{"node_type", "node_id", "code", "name", "aliases": [other names of the node]}],
      "edges": [{"rel", "src_type", "src_id", "dst_type", "dst_id"}]}.
    Nodes and edges carry NO factory field of their own; the index they sit in is their factory.
    "aliases" lives INSIDE the node; there is no separate top-level aliases store.
    Edge rel values are the roles declared in B kg.rel (today "chua" and "phan_loai").
    node_type values are the B level type names (equipment_id, equipment_group, equipment_code,
    work_station, process, line, stock, zone, bin, shift_info, material_master, material_group,
    work_form, factory) -- NOT the KG table names of B kg.ten_loai_kg (equipment, equipment_class, ...).
  - factory: the KG factory code of the sentence ("FAC01" = TMS, "DJVN1" = DJVN). Matches are looked
    up in indexes[factory] only; a name that exists only in another factory is not_found with
    "other_factory" set to the SORTED LIST of the factory codes where it exists.
  - If indexes has no index for factory, EVERY item is not_found with "reason" set to
    "missing_factory_index" (this suite pins that field name and value); nothing raises.
  - b: the object app.dw.mo_hinh_mien.nap_b() returns, PLUS khung.doi_tuong_loai of the ontology,
    which this suite merges in as b["doi_tuong_loai"] (the section-7 caller contract). The resolver
    must read type names and the loai -> node_type mapping from b, never from a hard-coded table
    in .py, and must not probe alternative b shapes. The root ontology still carries pre-section-7
    values for four kinds (may: equipment, tram: equipment, cong_doan: null, vat_tu: material --
    KG table names and a gap, not B level types), so this suite pins the section-7 / 42-NO values
    in the merged mapping, stated here in the open: may -> equipment_id, tram -> work_station,
    cong_doan -> process, vat_tu -> material_master. A check below verifies that every frame
    kind used in this suite maps to a type that exists in B ten_loai.
  - loai -> candidate node_types expected here: may -> equipment_id | equipment_code | equipment_group;
    tram -> work_station; line -> line; cong_doan -> process; vat_tu -> material_master | material_group;
    ca -> shift_info; kho -> stock; khu -> zone; bin -> bin.
  - Matching: mo_hinh_mien.ten_chuan(nguyen_van) against ten_chuan(code), ten_chuan(name) and ten_chuan(alias)
    of a node, in the sentence factory. A leading type word taken from B ten_loai in vi/en/ko ("may",
    "machine", "line", "ca", "shift", "bin", the Korean type names in B, ...) may be stripped before matching;
    the full unstripped text is matched too. No regex, no word lists in the resolver (see the ratchet suite).
  - Exactly one matching node -> resolved entry {"nguyen_van", "node_type", "node_id", "code", "leaves"}.
    "leaves" is the exact set of leaf nodes reachable from the node by walking DOWN along every rel
    declared in B kg.rel (today "chua" and "phan_loai") in the edges stored in the index; a leaf node resolves with
    leaves = [itself]. Leaf entries are {"node_type", "node_id"} dicts (this suite also accepts plain node_id
    entries and (node_type, node_id) pairs when comparing).
  - Two or more matching nodes -> ambiguous entry {"nguyen_van", "candidates": [{...node...}, ...]} listing
    EVERY candidate; the resolver must never silently pick the first one (design law 6).
  - No matching node -> not_found entry {"nguyen_van"}, plus "other_factory" (a sorted list of
    factory codes) when the name exists only in other factories. Several items in one call are
    resolved independently in one result.
  - Garbage input (None / empty / missing keys / non-string text / unknown factory / empty index) must NOT
    raise; unresolvable items land in not_found or are skipped, never in resolved.
  - If app.planner.node_resolver does not exist yet, EVERY case fails with that reason printed (no crash of
    the whole suite) and the final line stays in the _SCORE_RES form "HONG - n loi / N ca".

Expectations below are HAND-WRITTEN from the fixture (leaf sets were computed by hand from the edge list in
kg_gia_43.json), never derived by calling the code under test or by copying its tables.

MUTATIONS FOR THE GRADER (each must turn this suite red):
  1. Drop the leaf expansion for group / class / container nodes (leaves = [the node itself] for every node)
     -> the group, class, line, station, stock and zone cases go red.
  2. Walk leaves along rel "chua" only (ignore "phan_loai")
     -> the equipment group / class and material group cases go red: in the fixture those groups
     reach their leaves ONLY through phan_loai edges.
  3. Resolve names that only exist in the OTHER factory as if they were in the sentence factory,
     or drop "other_factory" from not_found entries
     -> the other_factory cases and the cross-factory duplicate-name cases go red.
  4. Pick the first candidate when a name is ambiguous instead of reporting "ambiguous"
     -> the "camera tester" case goes red.
  5. Normalize names with anything but mo_hinh_mien.ten_chuan (e.g. plain casefold)
     -> the invisible-character cases go red (the ratchet suite also checks that ten_chuan is used).
  6. Raise, or resolve, when indexes[factory] is missing instead of not_found + reason
     -> the missing factory index cases go red.

Run (from Backend): python tests/test_node_resolver_acceptance.py
Not registered in run_all (registration happens when lane G1 is green, per the task brief).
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


# ------------------------------------------------------------------ fixtures: fake KG indexes + real B
with open(os.path.join(HERE, "du_lieu", "kg_gia_43.json"), encoding="utf-8") as f:
    INDEXES = json.load(f)

try:
    import yaml

    from app.dw import mo_hinh_mien
    B = mo_hinh_mien.nap_b()
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        _ontology = yaml.safe_load(f)
    B = dict(B)
    B["doi_tuong_loai"] = dict(_ontology["khung"]["doi_tuong_loai"])
    # Section 7 / 42-NO values, pinned here because the root ontology still carries the
    # pre-section-7 values for these four kinds (see the CONTRACT note above).
    for _loai, _node_type in (("may", "equipment_id"), ("tram", "work_station"),
                              ("cong_doan", "process"), ("vat_tu", "material_master")):
        B["doi_tuong_loai"][_loai] = _node_type
    B_ERR = None
except Exception as e:  # noqa: BLE001
    B, B_ERR = None, "%s: %s" % (type(e).__name__, e)

try:
    from app.planner import node_resolver
    RESOLVE = node_resolver.resolve
    MOD_ERR = None
except Exception as e:  # noqa: BLE001
    RESOLVE, MOD_ERR = None, "%s: %s" % (type(e).__name__, e)


_USE_FIXTURE = object()


def call(items, factory="FAC01", indexes=_USE_FIXTURE):
    """One resolve() call; raises RuntimeError with a clear reason when the module is unavailable."""
    if RESOLVE is None:
        raise RuntimeError("app.planner.node_resolver unavailable: %s" % MOD_ERR)
    if B is None:
        raise RuntimeError("mo_hinh_mien.nap_b() failed: %s" % B_ERR)
    return RESOLVE(items, INDEXES if indexes is _USE_FIXTURE else indexes, factory, B)


def one(text, loai, factory="FAC01"):
    return call([{"nguyen_van": text, "loai": loai}], factory)


def entry_for(entries, text):
    for e in entries or []:
        if isinstance(e, dict) and e.get("nguyen_van") == text:
            return e
    return None


def leaf_ids(entry):
    out = set()
    for lf in (entry or {}).get("leaves") or []:
        if isinstance(lf, dict):
            out.add(lf.get("node_id"))
        elif isinstance(lf, (list, tuple)) and lf:
            out.add(lf[-1])
        else:
            out.add(lf)
    return out


def leaf_types_ok(entry, want_type):
    for lf in (entry or {}).get("leaves") or []:
        if isinstance(lf, dict) and lf.get("node_type") != want_type:
            return False
        if isinstance(lf, (list, tuple)) and len(lf) == 2 and lf[0] != want_type:
            return False
    return True


def candidate_keys(entry):
    cands = None
    for k in ("candidates", "ung_vien", "nodes", "options"):
        if isinstance((entry or {}).get(k), list):
            cands = entry[k]
            break
    out = set()
    for c in cands or []:
        if isinstance(c, dict):
            out.add((c.get("node_type"), c.get("node_id")))
    return out


def expect_resolved(label, text, loai, factory, node_type, node_id, code, leaves, leaf_type):
    try:
        r = one(text, loai, factory)
        e = entry_for(r.get("resolved"), text) if isinstance(r, dict) else None
        ok = (isinstance(r, dict) and e is not None and e.get("node_type") == node_type
              and e.get("node_id") == node_id and e.get("code") == code
              and leaf_ids(e) == set(leaves) and leaf_types_ok(e, leaf_type)
              and entry_for(r.get("ambiguous"), text) is None and entry_for(r.get("not_found"), text) is None)
        check(label, ok, r)
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))


# ------------------------------------------------------------------ resolved (hand-written expectations)
# (label, nguyen_van, loai, factory, node_type, node_id, code, leaf node_id set, leaf node_type)
RESOLVED_CASES = [
    ("line A by name (en)", "line A", "line", "FAC01", "line", 101, "CA01", {301, 302, 321, 332}, "equipment_id"),
    ("line B by name (en)", "Line B", "line", "FAC01", "line", 102, "CA02", {311, 312, 322, 333}, "equipment_id"),
    ("line by code, TMS", "CA01", "line", "FAC01", "line", 101, "CA01", {301, 302, 321, 332}, "equipment_id"),
    ("same code CA01 in DJVN is the DJVN node", "CA01", "line", "DJVN1", "line", 151, "CA01", {151}, "line"),
    ("line A by alias (vi, type word from B)", "dây chuyền A", "line", "FAC01", "line", 101, "CA01", {301, 302, 321, 332}, "equipment_id"),
    ("line A by alias (ko)", "라인 A", "line", "FAC01", "line", 101, "CA01", {301, 302, 321, 332}, "equipment_id"),
    ("machine by code with vi type prefix stripped", "máy AL-01", "may", "FAC01", "equipment_id", 301, "AL-01", {301}, "equipment_id"),
    ("machine by code with en type prefix stripped", "machine AL-02", "may", "FAC01", "equipment_id", 302, "AL-02", {302}, "equipment_id"),
    ("machine by code with ko type prefix from B", "설비 AL-01", "may", "FAC01", "equipment_id", 301, "AL-01", {301}, "equipment_id"),
    ("machine by bare code", "AL-02", "may", "FAC01", "equipment_id", 302, "AL-02", {302}, "equipment_id"),
    ("duplicate machine name: TMS copy in TMS", "air leak tester 1", "may", "FAC01", "equipment_id", 301, "AL-01", {301}, "equipment_id"),
    ("duplicate machine name: DJVN copy in DJVN", "air leak tester 1", "may", "DJVN1", "equipment_id", 352, "AL-09", {352}, "equipment_id"),
    ("equipment group AIR LEAK -> class -> machines", "AIR LEAK", "may", "FAC01", "equipment_group", 401, "AIR LEAK", {301, 302}, "equipment_id"),
    ("equipment class by name -> its machines", "air leak tester", "may", "FAC01", "equipment_code", 411, "ALT", {301, 302}, "equipment_id"),
    ("equipment group TESTER -> class -> machines", "tester group", "may", "FAC01", "equipment_group", 402, "TESTER", {311, 312}, "equipment_id"),
    ("equipment class Final Tester -> its machines", "final tester", "may", "FAC01", "equipment_code", 412, "FTC", {311, 312}, "equipment_id"),
    ("single machine of the TESTER class", "final tester 2", "may", "FAC01", "equipment_id", 312, "FT-02", {312}, "equipment_id"),
    ("shift 1 (vi)", "ca 1", "ca", "FAC01", "shift_info", 511, "D001001", {511}, "shift_info"),
    ("shift 2 (vi)", "ca 2", "ca", "FAC01", "shift_info", 512, "D001002", {512}, "shift_info"),
    ("shift 1 (en)", "shift 1", "ca", "FAC01", "shift_info", 511, "D001001", {511}, "shift_info"),
    ("shift 1 (ko alias)", "1조", "ca", "FAC01", "shift_info", 511, "D001001", {511}, "shift_info"),
    ("stock by name (vi) -> all bins below zone", "kho chính", "kho", "FAC01", "stock", 601, "WH-01", {621, 622, 623}, "bin"),
    ("stock by no-diacritic alias (vi)", "kho chinh", "kho", "FAC01", "stock", 601, "WH-01", {621, 622, 623}, "bin"),
    ("stock by alias (en)", "main warehouse", "kho", "FAC01", "stock", 601, "WH-01", {621, 622, 623}, "bin"),
    ("zone -> its bins", "zone A", "khu", "FAC01", "zone", 611, "Z-A", {621, 622}, "bin"),
    ("bin with type prefix", "bin A01-01", "bin", "FAC01", "bin", 621, "A01-01", {621}, "bin"),
    ("bin by bare code", "A01-02", "bin", "FAC01", "bin", 622, "A01-02", {622}, "bin"),
    ("station -> its machines", "station A1", "tram", "FAC01", "work_station", 201, "WS-A1", {301, 321}, "equipment_id"),
    ("station A2 -> its machines", "station A2", "tram", "FAC01", "work_station", 203, "WS-A2", {302, 332}, "equipment_id"),
    ("station B1 -> its machines", "station B1", "tram", "FAC01", "work_station", 202, "WS-B1", {311, 312, 322, 333}, "equipment_id"),
    ("process -> machines below it", "process A", "cong_doan", "FAC01", "process", 110, "PR-A", {301, 302, 321, 332}, "equipment_id"),
    ("process B -> machines below it", "process B", "cong_doan", "FAC01", "process", 111, "PR-B", {311, 312, 322, 333}, "equipment_id"),
    ("name with an invisible character in the catalog", "vision tester", "may", "FAC01", "equipment_id", 332, "VT-01", {332}, "equipment_id"),
    ("input with a trailing invisible character", "air leak\u200b", "may", "FAC01", "equipment_group", 401, "AIR LEAK", {301, 302}, "equipment_id"),
    ("split spelling via alias", "air leak checker", "may", "FAC01", "equipment_id", 333, "ALC-01", {333}, "equipment_id"),
    ("joined spelling via catalog name", "airleak checker", "may", "FAC01", "equipment_id", 333, "ALC-01", {333}, "equipment_id"),
    ("equipment group by alias (ko)", "에어리크", "may", "FAC01", "equipment_group", 401, "AIR LEAK", {301, 302}, "equipment_id"),
    ("material by name (en)", "lower gasket", "vat_tu", "FAC01", "material_master", 701, "MAT-001", {701}, "material_master"),
    ("material by alias (vi)", "gioăng dưới", "vat_tu", "FAC01", "material_master", 701, "MAT-001", {701}, "material_master"),
    ("material group -> its materials via phan_loai only", "sealing materials", "vat_tu", "FAC01", "material_group", 702, "SEAL", {701}, "material_master"),
    ("machine by full alias (vi)", "máy kiểm tra rò rỉ 1", "may", "FAC01", "equipment_id", 301, "AL-01", {301}, "equipment_id"),
]
for _c in RESOLVED_CASES:
    expect_resolved(*_c)


# ------------------------------------------------------------------ section 7: mapping values are B level types
_mapping = B.get("doi_tuong_loai") if isinstance(B, dict) else None
_b_types = set(B.get("ten_loai") or {}) if isinstance(B, dict) else set()
_used_loai = {c[2] for c in RESOLVED_CASES}
check("mapping: every frame kind used here maps through doi_tuong_loai to a B level type",
      isinstance(_mapping, dict) and bool(_b_types)
      and all(_mapping.get(l) in _b_types for l in _used_loai), sorted(_used_loai))
check("mapping: may/tram/cong_doan carry the section-7 values (equipment_id/work_station/process)",
      isinstance(_mapping, dict) and _mapping.get("may") == "equipment_id"
      and _mapping.get("tram") == "work_station" and _mapping.get("cong_doan") == "process", _mapping)


# ------------------------------------------------------------------ ambiguous: never pick the first candidate
try:
    r = one("camera tester", "may", "FAC01")
    e = entry_for(r.get("ambiguous"), "camera tester") if isinstance(r, dict) else None
    check("ambiguous: same machine name on two lines lists both candidates",
          isinstance(r, dict) and e is not None and candidate_keys(e) == {("equipment_id", 321), ("equipment_id", 322)}
          and entry_for(r.get("resolved"), "camera tester") is None, r)
except Exception as ex:  # noqa: BLE001
    check("ambiguous: same machine name on two lines lists both candidates", False, "%s: %s" % (type(ex).__name__, ex))


# ------------------------------------------------------------------ not_found / other_factory
def expect_not_found(label, text, loai, factory, other):
    try:
        r = one(text, loai, factory)
        e = entry_for(r.get("not_found"), text) if isinstance(r, dict) else None
        ok = (isinstance(r, dict) and e is not None and entry_for(r.get("resolved"), text) is None
              and entry_for(r.get("ambiguous"), text) is None)
        if other is None:
            ok = ok and not e.get("other_factory")
        else:
            ok = ok and e.get("other_factory") == other
        check(label, ok, r)
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))


expect_not_found("exists only in DJVN: line C asked in TMS", "line C", "line", "FAC01", ["DJVN1"])
expect_not_found("exists only in DJVN: solder printer asked in TMS", "solder printer", "may", "FAC01", ["DJVN1"])
expect_not_found("exists only in TMS: camera tester asked in DJVN", "camera tester", "may", "DJVN1", ["FAC01"])
expect_not_found("exists nowhere: line Z", "line Z", "line", "FAC01", None)
expect_not_found("exists nowhere: invented machine name (vi)", "may khong co that", "may", "FAC01", None)


# ------------------------------------------------------------------ several objects in one call
try:
    items = [{"nguyen_van": "line A", "loai": "line"}, {"nguyen_van": "ca 1", "loai": "ca"},
             {"nguyen_van": "bin A01-01", "loai": "bin"}]
    r = call(items, "FAC01")
    got = {(e.get("node_type"), e.get("node_id")) for e in r.get("resolved") or []} if isinstance(r, dict) else set()
    check("one call, three objects: line + shift + bin all resolved",
          got == {("line", 101), ("shift_info", 511), ("bin", 621)} and not r.get("ambiguous") and not r.get("not_found"), r)
except Exception as ex:  # noqa: BLE001
    check("one call, three objects: line + shift + bin all resolved", False, "%s: %s" % (type(ex).__name__, ex))

try:
    items = [{"nguyen_van": "line A", "loai": "line"}, {"nguyen_van": "camera tester", "loai": "may"},
             {"nguyen_van": "line Z", "loai": "line"}]
    r = call(items, "FAC01")
    check("one call, mixed outcome: 1 resolved + 1 ambiguous + 1 not_found",
          isinstance(r, dict) and entry_for(r.get("resolved"), "line A") is not None
          and entry_for(r.get("ambiguous"), "camera tester") is not None
          and entry_for(r.get("not_found"), "line Z") is not None, r)
except Exception as ex:  # noqa: BLE001
    check("one call, mixed outcome: 1 resolved + 1 ambiguous + 1 not_found", False, "%s: %s" % (type(ex).__name__, ex))


# ------------------------------------------------------------------ section 7: missing factory index
def expect_missing_index(label, items, factory, indexes):
    try:
        r = call(items, factory, indexes)
        ok = isinstance(r, dict) and not r.get("resolved") and not r.get("ambiguous")
        for it in items:
            e = entry_for(r.get("not_found"), it["nguyen_van"]) if isinstance(r, dict) else None
            ok = ok and e is not None and e.get("reason") == "missing_factory_index"
        check(label, ok, r)
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))


expect_missing_index("missing factory index: only the other factory is indexed, known name is not_found with reason",
                     [{"nguyen_van": "line A", "loai": "line"}], "FAC01", {"DJVN1": INDEXES["DJVN1"]})
expect_missing_index("missing factory index: empty indexes, every item is not_found with reason",
                     [{"nguyen_van": "line A", "loai": "line"}, {"nguyen_van": "ca 1", "loai": "ca"}], "FAC01", {})
expect_missing_index("missing factory index: factory code never indexed anywhere",
                     [{"nguyen_van": "line A", "loai": "line"}], "XXXX", INDEXES)


# ------------------------------------------------------------------ garbage input must not raise
def expect_garbage(label, items, factory="FAC01", indexes="KEEP"):
    try:
        r = call(items, factory, INDEXES if indexes == "KEEP" else indexes)
        check(label, isinstance(r, dict) and not r.get("resolved"), r)
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))


expect_garbage("garbage: empty item list", [])
expect_garbage("garbage: items is None", None)
expect_garbage("garbage: item without keys", [{}])
expect_garbage("garbage: nguyen_van is None", [{"nguyen_van": None, "loai": "may"}])
expect_garbage("garbage: nguyen_van is blank", [{"nguyen_van": "   ", "loai": "may"}])
expect_garbage("garbage: nguyen_van is a number", [{"nguyen_van": 123, "loai": "may"}])
expect_garbage("garbage: unknown factory", [{"nguyen_van": "line A", "loai": "line"}], factory="XXXX")
expect_garbage("garbage: empty indexes", [{"nguyen_van": "line A", "loai": "line"}], indexes={})
expect_garbage("garbage: indexes is None", [{"nguyen_van": "line A", "loai": "line"}], indexes=None)

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
