# -*- coding: utf-8 -*-
"""Cross-review MUSE-R-32R-b for MUSE-32R-b (tier 4, intraday output).
No database, no MES, no network. Fake MES replays calendar segments and
production-result rows. Cases are the same classes the article lists
(end-of-shift, Korean answers, model grouping, token failure, past day)
but with values the article did not list. Run from Backend:
  python3 tests/test_rv_32R_b.py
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
from app.adapters import production_intraday as PI
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service
from app.adapters.errors import MesAuthError
from app.ai import khung_tra_loi as ktl
VN = gio_vn.VN
D = date(2026, 10, 21)
NOW = datetime(2026, 10, 21, 10, 30, tzinfo=VN)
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
def seg(line, tu, den, day=D):
    a, b = utc(day, tu), utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}}, "shift": {"code": "S1", "name": "SHIFT 1"}, "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"), "workTime": (b - a).total_seconds() / 60}
def scan(day, hhmm, qty, line="L1", model="M1"):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    return {"factoryCode": "FAC01", "lineCode": line, "modelCode": model, "serialQty": qty, "finalYn": "Y", "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}
class Mes:
    def __init__(self, lich, rows, scan_err=None):
        self.lich, self.rows, self.scan_err = lich, rows, scan_err
    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            if self.scan_err is not None:
                raise self.scan_err
            return _Rows(self.rows)
        return _Rows()
async def run_case(mes, window, now, locale="vi", group=None):
    svc = get_oee_service(); saved = svc._fetch_all; svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        args = {"time_window": window}
        if group is not None:
            args["group_by"] = group
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                return ("ok", await PI.run({"filters": {"factoryCode": "TMS"}, "args": args, "text": "x", "locale": locale}), "")
            except Exception as e:
                return ("raise", type(e).__name__, getattr(e, "ly_do", ""))
    finally:
        svc._fetch_all = saved; gio_vn.bay_gio = REAL_BAY
CAL = [seg("L1", "05:00", "14:00"), seg("L2", "07:00", "15:00")]
ROWS = [scan(D, "06:00", 10), scan(D, "08:00", 20, "L2", "M2")]
kind, res, _ = asyncio.run(run_case(Mes(CAL, ROWS), {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}, NOW))
check("het_ca daytime: no crash, total 30, end 14:00 in text", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 30 and "14:00" in res["chat_text"], str((kind, res))[:300])
check("ko running line is Korean", hangul(ktl.cau("pi_window_running", "ko", lay="10:30")), ktl.cau("pi_window_running", "ko", lay="10:30"))
check("ko truncated line is Korean", hangul(ktl.cau("pi_window_truncated", "ko")), ktl.cau("pi_window_truncated", "ko"))
check("ko line/model question is Korean", hangul(ktl.cau("ds_pi_chi_line_model", "ko")), ktl.cau("ds_pi_chi_line_model", "ko"))
kind, res, _ = asyncio.run(run_case(Mes(CAL, ROWS), {"start": "dau_ca", "end": "bay_gio", "day": D.isoformat()}, NOW, group=["model"]))
check("control model grouping", kind == "ok" and res["rows"][0]["groups"] == {"M1": 10, "M2": 20}, str((kind, res))[:300])
kind, res, _ = asyncio.run(run_case(Mes(CAL, ROWS), {"start": "dau_ca", "end": "bay_gio", "day": D.isoformat()}, NOW, group=["line", "model"]))
check("control line+model grouping", kind == "ok" and res["rows"][0]["groups"] == {"L1 / M1": 10, "L2 / M2": 20}, str((kind, res))[:300])
kind, res, _ = asyncio.run(run_case(Mes(CAL, ROWS, scan_err=MesAuthError(SCAN_PATH, "unauthorized", status=401)), {"start": "dau_ca", "end": "bay_gio", "day": D.isoformat()}, NOW))
check("control token 401 on scan raises", kind == "raise" and res == "MesAuthError", str((kind, res)))
Y = D - timedelta(days=1)
kind, res, _ = asyncio.run(run_case(Mes([seg("L1", "05:00", "14:00", Y)], [scan(Y, "09:00", 7), scan(Y, "13:00", 3)]), {"start": "2026-10-20T08:00+07:00", "end": "2026-10-20T12:00+07:00", "day": Y.isoformat()}, NOW))
check("control past day ISO window", kind == "ok" and res["rows"][0]["total"] == 7, str((kind, res))[:300])
kind, res, reason = asyncio.run(run_case(Mes(CAL, ROWS), {"start": "dau_ca", "end": "bay_gio", "day": Y.isoformat()}, NOW))
check("control dau_ca on a past day asks back", kind == "raise" and reason == "khung_nhieu_ngay", str((kind, res, reason)))
print("TONG: %d kiem, %d sai" % (n, fails))
print("HONG" if fails else "XANH")
sys.exit(1 if fails else 0)
