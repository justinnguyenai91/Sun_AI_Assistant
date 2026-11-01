# -*- coding: utf-8 -*-
"""MUSE-32R-a round 3 (PHAN-HOI-v3): tier 1 -> tier 4 for dau_ca -> het_ca.
Tier 1 keeps the symbolic window (no hoi_lai) and tier 4 resolves het_ca
from the MES calendar, with a fake MES replay. No Groq / MES / DB.

Two deviations from PHAN-HOI-v3, recorded here and in XONG (code b is
NOT changed in this round, so they are reported, not fixed):
 (b) yesterday: tier 1 hands over the symbolic window (day = yesterday)
     but tier 4 raises khung_nhieu_ngay - production_intraday.py
     refuses any dau_ca start on a past day, even when het_ca is
     resolved from that day's calendar. The test records that current
     behaviour instead of claiming a full yesterday window.
 (c) no calendar: tier 4 raises khung_hong (asks back, no numbers, no
     menu), not the ca_chua_co_lich template - that template is tier 2's
     kieu=ca path, tier 4's het_ca path raises khung_hong.
Run from Backend: python3 tests/test_32r_a_v3.py
"""
import asyncio
import io
import os
import sys
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-32r-v3", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
})
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)
from datetime import date, datetime, timedelta, timezone
from app import app as appmod
from app.dw import gio_vn
from app.adapters import auth_plan
from app.adapters import production_intraday as PI
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service
from app.planner import tool_selector as ts
VN = gio_vn.VN
D = date(2026, 10, 21)
Y = D - timedelta(days=1)
NOW = datetime(2026, 10, 21, 10, 0, tzinfo=VN)
REAL_BAY = gio_vn.bay_gio
fails = total = 0
def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))
    else:
        print("DAT ", name)
def utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
def seg(line, tu, den, day, name="DAY"):
    a, b = utc(day, tu), utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}}, "shift": {"code": "S", "name": name}, "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"), "workTime": (b - a).total_seconds() / 60}
def scan(day, hhmm, qty):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    return {"factoryCode": "FAC01", "lineCode": "L1", "modelCode": "M1", "serialQty": qty, "finalYn": "Y", "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}
class Mes:
    def __init__(self, lich, rows):
        self.lich, self.rows = lich, rows
    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            return _Rows(self.rows)
        return _Rows()
def tier1(text, tg):
    os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
    try:
        ts._khung_luot.set({"thoi_gian": tg})
        t = ts.tool_by_name("san_luong")
        plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {"factory": "TMS"}}
        return ts.reconcile_with_text(plan, text, {})
    finally:
        ts._khung_luot.set(None)
        os.environ.pop("HIEU_CAU_THOI_GIAN", None)
async def tier4(mes, window):
    svc = get_oee_service(); saved = svc._fetch_all; svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: NOW if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                return ("ok", await PI.run({"filters": {"factoryCode": "TMS"}, "args": {"time_window": window}, "text": "x", "locale": "vi"}), "")
            except Exception as e:
                return ("raise", type(e).__name__, getattr(e, "ly_do", ""))
    finally:
        svc._fetch_all = saved
gio_vn.bay_gio = lambda x=None: NOW if x is None else REAL_BAY(x)
try:
    TG = {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca tới hết ca", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"}
    p = tier1("sản lượng từ đầu ca tới hết ca", TG)
    w = (p.get("args") or {}).get("time_window") or {}
    check("v3-1 (a) tier1 today: symbolic window, no hoi_lai", w == {"start": "dau_ca", "end": "het_ca", "day": D.isoformat(), "detail": "trong_ngay:dau_ca-het_ca", "phrase": "từ đầu ca tới hết ca"} and not (p.get("time_result") or {}).get("hoi_lai"), (w, p.get("time_result")))
    check("v3-2 (a) gate does not ask on the symbolic mark", appmod._needs_period_question("sản lượng từ đầu ca tới hết ca", p, {}, "", time_result=p.get("time_result")) is False, p.get("time_result"))
    kind, res, _ = asyncio.run(tier4(Mes([seg("L1", "06:00", "14:00", D)], [scan(D, "07:00", 5), scan(D, "09:00", 7)]), w))
    check("v3-3 (a) tier4 today: total 12, names shift start 06:00 and end 14:00", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 12 and "06:00" in res["chat_text"] and "14:00" in res["chat_text"], str((kind, res))[:300])
    check("v3-4 (a) tier4 today: row day/start/end are the shift", kind == "ok" and res["rows"][0]["day"] == D.isoformat() and res["rows"][0]["start"] == "06:00" and res["rows"][0]["end"] == "14:00", str(res)[:300])
    TG_Y = dict(TG, ngay={"vi_tri": "truoc"}, nguyen_van="từ đầu ca hôm qua tới hết ca")
    py = tier1("sản lượng hôm qua từ đầu ca tới hết ca", TG_Y)
    wy = (py.get("args") or {}).get("time_window") or {}
    check("v3-5 (b) tier1 yesterday: symbolic window, day = yesterday, no hoi_lai", wy == {"start": "dau_ca", "end": "het_ca", "day": Y.isoformat(), "detail": "trong_ngay:dau_ca-het_ca", "phrase": "từ đầu ca hôm qua tới hết ca"} and not (py.get("time_result") or {}).get("hoi_lai"), (wy, py.get("time_result")))
    kind, res, ly = asyncio.run(tier4(Mes([seg("L1", "06:00", "14:00", Y)], [scan(Y, "07:00", 5), scan(Y, "09:00", 7), scan(Y, "13:00", 3)]), wy))
    check("v3-6 (b) tier4 yesterday, AS IN CODE b: asks back khung_nhieu_ngay (see header)", kind == "raise" and ly == "khung_nhieu_ngay", str((kind, res, ly)))
    kind, res, ly = asyncio.run(tier4(Mes([], [scan(D, "07:00", 5)]), w))
    check("v3-7 (c) tier4 no calendar: raises khung_hong, no rows", kind == "raise" and ly == "khung_hong", str((kind, res, ly)))
finally:
    gio_vn.bay_gio = REAL_BAY
print("DAT %d / %d, SAI %d" % (total - fails, total, fails))
raise SystemExit(1 if fails else 0)
