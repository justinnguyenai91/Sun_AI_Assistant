# -*- coding: utf-8 -*-
"""KHOAN-B8-HAI-NHA-MAY-V2 — group 4, round 2: the REAL run path for a
two-factory scope (owner rule H62=a + the asker's MES-token policy).

Round 1 left the combined scope in the plan (args.factory "FAC01+DJVN1")
but nothing ran it: the planner took the single session factoryCode and
called MES once. The rule for the run path, stated in words:

  (1) split the combined scope into its factories;
  (2) intersect with the factories the asker is permitted to use, anchored
      on the asker's SESSION factory (context.factoryCode, the factory of
      the MES token they are logged in with): permitted is that session
      factory plus the other factories the existing permission source
      thuc_the.nha_may_co_quyen(session factory) confirms for the token
      (round 3: scope order never grants permission — a scope factory
      listed first but outside that set is denied; with no session
      factory, no scope factory counts as the asker's own);
  (3) run the tool once per permitted factory and keep the results
      separate per factory (factory_parts), never one merged figure;
  (4) a factory without permission is named as denied and is never
      queried, so none of its figures can appear.

The MES side is a hand-written fake: factory FAC01 answers qty 111,
DJVN1 answers qty 222. Expectations are written from the rule above;
no sentence or figure comes from the real chat fixture.
Run: python tests/test_khoan_nhom4_v2.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import asyncio
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes  # noqa: E402
from app.planner import thuc_the  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


FAKE_QTY = {"FAC01": 111, "DJVN1": 222}
CALLS = []
PERMITTED_OTHERS = []


async def _fake_single(req):
    ctx = req.get("context") or {}
    tp = req.get("_tool_plan") or {}
    fc = ctx.get("factoryCode")
    CALLS.append({"ctx": fc, "args_factory": (tp.get("args") or {}).get("factory"),
                  "factoryCodes": ctx.get("factoryCodes")})
    return {"data": [{"factoryCode": fc, "qty": FAKE_QTY[fc]}], "count": 1}


async def _fake_quyen(fac_api, args=None):
    return list(PERMITTED_OTHERS)


def _run(factory_arg, others, ctx_codes=None, session="FAC01"):
    global PERMITTED_OTHERS
    PERMITTED_OTHERS = list(others)
    del CALLS[:]
    planner = Planner(SemanticResolver(), None, None)
    planner._execute_single = _fake_single
    ctx = {"factoryCode": session} if session else {}
    if ctx_codes is not None:
        ctx["factoryCodes"] = ctx_codes
    req = {"_tool_plan": {"kind": "data", "tool": "san_luong", "entity": "production",
                           "args": {"factory": factory_arg, "from": "2026-09-01", "to": "2026-09-30"}},
           "context": ctx, "user_input": "scope question", "original_input": "scope question"}
    data_notes.begin()
    resp = asyncio.run(planner.execute(req))
    notes = [str(n) for n in (data_notes.snapshot().get("notes") or [])]
    return resp, notes


_real_quyen = thuc_the.nha_may_co_quyen
thuc_the.nha_may_co_quyen = _fake_quyen
try:
    # --- (a) permission for both: one call per factory, two separate results
    resp, notes = _run("FAC01+DJVN1", ["DJVN1"])
    check("A1 two MES calls, one per factory in scope order",
          [c["ctx"] for c in CALLS] == ["FAC01", "DJVN1"], CALLS)
    check("A2 each call carries its own single factory in the plan args",
          [c["args_factory"] for c in CALLS] == ["FAC01", "DJVN1"], CALLS)
    parts = resp.get("factory_parts") or []
    check("A3 results stay separate: one part per factory",
          [p.get("factory") for p in parts] == ["FAC01", "DJVN1"], parts)
    check("A4 each part holds only its own factory's figure",
          len(parts) == 2 and [r.get("qty") for r in parts[0]["data"]] == [111]
          and [r.get("qty") for r in parts[1]["data"]] == [222], parts)
    check("A5 no merged figure: no row or part sums the two factories",
          all(r.get("qty") in (111, 222) for r in resp.get("data") or [])
          and not resp.get("denied_factories"), resp.get("data"))

    # --- (b) permission for TMS only: DJVN is named denied, never queried
    resp, notes = _run("FAC01+DJVN1", [])
    check("B1 only the permitted factory is queried",
          [c["ctx"] for c in CALLS] == ["FAC01"], CALLS)
    check("B2 the denied factory is named in the response",
          resp.get("denied_factories") == ["DJVN1"], resp.get("denied_factories"))
    check("B3 no DJVN figure anywhere in the answer data",
          all(r.get("qty") == 111 for r in resp.get("data") or [])
          and [p.get("factory") for p in resp.get("factory_parts") or []] == ["FAC01"], resp.get("data"))
    check("B4 a user-visible note names the denied factory",
          any("DJVN" in n for n in notes), notes)

    # --- (c) a single-factory question runs exactly as before
    resp, notes = _run("FAC01", ["DJVN1"])
    check("C1 single factory: one call, plan args untouched",
          len(CALLS) == 1 and CALLS[0]["args_factory"] == "FAC01", CALLS)
    check("C2 single factory: no scope fan-out fields are added",
          "factory_parts" not in resp and "denied_factories" not in resp, list(resp))
    resp, notes = _run("", ["DJVN1"])
    check("C3 no factory in the plan: the normal single path runs once",
          len(CALLS) == 1 and "factory_parts" not in resp, CALLS)

    # --- (d) round 3: session DJVN, permission DJVN only, scope TMS+DJVN.
    # The scope's first factory (TMS) is not the asker's own: it must be
    # denied and never queried, even though the scope lists it first.
    resp, notes = _run("FAC01+DJVN1", [], session="DJVN1")
    check("D1 only the session factory is queried",
          [c["ctx"] for c in CALLS] == ["DJVN1"], CALLS)
    check("D2 the scope-first factory is named denied",
          resp.get("denied_factories") == ["FAC01"], resp.get("denied_factories"))
    check("D3 a user-visible note names the denied factory (TMS)",
          any("TMS" in n for n in notes), notes)
    check("D4 no TMS figure anywhere in the answer data",
          all(r.get("qty") == 222 for r in resp.get("data") or [])
          and [p.get("factory") for p in resp.get("factory_parts") or []] == ["DJVN1"], resp.get("data"))

    # --- (e) round 3: session DJVN, permission for both factories
    resp, notes = _run("FAC01+DJVN1", ["FAC01"], session="DJVN1")
    check("E1 both factories are queried, in scope order",
          [c["ctx"] for c in CALLS] == ["FAC01", "DJVN1"], CALLS)
    parts = resp.get("factory_parts") or []
    check("E2 results stay separate per factory, in scope order",
          [p.get("factory") for p in parts] == ["FAC01", "DJVN1"]
          and len(parts) == 2 and [r.get("qty") for r in parts[0]["data"]] == [111]
          and [r.get("qty") for r in parts[1]["data"]] == [222], parts)
    check("E3 nothing is denied when the token covers both",
          not resp.get("denied_factories"), resp.get("denied_factories"))

    # --- (f) round 3: session TMS, permission TMS only (case (b) restated
    # with the session factory named explicitly) still holds
    resp, notes = _run("FAC01+DJVN1", [], session="FAC01")
    check("F1 only the session factory is queried",
          [c["ctx"] for c in CALLS] == ["FAC01"], CALLS)
    check("F2 the other factory is named denied",
          resp.get("denied_factories") == ["DJVN1"], resp.get("denied_factories"))
finally:
    thuc_the.nha_may_co_quyen = _real_quyen

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
