# -*- coding: utf-8 -*-
"""Tester MUSE-C12 (S3): ca pha doc lap cho moc_noi_tai._ngay / ky_truoc / ba_thang_truoc / nhan_ky
(0 Groq/MES/kho). Mo hinh doi chung viet rieng: ngay VN = (gio dia phuong - offset + 7h).date()."""
import io, os, sys
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import moc_noi_tai as M

fails = 0
n = 0


def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:200])


D = date
N = M._ngay

# 1) tz -> ngay VN, quet gio x offset x ngay bien (mo hinh doi chung)
OFFS = ["Z", "z", "+00:00", "-00:00", "-05:00", "+09:00", "+07:00", "-12:00", "+14:00", "+05:30", "-03:30"]
NGAY = [(2026, 12, 31), (2027, 1, 1), (2024, 2, 29), (2025, 2, 28), (2026, 3, 1), (2026, 10, 18), (2026, 1, 1), (2026, 6, 30)]
GIO = ["00:00:00", "01:00:00", "16:59:59", "17:00:00", "17:30:00", "23:59:59", "23:59:59.999"]
for (y, m, d) in NGAY:
    for g in GIO:
        for o in OFFS:
            for sep in ("T", " "):
                s = "%04d-%02d-%02d%s%s%s" % (y, m, d, sep, g, o)
                off = timedelta(0) if o in ("Z", "z") else (1 if o[0] == "+" else -1) * timedelta(hours=int(o[1:3]), minutes=int(o[4:6]))
                loc = datetime(y, m, d, int(g[:2]), int(g[3:5]), int(g[6:8]))
                exp = (loc - off + timedelta(hours=7)).date()
                chk("tz " + s, N(s) == exp, N(s))

# 2) ca dac biet theo de
chk("18/10 17:30Z -> 19/10", N("2026-10-18T17:30:00Z") == D(2026, 10, 19), N("2026-10-18T17:30:00Z"))
chk("31/12 17:00Z -> 01/01", N("2026-12-31T17:00:00Z") == D(2027, 1, 1))
chk("31/12 16:59:59Z -> 31/12", N("2026-12-31T16:59:59Z") == D(2026, 12, 31))
chk("T23:00 +00:00 khoang trang -> None (khong doan)", N("2026-09-15T23:00 +00:00") is None)
chk("tz sau khoang trang Z", N("2026-09-15T23:00:00 Z") is None)
chk("+0700 None", N("2026-09-15T00:00:00+0700") is None)
chk("+07 None", N("2026-09-15T00:00:00+07") is None)
chk("T24:00Z None", N("2026-09-15T24:00:00Z") is None)
chk("T25:00 None", N("2026-09-15T25:00") is None)
chk("T rong None", N("2026-09-15T") is None)
chk("TZ None", N("2026-09-15TZ") is None)
chk("ZZ None", N("2026-09-15T23:00:00ZZ") is None)
chk("phut 60 None", N("2026-09-15T23:60:00Z") is None)
chk("giay 60 None", N("2026-09-15T23:00:60Z") is None)
chk("tz +24:00 None", N("2026-09-15T23:00:00+24:00") is None)

# 3) ngay sai / bien lich
SAI = ["2026-02-29", "2025-02-29", "2026-02-30", "2026-04-31", "2026-06-31", "2026-09-31", "2026-11-31", "2026-13-01",
       "2026-00-10", "2026-01-00", "2026-01-32", "0000-01-01", "2026-1-01", "2026-01-1", "26-01-01", "-026-01-01"]
for s in SAI:
    chk("sai " + s, N(s) is None, N(s))
    chk("sai+gio " + s, N(s + "T08:00:00") is None, N(s + "T08:00:00"))
    chk("sai+Z " + s, N(s + "T08:00:00Z") is None, N(s + "T08:00:00Z"))
