# -*- coding: utf-8 -*-
"""MUSE-C18 v2 tester S3: ca pha theo lop cho dem_serial_service._gio_vn/_nhan/dem (thuan, offline, 0 Groq/MES)."""
import os
import sys
import time
from datetime import date, datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.adapters import dem_serial_service as ds

fails = 0
total = 0
NG = date(2026, 10, 19)


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


def dem(rows, tu="19:00", den="20:00"):
    return ds.dem(rows, NG, tu, den)


def R(t, q=1, **kw):
    d = {"productionTime": t, "serialQty": q}
    d.update(kw)
    return d


# --- _gio_vn: dinh dang khong hop le -> None (khong nem loi)
for v in ["7h", "07:00", "2026-10-19", "2026-10-19 7:5", "2026-10-19T24:00:00Z", "2026-10-19T12:00:60Z",
          "2026-02-30T12:00:00Z", "2026-13-01T00:00:00Z", "２０２６-10-19T12:00:00Z", "2026-10-19t12:00:00Z",
          "2026-10-19T12:00:00.Z", "2026-10-19T12:00.5Z", "2026-10-19T12:00:00+24:00", "2026-10-19T12:00:00+07:60",
          "0001-01-01T00:00:00+23:59", "9999-12-31T23:59:59-23:59", "@@", "", "   ", None, 12345, 1.5, True,
          ["x"], {"a": 1}, b"2026-10-19T12:00:00Z", datetime(2026, 10, 19, 12), date(2026, 10, 19)]:
    try:
        r = ds._gio_vn(v)
    except Exception as e:
        check("_gio_vn khong nem loi %r" % (v,), False, repr(e))
        continue
    check("_gio_vn(%r) -> None" % (v,), r is None, r)

# --- _gio_vn: hop le
H = lambda s: ds._gio_vn(s)
check("23:59:59Z -> 06:59:59 VN ngay sau", H("2026-10-19T23:59:59Z").strftime("%Y-%m-%d %H:%M:%S") == "2026-10-20 06:59:59")
check("khong mui gio = UTC", H("2026-10-19 12:00:00").hour == 19)
check("+07:00 giu nguyen", H("2026-10-19T12:00:00+07:00").hour == 12)
check("+0700 giu nguyen", H("2026-10-19T12:00:00+0700").hour == 12)
check("-05:00 -> +12h VN", H("2026-10-19T12:00:00-05:00").strftime("%d %H") == "20 00")
check("31/12 UTC 17:00 -> 01/01 VN", H("2026-12-31T17:00:00Z").strftime("%Y-%m-%d %H") == "2027-01-01 00")
check("31/12 UTC 16:59:59 -> 31/12 VN", H("2026-12-31T16:59:59Z").strftime("%Y-%m-%d") == "2026-12-31")
check("29/02 nam nhuan", H("2028-02-29T00:00:00Z") is not None)
check("29/02 nam khong nhuan", H("2027-02-29T00:00:00Z") is None)
check("gio:phut khong giay", H("2026-10-19T12:00Z").minute == 0)
check("phan thap phan dai 9 so cat", H("2026-10-19T12:00:00.123456789Z").microsecond == 123456)
check("ky tu rac sau Z", H("2026-10-19T12:00:00Zjunk") is None)
check("rac truoc", H("x2026-10-19T12:00:00Z") is None)
check("xuong dong giua", H("2026-10-19\nT12:00:00Z") is None)
check("tab thay T", H("2026-10-19\t12:00:00Z") is None)
check("khoang trang bao quanh duoc cat", H("  2026-10-19T12:00:00Z  ") is not None)

# --- dem: ranh gioi khung [tu, den)
rows = [R("2026-10-19T12:00:00Z"), R("2026-10-19T12:59:59Z"), R("2026-10-19T13:00:00Z"), R("2026-10-19T11:59:59Z")]
k = dem(rows, "19:00", "20:00")
check("bien: 19:00:00 vao, 19:59:59 vao, 20:00:00 ra, 18:59:59 ra", k["so_luot"] == 2 and k["bo_dong"] == 0, k)
# dong chi ngay / rac: bo_dong, khong dem, ke ca khung ca ngay
junk = [R("2026-10-19"), R("07:00"), R(None), R(""), R(12345), R("rac"), R(datetime(2026, 10, 19, 12)), "xx", None, 5]
k = dem(junk + [R("2026-10-19T12:00:00Z")], "00:00", "23:59")
check("khung ca ngay + dong khong giờ: chi dem dong hop le", k["so_luot"] == 1, k)
check("bo_dong dem du 7 dong khong doc duoc (dict)", k["bo_dong"] == 7, k)
check("phan tu khong phai dict khong vao bo_dong", k["bo_dong"] == 7, k)
# ngoai khung + serialQty xau: khong tinh bo_dong
k = dem([R("2026-10-19T05:00:00Z", q="x")], "19:00", "20:00")
check("dong ngoai khung qty xau: khong dem, khong bo_dong", k["so_luot"] == 0 and k["bo_dong"] == 0, k)
k = dem([R("2026-10-19T12:30:00Z", q="x"), R("2026-10-19T12:30:00Z", q=-1), R("2026-10-19T12:30:00Z", q=0),
         R("2026-10-19T12:30:00Z", q=None), R("2026-10-19T12:30:00Z", q=float("nan")), R("2026-10-19T12:30:00Z", q=True)],
        "19:00", "20:00")
