# -*- coding: utf-8 -*-
"""KHOAN-E159-B1 — dem_serial doc duoc args.time_window va args from/to hom nay.

Ky vong viet tay tu de-bai, khong lay tu code dang kiem:
(a) khung_tu_args: time_window start dau_ca/current_shift/ISO -> bat_dau,
    end bay_gio/het_ca/ISO -> ket_thuc (E828: het_ca is a real tier-1 end
    symbol, thoi_gian_ghep.py:186); thieu mot dau / ISO hong -> None;
    duong bat_dau cu khong doi.
(b) day_so_far_from_args: from = to = hom nay, khong gio -> dau_ca/bay_gio;
    ngay qua khu / nhieu ngay / co gio / co time_window -> None.
(c) dem_serial chay(): time_window dung -> dem duoc, khong thieu_khung;
    from = to = hom nay, khong khung LLM, cau la cum thu lai (mo phong luot
    Rerun) -> dem tu dau ca; from/to hom qua -> hoi lai, 0 luot MES.
0 Groq / 0 MES that: lich, dong ho, fetch, find deu gia (mau Env cua
test_e138h2_dem_serial). Chay: python tests/test_e159_b1.py (tu Backend).
"""
import asyncio
import contextlib
import copy
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thoi_gian_ghep as TG  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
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
TODAY = date(2026, 11, 12)
YESTERDAY = date(2026, 11, 11)
NOW = datetime(2026, 11, 12, 10, 30, tzinfo=VN)
DICT = {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}


def tw(start, end, day="2026-11-12"):
    return {"start": start, "end": end, "day": day, "detail": "trong_ngay:dau_ca", "phrase": ""}


# ---- (a) khung_tu_args doc time_window ----
check("tw dau_ca/bay_gio", TG.khung_tu_args({"time_window": tw("dau_ca", "bay_gio")}) == DICT,
      TG.khung_tu_args({"time_window": tw("dau_ca", "bay_gio")}))
check("tw current_shift/bay_gio",
      TG.khung_tu_args({"time_window": tw("current_shift", "bay_gio")}) == {"bat_dau": "current_shift", "ket_thuc": "bay_gio"},
      TG.khung_tu_args({"time_window": tw("current_shift", "bay_gio")}))
check("tw ISO/ISO",
      TG.khung_tu_args({"time_window": tw("2026-11-12T06:00+07:00", "2026-11-12T10:30+07:00")}) ==
      {"bat_dau": "2026-11-12T06:00+07:00", "ket_thuc": "2026-11-12T10:30+07:00"},
      TG.khung_tu_args({"time_window": tw("2026-11-12T06:00+07:00", "2026-11-12T10:30+07:00")}))
check("tw ISO khong mui gio",
      TG.khung_tu_args({"time_window": tw("2026-11-12T06:00", "2026-11-12T10:30")}) ==
      {"bat_dau": "2026-11-12T06:00", "ket_thuc": "2026-11-12T10:30"},
      TG.khung_tu_args({"time_window": tw("2026-11-12T06:00", "2026-11-12T10:30")}))
check("tw ISO Z",
      TG.khung_tu_args({"time_window": tw("2026-11-11T23:00:00Z", "2026-11-12T03:30:00Z")}) ==
      {"bat_dau": "2026-11-11T23:00:00Z", "ket_thuc": "2026-11-12T03:30:00Z"},
      TG.khung_tu_args({"time_window": tw("2026-11-11T23:00:00Z", "2026-11-12T03:30:00Z")}))
check("tw end het_ca -> ket_thuc het_ca (E828)",
      TG.khung_tu_args({"time_window": tw("dau_ca", "het_ca")}) == {"bat_dau": "dau_ca", "ket_thuc": "het_ca"},
      TG.khung_tu_args({"time_window": tw("dau_ca", "het_ca")}))
check("tw thieu start -> None", TG.khung_tu_args({"time_window": {"end": "bay_gio"}}) is None)
check("tw thieu end -> None", TG.khung_tu_args({"time_window": {"start": "dau_ca"}}) is None)
check("tw start la -> None", TG.khung_tu_args({"time_window": tw("hom nay", "bay_gio")}) is None)
check("tw start ISO hong ngay -> None",
      TG.khung_tu_args({"time_window": tw("2026-13-40T06:00", "bay_gio")}) is None)
check("tw start ISO hong gio -> None",
      TG.khung_tu_args({"time_window": tw("2026-11-12T25:00", "bay_gio")}) is None)
