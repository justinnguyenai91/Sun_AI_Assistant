# -*- coding: utf-8 -*-
"""E138 H-2 — dem_serial calls day_so_far_args for an LLM frame that is
today with no hours. Expectations written from the task text, not from
the product code: today + no hours + calendar -> count from the first
shift start; today + no calendar -> 06:00; yesterday + no hours -> old
path (whole day as before); today + hours -> old path (hours kept); the
reply states the window used, in vi/en/ko. 0 Groq / 0 MES: catalogue,
process lookup, fetch, calendar and clock are all faked (harness adapted
from test_b66_dem_serial Env). Run: python tests/test_e138h2_dem_serial.py
(from Backend).
"""
import asyncio
import contextlib
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the, time_expressions  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI: %s%s" % (name, "" if got is None else " -> %r" % (got,)))


VN = timezone(timedelta(hours=7))
TODAY = date(2026, 11, 11)
YESTERDAY = date(2026, 11, 10)
NOW = datetime(2026, 11, 11, 10, 30, tzinfo=VN)
TEXT = "may airleak test 1 hom nay co bao nhieu so serial len he thong"
DM = [
    {"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester",
     "line_id": 1, "state": "RUNNING"},
]
CONG_DOAN = {"TMS-029-0001": {"process_id": 77, "so_may": 1}}
PROC_THEO_PK = {"FAC01-77": "AIRLEAK1"}
# Window [07:00, 10:30) VN = [00:00, 03:30) UTC on 2026-11-11.
DATA = [
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-11T00:00:00Z", "actualDate": "2026-11-11"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-11T01:30:00Z", "actualDate": "2026-11-11"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-11T03:29:59.999999Z", "actualDate": "2026-11-11"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-11T03:30:00Z", "actualDate": "2026-11-11"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-10T01:30:00Z", "actualDate": "2026-11-10"},
]
LICH = {"doan": [{"bat_dau": datetime(2026, 11, 11, 7, 0, tzinfo=VN), "ten_ca": "Ca 1"},
                  {"bat_dau": datetime(2026, 11, 11, 15, 0, tzinfo=VN), "ten_ca": "Ca 2"}]}


def kl(nv, don_vi, vi_tri):
    return {"kieu": "ky_lich", "nguyen_van": nv, "don_vi": don_vi, "vi_tri": vi_tri}


def trong(nv, ngay, bd, kt, gbd=None, gkt=None):
    t = {"kieu": "trong_ngay", "nguyen_van": nv, "ngay": {"vi_tri": ngay}, "bat_dau": bd, "ket_thuc": kt}
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    if gkt:
        t["gio_ket_thuc_nguyen_van"] = gkt
    return t


def tw(gio_tu="00:00", gio_den="23:59", d1="2026-11-11", d2="2026-11-11"):
    return {"from": d1, "to": d2, "key": "time_window", "gio_tu": gio_tu, "gio_den": gio_den}


def khung_today_vi():
    return {"thoi_gian": kl("hom nay", "ngay", "nay")}


