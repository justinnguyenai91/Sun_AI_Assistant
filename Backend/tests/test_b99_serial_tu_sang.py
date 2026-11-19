# -*- coding: utf-8 -*-
"""B99 (chu SP chot 21:58 21/10) — dem serial "tu sang toi gio": "tu sang" = gio bat dau ca DAU TIEN hom nay theo lich
lam viec MES cua nha may (/work-calendar/search -> oee_service.lich_hom_nay -> lich_ca.doan_tu_api); khong co lich ->
06:00; moc cuoi = bay gio.

Kiem:
  A. lich gia co ca 1 08:00 -> khung 08:00 -> bay gio, so dung bien, cau noi ro khung + nguon lich MES.
  B. nhieu ca / nhieu line -> lay ca SOM NHAT hom nay (khong lay ca muon, khong lay ca ngay khac).
  C. khong co lich -> 06:00 "mac dinh, khong co lich MES hom nay"; lich loi -> 06:00 ghi "khong lay duoc".
  D. bay gio truoc dau ca (05:30) -> noi ro chua vao ca, KHONG goi quet MES, KHONG co so dem.
  E. hop dong args khung tang 1 (bat_dau="dau_ca" | datetime, ket_thuc="bay_gio" | datetime | trong) voi cau vi / en /
     ko -> cau tra loi neu khung dung ngon ngu; khung hong / nhieu ngay / dao -> hoi lai 0 luot MES; gio so cu giu
     nguyen (khong goi lich); KHONG args -> hoi khung nhu cu (dich vu khong nhan dien cum, khong regex); cau khong phai
     dem serial khong bi anh huong.
  F. dot bien trong mkdtemp (ban sao Backend): bo fallback 06:00 / lay ca muon nhat / 00:00 -> ca ba phai HONG.

0 Groq / 0 MES / 0 DB: _fetch_all, danh muc may, cong doan, gio hien tai deu bi thay bang du lieu gia.
Chay: python tests/test_b99_serial_tu_sang.py (tu Backend). Bien B99_BACKEND=<duong dan> -> kiem ban sao (dot bien).
"""
import asyncio
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_GOC = os.path.abspath(os.path.join(HERE, ".."))
BACKEND = os.environ.get("B99_BACKEND") or BACKEND_GOC
LA_BAN_SAO = bool(os.environ.get("B99_BACKEND"))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the, tool_selector  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)
BAY_GIO = datetime(2026, 10, 21, 21, 37, 20, tzinfo=VN)
LICH_PATH = "/work-calendar/search"
DM = [{"equipment_code": "TMS-050-0001", "equipment_name": "EOLE 1", "equipment_class_name": "EOL Tester",
       "line_id": 1, "state": "RUNNING"},
      {"equipment_code": "TMS-051-0001", "equipment_name": "EOLE 2", "equipment_class_name": "EOL Tester",
       "line_id": 1, "state": "RUNNING"}]
CONG_DOAN = {"TMS-050-0001": {"process_id": 90, "so_may": 1}, "TMS-051-0001": {"process_id": 91, "so_may": 1}}
PROC_THEO_PK = {"FAC01-90": "EOLE1", "FAC01-91": "EOLE2"}


