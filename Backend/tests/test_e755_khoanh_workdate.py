# -*- coding: utf-8 -*-
"""E755 (GS E755(3)) - khoanh workDate: diagnostic tool only, no verdict.

Calls the REAL DecisionEngine._cut_open_actual_period with the clock
pinned (gio_vn.bay_gio, the way test_e744 does it) and prints the
from/to it returns for every entity in ontology thoi_gian_loai_so
plus the entities outside that table. It asserts nothing and always
exits 0: it only shows which entities the D..D+1 -> D..D cut touches
at 23:00 D / 02:00 D+1 / 05:59 D+1, so the table in XONG.txt can be
checked against the real code instead of by reading alone.

The DUNG/SAI/KHONG RO verdict per entity lives in XONG.txt, not here:
this tool cannot know whether the source filters by workDate, by a
clock instant or by a calendar date — that comes from the adapter /
fixture / docs evidence gathered in the round.

Run: python3 tests/test_e755_khoanh_workdate.py (from Backend).
No network, no DB, 0$. NOT part of run_all.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner.decision_engine import _cut_open_actual_period  # noqa: E402

VN = gio_vn.VN
_REAL_BAY = gio_vn.bay_gio

D = date(2026, 10, 21)
D1 = D + timedelta(days=1)

# Every entity in ontology khung.thoi_gian_loai_so, then the entities
# outside that table (no loai_so -> _loai_so_tang2 returns None).
ENTITIES = [
    "production", "defect", "oee", "loss_time", "serial_count",
    "scan_count", "inspection", "inspection_report", "maintenance",
    "goods_receipt", "goods_issue", "inventory", "inbound_delivery",
    "production_schedule", "material_coverage", "material_demand",
    "maintenance_schedule", "root_cause", "warehouse_query", "trace",
    "mes_screen",
]


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


def cut(entity, now):
    gio_vn.bay_gio = lambda now=None, _n=now: _n
    try:
        plan = {"entity": entity,
                "filters": {"from": D.isoformat(), "to": D1.isoformat()}}
        out = _cut_open_actual_period(plan)
        f = out.get("filters") or {}
        return str(f.get("from")), str(f.get("to"))
    finally:
        gio_vn.bay_gio = _REAL_BAY


print("E755 khoanh workDate: _cut_open_actual_period on D..D+1")
print("D=%s D+1=%s (night shift D 20:00 .. D+1 06:00)" % (D, D1))
print("NOTE: this path passes only (from, to, entity) - no gio_tu/gio_den,")
print("so the E750 keep-whole-shift exception never applies here.")
for _now in (at(D, 23), at(D1, 2), at(D1, 5, 59)):
    print("--- now=%s (work_day=%s) ---" % (
        _now.strftime("%Y-%m-%d %H:%M"),
        (_now.date() - timedelta(days=1)).isoformat()
        if (_now.hour, _now.minute) < (6, 0) else _now.date().isoformat()))
    for _ent in ENTITIES:
        _frm, _to = cut(_ent, _now)
        _mark = "CUT -> D..D" if _to == D.isoformat() else "kept D..D+1"
        print("%-20s %s..%s -> %s..%s (%s)" % (_ent, D, D1, _frm, _to, _mark))
print("DAT - diagnostic only, exit 0")
sys.exit(0)
