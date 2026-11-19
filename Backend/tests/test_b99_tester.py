# -*- coding: utf-8 -*-
"""B99 tester doc lap (S1T) — dem serial "tu sang toi gio" qua khung giai san (args.bat_dau / ket_thuc).

Chu SP chot: "tu sang" = gio bat dau ca DAU TIEN hom nay theo lich lam viec MES; khong lich -> 06:00; moc cuoi = bay
gio; cau tra loi noi ro khung da dung. Pham vi S1: ham thuan moc_tu_sang + dich vu nhan khung giai san + cau neu khung
(KHONG nhan dien cum tu).

Nhom kiem (doc lap voi test_b99_serial_tu_sang.py):
  T1 lich nhieu ca / nhieu line, ca som nhat KHONG o dau danh sach (ham thuan + dau-cuoi qua lich_ca.doan_tu_api).
  T2 lich co workDate khac ngay (MES gia KHONG loc from/to -> doan_tu_api phai loc).
  T3 lich rong -> 06:00, nguon mac dinh; T4 lich loi (MES 503, MesAuthError, lich_hom_nay tu nem, lich rac).
  T5 bay gio truoc dau ca -> "chua vao ca", KHONG quet MES, khong so; T6 dau ca == bay gio.
  T7 ISO co / khong mui gio, Z, +07:00, +0700, datetime; T8 khac ngay / nguoc chieu / hong -> hoi lai, khong goi MES.
  T9 gio_tu / gio_den cu uu tien; T10 cau khung vi / en / ko; T11 so dem lay nguyen tu MES gia.
  T12 ca 1 bat dau 05:00 VN (truoc moc ngay SX 06:00): hanh vi THUC TE ghi ra, ky vong = 05:00 (ca dau tien).
  T13 dot bien trong mkdtemp phai bi bat (so loi ban dot bien > so loi ban goc).

0 Groq / 0 MES / 0 DB. Chay tu Backend: python tests/test_b99_tester.py. B99T_BACKEND=<duong dan> -> kiem ban sao.
"""
import asyncio
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_GOC = os.path.abspath(os.path.join(HERE, ".."))
BACKEND = os.environ.get("B99T_BACKEND") or BACKEND_GOC
LA_BAN_SAO = bool(os.environ.get("B99T_BACKEND"))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
UTC = timezone.utc
N = date(2026, 10, 21)
HQ = N - timedelta(days=1)
MAI = N + timedelta(days=1)
NOW = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
LICH = "/work-calendar/search"
DM = [{"equipment_code": "TMS-050-0001", "equipment_name": "EOLE 1", "equipment_class_name": "EOL Tester",
       "line_id": 1, "state": "RUNNING"}]
CONG_DOAN = {"TMS-050-0001": {"process_id": 90, "so_may": 1}}
CAU = "Đếm số serial đi qua máy EOLE 1 từ sáng tới giờ đi"


def vn(n, hhmm, s=0):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(n.year, n.month, n.day, h, m, s, tzinfo=VN)


def seg(line, ca, tu, den, n=N, wd=None, final="Y", state="RUNNING"):
    """Doan lich MES gia: gio VN -> UTC nhu MES (startDateTime ...Z, startTime UTC)."""
    a, b = vn(n, tu).astimezone(UTC), vn(n, den).astimezone(UTC)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": (wd or n).isoformat(), "state": state,
            "process": {"code": "P-" + line, "finalYn": final, "line": {"code": line}},
            "shift": {"code": "D00" + ca[-1], "name": ca},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def row(hhmm, qty=1, serial=None, n=N, s=0, actual=None):
    t = vn(n, hhmm, s).astimezone(UTC)
    r = {"factoryCode": "FAC01", "process": "EOLE1", "serialQty": qty, "productionTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
         "actualDate": (actual or n).isoformat()}
    if serial is not None:
        r["serialNo"] = serial
    return r


