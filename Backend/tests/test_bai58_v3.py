# -*- coding: utf-8 -*-
"""BAI58 v3 — every config YAML load goes through yaml_chat.nap_chat.

Checks, with expectations taken from the task statement only:
  1. check_all() loads exactly the *.yaml files under app/config/.
  2. For every real config file, nap_chat gives the same data as
     yaml.safe_load (valid YAML must load identically).
  3. Duplicate keys and syntax errors raise YamlChatLoi carrying the
     file name and a line (fail fast, no silent {} fallback).
  4. Ratchet (AST): no PyYAML load entry point in app/ outside
     yaml_chat.py: load / safe_load / full_load / unsafe_load and
     their *_load_all variants, including `from yaml import <func>`,
     aliases such as `import yaml as y`, `getattr(yaml, <name>)`
     (a non-constant name is also rejected), and
     `yaml.__dict__[<name>]`. The entry-point list lives in the
     single LOAD_FUNCS constant below. Exceptions are declared by
     file with a reason, never by function name.
  5. Migrated loaders propagate YamlChatLoi for broken YAML while
     keeping their documented fallbacks for a missing file, a missing
     key, or a wrong type.
  6. The app startup hook (lifespan) calls check_all() before the
     frame-config validation, outside any try block.

Run: python tests/test_bai58_v3.py (from Backend).
"""
import ast
import io
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml

from app import yaml_chat
from app.planner import chi_so as chi_so_mod
from app.planner.domain_registry import _read_yaml as registry_read_yaml
from app.ai import nhan_dinh as nhan_dinh_mod
from app.ai import phep_tinh as phep_tinh_mod
from app.adapters import oee_service as oee_mod
from app.adapters.tra_kho_llm import nap_schema as tra_kho_nap_schema
from app.semantic.loader import SemanticConfigLoader
from app.yaml_chat import YamlChatLoi, YamlTrungKhoa, check_all, nap_chat

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(BACKEND, "app")
CONFIG_DIR = Path(APP_DIR) / "config"


def _write_tmp(body):
    fd, path = tempfile.mkstemp(suffix=".yaml")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(body)
    return path


def _nap_file(path):
    with open(path, encoding="utf-8") as f:
        return nap_chat(f)


def _raised_by(fn):
    try:
        fn()
    except YamlChatLoi as e:
        return e
    except Exception as e:  # any other error is a different failure
        return ("other", e)
    return None


# ---- 1 + 2. check_all covers app/config, valid data is identical ----
loaded = check_all()
expected = sorted(CONFIG_DIR.glob("*.yaml"))
check("check_all returns every app/config yaml, sorted", loaded == expected, loaded)
check("app/config has yaml files to check", len(expected) > 0, len(expected))
for path in expected:
    with path.open("r", encoding="utf-8") as f:
        via_nap = nap_chat(f)
    with path.open("r", encoding="utf-8") as f:
        via_safe = yaml.safe_load(f)
    check("config %s: nap_chat == safe_load" % path.name, via_nap == via_safe,
          (via_nap, via_safe))

# ---- 3. Duplicate key / syntax error through nap_chat ----
dup_path = _write_tmp("a: 1\na: 2\n")
err = _raised_by(lambda: _nap_file(dup_path))
check("duplicate key -> YamlTrungKhoa", isinstance(err, YamlTrungKhoa), err)
if isinstance(err, YamlChatLoi):
    check("duplicate-key message has file name and line",
          os.path.basename(dup_path) in str(err) and ("dong" in str(err) or "line" in str(err)),
          str(err))
bad_path = _write_tmp("a: [1,\n  : : :\n")
err = _raised_by(lambda: _nap_file(bad_path))
check("syntax error -> YamlChatLoi, not YamlTrungKhoa",
      isinstance(err, YamlChatLoi) and not isinstance(err, YamlTrungKhoa), err)
if isinstance(err, YamlChatLoi):
    check("syntax-error message has file name and line",
          os.path.basename(bad_path) in str(err) and ("dong" in str(err) or "line" in str(err)),
          str(err))

# ---- 4. Ratchet: no yaml load call in app/ outside yaml_chat.py ----
# Declared by file with a reason; empty: no config-independent YAML
# string load remains in app/, and yaml.safe_dump (a write, in
# app/dw/ten_goi.py) is not a load and needs no exception.
EXCEPTIONS = {}


# Single source of truth for every PyYAML load entry point the ratchet
# must keep out of app/ outside yaml_chat.py (S2 round 2).
LOAD_FUNCS = frozenset({
    "load", "safe_load", "full_load", "unsafe_load",
    "load_all", "safe_load_all", "full_load_all", "unsafe_load_all",
})


