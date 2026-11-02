# -*- coding: utf-8 -*-
"""MUSE-32R-b v3 (tier 4, intraday output): past-day het_ca, no-calendar
ask-back, and calendar-failure handling. No database, no MES, no network.
Fake MES replays calendar segments and production-result rows. Expectations
come from PHAN-HOI-v3, not from the product code: a past day's resolved
shift is one finished shift (not a multi-day window); a calendar that
answers but has no shift asks back with ca_chua_co_lich; a calendar call
that fails is a MES error answer with no numbers; a token error
propagates. The dau_ca -> bay_gio past-day ask-back is kept.
Run from Backend: python3 tests/test_32r_b_v3.py
"""
import asyncio
import io
import os
import sys
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from datetime import date, datetime, timedelta, timezone
from app.dw import gio_vn
from app.adapters import auth_plan
from app.adapters import dem_serial_service as dss
from app.adapters import production_intraday as PI
from app.adapters.errors import MesAuthError
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service
from app.ai import khung_tra_loi as ktl
VN = gio_vn.VN
D = date(2026, 10, 21)
Y = D - timedelta(days=1)
NOW = datetime(2026, 10, 21, 10, 0, tzinfo=VN)
LATE = datetime(2026, 10, 21, 23, 0, tzinfo=VN)
REAL_BAY = gio_vn.bay_gio
fails = 0
n = 0
def check(name, cond, detail=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)
    else:
        print("DAT ", name)
def hangul(text):
    return any("\uac00" <= c <= "\ud7a3" or "\u1100" <= c <= "\u11ff" for c in text)
def utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
def seg(line, tu, den, day, name="DAY"):
    a, b = utc(day, tu), utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}}, "shift": {"code": "S", "name": name}, "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"), "workTime": (b - a).total_seconds() / 60}
def scan(day, hhmm, qty, line="L1", model="M1"):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    return {"factoryCode": "FAC01", "lineCode": line, "modelCode": model, "serialQty": qty, "finalYn": "Y", "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}
class Mes:
    def __init__(self, lich, rows):
        self.lich, self.rows, self.scan_params = lich, rows, None
    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            self.scan_params = dict(params or {})
            return _Rows(self.rows)
        return _Rows()
class MesCalFail:
    def __init__(self, rows):
        self.rows = rows
    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            raise RuntimeError("mes 500")
        return _Rows(self.rows)
class MesCalToken:
    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            raise MesAuthError("/work-calendar/search", status=401)
        return _Rows()
async def run_case(mes, window, now, locale="vi"):
    svc = get_oee_service(); saved = svc._fetch_all; svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                return ("ok", await PI.run({"filters": {"factoryCode": "TMS"}, "args": {"time_window": window}, "text": "x", "locale": locale}), "")
            except Exception as e:
                return ("raise", type(e).__name__, getattr(e, "ly_do", ""))
    finally:
        svc._fetch_all = saved; gio_vn.bay_gio = REAL_BAY
# Yesterday full shift: 06:00-14:00, scans 07:00=5, 09:00=7, 13:00=3;
# 15:00 (after shift end) and today rows must not count.
mes = Mes([seg("L1", "06:00", "14:00", Y)], [scan(Y, "07:00", 5), scan(Y, "09:00", 7), scan(Y, "13:00", 3), scan(Y, "15:00", 100), scan(D, "07:00", 50)])
kind, res, _ = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "het_ca", "day": Y.isoformat()}, NOW))
check("yesterday het_ca: total 15", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 15, str((kind, res))[:300])
check("yesterday het_ca: row day/start/end are the shift", kind == "ok" and res["rows"][0]["day"] == Y.isoformat() and res["rows"][0]["start"] == "06:00" and res["rows"][0]["end"] == "14:00", str(res)[:300])
check("yesterday het_ca: text names 06:00 and 14:00", kind == "ok" and "06:00" in res["chat_text"] and "14:00" in res["chat_text"], str(res)[:300])
check("yesterday het_ca: no running note for a finished shift", kind == "ok" and "ca còn đang chạy" not in res["chat_text"], str(res)[:300])
# S2 02/11: from starts one day early (real MES DJVN files early scans under the previous date); to stays the shift day.
check("yesterday het_ca: scan range ends on the shift day, from one day early", kind == "ok" and mes.scan_params and mes.scan_params.get("from") == (Y - timedelta(days=1)).isoformat() and mes.scan_params.get("to") == Y.isoformat(), str(mes.scan_params))
# Today running shift (control): total 12, running note present.
mes = Mes([seg("L1", "06:00", "14:00", D)], [scan(D, "07:00", 5), scan(D, "09:00", 7), scan(D, "15:00", 100)])
kind, res, _ = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, NOW))
check("today het_ca: total 12", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 12, str((kind, res))[:300])
check("today het_ca: running note present while shift runs", kind == "ok" and "ca còn đang chạy" in res["chat_text"], str(res)[:300])
# Guard kept: dau_ca -> bay_gio on a past day still asks back, no scan.
mes = Mes([seg("L1", "06:00", "14:00", Y)], [scan(Y, "07:00", 5)])
kind, res, ly = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "bay_gio", "day": Y.isoformat()}, NOW))
check("guard: dau_ca -> bay_gio on a past day asks back khung_nhieu_ngay", kind == "raise" and ly == "khung_nhieu_ngay", str((kind, res, ly)))
check("guard: no scan call for the ask-back", mes.scan_params is None, str(mes.scan_params))
# No calendar at all: ask back ca_chua_co_lich, no scan.
mes = Mes([], [scan(D, "07:00", 5)])
kind, res, ly = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, NOW))
check("no calendar: raises ca_chua_co_lich", kind == "raise" and ly == "ca_chua_co_lich", str((kind, res, ly)))
check("no calendar: no scan call", mes.scan_params is None, str(mes.scan_params))
# Asked day empty, previous day shift not running at now: same ask-back.
mes = Mes([seg("L1", "06:00", "14:00", Y)], [scan(D, "07:00", 5)])
kind, res, ly = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, NOW))
check("prev shift not running: raises ca_chua_co_lich", kind == "raise" and ly == "ca_chua_co_lich", str((kind, res, ly)))

