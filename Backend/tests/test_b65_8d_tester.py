# -*- coding: utf-8 -*-
"""B65-8d tester — ca pha: so do kem don vi la (khong phai khung gio), khung gio that van dung.
0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026."""
import datetime as dt
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner import time_expressions as te  # noqa: E402

H = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:200])


def k(q):
    r = te.find(q, H)
    return None if r is None else (r["key"], r.get("gio_tu"), r.get("gio_den"), r.get("from"))


def khong_gio(q):
    r = k(q)
    check("khong phai khung gio, giu ca ngay: " + q, r is not None and r[0] == "yesterday", r)


def la_gio(q, tu, den):
    r = k(q)
    check("khung gio %s = %s-%s" % (q, tu, den), r is not None and r[:3] == ("time_window", tu, den), r)


DON_VI = ["inch", '"', "'", "lux", "rpm", "Hz", "mΩ", "um", "μm", "µm", "‰", "bar", "psi", "kN", "Nm",
          "ml", "mL", "cc", "ea", "EA", "lot", "chiếc", "mm", "kg", "%", "V", "m/s", "độ", "°C", "pcs", "micron"]
for u in DON_VI:
    for n in ("0.25-8", "1.5-3", "2.5-8", "0,25-8"):
        khong_gio("%s %s hôm qua" % (n, u))
        khong_gio("%s%s hôm qua" % (n, u))

# dung truoc so / dau noi khac / am
for q in ("USD 1.20-3 hôm qua", "₫ 8-10 hôm qua", "USD 8-10 hôm qua", "đo 0.25~8 mm hôm qua",
          "0.25 đến 8 mm hôm qua", "0.25 to 8 mm yesterday", "0.25–8 mm hôm qua", "0.25—8 mm hôm qua",
          "-0.5-2 mm hôm qua", "0,25-8 hôm qua", "0.5-2 hôm qua", "1.5-3.5 hôm qua", "3.1-4.2 hôm qua",
          "8-9 mm hôm qua", "8 mm - 9 mm hôm qua", "7 mm-9h hôm qua", "7h-9 mm hôm qua", "7-9 hôm qua",
          "line 7-9 hôm qua", "8.30-9.30 mm hôm qua", "8.30-9.30 kg hôm qua", "8.30-9 hôm qua",
          "7-9 phút hôm qua", "tuần trước 0.25-8 mm"):
    r = k(q)
    check("khong phai khung gio: " + q, r is None or r[0] != "time_window", r)

# cau co ca khung gio that va so do: khung gio van doc
la_gio("từ 7h-9h hôm qua đo 0.25-8 mm", "07:00", "09:00")
la_gio("đo 0.25-8 mm từ 7h-9h hôm qua", "07:00", "09:00")
# khung gio that
for q, a, b in (("7:30-9 hôm qua", "07:30", "09:00"), ("7h-9h hôm qua", "07:00", "09:00"),
                ("từ 19h04 đến 20h04 hôm qua", "19:04", "20:04"), ("7.00-9.00 hôm qua", "07:00", "09:00"),
                ("7 am - 9 pm yesterday", "07:00", "21:00"), ("오전 7시-9시 어제", "07:00", "09:00"),
                ("8.30-9.30 hôm qua", "08:30", "09:30"), ("8.30 - 9.30 hôm qua", "08:30", "09:30"),
                ("7.15-8.45 hôm qua", "07:15", "08:45"), ("14.30-15.30 hôm qua", "14:30", "15:30"),
                ("7-9 giờ hôm qua", "07:00", "09:00"), ("7-9 pm hôm qua", "19:00", "21:00")):
    la_gio(q, a, b)

# ranh gioi 31/12 - 01/01: khong sap, khong doc so do thanh gio
for q in ("31/12 0.25-8 mm", "01/01 0.25-8 mm", "31/12 8.30-9.30", "01.01 8.30-9.30"):
    try:
        te.hieu_thoi_gian(q, dt.date(2026, 1, 1))
        te.find(q, dt.date(2026, 12, 31))
        check("khong sap " + q, True)
    except Exception as e:
        check("khong sap " + q, False, e)
for q in ("31/12 0.25-8 mm", "01/01 0.25-8 mm"):
    for ph in te.hieu_thoi_gian(q, dt.date(2026, 1, 1)):
        check("so do khong thanh time_window: " + q, ph["key"] != "time_window", ph)

# B65-8e: "g" vua la gio vua la gram: "2-5 g" (g tach roi) khong chac -> hoi lai (khong 02:00-05:00, khong ca ngay
# im lang). "2-5g" viet dinh giu la gio — test_b65_8_l2 vong 3 nhan "7-9g" la khung gio.
for q in ("2-5 g hôm qua", "2 - 5 g hôm qua"):
    hs = te.hieu_thoi_gian(q, H)
    check("'%s' (gio/gram) -> hoi lai" % q, any(x["key"] == "time_window" and x["loai"] == "hoi_lai" for x in hs)
          and not any(x.get("gio_tu") for x in hs), hs)
    check("'%s' find -> None (hoi lai)" % q, k(q) is None, k(q))
# B65-8e: khung that 7.30-9 am
la_gio("7.30-9 am hôm qua", "07:30", "09:00")

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