class Env:
    def __init__(self, data, find=None, now=NOW, lich="ok"):
        self.data, self.find, self.now, self.lich = data, find, now, lich
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        proc = PROC_THEO_PK.get(params.get("processPks"))
        out = _Rows(r for r in self.data
                    if (proc is None or r["process"] == proc) and params["from"] <= r["actualDate"] <= params["to"])
        out.truncated = 0
        return out

    async def cong_doan(self, fac, ma):
        return CONG_DOAN.get(ma)

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen(self, fac, args=None):
        return []

    async def lich_hom_nay(self, factory, ngay, token=None, bao_loi=False):
        if self.lich == "loi":
            raise RuntimeError("lich MES hong (gia)")
        return LICH

    def run(self, text=TEXT, fac="TMS", locale="vi", args=None, khung=None, token="tok-gia"):
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find, svc.lich_hom_nay)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: self.now if now is None else sv[4](now)
        time_expressions.find = lambda t, today=None: self.find
        svc.lich_hom_nay = self.lich_hom_nay
        try:
            plan = {"filters": {"factoryCode": fac}, "args": args or {}, "text": text, "locale": locale,
                    "auth": {"mes_token": token}}
            if khung is not None:
                # E300 (E312): the ticket frame carries the machine the
                # question names; the service never reads it from the text.
                plan["khung"] = dict(khung, doi_tuong=[{"nguyen_van": "airleak test 1", "loai": "may"}])
            try:
                from app.adapters import auth_plan as _ap
            except ImportError:
                _ap = None
            khai = _ap.nguoi_hoi({"mes_token": token}) if _ap is not None and hasattr(_ap, "authorization") else contextlib.nullcontext()
            try:
                with khai:
                    return asyncio.run(D.chay(plan))
            except D._CauCoDinh as e:
                return {"loi": e, "chat_text": e.text(locale), "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find, svc.lich_hom_nay) = sv


# 1. Today, no hours, calendar with first shift 07:00 -> window [07:00, 10:30).
for loc in ("vi", "en", "ko"):
    e = Env(DATA, find=None)
    r = e.run(locale=loc, khung=khung_today_vi())
    check("today+lich %s: no ask-back" % loc, "loi" not in r, r.get("chat_text"))
    check("today+lich %s: rows gio_tu 07:00" % loc, r.get("rows") and r["rows"][0]["gio_tu"] == "07:00", r.get("rows"))
    check("today+lich %s: rows gio_den 10:30" % loc, r.get("rows") and r["rows"][0]["gio_den"] == "10:30", r.get("rows"))
    check("today+lich %s: so_serial 3 in window" % loc, r.get("rows") and r["rows"][0]["so_serial"] == 3, r.get("rows"))
    check("today+lich %s: reply states 07:00 and 10:30" % loc, "07:00" in r.get("chat_text", "") and "10:30" in r.get("chat_text", ""), r.get("chat_text"))
    check("today+lich %s: 1 MES scan call" % loc, len(e.calls) == 1 and e.calls[0][1] == SCAN_PATH, e.calls)

# 1b. Same frame in en/ko wording and in trong_ngay form.
for ten, khung in (("en today", {"thoi_gian": kl("today", "ngay", "nay")}),
                   ("ko today", {"thoi_gian": kl("오늘", "ngay", "nay")}),
                   ("trong_ngay tu sang", {"thoi_gian": trong("tu sang toi gio", "nay", "dau_ca", "bay_gio")})):
    e = Env(DATA, find=None)
    r = e.run(khung=khung)
    check("%s: gio_tu 07:00" % ten, r.get("rows") and r["rows"][0]["gio_tu"] == "07:00", r.get("rows"))
    check("%s: so_serial 3" % ten, r.get("rows") and r["rows"][0]["so_serial"] == 3, r.get("rows"))

# 2. Today, no hours, calendar unreadable -> 06:00 fallback.
e = Env(DATA, find=None, lich="loi")
r = e.run(khung=khung_today_vi())
check("today+no-lich: gio_tu 06:00", r.get("rows") and r["rows"][0]["gio_tu"] == "06:00", r.get("rows"))
check("today+no-lich: gio_den 10:30", r.get("rows") and r["rows"][0]["gio_den"] == "10:30", r.get("rows"))
check("today+no-lich: reply states 06:00", "06:00" in r.get("chat_text", ""), r.get("chat_text"))

# 3. Yesterday, no hours -> old path: whole yesterday, H-2 must not apply.
e = Env(DATA, find=tw("00:00", "23:59", "2026-11-10", "2026-11-10"))
r = e.run(khung={"thoi_gian": kl("hom qua", "ngay", "truoc")})
check("yesterday: no ask-back", "loi" not in r, r.get("chat_text"))
check("yesterday: ngay 2026-11-10", r.get("rows") and r["rows"][0]["ngay"] == "2026-11-10", r.get("rows"))
check("yesterday: whole day 00:00-23:59", r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == ("00:00", "23:59"), r.get("rows"))
check("yesterday: so_serial 1", r.get("rows") and r["rows"][0]["so_serial"] == 1, r.get("rows"))

# 4. Today with hours -> old path, hours kept.
e = Env(DATA, find=tw("08:00", "10:00"))
r = e.run(khung={"thoi_gian": trong("08:00 - 10:00 hom nay", "nay", "gio", "gio", "08:00", "10:00")})
check("today+hours: gio_tu 08:00", r.get("rows") and r["rows"][0]["gio_tu"] == "08:00", r.get("rows"))
check("today+hours: gio_den 10:00", r.get("rows") and r["rows"][0]["gio_den"] == "10:00", r.get("rows"))
check("today+hours: so_serial 1", r.get("rows") and r["rows"][0]["so_serial"] == 1, r.get("rows"))

# 5. No LLM frame at all -> old path asks back, 0 MES calls.
e = Env(DATA, find=None)
r = e.run(khung=None)
check("no-khung: HoiLai, 0 MES", isinstance(r.get("loi"), D.HoiLai) and not e.calls, r.get("chat_text"))

# 6. Tier-1 args already carry dau_ca -> same first-shift window (H-2 must not disturb it).
e = Env(DATA, find=None)
r = e.run(args={"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}, khung=khung_today_vi())
check("args dau_ca: gio_tu 07:00", r.get("rows") and r["rows"][0]["gio_tu"] == "07:00", r.get("rows"))
check("args dau_ca: so_serial 3", r.get("rows") and r["rows"][0]["so_serial"] == 3, r.get("rows"))

print("DAT %d/%d ca" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
