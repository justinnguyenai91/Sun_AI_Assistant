# -*- coding: utf-8 -*-
"""B79 vong 3 tester (S3) — pha DANH SACH TRANG _duoi_since_hop_le: sau "tu dau thang N" / "since <Month>" / "N월 초부터"
duoi THOI GIAN chua ai liet ke khong duoc bi bo im lang (tra 01/N..hom nay). Duoi hop le van phai ra 01/N..hom nay.
Duoi thuc the (line 2, ca 3, model X...) hoi lai cung chap nhan -> chi dem (NEN), khong tinh loi.
0 Groq, 0 MES, 0 file. Nhan "" va thuoc TUAN_TU (ReDoS 20k < 1 s co nguong giay). Chay: python tests/test_b79v3_tester.py (tu Backend).
"""
import datetime as dt
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.planner import time_expressions as TE  # noqa: E402

H = dt.date(2026, 10, 21)
fails = total = 0
nen = []


def im_lang(q):
    f = TE.find(q, H)
    return isinstance(f, dict) and f.get("from") == "2026-10-01" and f.get("to") == "2026-10-21"


def cam(q):
    """duoi THOI GIAN: khong duoc tra 01/10..hom nay."""
    global total, fails
    total += 1
    if im_lang(q):
        fails += 1
        print("SAI [PHAI SUA] bo duoi thoi gian im lang:", repr(q))


def dung(q):
    global total, fails
    total += 1
    if not im_lang(q):
        fails += 1
        print("SAI duoi vo hai bi hoi lai:", repr(q))


def the(q):
    """duoi thuc the: hoi lai chap nhan; chi ghi lai."""
    global total
    total += 1
    if not im_lang(q):
        nen.append(q)


VI = ("từ đầu tháng 10", "tu dau thang 10")
EN = ("since the beginning of October", "since early October", "since October")
KO = ("10월 초부터",)
# duoi thoi gian chua liet ke: gio, khoang, don vi viet tat, ten ngay/ky viet hoa
TG = ["8h", "14h", "6h30", "2h", "8am", "5pm", "at 8am", "lúc 8h30", "7d", "3w", "2wk", "1y", "30days", "20d",
      "H1", "1H", "4Q", "FY25", "MON", "SUN", "FRI", "TET", "WEEKDAYS", "EXCEPT SUNDAYS", "TRỪ CHỦ NHẬT",
      "BỎ CN", "SAU TẾT", "NGÀY LỄ", "TỚI CUỐI THÁNG", "buổi sáng", "thứ 2", "thứ hai", "tuần 3", "quý 4",
      "trước Tết", "đến cuối tháng", "đến khi có lỗi", "đợt 2", "ca 3 hôm qua", "đến 20", "cho tới 20",
      "except Sundays", "weekdays only", "until the end of the month", "평일만", "주말 빼고", "주말 제외", "어제까지",
      "20일까지", "야간 제외", "line 2 tuần trước", "line 2 vs line 3"]
for pre in VI + EN + KO:
    for x in TG:
        cam(pre + " " + x)
        cam(pre + " " + x + " là bao nhiêu?")
OK = ["", "?", ".", " tới nay", " đến nay", " đến giờ", " hiện tại", " trở lại đây", " nhé", " là bao nhiêu",
      " tới nay là bao nhiêu?"]
for pre in VI:
    for x in OK:
        dung(pre + x)
for q in ("since October so far", "since October to date", "since the beginning of October please"):
    dung(q)
for q in ("10월 초부터 지금까지", "10월 초부터 현재까지", "10월 초부터 지금"):
    dung(q)
# thuc the hop le: hoi lai cung duoc, chi ghi
for pre in VI + EN + KO:
    for x in ("của line 2", "line 2", "model X", "model G5592", "nhóm khuôn", "ca 3", "ca đêm", "for line 2", "of line 2",
              "shift 3", "라인 2", "per day", "theo ngày", "mỗi tuần"):
        the(pre + " " + x)
# cau hoi chuan va dang viet tat
dung("từ đầu tháng 10 tới nay là bao nhiêu?")
for q in ("từ đầu t10", "từ đầu th10", "đầu th10 đến nay", "từ đầu t10 tới nay"):
    total += 1
    f = TE.find(q, H)
    if isinstance(f, dict) and f.get("from") and (f["from"], f["to"]) not in (("2026-10-01", "2026-10-21"), ("2026-10-01", "2026-10-31")):
        fails += 1
        print("SAI viet tat cho khoang la:", q, f.get("from"), f.get("to"))
    elif isinstance(f, dict) and f.get("from") == "2026-10-01" and f.get("to") == "2026-10-31":
        nen.append("%s -> CA THANG 10 (01..31), khong phai den hom nay" % q)
# ReDoS
for q in ("từ đầu tháng 10" + " " * 20000 + "x", "từ đầu tháng 10 " + "nhé " * 5000, "since October " + "line 2 " * 3000,
          "từ đầu tháng 10 " + "8h " * 7000, "10월 초부터" + " 지금" * 5000, "since October " + "A" * 20000):
    total += 1
    t0 = time.process_time()
    TE.find(q[:20000], H)
    if time.process_time() - t0 >= 1.0:
        fails += 1
        print("SAI ReDoS >= 1 s:", q[:30])
if nen:
    print("NEN SUA SAU (hoi lai, khong sai so): %d ca, vd %r" % (len(nen), nen[:3]))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