check("trong khung qty xau/am/0/None/nan -> bo_dong", k["bo_dong"] >= 5 and k["manual_dong"] == 0, k)
# manual
k = dem([R("2026-10-19T12:30:00Z", q=5)], "19:00", "20:00")
check("qty>1 -> manual", k["manual_dong"] == 1 and k["manual_qty"] == 5 and k["so_luot"] == 0, k)
# khung rong / sai
for tu, den in [("19:00", "19:00"), ("20:00", "19:00")]:
    k = dem([R("2026-10-19T12:30:00Z")], tu, den)
    check("khung rong/dao %s-%s -> 0, khong loi" % (tu, den), k["so_luot"] == 0, k)
for v in [[], None, "", 0, {}, ()]:
    try:
        k = dem(v, "19:00", "20:00")
        check("rows %r rong" % (v,), k["so_serial"] == 0 and k["bo_dong"] == 0, k)
    except Exception as e:
        check("rows %r khong nem loi" % (v,), False, repr(e))

# --- _nhan
N = ds._nhan
check("nhan bool -> ''", N(True) == "" and N(False) == "")
check("nhan None -> ''", N(None) == "")
check("nhan int", N(12) == "12" and N(0) == "0" and N(-3) == "-3")
check("nhan float nguyen = int", N(12.0) == "12" and N(12.5) == "12.5")
check("nhan float nan/inf -> ''", N(float("nan")) == "" and N(float("inf")) == "" and N(-float("inf")) == "")
check("nhan Cc/Cf bi bo", N("A\x00B​C﻿") == "ABC", repr(N("A\x00B​C﻿")))
check("nhan chi Cc/Cf -> ''", N("\x00​ \t") == "")
check("nhan khoang trang cat", N("  S1 ") == "S1")
check("nhan bytes/list/dict -> ''", N(b"x") == "" and N(["a"]) == "" and N({"a": 1}) == "")
check("nhan int khong lo 10**5000", isinstance(N(10 ** 5000), str))
check("nhan chu hoa/thuong giu nguyen (khong gop)", N("ab") != N("AB"))
# dem voi nhan: 12 / 12.0 / "12" / " 12 " / "1​2" cung mot nhan
rows = [R("2026-10-19T12:10:00Z", serialNo=v) for v in (12, 12.0, "12", " 12 ", "1​2")]
k = dem(rows)
check("5 dong cung nhan 12 -> so_serial 1, trung 4", k["so_serial"] == 1 and k["trung"] == 4 and k["so_luot"] == 5, k)
rows = [R("2026-10-19T12:10:00Z", serialNo=True), R("2026-10-19T12:10:00Z", serialNo=float("nan")),
        R("2026-10-19T12:10:00Z", serialNo="A"), R("2026-10-19T12:10:00Z", serialNo="​")]
k = dem(rows)
check("nhan bool/nan/Cf -> khong nhan; co 1 nhan A", k["co_nhan"] and k["khong_nhan"] == 3 and k["so_serial"] == 4, k)
# truong nhan thu hai khi truong dau rong/bool
k = dem([R("2026-10-19T12:10:00Z", serialNo=True, serialLabelNo="L1")])
check("serialNo bool -> roi sang serialLabelNo", k["co_nhan"] and k["khong_nhan"] == 0, k)

# --- hieu nang
big = [R("2026-10-19T12:%02d:%02dZ" % (i // 60 % 60, i % 60), serialNo=str(i % 5000)) for i in range(100000)]
big += [R("rac")] * 1000
t0 = time.process_time()
k = dem(big, "00:00", "23:59")
dt = time.process_time() - t0
check("100k dong < 1 s (%.2fs)" % dt, dt < 1.0, dt)
check("100k dong: dem dung", k["so_luot"] == 100000 and k["so_serial"] == 5000 and k["bo_dong"] == 1000, k)
t0 = time.process_time()
dem([R("2026-10-19T12:00:00Z" + "9" * 10 ** 5)] * 100, "19:00", "20:00")
check("chuoi gio dai 100k ky tu khong bung regex < 1 s", time.process_time() - t0 < 1.0)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
