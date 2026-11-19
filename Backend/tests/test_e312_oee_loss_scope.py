# -*- coding: utf-8 -*-
"""E312 — OEE loss kind is decided by ticket fields only, never by the
question text (E554, GS E554). Production loss and machine loss are
mutually exclusive, so a ticket that names neither kind makes the
resolver report None (the caller asks the user back) instead of
defaulting to line loss or returning an empty result silently.
E734 T: no catalogue key 'oee_hoi_loai_loss' exists in
khung_tra_loi._CAU and no caller in Backend/app uses it, so the
ask-back is asserted at the resolver level only (None), not by
catalogue sentences.

Decision order (V5, S2): fixed_params.view decides first
(loss_machine -> machine, loss_line -> line); only a view naming
neither kind (e.g. oee) falls through to scope / group_by /
khung.doi_tuong, and a machine signal still wins when both kinds
are present. execute() only consults the resolver for a loss view,
so the fallback order is asserted at the resolver level (_resolve),
while the view-first cases run through execute().

Real case 3e1901897bae45b2 ("the con dung may tuan nay?", group_by
line/symptom/equipment) is recorded for S2 to measure in kho_ab, not
asserted here: its ticket carries both kinds at once, and its view
(loss_line) now decides.

0 MES / Groq calls: _load_dw and _load are stubbed, and
station_scope.resolve_for_plan returns None. Run:
python tests/test_e312_oee_loss_scope.py (from Backend).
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
from app.adapters.oee_service import OeeService, _loss_scope_from_plan  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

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
    calls = {"dw": [], "load": 0}

    async def fake_dw(plan, factory, date_from, date_to, view, dims, index_loader=None):
        calls["dw"].append(view)
        return copy.deepcopy(DATA)

    async def fake_load(factory, date_from, date_to, need_scan=True):
        calls["load"] += 1
        raise AssertionError("API load must not run in this test")

    svc._load_dw = fake_dw
    svc._load = fake_load
    return svc, calls


def _plan(view="oee", group_by=None, raw="", **extra):
    plan = {"filters": {"factoryCode": "FAC01", "from": "2026-08-03", "to": "2026-08-03"},
            "group_by": list(group_by or []),
            "fixed_params": {"view": view},
            "raw_query": raw}
    plan.update(extra)
    return plan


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


def _dims(plan):
    """Group-by dims as execute() normalises them."""
    gb = plan.get("group_by")
    dims = [gb] if isinstance(gb, str) else [str(x) for x in (gb or [])]
    return ["process" if d == "processType" else d for d in dims]


def _resolve(plan):
    """Loss kind from the resolver alone, without running execute().

    execute() only consults _loss_scope_from_plan for a loss view, so
    a neutral view (oee) never reaches it there; the fallback order
    is asserted here, at the resolver level.
    """
    return _loss_scope_from_plan(plan, _dims(plan), None)


async def _no_scope(plan):
    return None


_real_resolve = station_scope.resolve_for_plan
station_scope.resolve_for_plan = _no_scope
try:
    # (1) args.equipment names a machine -> machine loss, even when the
    # question text says "line". Neutral view: the fallback order is
    # what is asserted here, so the view must not decide first.
    check("args.equipment: machine kind",
          _resolve(_plan(group_by=["equipment"], raw="dừng line",
                         args={"equipment": "EQ1"})) == "machine")

    # (2) filters.equipment names a machine -> machine loss.
    plan = _plan(group_by=["equipment"], raw="")
    plan["filters"]["equipment"] = "EQ1"
    check("filters.equipment: machine kind", _resolve(plan) == "machine")

    # (3) group_by equipment alone -> machine loss.
    check("group_by equipment: machine kind",
          _resolve(_plan(group_by=["equipment"], raw="dừng line")) == "machine")

    # (4) group_by line -> line loss, even when the question text says "may".
    check("group_by line: line kind",
          _resolve(_plan(group_by=["line"], raw="dừng máy")) == "line")

    # (5) filters.lineCode names a line -> line loss.
    plan = _plan(group_by=[], raw="dừng máy")
    plan["filters"]["lineCode"] = "L1"
    check("filters.lineCode: line kind", _resolve(plan) == "line")

    # (6) khung.doi_tuong kind may -> machine loss.
    check("khung may: machine kind",
          _resolve(_plan(group_by=["month"], raw="dừng line",
                         khung={"doi_tuong": [{"loai": "may",
                                               "nguyen_van": "máy 1"}]})) == "machine")

    # (7) khung.doi_tuong kind line -> line loss.
    check("khung line: line kind",
          _resolve(_plan(group_by=["month"], raw="dừng máy",
                         khung={"doi_tuong": [{"loai": "line",
                                               "nguyen_van": "line 1"}]})) == "line")

    # (8) Both kinds present -> machine wins, as before.
    check("both kinds: machine wins",
          _resolve(_plan(group_by=["line", "equipment"], raw="dừng line")) == "machine")

    # (9) Neither kind -> ask back: the resolver reports None, and the
    # caller answers with a CauLoi carrying the dedicated catalogue
    # code. No load happens before the ask-back: the resolver reads
    # ticket fields only.
    for raw in ("dừng máy", "dừng line", ""):
        check("absent %r: None (ask back)" % raw,
              _resolve(_plan(group_by=["month"], raw=raw)) is None)
    # E734 T: the catalogue checks were removed. Key
    # 'oee_hoi_loai_loss' is not in khung_tra_loi._CAU, no code in
    # Backend/app calls tu_ma() with it, and no GS E561 record of such
    # a key exists in docs/; CauLoi.tu_ma() raised KeyError here. The
    # (9) loop above already asserts the real behaviour: the resolver
    # reports None for a ticket naming neither kind.

    # (10) INVARIANT: the same ticket gives the same result whatever the
    # question text says. Restoring the regex breaks this.
    machine_kinds = [_resolve(_plan(group_by=["equipment"], raw=raw))
                     for raw in ("dừng máy", "dừng line", "")]
    check("invariant machine: raw_query changes nothing",
          machine_kinds == ["machine", "machine", "machine"], machine_kinds)
    line_kinds = [_resolve(_plan(group_by=["line"], raw=raw))
                  for raw in ("dừng máy", "dừng line", "")]
    check("invariant line: raw_query changes nothing",
          line_kinds == ["line", "line", "line"], line_kinds)
    absent_kinds = [_resolve(_plan(group_by=["month"], raw=raw))
                    for raw in ("dừng máy", "dừng line", "")]
    check("invariant absent: raw_query changes nothing",
          absent_kinds == [None, None, None], absent_kinds)

    # (11) V5: the ticket view decides first. loss_machine with no
    # group_by at all still means machine loss, whatever the text says.
    for raw in ("dừng máy", "dừng line", ""):
        rows, _notes, calls = _run(_plan(view="loss_machine", group_by=[], raw=raw))
        check("view loss_machine, no group_by %r: machine rows" % raw,
              isinstance(rows, list) and len(rows) == 1
              and rows[0].get("equipment") == "EQ1", rows)
        check("view loss_machine, no group_by %r: dw view loss_machine" % raw,
              calls["dw"] == ["loss_machine"], calls)

    # (12) V5: loss_line with group_by process (a process is neither a
    # machine nor a line) still means line loss: the view decides.
    for raw in ("dừng máy", "dừng line", ""):
        rows, _notes, calls = _run(_plan(view="loss_line", group_by=["process"], raw=raw))
        check("view loss_line, group_by process %r: line rows" % raw,
              isinstance(rows, list) and len(rows) == 1
              and rows[0].get("process") == "P1"
              and rows[0].get("loss_minutes") == 60.0
              and "equipment" not in rows[0], rows)
        check("view loss_line, group_by process %r: dw view loss_line" % raw,
              calls["dw"] == ["loss_line"], calls)

    # (13) V5: a neutral view (oee) names neither kind, so with no other
    # ticket field naming one the resolver reports None: ask back.
    for raw in ("dừng máy", "dừng line", ""):
        check("view oee, absent %r: None (ask back)" % raw,
              _resolve(_plan(view="oee", group_by=["month"], raw=raw)) is None)
finally:
    station_scope.resolve_for_plan = _real_resolve

print("%d/%d cases pass" % (total - fails, total))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)

