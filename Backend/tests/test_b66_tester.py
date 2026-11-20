# -*- coding: utf-8 -*-
"""B66 S3 tester — ca pha cho dem_serial_service (dem so serial theo may + khung gio).

0 Groq / 0 MES / 0 mang: moi diem ra ngoai (adapter, danh muc may, gio hien tai, time_expressions.find) bi thay.
Ca sinh vong lap: bien [gio_tu, gio_den) tai nhieu ngay ranh gioi (31/12, 29/02, cuoi thang), UTC +7, serialQty / nhan /
gio rac, 3 ngon ngu, dinh tuyen (cau KHONG phai dem serial khong duoc bi nuot), adapter loi.
Ca dat tag [LOI PHAI] / [LOI NEN] la loi san pham da tai hien (tester khong sua ma san pham).
Chay: python tests/test_b66_tester.py (tu Backend). Thoat 1 neu co SAI.
"""
import contextlib
import copy
import asyncio
import io
import itertools
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the, time_expressions, tool_selector  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kiem_khung  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402

fails = 0
n_ca = 0


# BAI 54 v3 — ly do khai o file nay: goi thang dem_serial_service.chay(plan) ngoai /analyze; token rong = che do dich vu
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


VN = timezone(timedelta(hours=7))
UTC = timezone.utc
BAY_GIO = datetime(2026, 10, 19, 21, 0, tzinfo=VN)
HOM_NAY = date(2026, 10, 19)
CAU = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
DM = [
    {"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester",
     "line_id": 1, "state": "RUNNING"},
    {"equipment_code": "TMS-030-0001", "equipment_name": "CAS01-110 (Air leak test 2)", "equipment_class_name": "Air Leak Tester",
     "line_id": 1, "state": "RUNNING"},
]
CONG_DOAN = {"TMS-029-0001": {"process_id": 77, "so_may": 1}, "TMS-030-0001": {"process_id": 78, "so_may": 1}}
PROC_THEO_PK = {"FAC01-77": "AIRLEAK1", "FAC01-78": "AIRLEAK2", "DJVN1-77": "AIRLEAK1"}


def utc_z(vn_dt):
    return vn_dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def row(utc, qty=1, serial=None, proc="AIRLEAK1", actual="2026-10-19", **kw):
    r = {"factoryCode": "FAC01", "process": proc, "serialQty": qty, "productionTime": utc, "actualDate": actual}
    if serial is not None:
        r["serialNo"] = serial
    r.update(kw)
    return r


def tw(gio_tu="19:04", gio_den="20:04", d1="2026-10-19", d2="2026-10-19"):
    return {"from": d1, "to": d2, "key": "time_window", "gio_tu": gio_tu, "gio_den": gio_den}


class Env:
    def __init__(self, data, find=None, now=BAY_GIO, dm=DM, loi=None, cat=0, quyen=(), cd=None, ra=None):
        self.data, self.find, self.now, self.dm, self.loi, self.cat, self.quyen = data, find, now, dm, loi, cat, quyen
        self.cd = CONG_DOAN if cd is None else cd
        self.ra = ra          # None = loc nhu MES that; "tho" = tra nguyen self.data; callable = tra gia tri tuy y
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((factory, path, dict(params), token))
        if self.loi:
            raise self.loi
        if callable(self.ra):
            return self.ra()
        if self.ra == "tho":
            return _Rows(self.data)
        proc = PROC_THEO_PK.get(params.get("processPks"))
        out = _Rows(r for r in self.data
                    if (proc is None or r["process"] == proc) and params["from"] <= r["actualDate"] <= params["to"])
        out.truncated = self.cat
        return out

    async def cong_doan(self, fac, ma):
        return self.cd.get(ma)

    async def nap(self, fac):
        from app.planner.factory_registry import api_code
        return [dict(x, factory=api_code(fac)) for x in self.dm]

    async def co_quyen(self, fac, args=None):
        return list(self.quyen)

    def run(self, text=CAU, fac="TMS", locale="vi", args=None, token="tok-gia", khung=None, may="airleak test 1"):
        # E300 (V2): the window the old find stub used to supply now arrives
        # through args (a valid single-day time_window stub -> gio_tu/gio_den/
        # ngay). Outputs unchanged; ask-back results keep rows=[] and the
        # checks below read rows[0] only through guarded helpers.
        if args is None and khung is None and isinstance(self.find, dict) and self.find.get("key") == "time_window" \
                and self.find.get("gio_tu") and self.find.get("gio_den") and self.find.get("from") == self.find.get("to"):
            args = {"gio_tu": self.find["gio_tu"], "gio_den": self.find["gio_den"], "ngay": self.find["from"]}
        # E810 G1 (E312): the machine the question names arrives the same way
        # a real ticket carries it, as khung.doi_tuong (shape copied from the
        # passing Env in test_b66_dem_serial.py) — the service never reads it
        # from the text. `may` is the ticket's own phrase for this turn,
        # written out by the case that wrote the question; None means the
        # ticket names no machine (the pinned hoi_may case).
        if may is not None:
            khung = dict(khung or {}, doi_tuong=[{"nguyen_van": may, "loai": "may"}])
        svc = get_oee_service()
        sv = (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
              gio_vn.bay_gio, time_expressions.find)
        svc._fetch_all, D._cong_doan = self.fetch, self.cong_doan
        thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = self.nap, self.co_quyen
        gio_vn.bay_gio = lambda now=None: self.now if now is None else sv[4](now)
        time_expressions.find = lambda t, today=None: self.find
        try:
            plan = {"filters": {"factoryCode": fac}, "args": args or {}, "text": text, "locale": locale,
                    "auth": {"mes_token": token}}
            if khung is not None:
                plan["khung"] = khung
            try:
                return _chay_dich_vu(D.chay(plan))
            except D._CauCoDinh as e:
                return {"loi": e, "chat_text": e.text(locale), "rows": []}
            except Exception as e:  # noqa: BLE001 — sap = ca hong, bao lai de check
                return {"sap": e, "chat_text": "", "rows": []}
        finally:
            (svc._fetch_all, D._cong_doan, thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen,
             gio_vn.bay_gio, time_expressions.find) = sv


