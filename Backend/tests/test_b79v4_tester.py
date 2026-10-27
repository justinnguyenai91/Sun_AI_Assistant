# -*- coding: utf-8 -*-
"""B79 v4 tester (S1/S3 21/10) — ca pha THEO LOP chua co trong 4 oracle va test_b79v4: duoi gio / ca / tuan / ngay / khoang
nhin lai / quy-FY / le / loai tru (vi, khong dau, en, ko) / so tran / ma dung mot minh / HOA la / ZWSP-NBSP / HOA ca cau;
duoi hop le van ra 01/N..hom nay; ReDoS. 0 Groq, 0 MES. Chay: python tests/test_b79v4_tester.py (tu Backend).
Phan 'CANH BAO' (loai tru DUNG TRUOC cum) in ra nhung KHONG tinh vao loi (ngoai de C26) — xem bao cao tester.
"""
import datetime as dt
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.planner import time_expressions as TE  # noqa: E402

fails = total = 0
H = dt.date(2026, 10, 21)
KY = ("2026-10-01", "2026-10-21")
TIEN_TO = ("từ đầu tháng 10", "tu dau thang 10", "since early October", "10월 초부터")


def khoang(q):
    f = TE.find(q, H)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) else None


def ra_ky(q):
    return any(x["key"] == "since_month" and x["loai"] == "moc" for x in TE.hieu_thoi_gian(q, H))


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def hoi_lai(q):
    check("duoi la %r -> hoi lai" % q, khoang(q) != KY and not ra_ky(q), (khoang(q), ra_ky(q)))


def dung(q):
    check("duoi vo hai %r -> 01/10..21/10" % q, khoang(q) == KY, khoang(q))


# 1. duoi thong tin thoi gian / loai tru: moi tien to x moi duoi
DUOI_LA = (
    "lúc 7 giờ 30", "lúc 7:30", "7:30", "tuần 42", "W42", "tuần này", "hôm qua", "ngày 15", "15/10", "đến 20/10",
    "until the 20th", "to end of month", "10월 20일까지", "오전", "7 ngày", "2 weeks", "quý 4", "Q4", "nửa năm", "FY26",
    "H2", "sau Tết", "không tính chủ nhật", "bỏ CN", "excluding weekends", "주말 제외", "100", "5", "A3", "G5592", "ABC",
    "khong tinh chu nhat", "tru CN", "ngoại trừ thứ 7", "except sundays", "without weekends", "weekdays only",
    "chỉ ngày làm việc", "working days", "đến hết tháng", "đến ngày 20", "by the 20th", "so với tháng trước",
    "vs last month", "and September", "và 9월", "tháng 11", "đầu tuần", "cuối tuần", "hôm nay", "today", "yesterday",
    "sáng nay", "20h", "sau 8h", "trước 5h", "TUẦN 42", "LÚC 8H", "TRỪ CN", "EXCEPT SUNDAYS", "CA 2 HÔM QUA",
    "line 2 7:30", "line 2 FY26", "line T7", "line Q3", "line 2026", "line 2 ABC", "tms tuần 3", "TMS 8h", "TMS và ABC",
    "model G5592-RA0-CW tuần 42", "ca 2 hôm qua", "ca 2 đến ca 3", "line 2 đến line 3", "line 2 tới nay trừ line 3",
    "dưới 5", "top 5", "5 line", "3 ca", "trên 100", "po 2026", "ca 3 ngày 5", "tới 20", "đến 20", "after the holiday",
    "except holidays", "ngày lễ", "trừ ngày lễ", "bỏ lễ", "공휴일", "어제", "이번 주", "지난주", "주말", "2027", "năm ngoái",
    "last year", "compared to last year", "so với cùng kỳ",
)
for p in TIEN_TO:
    for d in DUOI_LA:
        hoi_lai(p + " " + d)

