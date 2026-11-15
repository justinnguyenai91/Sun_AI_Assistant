# -*- coding: utf-8 -*-
"""Ratchet: every MES endpoint path Sun calls is classified in the
endpoint_auth block of app/config/mes_catalog.yaml (work KHOAN-TOKEN-PHANLOAI,
owner decision E255: three endpoints are public by design because the MES
API backs a 24/7 TV screen with no login; the rest are token_checked).

How the called paths are collected (same sources S2 probed):
  - app/config/templates.yaml: parsed with yaml; every string value that is
    exactly a path containing 'search' counts.
  - app/config/mes_catalog.yaml: the existing loader
    app.adapters.mes_catalog._load_endpoints() supplies the catalogue paths.
  - app/adapters/*.py: parsed with ast; every string constant that is
    exactly a path containing 'search' counts (docstrings and comments are
    not standalone path constants, so prose mentions do not count).
The endpoint_auth block itself is documentation only: no runtime code reads
it, and this test never calls the network or MES.

Prints "DAT - 0 loi / n ca" or "HONG - k loi / n ca"; exit code 1 on failure.
Run: python3 tests/test_mes_endpoint_auth_catalog.py (from Backend).
"""
import ast
import glob
import io
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

CONFIG_DIR = os.path.join(BACKEND, "app", "config")
MES_CATALOG_YAML = os.path.join(CONFIG_DIR, "mes_catalog.yaml")
TEMPLATES_YAML = os.path.join(CONFIG_DIR, "templates.yaml")
ADAPTERS_GLOB = os.path.join(BACKEND, "app", "adapters", "*.py")

ALLOWED_AUTH = {"token_checked", "public_by_design", "unmeasured"}
# Pinned by the brief (S2 probe 15/11, owner decision E255): exactly these
# three endpoints are public by design. Adding or removing one must fail
# here until a new probe is recorded.
PUBLIC_BY_DESIGN_PINNED = {
    "/productionOrder/search",
    "/factory-configuration/search",
    "/stock-management/stock/search-v2",
}
_PATH_RE = re.compile(r"^/[A-Za-z0-9_\-.]+(/[A-Za-z0-9_\-.]+)+$")

_failures = []
_total = 0


def check(label, ok):
    global _total
    _total += 1
    if not ok:
        _failures.append(label)
        print("SAI:", label)


def _is_search_path(value):
    return isinstance(value, str) and "search" in value and bool(_PATH_RE.match(value))


def _walk_strings(node, out):
    if isinstance(node, str):
        out.add(node)
    elif isinstance(node, dict):
        for key, value in node.items():
            _walk_strings(key, out)
            _walk_strings(value, out)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _walk_strings(item, out)


def collect_called_paths():
    """Every MES search path Sun calls, from templates / mes_catalog / adapters."""
    paths = set()
    with open(TEMPLATES_YAML, encoding="utf-8") as handle:
        strings = set()
        _walk_strings(yaml.safe_load(handle), strings)
    paths.update(s for s in strings if _is_search_path(s))
    from app.adapters import mes_catalog
    paths.update(p for p in mes_catalog._load_endpoints().values() if _is_search_path(p))
    for filename in glob.glob(ADAPTERS_GLOB):
        with open(filename, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and _is_search_path(node.value):
                paths.add(node.value)
    return paths


def load_endpoint_auth():
    with open(MES_CATALOG_YAML, encoding="utf-8") as handle:
        doc = yaml.safe_load(handle) or {}
    block = doc.get("endpoint_auth") if isinstance(doc, dict) else None
    return block if isinstance(block, list) else None


def main():
    called = collect_called_paths()
    check("collection finds at least one called path", len(called) > 0)
    block = load_endpoint_auth()
    check("endpoint_auth block exists in mes_catalog.yaml", block is not None)
    entries = {}
    if block is not None:
        well_formed = True
        for entry in block:
            if not isinstance(entry, dict) or not _is_search_path(entry.get("path")):
                well_formed = False
                continue
            if entry["path"] in entries:
                check("no duplicate endpoint_auth path: %s" % entry["path"], False)
            entries[entry["path"]] = entry
        check("every endpoint_auth entry is a mapping with a search path", well_formed)
    for path in sorted(called):
        check("called path is classified: %s" % path, path in entries)
    for path in sorted(entries):
        entry = entries[path]
        check("classified path is still called: %s" % path, path in called)
        check("auth value allowed for %s: %r" % (path, entry.get("auth")),
              entry.get("auth") in ALLOWED_AUTH)
        check("measured note present for %s" % path,
              isinstance(entry.get("measured"), str) and bool(entry["measured"].strip()))
        if entry.get("auth") == "public_by_design":
            check("public_by_design note present for %s" % path,
                  isinstance(entry.get("note"), str) and bool(entry["note"].strip()))
    public_paths = {p for p, e in entries.items() if e.get("auth") == "public_by_design"}
    check("public_by_design set is exactly the pinned three: %s" % sorted(public_paths),
          public_paths == PUBLIC_BY_DESIGN_PINNED)
    if _failures:
        print("HONG - %d loi / %d ca" % (len(_failures), _total))
        return 1
    print("DAT - 0 loi / %d ca" % _total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
