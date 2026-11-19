# -*- coding: utf-8 -*-
"""E740 — the OEE loss view comes from the ticket only, never from the
question text (E312 / V5 / E554). execute() used to re-decide the view
with a regex over raw_query (mentions of may / machine / equipment /
device), so a loss_line ticket whose question mentioned a machine came
back as machine loss, and a loss_machine ticket whose question did not
mention one came back as line loss. After the fix the ticket view
(fixed_params.view) decides, and raw_query changes nothing: not its
language (vi / en / ko), not its absence (empty / None).

Cases (a)-(e) are the ticket's own cases; (f) records the decision
from the ticket: when group_by names equipment but the ticket view is
loss_line, the ticket wins and the answer stays line loss.

0 MES / Groq calls: _load_dw, _load_dw_oee and _load are stubbed,
and station_scope.resolve_for_plan returns None. Run:
python tests/test_e740_oee_view_tu_phieu.py (from Backend).
"""
import asyncio
import contextlib
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, station_scope  # noqa: E402
from app.adapters.oee_service import OeeService  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _dich_vu(ly_do):
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


DATA = {
    "cal_proc": {("P1", "2026-08-03", "SHIFT 1"): 480.0},
    "proc_line": {"P1": "L1"},
    "line_loss": [{"line": "L1", "process": "P1", "date": "2026-08-03", "shift": "SHIFT 1",
                   "minutes": 60.0, "productive": 60.0, "classification": None,
                   "loss_cls": None, "reason": None, "count": 3}],
    "mc_loss": [{"equipment": "EQ1", "equipment_name": "May 1", "line": "L1", "process": "P1",
                 "date": "2026-08-03", "shift": "SHIFT 1", "minutes": 45.0, "count": 3}],
    "po": [], "defects": [], "scans": [], "scan_off_range": 0, "scan_rows": 0,
    "scan_truncated": False, "defect_truncated": False,
}


def _make():
    svc = OeeService()
    calls = {"dw": [], "dw_oee": 0, "load": 0}

    async def fake_dw(plan, factory, date_from, date_to, view, dims, index_loader=None):
        calls["dw"].append(view)
        return copy.deepcopy(DATA)

    async def fake_dw_oee(plan, factory, date_from, date_to, dims):
        calls["dw_oee"] += 1
        return copy.deepcopy(DATA)

    async def fake_load(factory, date_from, date_to, need_scan=True):
        calls["load"] += 1
        raise AssertionError("API load must not run in this test")

    svc._load_dw = fake_dw
    svc._load_dw_oee = fake_dw_oee
    svc._load = fake_load
    return svc, calls


def _plan(view="oee", group_by=None, raw=""):
    return {"filters": {"factoryCode": "FAC01", "from": "2026-08-03", "to": "2026-08-03"},
            "group_by": list(group_by or []),
            "fixed_params": {"view": view},
            "raw_query": raw}


def _run(plan):
    svc, calls = _make()

    async def go():
        data_notes.begin()
        try:
            rows = await svc.execute(copy.deepcopy(plan))
        except Exception as e:  # noqa: BLE001
            rows = e
        return rows, data_notes.snapshot()["notes"], calls

    return _chay_dich_vu(go())


def _is_line_rows(rows):
    # A line view row carries the line (L1) and 60.0 line-loss minutes,
    # never an equipment key; group_by [] adds the line dim, so there
    # is no process key to assert on here.
    return (isinstance(rows, list) and len(rows) == 1
            and rows[0].get("line") == "L1"
            and rows[0].get("loss_minutes") == 60.0
            and "equipment" not in rows[0])


def _is_machine_rows(rows):
    return (isinstance(rows, list) and len(rows) == 1
            and rows[0].get("equipment") == "EQ1"
            and rows[0].get("loss_minutes") == 45.0)


async def _no_scope(plan):
    return None


