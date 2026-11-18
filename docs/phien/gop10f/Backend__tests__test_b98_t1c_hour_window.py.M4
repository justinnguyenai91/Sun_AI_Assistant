"""Ticket hour-frame reaches dem_serial (KHOAN-B98-T1C-GIO-V1).

A prod-shaped ticket carries a trong_ngay hour frame (08:00-10:00 today);
the frame must reach dem_serial_service.chay so the count is 4 (S1..S4
inside 08:00-10:00, S5 at 10:30 outside), not the day-so-far 5.

The ticket is converted with the prod adapter (ticket_adapter) and the
frame is reconciled with the prod selector (reconcile_with_text), so the
test exercises the real ticket -> frame -> service path, not a shortcut.

Run: python3 tests/test_b98_t1c_hour_window.py
"""
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import _ticket as tk
from app.adapters import auth_plan, dem_serial_service as DSS
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service
from app.dw import gio_vn
from app.planner import ticket_adapter as ta
from app.planner import tool_selector as ts

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 10, 21, 14, 37, 12, tzinfo=VN)
MAY = {"ma": "TMS-050-0001", "ten": "EOLE 1", "process_id": 90, "so_may": 1}
def _quet(hhmm, serial, qty=1):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(NOW.year, NOW.month, NOW.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    return {"factoryCode": "FAC01", "process": "EOLE1", "serialQty": qty, "serialNo": serial,
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "actualDate": NOW.date().isoformat()}


SCAN = [_quet("08:05", "S1"), _quet("08:40", "S2"), _quet("09:10", "S3"), _quet("09:10", "S3"),
        _quet("09:55", "S4"), _quet("10:30", "S5")]


async def _giai_may_gia(*a, **k):
    return MAY


async def _fetch_gia(factory, path, params, token=None):
    out = _Rows([r for r in SCAN if params.get("from", "") <= r["actualDate"] <= params.get("to", "9")]
                if path == SCAN_PATH else [])
    out.truncated = 0
    return out


def _ticket(loc):
    if loc == "vi":
        tf = tk.time_frame(kieu="trong_ngay", nguyen_van="t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
                           vi_tri="nay", bat_dau="gio", gio_bat_dau_nguyen_van="8 gi\u1edd",
                           ket_thuc="gio", gio_ket_thuc_nguyen_van="10 gi\u1edd")
        may = "m\u00e1y EOLE 1"
        text = "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay"
    else:
        tf = tk.time_frame(kieu="trong_ngay", nguyen_van="from 8:00 to 10:00 today",
                           vi_tri="nay", bat_dau="gio", gio_bat_dau_nguyen_van="8:00",
                           ket_thuc="gio", gio_ket_thuc_nguyen_van="10:00")
        may = "machine EOLE 1"
        text = "How many serials passed machine EOLE 1 from 8:00 to 10:00 today"
    return tk.ticket("dem_serial", metrics=["so_serial"],
                     objects=[{"loai": "may", "nguyen_van": may}], factory="TMS", tf=tf), text


def run_case(loc):
    ticket, text = _ticket(loc)
    legacy = ta.to_legacy_obj(ticket)
    plan = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": dict(legacy.get("args") or {}), "khung": legacy.get("khung")}
    ts._khung_luot.set(legacy.get("khung"))
    plan = ts.reconcile_with_text(plan, text, {})
    svc_plan = {"filters": {"factoryCode": "TMS"}, "args": plan["args"],
                "khung": plan.get("khung"), "text": text, "locale": loc}
    with auth_plan.dich_vu("kiem_thu"):
        kq = asyncio.run(DSS.chay(svc_plan))
    row = (kq.get("rows") or [{}])[0]
    return row.get("so_serial"), row.get("gio_tu"), row.get("gio_den")


def main():
    gio_goc = gio_vn.bay_gio
    DSS.giai_may = _giai_may_gia
    svc = get_oee_service()
    fetch_goc = svc._fetch_all
    svc._fetch_all = _fetch_gia
    gio_vn.bay_gio = lambda now=None: NOW if now is None else gio_goc(now)
    sai = 0
    try:
        for loc in ("vi", "en"):
            dem, tu, den = run_case(loc)
            ok = (dem, tu, den) == (4, "08:00", "10:00")
            print(("DAT " if ok else "SAI ") + "%s ticket 08:00-10:00 -> count=%s window=%s-%s (expected 4, 08:00-10:00)" % (loc, dem, tu, den))
            sai += 0 if ok else 1
    finally:
        gio_vn.bay_gio = gio_goc
        svc._fetch_all = fetch_goc
    print(("DAT" if sai == 0 else "HONG") + " - %d loi / 2 ca" % sai)
    return 0 if sai == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
