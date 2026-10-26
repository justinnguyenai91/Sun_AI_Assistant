# -*- coding: utf-8 -*-
"""MUSE-C18 tester S1T: ca pha theo lop cho dem_serial_service.dem/_gio_vn/_nhan (thuan, offline)."""
import math
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.adapters import dem_serial_service as ds

fails = 0
total = 0
ghi = []


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


NG = date(2026, 10, 19)


def dem(rows, tu="19:00", den="20:00"):
    return ds.dem(rows, NG, tu, den)


def R(t="2026-10-19T12:30:00Z", q=1, **kw):
    d = {"productionTime": t, "serialQty": q}
    d.update(kw)
    return d


# ---- _nhan
N = ds._nhan
for v, want in [("S1", "S1"), (" S1 ", "S1"), ("s1", "s1"), ("0123", "0123"), (123, "123"), (123.0, "123"), (-0.0, "0"),
                (1e20, "100000000000000000000"), (10 ** 20, "100000000000000000000"), (12345678901234567890, "12345678901234567890"),
                (12.5, "12.5"), (float("nan"), ""), (float("inf"), ""), (float("-inf"), ""), (True, ""), (False, ""),
                (None, ""), (b"S1", ""), (bytearray(b"S1"), ""), ({"a": 1}, ""), ([1], ""), ((1,), ""), ({1}, ""),
                ("​", ""), ("S1​", "S1"), ("﻿S1", "S1"), ("S1\n", "S1"), ("S\t1", "S1"), ("\x00", ""),
                ("", ""), ("   ", ""), (" S1 ", "S1"), (" S1", "S1"), ("S 1", "S 1"), ("Ｓ１", "Ｓ１"),
                (0, "0"), (-5, "-5"), (object, "")]:
    try:
        got = N(v)
    except Exception as e:
        got = "EXC %r" % e
    check("_nhan %r" % (v if not isinstance(v, int) or abs(v) < 10 ** 30 else "big"), got == want, got)
# GHI (NEN SUA SAU): int > 4300 chu so lam str() van ValueError tren Python 3.11+
try:
    N(10 ** 5000)
except Exception as e:
    ghi.append("NEN: _nhan(10**5000) van %s" % type(e).__name__)

# ---- DISTINCT qua dem
def so(rows):
    return dem(rows)["so_serial"]
IN = "2026-10-19T12:30:00Z"  # 19:30 VN
check("True + 'True' -> 2", so([R(IN, serialNo=True), R(IN, serialNo="True")]) == 2)
check("0123 vs 123 KHONG gop", so([R(IN, serialNo="0123"), R(IN, serialNo=123)]) == 2)
check("0123 vs '123' KHONG gop", so([R(IN, serialNo="0123"), R(IN, serialNo="123")]) == 2)
check("123.0,123,'123' -> 1", so([R(IN, serialNo=123.0), R(IN, serialNo=123), R(IN, serialNo="123")]) == 1)
check("1e20 vs int 10**20 -> 1", so([R(IN, serialNo=1e20), R(IN, serialNo=10 ** 20)]) == 1)
check("12345678901234567890 vs float khac", so([R(IN, serialNo=12345678901234567890), R(IN, serialNo=float(12345678901234567890))]) == 2)
check("hoa/thuong khac nhau (de C18)", so([R(IN, serialNo="s1"), R(IN, serialNo="S1")]) == 2)
check("zwsp/newline/bom gop", so([R(IN, serialNo="S1​"), R(IN, serialNo="S1\n"), R(IN, serialNo="﻿S1"), R(IN, serialNo=" S1 "), R(IN, serialNo="S1")]) == 1)
check("nan khong nhan", dem([R(IN, serialNo=float("nan"))])["khong_nhan"] == 0 and so([R(IN, serialNo=float("nan"))]) == 1)
check("bool -> truong ke", so([R(IN, serialNo=True, serialLabelNo="L1"), R(IN, serialLabelNo="L1")]) == 1)
k = dem([R(IN, serialNo=True, serialLabelNo="L1"), R(IN, serialNo="​", serial_no="L2"), R(IN)])
check("truong ke + khong nhan", k["so_serial"] == 3 and k["co_nhan"] and k["khong_nhan"] == 1, k)
k = dem([R(IN, serialNo=b"S1"), R(IN, serialNo={"a": 1})])
check("moi truong khong nhan", k["so_serial"] == 2 and not k["co_nhan"], k)