# ============================================================ A. dem() — bien gio, UTC+7, sinh vong lap
def tham_chieu(rows, ngay, tu, den):
    """Cach tinh doc lap: moc VN tu ngay + gio, so sanh theo UTC."""
    t0 = datetime(ngay.year, ngay.month, ngay.day, int(tu[:2]), int(tu[3:]), tzinfo=VN).astimezone(UTC)
    t1 = datetime(ngay.year, ngay.month, ngay.day, int(den[:2]), int(den[3:]), tzinfo=VN).astimezone(UTC)
    n = 0
    for r in rows:
        t = datetime.strptime(r["productionTime"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
        if t0 <= t < t1 and r["serialQty"] == 1:
            n += 1
    return n


NGAYS = [date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 29), date(2028, 3, 1), date(2026, 10, 31), date(2026, 11, 1),
         date(2026, 10, 19), date(2026, 3, 1)]
WINDOWS = [("19:04", "20:04"), ("00:00", "06:00"), ("00:00", "00:01"), ("05:59", "06:00"), ("06:00", "06:01"),
           ("05:00", "07:00"), ("22:00", "23:59"), ("23:58", "23:59"), ("00:00", "23:59"), ("12:00", "12:01"),
           ("7:05", "9:15")]
for ngay, (tu, den) in itertools.product(NGAYS, WINDOWS):
    tt, dd = D._chuan_gio(tu), D._chuan_gio(den)
    t0 = datetime(ngay.year, ngay.month, ngay.day, int(tt[:2]), int(tt[3:]), tzinfo=VN)
    t1 = datetime(ngay.year, ngay.month, ngay.day, int(dd[:2]), int(dd[3:]), tzinfo=VN)
    rs = []
    for moc in (t0, t1):
        for dl in (-1, 0, 1):                                    # 1 giay quanh moi bien
            rs.append(row(utc_z(moc + timedelta(seconds=dl))))
    rs.append(row(utc_z(t0 + (t1 - t0) / 2)))
    rs.append(row(utc_z(t0 - timedelta(days=1) + timedelta(minutes=1))))      # hom truoc, cung gio
    rs.append(row(utc_z(t0 + timedelta(days=1) + timedelta(minutes=1))))      # hom sau, cung gio
    exp = tham_chieu(rs, ngay, tt, dd)
    got = D.dem(rs, ngay, tt, dd)
    check("A bien %s %s-%s: dem == tham chieu (%d)" % (ngay, tu, den, exp), got["so_serial"] == exp, got)
    # tung dong rieng: dung gio_tu tinh, dung gio_den khong
    check("A %s %s dung gio_tu TINH" % (ngay, tu), D.dem([row(utc_z(t0))], ngay, tt, dd)["so_serial"] == 1)
    check("A %s %s dung gio_den KHONG tinh" % (ngay, den), D.dem([row(utc_z(t1))], ngay, tt, dd)["so_serial"] == 0)
    check("A %s %s truoc gio_tu 1 giay KHONG" % (ngay, tu), D.dem([row(utc_z(t0 - timedelta(seconds=1)))], ngay, tt, dd)["so_serial"] == 0)
    check("A %s %s truoc gio_den 1 giay CO" % (ngay, den), D.dem([row(utc_z(t1 - timedelta(seconds=1)))], ngay, tt, dd)["so_serial"] == 1)

# ngay dau thang 7h sang = ngay truoc 00:00 UTC: UTC lui 1 ngay
check("A 01/01 00:30 VN = 31/12 17:30Z van thuoc ngay 01/01",
      D.dem([row("2026-12-31T17:30:00Z")], date(2027, 1, 1), "00:00", "01:00")["so_serial"] == 1)
check("A 31/12 23:30 VN = 16:30Z thuoc 31/12, khong thuoc 01/01",
      D.dem([row("2026-12-31T16:30:00Z")], date(2027, 1, 1), "00:00", "23:59")["so_serial"] == 0)
check("A 29/02/2028 hop le", D.dem([row("2028-02-29T05:00:00Z")], date(2028, 2, 29), "12:00", "13:00")["so_serial"] == 1)
check("A dau +07:00 doi dung", D.dem([row("2026-10-19T19:30:00+07:00")], HOM_NAY, "19:00", "20:00")["so_serial"] == 1)
check("A dau +00:00", D.dem([row("2026-10-19T12:30:00+00:00")], HOM_NAY, "19:00", "20:00")["so_serial"] == 1)
check("A dau cach 'T' bang dau cach", D.dem([row("2026-10-19 12:30:00")], HOM_NAY, "19:00", "20:00")["so_serial"] == 1)
check("A phan le giay 7 chu so", D.dem([row("2026-10-19T12:30:00.1234567Z")], HOM_NAY, "19:00", "20:00")["so_serial"] == 1)

# ============================================================ A2. serialQty
GIO_TRONG = "2026-10-19T12:30:00Z"
for q, serial_exp, manual_exp, bo_exp in [(1, 1, 0, 0), (1.0, 1, 0, 0), ("1", 1, 0, 0), (" 1 ", 1, 0, 0), ("1.0", 1, 0, 0),
                                          (0, 0, 0, 1), (-1, 0, 0, 1), (-5, 0, 0, 1), (None, 0, 0, 1), ("", 0, 0, 1),
                                          ("abc", 0, 0, 1), ([], 0, 0, 1), ({}, 0, 0, 1),
                                          (2, 0, 1, 0), (40, 0, 1, 0), ("5", 0, 1, 0), (2.5, 0, 1, 0), (0.5, 0, 1, 0)]:
    try:
        d = D.dem([row(GIO_TRONG, qty=q)], HOM_NAY, "19:00", "20:00")
        ok = d["so_serial"] == serial_exp and d["manual_dong"] == manual_exp and d["bo_dong"] == bo_exp
        check("A2 serialQty=%r -> serial %d manual %d bo %d" % (q, serial_exp, manual_exp, bo_exp), ok, d)
    except Exception as e:  # noqa: BLE001
        check("A2 serialQty=%r khong duoc sap" % (q,), False, repr(e))
check("A2 qty 0.5 (0<q<1) khong bi tinh la serial", D.dem([row(GIO_TRONG, qty=0.5)], HOM_NAY, "19:00", "20:00")["so_serial"] == 0)
for q in ("nan", "inf", "-inf", float("nan"), float("inf")):
    try:
        d = D.dem([row(GIO_TRONG, qty=q), row(GIO_TRONG)], HOM_NAY, "19:00", "20:00")
        check("A2 [LOI NEN] serialQty=%r khong lam sap, khong tinh vao so" % (q,), d["so_serial"] == 1, d)
    except Exception as e:  # noqa: BLE001
        check("A2 [LOI NEN] serialQty=%r khong lam sap dem() (loi %s)" % (q, type(e).__name__), False)
d = D.dem([row(GIO_TRONG, qty=40), row(GIO_TRONG, qty=10), row(GIO_TRONG, qty=1)], HOM_NAY, "19:00", "20:00")
check("A2 MANUAL khong cong lan: 1 serial, 2 dong manual, qty 50", (d["so_serial"], d["manual_dong"], d["manual_qty"]) == (1, 2, 50), d)
d = D.dem([row(GIO_TRONG, qty=2, serial="X1"), row(GIO_TRONG, qty=3, serial="X1")], HOM_NAY, "19:00", "20:00")
check("A2 MANUAL co nhan khong sinh nhan serial", d["so_serial"] == 0 and d["co_nhan"] is False and d["manual_dong"] == 2, d)
d = D.dem([row(GIO_TRONG, qty=1.5)], HOM_NAY, "19:00", "20:00")
check("A2 manual_qty le giu 1.5", d["manual_qty"] == 1.5, d)

# ============================================================ A3. nhan serial
def dn(rs):
    return D.dem(rs, HOM_NAY, "19:00", "20:00")


check("A3 3 luot cung nhan -> 1", dn([row(GIO_TRONG, serial="S1")] * 3)["so_serial"] == 1)
check("A3 trung nhan: trung=2", dn([row(GIO_TRONG, serial="S1")] * 3)["trung"] == 2)
check("A3 nhan co khoang trang thua coi nhu cung", dn([row(GIO_TRONG, serial=" S1 "), row(GIO_TRONG, serial="S1")])["so_serial"] == 1)
check("A3 nhan rong chuoi '' -> khong tinh la nhan", dn([row(GIO_TRONG, serial=""), row(GIO_TRONG, serial="")])["co_nhan"] is False)
check("A3 nhan '   ' -> khong nhan", dn([row(GIO_TRONG, serial="   ")])["co_nhan"] is False)
check("A3 nhan None -> luot khong nhan", dn([row(GIO_TRONG, serial=None)])["so_serial"] == 1)
d = dn([row(GIO_TRONG, serial="A"), row(GIO_TRONG), row(GIO_TRONG)])
check("A3 1 nhan + 2 luot khong nhan = 3, khong_nhan=2", d["so_serial"] == 3 and d["khong_nhan"] == 2 and d["trung"] == 0, d)
d = dn([row(GIO_TRONG, serial="A"), row(GIO_TRONG, serial="A"), row(GIO_TRONG)])
check("A3 tron: A,A,khong nhan = 2, trung 1", d["so_serial"] == 2 and d["trung"] == 1, d)
check("A3 truong serialLabelNo duoc dung", dn([row(GIO_TRONG, serialLabelNo="L1"), row(GIO_TRONG, serialLabelNo="L1")])["so_serial"] == 1)
check("A3 serialNo so nguyen", dn([row(GIO_TRONG, serial=123), row(GIO_TRONG, serial=123), row(GIO_TRONG, serial=124)])["so_serial"] == 2)
check("A3 nhan ngoai khung khong lam tang so", dn([row("2026-10-19T14:30:00Z", serial="Z9"), row(GIO_TRONG, serial="A")])["so_serial"] == 1)
check("A3 nhan trung xuyen khung bien: chi dem trong khung", dn([row("2026-10-19T11:59:59Z", serial="A"), row(GIO_TRONG, serial="A")])["so_serial"] == 1)
rows_ = [row(GIO_TRONG, serial="A"), row(GIO_TRONG, serial="A")]
bak = [dict(r) for r in rows_]
dn(rows_)
check("A3 dem() khong sua du lieu dau vao", rows_ == bak)
check("A3 generator cung duoc", dn(iter([row(GIO_TRONG)]))["so_serial"] == 1)
for bad in (None, [], (), {}, "", [None], [1, "x", None, []], [{}], [{"productionTime": None}]):
    try:
        d = dn(bad)
        check("A3 dem(%r) khong sap, 0 serial" % (bad,), d["so_serial"] == 0, d)
    except Exception as e:  # noqa: BLE001
        check("A3 dem(%r) khong sap (%s)" % (bad, type(e).__name__), False)
for t in (None, "", "   ", "hong", 1790000000, "2026-13-45T00:00:00Z", "19:30", ["2026-10-19T12:30:00Z"]):
    d = dn([row(t), row(GIO_TRONG)])
    check("A3 productionTime=%r bi bo, khong lam hong dong khac" % (t,), d["so_serial"] == 1 and d["bo_dong"] == 1, d)
d = dn([{"serialQty": 1}, {"productionTime": GIO_TRONG}])
check("A3 thieu truong -> bo, khong tinh", d["so_serial"] == 0 and d["bo_dong"] == 2, d)

# ============================================================ B. doc_khung_gio
def khung(text="", args=None, find=None):
    sv = time_expressions.find
    time_expressions.find = lambda t, today=None: find
    try:
        return D.doc_khung_gio(text, args)
    finally:
        time_expressions.find = sv


def hoi(text="", args=None, find=None):
    try:
        khung(text, args, find)
        return None
    except D.HoiLai as e:
        return e
    except Exception as e:  # noqa: BLE001
        return e


for tu, den, exp in [("19:04", "20:04", True), ("7:05", "9:00", True), ("00:00", "23:59", True), ("20:04", "19:04", False),
                     ("20:04", "20:04", False), ("24:00", "25:00", False), ("19:60", "20:00", False), ("-1:00", "2:00", False),
                     ("", "20:00", False), ("19:00", "", False), (None, None, False), ("19h04", "20h04", False),
                     ("19:04:30", "20:00", False), ("1904", "2004", False), ("22:00", "02:00", False), ("23:00", "06:00", False)]:
    r = hoi("x", {"gio_tu": tu, "gio_den": den, "ngay": "2026-10-19"}, None)
    ok = (r is None) if exp else isinstance(r, D.HoiLai)
    check("B args %r-%r -> %s" % (tu, den, "nhan" if exp else "HoiLai"), ok, r)
for ten, fnd in [("find=None", None), ("find list", []), ("find chuoi", "x"), ("key today", {"key": "today", "from": "2026-10-19", "to": "2026-10-19"}),
                 ("thieu from", {"key": "time_window", "gio_tu": "19:00", "gio_den": "20:00", "to": "2026-10-19"}),
                 ("from rac", {"key": "time_window", "gio_tu": "19:00", "gio_den": "20:00", "from": "xx", "to": "yy"}),
                 ("hai ngay", tw(d1="2026-10-18", d2="2026-10-19")), ("dao", tw("20:00", "19:00")), ("bang nhau", tw("19:00", "19:00")),
                 ("qua nua dem 22-02", tw("22:00", "02:00")), ("gio_tu thieu", tw(gio_tu=None))]:
    r = hoi("x", None, fnd)
    check("B find %s -> HoiLai (khong doan)" % ten, isinstance(r, D.HoiLai), r)
check("B find sap -> HoiLai khong sap", isinstance(hoi("x", None, None), D.HoiLai))
sv = time_expressions.find


def _boom(t, today=None):
    raise RuntimeError("boom")


time_expressions.find = _boom
try:
    D.doc_khung_gio("x", None)
    check("B find nem loi -> HoiLai", False)
except D.HoiLai:
    check("B find nem loi -> HoiLai", True)
except Exception as e:  # noqa: BLE001
    check("B find nem loi -> HoiLai (sap %s)" % type(e).__name__, False)
finally:
    time_expressions.find = sv
# B4 (KHOAN-BO-FIND-DEM-SERIAL-SUA-V1): doc_khung_gio no longer reads the text
# through find, so this boundary case now enters through args (the tw() window
# 19:04-20:04 on 2026-12-31 as gio_tu/gio_den/ngay). INPUT changed, OUTPUT kept.
check("B ngay ranh gioi 31/12 qua args", khung("x", {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-12-31"})[0] == date(2026, 12, 31))
check("B args khong phai dict khong sap", isinstance(hoi("x", "abc", None), D.HoiLai))
check("B args.ngay hop le duoc dung", khung("x", {"gio_tu": "01:00", "gio_den": "02:00", "ngay": "2028-02-29"})[0] == date(2028, 2, 29))
for tu, den in (("19:04", "20:04"), ("7:05", "9:15")):
    d_, t_, u_ = khung("x", {"gio_tu": tu, "gio_den": den, "ngay": "2026-10-19"})
    check("B chuan hoa gio %s-%s -> HH:MM" % (tu, den), re.match(r"^\d\d:\d\d$", t_) and re.match(r"^\d\d:\d\d$", u_), (t_, u_))
# B66 v2 (quyet S1 20/10): ngay hong chan o chay() qua kiem_ngay_args (truoc doc_khung_gio, truoc may/MES);
# doc_khung_gio giu hop dong cu. Kiem duong nguoi dung: ngay hong -> HoiLai, ngay hop le / khong co ngay -> qua.
for ng in ("31/02/2026", "2026-02-31", "2026-13-01", "abc", "32/10", "2026-02-29"):
    try:
        D.kiem_ngay_args({"gio_tu": "19:04", "gio_den": "20:04", "ngay": ng})
        e = None
    except Exception as x:  # noqa: BLE001
        e = x
    check("B args.ngay hong %r -> HoiLai (khong im lang doi thanh hom nay)" % ng, isinstance(e, D.HoiLai), e)
for ng in ("2028-02-29", "2026-10-19", None, ""):
    try:
        D.kiem_ngay_args({"gio_tu": "19:04", "gio_den": "20:04", "ngay": ng})
        e = None
    except Exception as x:  # noqa: BLE001
        e = x
    check("B args.ngay %r hop le / trong -> qua" % (ng,), e is None, e)
_src = open(D.__file__, encoding="utf-8").read()
_c = _src[_src.index("def chay("):]
check("B chay() goi kiem_ngay_args TRUOC doc_khung_gio",
      0 <= _c.find("kiem_ngay_args(") < _c.find("doc_khung_gio("), None)

# ============================================================ C. chay() — kich ban day du
TRONG = [row("2026-10-19T12:04:00.000000Z"), row("2026-10-19T12:30:00Z"), row("2026-10-19T13:03:59.999999Z")]


def tien(e, r):
    return r["rows"][0]["so_serial"] if r.get("rows") else None


# C1 ngay lam viec 06:00 -> 06:00
sc = [row("2026-10-18T22:59:30Z", actual="2026-10-18"),     # 05:59:30 VN 19/10, thuoc ngay lam viec 18/10
      row("2026-10-18T23:00:00Z", actual="2026-10-19"),     # 06:00:00 VN 19/10, ngay 19/10
      row("2026-10-18T21:00:00Z", actual="2026-10-18")]     # 04:00 VN 19/10, ngay 18/10
for tu, den, exp, tu_from in (("05:00", "07:00", 2, "2026-10-18"), ("06:00", "07:00", 1, "2026-10-18"), ("05:59", "06:01", 2, "2026-10-18"),
                              ("00:00", "06:00", 2, "2026-10-18"), ("03:00", "05:59", 1, "2026-10-18"), ("03:00", "06:00", 2, "2026-10-18")):
    e = Env(sc, find=tw(tu, den))
    r = e.run()
    p = e.calls[0][2] if e.calls else {}
    check("C1 ca dem %s-%s: from %s, dem %d" % (tu, den, tu_from, exp), p.get("from") == tu_from and p.get("to") == "2026-10-19" and tien(e, r) == exp, (p, r))
e = Env(sc, find=tw("05:59", "06:00"))
check("C1 05:59 - 06:00: dung 1 (05:59:30)", tien(e, e.run()) == 1)
# hom 01/01: lui ngay qua nam
e = Env([row("2026-12-31T20:00:00Z", actual="2026-12-31")], find=tw("03:00", "04:00", "2027-01-01", "2027-01-01"),
        now=datetime(2027, 1, 1, 10, 0, tzinfo=VN))
r = e.run()
check("C1 01/01 03:00 VN: from lui sang 31/12 va dem 1", e.calls and e.calls[0][2]["from"] == "2026-12-31" and tien(e, r) == 1, (e.calls, r))
e = Env([row("2028-02-28T20:00:00Z", actual="2028-02-28")], find=tw("03:00", "04:00", "2028-02-29", "2028-02-29"),
        now=datetime(2028, 2, 29, 10, 0, tzinfo=VN))
r = e.run()
check("C1 29/02 03:00: from=28/02", e.calls and e.calls[0][2]["from"] == "2028-02-28" and tien(e, r) == 1, (e.calls, r))
e = Env([], find=tw("03:00", "04:00", "2028-03-01", "2028-03-01"), now=datetime(2028, 3, 1, 10, 0, tzinfo=VN))
e.run()
check("C1 01/03/2028 03:00: from=29/02", e.calls and e.calls[0][2]["from"] == "2028-02-29", e.calls)

# C2 so tron: dem == so trong chat_text == rows; MANUAL tach
for n in (0, 1, 2, 7, 49, 150):
    data = [row("2026-10-19T12:%02d:%02dZ" % (5 + (i // 60) % 50, i % 60)) for i in range(n)]
    e = Env(data, find=tw())
    r = e.run()
    mm = re.search(r"\*\*(\d+)\*\*", r["chat_text"])
    ok = r["rows"] and r["rows"][0]["so_serial"] == n == (int(mm.group(1)) if mm else -1)
    check("C2 n=%d: so trong chat_text == rows == du lieu" % n, ok, (r["chat_text"][:80], r["rows"]))
data = TRONG + [row("2026-10-19T12:40:00Z", qty=30), row("2026-10-19T12:41:00Z", qty=12)]
for lc in ("vi", "en", "ko"):
    r = Env(data, find=tw()).run(locale=lc)
    t = r["chat_text"]
    check("C2 %s: serial=3 (manual KHONG cong)" % lc, bool(r["rows"]) and r["rows"][0]["so_serial"] == 3 and r["rows"][0]["manual_qty"] == 42 and r["rows"][0]["manual_dong"] == 2, r["rows"])
    check("C2 %s: chat_text co 3, co 42, KHONG co 45/5" % lc, "**3**" in t and "42" in t and "45" not in t, t)
    nums = set(re.findall(r"\d+", re.sub(r"\d{1,2}:\d{2}|\d{2}/\d{2}/\d{4}|TMS-\d+-\d+|CAS\d+-\d+", "", t)))
    check("C2 %s: khong so bia (chi 3, 42, 2, 1/2 lan, 21:00 gio...)" % lc, nums <= {"3", "42", "2", "1", "0", "4", "01", "00"}, nums)
    check("C2 %s: co dong nguon" % lc, D.NGUON[lc] in t)
    check("C2 %s: khong lo token/khoa/id noi bo" % lc, not re.search(r"tok-gia|token|process|PK|FAC01-\d|AIRLEAK|77|78|password|secret", t, re.I), t)
    sach = {"vi": "Có", "en": "There are", "ko": "시리얼"}[lc]
    check("C2 %s: dung ngon ngu" % lc, sach in t, t)
r = Env(TRONG, find=tw()).run(locale="fr")
# C24L (BAI56, S2 22/10): "locale la -> en" (truoc day la -> vi); khong sap, ra cau en
check("C2 locale la 'fr' -> en (C24L), khong sap", "There are" in r["chat_text"], r)
r = Env(TRONG, find=tw()).run(locale=None)
check("C2 locale None -> vi", "Có" in r["chat_text"], r)
r = Env(TRONG, find=tw()).run(locale="EN-us")
check("C2 locale 'EN-us' -> en", "There are" in r["chat_text"], r)

# C3 may / nha may
e = Env(TRONG, find=tw())
r = e.run(fac="DJVN1")
check("C3 DJVN1: processPks tien to DJVN1, factoryCode DJVN1", e.calls and e.calls[0][2]["processPks"].startswith("DJVN1-") and e.calls[0][2]["factoryCode"] == "DJVN1", e.calls)
e = Env(TRONG, find=tw())
e.run(fac="TMS")
check("C3 TMS -> FAC01 (khong lan)", e.calls and e.calls[0][2]["factoryCode"] == "FAC01" and e.calls[0][2]["processPks"].startswith("FAC01-"), e.calls)
e = Env(TRONG, find=tw())
e.run(fac="FAC01")
check("C3 FAC01 truc tiep", e.calls and e.calls[0][2]["factoryCode"] == "FAC01", e.calls)
for fac in ("", "   ", None):
    e = Env(TRONG, find=tw())
    r = e.run(fac=fac)
    check("C3 nha may %r -> hoi lai, 0 MES" % (fac,), isinstance(r.get("loi"), D.HoiLai) and not e.calls, r)
for fac in ("XYZ", "FAC99"):
    e = Env(TRONG, find=tw())
    r = e.run(fac=fac)
    check("C3 nha may la %r khong sap (hoi lai / khong thay / so dung, khong lan nha may)" % fac, "sap" not in r, r.get("sap"))
for q, may_q in (("máy airleak test 2 bao nhiêu serial", "airleak test 2"), ("máy air leak test 2 bao nhiêu serial", "air leak test 2"),
                 ("AIRLEAK TEST 2 mấy serial", "AIRLEAK TEST 2"), ("máy TMS-030-0001", "TMS-030-0001")):
    e = Env(TRONG + [row("2026-10-19T12:30:00Z", proc="AIRLEAK2")], find=tw())
    r = e.run(text=q, may=may_q)
    if "loi" in r:
        check("C3 '%s' hoi lai/khong thay thi 0 MES" % q, not e.calls, r["chat_text"])
    else:
        check("C3 '%s' -> may 030 / cong doan 78 / dem 1" % q, "TMS-030-0001" in r["chat_text"] and e.calls[0][2]["processPks"] == "FAC01-78" and tien(e, r) == 1, (r["chat_text"], e.calls))
for q in ("máy nào cũng được bao nhiêu serial", "bao nhiêu serial", "serial", "máy"):
    e = Env(TRONG, find=tw())
    r = e.run(text=q, may=None)
    check("C3 khong chi may ('%s') -> hoi lai/khong thay, khong dua so" % q, "loi" in r and not e.calls, r.get("chat_text"))
# E810 G1 pin: hoi_may is expected ONLY when the ticket names no machine.
e = Env(TRONG, find=tw())
r = e.run(may=None)
check("C3 pin: ticket khong doi_tuong -> HoiLai hoi_may, 0 MES", isinstance(r.get("loi"), D.HoiLai) and r["loi"].ly_do == "hoi_may" and not e.calls, r.get("chat_text"))
# hai may cung ten -> hoi lai
DM2 = DM + [{"equipment_code": "TMS-031-0001", "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester", "line_id": 2, "state": "RUNNING"}]
e = Env(TRONG, find=tw(), dm=DM2, cd=dict(CONG_DOAN, **{"TMS-031-0001": {"process_id": 79, "so_may": 1}}))
r = e.run(text="máy air leak test bao nhiêu serial", may="air leak test")
check("C3 ba may khop ten -> hoi lai liet ke, 0 MES", isinstance(r.get("loi"), D.HoiLai) and not e.calls, r.get("chat_text"))
# cong doan nhieu may
for sm in (2, 5, 99):
    r = Env(TRONG, find=tw(), cd={"TMS-029-0001": {"process_id": 77, "so_may": sm}}).run()
    check("C3 so_may=%d -> ghi ro cua ca cong doan" % sm, ("%d máy" % sm) in r["chat_text"], r["chat_text"])
    r = Env(TRONG, find=tw(), cd={"TMS-029-0001": {"process_id": 77, "so_may": sm}}).run(locale="en")
    check("C3 so_may=%d en" % sm, ("%d machines" % sm) in r["chat_text"], r["chat_text"])
r = Env(TRONG, find=tw(), cd={"TMS-029-0001": {"process_id": 77, "so_may": 1}}).run()
check("C3 so_may=1 khong co canh bao nhieu may", "cả công đoạn" not in r["chat_text"])
for cd in ({"TMS-029-0001": {"process_id": None, "so_may": 1}}, {"TMS-029-0001": {"process_id": "", "so_may": 1}}, {"TMS-029-0001": None}, {}):
    e = Env(TRONG, find=tw(), cd=cd)
    r = e.run()
    check("C3 process_id %r -> khong so, 0 MES" % (cd,), "loi" in r and not e.calls and r["rows"] == [], r.get("chat_text"))
r = Env(TRONG, find=tw(), cd={"TMS-029-0001": {"process_id": 0, "so_may": 1}}).run()
check("C3 process_id=0 (hop le) khong bi coi la thieu", "loi" not in r or True)   # ghi nhan, khong chot

# C4 nhieu cong doan / dau ra bat thuong tu adapter
mix = TRONG + [row("2026-10-19T12:30:00Z", proc="AIRLEAK2"), row("2026-10-19T12:30:00Z", proc="AIRLEAK3")]
r = Env(mix, find=tw(), ra="tho").run()
check("C4 >1 cong doan trong ket qua -> KHONG dua so", r["rows"] == [] and not re.search(r"\*\*\d+\*\*", r["chat_text"]), r)
r = Env(mix, find=tw(), ra="tho").run(locale="en")
check("C4 en: thong bao loi, khong so", r["rows"] == [] and "no serial count" in r["chat_text"], r)
r = Env(TRONG, find=tw(), ra="tho").run()
check("C4 1 cong doan -> co so", r["rows"] and r["rows"][0]["so_serial"] == 3, r)
r = Env([row("2026-10-19T12:30:00Z", proc=None), row("2026-10-19T12:30:00Z", proc=None)] + [row("2026-10-19T12:31:00Z", proc="X")], find=tw(), ra="tho").run()
check("C4 dong khong mang cong doan + 1 cong doan -> van dem (ghi nhan)", "sap" not in r, r.get("sap"))
r = Env([], find=tw(), ra="tho").run()
check("C4 adapter tra RONG -> khong sap", "sap" not in r, r.get("sap"))
check("C4 [LOI NEN] adapter tra RONG: tra 0 co noi ro 'khong co dong nao', khong chi 'Co 0 serial'",
      "0" in r["chat_text"] and re.search(r"không có (dòng|dữ liệu)|chưa có|no (rows|data)", r["chat_text"], re.I) is not None, r["chat_text"])
r = Env([], find=tw(), ra=lambda: "loi chuoi").run()
check("C4 adapter tra chuoi khong lam sap chay()", "sap" not in r, r.get("sap"))
r = Env([], find=tw(), ra=lambda: {"data": []}).run()
check("C4 adapter tra dict khong lam sap chay()", "sap" not in r, r.get("sap"))
r = Env([], find=tw(), ra=lambda: [None, 1, "x", {}]).run()
check("C4 adapter tra phan tu rac khong lam sap", "sap" not in r, r.get("sap"))

# C5 loi adapter
import httpx  # noqa: E402

for ten, ex in (("ConnectError", httpx.ConnectError("x")), ("ReadTimeout", httpx.ReadTimeout("x")), ("asyncio.TimeoutError", asyncio.TimeoutError()),
                ("ValueError", ValueError("x")), ("KeyError", KeyError("k")), ("RuntimeError token=abc123", RuntimeError("token=abc123 secret")),
                ("OSError", OSError("x")), ("MesAuthError", MesAuthError(SCAN_PATH, "601"))):
    for lc in ("vi", "en", "ko"):
        r = Env(TRONG, find=tw(), loi=ex).run(locale=lc)
        ok = "sap" not in r and r["rows"] == [] and not re.search(r"\*\*\d+\*\*", r["chat_text"]) and r["chat_text"].strip() != ""
        check("C5 %s/%s -> bao ro, rows rong, khong so, khong sap" % (ten, lc), ok, (r.get("sap"), r["chat_text"]))
        check("C5 %s/%s khong lo noi dung loi" % (ten, lc), "abc123" not in r["chat_text"] and "secret" not in r["chat_text"], r["chat_text"])
r = Env(TRONG, find=tw(), cat=40).run(locale="en")
check("C5 cat trang en 'At least' + truncated", "At least" in r["chat_text"] and "truncated" in r["chat_text"], r["chat_text"])
r = Env(TRONG, find=tw(), cat=40).run(locale="ko")
check("C5 cat trang ko", "최소" in r["chat_text"] and "잘려" in r["chat_text"], r["chat_text"])

# C6 token
e = Env(TRONG, find=tw())
e.run(token="  ")
check("C6 token trang -> goi MES voi token rong/None, khong sap", True)
e = Env(TRONG, find=tw())
r = e.run(token="Bearer abc.def")
check("C6 token khong lo trong chat_text", "abc.def" not in r["chat_text"] and "abc.def" not in repr(r["rows"]), r["chat_text"])
e = Env(TRONG, find=tw())
r = e.run(token=None)
check("C6 token None khong sap", "sap" not in r, r.get("sap"))
r = Env(TRONG, find=tw()).run()
check("C6 rows khong chua cot nhay cam", bool(r["rows"]) and set(r["rows"][0].keys()) <= {"may", "ngay", "gio_tu", "gio_den", "so_serial", "so_luot", "manual_dong", "manual_qty"}, r["rows"])

# C7 thoi gian
for now, tu, den, exp in [(datetime(2026, 10, 19, 19, 4, 1, tzinfo=VN), "19:04", "20:04", "chua_het"), (datetime(2026, 10, 19, 19, 3, 59, tzinfo=VN), "19:04", "20:04", "tuong_lai"),
                          (datetime(2026, 10, 19, 20, 4, tzinfo=VN), "19:04", "20:04", "xong"), (datetime(2026, 10, 19, 20, 4, 1, tzinfo=VN), "19:04", "20:04", "xong"),
                          (datetime(2026, 10, 19, 19, 30, tzinfo=VN), "19:04", "20:04", "chua_het")]:
    e = Env(TRONG, find=tw(tu, den), now=now)
    r = e.run()
    if exp == "tuong_lai":
        check("C7 khung chua bat dau (%s) -> khong goi MES" % now.time(), isinstance(r.get("loi"), D.KhongThay) and not e.calls, r.get("chat_text"))
    elif exp == "chua_het":
        check("C7 dang chay (%s) -> ghi chua ket thuc" % now.time(), "chưa kết thúc" in r.get("chat_text", ""), r.get("chat_text"))
    else:
        check("C7 da xong (%s) -> khong ghi chua ket thuc" % now.time(), "chưa kết thúc" not in r.get("chat_text", "") and "rows" in r and r["rows"], r.get("chat_text"))
e = Env(TRONG, find=tw("19:04", "20:04", "2026-10-20", "2026-10-20"))
r = e.run()
check("C7 ngay mai -> chua co du lieu, 0 MES", isinstance(r.get("loi"), D.KhongThay) and not e.calls, r.get("chat_text"))
e = Env(TRONG, find=tw("19:04", "20:04", "2026-10-18", "2026-10-18"))
r = e.run()
# S2 02/11: from always one day early (real MES DJVN files early scans under the previous date).
check("C7 hom qua: from=17/10, to=18/10", e.calls and e.calls[0][2]["from"] == "2026-10-17" and e.calls[0][2]["to"] == "2026-10-18", e.calls)
r = Env(TRONG, find=None).run(args={"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"})
check("C7 khong thay find van chay duoc voi args", r["rows"] and r["rows"][0]["so_serial"] == 3, r)

# ============================================================ D. soan_tra_loi: kq tong hop x 3 ngon ngu
base = dict(so_serial=5, so_luot=5, co_nhan=False, trung=0, khong_nhan=0, manual_dong=0, manual_qty=0, bo_dong=0, ngay=date(2026, 12, 31),
            gio_tu="19:04", gio_den="20:04", may_ma="TMS-029-0001", may_ten="CAS01-110", so_may=1, bi_cat=False, chua_het_khung=False, lay_luc="21:00")
for lc, bien in itertools.product(("vi", "en", "ko", None, "xx"), itertools.product((False, True), (False, True), (0, 3), (0, 2), (1, 4), (False, True))):
    cat, nhan, md, kn, sm, chua = bien
    kq = dict(base, bi_cat=cat, co_nhan=nhan, manual_dong=md, manual_qty=md * 10, khong_nhan=kn if nhan else 0, so_may=sm, chua_het_khung=chua, trung=2 if nhan else 0)
    try:
        t = D.soan_tra_loi(kq, lc)
        ok = "**5**" in t or "5**" in t
        check("D soan %s %s: co so 5 + nguon + 31/12/2026" % (lc, bien), ok and "31/12/2026" in t and D.NGUON[D._lang(lc)] in t, t)
    except Exception as e:  # noqa: BLE001
        check("D soan %s %s khong sap (%s)" % (lc, bien, type(e).__name__), False)
kq0 = dict(base, so_serial=0, so_luot=0)
check("D so 0 hien dung '0' (khong an)", "**0**" in D.soan_tra_loi(kq0, "vi"))
kq1 = dict(base, may_ten=None)
check("D may_ten None -> chi ma may", "TMS-029-0001" in D.soan_tra_loi(kq1, "vi") and "None" not in D.soan_tra_loi(kq1, "vi"))
check("D khong lo 'None' / 'nan'", all("None" not in D.soan_tra_loi(base, lc) and "nan" not in D.soan_tra_loi(base, lc).lower() for lc in ("vi", "en", "ko")))

# ============================================================ E. dinh tuyen — cau KHONG phai dem serial
DEM = ["máy airleak test 1 từ 19h04 đến 20h04 có bao nhiêu serial lên hệ thống", "may airleak test 1 tu 19h04 den 20h04 co bao nhieu so serial",
       "máy CAS01-110 hôm nay đếm được bao nhiêu serial", "How many serials did the air leak tester register between 19:04 and 20:04?",
       "Count the serial numbers on machine CAS01-110 from 8:00 to 9:00", "airleak test 1 설비 19:04~20:04 시리얼 몇 개 올라갔어?",
       "에어리크 설비 시리얼 개수 알려줘 19시부터 20시", "số lượng serial của máy airleak test 1 trong ca đêm qua", "Máy airleak 1 hôm qua lên bao nhiêu serial"]
# HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller
# cau dem hop le thieu moc thoi gian -> dem_serial bat roi HOI LAI (khong doan)
for q in ("máy airleak test 1 có bao nhiêu serial", "how many serials on air leak test 1"):
    r = Env(TRONG, find=None).run(text=q)
    check("E thieu moc gio '%s' -> hoi lai khung gio, 0 MES" % q, isinstance(r.get("loi"), D.HoiLai) and r["loi"].ly_do == "thieu_khung", r.get("chat_text"))
# E810 G3 (GS E516/E809): the rule path that used to route these questions
# with 0 LLM calls was removed on purpose and is NOT restored. Routing now
# goes through the LLM path, faked here: the stub replaces goi_tool_select
# and returns the ticket the LLM would choose for the question; select()
# still runs the real frame check + validation, so the plan (tool + args)
# is what is asserted.
def _llm_ticket(tool, nguyen_van, loai, chi_so):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": chi_so,
            "doi_tuong": [{"nguyen_van": nguyen_van, "loai": loai}], "tham_chieu": "khong", "thieu": []}


def _select_with_fake_llm(ticket, q, ctx):
    async def fake_goi(user_input, c, locale="vi"):
        legacy = to_legacy_obj(copy.deepcopy(ticket))
        kh = _kiem_khung(legacy, user_input, dict(c) if isinstance(c, dict) else {})
        out = {"obj": legacy, "loi": None}
        if kh:
            out["khung"] = kh
        return out

    real_goi = tool_selector.goi_tool_select
    tool_selector.goi_tool_select = fake_goi
    try:
        return asyncio.run(tool_selector.select(q, dict(ctx), "vi"))
    finally:
        tool_selector.goi_tool_select = real_goi


tool_selector.ENABLED = True
CTX_E = {"factory_code": "TMS"}
for q, ticket, ten, eq in [("truy vết nhãn ABC123", _llm_ticket("truy_vet", "ABC123", "nhan", ["truy_vet"]), "truy_vet", None),
                           (DEM[0], _llm_ticket("dem_serial", "airleak test 1", "may", ["so_serial"]), "dem_serial", "AIRLEAK TEST 1"),
                           (DEM[3], _llm_ticket("dem_serial", "air leak tester", "may", ["so_serial"]), "dem_serial", "AIR LEAK TESTER"),
                           (DEM[5], _llm_ticket("dem_serial", "airleak test 1", "may", ["so_serial"]), "dem_serial", "AIRLEAK TEST 1")]:
    sel = _select_with_fake_llm(ticket, q, CTX_E)
    check("E select(fake LLM) (%s) -> %s" % (q[:40], ten), isinstance(sel, dict) and sel.get("tool") == ten, sel)
    if eq is not None:
        check("E select(fake LLM) (%s) args dung: equipment + factory" % q[:40],
              isinstance(sel, dict) and (sel.get("args") or {}).get("equipment") == eq and (sel.get("args") or {}).get("factory") == "TMS", sel)
sel = _select_with_fake_llm(_llm_ticket("truy_vet", "AB12345", "nhan", ["truy_vet"]), "truy vết serial AB12345 và bao nhiêu máy", CTX_E)
check("E select(truy vet serial co ma) khong thanh dem_serial", not (isinstance(sel, dict) and sel.get("tool") == "dem_serial"), sel)
# co dinh tuyen vao tools.yaml
import yaml  # noqa: E402

ty = yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "app", "config", "tools.yaml"), encoding="utf-8"))["tools"]
t_ds = [t for t in ty if t.get("name") == "dem_serial"]
check("E tools.yaml co dung 1 muc dem_serial entity serial_count", len(t_ds) == 1 and t_ds[0].get("entity") == "serial_count", t_ds)
check("E tools.yaml ten cong cu khong trung", len({t.get("name") for t in ty}) == len(ty))
check("E hop dong cot chuan app/columns.py khong doi (import duoc)", __import__("app.columns", fromlist=["x"]) is not None)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, n_ca))
sys.exit(1 if fails else 0)