check("tw start chi ngay, khong gio -> None",
      TG.khung_tu_args({"time_window": tw("2026-11-12", "bay_gio")}) is None)
check("tw khong phai dict -> None", TG.khung_tu_args({"time_window": "dau_ca"}) is None)
check("tw + gio_tu -> None (duong cu uu tien)",
      TG.khung_tu_args({"time_window": tw("dau_ca", "bay_gio"), "gio_tu": "08:00"}) is None)
check("bat_dau cu van chay", TG.khung_tu_args({"bat_dau": "dau_ca"}) == DICT)
check("bat_dau cu + ket_thuc ISO", TG.khung_tu_args({"bat_dau": "dau_ca", "ket_thuc": "2026-11-12T10:30"}) ==
      {"bat_dau": "dau_ca", "ket_thuc": "2026-11-12T10:30"})
check("bat_dau + gio_tu -> None (cu)", TG.khung_tu_args({"bat_dau": "dau_ca", "gio_tu": "08:00"}) is None)
check("bat_dau uu tien hon time_window",
      TG.khung_tu_args({"bat_dau": "2026-11-12T08:00", "time_window": tw("dau_ca", "bay_gio")}) ==
      {"bat_dau": "2026-11-12T08:00", "ket_thuc": "bay_gio"})
check("args rong -> None", TG.khung_tu_args({}) is None)
check("args khong phai dict -> None", TG.khung_tu_args("dau_ca") is None)
_a = {"time_window": tw("dau_ca", "bay_gio")}
_b = copy.deepcopy(_a)
TG.khung_tu_args(_a)
check("khung_tu_args khong doi dau vao", _a == _b, _a)

# ---- (b) day_so_far_from_args ----
check("from/to hom nay -> dict", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12"}, TODAY) == DICT)
check("from/to dang date", KT.day_so_far_from_args({"from": TODAY, "to": TODAY}, TODAY) == DICT)
check("from/to dang datetime", KT.day_so_far_from_args({"from": NOW, "to": NOW}, TODAY) == DICT)
check("from/to dd/mm/yyyy", KT.day_so_far_from_args({"from": "12/11/2026", "to": "12/11/2026"}, TODAY) == DICT)
check("hom_nay dang datetime van nhan", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12"}, NOW) == DICT)
check("ngay hom nay + from/to hom nay -> dict", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12", "ngay": "2026-11-12"}, TODAY) == DICT)
check("hom qua -> None", KT.day_so_far_from_args({"from": "2026-11-11", "to": "2026-11-11"}, TODAY) is None)
check("nhieu ngay -> None", KT.day_so_far_from_args({"from": "2026-11-11", "to": "2026-11-12"}, TODAY) is None)
check("thieu from -> None", KT.day_so_far_from_args({"to": "2026-11-12"}, TODAY) is None)
check("thieu to -> None", KT.day_so_far_from_args({"from": "2026-11-12"}, TODAY) is None)
check("from hong -> None", KT.day_so_far_from_args({"from": "31/02/2026", "to": "2026-11-12"}, TODAY) is None)
check("co gio_tu -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12", "gio_tu": "08:00"}, TODAY) is None)
check("co gio_den -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12", "gio_den": "10:00"}, TODAY) is None)
check("co bat_dau -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12", "bat_dau": "dau_ca"}, TODAY) is None)
check("co time_window -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12", "time_window": tw("dau_ca", "bay_gio")}, TODAY) is None)
check("ngay hom qua + from/to hom nay -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12", "ngay": "2026-11-11"}, TODAY) is None)
check("args None -> None", KT.day_so_far_from_args(None, TODAY) is None)
check("args khong phai dict -> None", KT.day_so_far_from_args("2026-11-12", TODAY) is None)
check("hom_nay None -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12"}, None) is None)
check("hom_nay chuoi -> None", KT.day_so_far_from_args({"from": "2026-11-12", "to": "2026-11-12"}, "2026-11-12") is None)
_a = {"from": "2026-11-12", "to": "2026-11-12"}
_b = copy.deepcopy(_a)
KT.day_so_far_from_args(_a, TODAY)
check("day_so_far_from_args khong doi dau vao", _a == _b, _a)

# ---- (c) dem_serial chay() ----
TEXT_RERUN = "lam lai di"
DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
       "equipment_class_name": "Air Leak Tester", "line_id": 1, "state": "RUNNING"}]
