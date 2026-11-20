# -*- coding: utf-8 -*-
"""E759b (GS E759): a defect plan whose open period D..D+1 is really cut to
D..D must carry the record-date note mes_loi_ngay_ghi_nhan (defect counts by
record date D; the night-shift part after 00:00 is not included yet), once
per answer, in all three locales.

Premise (a0): the real cut function cuts D..D+1 -> D..D at 02:00 on D+1 and
writes the marker filters["_open_period_cut"].
Cases: (a) defect today at 02:00 D+1, through the real cut -> MES gets to=D,
note with date D, all three locales; (b) 23:00 D, yesterday's period D-1..D
(not cut) -> no note; (c) closed period (last month) -> no note; (d) a
loss_time plan that the real cut also cuts (marker present) -> no note, both
for the loss endpoint and for the defect endpoint with a loss entity; (e) two
cut defect steps in ONE answer -> one note, dated from the first marker.
Mutations in this file (same style as test_1b): M1 drops the marker write in
the cut function -> (a) loses its note; M2 makes the adapter note
unconditionally -> (b) gains a note. No real MES/DB/LLM: _execute_api is
stubbed, time is pinned through gio_vn.bay_gio. The plan carries no
factoryCode, so _undeclared_defect_note stays silent and needs no warehouse.
Run: python3 tests/test_e759b_defect_ngay_ghi_nhan.py (from Backend).
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import decision_engine as de  # noqa: E402

VN = gio_vn.VN
_REAL_NOW = gio_vn.bay_gio

D = date(2026, 10, 21)
D1 = D + timedelta(days=1)
D2 = D + timedelta(days=2)

ERRORS = []
CASES = [0]


def check(name, ok, detail=""):
    CASES[0] += 1
    if not ok:
        ERRORS.append(name)
        print("FAIL %s %s" % (name, detail))


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


def pin(now):
    gio_vn.bay_gio = lambda now_=None, _n=now: _n


def sentence(day, lang):
    return ktl.cau("mes_loi_ngay_ghi_nhan", lang, ngay=day.isoformat())


def count_notes():
    return sum(1 for _vi, en in data_notes.snapshot().get("notes") or []
               if "by record date" in en)


class _FakeMes:
    """Stub _execute_api: no MES call, records the from/to MES receives."""

    def __init__(self):
        self.seen = []

    async def _fake(self, execution_plan):
        f = execution_plan.get("filters") or {}
        self.seen.append((str(f.get("from")), str(f.get("to"))))
        return [{"defectQty": 3}]


_ADAPTER = ApiDataAdapter("http://127.0.0.1:9/")
_FAKE = _FakeMes()
_ADAPTER._execute_api = _FAKE._fake


def plan_defect(frm, to, entity="defect", endpoint="/process-defect/search-v2"):
    return {"entity": entity, "action": "statistic", "endpoint": endpoint,
            "method": "GET", "filters": {"from": frm, "to": to}}


def run_step(plan):
    """One adapter step through the real cut; returns (cut plan, warnings)."""
    cut_plan = de._cut_open_actual_period(
        dict(plan, filters=dict(plan.get("filters") or {})))
    asyncio.run(_ADAPTER.execute(cut_plan))
    return cut_plan, (data_notes.warnings(True, False),
                      data_notes.warnings(False, False),
                      data_notes.warnings(False, False, lang="ko"))


def run_answer(plan):
    """One adapter step in a fresh answer (begin resets the once-per-answer state)."""
    data_notes.begin()
    return run_step(plan)


# (a0) Premise: the real cut cuts D..D+1 -> D..D at 02:00 D+1 and writes the marker.
pin(at(D1, 2))
try:
    _out = de._cut_open_actual_period({"entity": "defect", "filters": {"from": D.isoformat(), "to": D1.isoformat()}})
    _f = _out.get("filters") or {}
    check("a0", (_f.get("from"), _f.get("to")) == (D.isoformat(), D.isoformat())
          and _f.get("_open_period_cut") == {"from": D.isoformat(), "to_before": D1.isoformat(), "to_after": D.isoformat()}, _f)
finally:
    gio_vn.bay_gio = _REAL_NOW

# (a) Defect today at 02:00 D+1: MES gets to=D, note with date D, all three locales.
_FAKE.seen.clear()
pin(at(D1, 2))
try:
    _cut, (w_vi, w_en, w_ko) = run_answer(plan_defect(D.isoformat(), D1.isoformat()))
finally:
    gio_vn.bay_gio = _REAL_NOW
check("a-mes-to", _FAKE.seen == [(D.isoformat(), D.isoformat())], _FAKE.seen)
check("a-vi", sum(1 for w in w_vi if sentence(D, "vi") in w) == 1, w_vi)
check("a-en", sum(1 for w in w_en if sentence(D, "en") in w) == 1, w_en)
check("a-ko", sum(1 for w in w_ko if sentence(D, "ko") in w) == 1, w_ko)

# (b) 23:00 D, yesterday's period D-1..D (not cut) -> no marker, no note.
pin(at(D, 23))
try:
    _cut_b, _w_b = run_answer(plan_defect((D - timedelta(days=1)).isoformat(), D.isoformat()))
    _n_b = count_notes()
finally:
    gio_vn.bay_gio = _REAL_NOW
check("b-no-marker", "_open_period_cut" not in (_cut_b.get("filters") or {}), _cut_b.get("filters"))
check("b", _n_b == 0, _n_b)

# (c) Closed period (last month) -> no note.
pin(datetime(2026, 11, 4, 10, 0, tzinfo=VN))
try:
    _cut_c, _w_c = run_answer(plan_defect("2026-10-01", "2026-10-31"))
    _n_c = count_notes()
finally:
    gio_vn.bay_gio = _REAL_NOW
check("c", _n_c == 0, _n_c)

# (d) loss_time cut by the real cut (marker present) -> still no note.
pin(at(D1, 2))
try:
    data_notes.begin()
    _cut_d1, _w_d1 = run_step(plan_defect(D.isoformat(), D1.isoformat(), entity="loss_time", endpoint="/loss-time/search"))
    _n_d1 = count_notes()
    data_notes.begin()
    _cut_d2, _w_d2 = run_step(plan_defect(D.isoformat(), D1.isoformat(), entity="loss_time"))
    _n_d2 = count_notes()
finally:
    gio_vn.bay_gio = _REAL_NOW
check("d-marker-endpoint", (_cut_d1.get("filters") or {}).get("_open_period_cut", {}).get("to_after") == D.isoformat(), _cut_d1.get("filters"))
check("d-marker-entity", (_cut_d2.get("filters") or {}).get("_open_period_cut", {}).get("to_after") == D.isoformat(), _cut_d2.get("filters"))
check("d", _n_d1 == 0 and _n_d2 == 0, (_n_d1, _n_d2))

# (e) Two cut defect steps in ONE answer -> one note, dated from the first marker.
data_notes.begin()
pin(at(D1, 2))
try:
    run_step(plan_defect(D.isoformat(), D1.isoformat()))
    pin(at(D2, 2))
    run_step(plan_defect(D1.isoformat(), D2.isoformat()))
    _w_e = data_notes.warnings(True, False)
    _n_e = count_notes()
finally:
    gio_vn.bay_gio = _REAL_NOW
check("e-once", _n_e == 1 and sum(1 for w in _w_e if sentence(D, "vi") in w) == 1, _w_e)
check("e-first-date", sum(1 for w in _w_e if sentence(D1, "vi") in w) == 0, _w_e)

# M1: drop the marker write in the cut function -> (a) loses its note.
_REAL_CUT = de._cut_open_actual_period


def _cut_without_marker(plan):
    out = _REAL_CUT(dict(plan, filters=dict(plan.get("filters") or {})))
    (out.get("filters") or {}).pop("_open_period_cut", None)
    return out


de._cut_open_actual_period = _cut_without_marker
pin(at(D1, 2))
try:
    _cp, _w_m1 = run_answer(plan_defect(D.isoformat(), D1.isoformat()))
    _n_m1 = count_notes()
finally:
    gio_vn.bay_gio = _REAL_NOW
    de._cut_open_actual_period = _REAL_CUT
check("M1", _n_m1 == 0, "dropping the marker write but (a) still has a note")

# M2: adapter notes unconditionally -> (b) gains a note.
_REAL_NOTE = ApiDataAdapter._note_defect_record_date
ApiDataAdapter._note_defect_record_date = lambda self, plan: data_notes.ghi_cau("mes_loi_ngay_ghi_nhan", ngay=D.isoformat())
pin(at(D, 23))
try:
    _cp, _w_m2 = run_answer(plan_defect((D - timedelta(days=1)).isoformat(), D.isoformat()))
    _n_m2 = count_notes()
finally:
    gio_vn.bay_gio = _REAL_NOW
    ApiDataAdapter._note_defect_record_date = _REAL_NOTE
check("M2", _n_m2 >= 1, "unconditional note but (b) still has none")

gio_vn.bay_gio = _REAL_NOW
print("DAT — 0 errors / %d cases" % CASES[0] if not ERRORS else "HONG — %d errors / %d cases" % (len(ERRORS), CASES[0]))
sys.exit(1 if ERRORS else 0)
