# -*- coding: utf-8 -*-
"""B65-8 L2 vong sua 3 tester3 — so khong phai gio (dot-decimal), Han/Anh khong 'h', chuoi khung, ReDoS.
0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026. [LOI] = loi tim thay (mong doi dung; hien HONG).
B65-8d: muc A/B/E DAT; muc C (Han '7~9시') thuoc B65-8c, muc D 'nen sua sau' -> con HONG co chu y, nen file nay
KHONG nam trong run_all; ca B65-8d dua vao tests/test_b65_8d.py."""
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


def f(q):
    return te.find(q, HOM_NAY)


def key(q):
    r = f(q)
    return None if r is None else (r["key"], r.get("gio_tu"), r.get("gio_den"))


def doc_dung(q, tu, den, ten=""):
    k = key(q)
    check(f"{ten}doc dung '{q}' = {tu}-{den}", k is not None and k[0] == "time_window" and k[1:] == (tu, den), k)


def khong_khung(q, ten=""):
    k = key(q)
    check(f"{ten}'{q}' khong duoc thanh khung gio", k is None or k[0] != "time_window", k)


def khong_ca_ngay(q, ten=""):
    k = key(q)
    ok = k is None or k[0] == "time_window"
    check(f"{ten}'{q}' co khung gio: doc dung hoac hoi lai, khong ca ngay lang le", ok, k)


# A. ca dung theo luat chu SP
doc_dung("7:30~9 hôm nay", "07:30", "09:00")
doc_dung("7-9h hôm qua", "07:00", "09:00")
doc_dung("7.00-9.00", "07:00", "09:00")
doc_dung("7am to 9am", "07:00", "09:00")
doc_dung("7시부터 9시까지", "07:00", "09:00")
doc_dung("từ 13h đến 15h30", "13:00", "15:30")
doc_dung("tối 7h-9h hôm qua", "19:00", "21:00")
doc_dung("7 gio - 9 gio chieu hom qua", "19:00", "21:00")
doc_dung("어제 오후 3시~5시", "15:00", "17:00")
doc_dung("7g30-9g hôm qua", "07:30", "09:00")
doc_dung("0h-7h hôm qua", "00:00", "07:00")
for q in ("9h-7h hôm qua", "23h-1h hôm qua", "24h-25h hôm qua", "7h-9h hôm qua và 13h-15h hôm qua", "7h-9h từ 1/10 đến 5/10",
          "7h-9h tuần này", "7h-9h đêm qua", "7h-9h hôm qua đêm", "7h tối - 9h tối", "7h-9h 15/10", "7h-9h hôm qua và hôm nay"):
    k = key(q)
    check(f"phai hoi lai '{q}'", k is None or (k[0] == "time_window" and False), k)

# B. so khong phai gio: khong duoc thanh khung (cau KHONG co khung gio, cu: ca ngay/None)
for q in ("line 7-9 hôm qua", "0.85-0.90 hôm qua", "50-60g hôm qua", "model ABC-7-9 hôm qua", "OEE 0.5-0.9 hôm qua",
          "1.5-2 hôm qua", "điện áp 1.5-2.5V hôm qua", "kích thước 5.5-7mm hôm qua", "ver 1.2-1.8 hôm nay", "ca 1 hôm qua",
          "50-60g/h hôm qua", "tỷ lệ 0.25-0.8 hôm qua"):
    khong_khung(q)
# [LOI PHAI SUA] vet dot-decimal + ve thieu don vi nuot so do luong thanh khung gio SAI GIO (cu khong doi: cu ra ca ngay hom qua)
for q in ("độ dày 0.25-8 mm hôm qua", "dây 0.35-5 mm hôm qua", "dung sai 1.30-2 kg hôm qua", "nhiệt độ 5.30-8 độ hôm nay",
          "tốc độ 2.45-3 m/s hôm qua", "giá 1.20-3 USD hôm qua", "tỷ lệ lỗi 0.25 -> 8 hôm qua"):
    khong_khung(q, "[LOI PHAI SUA] ")
# [LOI] so lien sau ngay dang ISO bi tach thanh khung ('09-02:11')
khong_khung("GI:200:shipping:D020001:2026-09-02:11:GI11", "[LOI nho] ")

# C. [LOI PHAI SUA] Han: '7~9시' / '오후 7~9시' la cach go thuong nhat; khong duoc lang le ca ngay
for q in ("7~9시 어제", "오전 7-9시 어제", "오후 7~9시 어제", "오후 7-9시 어제", "어제 7-9시"):
    khong_ca_ngay(q, "[LOI PHAI SUA] ")

# D. [LOI nen sua sau] lang le bo/ca ngay
khong_ca_ngay("between 7 and 9 am yesterday", "[LOI nen sua sau] ")
khong_ca_ngay("from 7 to 9 yesterday", "[LOI nen sua sau] ")
khong_ca_ngay("7.10-9.10 hôm qua", "[LOI nen sua sau, coder tu neu] ")
khong_ca_ngay("T7-9h hôm qua", "[LOI nen sua sau, coder tu neu] ")
khong_ca_ngay("７ｈ－９ｈ hôm qua", "[LOI nen sua sau] ")
k = key("7h~9h~11h hôm qua")
check("[LOI nen sua sau] chuoi 3 moc 7h~9h~11h phai hoi lai, khong nuot '11h'", k is None, k)
k = key("toi 7h-9h hom qua")
check("[LOI nen sua sau] 'toi' khong dau truoc khung: 07-09 la sai gio neu y la 'toi'; hoi lai hoac 19-21", k is None or k[1:] == ("19:00", "21:00"), k)

# E. khong sap, khong ReDoS
for q in ("7h-9h" + " " * 20000 + "x", "7." * 8000 + "-9h hôm qua", "7h-" + "9" * 20000, "7h" * 8000, "-" * 20000 + "7h",
          "​" * 5000 + "7h-9h", "7.0-" * 5000, ("7h~" * 3000) + "9h", "7 gio " * 4000, "오후 " * 4000 + "7시", "7-9h\x00hôm qua", "😀7h-9h😀"):
    t = time.time()
    try:
        f(q)
        ok = True
    except Exception as e:  # noqa
        ok = False
        print("EXC", repr(e)[:100])
    d = time.time() - t
    check(f"khong sap/cham ({d:.2f}s) {q[:20]!r}", ok and d < 1.0, d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