CONG_DOAN = {"TMS-029-0001": {"process_id": 77, "so_may": 1}}
PROC_THEO_PK = {"FAC01-77": "AIRLEAK1"}
# Cua so [07:00, 10:30) VN = [00:00, 03:30) UTC ngay 2026-11-12.
DATA = [
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-12T00:00:00Z", "actualDate": "2026-11-12"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-12T01:30:00Z", "actualDate": "2026-11-12"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-12T03:29:59.999999Z", "actualDate": "2026-11-12"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-12T03:30:00Z", "actualDate": "2026-11-12"},
    {"factoryCode": "FAC01", "process": "AIRLEAK1", "serialQty": 1, "productionTime": "2026-11-11T01:30:00Z", "actualDate": "2026-11-11"},
]
LICH = {"doan": [{"bat_dau": datetime(2026, 11, 12, 7, 0, tzinfo=VN), "ten_ca": "Ca 1"},
                  {"bat_dau": datetime(2026, 11, 12, 15, 0, tzinfo=VN), "ten_ca": "Ca 2"}]}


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

    def run(self, text=TEXT_RERUN, fac="TMS", locale="vi", args=None, khung=None, token="tok-gia"):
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
                plan["khung"] = khung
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


# May mang theo khung doi_tuong (nhu luot chay lai that: cau thu lai khong neu
# ten may, ten may o khung ke thua); khung thoi_gian vang -> H-2 chi doc args.
KHUNG_MAY = {"doi_tuong": [{"nguyen_van": "may airleak test 1"}]}

# (c1) time_window dau_ca/bay_gio, cau thu lai, khong khung LLM -> dem duoc.
e = Env(DATA, find=None)
r = e.run(args={"time_window": tw("dau_ca", "bay_gio"), "from": "2026-11-12", "to": "2026-11-12"}, khung=KHUNG_MAY)
check("tw chay: khong hoi lai", "loi" not in r, r.get("chat_text"))
check("tw chay: gio_tu 07:00", r.get("rows") and r["rows"][0]["gio_tu"] == "07:00", r.get("rows"))
check("tw chay: gio_den 10:30", r.get("rows") and r["rows"][0]["gio_den"] == "10:30", r.get("rows"))
check("tw chay: so_serial 3", r.get("rows") and r["rows"][0]["so_serial"] == 3, r.get("rows"))
check("tw chay: 1 luot MES scan", len(e.calls) == 1 and e.calls[0][1] == SCAN_PATH, e.calls)

# (c2) time_window ISO 08:00-10:30 -> dung cua so ISO, khong hoi lai.
e = Env(DATA, find=None)
r = e.run(args={"time_window": tw("2026-11-12T08:00+07:00", "2026-11-12T10:30+07:00"), "from": "2026-11-12", "to": "2026-11-12"}, khung=KHUNG_MAY)
check("tw ISO chay: gio_tu 08:00", r.get("rows") and r["rows"][0]["gio_tu"] == "08:00", r.get("rows"))
check("tw ISO chay: gio_den 10:30", r.get("rows") and r["rows"][0]["gio_den"] == "10:30", r.get("rows"))
check("tw ISO chay: so_serial 2", r.get("rows") and r["rows"][0]["so_serial"] == 2, r.get("rows"))

# (c3) from/to hom nay, khong khung LLM, cau thu lai (luot Rerun) -> dem tu dau ca.
e = Env(DATA, find=None)
r = e.run(args={"from": "2026-11-12", "to": "2026-11-12"}, khung=KHUNG_MAY)
check("args hom nay chay: khong hoi lai", "loi" not in r, r.get("chat_text"))
check("args hom nay chay: gio_tu 07:00", r.get("rows") and r["rows"][0]["gio_tu"] == "07:00", r.get("rows"))
check("args hom nay chay: gio_den 10:30", r.get("rows") and r["rows"][0]["gio_den"] == "10:30", r.get("rows"))
check("args hom nay chay: so_serial 3", r.get("rows") and r["rows"][0]["so_serial"] == 3, r.get("rows"))

# (c4) from/to hom qua, khong khung LLM -> hoi lai, 0 luot MES (khong doi duong cu).
e = Env(DATA, find=None)
r = e.run(args={"from": "2026-11-11", "to": "2026-11-11"}, khung=KHUNG_MAY)
check("args hom qua: HoiLai, 0 MES", isinstance(r.get("loi"), D.HoiLai) and not e.calls, r.get("chat_text"))

print("DAT %d/%d ca" % (total - fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