# Du lieu quet: dem duoc theo khung de doi chieu tay
DATA = [row("04:30", serial="A0", actual=HQ), row("05:10", serial="A1", actual=HQ), row("05:59", serial="A2", actual=HQ),
        row("06:00", serial="B1"), row("06:59", serial="B2"), row("07:05", serial="B3"), row("09:00", serial="B4"),
        row("09:00", serial="B4", s=30),  # quet lap cung nhan -> DISTINCT 1
        row("10:00", qty=7), row("13:30", serial="B5"), row("15:20", serial="B6", s=39), row("15:20", serial="B7", s=41)]


class Env:
    def __init__(self, lich=(), data=DATA, now=NOW, lich_loi=None, loc_ngay=True, lich_nem=False):
        self.lich, self.data, self.now, self.lich_loi = list(lich), data, now, lich_loi
        self.loc_ngay, self.lich_nem = loc_ngay, lich_nem
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((path, dict(params)))
        if path == LICH:
            if self.lich_loi:
                raise self.lich_loi
            src = self.lich if not self.loc_ngay else [
                s for s in self.lich if params["from"] <= s["workDate"] <= params["to"]]
            out = _Rows(src)
            out.truncated = 0
            return out
        out = _Rows(r for r in self.data if params["from"] <= r["actualDate"] <= params["to"])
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

    def run(self, args, locale="vi", text=CAU):
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
              svc.lich_hom_nay)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        goc = sv[4]
        gio_vn.bay_gio = lambda now=None: self.now if now is None else goc(now)
        if self.lich_nem:
            async def _nem(*a, **k):
                self.calls.append((LICH, {}))
                raise RuntimeError("lich_hom_nay vo")
            svc.lich_hom_nay = _nem
        try:
            # E734 T: E312 — the service never reads the machine from
            # the raw text; it comes only from khung.doi_tuong phrases
            # (dem_serial_service.py:1103-1115, chay:1349; same default
            # frame as test_b99_serial_tu_sang.py:154-158). Without it
            # giai_may raises HoiLai hoi_may before any MES call.
            plan = {"filters": {"factoryCode": "TMS"}, "args": args, "text": text, "locale": locale,
                    "auth": {"mes_token": "tok-gia"},
                    "khung": {"doi_tuong": [{"nguyen_van": "máy EOLE 1", "loai": "may"}]}}
            # BAI 54 v3: Env.run goi thang dem_serial_service.chay(plan) (ngoai /analyze) -> khai dich vu, token
            # trong plan van thang. Cay cu chua co dich_vu -> khong khai.
            try:
                from app.adapters import auth_plan as _ap
            except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
                _ap = None
            _dv = getattr(_ap, "dich_vu", None)
            try:
                with _dv("kiem_thu: test_b99_tester Env.run: goi thang dem_serial") if _dv else contextlib.nullcontext():
                    return asyncio.run(D.chay(plan))
            except D._CauCoDinh as e:
                return {"loi": e, "chat_text": e.text(locale), "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
             svc.lich_hom_nay) = sv


def khung(r):
    return (r["rows"][0]["gio_tu"], r["rows"][0]["gio_den"]) if r.get("rows") else None


def so(r):
    return r["rows"][0]["so_serial"] if r.get("rows") else None


def ly(r):
    return getattr(r.get("loi"), "ly_do", None)


DC = {"bat_dau": "dau_ca"}

# ============================================================== T1 nhieu ca, ca som nhat khong o dau
L_NHIEU = [seg("CA01", "SHIFT 3", "22:00", "06:00"), seg("CA01", "SHIFT 2", "14:00", "22:00"),
           seg("CA02", "SHIFT 2", "15:00", "23:00"), seg("CA02", "SHIFT 1", "07:00", "15:00"),
           seg("CA01", "SHIFT 1", "06:50", "14:00")]
e = Env(L_NHIEU)
r = e.run(DC)
check("T1 ca som nhat 06:50 (o CUOI danh sach, line khac)", khung(r) == ("06:50", "15:20"), r.get("rows") or r["chat_text"])
check("T1 cau ghi SHIFT 1", "từ 06:50 (đầu ca đầu tiên hôm nay — SHIFT 1 theo lịch MES) đến 15:20" in r["chat_text"],
      r["chat_text"])
