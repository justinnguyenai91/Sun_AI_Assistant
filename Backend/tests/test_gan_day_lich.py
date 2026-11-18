# -*- coding: utf-8 -*-
"""KHOAN-GAN-DAY-PHU-LUC-SUA-V2: counted past spans use the calendar rule.

Rule (GS E483): "N days/weeks/months/years ago | last N" backs off N calendar
units and adds one day, so the span ends today and includes today. A bare
unit word with no count ("thang gan nhat" / "tuan gan nhat") is the previous
full calendar period (E473), not an ask-back. Month shift clamps to the short
month's last day (31/3 back 1 month -> 28/2, +1 day -> 1/3), following the
existing _shift_months helper.

Fixed today is 2026-10-13 (Tuesday); a second anchor 2026-03-31 checks the
short-month clamp. Expectations are hand-written from the rule above.
Run: python tests/test_gan_day_lich.py (from Backend, system python3)."""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 13)
CUOI_THANG = date(2026, 3, 31)


def bg(ngay=HOM_NAY, gio="10:30"):
    return datetime(ngay.year, ngay.month, ngay.day, int(gio[:2]), int(gio[3:5]), tzinfo=VN)


fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def la_hoi_lai(r, ly_do=None):
    return type(r).__name__ == "HoiLai" and (ly_do is None or getattr(r, "ly_do", None) == ly_do)


def gan(nguyen_van, don_vi, so=None, hom=HOM_NAY, loai="san_xuat"):
    frame = {"kieu": "gan_day", "nguyen_van": nguyen_van, "don_vi": don_vi}
    if so is not None:
        frame["so_nguyen_van"] = so
    return KT.doi_moc(frame, hom, bg(hom), loai)


def ok_range(name, r, frm, to, detail=None):
    cond = isinstance(r, dict) and (r["from"], r["to"]) == (frm, to)
    if detail is not None:
        cond = cond and r.get("do_chi_tiet") == detail
    check(name, cond, r)


# ---- counted spans, fixed today 2026-10-13 (vi/en/ko x ngay/tuan/thang x 1,3,6)
# ngay: N=1 -> 10-13..10-13; N=3 -> 10-11..10-13; N=6 -> 10-08..10-13.
# tuan: N=1 -> 10-07..10-13; N=3 -> 09-23..10-13; N=6 -> 09-02..10-13.
# thang: N=1 -> 09-14..10-13; N=3 -> 07-14..10-13; N=6 -> 04-14..10-13.
MATRIX = [
    ("vi", "ngay", [("1 ng\u00e0y qua", "1 ng\u00e0y", "2026-10-13", "2026-10-13"),
                     ("3 ng\u00e0y qua", "3 ng\u00e0y", "2026-10-11", "2026-10-13"),
                     ("6 ng\u00e0y qua", "6 ng\u00e0y", "2026-10-08", "2026-10-13")]),
    ("vi", "tuan", [("1 tu\u1ea7n qua", "1 tu\u1ea7n", "2026-10-07", "2026-10-13"),
                     ("3 tu\u1ea7n qua", "3 tu\u1ea7n", "2026-09-23", "2026-10-13"),
                     ("6 tu\u1ea7n qua", "6 tu\u1ea7n", "2026-09-02", "2026-10-13")]),
    ("vi", "thang", [("1 th\u00e1ng g\u1ea7n nh\u1ea5t", "1 th\u00e1ng", "2026-09-14", "2026-10-13"),
                      ("3 th\u00e1ng g\u1ea7n nh\u1ea5t", "3 th\u00e1ng", "2026-07-14", "2026-10-13"),
                      ("6 th\u00e1ng g\u1ea7n nh\u1ea5t", "6 th\u00e1ng", "2026-04-14", "2026-10-13")]),
    ("en", "ngay", [("last 1 day", "1 day", "2026-10-13", "2026-10-13"),
                     ("last 3 days", "3 days", "2026-10-11", "2026-10-13"),
                     ("last 6 days", "6 days", "2026-10-08", "2026-10-13")]),
    ("en", "tuan", [("last 1 week", "1 week", "2026-10-07", "2026-10-13"),
                     ("last 3 weeks", "3 weeks", "2026-09-23", "2026-10-13"),
                     ("last 6 weeks", "6 weeks", "2026-09-02", "2026-10-13")]),
    ("en", "thang", [("last 1 month", "1 month", "2026-09-14", "2026-10-13"),
                      ("last 3 months", "3 months", "2026-07-14", "2026-10-13"),
                      ("last 6 months", "6 months", "2026-04-14", "2026-10-13")]),
    ("ko", "ngay", [("1\uc77c \uc804", "1\uc77c", "2026-10-13", "2026-10-13"),
                     ("3\uc77c \uc804", "3\uc77c", "2026-10-11", "2026-10-13"),
                     ("6\uc77c \uc804", "6\uc77c", "2026-10-08", "2026-10-13")]),
    ("ko", "tuan", [("1\uc8fc \uc804", "1\uc8fc", "2026-10-07", "2026-10-13"),
                     ("3\uc8fc \uc804", "3\uc8fc", "2026-09-23", "2026-10-13"),
                     ("6\uc8fc \uc804", "6\uc8fc", "2026-09-02", "2026-10-13")]),
    ("ko", "thang", [("1\uac1c\uc6d4 \uc804", "1\uac1c\uc6d4", "2026-09-14", "2026-10-13"),
                      ("3\uac1c\uc6d4 \uc804", "3\uac1c\uc6d4", "2026-07-14", "2026-10-13"),
                      ("6\uac1c\uc6d4 \uc804", "6\uac1c\uc6d4", "2026-04-14", "2026-10-13")]),
]
for lang, don_vi, cases in MATRIX:
    for nv, so, frm, to in cases:
        ok_range("gan_day %s %s %s" % (lang, don_vi, nv), gan(nv, don_vi, so),
                 frm, to, "gan_day:%s" % don_vi)