def _utc(ngay, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def seg(line, ca_ma, ca_ten, tu, den, ngay=HOM_NAY, work_date=None, final="Y"):
    """Mot doan lich API gia (gio VN -> UTC nhu MES). den < tu -> sang ngay hom sau."""
    a = _utc(ngay, tu)
    b = _utc(ngay, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": (work_date or ngay).isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": final, "line": {"code": line}},
            "shift": {"code": ca_ma, "name": ca_ten},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


LICH_8H = [seg("CA01", "D001001", "SHIFT 1", "08:00", "17:00"), seg("CA01", "D001002", "SHIFT 2", "20:00", "05:00")]
LICH_NHIEU = [seg("CA01", "D001001", "SHIFT 1", "08:00", "17:00"),
              seg("CA02", "D001001", "SHIFT 1", "07:30", "16:30"),
              seg("CA01", "D001002", "SHIFT 2", "20:00", "05:00"),
              seg("CA03", "D001001", "SHIFT 1", "06:40", "15:00", ngay=HOM_NAY - timedelta(days=1))]  # ngay khac


def row(vn_hhmm, qty=1, serial=None, proc="EOLE1", ngay=HOM_NAY, giay=0):
    t = _utc(ngay, vn_hhmm) + timedelta(seconds=giay)
    r = {"factoryCode": "FAC01", "process": proc, "serialQty": qty, "productionTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
         "actualDate": ngay.isoformat()}
    if serial is not None:
        r["serialNo"] = serial
    return r


# 06:00..21:37: 05:59 ngoai; 06:00, 07:00, 07:45 trong khung mac dinh; 08:00, 12:00, 21:36 trong ca 1; 21:37 ngoai
DATA = [row("05:59"), row("06:00"), row("07:00"), row("07:45"), row("08:00"), row("12:00"), row("21:36", giay=59),
        row("21:37", giay=10), row("12:00", proc="EOLE2")]


DC = {"bat_dau": "dau_ca"}  # ky hieu khung tang 1: dau ca dau tien hom nay -> bay gio


class Env:
    def __init__(self, lich=LICH_8H, data=DATA, now=BAY_GIO, lich_loi=None):
        self.lich, self.data, self.now, self.lich_loi = lich, data, now, lich_loi
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((path, dict(params)))
        if path == LICH_PATH:
            if self.lich_loi:
                raise self.lich_loi
            out = _Rows(s for s in self.lich if params["from"] <= s["workDate"] <= params["to"])
            out.truncated = 0
            return out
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

    def paths(self):
        return [c[0] for c in self.calls]

    def run(self, text, locale="vi", args=None, fac="TMS", khung=None):
        args = dict(DC) if args is None else args
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        goc = sv[4]
        gio_vn.bay_gio = lambda now=None: self.now if now is None else goc(now)
        # cache _fetch_all that bi thay nen khong can xoa; cache cua svc._cache khong dung toi
        try:
            # E300 (E312): the ticket frame carries the machine the question
            # names; the service never reads it from the text.
            plan = {"filters": {"factoryCode": fac}, "args": args, "text": text, "locale": locale,
                    "auth": {"mes_token": "tok-gia"},
                    "khung": khung if khung is not None else {"doi_tuong": [{"nguyen_van": "máy EOLE 1", "loai": "may"}]} }
            # BAI 54 v3: Env.run goi thang dem_serial_service.chay(plan) (ngoai /analyze) -> khai dich vu, token
            # trong plan van thang. Cay cu chua co dich_vu -> khong khai.
            try:
                from app.adapters import auth_plan as _ap
            except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
                _ap = None
            _dv = getattr(_ap, "dich_vu", None)
            try:
                with _dv("kiem_thu: test_b99_serial_tu_sang Env.run: goi thang dem_serial") if _dv else contextlib.nullcontext():
                    return asyncio.run(D.chay(plan))
            except D._CauCoDinh as e:
                return {"loi": e, "chat_text": e.text(locale), "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio) = sv


def so(r):
    return r["rows"][0]["so_serial"] if r.get("rows") else None


CAU = "Đếm số serial đi qua máy EOLE 1 từ sáng tới giờ đi"

# ---------------------------------------------------------------- A. lich co ca 1 08:00
e = Env(LICH_8H)
r = e.run(CAU)
check("A khong hoi lai", "loi" not in r, r.get("chat_text"))
check("A khung 08:00 -> 21:37", r["rows"] and r["rows"][0]["gio_tu"] == "08:00" and r["rows"][0]["gio_den"] == "21:37",
      r["rows"])
check("A so = 3 (08:00, 12:00, 21:36:59; 07:45 / 21:37:10 / may khac ngoai)", so(r) == 3, r["rows"])
check("A goi lich MES truoc, roi quet", e.paths() == [LICH_PATH, SCAN_PATH], e.paths())
check("A lich hoi dung ngay hom nay", e.calls[0][1].get("from") == e.calls[0][1].get("to") == "2026-10-21", e.calls[0][1])
check("A cau noi ro khung + nguon lich MES",
      "từ 08:00 (đầu ca đầu tiên hôm nay — SHIFT 1 theo lịch MES) đến 21:37" in r["chat_text"], r["chat_text"])
check("A khong noi mac dinh", "mặc định" not in r["chat_text"], r["chat_text"])
check("A so trong cau == so dem", "**3** serial" in r["chat_text"], r["chat_text"])
check("A cau KHONG con doi khung 19h04", "19h04" not in r["chat_text"], r["chat_text"])

# ---------------------------------------------------------------- B. nhieu ca -> som nhat hom nay
e = Env(LICH_NHIEU)
r = e.run(CAU)
check("B lay ca som nhat hom nay 07:30 (khong 08:00, khong 20:00, khong ca ngay khac 06:40)",
      r["rows"] and r["rows"][0]["gio_tu"] == "07:30", r.get("rows") or r.get("chat_text"))
check("B so = 4 (07:45 them vao)", so(r) == 4, r["rows"])
check("B cau co 07:30 + lich MES", "từ 07:30 (đầu ca đầu tiên hôm nay" in r["chat_text"], r["chat_text"])
m = D.moc_tu_sang({"doan": [{"bat_dau": _utc(HOM_NAY, "14:00"), "ten_ca": "S2"},
                            {"bat_dau": _utc(HOM_NAY, "09:15"), "ten_ca": "S1"},
                            {"bat_dau": _utc(HOM_NAY, "22:00"), "ten_ca": "S3"}]}, HOM_NAY, BAY_GIO)
check("B ham thuan: thu tu dau vao khong anh huong, lay 09:15", m["gio_tu"] == "09:15" and m["ten_ca"] == "S1", m)

# ---------------------------------------------------------------- C. khong lich -> 06:00
e = Env([])
r = e.run(CAU)
check("C khong lich -> 06:00", r["rows"] and r["rows"][0]["gio_tu"] == "06:00", r.get("rows") or r.get("chat_text"))
check("C so = 6 (06:00..21:36:59)", so(r) == 6, r["rows"])
check("C cau noi mac dinh, khong co lich", "từ 06:00 (mặc định, không có lịch MES hôm nay) đến 21:37" in r["chat_text"],
      r["chat_text"])
e = Env([seg("CA09", "D001001", "SHIFT 1", "08:00", "17:00", final="N")])
r = e.run(CAU)
check("C lich chi co process khong cuoi -> coi nhu khong lich (06:00)", r["rows"] and r["rows"][0]["gio_tu"] == "06:00",
      r.get("rows"))
e = Env(LICH_8H, lich_loi=RuntimeError("mes 503"))
r = e.run(CAU)
check("C lich MES loi -> 06:00, ghi khong lay duoc lich",
      r["rows"] and r["rows"][0]["gio_tu"] == "06:00" and "không lấy được lịch MES" in r["chat_text"], r["chat_text"])
check("C ham thuan None -> 06:00", D.moc_tu_sang(None, HOM_NAY, BAY_GIO)["gio_tu"] == "06:00")
check("C ham thuan {'doan': []} -> 06:00 mac_dinh",
      D.moc_tu_sang({"doan": []}, HOM_NAY, BAY_GIO) == {"gio_tu": "06:00", "gio_den": "21:37", "nguon": "mac_dinh",
                                                         "ten_ca": "", "chua_vao_ca": False, "ngay": HOM_NAY,
                                                         "rang_sang": False})

# ---------------------------------------------------------------- D. truoc dau ca
SANG_SOM = datetime(2026, 10, 21, 5, 30, tzinfo=VN)
e = Env(LICH_8H, now=SANG_SOM)
r = e.run(CAU)
check("D 05:30, ca 08:00 -> chua vao ca", isinstance(r.get("loi"), D.KhongThay) and r["loi"].ly_do == "chua_vao_ca",
      r.get("chat_text"))
check("D cau noi ro chua vao ca + 08:00 + 05:30",
      "chưa vào ca" in r["chat_text"] and "08:00" in r["chat_text"] and "05:30" in r["chat_text"], r["chat_text"])
check("D khong goi quet MES (khong bia so)", SCAN_PATH not in e.paths() and not r["rows"], e.paths())
e = Env([], now=SANG_SOM)
r = e.run(CAU, locale="en")
check("D 05:30, khong lich (06:00) -> chua vao ca, EN",
      isinstance(r.get("loi"), D.KhongThay) and "has not started" in r["chat_text"] and "06:00" in r["chat_text"],
      r["chat_text"])
e = Env(LICH_8H, now=datetime(2026, 10, 21, 8, 0, 30, tzinfo=VN))
r = e.run(CAU, locale="ko")
check("D dung 08:00 -> chua co khung, KO", isinstance(r.get("loi"), D.KhongThay) and "교대" in r["chat_text"],
      r["chat_text"])

# ---------------------------------------------------------------- E. hop dong args (khung tang 1 giai san), 3 ngon ngu
# Nhan dien cum "tu sang toi gio" / "since this morning" / "오늘 아침부터" la viec cua khung tang 1 (S2), KHONG regex o day:
# o day chi kiem dich vu nhan dung args da giai.
CAU_LC = {"vi": ["Đếm số serial đi qua máy EOLE 1 từ sáng tới giờ đi", "đếm số serial máy EOLE 1 từ sáng tới giơ",
                 "dem so serial may EOLE 1 tu sang toi gio", "máy EOLE 1 từ đầu ca tới giờ có bao nhiêu serial"],
          "en": ["how many serials on machine EOLE 1 since this morning"],
          "ko": ["설비 EOLE 1 오늘 아침부터 지금까지 시리얼 몇 개"]}
MONG = {"vi": "từ 08:00 (đầu ca đầu tiên hôm nay — SHIFT 1 theo lịch MES) đến 21:37",
        "en": "from 08:00 (start of today's first shift — SHIFT 1 per the MES work calendar) to 21:37",
        "ko": "08:00(MES 근무 달력 기준 오늘 첫 교대 — SHIFT 1 시작)부터 21:37까지"}
MONG_CA_DANG_CHAY = "từ 20:00 (đầu ca đầu tiên hôm nay — SHIFT 2 theo lịch MES) đến 21:37"
for lc, ds in CAU_LC.items():
    for c in ds:
        for a in ({"bat_dau": "dau_ca"}, {"bat_dau": "DAU_CA", "ket_thuc": "bay_gio"}, {"bat_dau": "dau_ca", "ket_thuc": ""}):
            e = Env(LICH_8H)
            r = e.run(c, locale=lc, args=a)
            # GS E171 (kho-du-lieu-MES.md H-2): a dau_ca ticket means the
            # first shift of today, not the running night shift; the
            # running shift is reached only via a current_shift ticket.
            check("E dau_ca 08:00-21:37 [%s] %s %s" % (lc, a, c),
                  r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == ("08:00", "21:37") and so(r) == 3,
                  r.get("rows") or r.get("chat_text"))
            check("E cau neu khung dung ngon ngu [%s] %s" % (lc, c), MONG[lc] in r["chat_text"], r["chat_text"])
# GS E171: the same sentence at 21:37 reaches the running night shift
# (20:00-21:37) only via a current_shift ticket, resolved by
# dem_serial_service.current_shift_start.
r = Env(LICH_8H).run(CAU_LC["vi"][3], args={"bat_dau": "current_shift"})
check("E current_shift 20:00-21:37, so = 1, cau neu khung",
      r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == ("20:00", "21:37") and so(r) == 1
      and MONG_CA_DANG_CHAY in r["chat_text"], r.get("rows") or r.get("chat_text"))
# GS E201: a segment with no line code is the factory-level calendar, so
# its 07:00 SHIFT 1 is the first shift of today. The production-day
# "doan" drops line-less segments, so this case also keeps the F mutation
# dung_doan_ngay_sx live: under it the frame falls back to 06:00, so = 6.
FAC = [{"workDate": HOM_NAY.isoformat(), "state": "RUNNING",
        "process": {"code": "P-", "finalYn": "Y"},
        "shift": {"code": "D001001", "name": "SHIFT 1"},
        "startDateTime": "2026-10-21T00:00:00.000Z", "endDateTime": "2026-10-21T10:00:00.000Z",
        "startTime": "00:00:00", "endTime": "10:00:00", "workTime": 600}]
r = Env(FAC).run(CAU)
check("E dau_ca factory calendar 07:00-21:37, so = 5, cau neu khung",
      r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == ("07:00", "21:37") and so(r) == 5
      and "từ 07:00 (đầu ca đầu tiên hôm nay — SHIFT 1 theo lịch MES) đến 21:37" in r["chat_text"],
      r.get("rows") or r.get("chat_text"))
r = Env([]).run(CAU_LC["en"][0], locale="en")
check("E EN mac dinh", "from 06:00 (default; no MES work calendar for today) to 21:37" in r["chat_text"], r["chat_text"])
r = Env([]).run(CAU_LC["ko"][0], locale="ko")
check("E KO mac dinh", "06:00(기본값, 오늘 MES 근무 달력 없음)부터 21:37까지" in r["chat_text"], r["chat_text"])

# dau_ca + ket_thuc datetime cu the
e = Env(LICH_8H)
r = e.run(CAU, args={"bat_dau": "dau_ca", "ket_thuc": "2026-10-21T12:00"})
check("E dau_ca -> 12:00: khung 08:00-12:00, so = 1", r.get("rows") and r["rows"][0]["gio_den"] == "12:00" and so(r) == 1,
      r.get("rows") or r.get("chat_text"))
check("E dau_ca -> 12:00: cau noi den 12:00", "đến 12:00." in r["chat_text"], r["chat_text"])
r = Env(LICH_8H).run(CAU, args={"bat_dau": "dau_ca", "ket_thuc": "2026-10-21T07:00"})
check("E dau_ca -> 07:00 (truoc dau ca) -> khung_dao", isinstance(r.get("loi"), D.HoiLai) and r["loi"].ly_do == "khung_dao",
      r.get("chat_text"))

# khung datetime giai san: khong goi lich, so dung
for a, tu, den, n in (({"bat_dau": "2026-10-21T19:04", "ket_thuc": "2026-10-21T20:04"}, "19:04", "20:04", 0),
                      ({"bat_dau": "2026-10-21T06:00:00+07:00", "ket_thuc": "2026-10-21T08:00:00+07:00"}, "06:00", "08:00", 3),
                      ({"bat_dau": "2026-10-20T23:00:00Z", "ket_thuc": "2026-10-21T05:00:00Z"}, "06:00", "12:00", 4),
                      ({"bat_dau": "2026-10-21T07:00"}, "07:00", "21:37", 5),
                      ({"bat_dau": datetime(2026, 10, 21, 7, 0, tzinfo=VN), "ket_thuc": "bay_gio"}, "07:00", "21:37", 5)):
    e = Env(LICH_NHIEU)
    r = e.run(CAU, args=a)
    check("E khung giai san %s" % (a,), r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == (tu, den)
          and so(r) == n, r.get("rows") or r.get("chat_text"))
    check("E khung giai san khong goi lich %s" % (a,), LICH_PATH not in e.paths(), e.paths())
    check("E khung giai san khong co dong 'Khung đã dùng' %s" % (a,), "Khung đã dùng" not in r["chat_text"], r["chat_text"])
# khung hong -> hoi lai, 0 luot MES
for a, ly in (({"bat_dau": "sang"}, "khung_hong"), ({"bat_dau": "2026-10-21T25:00"}, "khung_hong"),
              ({"bat_dau": "dau_ca", "ket_thuc": "chieu"}, "khung_hong"),
              ({"bat_dau": "2026-10-20T08:00", "ket_thuc": "2026-10-21T09:00"}, "khung_nhieu_ngay"),
              ({"bat_dau": "2026-10-20T08:00"}, "khung_nhieu_ngay"),
              ({"bat_dau": "2026-10-21T10:00", "ket_thuc": "2026-10-21T09:00"}, "khung_dao")):
    e = Env(LICH_8H)
    r = e.run(CAU, args=a)
    check("E khung hong %s -> %s" % (a, ly), isinstance(r.get("loi"), D.HoiLai) and r["loi"].ly_do == ly and not e.calls,
          (r.get("chat_text"), e.paths()))

# gio so cu: y nhu truoc, khong goi lich
def _khung_gio_so(cau, span, gio_tu, gio_den):
    """Validated ticket frame for a question that states its own hours.

    Dot-10 E312 (GS E312; KHOAN-BO-DOC-GIO-CAU-THO-KHOANH-V1, 17/11): the
    service no longer reads hours from the raw question text
    (dem_serial_service.py doc_khung_gio:153-169, chay:1274-1277); the
    window arrives only through the ticket frame. These three cases
    therefore carry the frame the real LLM ticket would carry: the ticket
    is built here and run through the real ticket_adapter.to_legacy_obj
    + hieu_cau.kiem_khung path, which fails loudly if the frame is
    dropped. The machine phrase is the one Env.run always used; only the
    window comes from the validated frame. Expectations (count, no
    calendar call) are unchanged.
    """
    from app.planner import hieu_cau as _hc
    from app.planner import ticket_adapter as _ta
    ticket = {"loai_cau": "du_lieu", "cong_cu": "dem_serial",
              "doi_tuong": [{"nguyen_van": "máy EOLE 1", "loai": "may"}],
              "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": span, "vi_tri": "nay",
                            "bat_dau": "gio", "gio_bat_dau_nguyen_van": gio_tu,
                            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": gio_den}}
    cleaned = _hc.kiem_khung(_ta.to_legacy_obj(ticket), cau)
    assert isinstance(cleaned, dict) and isinstance(cleaned.get("thoi_gian"), dict), \
        "ticket frame dropped for %r" % cau
    return {"doi_tuong": [{"nguyen_van": "máy EOLE 1", "loai": "may"}],
            "thoi_gian": cleaned["thoi_gian"]}


for c, tu, den, span, g1, g2 in (("đếm số serial máy EOLE 1 từ 19h04 đến 20h04", "19:04", "20:04", "từ 19h04 đến 20h04", "19h04", "20h04"),
                   ("máy EOLE 1 sáng nay từ 8h đến 9h có bao nhiêu serial", "08:00", "09:00", "từ 8h đến 9h", "8h", "9h"),
                   ("how many serials on machine EOLE 1 from 07:00 to 08:30", "07:00", "08:30", "from 07:00 to 08:30", "07:00", "08:30")):
    e = Env(LICH_NHIEU)
    r = e.run(c, args={}, khung=_khung_gio_so(c, span, g1, g2))
    check("E gio so giu cach cu: %s" % c, r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == (tu, den),
          r.get("rows") or r.get("chat_text"))
    check("E gio so khong goi lich: %s" % c, LICH_PATH not in e.paths(), e.paths())
e = Env(LICH_8H)
r = e.run(CAU, args={"gio_tu": "10:00", "gio_den": "11:00", "bat_dau": "dau_ca"})
check("E args gio_tu/gio_den uu tien hon bat_dau", r.get("rows") and r["rows"][0]["gio_tu"] == "10:00"
      and LICH_PATH not in e.paths(), r.get("rows"))
# khong args + "tu sang toi gio" -> cach cu (hoi khung): dich vu KHONG tu nhan dien cum (viec cua tang 1)
e = Env(LICH_8H)
r = e.run(CAU, args={})
check("E khong args -> hoi khung nhu cu, 0 luot MES", isinstance(r.get("loi"), D.HoiLai) and r["loi"].ly_do == "thieu_khung"
      and not e.calls, r.get("chat_text"))
check("E co_khung_giai_san", D.co_khung_giai_san({"bat_dau": "dau_ca"}) and not D.co_khung_giai_san({})
      and not D.co_khung_giai_san({"bat_dau": "dau_ca", "gio_tu": "10:00"}) and not D.co_khung_giai_san(None))

# HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller

# ---------------------------------------------------------------- G. ngay LICH (khong cua so ngay SX 06:00) — tai hien
from app.ai import lich_ca  # noqa: E402

# G1 ca 1 bat dau 05:00 VN (truoc 06:00): E736 (B) doan_tu_api giu doan 05:00 theo workDate -> dau_ca_ngay_lich van giu
L05 = [seg("CA01", "D001001", "SHIFT 1", "05:00", "13:00"), seg("CA01", "D001002", "SHIFT 2", "13:00", "21:00"),
       seg("CA01", "D001003", "SHIFT 3", "21:00", "05:00")]
l05 = lich_ca.doan_tu_api(L05, HOM_NAY)
check("G1 doan_tu_api E736 (B): 'doan' CO SHIFT 1 05:00 (gio that, tu -60)",
      [x["ten_ca"] for x in l05["doan"]] == ["SHIFT 1", "SHIFT 2", "SHIFT 3"]
      and (l05["doan"][0]["tu"], l05["doan"][0]["den"]) == (-60.0, 420.0)
      and l05["doan"][0]["bat_dau"].astimezone(VN) == datetime(2026, 10, 21, 5, 0, tzinfo=VN),
      [(x["ten_ca"], x["tu"], x["den"]) for x in l05["doan"]])
check("G1 dau_ca_ngay_lich co SHIFT 1 05:00",
      sorted((x["ten_ca"], x["bat_dau"].astimezone(VN).strftime("%H:%M")) for x in l05["dau_ca_ngay_lich"])
      == [("SHIFT 1", "05:00"), ("SHIFT 2", "13:00"), ("SHIFT 3", "21:00")], l05["dau_ca_ngay_lich"])
m = D.moc_tu_sang(l05, HOM_NAY, datetime(2026, 10, 21, 10, 0, tzinfo=VN))
check("G1 moc_tu_sang -> 05:00 SHIFT 1, khong 'chua vao ca'", (m["gio_tu"], m["ten_ca"], m["chua_vao_ca"])
      == ("05:00", "SHIFT 1", False), m)
e = Env(L05, now=datetime(2026, 10, 21, 5, 30, tzinfo=VN))
r = e.run(CAU)
check("G1 05:30 (da vao ca 05:00) -> khung 05:00-05:30, so = 0 (05:59 chua toi)",
      r.get("rows") and (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) == ("05:00", "05:30"), r.get("chat_text"))
check("G1 05:30 cau ghi ro ngay lich", "Hôm nay tính theo ngày lịch 21/10/2026" in r["chat_text"], r["chat_text"])
r = Env(LICH_8H, now=datetime(2026, 10, 21, 2, 0, tzinfo=VN)).run(CAU, locale="en")
check("G1 02:00, ca 08:00 -> chua vao ca + ghi ngay lich (EN)", isinstance(r.get("loi"), D.KhongThay)
      and "calendar day 21/10/2026" in r["chat_text"], r["chat_text"])
r = Env(LICH_8H).run(CAU)
check("G1 21:37 khong ghi ngay lich (chi 00:00-05:59)", "ngày lịch" not in r["chat_text"], r["chat_text"])

# G2 loi du lieu that (snapshot TMS 09/2026, workDate 09-09 SHIFT 2): doan SAU 00:00 cua ca dem co ngay lui mot ngay
# -> startDateTime doc thang = 02:30 VN HOM NAY, som hon ca 1 06:00. Phai bo (doan noi tiep), giu 06:00.
def seg_tho(line, ca_ma, ten, a_utc, b_utc, wd=HOM_NAY):
    return {"workDate": wd.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": ca_ma, "name": ten}, "startDateTime": a_utc, "endDateTime": b_utc,
            "startTime": a_utc[11:19], "endTime": b_utc[11:19], "workTime": 0}


DEM_LOI = [seg_tho("CA01", "D001001", "SHIFT 1", "2026-10-20T23:00:00Z", "2026-10-21T03:30:00Z"),
           seg_tho("CA01", "D001001", "SHIFT 1", "2026-10-21T03:30:00Z", "2026-10-21T11:00:00Z"),
           seg_tho("CA01", "D001002", "SHIFT 2", "2026-10-21T11:00:00Z", "2026-10-21T15:30:00Z"),
           seg_tho("CA01", "D001002", "SHIFT 2", "2026-10-21T15:30:00Z", "2026-10-20T19:30:00Z"),   # ngay lui
           seg_tho("CA01", "D001002", "SHIFT 2", "2026-10-20T19:30:00Z", "2026-10-20T23:00:00Z")]   # = 02:30 VN 21/10
ld = lich_ca.dau_ca_ngay_lich(DEM_LOI, HOM_NAY)
check("G2 chi giu doan MO DAU ca: SHIFT 1 06:00, SHIFT 2 18:00",
      sorted((x["ten_ca"], x["bat_dau"].astimezone(VN).strftime("%H:%M")) for x in ld["ca"])
      == [("SHIFT 1", "06:00"), ("SHIFT 2", "18:00")], (ld["ca"], ld["ghi_chu"]))
e = Env(DEM_LOI)
r = e.run(CAU)
check("G2 dich vu -> 06:00 (khong 02:30)", r.get("rows") and r["rows"][0]["gio_tu"] == "06:00"
      and "đầu ca đầu tiên hôm nay — SHIFT 1" in r["chat_text"], r.get("chat_text"))
VONG = [seg_tho("CA01", "D001001", "SHIFT 1", "2026-10-20T23:00:00Z", "2026-10-21T11:00:00Z"),
        seg_tho("CA01", "D001001", "SHIFT 1", "2026-10-21T11:00:00Z", "2026-10-21T23:00:00Z")]
ld = lich_ca.dau_ca_ngay_lich(VONG, HOM_NAY)
check("G2 ca khong co doan mo dau (vong 24 h) -> bo, ghi chu, khong doan", not ld["ca"] and any("mở đầu" in g for g in ld["ghi_chu"]),
      ld)


# ---------------------------------------------------------------- F. dot bien trong mkdtemp
F = "app/adapters/dem_serial_service.py"
DOT_BIEN = [
    ("bo_fallback_0600", [("    else:\n        gio_tu, nguon, ten = GIO_SANG_MAC_DINH,",
                           "    else:\n        raise _hoi_khung()\n        gio_tu, nguon, ten = GIO_SANG_MAC_DINH,")]),
    ("ca_muon_nhat", [("v, ten = min(ung, key=lambda z: z[0])", "v, ten = max(ung, key=lambda z: z[0])")]),
    ("bo_loc_doan_noi_tiep", [("x[1] not in ket}", "True}")], "app/ai/lich_ca.py"),
    ("dung_doan_ngay_sx", [('    if isinstance(lich, dict) and isinstance(lich.get("dau_ca_ngay_lich"), list):',
                            '    if False:')]),
    ("moc_0000", [('GIO_SANG_MAC_DINH = "06:00"', 'GIO_SANG_MAC_DINH = "00:00"'),
                  ('gio_tu, nguon = v.strftime("%H:%M"), "lich"', 'gio_tu, nguon = "00:00", "lich"')]),
]


def phan_f():
    tmp = tempfile.mkdtemp(prefix="b99_dotbien_")
    try:
        for ten, sua, *tep in DOT_BIEN:
            d = os.path.join(tmp, ten)
            shutil.copytree(BACKEND_GOC, d, ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc", "docs",
                                                                          ".env*", "groq_keys.txt"))
            p = os.path.join(d, tep[0] if tep else F)
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
            ok = True
            for cu, moi in sua:
                if src.count(cu) != 1:
                    check("F %s: cho sua xuat hien dung 1 lan" % ten, False, src.count(cu))
                    ok = False
                    break
                src = src.replace(cu, moi)
            if not ok:
                continue
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(src)
            env = dict(os.environ, B99_BACKEND=d)
            kq = subprocess.run([sys.executable, os.path.abspath(__file__)], capture_output=True, text=True,
                                timeout=300, env=env, cwd=d)
            dong = (kq.stdout.strip().splitlines() or [""])[-1]
            hong = kq.returncode != 0 and not dong.startswith("DAT")
            check("F dot bien %s phai HONG" % ten, hong, dong)
            print("%s F dot bien %s -> %s" % ("ok  " if hong else "SAI ", ten, dong))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if not LA_BAN_SAO:
    phan_f()

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
