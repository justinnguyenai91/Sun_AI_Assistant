# -*- coding: utf-8 -*-
"""4.3 RATCHET (written BEFORE the implementation; the coder must NOT edit this file):
app/planner/node_resolver.py must contain NO language knowledge and NO regex (design 4.3 section 2:
"Khong doc cau goc, khong regex/danh sach tu"; type names and type words come from B / ontology at runtime).

Rules enforced by AST scan of the module:
  - every string constant (docstrings and logger.<level>(...) message arguments excluded) must be a FIELD
    NAME of the data contract (result keys resolved/ambiguous/not_found/other_factory/candidates/leaves,
    frame keys nguyen_van/loai, index keys nodes/edges and the kg_node / kg_edge field names factory,
    node_type, node_id, code, name, aliases, rel, src_type, src_id, dst_type, dst_id) or a KEY read from the
    real config (every dict key of app/config/mo_hinh_mien.yaml and app/config/ontology.yaml, collected at
    runtime below). Type NAMES that only appear as config VALUES (e.g. a ten_loai word in vi/en/ko, or a
    node_type produced by kg.ten_loai_kg) are NOT allowed as literals: writing one in .py is exactly the
    hard-coded table / word list the design forbids.
  - every string constant must be a plain ASCII identifier (or empty): no vi/en/ko type word, no phrase with
    spaces, no punctuation separator can pass.
  - no "import re" (and no "from re import ..."); string matching goes through mo_hinh_mien.ten_chuan only,
    and the module must actually reference ten_chuan (a resolver normalizing with plain casefold fails).
  - a top-level function resolve(items, indexes, factory, b) exists (the design section 7 signature:
    indexes is {factory code: one single-factory index}).
  - the file has no non-ASCII bytes at all (no Hangul / accented Vietnamese, comments included).
  - module missing -> the module checks below all fail with that reason (no crash), final line stays in the
    _SCORE_RES form "HONG - n loi / N ca".

Mutation for the grader: add a literal such as _PREFIXES = ("may", "machine", "line") or "import re" to
node_resolver.py -> the constants / import cases go red. NODE_RESOLVER_PATH points the scan at a copy.

Run (from Backend): python tests/test_node_resolver_ratchet.py
Not registered in run_all (registration happens when lane G1 is green, per the task brief).
"""
import ast
import io
import os
import re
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


PATH = os.environ.get("NODE_RESOLVER_PATH") or os.path.join(BACKEND, "app", "planner", "node_resolver.py")

# Field names of the data contract (design sections 2 and 3). NOT a language list: no type word of any
# language and no node_type value belongs here on purpose (see docstring).
FIELD_NAMES = {
    "", "utf-8",
    "resolved", "ambiguous", "not_found", "other_factory", "candidates", "leaves",
    "nguyen_van", "loai", "items", "indexes", "factory", "version", "reason", "missing_factory_index",
    "nodes", "edges", "node_type", "node_id", "code", "name", "aliases",
    "rel", "src_type", "src_id", "dst_type", "dst_id", "source",
    # Tier-1 frame kinds for shift / stock / zone / bin, pinned by the acceptance contract: they are not
    # keys of ontology khung.doi_tuong_loai and appear nowhere as config keys, so a resolver comparing the
    # frame kind against them must be allowed these four literals. They are frame vocabulary, not user
    # language: the words a user types for these types ("ca", "kho", the Korean names, ...) still have to
    # come from B at runtime, and "khu" as a typed word is a ten_loai VALUE, not this frame kind.
    "ca", "kho", "khu", "bin",
}
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def config_keys():
    """Every dict key, at any depth, of the real B file and of ontology.yaml (collected, never copied)."""
    names = set()
    try:
        import yaml
        for rel in ("mo_hinh_mien", "ontology"):
            with open(os.path.join(BACKEND, "app", "config", rel + ".yaml"), encoding="utf-8") as f:
                doc = yaml.safe_load(f)
            stack = [doc]
            while stack:
                x = stack.pop()
                if isinstance(x, dict):
                    for k, v in x.items():
                        names.add(str(k))
                        stack.append(v)
                elif isinstance(x, list):
                    stack.extend(x)
    except Exception as e:  # noqa: BLE001
        names.add("<<config unreadable: %r>>" % (e,))
    return names


