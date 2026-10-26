# -*- coding: utf-8 -*-
"""B79b — PHAN DAU cau truoc cum since_month ("tu dau thang N (toi nay)" / "N월 초부터 (지금까지)" / "since (early) <Month>")
theo DANH SACH TRANG nhu duoi (v4): dau chi gom chi so / nha may / thuc the + ma / tu hoi / tu dem -> giu 01/N..hom nay;
co gio, ky khac, loai tru (vi / khong dau / en / ko) -> HOI LAI (find None). Gom cac ca CANH BAO cua test_b79v4_tester.
0 Groq, 0 MES, 0 file. Chay: python tests/test_b79b.py (tu Backend)."""
import datetime as dt
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.planner import time_expressions as TE  # noqa: E402

H = dt.date(2026, 10, 21)
KY = ("2026-10-01", "2026-10-21")
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def khoang(q):
    f = TE.find(q, H)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) and f.get("from") else None


CUM = {"vi": ("từ đầu tháng 10", "từ đầu tháng 10 tới nay"), "kd": ("tu dau thang 10", "tu dau thang 10 toi nay"),
       "en": ("since early October", "since the beginning of October"), "ko": ("10월 초부터", "10월 초부터 지금까지")}

# 1. dau XAU: loai tru / gio / ky khac -> hoi lai
DAU_XAU = {
    "vi": ("không tính chủ nhật", "trừ CN", "trừ chủ nhật", "ngoại trừ ca đêm", "không kể thứ 7", "8h", "từ 8h", "lúc 8 giờ",
           "sáng nay", "hôm qua", "tuần 42", "tuần trước", "Q4", "FY26", "T7", "năm 2025", "năm ngoái", "ngày 5", "ca 3 hôm qua",
           "W42", "H1", "tháng 9 và"),
    "kd": ("khong tinh chu nhat", "tru CN", "hom qua", "tuan 42", "8h", "nam ngoai"),
    "en": ("excluding weekends", "except Sundays", "without weekends", "yesterday", "last week", "Q4", "FY2026", "at 8am",
           "week 42", "in 2025"),
    "ko": ("주말 제외", "일요일 빼고", "어제", "지난주", "작년", "8시"),
}
for lg, daus in DAU_XAU.items():
    for d in daus:
        for c in CUM[lg]:
            q = "%s %s" % (d, c)
            check("1 dau xau %r -> hoi lai" % q, khoang(q) is None, khoang(q))

# 2. dau TOT: chi so / nha may / thuc the + ma / tu hoi -> van 01/10..hom nay
DAU_TOT = {
    "vi": ("sản lượng line 2 TMS", "OEE", "tổng sản lượng g5592-ra0-cw", "cho em xem OEE line HE01", "tỷ lệ lỗi DJVN",
           "sản lượng ca sáng line 3", "tồn kho", "kế hoạch model G5592-RA0-CW", "hiệu suất máy 5", "theo ngày", ""),
    "kd": ("san luong line 2 TMS", "ty le loi", "tong san luong"),
    "en": ("OEE", "what is the total output", "show me defect rate of line 2", "production of TMS", "yield"),
    "ko": ("TMS 라인 2", "생산량", "불량률", "라인 2 생산량"),
}
for lg, daus in DAU_TOT.items():
    for d in daus:
        for c in CUM[lg]:
            q = ("%s %s" % (d, c)).strip()
            check("2 dau tot %r -> 01/10..21/10" % q, khoang(q) == KY, khoang(q))

# 3. ca CANH BAO cua test_b79v4_tester -> nay la ca kiem
for q in ("không tính chủ nhật từ đầu tháng 10 tới nay", "trừ CN từ đầu tháng 10", "excluding weekends since early October",
          "except Sundays since early October", "주말 제외 10월 초부터", "8h từ đầu tháng 10", "FY26 từ đầu tháng 10",
          "từ 8h từ đầu tháng 10 tới nay", "tuần 42 từ đầu tháng 10", "hôm qua từ đầu tháng 10", "Q4 since early October"):
    check("3 CANH BAO cu %r -> hoi lai" % q, khoang(q) is None, khoang(q))

# 4. duoi (v4) khong doi + ma thoi gian FY nhieu chu so
for q, ky in (("từ đầu tháng 10 FY26", None), ("since early October FY2026", None), ("line FY26 từ đầu tháng 10", None),
              ("từ đầu tháng 10 của line 2 nhé", KY), ("since early October so far", KY)):
    check("4 %r -> %s" % (q, ky), khoang(q) == ky, khoang(q))

# 5. ReDoS: dau dai
for s in ("line " * 6000 + "từ đầu tháng 10", "trừ " * 6000 + "từ đầu tháng 10", "x" * 20000 + " since early October"):
    t0 = time.process_time()
    TE.find(s, H)
    TE.hieu_thoi_gian(s, H)
    check("5 ReDoS %r < 1 s" % s[:10], time.process_time() - t0 < 1.0, time.process_time() - t0)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