# 2. ky tu vo hinh (ZWSP / NBSP) khong duoc che duoi
for q in ("từ đầu tháng 10​ lúc 8h", "từ đầu tháng 10 lúc 8h", "từ đầu tháng 10​8h", "từ đầu tháng 10 trừ​CN",
          "từ đầu tháng 10 tuần 42", "since early October excluding weekends", "since early October​Q4",
          "10월 초부터​주말 제외", "10월 초부터 20일까지"):
    hoi_lai(q)

# 3. duoi sau cum "toi nay" cung phai trong sach
for q in ("từ đầu tháng 10 tới nay trừ chủ nhật", "từ đầu tháng 10 tới nay lúc 8h", "từ đầu tháng 10 tới nay tuần 42",
          "từ đầu tháng 10 tới nay đến 20/10", "since early October to date excluding weekends", "since early October so far W42",
          "10월 초부터 지금까지 주말 제외", "từ đầu tháng 10 đến nay trừ CN", "từ đầu tháng 10 tới nay Q3",
          "từ đầu tháng 10 tới nay FY25"):
    hoi_lai(q)

# 4. duoi hop le van ra ky
for q in ("từ đầu tháng 10 tới nay sản lượng line 2 TMS bao nhiêu", "since early October OEE of model G5592-RA0-CW",
          "10월 초부터 지금까지 불량률", "từ đầu tháng 10 tới nay, sản lượng line 2 TMS bao nhiêu",
          "tu dau thang 10 toi nay san luong line 2 TMS bao nhieu", "từ đầu tháng 10 sản lượng line 2 TMS",
          "TỪ ĐẦU THÁNG 10 TỚI NAY SẢN LƯỢNG LINE 2", "từ đầu tháng 10 tới nay của line 2 TMS",
          "từ đầu tháng 10 tới nay tỷ lệ NG bao nhiêu", "sản lượng từ đầu tháng 10 tới nay là bao nhiêu",
          "since early October what is the defect rate for line 2 at TMS?", "từ đầu tháng 10 line 2 TMS đạt bao nhiêu %",
          "từ đầu tháng 10 tới nay OEE máy 3 DJVN thế nào", "từ đầu tháng 10 tới nay DJVN sản xuất được bao nhiêu",
          "từ đầu tháng 10 tới nay line 2 TMS sản xuất model G5592-RA0-CW được bao nhiêu",
          "since early October production of FAC01", "10월 초부터 DJVN 생산량 알려줘", "từ đầu tháng 10 theo ngày",
          "since early October by day", "từ đầu tháng 10 tới nay ca sáng", "từ đầu tháng 10 line A3"):
    dung(q)

# 5. ReDoS 20.000 ky tu < 1 s
for q in ("từ đầu tháng 10 " + "ca 2 " * 4000, "since early October " + "7:30 " * 3900, "10월 초부터 " + "오전 " * 6000,
          "từ đầu tháng 10 " + "​" * 19900 + "8h", "since early October " + "to date " * 2400 + "x",
          "từ đầu tháng 10 " + "line A3 " * 2400, "tu dau thang 10 " + "tru CN " * 2800):
    t0 = time.process_time()
    TE.find(q[:20000], H)
    TE.hieu_thoi_gian(q[:20000], H)
    dt_s = time.process_time() - t0
    check("ReDoS %r < 1 s (%.2f s)" % (q[:24], dt_s), dt_s < 1.0, dt_s)

# 6. CANH BAO (khong tinh loi): loai tru / thoi gian DUNG TRUOC cum bi nuot im lang
canh_bao = [q for q in ("không tính chủ nhật từ đầu tháng 10 tới nay", "trừ CN từ đầu tháng 10",
                        "excluding weekends since early October", "except Sundays since early October",
                        "주말 제외 10월 초부터", "8h từ đầu tháng 10", "FY26 từ đầu tháng 10",
                        "từ 8h từ đầu tháng 10 tới nay") if ra_ky(q)]
for q in canh_bao:
    print("CANH BAO (khong tinh) dau cum bi nuot: %r -> since_month 01/10..hom nay" % q)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