m = D.moc_tu_sang({"doan": [{"bat_dau": vn(N, "22:00").astimezone(UTC), "ten_ca": "C"},
                            {"bat_dau": vn(N, "13:00").astimezone(UTC), "ten_ca": "B"},
                            {"bat_dau": vn(N, "07:10").astimezone(UTC), "ten_ca": "A"},
                            {"bat_dau": vn(N, "07:40").astimezone(UTC), "ten_ca": "A2"}]}, N, NOW)
check("T1 ham thuan chon 07:10 A", (m["gio_tu"], m["ten_ca"], m["nguon"]) == ("07:10", "A", "lich"), m)
m = D.moc_tu_sang({"doan": [{"bat_dau": vn(N, "07:10"), "ca": "MA1"}]}, N, NOW)
check("T1 ham thuan bat_dau gio VN (khong UTC) van dung, ten lay tu 'ca'", (m["gio_tu"], m["ten_ca"]) == ("07:10", "MA1"), m)
m = D.moc_tu_sang({"doan": [{"bat_dau": datetime(2026, 10, 21, 7, 0)}, {"bat_dau": "2026-10-21T07:00Z"},
                            "rac", {"bat_dau": vn(N, "09:00")}]}, N, NOW)
check("T1 ham thuan bo doan naive / chuoi / rac", m["gio_tu"] == "09:00", m)

# ============================================================== T2 workDate khac ngay
L_KHAC = [seg("CA01", "SHIFT 1", "06:30", "14:00", n=HQ),          # hom qua 06:30
          seg("CA01", "SHIFT 3", "22:00", "06:00", n=HQ),          # ca 3 hom qua, ket thuc 06:00 hom nay
          seg("CA01", "SHIFT 1", "06:10", "14:00", n=MAI),         # ngay mai som hon
          seg("CA01", "SHIFT 1", "08:20", "17:00")]                # hom nay
for loc in (True, False):
    e = Env(L_KHAC, loc_ngay=loc)
    r = e.run(DC)
    check("T2 workDate khac ngay bi bo (MES loc from/to=%s) -> 08:20" % loc, khung(r) == ("08:20", "15:20"),
          r.get("rows") or r["chat_text"])
check("T2 lich hoi dung ngay hom nay", e.calls[0][1].get("from") == e.calls[0][1].get("to") == "2026-10-21", e.calls[0])
r = Env([seg("CA01", "SHIFT 1", "06:30", "14:00", n=HQ)], loc_ngay=False).run(DC)
check("T2 chi co lich ngay khac -> 06:00 mac dinh", khung(r) == ("06:00", "15:20") and "mặc định" in r["chat_text"],
      r.get("chat_text"))
m = D.moc_tu_sang({"doan": [{"bat_dau": vn(MAI, "01:00"), "ten_ca": "S3"}, {"bat_dau": vn(N, "08:00"), "ten_ca": "S1"}]},
                  N, NOW)
check("T2 ham thuan: doan ngay lich khac (01:00 mai) khong tinh", m["gio_tu"] == "08:00", m)
m = D.moc_tu_sang({"doan": [{"bat_dau": vn(HQ, "22:00"), "ten_ca": "S3hq"}, {"bat_dau": vn(N, "08:00"), "ten_ca": "S1"}]},
                  N, NOW)
check("T2 ham thuan: doan hom qua 22:00 (som hon) khong tinh", (m["gio_tu"], m["ten_ca"]) == ("08:00", "S1"), m)
r = Env([seg("CA01", "SHIFT 1", "07:00", "15:00", state="DELETED"), seg("CA01", "SHIFT 1", "09:00", "15:00")]).run(DC)
check("T2 doan DELETED bo qua -> 09:00", khung(r) == ("09:00", "15:20"), r.get("rows") or r["chat_text"])

# ============================================================== T3 lich rong
e = Env([])
r = e.run(DC)
check("T3 lich rong -> 06:00..15:20", khung(r) == ("06:00", "15:20"), r.get("rows") or r["chat_text"])
check("T3 cau ghi mac dinh, khong co lich", "từ 06:00 (mặc định, không có lịch MES hôm nay) đến 15:20" in r["chat_text"],
      r["chat_text"])
