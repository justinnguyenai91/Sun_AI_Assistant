# -*- coding: utf-8 -*-
"""B65-8e — khung gio hai ve tran co tu buoi sat cum ("sang 7-9 hom qua", "7-9 toi hom qua", "7-9 in the morning",
"오전 7-9시"): doc theo buoi (sang 07-09, chieu 2-4 = 14-16, toi 7-9 = 19-21); buoi mau thuan / mo ho -> hoi lai.
Khong bao gio roi ve ca ngay im lang khi co buoi sat cum. Khong buoi, khong don vi ("line 7-9", "7-9 hom qua") giu
nhu cu (ca ngay). Dai so do co don vi ("sang 2-5 kg") van khong phai khung gio. "2-5 g" (g tach roi: gio/gram) -> hoi lai;
"2-5g" viet dinh giu la gio (nhat quan "7-9g" vong 3).
0 Groq, 0 MES, 0 file. Chay: python tests/test_b65_8e.py tu Backend."""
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
        print("HONG:", name, "->", repr(got)[:240])


def k(q):
    r = te.find(q, H)
    return None if r is None else (r["key"], r.get("gio_tu"), r.get("gio_den"), r.get("from"))


def khung(q):
    return [x for x in te.hieu_thoi_gian(q, H) if x["key"] == "time_window"]


DOC = [
    # 3 cau reviewer
    ("sáng 7-9 hôm qua", "07:00", "09:00"), ("buổi sáng 7-9 hôm qua", "07:00", "09:00"),
    ("7-9 sáng hôm qua", "07:00", "09:00"),
    # bien the buoi
    ("chiều 2-4 hôm qua", "14:00", "16:00"), ("2-4 chiều hôm qua", "14:00", "16:00"),
    ("buổi chiều 2-4 hôm qua", "14:00", "16:00"), ("tối 7-9 hôm qua", "19:00", "21:00"),
    ("7-9 tối hôm qua", "19:00", "21:00"), ("buổi tối 7-9 hôm qua", "19:00", "21:00"),
    ("trưa 11-13 hôm qua", "11:00", "13:00"), ("sáng 7 - 9 hôm qua", "07:00", "09:00"),
    ("sáng 7–9 hôm qua", "07:00", "09:00"), ("sáng 7-9h hôm qua", "07:00", "09:00"),
    ("sản lượng sáng 7-9 hôm qua line 3", "07:00", "09:00"),
    # en
    ("7-9 in the morning yesterday", "07:00", "09:00"), ("7-9 morning yesterday", "07:00", "09:00"),
    ("morning 7-9 yesterday", "07:00", "09:00"), ("2-4 in the afternoon yesterday", "14:00", "16:00"),
    ("7-9 am yesterday", "07:00", "09:00"), ("7-9 pm yesterday", "19:00", "21:00"),
    # ko
    ("오전 7-9시 어제", "07:00", "09:00"), ("오후 2-4시 어제", "14:00", "16:00"), ("7-9시 어제", "07:00", "09:00"),
    ("오전 7-9 어제", "07:00", "09:00"), ("저녁 7-9 어제", "19:00", "21:00"),
    # NEN: phut dang cham co buoi
    ("7.30-9 am hôm qua", "07:30", "09:00"), ("sáng 7.30-9 hôm qua", "07:30", "09:00"),
    # khung co don vi cu van dung
    ("sáng 7h-9h hôm qua", "07:00", "09:00"), ("7g-9g hôm qua", "07:00", "09:00"),
    ("7g30-9g hôm qua", "07:30", "09:00"), ("오전 7시-9시 어제", "07:00", "09:00"),
]
# Ca bien chuoi: gach Unicode, khoang trang la (escape), hoa
DOC += [("sáng 7—9 hôm qua", "07:00", "09:00"), ("sáng\xa07 - 9 hôm qua", "07:00", "09:00"),
        ("SÁNG 7-9 HÔM QUA", "07:00", "09:00"), ("7-9 IN THE MORNING yesterday", "07:00", "09:00")]
