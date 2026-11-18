# -*- coding: utf-8 -*-
"""E312 — OEE loss kind is decided by ticket fields only, never by the
question text (E554, GS E554). Production loss and machine loss are
mutually exclusive, so a ticket that names neither kind raises
CauLoi.tu_ma("oee_hoi_loai_loss") (GS E561) instead of defaulting
to line loss or returning an empty result silently.

Real case 3e1901897bae45b2 ("the con dung may tuan nay?", group_by
line/symptom/equipment) is recorded for S2 to measure in kho_ab, not
asserted here: its ticket carries both kinds at once.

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
from app.adapters.oee_service import OeeService  # noqa: E402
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


def _plan(view="loss_line", group_by=None, raw="", **extra):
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


async def _no_scope(plan):
    return None


_real_resolve = station_scope.resolve_for_plan
station_scope.resolve_for_plan = _no_scope
try:
    # (1) args.equipment names a machine -> machine loss, even when the
    # question text says "line".
    rows, _notes, calls = _run(_plan(group_by=["equipment"], raw="dừng line",
                                     args={"equipment": "EQ1"}))
    check("args.equipment: machine rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("equipment") == "EQ1", rows)
    check("args.equipment: 45 minutes", isinstance(rows, list) and rows
          and rows[0].get("loss_minutes") == 45.0, rows)
    check("args.equipment: dw view loss_machine", calls["dw"] == ["loss_machine"], calls)

    # (2) filters.equipment names a machine -> machine loss.
    plan = _plan(group_by=["equipment"], raw="")
    plan["filters"]["equipment"] = "EQ1"
    rows, _notes, calls = _run(plan)
    check("filters.equipment: machine rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("equipment") == "EQ1", rows)
    check("filters.equipment: dw view loss_machine", calls["dw"] == ["loss_machine"], calls)

    # (3) group_by equipment alone -> machine loss.
    rows, _notes, calls = _run(_plan(group_by=["equipment"], raw="dừng line"))
    check("group_by equipment: machine rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("equipment") == "EQ1", rows)

    # (4) group_by line -> line loss, even when the question text says "may".
    rows, _notes, calls = _run(_plan(group_by=["line"], raw="dừng máy"))
    check("group_by line: line rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("line") == "L1", rows)
    check("group_by line: 60 minutes", isinstance(rows, list) and rows
          and rows[0].get("loss_minutes") == 60.0, rows)
    check("group_by line: dw view loss_line", calls["dw"] == ["loss_line"], calls)

    # (5) filters.lineCode names a line -> line loss.
    plan = _plan(group_by=[], raw="dừng máy")
    plan["filters"]["lineCode"] = "L1"
    rows, _notes, calls = _run(plan)
    check("filters.lineCode: line rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("line") == "L1", rows)

    # (6) khung.doi_tuong kind may -> machine loss.
    rows, _notes, calls = _run(_plan(group_by=["month"], raw="dừng line",
                                     khung={"doi_tuong": [{"loai": "may",
                                                           "nguyen_van": "máy 1"}]}))
    check("khung may: machine rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("equipment") == "EQ1", rows)

    # (7) khung.doi_tuong kind line -> line loss.
    rows, _notes, calls = _run(_plan(group_by=["month"], raw="dừng máy",
                                     khung={"doi_tuong": [{"loai": "line",
                                                           "nguyen_van": "line 1"}]}))
    check("khung line: line rows", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("line") == "L1", rows)

    # (8) Both kinds present -> machine wins, as before.
    rows, _notes, calls = _run(_plan(group_by=["line", "equipment"], raw="dừng line"))
    check("both kinds: machine wins", isinstance(rows, list) and len(rows) == 1
          and rows[0].get("equipment") == "EQ1", rows)

    # (9) Neither kind -> ask back: a CauLoi carrying the dedicated
    # catalogue code, no rows, no data load.
    for raw in ("dừng máy", "dừng line", ""):
        rows, _notes, calls = _run(_plan(group_by=["month"], raw=raw))
        check("absent %r: CauLoi" % raw, isinstance(rows, ktl.CauLoi), rows)
        check("absent %r: catalogue code sentences" % raw,
              isinstance(rows, ktl.CauLoi)
              and rows.vi == ktl.cau("oee_hoi_loai_loss", "vi")
              and rows.en == ktl.cau("oee_hoi_loai_loss", "en")
              and rows.ko == ktl.cau("oee_hoi_loai_loss", "ko"), rows)
        check("absent %r: sentences non-empty" % raw,
              isinstance(rows, ktl.CauLoi) and bool(rows.vi and rows.en and rows.ko), rows)
        check("absent %r: no load" % raw, calls == {"dw": [], "load": 0}, calls)

    # (10) INVARIANT: the same ticket gives the same result whatever the
    # question text says. Restoring the regex breaks this.
    machine_rows = [_run(_plan(group_by=["equipment"], raw=raw))[0]
                    for raw in ("dừng máy", "dừng line", "")]
    check("invariant machine: raw_query changes nothing",
          machine_rows[0] == machine_rows[1] == machine_rows[2], machine_rows)
    line_rows = [_run(_plan(group_by=["line"], raw=raw))[0]
                 for raw in ("dừng máy", "dừng line", "")]
    check("invariant line: raw_query changes nothing",
          line_rows[0] == line_rows[1] == line_rows[2], line_rows)
    absent_rows = [_run(_plan(group_by=["month"], raw=raw))[0]
                   for raw in ("dừng máy", "dừng line", "")]
    check("invariant absent: raw_query changes nothing",
          all(isinstance(r, ktl.CauLoi) for r in absent_rows)
          and absent_rows[0].vi == absent_rows[1].vi == absent_rows[2].vi
          and absent_rows[0].en == absent_rows[1].en == absent_rows[2].en
          and absent_rows[0].ko == absent_rows[1].ko == absent_rows[2].ko,
          absent_rows)
finally:
    station_scope.resolve_for_plan = _real_resolve

print("%d/%d cases pass" % (total - fails, total))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)