check("T3 khong ghi 'theo lịch MES' sai nguon", "đầu ca đầu tiên" not in r["chat_text"], r["chat_text"])
m = D.moc_tu_sang({"doan": []}, N, NOW)
check("T3 ham thuan nguon mac_dinh", (m["gio_tu"], m["nguon"], m["ten_ca"]) == ("06:00", "mac_dinh", ""), m)

# ============================================================== T4 lich loi
for nhan, env in (("MES 503", Env(L_NHIEU, lich_loi=RuntimeError("503"))),
                  ("MesAuthError 403", Env(L_NHIEU, lich_loi=MesAuthError("/work-calendar/search", "forbidden", 403))),
                  ("lich_hom_nay tu nem", Env(L_NHIEU, lich_nem=True))):
    r = env.run(DC)
    check("T4 %s -> 06:00" % nhan, khung(r) == ("06:00", "15:20"), r.get("rows") or r["chat_text"])
    check("T4 %s -> cau ghi khong lay duoc lich" % nhan,
          "từ 06:00 (mặc định, không lấy được lịch MES hôm nay) đến 15:20" in r["chat_text"], r["chat_text"])
    check("T4 %s -> van dem (quet MES 1 lan)" % nhan, env.paths().count(SCAN_PATH) == 1, env.paths())
for lich, ng in (({"_loi": "quyen"}, "loi_lich"), (None, "loi_lich"), ({"doan": "rac"}, "mac_dinh"), ("rac", "mac_dinh")):
    m = D.moc_tu_sang(lich, N, NOW)
    check("T4 ham thuan lich=%r -> 06:00 %s" % (lich, ng), (m["gio_tu"], m["nguon"]) == ("06:00", ng), m)
r = Env([], lich_loi=RuntimeError("x")).run(DC, locale="en")
check("T4 EN loi lich", "from 06:00 (default; today's MES work calendar could not be read) to 15:20" in r["chat_text"],
      r["chat_text"])

# ============================================================== T5 bay gio truoc dau ca
for now, lich, moc in ((vn(N, "06:40"), [seg("CA01", "SHIFT 1", "07:00", "15:00")], "07:00"),
                       (vn(N, "05:45"), [], "06:00"),
                       (vn(N, "00:20"), [seg("CA01", "SHIFT 1", "06:30", "15:00")], "06:30")):
    for lc in ("vi", "en", "ko"):
        e = Env(lich, now=now)
        r = e.run(DC, locale=lc)
        check("T5 %s truoc %s [%s] -> chua_vao_ca" % (now.strftime("%H:%M"), moc, lc),
              isinstance(r.get("loi"), D.KhongThay) and ly(r) == "chua_vao_ca", r.get("chat_text"))
        check("T5 %s [%s] khong quet MES, khong rows" % (now.strftime("%H:%M"), lc),
              SCAN_PATH not in e.paths() and not r["rows"], e.paths())
        check("T5 %s [%s] cau co moc + gio hien tai, khong co so dem" % (now.strftime("%H:%M"), lc),
              moc in r["chat_text"] and now.strftime("%H:%M") in r["chat_text"] and "**" not in r["chat_text"],
              r["chat_text"])
    check("T5 %s VI noi 'chưa vào ca'" % now.strftime("%H:%M"), "chưa vào ca" in Env(lich, now=now).run(DC)["chat_text"])

# ============================================================== T6 dau ca == bay gio
e = Env([seg("CA01", "SHIFT 1", "07:00", "15:00")], now=vn(N, "07:00"))
r = e.run(DC)
check("T6 07:00 == dau ca 07:00 -> chua_vao_ca, khong quet", ly(r) == "chua_vao_ca" and SCAN_PATH not in e.paths(),
      (r.get("chat_text"), e.paths()))
