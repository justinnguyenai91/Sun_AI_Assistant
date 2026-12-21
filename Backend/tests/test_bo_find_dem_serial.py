# -*- coding: utf-8 -*-
"""KHOAN-BO-FIND-DEM-SERIAL-SUA-V1 (B4) — dem_serial window sources after the
time_expressions.find fallback is removed from dem_serial_service.

Law (brief + tools.yaml dem_serial description + dem_serial_service header):
the window comes from args or from the ticket frame, never from re-reading
the question text; a turn with no usable window asks back (no default
window). The frame goes through the shared tier-2 resolver doi_moc.

Checks (hand-written frames and stub rows, 0 LLM / 0 MES / 0 DB; the clock
is pinned to 2026-10-19 21:00 VN):
  * frame trong_ngay with explicit hours -> exactly that (day, from, to);
  * frame dau_ca / current_shift -> like the H-2 path: first shift start
    (calendar unreadable in the stub -> the 06:00 default) to now;
  * frame spanning several days -> counted over its production days (E977);
  * frame reversed -> HoiLai khung_dao; a single PAST day with no hours ->
    the whole day 00:00-23:59 (owner law H-2, last line), in vi/en/ko
    wordings; today with no hours -> the H-2 day-so-far window, not
    thieu_khung;
  * no frame + hours only in the question text -> HoiLai thieu_khung, with
    time_expressions.find patched to raise (proves no find path remains);
  * full args -> unchanged, also with find patched to raise;
  * doc_khung_gio called directly: args only (incl. the 31/12 boundary),
    no args -> HoiLai even when find would have returned a window.
Run: python tests/test_bo_find_dem_serial.py (from Backend).
"""
import asyncio
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("BACKEND", "groq")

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
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 19)
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
CAU = "may airleak test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong"


def row(utc, qty=1, serial=None):
    r = {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": qty, "productionTime": utc,
         "actualDate": "2026-10-19", "modelCode": "M1", "prodOrderNo": "PO1", "lineCode": "CA01",
         "workstation": "WS1"}
    if serial is not None:
        r["serialNo"] = serial
    return r


# Scans: 05:30 VN (before any window), 06:30, 12:10, 12:20, 19:30 VN.
DATA = [row("2026-10-18T22:30:00Z"), row("2026-10-18T23:30:00Z"),
        row("2026-10-19T05:10:00Z"), row("2026-10-19T05:20:00Z"), row("2026-10-19T12:30:00Z")]

KHUNG_GIO_RO = {"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "tu 19h04 den 20h04",
                              "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                              "gio_bat_dau_nguyen_van": "19h04", "ket_thuc": "gio",
                              "gio_ket_thuc_nguyen_van": "20h04"}}
KHUNG_DAU_CA = {"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "tu sang toi gio",
                              "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}}
KHUNG_CURRENT = {"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "ca hien tai",
                               "ngay": {"vi_tri": "nay"}, "bat_dau": "current_shift", "ket_thuc": "bay_gio"}}
KHUNG_NHIEU_NGAY = {"thoi_gian": {"kieu": "gan_day", "nguyen_van": "3 ngay gan day",
                                  "don_vi": "ngay", "so_nguyen_van": "3"}}
KHUNG_DAO = {"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "tu 20h04 den 19h04",
                           "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                           "gio_bat_dau_nguyen_van": "20h04", "ket_thuc": "gio",
                           "gio_ket_thuc_nguyen_van": "19h04"}}
KHUNG_NGAY_QUA = {"thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "18/10/2026",
                                 "ngay": 18, "thang": 10, "nam": 2026}}
KHUNG_QUA_KY_LICH = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hom qua",
                                   "don_vi": "ngay", "vi_tri": "truoc"}}
KHUNG_QUA_EN = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "yesterday",
                              "don_vi": "ngay", "vi_tri": "truoc"}}
KHUNG_QUA_KO = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "\uc5b4\uc81c",
                              "don_vi": "ngay", "vi_tri": "truoc"}}
KHUNG_HOM_NAY = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hom nay",
                               "don_vi": "ngay", "vi_tri": "nay"}}
KHUNG_KHONG_CO = {"thoi_gian": {"kieu": "khong_co"}}


class FindBiGoi(BaseException):
    """Raised by the banned find stub. BaseException on purpose: the old
    doc_khung_gio swallowed `except Exception` around find, so an ordinary
    error could not prove the find path is gone; this one escapes any such
    swallow and fails the case instead."""


def _boom(t, today=None):
    raise FindBiGoi("find must not be called")


