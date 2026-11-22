# -*- coding: utf-8 -*-
"""E975B: every fake mes_gateway.request in the 9 OEE suites must accept the
real request signature (mes_gateway.request), including cacheable (E941).

The fake req/req2 functions live in test modules that run their whole suite
at import time, so this file does NOT import those modules. It parses each
test file with ast and rebuilds each fake async def's parameter list as an
inspect.Signature (the fake body is never run). A
stand-in that only binds its arguments to that signature is then called with
every named keyword of the real signature. A fake that records calls as a
tuple must record its own cacheable argument (checked on the ast).

Sensitivity check: the same acceptance check is run against a copy of the
real signature extended with one extra keyword. Every fake must REJECT that
copy, proving this test would go red the next time the real signature drifts.

Run: python tests/test_e975b_fake_gateway_signature.py (from Backend).
"""
import asyncio
import ast
import inspect
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import mes_gateway  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


FAKE_FILES = (
    "test_oee_b08e.py",
    "test_oee_b08e1_pha.py",
    "test_oee_b08e1_pha2.py",
    "test_phan_trang_muse.py",
    "test_muse_c20_tester.py",
    "test_b72_tester.py",
    "test_b72b_tester.py",
    "test_oee_b53c.py",
    "test_oee_b53c_qa.py",
)


def _literal_default(node):
    """Default value of a parameter as a literal; non-literal -> None."""
    try:
        return ast.literal_eval(node)
    except ValueError:
        return None


def _signature_from_ast(node):
    """inspect.Signature rebuilt from the fake's own parameter list (names,
    kinds, literal defaults); the fake's body is never run."""
    P = inspect.Parameter
    a = node.args
    pos = list(a.posonlyargs) + list(a.args)
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    params = []
    for arg, d in zip(pos, defaults):
        kind = P.POSITIONAL_ONLY if arg in a.posonlyargs else P.POSITIONAL_OR_KEYWORD
        params.append(P(arg.arg, kind, default=P.empty if d is None else _literal_default(d)))
    if a.vararg:
        params.append(P(a.vararg.arg, P.VAR_POSITIONAL))
    for arg, d in zip(a.kwonlyargs, a.kw_defaults):
        params.append(P(arg.arg, P.KEYWORD_ONLY, default=P.empty if d is None else _literal_default(d)))
    if a.kwarg:
        params.append(P(a.kwarg.arg, P.VAR_KEYWORD))
    return inspect.Signature(params)


def _signature_stand_in(sig):
    """Async callable whose only behaviour is binding its arguments to sig:
    a call the real fake would reject with TypeError is rejected here too."""
    async def stand_in(*args, **kwargs):
        sig.bind(*args, **kwargs)
    stand_in.__signature__ = sig
    return stand_in


def _recorded_tuples(node):
    """Tuples the fake appends to calls / _calls, as lists of element nodes."""
    out = []
    for sub in ast.walk(node):
        if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                and sub.func.attr == "append" and isinstance(sub.func.value, ast.Name)
                and sub.func.value.id in ("calls", "_calls") and sub.args
                and isinstance(sub.args[0], ast.Tuple)):
            out.append(sub.args[0].elts)
    return out


def _extract_fakes(path):
    """Return [(name, stand_in, recorded_tuples)] for every async def
    req/req2 in the file."""
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name in ("req", "req2"):
            found.append(("%s:%s" % (os.path.basename(path), node.name),
                          _signature_stand_in(_signature_from_ast(node)), _recorded_tuples(node)))
    return found


def _accepts(fn, kwargs):
    """True if calling fn with these kwargs raises no TypeError."""
    try:
        asyncio.run(fn("GET", "http://x", **kwargs))
    except TypeError:
        return False
    except Exception:  # noqa: BLE001 - any other error means the call got through
        return True
    return True


REAL_SIG = inspect.signature(mes_gateway.request)
REAL_KWARGS = {
    "params": {},
    "json_body": None,
    "headers": {},
    "timeout": 120,
    "verify": True,
    "retries": 3,
    "cacheable": False,
    "nhi_phan": False,
}
check("real signature has the expected named kwargs",
      set(REAL_KWARGS) <= set(REAL_SIG.parameters), list(REAL_SIG.parameters))

fakes = []
for fname in FAKE_FILES:
    fakes.extend(_extract_fakes(os.path.join(os.path.dirname(__file__), fname)))
check("found all 11 fake req/req2 definitions in the 9 files", len(fakes) == 11, len(fakes))

for label, fn, recorded in fakes:
    params = list(inspect.signature(fn).parameters)
    check("%s: parameter names match the real signature" % label,
          params == list(REAL_SIG.parameters), params)
    check("%s: accepts every named kwarg of the real signature" % label,
          _accepts(fn, REAL_KWARGS), label)
    for elts in recorded:
        if len(elts) >= 4:
            check("%s: recorded call carries the cacheable argument" % label,
                  isinstance(elts[3], ast.Name) and elts[3].id == "cacheable", ast.dump(elts[3]))

# Sensitivity: a copy of the real signature with one extra keyword must be
# rejected by every fake, otherwise this test could not catch future drift.
async def _future_request(method, url, *, params=None, json_body=None, headers=None,
                          timeout=60, verify=True, retries=3, cacheable=True,
                          nhi_phan=False, future_kwarg=None):
    return None


FUTURE_KWARGS = dict(REAL_KWARGS)
FUTURE_KWARGS["future_kwarg"] = None
check("future signature copy really has one extra kwarg",
      "future_kwarg" in inspect.signature(_future_request).parameters)
for label, fn, _calls in fakes:
    check("%s: rejects a signature with one extra kwarg" % label,
          not _accepts(fn, FUTURE_KWARGS), label)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
