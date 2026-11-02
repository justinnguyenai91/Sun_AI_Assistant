# -*- coding: utf-8 -*-
"""MUSE-51-G1: frame_scope.check (design 5.1 section 3.2) acceptance cases A1-A10.

The frame scope module does not exist yet on the base commit, so this
file must be RED there (import error) and green after G1 lands.

Inputs use the real shape of nap_b() output and of node_resolver.resolve
output: a node carries node_type / node_id, and may carry ancestors, a
list of {node_type, node_id} nearest first, so a row_filter run can name
the ancestor node it is filtered through. Without ancestors the run
still names via_level (from the chua chain) with via_node_id None.

Run (from Backend): python3 tests/test_51_frame_scope.py
"""
import ast
import copy
import io
import os
import re
import shutil
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

from app.dw.mo_hinh_mien import MoHinhMienLoi, nap_b  # noqa: E402
from app.planner import frame_scope  # noqa: E402

CONFIG = os.path.join(BACKEND, "app", "config")

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


def node(node_type, node_id, ancestors=None):
    item = {"node_type": node_type, "node_id": node_id}
    if ancestors is not None:
        item["ancestors"] = ancestors
    return item


B = nap_b()
ONT = yaml.safe_load(open(os.path.join(CONFIG, "ontology.yaml"), encoding="utf-8"))
LOC = (ONT.get("khung") or {}).get("loc_theo_cap") or {}


def run(metrics, nodes, loc=LOC):
    return frame_scope.check(metrics, nodes, B, loc)


# A1: oee at a machine is below the line level -> blocked, lowest [line].
out = run(["oee"], [node("equipment_id", "M01")])
check("A1 oee at equipment_id is blocked", len(out["blocked"]) == 1 and not out["runs"], out)
if out["blocked"]:
    blk = out["blocked"][0]
    check("A1 blocked reason is below_lowest_level", blk.get("reason") == "below_lowest_level", blk)
    check("A1 blocked lowest is [line]", blk.get("lowest") == ["line"], blk)
    check("A1 blocked node_id is M01", blk.get("node_id") == "M01", blk)

# A2: defect at a station -> row_filter through its process parent.
out = run(["defect_count"], [node("work_station", "WS1", [{"node_type": "process", "node_id": "P1"}])])
check("A2 defect at work_station is one row_filter run", len(out["runs"]) == 1 and not out["blocked"], out)
if out["runs"]:
    r = out["runs"][0]
    check("A2 run mode is row_filter", r.get("mode") == "row_filter", r)
    check("A2 run via_level is process", r.get("via_level") == "process", r)
    check("A2 run via_node_id is the parent process", r.get("via_node_id") == "P1", r)
    check("A2 run keeps the station node_id", r.get("node_id") == "WS1", r)

# A3: defect at a machine is below the station level -> blocked.
out = run(["defect_count"], [node("equipment_id", "M01")])
check("A3 defect at equipment_id is blocked", len(out["blocked"]) == 1 and not out["runs"], out)
if out["blocked"]:
    check("A3 blocked lowest is [work_station]", out["blocked"][0].get("lowest") == ["work_station"], out["blocked"][0])

# A4: loss_minutes at a machine -> api_filter (machine is an api level).
out = run(["loss_minutes"], [node("equipment_id", "M01")])
check("A4 loss_minutes at equipment_id is api_filter", len(out["runs"]) == 1 and out["runs"][0].get("mode") == "api_filter", out)

# A5: two metrics at a line -> two runs, in metric order.
out = run(["actual_production_qty", "oee"], [node("line", "L1")])
check("A5 two metrics at a line give two runs", len(out["runs"]) == 2 and not out["blocked"], out)
if len(out["runs"]) == 2:
    check("A5 run order follows metric order", [r["metric"] for r in out["runs"]] == ["actual_production_qty", "oee"], out["runs"])
    check("A5 both runs are direct", all(r.get("mode") == "direct" for r in out["runs"]), out["runs"])

