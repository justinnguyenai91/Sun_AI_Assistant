# -*- coding: utf-8 -*-
"""MUSE-32R-b v2 (tier 4, intraday output): overnight shift het_ca.
No database, no MES, no network. Fake MES replays calendar segments and
production-result rows. Expectations come from PHAN-HOI-v2, not from the
product code: a shift starting 22:00 on day D and ending 06:00 on day D+1
is one shift; at 02:00 on D+1 asking from shift start to shift end sums
[22:00 D, 02:00 D+1), names shift end 06:00, and scans from D.
Run from Backend: python3 tests/test_32r_b_v2.py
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
from app.ai import khung_tra_loi as ktl
VN = gio_vn.VN
D = date(2026, 10, 20)
D1 = D + timedelta(days=1)
NOW_NIGHT = datetime(2026, 10, 21, 2, 0, tzinfo=VN)
NOW_DAY = datetime(2026, 10, 21, 11, 0, tzinfo=VN)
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
def seg(line, tu, den, day, name="NIGHT"):
    a, b = utc(day, tu), utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}}, "shift": {"code": "SN", "name": name}, "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"), "workTime": (b - a).total_seconds() / 60}
def scan(day, hhmm, qty, line="L9", model="M9"):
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
# Overnight: shift 22:00 D -> 06:00 D+1, asked at 02:00 D+1 with day = D+1.
CAL_NIGHT = [seg("L9", "22:00", "06:00", D)]
ROWS_NIGHT = [scan(D, "21:00", 5), scan(D, "22:30", 10), scan(D1, "01:00", 20), scan(D1, "03:00", 100), scan(D1, "05:00", 7)]
mes = Mes(CAL_NIGHT, ROWS_NIGHT)
kind, res, _ = asyncio.run(run_case(mes, {"start": "dau_ca", "end": "het_ca", "day": D1.isoformat()}, NOW_NIGHT))
check("overnight het_ca: total 30 (rows after now excluded)", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 30, str((kind, res))[:300])
check("overnight het_ca: text names 22:00 start and 06:00 shift end", kind == "ok" and "22:00" in res["chat_text"] and "06:00" in res["chat_text"], str(res)[:300])
check("overnight het_ca: row day is shift start day D", kind == "ok" and res["rows"][0]["day"] == D.isoformat(), str(res)[:300])
# S2 02/11: the scan fetch always starts one day before the window day (real MES DJVN files early scans under the previous date).
check("overnight het_ca: scan from is D-1", mes.scan_params and mes.scan_params.get("from") == (D - timedelta(days=1)).isoformat(), str(mes.scan_params))
check("overnight het_ca: scan to covers D+1", mes.scan_params and mes.scan_params.get("to") == D1.isoformat(), str(mes.scan_params))
# Daytime het_ca control with different values from the cross-review file.
CAL_DAY = [seg("L3", "06:00", "15:00", D1, name="DAY")]
ROWS_DAY = [scan(D1, "07:00", 5, "L3", "M3"), scan(D1, "09:00", 7, "L3", "M3")]
kind, res, _ = asyncio.run(run_case(Mes(CAL_DAY, ROWS_DAY), {"start": "dau_ca", "end": "het_ca", "day": D1.isoformat()}, NOW_DAY))
check("daytime het_ca control: total 12, end 15:00 in text", kind == "ok" and res["rows"][0]["total"] == 12 and "15:00" in res["chat_text"], str((kind, res))[:300])
# Bare pi_window Korean sentence must be Korean and must not borrow the
# shift-calendar template (which would claim a calendar shift start).
bare_ko = ktl.cau("pi_window", "ko", tu="07:00", den="12:00", tong="30")
check("ko bare pi_window is Korean without calendar-shift wording", hangul(bare_ko) and "07:00" in bare_ko and "\uadfc\ubb34 \ub2ec\ub825" not in bare_ko, bare_ko)
# Unforeseen error inside run must return an error answer with no rows,
# never leak an exception to the caller.
orig_sum = PI.sum_window
def boom(*args, **kwargs):
    raise RuntimeError("boom-gia")
PI.sum_window = boom
try:
    kind, res, _ = asyncio.run(run_case(Mes(CAL_DAY, ROWS_DAY), {"start": "dau_ca", "end": "bay_gio", "day": D1.isoformat()}, NOW_DAY))
finally:
    PI.sum_window = orig_sum
check("unforeseen error: error answer, no rows, no exception", kind == "ok" and res["rows"] == [] and res["chat_text"] == ktl.cau("ds_loi_mes", "vi"), str((kind, res))[:300])
print("TONG: %d kiem, %d sai" % (n, fails))
print("%d/%d ca dung" % (n - fails, n))
print("HONG" if fails else "XANH")
sys.exit(1 if fails else 0)
