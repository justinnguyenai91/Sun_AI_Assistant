# -*- coding: utf-8 -*-
"""B65-8f S3 tester — bang time_window_don_vi_sau chan ca khi chu don vi la DAU MOT MOC NGAY ("sang 7-9 ngay hom qua").
0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026.
[LOI PHAI SUA] = sai im lang (mat khung gio, roi ve ca ngay/tuan/thang). [LOI nen sua sau] = khac.
Chay: python tests/test_b65_8f_tester.py tu Backend."""
import datetime as dt
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner import time_expressions as te  # noqa: E402

H = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None, tag="LOI PHAI SUA"):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG [%s]:" % tag, name, "->", repr(got)[:200])


def cls(q):
    r = te.find(q, H)
    ks = [x for x in te.hieu_thoi_gian(q, H) if x["key"] == "time_window"]
    if r and r["key"] == "time_window":
        return "WIN %s-%s" % (r["gio_tu"][:2], r["gio_den"][:2])
    if ks and all(x["loai"] == "hoi_lai" for x in ks):
        return "ASK"
    return "NO" if not ks else "KS?"


def khong_mat_gio(q, a=None, b=None):
    """Dung: doc dung khung a-b hoac hoi lai; cam ca ngay/tuan im lang va cam gio sai."""
    c = cls(q)
    if c == "ASK":
        return True, c
    return (c == "WIN %02d-%02d" % (a, b)), c


# 1. LOP LOI: chu don vi la dau mot moc ngay -> khong duoc roi im lang ve ca ngay/tuan/nam
MOC_NGAY = ["ngày hôm qua", "ngày hôm nay", "ngày mai", "ngày 15/10", "ngày 15", "hôm qua", "tuần trước", "tuần này",
            "tháng này", "năm nay", "hôm kia", "day before yesterday", "yesterday", "last week", "this month",
            "어제", "지난주", "이번 달", "15일", "10월 15일", "ngày hôm kia", "tuần sau", "năm ngoái"]
BUOI = [("sáng", 7, 9), ("chiều", 1, 3), ("tối", 7, 9), ("buổi sáng", 7, 9), ("morning", 7, 9), ("afternoon", 1, 3),
        ("evening", 6, 8), ("오전", 7, 9), ("오후", 1, 3), ("저녁", 7, 9)]
GIO = {("sáng", 7): 7, ("chiều", 1): 13, ("tối", 7): 19, ("buổi sáng", 7): 7, ("morning", 7): 7,
       ("afternoon", 1): 13, ("evening", 6): 18, ("오전", 7): 7, ("오후", 1): 13, ("저녁", 7): 19}
for b, a, c in BUOI:
    ga = GIO[(b, a)]
    for d in MOC_NGAY:
        q = "%s %d-%d %s" % (b, a, c, d)
        ok, got = khong_mat_gio(q, ga, ga + (c - a))
        check(q, ok, got)
# 7-9 buoi truoc moc ngay (doi chung: dang dung)
for d in ("ngày hôm qua", "ngày 15/10", "tuần trước", "năm nay", "day before yesterday"):
    ok, got = khong_mat_gio("7-9 tối " + d, 19, 21)
    check("7-9 tối " + d, ok, got)

# 2. Cac cau cu the chu SP/S3 neu
for q, a, b in (("sáng 7-9 ngày hôm qua", 7, 9), ("chiều 1-3 ngày 15/10", 13, 15), ("tối 7-9 ngày 15/10", 19, 21),
                ("morning 7-9 day before yesterday", 7, 9)):
    ok, got = khong_mat_gio(q, a, b)
    check(q, ok, got)
for q in ("sáng 7-9 tuần trước", "sáng 7-9 năm nay"):
    r = te.find(q, H)
    check(q + " (khong duoc roi ve last_week/this_year im lang)", cls(q) in ("ASK",) or cls(q).startswith("WIN"),
          (cls(q), r and r["key"]))

# 3. Don vi that van phai bo buoi (khong ra khung gio) — dung cua B65-8f
for q in ("sáng 7-9 ngày", "sáng 7-9 tháng", "오후 7-9월", "오전 7-9일", "morning 7-9 days", "chiều 1-3 phút",
          "tối 7-9 tiếng", "sáng 7-9 kg", "sáng 7-9 hours", "오전 7-9시간"):
    check(q + " (don vi that -> khong thanh khung gio)", not cls(q).startswith("WIN"), cls(q), "LOI PHAI SUA")

# 4. night / at night 9-11 -> hoi lai: chap nhan
for q in ("night 9-11", "at night 9-11", "night 9-11 yesterday", "9-11 at night"):
    c = cls(q)
    check(q + " (hoi lai hoac doc 21-23)", c in ("ASK", "WIN 21-23"), c, "LOI nen sua sau")

# 5. ReDoS bang moi
for unit in ("7-9 ngày ", "sáng 7-9 ", "sáng 7-9 ngày hôm qua ", "7-9 ngày sáng 7-9 tháng ", "오전 7-9일 ", "7-9 day "):
    for n in (5000, 20000):
        q = (unit * (n // len(unit) + 1))[:n]
        t0 = time.time()
        te.find(q, H)
        te.hieu_thoi_gian(q, H)
        dtm = time.time() - t0
        check("ReDoS %r x%d: %.2fs" % (unit, n, dtm), dtm < 1.0, dtm, "LOI PHAI SUA")

print("TONG %d ca, %d HONG -> %s" % (total, fails, "DAT" if not fails else "HONG"))
sys.exit(1 if fails else 0)