# A6: production at a bin is on another branch -> blocked not_on_branch.
out = run(["actual_production_qty"], [node("bin", "B1")])
check("A6 production at bin is blocked not_on_branch", len(out["blocked"]) == 1 and not out["runs"], out)
if out["blocked"]:
    check("A6 blocked reason is not_on_branch", out["blocked"][0].get("reason") == "not_on_branch", out["blocked"][0])

# A7: no node -> one run for the whole factory, node_id None.
out = run(["actual_production_qty"], [])
check("A7 no node gives one run with node_id None", len(out["runs"]) == 1 and out["runs"][0].get("node_id") is None, out)
if out["runs"]:
    check("A7 no-node run level is the branch root", out["runs"][0].get("level") == "factory", out["runs"][0])
    check("A7 no-node run mode is direct", out["runs"][0].get("mode") == "direct", out["runs"][0])

# A8: an unknown metric key in B, or one metric in two B items, fails load.
REAL_B_TEXT = open(os.path.join(CONFIG, "mo_hinh_mien.yaml"), encoding="utf-8").read()
REAL_A = os.path.join(CONFIG, "luoc_do_mes.json")
tmp = tempfile.mkdtemp(prefix="sun_test_51_")
try:
    def _temp_b(text):
        path = os.path.join(tmp, "mo_hinh_mien.yaml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    bad = REAL_B_TEXT.replace("oee:\n    cap_thap_nhat: [line]", "oee:\n    metrics: [metric_la_xyz]\n    cap_thap_nhat: [line]", 1)
    try:
        nap_b(_temp_b(bad), REAL_A)
        check("A8 unknown metric key in B fails load", False, "no error")
    except MoHinhMienLoi:
        check("A8 unknown metric key in B fails load", True)
    dup = REAL_B_TEXT.replace("loi:\n    cap_thap_nhat: [work_station]", "loi:\n    metrics: [actual_production_qty]\n    cap_thap_nhat: [work_station]", 1)
    try:
        nap_b(_temp_b(dup), REAL_A)
        check("A8 one metric in two B items fails load", False, "no error")
    except MoHinhMienLoi:
        check("A8 one metric in two B items fails load", True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# A9: unmapped metrics have no level info -> unknown, never blocked.
out = run(["avg_cycle_time", "takt_time", "so_luot_quet"], [node("line", "L1")])
check("A9 unmapped metrics are unknown", len(out["unknown"]) == 3 and not out["runs"] and not out["blocked"], out)
check("A9 unknown reason is no_level_info", all(u.get("reason") == "no_level_info" for u in out["unknown"]), out)
check("A9 unknown keeps metric order", [u["metric"] for u in out["unknown"]] == ["avg_cycle_time", "takt_time", "so_luot_quet"], out)

# A10: moving oee lowest level to equipment_id in a fixture B makes A1 a run.
# This proves the level order is read from B, not hard-coded in frame_scope.
b10 = copy.deepcopy(B)
b10["chi_so"]["oee"]["cap_thap_nhat"] = ["equipment_id"]
out = frame_scope.check(["oee"], [node("equipment_id", "M01")], b10, LOC)
check("A10 oee lowest moved to equipment_id turns A1 into a run", len(out["runs"]) == 1 and not out["blocked"], out)

# Extra cases: api level, rollup ancestor, row_filter without ancestors,
# KG names, classification levels, branch root, de-duplication.
out = run(["defect_count"], [node("process", "P1")])
check("E1 defect at process is api_filter", len(out["runs"]) == 1 and out["runs"][0].get("mode") == "api_filter", out)
out = run(["defect_count"], [node("plant", "PL1")])
check("E2 defect at plant is rollup (no filter key for plant)", len(out["runs"]) == 1 and out["runs"][0].get("mode") == "rollup", out)
out = run(["defect_count"], [node("work_station", "WS1")])
check("E3 defect at work_station without ancestors is row_filter via process", len(out["runs"]) == 1 and out["runs"][0].get("mode") == "row_filter" and out["runs"][0].get("via_level") == "process" and out["runs"][0].get("via_node_id") is None, out)
out = run(["oee"], [node("equipment", "M01")])
check("E4 KG name equipment maps to equipment_id and is blocked for oee", len(out["blocked"]) == 1 and out["blocked"][0].get("level") == "equipment_id", out)
out = run(["loss_minutes"], [node("equipment_code", "EC1")])
check("E5 classification level equipment_code maps to equipment_id api_filter", len(out["runs"]) == 1 and out["runs"][0].get("mode") == "api_filter" and out["runs"][0].get("level") == "equipment_id", out)
out = run(["actual_production_qty"], [node("equipment_id", "M01")])
check("E6 production at equipment_id is blocked below work_station", len(out["blocked"]) == 1, out)
out = run(["defect_count"], [node("factory", "F1")])
check("E7 defect at the branch root factory is direct", len(out["runs"]) == 1 and out["runs"][0].get("mode") == "direct", out)
out = run(["oee", "oee", "defect_count"], [node("line", "L1")])
check("E8 duplicate metrics are de-duplicated in order", [r["metric"] for r in out["runs"]] == ["oee", "defect_count"], out)

# Ratchet (like test_multi_metric_ratchet.py): frame_scope.py must contain
# no level name and no metric name as a string constant. Every string
# constant must be a contract key or a structural config key, so a
# hard-coded level order cannot hide in a literal.
PATH = os.environ.get("FRAME_SCOPE_PATH") or os.path.join(BACKEND, "app", "planner", "frame_scope.py")
ALLOWED = {
    "", "runs", "blocked", "unknown", "metric", "node_id", "level", "mode",
    "direct", "api_filter", "row_filter", "rollup", "reason",
    "below_lowest_level", "not_on_branch", "no_level_info", "lowest",
    "via_level", "via_node_id", "metrics", "chi_so", "cap_thap_nhat",
    "cap_loc_api", "vai_tro_canh", "chua", "phan_loai", "kg", "ten_loai_kg",
    "node_type", "ancestors", "cha", "con", "invalid_frame_scope_input",
}
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def string_constants(tree):
    skip = set()
    for nd in ast.walk(tree):
        if isinstance(nd, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(nd, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                skip.add(id(body[0].value))
        if isinstance(nd, ast.Call) and isinstance(nd.func, ast.Attribute) \
                and nd.func.attr in ("debug", "info", "warning", "error", "exception", "critical") \
                and isinstance(nd.func.value, ast.Name) and nd.func.value.id in ("logger", "log", "logging"):
            if nd.args and isinstance(nd.args[0], ast.Constant):
                skip.add(id(nd.args[0]))
    return [(nd.lineno, nd.value) for nd in ast.walk(tree)
            if isinstance(nd, ast.Constant) and isinstance(nd.value, str) and id(nd) not in skip]


if not os.path.isfile(PATH):
    check("frame_scope.py exists", False, PATH)
else:
    src = open(PATH, encoding="utf-8").read()
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        tree = None
        check("frame_scope.py parses", False, e)
    if tree is not None:
        check("frame_scope.py exposes check", any(isinstance(n, ast.FunctionDef) and n.name == "check" for n in tree.body))
        for ln, v in string_constants(tree):
            check("ratchet line %d: string %r is an identifier" % (ln, v), IDENT.match(v) is not None, v)
            check("ratchet line %d: string %r is a contract or structural key" % (ln, v), v in ALLOWED, v)
        check("ratchet: no f-string with a literal", not any(isinstance(n, ast.JoinedStr) for n in ast.walk(tree)))
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        check("ratchet: no regex in frame_scope", "re" not in imported, imported)
        check("ratchet: module is pure ASCII", all(b < 128 for b in open(PATH, "rb").read()))
    _bad = ast.parse('X = ("line", "oee", "a b")\n')
    _got = [v for _, v in string_constants(_bad)]
    check("ratchet self-check flags level and metric literals", "line" in _got and "oee" in _got, _got)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