e = Env([seg("CA01", "SHIFT 1", "07:00", "15:00")], now=vn(N, "07:01"))
r = e.run(DC)
check("T6 07:01 -> khung 07:00-07:01 dem binh thuong", khung(r) == ("07:00", "07:01") and so(r) == 0
      and e.paths().count(SCAN_PATH) == 1, r.get("rows") or r["chat_text"])
m = D.moc_tu_sang({"doan": [{"bat_dau": vn(N, "07:00"), "ten_ca": "S1"}]}, N, vn(N, "07:00", 59))
check("T6 ham thuan 07:00:59 -> chua_vao_ca (phut trung)", m["chua_vao_ca"] is True and m["gio_den"] == "07:00", m)

# ============================================================== T7 ISO
ISO = [({"bat_dau": "2026-10-21T07:00", "ket_thuc": "2026-10-21T10:00"}, ("07:00", "10:00"), 2),
       ({"bat_dau": "2026-10-21 07:00:00", "ket_thuc": "2026-10-21 10:00:01"}, ("07:00", "10:00"), 2),
       ({"bat_dau": "2026-10-21T00:00:00Z", "ket_thuc": "2026-10-21T03:00:00Z"}, ("07:00", "10:00"), 2),
       ({"bat_dau": "2026-10-21T07:00:00+07:00", "ket_thuc": "2026-10-21T10:00:00.500+07:00"}, ("07:00", "10:00"), 2),
       ({"bat_dau": "2026-10-21T09:00:00+0900", "ket_thuc": "2026-10-21T12:00:00+0900"}, ("07:00", "10:00"), 2),
       ({"bat_dau": "2026-10-21T06:00+07:00"}, ("06:00", "15:20"), 5),
       ({"bat_dau": "2026-10-21T06:00", "ket_thuc": "BAY_GIO"}, ("06:00", "15:20"), 5),
       ({"bat_dau": datetime(2026, 10, 21, 0, 0, tzinfo=UTC), "ket_thuc": datetime(2026, 10, 21, 3, 0, tzinfo=UTC)},
        ("07:00", "10:00"), 2),
       ({"bat_dau": datetime(2026, 10, 21, 7, 0), "ket_thuc": datetime(2026, 10, 21, 10, 0)}, ("07:00", "10:00"), 2)]
for a, kh, n in ISO:
    e = Env(L_NHIEU)
    r = e.run(a)
    check("T7 %s -> %s so=%d" % (a, kh, n), khung(r) == kh and so(r) == n, r.get("rows") or r["chat_text"])
    check("T7 %s khong goi lich, khong dong 'Khung đã dùng'" % (a,),
          LICH not in e.paths() and "Khung đã dùng" not in r["chat_text"], (e.paths(), r["chat_text"]))
for s, kq in (("2026-10-21T08:00Z", vn(N, "15:00")), ("2026-10-21T08:00", vn(N, "08:00")),
              ("2026-10-21T08:00+07:00", vn(N, "08:00")), ("2026-10-20T20:30:00-05:00", vn(N, "08:30")),
              ("2026-10-21", None), ("21/10/2026 08:00", None), ("2026-10-21T24:00", None), ("", None),
              ("2026-02-30T08:00", None), ("2026-10-21T08:00z", None)):
    got = D._doc_dt_vn(s)
    check("T7 _doc_dt_vn(%r)" % s, got == kq and (got is None or got.utcoffset() == timedelta(hours=7)), got)