# ---- nam follows the same path (12 months back + 1 day), like last_n_range
ok_range("gan_day vi nam 1", gan("1 n\u0103m g\u1ea7n nh\u1ea5t", "nam", "1 n\u0103m"),
         "2025-10-14", "2026-10-13", "gan_day:nam")
ok_range("gan_day en year 1", gan("last 1 year", "nam", "1 year"),
         "2025-10-14", "2026-10-13", "gan_day:nam")

# ---- short-month anchor 2026-03-31: month shift clamps, then +1 day
# thang N=1: 28/2 +1 -> 01/3..31/3; N=3: 31/12 +1 -> 01/1..31/3;
# N=6: 30/9 +1 -> 01/10/2025..31/3. tuan N=1 -> 25/3..31/3; ngay N=3 -> 29/3..31/3.
ok_range("gan_day thang 1 tu 31/3", gan("1 th\u00e1ng g\u1ea7n nh\u1ea5t", "thang", "1 th\u00e1ng", hom=CUOI_THANG),
         "2026-03-01", "2026-03-31", "gan_day:thang")
ok_range("gan_day thang 3 tu 31/3", gan("3 th\u00e1ng g\u1ea7n nh\u1ea5t", "thang", "3 th\u00e1ng", hom=CUOI_THANG),
         "2026-01-01", "2026-03-31", "gan_day:thang")
ok_range("gan_day thang 6 tu 31/3", gan("6 th\u00e1ng g\u1ea7n nh\u1ea5t", "thang", "6 th\u00e1ng", hom=CUOI_THANG),
         "2025-10-01", "2026-03-31", "gan_day:thang")
ok_range("gan_day tuan 1 tu 31/3", gan("1 tu\u1ea7n qua", "tuan", "1 tu\u1ea7n", hom=CUOI_THANG),
         "2026-03-25", "2026-03-31", "gan_day:tuan")
ok_range("gan_day ngay 3 tu 31/3", gan("3 ng\u00e0y qua", "ngay", "3 ng\u00e0y", hom=CUOI_THANG),
         "2026-03-29", "2026-03-31", "gan_day:ngay")
# ---- bare unit (no count): previous full calendar period, not an ask-back
ok_range("gan_day thang rong -> thang truoc tron",
         gan("th\u00e1ng g\u1ea7n nh\u1ea5t", "thang"), "2026-09-01", "2026-09-30", "gan_day:thang")
ok_range("gan_day tuan rong -> tuan truoc tron (thu 2..CN)",
         gan("tu\u1ea7n g\u1ea7n nh\u1ea5t", "tuan"), "2026-10-05", "2026-10-11", "gan_day:tuan")
# Bare ngay/gio/nam keep the old ask-back: only thang/tuan have a full period.
check("gan_day ngay rong -> HoiLai so_la", la_hoi_lai(gan("ng\u00e0y g\u1ea7n nh\u1ea5t", "ngay"), "so_la"),
      gan("ng\u00e0y g\u1ea7n nh\u1ea5t", "ngay"))
check("gan_day gio rong -> HoiLai so_la", la_hoi_lai(gan("gi\u1edd g\u1ea7n nh\u1ea5t", "gio"), "so_la"),
      gan("gi\u1edd g\u1ea7n nh\u1ea5t", "gio"))
check("gan_day nam rong -> HoiLai so_la", la_hoi_lai(gan("n\u0103m g\u1ea7n nh\u1ea5t", "nam"), "so_la"),
      gan("n\u0103m g\u1ea7n nh\u1ea5t", "nam"))
check("gan_day don_vi la -> HoiLai don_vi_la",
      la_hoi_lai(gan("3 quy qua", "quy", "3 quy"), "don_vi_la"), gan("3 quy qua", "quy", "3 quy"))

# ---- controls (H67 open period cut at today; production gio_tu 06:00)
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "th\u00e1ng n\u00e0y", "don_vi": "thang", "vi_tri": "nay"}, HOM_NAY, bg(), "san_xuat")
check("doi chung thang nay cat tai hom nay", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-01", "2026-10-13"), r)
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "tu\u1ea7n n\u00e0y", "don_vi": "tuan", "vi_tri": "nay"}, HOM_NAY, bg(), "san_xuat")
check("doi chung tuan nay cat tai hom nay", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-12", "2026-10-13"), r)
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "h\u00f4m nay", "don_vi": "ngay", "vi_tri": "nay"}, HOM_NAY, bg(), "san_xuat")
check("doi chung hom nay gio_tu 06:00", isinstance(r, dict) and r.get("gio_tu") == "06:00" and (r["from"], r["to"]) == ("2026-10-13", "2026-10-13"), r)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
