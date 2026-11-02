"""Scan fetch always starts one day early (S2 02/11, real MES DJVN).

MES /production-result/details/search filters from/to by its own date, not by the scan's
productionTime: on 02/11 DJVN returned 1108 scans made at 06:xx (VN) only when asked
from = 01/11. Both intraday windows (production_intraday for "since this morning" and
dem_serial_service for a machine's scan count) must ask from the previous day and cut the
window by productionTime themselves.

The fake MES below returns a scan only when `from` reaches back to the previous day, like
the real one did. Ends with `DAT — 0 loi / N ca`.
"""
import asyncio
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.adapters import auth_plan, oee_service  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.dw import gio_vn  # noqa: E402

FAILS = []
COUNT = 0


def check(name, ok, detail=""):
    global COUNT
    COUNT += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


DAY = date(2026, 11, 2)
NOW = datetime(2026, 11, 2, 10, 30, tzinfo=gio_vn.VN)
# 06:30 VN = 23:30Z of the previous day (inside 06:00-10:00); 05:30 VN is outside the window.
ROWS = [
    {"productionTime": "2026-11-01T23:30:00Z", "serialQty": 1, "process": "P1", "lineCode": "ASSB"},
    {"productionTime": "2026-11-01T22:30:00Z", "serialQty": 5, "process": "P1", "lineCode": "ASSB"},
]


class FakeSvc:
    def __init__(self):
        self._defaults = {"DJVN": {"factoryPks": "DJVN1-13"}}
        self.calls = []

    async def _fetch_all(self, routing, path, params, token=None):
        self.calls.append(dict(params))
        # Like the real MES on 02/11: the 06:xx scans belong to the previous MES date.
        return [dict(r) for r in ROWS] if str(params.get("from")) <= "2026-11-01" else []


class Patch:
    """Set attributes for the duration of a block and restore them afterwards."""

    def __init__(self, *items):
        self.items = items
        self.saved = []

    def __enter__(self):
        for obj, name, value in self.items:
            self.saved.append((obj, name, getattr(obj, name)))
            setattr(obj, name, value)

    def __exit__(self, *exc):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)


async def _fixed_window(*_a, **_k):
    return DAY, "06:00", "10:00", None


async def _one_machine(*_a, **_k):
    return {"ma": "M1", "ten": "M1", "process_id": "P1", "so_may": 1}


# --- production_intraday: "since 06:00 until now"
svc = FakeSvc()
with Patch((pi, "get_oee_service", lambda: svc), (gio_vn, "bay_gio", lambda: NOW),
           (dss, "giai_khung", _fixed_window), (auth_plan, "token_nguoi_hoi", lambda: None)):
    out = asyncio.run(pi._run_impl({"filters": {"factoryCode": "DJVN"},
                                    "args": {"time_window": {"start": "2026-11-02T06:00", "end": "bay_gio"}},
                                    "locale": "vi"}))
scan_calls = [c for c in svc.calls if "displayType" in c]
check("intraday asks MES from the previous day", scan_calls and scan_calls[-1].get("from") == "2026-11-01",
      scan_calls)
check("intraday keeps 'to' on the window day", scan_calls and scan_calls[-1].get("to") == "2026-11-02", scan_calls)
rows = out.get("rows") or []
check("intraday counts the 06:30 scan", rows and rows[0].get("total") == 1, rows)
check("intraday drops the 05:30 scan (outside the window)", rows and rows[0].get("total") != 6, rows)

# --- dem_serial_service: one machine's scans 06:00-10:00
svc2 = FakeSvc()
with Patch((oee_service, "get_oee_service", lambda: svc2), (gio_vn, "bay_gio", lambda: NOW),
           (dss, "doc_khung_gio", lambda text, args=None: (DAY, "06:00", "10:00")),
           (dss, "kiem_ngay_args", lambda args: None), (dss, "giai_may", _one_machine),
           (auth_plan, "token_nguoi_hoi", lambda: None)):
    out2 = asyncio.run(dss.chay({"filters": {"factoryCode": "DJVN"}, "args": {"gio_tu": "06:00", "gio_den": "10:00"},
                                 "text": "may M1 tu 6h den 10h", "locale": "vi"}))
check("scan count asks MES from the previous day", svc2.calls and svc2.calls[-1].get("from") == "2026-11-01",
      svc2.calls)
rows2 = out2.get("rows") or []
check("scan count sees the 06:30 scan", rows2 and rows2[0].get("so_luot") == 1, (rows2, out2.get("chat_text")))

if FAILS:
    print("failed:", FAILS)
print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT))
sys.exit(1 if FAILS else 0)
