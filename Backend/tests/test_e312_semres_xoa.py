# -*- coding: utf-8 -*-
"""KHOAN-E312-SEMRES-XOA: the deleted regex resolver is really gone.

Source-level guard (no LLM / MES / DB): the module file must not exist,
and no source under Backend/app may import it. The Planner itself must
still import and build with None in the resolver slot (the slot is kept
for call-site compatibility; see Planner.__init__).

Run: python tests/test_e312_semres_xoa.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import ast
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(BACKEND, "app")
DELETED = os.path.join(APP_DIR, "planner", "semantic_resolver.py")
PLANNER_PY = os.path.join(APP_DIR, "planner", "planner.py")

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _imports_deleted_module(path):
    """True if the file imports app.planner.semantic_resolver by any spelling."""
    try:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=path)
    except (OSError, SyntaxError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names]
            if mod in ("app.planner.semantic_resolver", "semantic_resolver"):
                return True
            if mod == "app.planner" and "semantic_resolver" in names:
                return True
            if node.level > 0 and mod in ("semantic_resolver", "planner.semantic_resolver"):
                return True
        elif isinstance(node, ast.Import):
            if any(a.name in ("app.planner.semantic_resolver", "semantic_resolver")
                   for a in node.names):
                return True
    return False


check("deleted module file is absent", not os.path.exists(DELETED))
check("planner.py imports no deleted module", not _imports_deleted_module(PLANNER_PY))

bad = []
for root, _dirs, files in os.walk(APP_DIR):
    for name in sorted(files):
        if not name.endswith(".py"):
            continue
        path = os.path.join(root, name)
        if _imports_deleted_module(path):
            bad.append(os.path.relpath(path, BACKEND))
check("no Backend/app source imports the deleted module", not bad)

try:
    from app.planner.planner import Planner  # noqa: E402
    from app.planner.decision_engine import DecisionEngine  # noqa: E402
    _import_ok = True
except Exception:  # noqa: BLE001 - import failure is a test failure
    _import_ok = False
check("planner module still imports", _import_ok)
if _import_ok:
    pl = Planner(None, DecisionEngine(), object())
    check("Planner(None, ...) slot stays None", pl.semantic_resolver is None)
    req = {"_tool_plan": {"entity": "production", "tool": "san_luong",
                          "args": {"from": "2026-08-01", "to": "2026-08-31"}},
           "context": {"factoryCode": "TMS"}, "user_input": "x", "original_input": "x",
           "_ten_goi_bo": {}}
    out = pl._semantic_phase(req)
    check("Planner(None, ...) still runs a schema plan",
          out.get("entity") == "production" and out.get("_from_schema") is True)
else:
    check("Planner(None, ...) slot stays None", False)
    check("Planner(None, ...) still runs a schema plan", False)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, cases))
sys.exit(1 if fails else 0)
