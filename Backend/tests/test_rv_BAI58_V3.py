# -*- coding: utf-8 -*-
"""RV BAI58 v3 — cross-review checks for MUSE-BAI58-V3.

Expectations come from the task statement only (fail-fast policy (a)):
  * Every config YAML load goes through yaml_chat.nap_chat; a syntax
    error or a duplicate key raises YamlChatLoi with file name + line.
    There must be no remaining "error -> empty + warning" branch for
    syntax / duplicate-key errors in any config loader.
  * The AST ratchet in tests/test_bai58_v3.py must keep every PyYAML
    load entry point out of app/ outside yaml_chat.py, not only the
    two names it currently lists: a loader written with any other
    entry point loads config YAML while silently swallowing
    duplicate keys, which is exactly what the policy forbids.
Controls (valid data must keep working) use hand-written expectations:
merge-key override follows the YAML spec (explicit key wins, earlier
merge source wins) and a valid alias file yields its real entries.

Run on the reviewed (patched) tree: python tests/test_rv_BAI58_V3.py
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml

from app.adapters.dw_reader import _kg_aliases
from app.yaml_chat import YamlChatLoi, YamlTrungKhoa, check_all, nap_chat

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


BACKEND = Path(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def _write(body, name="ten_goi.yaml"):
    path = os.path.join(tempfile.mkdtemp(), name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    return path


def _raised(fn):
    try:
        fn()
    except YamlChatLoi as e:
        return e
    except Exception as e:
        return ("other", e)
    return None


# ---- Finding 1: dw_reader._kg_aliases must not swallow YamlChatLoi ----
# Entry shape mirrors the real app/config/ten_goi.yaml (FAC01 / BASE).
VALID_ALIAS = (
    "ten_goi:\n"
    "- dong: 1\n  nha_may: FAC01\n  loai: line\n  ten_goi: BASE\n"
    "  ma: BA00\n  ten_danh_muc: BASE\n"
)
DUP_ALIAS = VALID_ALIAS + "ten_goi:\n- dong: 2\n  nha_may: FAC01\n"
BROKEN_ALIAS = "ten_goi: [1,\n  : : :\n"

err = _raised(lambda: _kg_aliases("FAC01", alias_path=_write(DUP_ALIAS)))
check("kg_aliases duplicate key raises YamlChatLoi", isinstance(err, YamlChatLoi), err)
err = _raised(lambda: _kg_aliases("FAC01", alias_path=_write(BROKEN_ALIAS)))
check("kg_aliases syntax error raises YamlChatLoi", isinstance(err, YamlChatLoi), err)
entries = _kg_aliases("FAC01", alias_path=_write(VALID_ALIAS))
check("kg_aliases valid file returns the FAC01 BASE entry",
      len(entries) == 1 and entries[0]["alias"] == "BASE" and entries[0]["code"] == "BA00",
      entries)

# ---- Finding 2: the ratchet must catch every yaml load entry point ----
# Harm proof, in-process: these entry points load a duplicate-key
# document and silently keep the last value, like safe_load does.
DUP_DOC = "a: 1\na: 2\n"
harm = (
    yaml.full_load(io.StringIO(DUP_DOC)) == {"a": 2}
    and getattr(yaml, "safe_load")(io.StringIO(DUP_DOC)) == {"a": 2}
    and list(yaml.safe_load_all(io.StringIO(DUP_DOC))) == [{"a": 2}]
)
BYPASS_MODULE = (
    "import yaml\n"
    "from yaml import full_load\n\n\n"
    "def via_full(f):\n    return yaml.full_load(f)\n\n\n"
    "def via_unsafe(f):\n    return yaml.unsafe_load(f)\n\n\n"
    "def via_getattr(f):\n    return getattr(yaml, 'safe_load')(f)\n\n\n"
    "def via_all(f):\n    return list(yaml.safe_load_all(f))\n\n\n"
    "def via_from(f):\n    return full_load(f)\n"
)
mut_root = Path(tempfile.mkdtemp())
mut_backend = mut_root / "Backend"
shutil.copytree(BACKEND, mut_backend, ignore=shutil.ignore_patterns("__pycache__"))
(mut_backend / "app" / "planner" / "zz_rv_bypass.py").write_text(BYPASS_MODULE, encoding="utf-8")
proc = subprocess.run(
    [sys.executable, "tests/test_bai58_v3.py"], cwd=str(mut_backend),
    capture_output=True, text=True, timeout=600)
check("reviewed ratchet rejects a module using full_load / unsafe_load / "
      "safe_load_all / getattr / from-import load entry points",
      harm and proc.returncode != 0,
      (proc.returncode, proc.stdout.strip().splitlines()[-1:] if proc.stdout.strip() else proc.stderr[-200:]))

# ---- Controls: nap_chat semantics and check_all stay correct ----
merge_doc = "base: &b\n  a: 1\n  b: 2\nx:\n  <<: *b\n  b: 99\n"
with io.StringIO(merge_doc) as f:
    pass
p = _write(merge_doc, "merge.yaml")
with open(p, encoding="utf-8") as f:
    merged = nap_chat(f)
check("merge key: explicit key overrides merged value", merged["x"] == {"a": 1, "b": 99}, merged)

p = _write("items:\n  - k: 1\n    k: 2\n", "nested.yaml")
def _load_nested():
    with open(p, encoding="utf-8") as f:
        return nap_chat(f)
err = _raised(_load_nested)
check("duplicate key inside list-of-dict raises YamlTrungKhoa", isinstance(err, YamlTrungKhoa), err)

loaded = check_all()
# MUSE-B108: 16 files, not 15 — the 16th is app/config/rerun.yaml,
# added by MUSE-B108 v1 for the closed retry-phrase set.
# KHOAN-DON-DO-V2: 17 files — the 17th is app/config/tra_kho_schema.yaml,
# loaded by app/adapters/tra_kho_llm.py for the tra_kho table gate.
# KHOAN-49: 18 files — the 18th is app/config/screen_api_paths.yaml,
# loaded by app/mes_screens/catalog.py for the screen API path overrides.
check("check_all loads every app/config yaml (18 files)",
      len(loaded) == 18 and loaded == sorted(loaded), len(loaded))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