class Env:
    def __init__(self, data, ban_find=False):
        self.data, self.calls, self.ban_find = data, [], ban_find

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        return _Rows(self.data)

    async def cong_doan(self, fac, ma):
        return {"process_id": 77, "so_may": 1}

    async def nap(self, fac):
        return [dict(x, factory="FAC01") for x in DM]

    async def co_quyen(self, fac, args=None):
        return []

    async def lich(self, factory, ngay, token=None, bao_loi=False):
        return {"_loi": "mes"}

    async def gio_bat_dau_nha_may(self, routing, token=None):
        return None

    def run(self, args=None, khung=None, text=CAU, token="tok-gia"):
        svc = get_oee_service()
        sv = (svc._fetch_all, svc.lich_hom_nay, getattr(svc, "factory_start_hour", None),
              D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, svc.lich_hom_nay = self.fetch, self.lich
        if sv[2] is not None:
            svc.factory_start_hour = self.gio_bat_dau_nha_may
        D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.cong_doan, self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else sv[6](now)
        if self.ban_find:
            time_expressions.find = _boom
        try:
            plan = {"filters": {"factoryCode": "TMS"}, "args": args or {}, "text": text, "locale": "vi"}
            if khung is not None:
                # E300 (E312): the ticket frame carries the machine the
                # question names; the service never reads it from the text.
                plan["khung"] = dict(khung, doi_tuong=[{"nguyen_van": "airleak test 1", "loai": "may"}])
            from app.adapters import auth_plan as _ap
            with _ap.nguoi_hoi({"mes_token": token}):
                try:
                    return asyncio.run(D.chay(plan))
                except D.HoiLai as e:
                    return {"loi": e.ly_do}
                except FindBiGoi:
                    return {"loi": "find_bi_goi"}
        finally:
            svc._fetch_all, svc.lich_hom_nay = sv[0], sv[1]
            if sv[2] is not None:
                svc.factory_start_hour = sv[2]
            (D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv[3], sv[4], sv[5], sv[6], sv[7]

    def so_luot_quet(self):
        return len([c for c in self.calls if c[1] == SCAN_PATH])


def cua_so(r):
    return (r["rows"][0]["ngay"], r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) if r.get("rows") else None


# 1. Frame with explicit hours -> exactly that window; scans inside counted.
e = Env(DATA)
r = e.run(khung=KHUNG_GIO_RO)
check("1 khung trong_ngay gio ro -> (2026-10-19, 19:04, 20:04)", cua_so(r) == ("2026-10-19", "19:04", "20:04"), r)
check("1 dem dung 1 serial trong khung (19:30 VN)", r.get("rows") and r["rows"][0]["so_serial"] == 1, r.get("rows"))
check("1 dung 1 luot quet MES", e.so_luot_quet() == 1, e.calls)

# 2. dau_ca / current_shift frames -> like H-2: 06:00 (no readable calendar) to now (21:00).
for ten, kh in (("dau_ca", KHUNG_DAU_CA), ("current_shift", KHUNG_CURRENT)):
    e = Env(DATA)
    r = e.run(khung=kh)
    check("2 khung %s -> (2026-10-19, 06:00, 21:00) nhu H-2" % ten,
          cua_so(r) == ("2026-10-19", "06:00", "21:00"), r)
    check("2 khung %s dem 4 serial tu 06:30 tro di" % ten,
          r.get("rows") and r["rows"][0]["so_serial"] == 4, r.get("rows"))

# 3. Multi-day frame. Re-pinned at ung19 merge (S2 21/12): KHOAN-E977
# (GS 22/11, intended rule change) counts a multi-day frame over its
# production days (H59: day start 06:00 -> next day 06:00) instead of
# asking back. '3 ngay gan day' at 19/10 = production days 17..19/10, one
# scan pass, every stub scan inside -> 5 serials.
e = Env(DATA)
r = e.run(khung=KHUNG_NHIEU_NGAY)
check("3 khung nhieu ngay -> ngay SX 17/10..19/10 (06:00-06:00), E977",
      cua_so(r) == ("2026-10-17", "06:00", "06:00") and r["rows"][0].get("ngay_den") == "2026-10-19", r)
check("3 khung nhieu ngay dem 5 serial", r.get("rows") and r["rows"][0]["so_serial"] == 5, r.get("rows"))
check("3 khung nhieu ngay -> 1 luot quet", e.so_luot_quet() == 1, e.calls)

# 4. Reversed frame -> khung_dao. A single past day with no hours -> the
# whole day 00:00-23:59 (H-2 last line; every stub scan falls on 2026-10-19
# VN, so the past-day count is 0). Today with no hours -> H-2, not thieu_khung.
check("4 khung dao -> HoiLai khung_dao", Env(DATA).run(khung=KHUNG_DAO).get("loi") == "khung_dao")
for ten, kh in (("ngay_ten 18/10", KHUNG_NGAY_QUA), ("ky_lich hom qua", KHUNG_QUA_KY_LICH),
                ("en yesterday", KHUNG_QUA_EN), ("ko yesterday", KHUNG_QUA_KO)):
    r = Env(DATA).run(khung=kh)
    check("4 ngay da qua khong gio (%s) -> (2026-10-18, 00:00, 23:59)" % ten,
          cua_so(r) == ("2026-10-18", "00:00", "23:59"), r)
    check("4 ngay da qua khong gio (%s) -> dem 0 serial (scan deu o 19/10)" % ten,
          r.get("rows") and r["rows"][0]["so_serial"] == 0, r.get("rows"))
r = Env(DATA).run(khung=KHUNG_HOM_NAY)
check("4 hom nay khong gio -> H-2 (2026-10-19, 06:00, 21:00), khong phai thieu_khung",
      cua_so(r) == ("2026-10-19", "06:00", "21:00"), r)
check("4 hom nay khong gio -> dem 4 serial nhu H-2", r.get("rows") and r["rows"][0]["so_serial"] == 4, r.get("rows"))

# 5. No frame (or khong_co) + hours only in the text + find banned -> thieu_khung, 0 scans.
for ten, kh in (("khong khung", None), ("khong_co", KHUNG_KHONG_CO)):
    e = Env(DATA, ban_find=True)
    r = e.run(khung=kh)
    check("5 %s + gio trong text + find bi cam -> HoiLai thieu_khung" % ten, r.get("loi") == "thieu_khung", r)
    check("5 %s -> 0 luot quet" % ten, e.so_luot_quet() == 0, e.calls)

# 6. Full args -> unchanged, even with find banned and a frame present.
e = Env(DATA, ban_find=True)
r = e.run(args={"gio_tu": "07:00", "gio_den": "08:00", "ngay": "2026-10-19"}, khung=KHUNG_GIO_RO)
check("6 args du -> giu nguyen (2026-10-19, 07:00, 08:00), args thang khung",
      cua_so(r) == ("2026-10-19", "07:00", "08:00"), r)
check("6 args du -> dem 0 (khong scan nao 07:00-08:00)", r.get("rows") and r["rows"][0]["so_serial"] == 0, r.get("rows"))

# 7. doc_khung_gio directly: args only; the 31/12 boundary through args.
check("7 doc_khung_gio args 31/12 -> (2026-12-31, 19:04, 20:04)",
      D.doc_khung_gio("x", {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-12-31"}) == (date(2026, 12, 31), "19:04", "20:04"))
# K7 rewrite: pin the clock to BAY_GIO (2026-10-19 21:00 VN, as Env.run does
# for cases 1-6) before the no-args call. Unpinned, the real clock decides:
# at 11:00 VN the 19:04-20:04 window has not arrived yet, so the ask-back
# reason is hoi_ngay instead of thieu_khung. Pinned past the window, the
# expectation is thieu_khung again. find stays banned, as before.
sv_find = time_expressions.find
_sv_bg7 = gio_vn.bay_gio
time_expressions.find = _boom
gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else _sv_bg7(now)
try:
    try:
        D.doc_khung_gio(CAU, None)
        r7 = None
    except D.HoiLai as ex:
        r7 = ex.ly_do
    except BaseException as ex:  # a find call would land here (FindBiGoi)
        r7 = "find_bi_goi:%s" % type(ex).__name__
finally:
    time_expressions.find = sv_find
    gio_vn.bay_gio = _sv_bg7
check("7 doc_khung_gio khong args + find bi cam -> HoiLai thieu_khung", r7 == "thieu_khung", r7)
try:
    D.doc_khung_gio("x", {"gio_tu": "20:04", "gio_den": "19:04", "ngay": "2026-10-19"})
    r7b = None
except D.HoiLai as ex:
    r7b = ex.ly_do
check("7 doc_khung_gio args dao -> khung_dao", r7b == "khung_dao", r7b)

# 8. khung_tu_phieu directly (clock pinned like Env): the past-day branch is
# bounded -- today and a future day with no hours still ask back, a multi-day
# frame still raises khung_nhieu_ngay. (Through chay() a today frame is
# claimed by the H-2 branch first, so this boundary is only visible here.)
_sv_bg = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: BAY_GIO if now is None else _sv_bg(now)


def _phieu(kh):
    try:
        return D.khung_tu_phieu(kh)
    except D.HoiLai as ex:
        return ex.ly_do


try:
    check("8 phieu ngay da qua khong gio -> (2026-10-18, 00:00, 23:59) truc tiep",
          _phieu(KHUNG_QUA_KY_LICH) == (date(2026, 10, 18), "00:00", "23:59"), _phieu(KHUNG_QUA_KY_LICH))
    check("8 phieu hom nay khong gio -> thieu_khung (nhanh ngay qua khong ap hom nay)",
          _phieu(KHUNG_HOM_NAY) == "thieu_khung", _phieu(KHUNG_HOM_NAY))
    check("8 phieu ngay tuong lai khong gio -> thieu_khung", _phieu(
        {"thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "20/10/2026", "ngay": 20, "thang": 10, "nam": 2026}}) == "thieu_khung")
    # Re-pinned at ung19 merge (S2 21/12): E977 multi-day frame -> its
    # production-day range directly, no ask-back.
    check("8 phieu nhieu ngay -> (17/10, 19/10, 06:00, 06:00) truc tiep, E977",
          _phieu(KHUNG_NHIEU_NGAY) == (date(2026, 10, 17), date(2026, 10, 19), "06:00", "06:00"), _phieu(KHUNG_NHIEU_NGAY))
finally:
    gio_vn.bay_gio = _sv_bg

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
