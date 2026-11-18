# -*- coding: utf-8 -*-
"""E312 - planner OEE graft budget comes from the plan fields, not the raw wording.

_attach_real_oee waits 180s when the user asked for OEE (or OA/OP/OQ) and 90s
otherwise. The request is read from execution_plan["frame_metrics"] (the frame's
asked metrics: tool_selector _frame_metrics -> decision_engine frame_metrics)
and, for the semantic path, execution_plan["metrics"]; the raw question text
never decides it. The env var PROD_TABLE_REAL_OEE_TIMEOUT still wins.

No network: get_oee_service is stubbed; asyncio.wait_for is wrapped only to
record the timeout it is called with. Run: python tests/test_e312_planner_oee_budget.py (from Backend).
"""

import asyncio
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ["PROD_TABLE_REAL_OEE"] = "true"

from app.adapters import data_notes  # noqa: E402
import app.adapters.oee_service as _osv  # noqa: E402
from app.planner import planner as _pl  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "" if got is None else "-> %r" % (got,))


def _service_mode():
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + os.path.basename(__file__)) if f else contextlib.nullcontext()


class _Svc:
    async def execute(self, plan):
        return [{"line": "L1", "oa_pct": 90.0, "op_pct": 80.0,
                 "oq_pct": 99.0, "oee_pct": 71.3}]


def _run(factory, extra, raw_query, env_timeout=None):
    """One graft call; returns the timeout wait_for was called with, plus the response."""
    seen = {}
    orig_wf = asyncio.wait_for

    async def _spy(coro, *args, **kwargs):
        seen["timeout"] = kwargs.get("timeout", args[0] if args else None)
        return await orig_wf(coro, *args, **kwargs)

    plan = {"entity": "production", "raw_query": raw_query,
            "filters": {"factoryCode": factory, "from": "2026-09-01", "to": "2026-09-01"}}
    plan.update(extra)
    resp = {"data": [{"lineCode": "L1", "actual": 5}]}
    old_get = _osv.get_oee_service
    old_wf = asyncio.wait_for
    old_env = os.environ.get("PROD_TABLE_REAL_OEE_TIMEOUT")
    if env_timeout is None:
        os.environ.pop("PROD_TABLE_REAL_OEE_TIMEOUT", None)
    else:
        os.environ["PROD_TABLE_REAL_OEE_TIMEOUT"] = env_timeout
    _osv.get_oee_service = lambda: _Svc()
    asyncio.wait_for = _spy
    try:
        async def _go():
            data_notes.begin()
            return await _pl.Planner._attach_real_oee(None, resp, plan)
        with _service_mode():
            out = asyncio.run(_go())
        return seen.get("timeout"), out
    finally:
        _osv.get_oee_service = old_get
        asyncio.wait_for = old_wf
        if old_env is None:
            os.environ.pop("PROD_TABLE_REAL_OEE_TIMEOUT", None)
        else:
            os.environ["PROD_TABLE_REAL_OEE_TIMEOUT"] = old_env


# plan field present -> 180
for i, fm in enumerate((["oee"], ["availability_rate"], ["performance_rate"],
                        ["quality_rate"], ["actual_production_qty", "oee"])):
    t, _ = _run("F%02d" % i, {"frame_metrics": fm}, "san luong theo line")
    check("frame %s -> 180" % fm, t == 180.0, t)
t, _ = _run("F10", {"metrics": ["availability_rate"]}, "san luong theo line")
check("metrics availability_rate -> 180", t == 180.0, t)
t, _ = _run("F11", {"metrics": ["oee"]}, "san luong theo line")
check("metrics oee -> 180", t == 180.0, t)

# no OEE field -> 90
t, _ = _run("F20", {}, "san luong theo line")
check("no field -> 90", t == 90.0, t)
t, _ = _run("F21", {"frame_metrics": ["actual_production_qty"]}, "san luong theo line")
check("frame actual_production_qty -> 90", t == 90.0, t)
t, _ = _run("F22", {"fixed_params": {"view": "oee"}}, "san luong theo line")
check("fixed_params view oee alone -> 90", t == 90.0, t)

# invariant: same plan, raw wording varies -> timeout unchanged
for raw in ("oee", "xyz", ""):
    t, _ = _run("F30", {"frame_metrics": ["oee"]}, raw)
    check("invariant oee plan raw %r -> 180" % raw, t == 180.0, t)
for raw in ("oee", "xyz", ""):
    t, _ = _run("F31", {}, raw)
    check("invariant plain plan raw %r -> 90" % raw, t == 90.0, t)

# env still wins
t, _ = _run("F40", {"frame_metrics": ["oee"]}, "san luong theo line", env_timeout="5")
check("env 5 + frame oee -> 5", t == 5.0, t)
t, _ = _run("F41", {}, "san luong theo line", env_timeout="5")
check("env 5 plain -> 5", t == 5.0, t)

# the graft itself still completes on the 180 path
t, out = _run("F50", {"frame_metrics": ["oee"]}, "san luong theo line")
check("graft completes, OEE column present", out["data"][0].get("OEE %") == 71.3, out["data"])

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
