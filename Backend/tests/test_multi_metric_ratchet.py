# -*- coding: utf-8 -*-
"""3.5 NHIEU ratchet: app/planner/multi_metric.py must contain NO language knowledge.

The four failed rounds (V1-V4) all hard-coded conjunctions, punctuation and Korean particles in .py. The redesign moves
language understanding to the LLM frame (tier 1); tier 2 is a pure function over ontology keys. So (design section 8):

  - AST scan of every string constant in the module (docstrings and logger.* message arguments excluded);
  - each constant must be in ALLOWED, or be a key/name read from the real config (ontology.metrics keys, tools.yaml tool names
    and entities, ontology.khung keys);
  - nothing outside that set: no conjunction ("va", "hay", "hoac", "and", "or"), no punctuation (",", ";", " "),
    no Hangul / Vietnamese-accented / any non-ASCII text, no regex.
  - module missing -> SAI (not a crash).

ALLOWED is the data-contract vocabulary of plan_metrics (result keys, frame keys, the three reasons). It is NOT a language list. G4 adds ask_separately as a third reason (a key whose tool has no template in the multi-metric path). 
If Muse needs another contract key, that is a design change: ask Opus, do not extend this set from the code lane.

Mutation for the grader: add `_SEP = (",", ";", "va", "hay", "和", "와")` or a regex string to multi_metric.py -> at least the
constants-scan cases go red.

Run (from Backend): ../.venv/bin/python tests/test_multi_metric_ratchet.py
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
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


# MULTI_METRIC_PATH lets the grader point the scan at a mutated copy
PATH = os.environ.get("MULTI_METRIC_PATH") or os.path.join(BACKEND, "app", "planner", "multi_metric.py")

# data-contract vocabulary of plan_metrics (see test_multi_metric_acceptance.py docstring)
ALLOWED = {
    "", "runs", "unsupported", "clarify", "metric", "tool", "args", "name", "reason",
    "no_tool", "not_recognized", "ask_separately",
    "chi_so", "chua_hieu", "loai", "nguyen_van", "thoi_gian", "kieu", "cum_ky_nguyen_van", "ky", "khong_co",
    "metrics", "entity", "khung", "max_metrics_per_question", "prior_frame",
    "too_many_metrics", "mixed_periods", "no_period",
}
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CONNECTORS = {"va", "và", "hay", "hoac", "hoặc", "and", "or", "vs", "with", "또는", "와", "과", "하고", "랑"}


def config_names():
    names = set()
    try:
        import yaml
        for rel, path in (("tools", ("tools",)), ("ontology", ())):
            f = os.path.join(BACKEND, "app", "config", rel + ".yaml")
            doc = yaml.safe_load(open(f, encoding="utf-8"))
            if rel == "tools":
                for t in doc.get("tools", []):
                    names.update({str(t.get("name")), str(t.get("entity"))})
            else:
                names.update(str(k) for k in (doc.get("metrics") or {}))
                names.update(str(k) for k in (doc.get("khung") or {}))
                for m in (doc.get("metrics") or {}).values():
                    if isinstance(m, dict) and m.get("entity"):
                        names.add(str(m["entity"]))
                # GS E439: entity definitions are config too. A string that
                # names a real config section or entity field (ontology top
                # level, entities.<name>.<field>) is a config key, not
                # language knowledge; the guard still bans connectors,
                # punctuation, non-ASCII text and regex.
                names.update(str(k) for k in doc)
                for definition in (doc.get("entities") or {}).values():
                    if isinstance(definition, dict):
                        names.update(str(k) for k in definition)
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
    # f-strings keep their literal pieces as Constant inside JoinedStr: covered above, and flagged separately below
    return out


if not os.path.isfile(PATH):
    check("multi_metric.py exists (app/planner/multi_metric.py)", False, PATH)
else:
    src = open(PATH, encoding="utf-8").read()
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        tree = None
        check("multi_metric.py parses", False, e)
    if tree is not None:
        names = config_names() | ALLOWED
        consts = string_constants(tree)
        check("module has at least one function plan_metrics",
              any(isinstance(n, ast.FunctionDef) and n.name == "plan_metrics" for n in tree.body))
        for ln, v in consts:
            check("line %d: string %r is not a connector" % (ln, v), v.strip().lower() not in CONNECTORS, v)
            check("line %d: string %r is pure ASCII (no Hangul / accented Vietnamese)" % (ln, v), all(ord(c) < 128 for c in v), v)
            check("line %d: string %r has no punctuation / whitespace separator" % (ln, v),
                  v == "" or IDENT.match(v) is not None, v)
            check("line %d: string %r is a contract key or a config name" % (ln, v), v in names, v)
        check("no f-string with a literal separator (f-strings can hide a separator)",
              not any(isinstance(n, ast.JoinedStr) for n in ast.walk(tree)))
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        check("no regex in tier 2 (no `import re`)", "re" not in imported, imported)
        check("no sentence in the signature: plan_metrics reads frame, not the user's text",
              not any(isinstance(n, ast.arg) and n.arg in ("text", "sentence", "cau", "user_input", "query")
                      for n in ast.walk(tree)))
    check("module has no non-ASCII bytes (no Hangul / Vietnamese in the file at all, comments included)",
          all(b < 128 for b in open(PATH, "rb").read()))

# self-check: the scanner flags what it must (guards a vacuous ratchet)
_bad = ast.parse('X = (",", ";", "va", "hay", "와", "a b")\nlogger.info("free text, ok")\ndef f():\n    "doc, string"\n')
_got = [v for _, v in string_constants(_bad)]
check("scanner: sees separators/connectors", all(x in _got for x in (",", ";", "va", "hay", "와", "a b")), _got)
check("scanner: skips docstring and logger text", "doc, string" not in _got and "free text, ok" not in _got, _got)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
