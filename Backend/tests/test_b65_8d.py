# -*- coding: utf-8 -*-
"""B65-8d — hoi quy B65-8 L2: so do thap phan / dai so kem don vi do KHONG duoc doc thanh khung gio.
Luat (theo lop): (a) ve cuoi la so tran ma theo sau la don vi do (mm, kg, %, độ, V, m/s, USD, ...) -> khong phai khung;
(b) "h.mm" phut khac 00 chi la gio khi ve kia chac la gio (h/gio/g/":"/".00") hoac cung dang cham; "0.xx" khong bao
gio la gio. Lua chon "8.30-9.30" (khong don vi, hai ve cung dang cham, phut <= 59, gio 1..23) = khung gio 08:30-09:30,
nhat quan voi "7.00-9.00" da duoc chu SP nhan o vong 3. Khong phai khung -> giu hanh vi cu (ca ngay hom qua).
0 Groq, 0 MES, 0 file. Chay: python tests/test_b65_8d.py tu Backend."""
import datetime as dt
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

HOM_NAY = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:240])


def key(q):
    r = te.find(q, HOM_NAY)
    return None if r is None else (r["key"], r.get("gio_tu"), r.get("gio_den"), r.get("from"))


def doc(q, tu, den):
    k = key(q)
    check("khung gio '%s' = %s-%s" % (q, tu, den), k is not None and k[:3] == ("time_window", tu, den), k)


def ca_ngay(q, k_mong="yesterday", from_mong="2026-10-17"):
    k = key(q)
    check("khong phai khung, ca ngay cu '%s'" % q, k is not None and k[0] == k_mong and k[3] == from_mong, k)


# 1. ca chu SP neu (B65-8d)
for q in ("0.25-8 mm hôm qua", "1.5-2.5 kg hôm qua", "7.5-9 % hôm qua", "8-10 mm hôm qua", "0.5-2 mm yesterday",
          "0.25-8mm 어제"):
    ca_ngay(q)
doc("8.30-9.30 hôm qua", "08:30", "09:30")       # lua chon: hai ve cung dang cham, phut <= 59 -> gio
doc("7:30-9 hôm qua", "07:30", "09:00")
doc("7h-9h hôm qua", "07:00", "09:00")
doc("từ 19h04 đến 20h04 hôm qua", "19:04", "20:04")

# 2. lop don vi do: moi don vi, co/khong cach, hoa/thuong — ke ca ve dau ro la gio ("7.00", "7:30") van la dai so
DON_VI = ["mm", "cm", "m", "µm", "um", "kg", "mg", "%", "ppm", "độ", "°C", "℃", "V", "kV", "mA",
          "kPa", "MPa", "bar", "pcs", "ea", "cái", "chiếc", "giây", "phút", "min", "USD", "VND", "m/s", "m2", "Hz", "rpm"]
for dv in DON_VI:
    for dau in ("7.00", "7:30", "0.25", "1.30"):
        for cach in (" ", ""):
            ca_ngay("%s-9%s%s hôm qua" % (dau, cach, dv))
ca_ngay("nhiệt độ 5.30-8 độ hôm qua")
ca_ngay("tốc độ 2.45-3 M/S hôm qua")
# ca bien: ky tu trang la giua so va don vi, moi bien the gach noi, hoa/thuong (viet bang escape — quy tac 8)
for q in ("7.00-9\xa0mm hôm qua", "7:30-9​kg hôm qua", "0.25–8 mm hôm qua", "0.25—8 mm hôm qua",
          "7.00 ~ 9 MM hôm qua", "7:30 đến 9 KG hôm qua", "7.00−9 mm hôm qua", "7:30-9 Độ hôm qua"):
    ca_ngay(q)
ca_ngay("7h-9 phút hôm qua")                    # "9 phut" = thoi luong, khong phai moc gio

# 3. lop thap phan khong don vi: ve kia tran -> khong phai gio; "0.xx" khong phai gio
for q in ("tỷ lệ lỗi 0.25 -> 8 hôm qua", "1.30-2 hôm qua", "2.45-3 hôm qua", "0.30-1.30 hôm qua", "7-9.45 hôm qua",
          "0.25-8.00 hôm qua"):
    ca_ngay(q)
# ve kia chac la gio -> van la khung
doc("7.30-9h hôm qua", "07:30", "09:00")
doc("7.45-9:00 hôm qua", "07:45", "09:00")
doc("7.00-9 hôm qua", "07:00", "09:00")
doc("7-9.00 hôm qua", "07:00", "09:00")
doc("7.00-9.00 hôm qua", "07:00", "09:00")
doc("7g30-9g hôm qua", "07:30", "09:00")
doc("7-9h hôm qua", "07:00", "09:00")
doc("7h-9h chiều hôm qua", "19:00", "21:00")
doc("7:30-9:00 pm yesterday", "19:30", "21:00")
# tu sau khong phai don vi (bat dau giong don vi) -> khong chan nham
doc("7:30-9 máy 3 hôm qua", "07:30", "09:00")    # "máy" khong phai "m"/"ma"
doc("7h-9 hôm qua", "07:00", "09:00")
doc("7:30-9 ca 1 hôm qua", "07:30", "09:00")

# 4. khong cham: khoang trang dai sau so (mau don vi bat dau bang [\s]*)
for q in ("7.00-9" + " " * 20000 + "x", "7:30-9" + " " * 20000 + "mm", "0.25-8" * 3000 + " mm"):
    t = time.process_time()
    te.find(q, HOM_NAY)
    d = time.process_time() - t
    check("khong cham (%.2fs) %r" % (d, q[:12]), d < 1.0, d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