def _yaml_load_lines(tree):
    aliases = set()
    imported = set()
    bad = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "yaml":
                    aliases.add(a.asname or "yaml")
        elif isinstance(node, ast.ImportFrom) and node.module == "yaml":
            for a in node.names:
                if a.name == "*":
                    bad.add(node.lineno)
                elif a.name in LOAD_FUNCS:
                    imported.add(a.asname or a.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in LOAD_FUNCS:
            if isinstance(node.value, ast.Name) and node.value.id in aliases:
                bad.add(node.lineno)
        elif isinstance(node, ast.Name) and node.id in imported:
            bad.add(node.lineno)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2:
                target, name = node.args[0], node.args[1]
                if isinstance(target, ast.Name) and target.id in aliases:
                    if not isinstance(name, ast.Constant):
                        bad.add(node.lineno)
                    elif isinstance(name.value, str) and name.value in LOAD_FUNCS:
                        bad.add(node.lineno)
        elif isinstance(node, ast.Subscript):
            value = node.value
            if (isinstance(value, ast.Attribute) and value.attr == "__dict__"
                    and isinstance(value.value, ast.Name) and value.value.id in aliases):
                key = node.slice
                if not isinstance(key, ast.Constant):
                    bad.add(node.lineno)
                elif isinstance(key.value, str) and key.value in LOAD_FUNCS:
                    bad.add(node.lineno)
    return sorted(bad)


ratchet_bad = []
for root, dirs, files in os.walk(APP_DIR):
    dirs[:] = [d for d in dirs if d != "__pycache__"]
    for name in files:
        if not name.endswith(".py"):
            continue
        full = os.path.join(root, name)
        rel = os.path.relpath(full, BACKEND)
        tree = ast.parse(open(full, encoding="utf-8").read())
        lines = _yaml_load_lines(tree)
        if rel == os.path.join("app", "yaml_chat.py"):
            check("yaml_chat.py has exactly one yaml.load (the _Chat loader)",
                  len(lines) == 1, lines)
            continue
        if lines and rel not in EXCEPTIONS:
            ratchet_bad.append((rel, lines))
check("no PyYAML load entry point in app/ outside yaml_chat.py", not ratchet_bad,
      ratchet_bad)
check("every ratchet exception has a reason",
      all(isinstance(v, str) and v.strip() for v in EXCEPTIONS.values()), EXCEPTIONS)

# ---- 5. Migrated loaders: broken YAML raises, missing file falls back ----
missing = os.path.join(tempfile.mkdtemp(), "missing.yaml")
check("chi_so broken YAML raises YamlChatLoi",
      isinstance(_raised_by(lambda: chi_so_mod.so_chi_so(bad_path)), YamlChatLoi))
check("chi_so missing file -> {}", chi_so_mod.so_chi_so(missing) == {})
check("chi_so wrong-type chi_so -> {}",
      chi_so_mod.so_chi_so(_write_tmp("chi_so: [1, 2]\n")) == {})
check("nhan_dinh broken YAML raises YamlChatLoi",
      isinstance(_raised_by(lambda: nhan_dinh_mod.nap_nguong(bad_path)), YamlChatLoi))
check("nhan_dinh missing file -> {}", nhan_dinh_mod.nap_nguong(missing) == {})
check("phep_tinh broken YAML raises YamlChatLoi",
      isinstance(_raised_by(lambda: phep_tinh_mod.nap_tu_khoa(bad_path)), YamlChatLoi))
check("phep_tinh missing file -> []", phep_tinh_mod.nap_tu_khoa(missing) == [])
check("domain_registry broken YAML raises YamlChatLoi",
      isinstance(_raised_by(lambda: registry_read_yaml(Path(bad_path))), YamlChatLoi))
check("domain_registry valid YAML loads", registry_read_yaml(Path(_write_tmp("a: 1\n"))) == {"a": 1})
check("tra_kho schema broken YAML raises YamlChatLoi, not SchemaLoi",
      isinstance(_raised_by(lambda: tra_kho_nap_schema(bad_path)), YamlChatLoi))
sem_dir = tempfile.mkdtemp()
with open(os.path.join(sem_dir, "metrics.yaml"), "w", encoding="utf-8") as f:
    f.write("a: [1,\n  : : :\n")
with open(os.path.join(sem_dir, "rules.yaml"), "w", encoding="utf-8") as f:
    f.write("rules: []\n")
check("semantic loader broken YAML raises YamlChatLoi",
      isinstance(_raised_by(lambda: SemanticConfigLoader(Path(sem_dir)).load()), YamlChatLoi))

old_path, old_cache = oee_mod._ONTOLOGY_PATH, oee_mod._LINE_TIN_CAY
try:
    oee_mod._LINE_TIN_CAY = None
    oee_mod._ONTOLOGY_PATH = bad_path
    check("oee_service broken ontology raises YamlChatLoi",
          isinstance(_raised_by(oee_mod._doc_line_tin_cay), YamlChatLoi))
    oee_mod._LINE_TIN_CAY = None
    oee_mod._ONTOLOGY_PATH = missing
    check("oee_service missing ontology -> {}", oee_mod._doc_line_tin_cay() == {})
finally:
    oee_mod._ONTOLOGY_PATH, oee_mod._LINE_TIN_CAY = old_path, old_cache

# ---- 6. Startup wiring ----
app_src = open(os.path.join(APP_DIR, "app.py"), encoding="utf-8").read()
try:
    life = app_src.index("async def lifespan")
    call = app_src.index("check_all()", life)
    frame = app_src.index("_validate_frame_config()", life)
except ValueError as e:
    check("app lifespan calls check_all() before frame-config validation", False, e)
    check("check_all() in lifespan is not inside a try block", False, e)
else:
    check("app lifespan calls check_all() before frame-config validation", life < call < frame,
          (life, call, frame))
    check("check_all() in lifespan is not inside a try block", "try:" not in app_src[life:call])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)