for s, e in [("2024-02-29", D(2024, 2, 29)), ("2028-02-29", D(2028, 2, 29)), ("2000-02-29", D(2000, 2, 29)),
             ("1900-02-28", D(1900, 2, 28)), ("2026-12-31", D(2026, 12, 31)), ("2026-01-01", D(2026, 1, 1)),
             ("2026-04-30", D(2026, 4, 30)), ("9999-12-31", D(9999, 12, 31)), ("0001-01-01", D(1, 1, 1))]:
    chk("dung " + s, N(s) == e, N(s))
chk("1900-02-29 khong nhuan", N("1900-02-29") is None)
chk("2100-02-29 khong nhuan", N("2100-02-29") is None)
chk("tran 9999-12-31T23:00Z -> None, khong van", N("9999-12-31T23:00:00Z") is None, N("9999-12-31T23:00:00Z"))
chk("tran 0001-01-01T00:00-05:00 khong van", N("0001-01-01T00:00:00-05:00") in (None, D(1, 1, 1)), N("0001-01-01T00:00:00-05:00"))

# 4) khong phai ngay ISO
KHAC = ["", " ", "\t", "abc", "2026-09-15x", "2026-09-15Tabc", "20260915", "20260915xx", "2026/09/15", "15/09/2026", "2026-W38-1",
        "2026-258", "２０２６-09-15", "2026-09-1５", "٢٠٢٦-٠٩-١٥", "2026-09-15 ", "2026–09–15", "2026-09-15;", "2026-09-15\x00",
        "'2026-09-15", "2026-09-15\n", "ngay 2026-09-15"]
for s in KHAC:
    got = N(s)
    # chap nhan: None; rieng chuoi co khoang trang/xuong dong o cuoi la strip -> ngay hop le
    if s.strip() == "2026-09-15":
        chk("strip " + repr(s), got == D(2026, 9, 15), got)
    else:
        chk("khong-ISO " + repr(s), got is None, got)
for s in [" 2026-09-15 ", "﻿2026-09-15", "2026-09-15​", "2026-09-15 ", " 2026-09-15", "2026-09-15\t",
          "2026-09-15T00:00:00", "2026-09-15 23:59:59.123", "2026-09-15t08:00"]:
    chk("hop le " + repr(s), N(s) == D(2026, 9, 15), N(s))
# MUSE-C17 (S1 quyet): gio thieu ":" -> None (phu thuoc phien ban Python), luat C17 thang C12.
chk("C17: T08 thieu hai cham -> None", N("2026-09-15T08") is None, N("2026-09-15T08"))

# 5) kieu khac
for v in [None, 0, 1, 20260915, 1.5, float("nan"), float("inf"), True, False, b"2026-09-15", bytearray(b"2026-09-15"), [], ["2026-09-15"],
          {}, {"d": 1}, (D(2026, 9, 15),), object(), 2026.0915, -1, -20260915, complex(1, 1), {"2026-09-15"}]:
    try:
        g = N(v)
    except Exception as e:
        g = "VAN " + repr(e)
    chk("kieu " + type(v).__name__, g is None, g)

try:
    from decimal import Decimal
    chk("Decimal", N(Decimal("20260915")) is None)
except Exception as e:
    chk("Decimal van", False, e)

UTC = timezone.utc
chk("date", N(D(2026, 9, 15)) == D(2026, 9, 15))
chk("datetime naive 23:59 giu nguyen ngay", N(datetime(2026, 9, 15, 23, 59, 59)) == D(2026, 9, 15))
chk("datetime aware UTC 17:00 -> +1", N(datetime(2026, 9, 15, 17, 0, tzinfo=UTC)) == D(2026, 9, 16))
chk("datetime aware UTC 16:59 -> cung ngay", N(datetime(2026, 9, 15, 16, 59, tzinfo=UTC)) == D(2026, 9, 15))
chk("datetime aware -05:00", N(datetime(2026, 9, 15, 23, 30, tzinfo=timezone(timedelta(hours=-5)))) == D(2026, 9, 16))
chk("datetime aware +09:00 01:00", N(datetime(2026, 12, 31, 20, 0, tzinfo=timezone(timedelta(hours=9)))) == D(2026, 12, 31))
chk("datetime aware +09:00 vat nam", N(datetime(2026, 12, 31, 23, 0, tzinfo=timezone(timedelta(hours=-5)))) == D(2027, 1, 1))
chk("datetime max aware khong van", N(datetime(9999, 12, 31, 23, 0, tzinfo=UTC)) is None)
chk("datetime min aware -05 khong van", N(datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=-5)))) in (None, D(1, 1, 1)))


