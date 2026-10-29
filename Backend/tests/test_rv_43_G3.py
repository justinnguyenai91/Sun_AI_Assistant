# -*- coding: utf-8 -*-
"""MUSE-R-43-G3 cross-review: real resolver output -> node_filters.

Expectations come from design 4.3 section 8, not from product tables:
a resolved item whose own node type has a filter key below contributes
its own code with that key (a line is a filter dimension even though
the knowledge graph links it onward to a process and a station); only
a node type with no key below (a group) expands to its leaves. A
mappable item that yields no filter must never fall back to a silent
factory-wide answer, and two line items must both survive in one plan.
The index below is hand-written and minimal: it mirrors the real
knowledge-graph shape in the repository fixture (a line linked onward
to a process and a station, a machine group linked to its leaves).
Run: python3 tests/test_rv_43_G3.py (from Backend).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

try:
    from app.planner import node_filters as nf
    from app.planner import node_resolver as nr
    IMPORT_ERR = None
except Exception as exc:  # noqa: BLE001
    nf = nr = None
    IMPORT_ERR = "%s: %s" % (type(exc).__name__, exc)

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if cond:
        print("  OK: %s" % name)
    else:
        fails += 1
        print("  SAI: %s %s" % (name, info))


def node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name, "aliases": []}


def edge(rel, src_type, src_id, dst_type, dst_id):
    return {"rel": rel, "src_type": src_type, "src_id": src_id, "dst_type": dst_type, "dst_id": dst_id}


INDEX = {
    "factory": "FAC01", "version": "review-handwritten",
    "nodes": [
        node("line", 101, "FC01", "Alpha Line"),
        node("line", 102, "FC02", "Beta Line"),
        node("process", 110, "PR-A", "Process A"),
        node("work_station", 201, "WS-A1", "Station A1"),
        node("equipment_group", 401, "AIRG", "Air Leak"),
        node("equipment_code", 411, "ALT", "Air Leak Tester"),
        node("equipment_id", 301, "AL-01", "Air Leak Tester 1"),
        node("equipment_id", 302, "AL-02", "Air Leak Tester 2"),
    ],
    "edges": [
        edge("chua", "line", 101, "process", 110),
        edge("chua", "process", 110, "work_station", 201),
        edge("phan_loai", "equipment_group", 401, "equipment_code", 411),
        edge("phan_loai", "equipment_code", 411, "equipment_id", 301),
        edge("phan_loai", "equipment_code", 411, "equipment_id", 302),
    ],
}


def run_case(label, items, expect_ma_go, expect_lines=None):
    if nf is None:
        check(label + " [module missing: %s]" % IMPORT_ERR, False)
        return
    resolved = nr.resolve(items, {"FAC01": INDEX}, "FAC01", nf.load_b())
    cfg = {"filter_keys": nf.load_filter_keys(), "b": nf.load_b(),
           "doi_tuong_loai": nf.load_frame_mapping(), "locale": "vi",
           "factory_name": "TMS", "group_by": ["line", "model"],
           "multi_line_filter_key": "lineCode"}
    out = nf.to_filters(resolved, cfg)
    ok = out.get("ma_go") == expect_ma_go
    if expect_lines is not None:
        lines = ((out.get("nhieu_line") or {}).get("lines") if isinstance(out.get("nhieu_line"), dict) else None)
        ok = ok and list(lines or []) == expect_lines
    check(label, ok, {"resolve": resolved, "to_filters": out})


run_case("rv: one line FC01 (linked onward to a process/station) -> its own lineCode",
         [{"loai": "line", "nguyen_van": "FC01"}], {"FC01": "lineCode"})
run_case("rv: two lines FC01 and FC02 -> both lineCodes, one multi-line plan in order",
         [{"loai": "line", "nguyen_van": "FC01"}, {"loai": "line", "nguyen_van": "FC02"}],
         {"FC01": "lineCode", "FC02": "lineCode"}, expect_lines=["FC01", "FC02"])
run_case("rv: one process PR-A (linked onward to a station) -> its own processCode",
         [{"loai": "cong_doan", "nguyen_van": "Process A"}], {"PR-A": "processCode"})
run_case("rv: control - one line FC02 with no onward link -> its own lineCode",
         [{"loai": "line", "nguyen_van": "FC02"}], {"FC02": "lineCode"})
run_case("rv: control - machine group air leak expands to every leaf equipment_id",
         [{"loai": "may", "nguyen_van": "air leak"}], {"AL-01": "equipmentCode", "AL-02": "equipmentCode"})

print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