# ============================================================== T8 khac ngay / nguoc chieu / hong
HONG = [({"bat_dau": "2026-10-20T08:00", "ket_thuc": "2026-10-21T09:00"}, "khung_nhieu_ngay"),
        ({"bat_dau": "2026-10-21T22:00", "ket_thuc": "2026-10-22T02:00"}, "khung_nhieu_ngay"),
        ({"bat_dau": "2026-10-21T16:00:00Z", "ket_thuc": "2026-10-21T18:00:00Z"}, "khung_nhieu_ngay"),  # 23:00 -> 01:00 VN
        ({"bat_dau": "2026-10-21T12:00", "ket_thuc": "2026-10-21T08:00"}, "khung_dao"),
        ({"bat_dau": "2026-10-21T12:00", "ket_thuc": "2026-10-21T12:00"}, "khung_dao"),
        ({"bat_dau": "2026-10-21T12:00"}, None),  # hop le, doi chung
        ({"bat_dau": "hom_nay"}, "khung_hong"), ({"bat_dau": "dau ca"}, "khung_hong"),
        ({"bat_dau": "2026-10-21T08:00", "ket_thuc": "toi"}, "khung_hong"),
        ({"bat_dau": "dau_ca", "ket_thuc": "2026-13-01T08:00"}, "khung_hong"),
        ({"bat_dau": "2026-10-21T08:00; DROP"}, "khung_hong"), ({"bat_dau": 1729486800}, "khung_hong")]
for a, mong in HONG:
    e = Env(L_NHIEU)
    r = e.run(a)
    if mong is None:
        check("T8 doi chung %s dem duoc" % (a,), khung(r) == ("12:00", "15:20"), r.get("rows") or r["chat_text"])
        continue
    check("T8 %s -> HoiLai %s" % (a, mong), isinstance(r.get("loi"), D.HoiLai) and ly(r) == mong, r.get("chat_text"))
    check("T8 %s -> 0 luot MES" % (a,), not e.calls, e.paths())
# dau_ca + ket_thuc khac ngay: biet ngay khac ma khong can lich -> khong duoc goi MES
for kt in ("2026-10-22T09:00", "2026-10-20T23:00"):
    e = Env(L_NHIEU)
    r = e.run({"bat_dau": "dau_ca", "ket_thuc": kt})
    check("T8 dau_ca -> %s -> khung_nhieu_ngay" % kt, ly(r) == "khung_nhieu_ngay", r.get("chat_text"))
    check("T8 dau_ca -> %s khong quet MES" % kt, SCAN_PATH not in e.paths(), e.paths())
    check("T8 dau_ca -> %s khong goi MES (ca lich)" % kt, not e.calls, e.paths())
# dau_ca + ket_thuc truoc dau ca: can lich de biet -> chi kiem khong quet
e = Env(L_NHIEU)
r = e.run({"bat_dau": "dau_ca", "ket_thuc": "2026-10-21T06:10"})
check("T8 dau_ca(06:50) -> 06:10 -> khung_dao, khong quet", ly(r) == "khung_dao" and SCAN_PATH not in e.paths(),
      (r.get("chat_text"), e.paths()))

