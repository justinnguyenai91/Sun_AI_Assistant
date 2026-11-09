# -*- coding: utf-8 -*-
"""KHOAN-NHOM-0811 group 3 (V11): output asked AT a station is a serial
count (dem_serial), not the production aggregate.

Business rule, stated in words: the production aggregate has no station
dimension; what a station produced is counted from the serials that
passed it. So a production plan whose metrics the serial counter also
carries, and which either names a station/process object or asks for a
per-station breakdown, is re-routed to dem_serial in
reconcile_with_text. Questions whose metrics the counter does not carry
(yield, plan), plain line/factory output, and catalogue questions keep
their tool.

All fixtures are hand-written for this test (invented station name, own
wordings). No sentence or figure comes from the real chat fixture.
Run: python tests/test_khoan_nhom3.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


_NO_TG = {"kieu": "khong_co"}


def _plan(tool, chi=None, objs=None, dims=None):
    return {"kind": "data", "tool": tool,
            "entity": "production" if tool == "san_luong" else "catalogue",
            "args": {"factory": "TMS", "group_by": ["line"]},
            "khung": {"thoi_gian": _NO_TG, "chi_so": chi or [], "doi_tuong": objs or [],
                      "chia_theo": dims or []}}


_ST = [{"nguyen_van": "tram Han Day", "loai": "tram"}]

check("named station output -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"], objs=_ST),
    "san luong tram Han Day hom nay bao nhieu", {}).get("tool") == "dem_serial")
check("named station output entity is serial_count", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"], objs=_ST),
    "san luong tram Han Day hom nay bao nhieu", {}).get("entity") == "serial_count")
check("per-station breakdown in text -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"]),
    "hom nay cho xem san luong tung tram cua tung line", {}).get("tool") == "dem_serial")
check("per-station breakdown in frame dims -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"], dims=["line", "tram"]),
    "san luong hom nay theo line va tram", {}).get("tool") == "dem_serial")
check("english per-station output -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"]),
    "today output per station please", {}).get("tool") == "dem_serial")
check("serial metric at a named process -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["so_serial"], objs=[{"nguyen_van": "cong doan Han Day", "loai": "cong_doan"}]),
    "so serial cong doan Han Day hom nay", {}).get("tool") == "dem_serial")

check("yield at a station stays san_luong (metric not carried by counter)", ts.reconcile_with_text(
    _plan("san_luong", chi=["yield_rate"], objs=_ST),
    "ty le dat tram Han Day hom nay", {}).get("tool") == "san_luong")
check("plan qty at a station stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["plan_qty"], objs=_ST),
    "ke hoach tram Han Day hom nay bao nhieu", {}).get("tool") == "san_luong")
check("mixed output+yield at a station stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty", "yield_rate"], objs=_ST),
    "san luong va ty le dat tram Han Day hom nay", {}).get("tool") == "san_luong")
check("plain line output stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"], objs=[{"nguyen_van": "line CA99", "loai": "line"}]),
    "san luong line CA99 hom nay bao nhieu", {}).get("tool") == "san_luong")
check("no metric and no station stays san_luong", ts.reconcile_with_text(
    _plan("san_luong"), "san luong hom nay bao nhieu", {}).get("tool") == "san_luong")
check("station word alone without breakdown or object stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"]),
    "san luong cac tram hom nay bao nhieu", {}).get("tool") == "san_luong")
# V12: the slipped shape — the frame adds a companion quantity the counter
# does not carry (plan_qty) next to the actual output, while the text asks
# for a per-station split. The split is still a serial count. A ratio extra
# (yield, plan attainment) or a plan-only split keeps san_luong.
check("per-station split with plan companion -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty", "plan_qty"], dims=["line", "process"]),
    "sang nay san luong tung tram ra sao", {}).get("tool") == "dem_serial")
check("per-station split with plan companion via station dim -> dem_serial", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty", "plan_qty"], dims=["tram"]),
    "san luong sang nay theo tram", {}).get("tool") == "dem_serial")
check("per-station split with attainment ratio stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty", "plan_attainment_percent"]),
    "sang nay san luong tung tram ra sao", {}).get("tool") == "san_luong")
check("per-station split with yield ratio stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty", "yield_rate"]),
    "sang nay san luong tung tram ra sao", {}).get("tool") == "san_luong")
check("plan-only per-station split stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["plan_qty"]),
    "sang nay ke hoach tung tram ra sao", {}).get("tool") == "san_luong")
check("plan companion without a split stays san_luong", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty", "plan_qty"], objs=[{"nguyen_van": "line CA99", "loai": "line"}]),
    "san luong va ke hoach line CA99 sang nay", {}).get("tool") == "san_luong")

check("switched plan drops production group_by", ts.reconcile_with_text(
    _plan("san_luong", chi=["actual_production_qty"], objs=_ST),
    "san luong tram Han Day hom nay bao nhieu", {}).get("args", {}).get("group_by") in (None, []))

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