# Shifts exist but none contains now: earliest shift wins.
mes = Mes([seg("L1", "06:00", "14:00", D), seg("L1", "15:00", "22:00", D)], [scan(D, "07:00", 5), scan(D, "13:00", 3), scan(D, "16:00", 100)])
kind, res, _ = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, LATE))
check("earliest shift: total 8 from first shift only", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 8, str((kind, res))[:300])
check("earliest shift: row end is 14:00", kind == "ok" and res["rows"][0]["end"] == "14:00", str(res)[:300])
check("earliest shift: no running note after shift end", kind == "ok" and "ca còn đang chạy" not in res["chat_text"], str(res)[:300])
# Calendar call fails (5xx/network): MES error answer, no numbers.
kind, res, _ = asyncio.run(run_case(MesCalFail([scan(D, "07:00", 5)]), {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, NOW))
check("calendar failure: MES error answer", kind == "ok" and res["chat_text"] == ktl.cau("ds_loi_mes", "vi"), str((kind, res))[:300])
check("calendar failure: no rows", kind == "ok" and res["rows"] == [], str(res)[:300])
# Calendar token error (401) propagates, it is not an ask-back.
kind, res, ly = asyncio.run(run_case(MesCalToken(), {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, NOW))
check("calendar token error: MesAuthError propagates", kind == "raise" and res == "MesAuthError", str((kind, res, ly)))
# Ask-back renders in vi/en/ko through the ds_ alias, no KeyError.
exc = dss.HoiLai("ca_chua_co_lich")
check("render: vi ask-back equals the tier-2 question", exc.text("vi") == ktl.cau("hoi_ky_ca_chua_co_lich", "vi"), exc.text("vi"))
check("render: en ask-back equals the tier-2 question", exc.text("en") == ktl.cau("hoi_ky_ca_chua_co_lich", "en"), exc.text("en"))
check("render: ko ask-back is Korean and differs from en", hangul(exc.text("ko")) and exc.text("ko") != exc.text("en"), exc.text("ko"))
print("TONG: %d kiem, %d sai" % (n, fails))
print("%d/%d ca dung" % (n - fails, n))
print("XANH" if not fails else "HONG")
raise SystemExit(1 if fails else 0)

