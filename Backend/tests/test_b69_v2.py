# -*- coding: utf-8 -*-
"""B69 v2 — co_tu_chi_ky nhan tu ky theo LOP CAU TRUC (khong theo danh sach cum co dinh).

Vong 1 tester: cum ngoai danh sach ("3 ngày trước", "2 weeks ago", "previous month", "lastnight", "어젯밤"...)
lot -> cau bi coi la khong noi ky -> ke thua ky cu cua phien. Moi lop o day thu NHIEU bien the (khong chi cau
tester da go) va bien the khong phai ky cung lop (chan nham te hon: tu choi cau hop le).

Chay:  python tests/test_b69_v2.py   (tu thu muc Backend). Ham thuan, khong mang.
"""
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# (1) so + don vi + truoc/qua/ago/전 — so bang chu so va bang chu, co dau / khong dau
LOP1 = ["3 ngày trước line A", "2 hôm trước", "1 tuần trước", "6 tháng trước", "2 năm trước", "3 giờ trước",
        "2 tiếng trước", "2 ca trước", "hai ngày trước", "ba tuần trc", "mười ngày qua", "vài hôm trước",
        "dăm bữa trước", "ba ngay truoc", "hai tuan qua", "2ngày trước", "2 wk trc", "hai mươi ngày trước",
        "2 weeks ago output", "3 days ago", "a week ago", "an hour ago", "two months ago", "a few days ago",
        "a couple of days ago", "several years ago", "5 shifts ago", "2-week ago", "3 hrs ago",
        "last 3 days", "past two weeks", "previous 2 months", "next 7 days",
        "3일 전 생산량", "2주 전", "2주일 전", "3개월 전", "한 달 전", "두 달 전에", "몇 시간 전", "1년 전",
        "며칠 전", "일주일 전", "지난 3일", "지난 2주"]
# (2) previous/prior/past/last/this/next + don vi / buoi; cach, gach noi, dinh lien
LOP2 = ["previous week output", "previous month output", "prior month", "prev week", "past year", "last day",
        "this evening output", "this afternoon output", "this shift", "next weekend", "this weekend",
        "lastnight output", "last-week output", "last–month", "thisweek", "nextmonth", "Last  Night",
        "LAST-WEEK", "last wk", "last—week", "last−month", "last‐week"]
# (3) viet tat ; (4) tieng Han ; (5) khau ngu vi
LOP3 = ["yday line A", "tmr", "tmrw output", "hqua", "hnay", "wk trc line A", "wk này", "wk qua"]
LOP4 = ["어젯밤 생산량", "어저께 생산량", "금일 생산량", "올 해 생산량", "올해", "지난밤 불량", "금일은"]
LOP5 = ["mới đây line A", "moi day line A", "hồi hôm line A", "hoi hom line A", "hôm bữa line A", "hom bua line A",
        "bữa trước", "hôm vừa rồi line A", "tháng vừa rồi", "tuan vua roi line A", "năm vừa qua", "the other day"]

for ten, ds in (("1", LOP1), ("2", LOP2), ("3", LOP3), ("4", LOP4), ("5", LOP5)):
    for s in ds:
        check("lop %s co tu ky %r" % (ten, s), co_tu_chi_ky(s) is True)
        # NBSP / ZWSP / hoa thuong khong lam lot
        check("lop %s NBSP+HOA %r" % (ten, s), co_tu_chi_ky(s.upper().replace(" ", "\xa0", 1)) is True)

# Chan nham: cung lop cau truc nhung khong chac la ky -> False
KHONG = ["line TODAY01 sản lượng", "máy HQ-UA", "model NAY-3 sản lượng", "lô gần đây nhất của line A",
         "mới đây nhất là lô nào", "which lot ran most recently", "tôi qua line A xem", "bảng này line nào cao nhất",
         "vừa nãy line nào thấp nhất", "PO nào vừa qua QC", "line A3 2 ngày", "A3 ngày trước", "line A3 ngày qua",
         "2 ngày", "3 days", "3 days output", "ago", "this", "last", "next", "previous", "past", "week",
         "last result", "previous answer", "this line", "lastweek1", "XLASTWEEK", "올 해결책", "3일 전체 생산량",
         "2주 전부", "지난", "theo ngày", "ca sáng line A", "sản lượng ca đêm", "ca 2 line A", "vừa rồi line A",
         "tháng 9/2026", "mỗi tuần"]
for s in KHONG:
    check("khong phai ky %r" % s, co_tu_chi_ky(s) is False)

# A9: tu ky sau doan dan dai (truoc day cat 4000 ky tu) van nhan
check("tu ky sau 4000 ky tu", co_tu_chi_ky("line A " * 700 + "hqua") is True)
check("tu ky sau 90k ky tu", co_tu_chi_ky("x " * 45000 + "3 ngày trước") is True)
check("cau dai khong tu ky", co_tu_chi_ky("line A " * 5000) is False)

# ReDoS: 100k ky tu <= 50 ms (lay lan nhanh nhat / 3 de khong do nhieu luc may 113 tai cao)
DAI = ["a" * 100000, "tuần " * 20000, "hôm " * 25000, "3 " * 50000, "1" * 100000, "last " * 20000,
       "a couple of " * 8000, "지난 " * 30000, "한 " * 50000, "​" * 100000, "\xa0" * 100000, "é" * 50000,
       "가" * 100000, "mới " * 25000, "- " * 50000, "2 ngày " * 14000]
for s in DAI:
    ts = []
    for _ in range(3):
        t0 = time.process_time()
        co_tu_chi_ky(s)
        ts.append(time.process_time() - t0)
    check("ReDoS %r 100k <= 50 ms (%.1f ms)" % (s[:6], min(ts) * 1000), min(ts) <= 0.05)

# kieu la
for s in (None, 5, b"hqua", ["hqua"], "", "   "):
    check("kieu la %r -> False" % (s,), co_tu_chi_ky(s) is False)

print("test_b69_v2: %d ca, %d sai" % (total, fails))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