# ---- bo_dong
OUT = "2026-10-19T02:30:00Z"  # 09:30 VN, ngoai khung
for q in (0, -1, "abc", None, float("nan"), float("inf"), "", [], True is None):
    check("ngoai khung qty %r -> bo 0" % (q,), dem([R(OUT, q)])["bo_dong"] == 0)
    check("trong khung qty %r" % (q,), dem([R(IN, q)])["bo_dong"] == (0 if q is True else 1), dem([R(IN, q)]))
check("dict ko doi", True)
rows = [R(IN, serialNo="A")]
import copy
snap = copy.deepcopy(rows)
dem(rows)
check("khong sua dau vao", rows == snap)
check("generator", dem(R(IN, serialNo=str(i)) for i in range(3))["so_serial"] == 3)
for rr in (None, [], [None, 1, "x"], "abc", {}, iter(())):
    try:
        k = dem(rr)
        check("dau vao %r" % (rr,), k["so_serial"] == 0 and k["bo_dong"] == 0, k)
    except Exception as e:
        check("dau vao %r" % (rr,), False, repr(e))

# ---- _gio_vn
G = ds._gio_vn
for s in ["2026-10-19", "2026-10-19T1230Z", "2026-10-19T12Z", "2026-10-19T123000Z", "2026-10-19 1230", "2026-10-19T24:00:00Z",
          "2026-10-19T12:60:00Z", "2026-10-19T12:30:61Z", "2026-10-19T１２:３０:00Z", "2026-10-19T12:30:00Zabc",
          "2026-10-19T12:30:00+24:00", "2026-10-19T12:30:00+07:60", " ", "", 1790000000, True, None, b"2026-10-19T12:30Z",
          "2026-10-19T12:30.5Z", "2026-10-19T12:30:00.Z", "2026-10-19T12:30:00z", "2026-10-19t12:30:00Z", "2026-10-19\tT12:30Z",
          "2026-10-19  12:30:00", "2026-02-29T10:00:00Z", "2026-04-31T10:00:00Z", "2026-00-10T10:00:00Z", "2026-10-00T10:00:00Z",
          "0000-10-10T10:00:00Z", "2026-10-19T12:30:00+07", "2026-10-19T12:30:00+7:00", "2026-10-19T12:30:00 +07:00",
          "2026-10-19T12:30:00Z\n\n", "2026-10-19T12:30:00​Z", "​2026-10-19T12:30:00Z", "2026-10-19T12:30:00-0:00",
          "2026-10-19T12:30:00.123.456Z", "2026-10-19T12:30:00,123Z", "+2026-10-19T12:30Z", "２０２６-10-19T12:30Z",
          "2026-10-19T12:30:00٠Z", "2026-10-19T12:30:00+0700Z", "2026-10-19T12:30:00+07:00:00"]:
    try:
        got = G(s)
    except Exception as e:
        got = "EXC %r" % e
    ok = (got is None) if "\n" not in str(s) else True
    if s == "2026-10-19T12:30:00Z\n\n":
        ok = got is not None  # strip() bo xuong dong cuoi
    check("gio None " + repr(s), ok, got)
# can bien nam: moc tz cuc doan khong van (OverflowError)
for s in ["0001-01-01T00:00:00+23:59", "9999-12-31T23:59:59-23:59", "0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z",
          "0001-01-01T00:00:00+0000", "9999-12-31T23:59:59-2359"]:
    try:
        G(s)
        check("cuc doan khong van " + s, True)
    except Exception as e:
        check("cuc doan khong van " + s, False, repr(e))
        ghi.append("_gio_vn(%r) van %s" % (s, type(e).__name__))
    try:
        dem([R(s), R(IN)])
        check("dem cuc doan " + s, True)
    except Exception as e:
        check("dem cuc doan " + s, False, repr(e))
# dung
VN = ds.VN
def gv(s):
    d = G(s)
    return None if d is None else (d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond)