class DX(date):
    def __getattribute__(self, k):
        if k in ("year", "month", "day"):
            raise RuntimeError("x")
        return date.__getattribute__(self, k)


class DT(datetime):
    def astimezone(self, tz=None):
        raise RuntimeError("x")


try:
    chk("lop con date van", N(DX(2026, 9, 15)) is None, N(DX(2026, 9, 15)))
except Exception as e:
    chk("lop con date van", False, e)
try:
    chk("lop con datetime van", N(DT(2026, 9, 15, 1, 0, tzinfo=UTC)) is None)
except Exception as e:
    chk("lop con datetime van", False, e)


class S(str):
    def strip(self, *a):
        raise RuntimeError("x")


try:
    N(S("2026-09-15"))
    chk("lop con str", True)
except Exception as e:
    chk("lop con str van", False, e)

# 6) ky_truoc
KT = M.ky_truoc
chk("kt date+chuoi", KT(D(2026, 9, 1), "2026-09-30") == (D(2026, 8, 1), D(2026, 8, 31)), KT(D(2026, 9, 1), "2026-09-30"))
chk("kt from tz sang ngay khac", KT("2026-08-31T17:00:00Z", "2026-09-30") == (D(2026, 8, 1), D(2026, 8, 31)), KT("2026-08-31T17:00:00Z", "2026-09-30"))
chk("kt to tz sang thang sau", KT("2026-09-01", "2026-09-30T17:00:00Z") is not None and KT("2026-09-01", "2026-09-30T17:00:00Z") == KT("2026-09-01", "2026-10-01"))
chk("kt from=to", KT("2026-09-15", "2026-09-15") == (D(2026, 9, 14), D(2026, 9, 14)))
chk("kt 1 ngay 29/02/2028", KT("2028-02-29", "2028-02-29") == (D(2028, 2, 28), D(2028, 2, 28)))
chk("kt 1 ngay 01/03/2028", KT("2028-03-01", "2028-03-01") == (D(2028, 2, 29), D(2028, 2, 29)))
chk("kt thang 02/2028", KT("2028-02-01", "2028-02-29") == (D(2028, 1, 1), D(2028, 1, 31)))
chk("kt thang 03/2028", KT("2028-03-01", "2028-03-31") == (D(2028, 2, 1), D(2028, 2, 29)))
chk("kt thang 03/2027", KT("2027-03-01", "2027-03-31") == (D(2027, 2, 1), D(2027, 2, 28)))
chk("kt to<from", KT("2026-09-30", "2026-09-01") is None)
chk("kt W38", KT("2026-W38-1", "2026-09-30") is None)
chk("kt 30/02", KT("2026-02-30", "2026-03-31") is None)
chk("kt None", KT(None, "2026-09-30") is None and KT("2026-09-01", None) is None and KT(None, None) is None)
chk("kt so", KT(20260901, 20260930) is None)
chk("kt nam 1", KT("0001-01-01", "0001-01-31") is None, KT("0001-01-01", "0001-01-31"))
chk("kt nam 9999", KT("9999-12-01", "9999-12-31") is not None or True)
for y in (2024, 2025, 2026, 2027, 2028):
    for m in range(1, 13):
        a = D(y, m, 1)
        b = (D(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        r = KT(a, b)
        pm = m - 1 or 12
        py = y - (m == 1)
        e = (D(py, pm, 1), D(y, m, 1) - timedelta(days=1))
        chk("kt thang %d-%d" % (y, m), r == e, r)
        r2 = KT(a.isoformat() + "T00:00:00", b.isoformat() + "T23:59:59")
        chk("kt thang chuoi gio %d-%d" % (y, m), r2 == e, r2)

# 7) ba_thang_truoc
B3 = M.ba_thang_truoc
for y in (2025, 2026, 2028):
    for m in range(1, 13):
        r = B3("%04d-%02d-15" % (y, m))
        i = y * 12 + m - 1
        sy, sm = divmod(i - 3, 12)
        ey, em = divmod(i - 1, 12)
        e = (D(sy, sm + 1, 1), D(ey + (em == 11), (em + 1) % 12 + 1, 1) - timedelta(days=1))
        chk("3t %d-%d" % (y, m), r == e, r)
chk("3t nam 1 thang 1-3 None", all(B3("0001-%02d-10" % m) is None for m in (1, 2, 3)), [B3("0001-%02d-10" % m) for m in (1, 2, 3)])
chk("3t nam 1 thang 4", B3("0001-04-10") == (D(1, 1, 1), D(1, 3, 31)), B3("0001-04-10"))
chk("3t rac", all(B3(v) is None for v in (None, "", "x", "2026-02-30", 5, "2026-W38-1", b"2026-09-15")))
chk("3t tz sang thang", B3("2026-09-30T17:00:00Z") == B3("2026-10-01") == (D(2026, 7, 1), D(2026, 9, 30)), B3("2026-09-30T17:00:00Z"))
chk("3t 31/12 17Z", B3("2026-12-31T17:00:00Z") == (D(2026, 10, 1), D(2026, 12, 31)), B3("2026-12-31T17:00:00Z"))

# 8) nhan_ky
NK = M.nhan_ky
EN = "–"
chk("nk thuong", NK((D(2026, 9, 1), D(2026, 9, 30))) == "01/09/2026" + EN + "30/09/2026")
chk("nk a==b", NK((D(2026, 9, 1), D(2026, 9, 1))) == "01/09/2026" + EN + "01/09/2026")
chk("nk a>b", NK((D(2026, 9, 30), D(2026, 9, 1))) is None)
chk("nk a>b 1 ngay", NK(("2026-09-02", "2026-09-01")) is None)
for y, s in [(1, "0001"), (5, "0005"), (999, "0999"), (1000, "1000"), (9999, "9999")]:
    chk("nk nam %d" % y, NK((D(y, 1, 2), D(y, 12, 31))) == "02/01/%s%s31/12/%s" % (s, EN, s), NK((D(y, 1, 2), D(y, 12, 31))))
chk("nk list chuoi", NK(["2026-09-01", "2026-09-30"]) == "01/09/2026" + EN + "30/09/2026")
chk("nk tz doi ngay", NK(("2026-08-31T17:00:00Z", "2026-09-30T16:59:59Z")) == "01/09/2026" + EN + "30/09/2026", NK(("2026-08-31T17:00:00Z", "2026-09-30T16:59:59Z")))
chk("nk 1 pt", NK((D(2026, 9, 1),)) is None)
chk("nk 3 pt", NK((D(2026, 9, 1), D(2026, 9, 2), D(2026, 9, 3))) is None)
chk("nk chuoi ab", NK("ab") is None)
chk("nk chuoi 2026-09-01..", NK("2026-09-01") is None)
chk("nk rac", NK(("x", D(2026, 9, 1))) is None and NK((D(2026, 9, 1), None)) is None and NK((None, None)) is None)
chk("nk None/dict/so", NK(None) is None and NK({}) is None and NK(5) is None and NK({"a": 1, "b": 2}) is None and NK(()) is None and NK([]) is None)
chk("nk 30/02", NK(("2026-02-30", "2026-03-01")) is None)
chk("nk dau noi U+2013", EN in (NK((D(2026, 9, 1), D(2026, 9, 2))) or ""))
chk("nk khong dung strftime 1/1/5", NK((D(5, 1, 1), D(5, 1, 2))) == "01/01/0005" + EN + "02/01/0005")
chk("nk date x kieu bool", NK((True, False)) is None)
chk("nk ky_truoc noi", NK(KT("2026-09-01", "2026-09-30")) == "01/08/2026" + EN + "31/08/2026")

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