_real_resolve = station_scope.resolve_for_plan
station_scope.resolve_for_plan = _no_scope
try:
    # (a) loss_line ticket + a question mentioning a machine -> line rows.
    for raw in ("d\u1eebng m\u00e1y tu\u1ea7n n\u00e0y?",
                "th\u1eddi gian d\u1eebng m\u00e1y line 1 th\u00e1ng n\u00e0y",
                "nh\u00e0 m\u00e1y d\u1eebng m\u00e1y bao l\u00e2u?",
                "thi\u1ebft b\u1ecb d\u1eebng bao l\u00e2u?"):
        rows, _notes, calls = _run(_plan(view="loss_line", raw=raw))
        check("a loss_line + machine word %r: line rows" % raw, _is_line_rows(rows), rows)
        check("a loss_line + machine word %r: dw view loss_line" % raw,
              calls["dw"] == ["loss_line"], calls)

    # (b) loss_machine ticket + a question with no machine word -> machine rows.
    for raw in ("d\u1eebng line tu\u1ea7n n\u00e0y",
                "nh\u00e0 m\u00e1y d\u1eebng line bao l\u00e2u?", ""):
        rows, _notes, calls = _run(_plan(view="loss_machine", raw=raw))
        check("b loss_machine, no machine word %r: machine rows" % raw,
              _is_machine_rows(rows), rows)
        check("b loss_machine, no machine word %r: dw view loss_machine" % raw,
              calls["dw"] == ["loss_machine"], calls)

    # (c) en 'machine' / 'equipment' and ko seolbi (\u escapes) + loss_line -> line.
    for raw in ("machine downtime this week?", "equipment downtime this month?",
                "\uc124\ube44 \uc911\ub2e8 \uc2dc\uac04\uc740?",
                "\uc124\ube44 \uc911\ub2e8\uc774 \uc5bc\ub9c8\ub098 \ub410\ub098\uc694?"):
        rows, _notes, calls = _run(_plan(view="loss_line", raw=raw))
        check("c loss_line + machine word %r: line rows" % raw, _is_line_rows(rows), rows)
        check("c loss_line + machine word %r: dw view loss_line" % raw,
              calls["dw"] == ["loss_line"], calls)

    # (d) Empty / None raw_query gives the same answer as a raw_query.
    for view, raw_full, is_rows in (
            ("loss_line", "d\u1eebng m\u00e1y tu\u1ea7n n\u00e0y?", _is_line_rows),
            ("loss_machine", "d\u1eebng line tu\u1ea7n n\u00e0y", _is_machine_rows)):
        rows_full, _n, calls_full = _run(_plan(view=view, raw=raw_full))
        for raw in ("", None):
            rows, _notes, calls = _run(_plan(view=view, raw=raw))
            check("d %s raw %r: same rows as %r" % (view, raw, raw_full),
                  rows == rows_full, rows)
            check("d %s raw %r: same dw view" % (view, raw),
                  calls["dw"] == calls_full["dw"], calls)

    # (e) Control: an oee ticket keeps the oee view whatever the wording says.
    oee_rows = {}
    for raw in ("d\u1eebng m\u00e1y tu\u1ea7n n\u00e0y?", "d\u1eebng line tu\u1ea7n n\u00e0y", ""):
        rows, _notes, calls = _run(_plan(view="oee", raw=raw))
        check("e oee %r: oee loader, no loss loader" % raw,
              calls["dw_oee"] == 1 and calls["dw"] == [] and calls["load"] == 0, calls)
        oee_rows[raw] = rows
    check("e oee: same rows whatever the wording",
          len({repr(v) for v in oee_rows.values()}) == 1, oee_rows)

    # (f) Ticket wins over group_by: loss_line + group_by equipment -> line loss.
    for raw in ("d\u1eebng line tu\u1ea7n n\u00e0y", "d\u1eebng m\u00e1y tu\u1ea7n n\u00e0y?"):
        rows, _notes, calls = _run(_plan(view="loss_line", group_by=["equipment"], raw=raw))
        check("f loss_line + group_by equipment %r: line rows" % raw,
              _is_line_rows(rows), rows)
        check("f loss_line + group_by equipment %r: dw view loss_line" % raw,
              calls["dw"] == ["loss_line"], calls)
finally:
    station_scope.resolve_for_plan = _real_resolve

print("%d/%d cases pass" % (total - fails, total))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