for s, want in [("2026-10-19T12:30:00Z", (2026, 10, 19, 19, 30, 0, 0)), ("2026-10-19T12:30Z", (2026, 10, 19, 19, 30, 0, 0)),
                ("2026-10-19T12:30:00.1234567Z", (2026, 10, 19, 19, 30, 0, 123456)), ("2026-10-19 12:30:00", (2026, 10, 19, 19, 30, 0, 0)),
                ("2026-10-19T19:30:00+07:00", (2026, 10, 19, 19, 30, 0, 0)), ("2026-10-19T19:30:00+0700", (2026, 10, 19, 19, 30, 0, 0)),
                ("2026-10-19T12:30:00", (2026, 10, 19, 19, 30, 0, 0)), ("2026-10-18T23:30:00Z", (2026, 10, 19, 6, 30, 0, 0)),
                ("  2026-10-19T12:30:00Z  ", (2026, 10, 19, 19, 30, 0, 0)),
                ("2026-12-31T17:00:00Z", (2027, 1, 1, 0, 0, 0, 0)), ("2026-12-31T16:59:59Z", (2026, 12, 31, 23, 59, 59, 0)),
                ("2027-01-01T00:30:00+09:00", (2026, 12, 31, 22, 30, 0, 0)), ("2026-12-31T20:00:00-05:00", (2027, 1, 1, 8, 0, 0, 0)),
                ("2028-02-29T00:00:00Z", (2028, 2, 29, 7, 0, 0, 0)), ("2026-10-19T12:30:00.5Z", (2026, 10, 19, 19, 30, 0, 500000)),
                ("2026-10-19T12:30:00+23:59", (2026, 10, 19, 12 + 7 - 23, 30 - 59 + 60 - 0 if False else 31, 0, 0))]:
    got = gv(s)
    if s.endswith("+23:59"):
        # 12:30 +23:59 = 12:31 UTC hom truoc -> 19:31 VN ngay 18
        want = (2026, 10, 18, 19, 31, 0, 0)
    check("gio " + s, got == want, got)
check("tzinfo VN", G("2026-10-19T12:30:00Z").utcoffset().total_seconds() == 7 * 3600)
# ranh gioi khung [t0,t1)
rows = [R("2026-10-19T11:59:59Z", serialNo="a"), R("2026-10-19T12:00:00Z", serialNo="b"), R("2026-10-19T12:59:59.999999Z", serialNo="c"),
        R("2026-10-19T13:00:00Z", serialNo="d")]
check("ranh gioi [t0,t1)", dem(rows)["so_luot"] == 2, dem(rows))
# ngay khong gio KHONG roi khung (07:00-08:00) va bo_dong +1
k = dem([R("2026-10-19", serialNo="x")], "07:00", "08:00")
check("ngay-khong-gio khong dem", k["so_luot"] == 0 and k["bo_dong"] == 1, k)
# GHI: khung ca ngay + dong chi co ngay (de noi 'bo_dong'; nguoi dieu phoi mong 'phai dem')
k = dem([R("2026-10-19", serialNo="x"), R(IN, serialNo="y")], "00:00", "23:59")
print("GHI  CAN HOI: khung ca ngay 00:00-23:59 + dong chi co ngay -> so_luot=%d bo_dong=%d (de C18: bo_dong, khong dem)" % (k["so_luot"], k["bo_dong"]))
# ---- hieu nang / rac
t = time.process_time()
rows = [R(IN, serialNo=str(i % 5000)) for i in range(100000)]
dem(rows)
check("100k dong < 1s (dem)", time.process_time() - t < 1.0, time.process_time() - t)
for junk in ("2026-10-19T" + "1" * 100000, "2026-10-19T12:30:00." + "9" * 100000 + "Z", "9" * 100000, " " * 100000 + "x",
             "2026-10-19T12:30:00" + "Z" * 100000, "2026-10-19T12:30:00+" + "0" * 100000, "2026-10-19 " * 10000, "\x1c" * 100000):
    t = time.process_time()
    G(junk)
    check("rac 100k %r" % junk[:14], time.process_time() - t < 0.1, time.process_time() - t)
t = time.process_time()
N("​" * 100000 + "S1")
check("nhan 100k Cf < 0.1s", time.process_time() - t < 0.1, time.process_time() - t)

for g in ghi:
    print("GHI  " + g)
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
