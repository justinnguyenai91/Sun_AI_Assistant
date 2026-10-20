# -*- coding: utf-8 -*-
"""MUSE-C17 v2 tester S1T: ca them theo lop cho moc_noi_tai._ngay / _gio_ok (thuan, offline)."""
import os
import sys
from datetime import date, datetime, timezone, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.ai import moc_noi_tai as m

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


N = m._ngay
D = date
# phan thap phan: chi 3 hoac 6 chu so ASCII
for k in range(0, 21):
    s = "2026-09-15T23:00:05" + ("." + "1" * k if k else "")
    want = D(2026, 9, 15) if k in (0, 3, 6) else None
    check("frac %d" % k, N(s) == want, N(s))
    s2 = "2026-09-15T23:00:05" + ("," + "1" * k if k else "")
    check("frac phay %d" % k, N(s2) == (D(2026, 9, 15) if k == 0 else None), N(s2))
for s in ["2026-09-15T23:00:05.١٢٣", "2026-09-15T23:00:05.１２３",
          "2026-09-15T٢٣:00", "2026-09-15T23:٠٠", "2026-09-15T23:00:٠٥"]:
    check("unicode so " + repr(s), N(s) is None, N(s))
# gio sai
for s in ["2026-09-15T24:00", "2026-09-15T23:60", "2026-09-15T23:00:60", "2026-09-15T-1:00", "2026-09-15T23:-1",
          "2026-09-15T2:00", "2026-09-15T23:0", "2026-09-15T23", "2026-09-15T2300", "2026-09-15T230000",
          "2026-09-15T23:00:5", "2026-09-15T23:0005", "2026-09-15T", "2026-09-15T:", "2026-09-15T::",
          "2026-09-15T23:00:05.", "2026-09-15T23:00.123", "2026-09-15T23:00:05:123", "2026-09-15T23.00",
          "2026-09-15T23:00:05.123456789", "2026-09-15T+07:00", "2026-09-15TZ", "2026-02-30T10:00",
          "2026-13-01T10:00", "2025-02-29T10:00", "0000-01-01T10:00", "2026-09-15T23:00\x00"]:
    check("sai " + repr(s), N(s) is None, N(s))
# hop le + ranh gioi ngay/ mui gio
V = D(2026, 9, 15)
for s in ["2026-09-15T00:00", "2026-09-15T23:59", "2026-09-15T23:59:59", "2026-09-15 23:59:59.999",
          "2026-09-15T23:59:59.999999", "2026-09-15t08:00", "2026-09-15"]:
    check("ok " + repr(s), N(s) == V, N(s))
check("nhuan", N("2028-02-29T10:00") == D(2028, 2, 29))
check("31/12 -> 01/01 Z", N("2026-12-31T17:00Z") == D(2027, 1, 1), N("2026-12-31T17:00Z"))
check("31/12 16:59Z giu 31/12", N("2026-12-31T16:59Z") == D(2026, 12, 31), N("2026-12-31T16:59Z"))
check("31/12 +07 giu", N("2026-12-31T23:59:59+07:00") == D(2026, 12, 31), N("2026-12-31T23:59:59+07:00"))
check("01/01 +09 lui", N("2027-01-01T00:30+09:00") == D(2026, 12, 31), N("2027-01-01T00:30+09:00"))
check("31/12 -05:00", N("2026-12-31T20:00-05:00") == D(2027, 1, 1), N("2026-12-31T20:00-05:00"))
check("Z frac3", N("2026-12-31T17:00:00.123Z") == D(2027, 1, 1), N("2026-12-31T17:00:00.123Z"))
check("frac2 Z", N("2026-12-31T17:00:00.12Z") is None, N("2026-12-31T17:00:00.12Z"))
check("datetime aware", N(datetime(2026, 12, 31, 17, 0, tzinfo=timezone.utc)) == D(2027, 1, 1))
check("datetime naive", N(datetime(2026, 12, 31, 23, 59)) == D(2026, 12, 31))
check("min/max", N(datetime.min.replace(tzinfo=timezone.utc)) in (None, D(1, 1, 1)))
# kieu khac
for v in [None, "", " ", 0, 20260915, 1.5, float("nan"), float("inf"), -1, True, False, b"2026-09-15", [], {}, object()]:
    try:
        r = N(v)
    except Exception as e:
        check("exc " + repr(v), False, e)
        continue
    check("kieu " + repr(v), r is None, r)
check("rac 100k", N("2026-09-15T" + "9" * 100000) is None)
check("rac 100k :", N("2026-09-15T" + ":" * 100000) is None)
for gio, want in [("08:00", True), ("08", False), ("0800", False), ("08:00:00.1", False), ("08:00:00.123", True),
                  ("", False), ("8:00", False)]:
    check("_gio_ok %r" % gio, m._gio_ok(gio) is want, m._gio_ok(gio))
print(("DAT — %d loi / %d ca" if not fails else "HONG — %d loi / %d ca") % (fails, total))
sys.exit(1 if fails else 0)