for q, a, b in DOC:
    r = k(q)
    check("khung '%s' = %s-%s" % (q, a, b), r == ("time_window", a, b, "2026-10-17"), r)

# Buoi sat cum nhung mau thuan / mo ho -> hoi lai (khung hoi_lai, find None), KHONG ca ngay im lang
HOI = ["sáng 13-15 hôm qua", "đêm 7-9 hôm qua", "sáng 7-9 pm hôm qua", "sáng 30-40 hôm qua", "tối 12-2 hôm qua",
       "sáng 7-9 tối hôm qua", "7-9 tối qua", "2-5 g hôm qua", "2 - 5 g hôm qua", "7-9 at night yesterday"]

# "g" viet dinh la cach viet gio da nhan o vong 3 (test_b65_8_l2: "7-9g", "7g-9") -> "2-5g" cung la 02:00-05:00
for q, a, b in (("2-5g hôm qua", "02:00", "05:00"), ("7-9g hôm qua", "07:00", "09:00"), ("7g-9 hôm qua", "07:00", "09:00"),
                ("sáng 7-9 g hôm qua", "07:00", "09:00")):
    r = k(q)
    check("g viet dinh / co buoi '%s' = %s-%s" % (q, a, b), r == ("time_window", a, b, "2026-10-17"), r)
for q in HOI:
    ks = khung(q)
    check("hoi lai '%s' (co khung hoi_lai)" % q, bool(ks) and all(x["loai"] == "hoi_lai" for x in ks), ks)
    check("hoi lai '%s' (find None)" % q, k(q) is None, k(q))

# Khong buoi, khong don vi -> giu nhu cu (ca ngay hom qua, khong khung gio)
for q in ("line 7-9 hôm qua", "7-9 hôm qua", "model 7-9 hôm qua", "sáng nay line 7-9", "8.30-9 hôm qua",
          "1.30-2 hôm qua"):
    r = k(q)
    check("khong khung gio '%s'" % q, r is not None and r[0] != "time_window", r)
    check("khong cum time_window '%s'" % q, not khung(q), khung(q))

# Dai so do co don vi: buoi sat cum cung khong bien thanh khung gio
# Vong 4 (QUYET S1): co buoi + don vi do + moc -> hoi lai (xem test_b65_8f_v2.py); o day chi con ca khong buoi.
for q in ("2-5 kg hôm qua", "0.25-8 mm hôm qua", "7-9 độ hôm qua", "7-9시간 전 어제"):
    r = k(q)
    check("so do khong thanh khung '%s'" % q, r is not None and r[0] == "yesterday", r)
    check("so do khong cum time_window '%s'" % q, not khung(q), khung(q))
# B65-8f vong 3 (quyet S1 20/10): buoi + don vi THOI GIAN that + moc -> hoi lai, khong bo buoi im lang thanh ca ngay
check("buoi + phut + hom qua -> hoi lai", [x["loai"] for x in khung("sáng 7-9 phút hôm qua")] == ["hoi_lai"],
      khung("sáng 7-9 phút hôm qua"))

# Chuoi dai (ReDoS): tu buoi + nhieu cum tran khong duoc lam cham
import time  # noqa: E402
t0 = time.process_time()
te.hieu_thoi_gian("sáng " + "7-9 " * 500 + "hôm qua", H)
te.find("sáng 7" + "-" * 2000 + "9 hôm qua", H)
check("chuoi dai < 3 s", time.process_time() - t0 < 3, time.process_time() - t0)

# Dot bien: bo nhanh buoi (buoi_quanh luon None) -> cac cau reviewer phai roi ve ca ngay (test tren bat duoc)
goc = te._buoi_quanh
te._buoi_quanh = lambda t, s, en, cfg, phu: (None, s, en)
try:
    lot = [q for q, a, b in DOC[:3] if k(q) == ("time_window", a, b, "2026-10-17")]
    check("dot bien bo buoi: 3 cau reviewer khong con doc duoc khung", not lot, lot)
finally:
    te._buoi_quanh = goc
check("khoi phuc sau dot bien", k("sáng 7-9 hôm qua") == ("time_window", "07:00", "09:00", "2026-10-17"))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