# ============================================================== T9 gio_tu / gio_den cu uu tien
for a in ({"gio_tu": "10:00", "gio_den": "11:00", "bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
          {"gio_tu": "10:00", "gio_den": "11:00", "bat_dau": "2026-10-21T06:00"},
          {"gio_tu": "10:00", "gio_den": "11:00", "bat_dau": "rac"}):
    e = Env(L_NHIEU)
    r = e.run(a)
    check("T9 gio_tu/gio_den uu tien %s" % (a,), khung(r) == ("10:00", "11:00") and LICH not in e.paths()
          and "Khung đã dùng" not in r["chat_text"], (r.get("rows"), r.get("chat_text"), e.paths()))
check("T9 bat_dau rong '' -> khong phai khung giai san", not D.co_khung_giai_san({"bat_dau": ""}))
check("T9 bat_dau + chi gio_den -> cach cu", not D.co_khung_giai_san({"bat_dau": "dau_ca", "gio_den": "11:00"}))

# ============================================================== T10 cau khung 3 ngon ngu
L1 = [seg("CA01", "Ca sáng", "07:30", "16:00")]
MONG = {"vi": "Khung đã dùng: từ 07:30 (đầu ca đầu tiên hôm nay — Ca sáng theo lịch MES) đến 15:20.",
        "en": "Window used: from 07:30 (start of today's first shift — Ca sáng per the MES work calendar) to 15:20.",
        "ko": "사용한 시간대: 07:30(MES 근무 달력 기준 오늘 첫 교대 — Ca sáng 시작)부터 15:20까지."}
for lc, cau in MONG.items():
    r = Env(L1).run(DC, locale=lc)
    check("T10 [%s] dong khung la dong DAU" % lc, r["chat_text"].split("\n")[0] == cau, r["chat_text"])
    khac = [x for x in MONG if x != lc]
    check("T10 [%s] khong lan ngon ngu khac" % lc, all(MONG[x] not in r["chat_text"] for x in khac), r["chat_text"])
r = Env(L1).run({"bat_dau": "dau_ca", "ket_thuc": "2026-10-21T11:15"}, locale="ko")
check("T10 ko dau_ca -> 11:15", "07:30(MES 근무 달력 기준 오늘 첫 교대 — Ca sáng 시작)부터 11:15까지." in r["chat_text"],
      r["chat_text"])
r = Env([]).run(DC, locale="ko")
check("T10 ko mac dinh", "사용한 시간대: 06:00(기본값, 오늘 MES 근무 달력 없음)부터 15:20까지." in r["chat_text"], r["chat_text"])

# ============================================================== T11 so dem nguyen tu MES gia
# moc cuoi cat theo phut [06:00, 15:20) -> B1..B5 (B4 lap 1 lan); B6 15:20:39, B7 15:20:41 ngoai; 10:00 qty 7 = manual; A* truoc 06:00 ngoai
e = Env([])
r = e.run(DC)
rw = r["rows"][0] if r.get("rows") else {}
check("T11 so_serial = 5 (B1..B5, B4 DISTINCT)", rw.get("so_serial") == 5, rw)
check("T11 manual tach rieng qty 7", rw.get("manual_qty") == 7 and rw.get("manual_dong") == 1, rw)
check("T11 cau in dung so 5", "**5** serial" in r["chat_text"], r["chat_text"])
e2 = Env([])
r2 = e2.run({"bat_dau": "2026-10-21T06:00", "ket_thuc": "2026-10-21T15:20"})
check("T11 dau_ca (06:00) va ISO 06:00 cung so", r2.get("rows") and {k: v for k, v in r2["rows"][0].items()} == rw,
      (r2.get("rows"), rw))
r3 = Env([seg("CA01", "SHIFT 1", "07:00", "15:00")]).run(DC)
check("T11 lich 07:00 -> so 3 (B3, B4, B5)", so(r3) == 3, r3.get("rows"))
qp = [c[1] for c in e.calls if c[0] == SCAN_PATH]
# S2 02/11: scan fetch starts one day before the window day (MES filters by MES day, not scan time)
check("T11 quet MES 1 lan, from = hom qua, to = hom nay", len(qp) == 1 and qp[0].get("from") == "2026-10-20"
      and qp[0].get("to") == "2026-10-21",
      qp)

# ============================================================== T12 ca 1 bat dau 05:00 VN (truoc moc ngay SX 06:00)
# Ky vong (chu SP): "tu sang" = gio bat dau ca DAU TIEN hom nay theo lich MES -> 05:00.
L05 = [seg("CA01", "SHIFT 1", "05:00", "13:00"), seg("CA01", "SHIFT 2", "13:00", "21:00"),
       seg("CA01", "SHIFT 3", "21:00", "05:00")]
lich05 = lich_ca.doan_tu_api(L05, N)
print("GHI T12 doan_tu_api(L05) ->", [(x["ten_ca"], x["bat_dau"].astimezone(VN).strftime("%H:%M")) for x in lich05["doan"]],
      lich05["ghi_chu"])
m = D.moc_tu_sang(lich05, N, vn(N, "10:00"))
print("GHI T12 moc_tu_sang(10:00) ->", m)
check("T12 ham thuan + doan_tu_api: dau ca = 05:00 SHIFT 1", (m["gio_tu"], m["ten_ca"]) == ("05:00", "SHIFT 1"), m)
e = Env(L05, now=vn(N, "10:00"))
r = e.run(DC)
print("GHI T12 dich vu 10:00 ->", r.get("rows"), "|", r["chat_text"].split("\n")[0])
check("T12 10:00 (dang trong ca 1 tu 05:00) -> KHONG duoc tra 'chua vao ca'", ly(r) != "chua_vao_ca", r["chat_text"])
check("T12 10:00 -> khung 05:00-10:00", khung(r) == ("05:00", "10:00"), r.get("rows") or r["chat_text"])
check("T12 10:00 -> so = 6 (A1 05:10, A2 05:59, B1, B2, B3, B4)", so(r) == 6, r.get("rows"))
e = Env(L05, now=vn(N, "05:30"))
r = e.run(DC)
check("T12 05:30 (da vao ca 1 tu 05:00) -> khung 05:00-05:30", khung(r) == ("05:00", "05:30"), r["chat_text"])
# ham thuan voi doan 05:00 dua thang (khong qua doan_tu_api): xac dinh tang gay loi
m = D.moc_tu_sang({"doan": [{"bat_dau": vn(N, "13:00"), "ten_ca": "S2"}, {"bat_dau": vn(N, "05:00"), "ten_ca": "S1"}]},
                  N, vn(N, "10:00"))
check("T12 ham thuan rieng (doan 05:00 dua san) -> 05:00", m["gio_tu"] == "05:00" and not m["chua_vao_ca"], m)


# ============================================================== T13 dot bien trong mkdtemp
F = "app/adapters/dem_serial_service.py"
DOT_BIEN = [
    ("khong_doi_VN", [("            v = bd.astimezone(VN)\n", "            v = bd\n")]),
    ("bo_loc_ngay", [("            if v.date() == ngay:\n", "            if True:\n")]),
    ("lay_doan_dau", [("v, ten = min(ung, key=lambda z: z[0])", "v, ten = ung[0]")]),
    ("bo_chua_vao_ca", [('        if khung_sang["chua_vao_ca"]:\n', "        if False:\n")]),
    ("Z_thanh_gio_VN", [('s[:-1] + "+00:00" if s.endswith("Z") else s', 's[:-1] if s.endswith("Z") else s')]),
    ("bo_cau_khung", [("chat = mo_ta_khung_sang(khung_sang, locale) + \"\\n\" + chat", "chat = chat")]),
    ("bat_dau_de_gio_cu", [('return bool(a.get("bat_dau")) and not (a.get("gio_tu") or a.get("gio_den"))',
                            'return bool(a.get("bat_dau"))')]),
    ("doi_nguon_loi", [('("loi_lich" if loi or lich is None else "mac_dinh")', '"mac_dinh"')]),
    ("nhieu_ngay_lot", [("        if t_den.date() != ngay:\n", "        if False:\n")]),
]


def _so_loi(dong):
    mm = re.search(r"(\d+) loi", dong)
    return int(mm.group(1)) if mm else None


def phan_dot_bien(goc_loi):
    tmp = tempfile.mkdtemp(prefix="b99t_dotbien_")
    try:
        for ten, sua in DOT_BIEN:
            d = os.path.join(tmp, ten)
            shutil.copytree(BACKEND_GOC, d, ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc", "docs",
                                                                          ".env*", "groq_keys.txt"))
            p = os.path.join(d, F)
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
            ok = all(src.count(cu) == 1 for cu, _ in sua)
            if not ok:
                check("T13 %s: cho sua xuat hien dung 1 lan" % ten, False, [src.count(cu) for cu, _ in sua])
                continue
            for cu, moi in sua:
                src = src.replace(cu, moi)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(src)
            kq = subprocess.run([sys.executable, os.path.abspath(__file__)], capture_output=True, text=True,
                                timeout=300, env=dict(os.environ, B99T_BACKEND=d), cwd=d)
            dong = (kq.stdout.strip().splitlines() or [""])[-1]
            n = _so_loi(dong)
            bat = kq.returncode != 0 and (n is None or n > goc_loi)
            check("T13 dot bien %s phai bi bat (loi > %d)" % (ten, goc_loi), bat, dong)
            print("%s T13 dot bien %s -> %s" % ("ok  " if bat else "SAI ", ten, dong))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if not LA_BAN_SAO:
    phan_dot_bien(fails)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
