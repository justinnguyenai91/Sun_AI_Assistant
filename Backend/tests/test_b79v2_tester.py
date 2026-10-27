# -*- coding: utf-8 -*-
"""B79 vong 2 tester (S2) — pha lop "tu dau thang N" / "N월 초부터" / "since (the beginning of) <Month>" co THEM duoi.
Luat: sau cum nay con bat ky chu/so khac (moc thoi gian, ket thuc khoang, loai tru, so sanh, nam, ngay N...) thi
KHONG duoc tra 01/N..hom nay im lang (bo duoi) — phai hoi lai (find None / khong phai khoang do) hoac doc dung CA khoang.
Duoi vo hai (tuc la moc cuoi = hom nay) van phai ra 01/N..hom nay. 0 Groq, 0 MES, 0 file.
Nhan "" va thuoc TUAN_TU (ReDoS 20k < 1 s co nguong giay). Chay: python tests/test_b79v2_tester.py (tu Backend).
"""
import datetime as dt
import os
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.planner import time_expressions as TE  # noqa: E402

H = dt.date(2026, 10, 21)
fails = total = 0
loi = {"PHAI": 0, "NEN": 0}


def khoang(q):
    f = TE.find(q, H)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) and f.get("from") else None


def im_lang(q, thang):
    """True neu tra dung 01/N..hom nay (nghia la da bo duoi im lang)."""
    return khoang(q) == (("2026-%02d-01" % thang) if thang <= 10 else ("2025-%02d-01" % thang), "2026-10-21")


def dung(q, thang=10):
    global total, fails
    total += 1
    if not im_lang(q, thang):
        fails += 1
        print("SAI (duoi vo hai mat) ", q, "->", khoang(q))


def hoi_lai(q, thang=10, nhom="PHAI"):
    global total, fails
    total += 1
    if im_lang(q, thang):
        fails += 1
        loi[nhom] += 1
        if loi[nhom] <= 60:  # tranh ngap man hinh; tong so nam o dong ket qua
            print("SAI [LOI %s SUA] bo duoi im lang: %r -> 01/%02d..hom nay" % (nhom, q, thang))


VI_DAU = ("từ đầu tháng 10", "tu dau thang 10", "tổng sản lượng g5592-ra0-cw từ đầu tháng 10", "Từ Đầu Tháng 10")
VI_XAU = ["ngoại trừ chủ nhật", "bỏ chủ nhật", "loại ca đêm", "nhưng không kể T7", "không kể chủ nhật", "trừ chủ nhật",
          "không tính chủ nhật", "loại chủ nhật", "so với tháng 9", "vs tháng 9", "so sánh tháng trước", "và tháng 9",
          "với tháng 9", "của năm 2025", "năm ngoái", "2025", "năm nay", "ngày 5", "hôm qua", "tuần trước",
          "đến hết tuần trước", "tới cuối tháng 11", "đến hết hôm qua", "cho đến hôm qua", "đến ngày 20", "đến 15/10",
          "qua 15/10", "cho tới 20", "đến thứ 6", "đến cuối tuần", "trừ cuối tuần", "ngoại trừ ngày lễ", "hết năm",
          "hết tháng", "trong 5 ngày", "2 tuần", "đến 3 ngày trước", "tính tới tuần trước", "tính đến hôm qua",
          "đến hết quý 3", "đến ngày mai", "đến mùng 5", "tới 15 tháng 10", "ko kể T7", "kể cả chủ nhật",
          "chỉ tính ngày thường", "không bao gồm chủ nhật", "ngoại trừ ca 3", "tháng 10 năm ngoái"]
VI_OK = ["", " ", "?", ".", "!", ",", " tới nay", " đến nay", " đến giờ", " đến bây giờ", " tới hiện tại",
         " trở lại đây", " nhé", " là bao nhiêu", " thế nào"]
for d in VI_DAU:
    for x in VI_XAU:
        hoi_lai(d + " " + x)
    for x in VI_OK:
        dung(d + x)

KO_XAU = ["어제까지", "15일까지", "11월 말까지", "지난주까지", "일요일 제외", "일요일 빼고", "주말 빼고", "주말은 제외",
          "9월과 비교", "작년", "2025년", "5일", "오늘까지", "이번 주까지", "월말까지", "9월 대비", "전년 대비",
          "작년 10월", "일요일 외에", "일요일 말고", "야간 제외", "토요일 포함 안 하고", "2025년 10월까지", "10일까지"]
for x in KO_XAU:
    hoi_lai("10월 초부터 " + x)
for x in ("", " 지금까지", " 현재까지", " 지금", " 현재"):
    dung("10월 초부터" + x)

EN_DAU = ("since the beginning of October", "since early October", "Since the start of October")
EN_XAU = ["until 15 October", "until yesterday", "to the 20th", "through last week", "except weekends",
          "compared with September", "of 2025", "last year", "on the 5th", "excluding Sundays", "vs September",
          "till today", "up to now", "until now", "yesterday", "through the end of November", "up to last Friday",
          "without weekends", "versus last year", "and until the 15th", "minus Sundays", "apart from weekends",
          "besides Sunday", "not counting weekends", "not including Sundays", "by Friday", "before Friday",
          "excl. Sundays", "excl weekends", "but not weekends", "except Sunday", "ending 15 October", "at 5",
          "in 2025", "for 2025", "thru yesterday", "other than weekends", "save for Sundays", "leaving out Sundays",
          "less Sundays", "w/o weekends", "sans weekends"]
for d in EN_DAU:
    for x in EN_XAU:
        hoi_lai(d + " " + x, nhom="PHAI")
    for x in ("", ".", "?", ", please", " for line A", " on line A"):
        dung(d + x)
# "since October 5" / "since Oct 5th" / "since 5 October" la ngay cu the, KHONG phai dau thang
for q in ("since October 5", "since Oct 5th", "since 5 October", "since October 5th", "since Oct 15"):
    total += 1
    k = khoang(q)
    if k == ("2026-10-01", "2026-10-21"):
        fails += 1
        loi["PHAI"] += 1
        print("SAI [LOI PHAI SUA] ngay cu the bi doc la dau thang:", repr(q), "->", k)

# khong duong tinh gia: cau khong thoi gian
for q in ("tổng sản lượng g5592-ra0-cw", "cho em xem lỗi", "since the last release", "hello"):
    total += 1
    if khoang(q):
        fails += 1
        print("SAI duong tinh gia:", q, khoang(q))

# ca chuan van dung
for q, ky in (("tổng sản lượng g5592-ra0-cw từ đầu tháng 10", ("2026-10-01", "2026-10-21")),
              ("từ đầu tháng 9 tới nay", ("2026-09-01", "2026-10-21")),
              ("since early September", ("2026-09-01", "2026-10-21"))):
    total += 1
    if khoang(q) != ky:
        fails += 1
        print("SAI ca chuan", q, khoang(q))

# ReDoS
for q in ("từ đầu tháng 10" + " " * 20000 + "x", "từ đầu tháng 10 " + "ngoại trừ " * 2000, "since the beginning of October" + " " * 20000,
          "10월 초부터" + " " * 20000 + "까지", "từ đầu tháng 10 " + "đến " * 5000, "since early October " + "until " * 3000):
    total += 1
    t0 = time.process_time()
    TE.find(q[:20000] if len(q) > 20000 else q, H)
    if time.process_time() - t0 >= 1.0:
        fails += 1
        print("SAI ReDoS >= 1 s:", q[:30])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