def string_constants(tree):
    """-> [(lineno, value)] of non-docstring str constants, excluding the message argument of logger.<level>(...) calls."""
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                skip.add(id(body[0].value))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("debug", "info", "warning", "error", "exception", "critical") \
                and isinstance(node.func.value, ast.Name) and node.func.value.id in ("logger", "log", "logging"):
            if node.args and isinstance(node.args[0], ast.Constant):
                skip.add(id(node.args[0]))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            out.append((node.lineno, node.value))
    return out


if not os.path.isfile(PATH):
    for _label in ("node_resolver.py exists (app/planner/node_resolver.py)",
                   "node_resolver.py parses",
                   "module has resolve(items, indexes, factory, b)",
                   "no regex in tier 2 (no `import re`)",
                   "normalization goes through mo_hinh_mien.ten_chuan",
                   "every string constant is a config key or a field name"):
        check(_label, False, "module missing: %s" % PATH)
else:
    src = open(PATH, encoding="utf-8").read()
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        tree = None
        check("node_resolver.py parses", False, e)
    if tree is not None:
        check("node_resolver.py parses", True)
        names = config_keys() | FIELD_NAMES
        sig = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "resolve"]
        check("module has resolve(items, indexes, factory, b)",
              len(sig) == 1 and [a.arg for a in sig[0].args.args] == ["items", "indexes", "factory", "b"],
              [a.arg for n in sig for a in n.args.args])
        for ln, v in string_constants(tree):
            check("line %d: string %r is a config key or a field name" % (ln, v), v in names, v)
            check("line %d: string %r is a plain ASCII identifier" % (ln, v),
                  v == "" or (all(ord(c) < 128 for c in v) and IDENT.match(v) is not None), v)
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        check("no regex in tier 2 (no `import re`)", "re" not in imported and "regex" not in imported, imported)
        imports_ten_chuan = any(isinstance(n, ast.ImportFrom)
                                and (n.module or "").endswith("mo_hinh_mien")
                                and any(a.name == "ten_chuan" for a in n.names)
                                for n in ast.walk(tree))
        uses_ten_chuan = any(isinstance(n, ast.Name) and n.id == "ten_chuan" for n in ast.walk(tree))
        uses_ten_chuan_attr = any(isinstance(n, ast.Attribute) and n.attr == "ten_chuan"
                                  for n in ast.walk(tree))
        check("normalization goes through mo_hinh_mien.ten_chuan",
              (imports_ten_chuan and uses_ten_chuan) or uses_ten_chuan_attr)
    check("module has no non-ASCII bytes (no Hangul / Vietnamese in the file at all, comments included)",
          all(b < 128 for b in open(PATH, "rb").read()))

# self-check: the scanner flags what it must (guards a vacuous ratchet)
_bad = ast.parse('X = ("may", "machine", "a b", "와")\nlogger.info("free text, ok")\ndef f():\n    "doc, string"\n')
_got = [v for _, v in string_constants(_bad)]
check("scanner: sees hard-coded type words and phrases", all(x in _got for x in ("may", "machine", "a b", "와")), _got)
check("scanner: skips docstring and logger text", "doc, string" not in _got and "free text, ok" not in _got, _got)
_allowed = config_keys() | FIELD_NAMES
check("scanner: a hard-coded type word is NOT in the allowed set", "machine" not in _allowed and "설비" not in _allowed, sorted(_allowed)[:5])
check("scanner: config keys ARE in the allowed set", {"ten_loai", "chua", "phan_loai", "kg"} <= _allowed, sorted(_allowed)[:5])

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
