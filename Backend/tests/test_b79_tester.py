# -*- coding: utf-8 -*-
"""B79 tester (S1t) — ca them cho "tu DAU thang N" (khong "toi nay"): lop thang (hien tai / da qua / SAU -> nam truoc),
bien 31/12-01/01, vi khong dau, viet hoa, khoang hai dau khong bi nuot, "dau thang N" khong "tu" van hoi lai, thang vo
nghia, en/ko. 0 Groq, 0 MES, 0 file. Chay: python tests/test_b79_tester.py (tu Backend).
Ca "GHI NHAN" = hanh vi con ho (khong tinh loi), de nguoi phu trach quyet."""
import datetime as dt
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.planner import time_expressions as TE  # noqa: E402

fails = total = 0
H = dt.date(2026, 10, 21)
ghi_nhan = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def khoang(q, h=H):
    f = TE.find(q, h)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) else None


def keys(q, h=H):
    return [(x["key"], x.get("loai")) for x in TE.hieu_thoi_gian(q, h)]


# 1. Viet hoa / dau cau / duoi tu do / khong dau
for q in ("TỪ ĐẦU THÁNG 10", "Từ Đầu Tháng 10", "từ đầu tháng 10.", "từ đầu tháng 10?", "từ đầu tháng 10 tới giờ",
          "từ đầu tháng 10 cho đến giờ", "từ đầu tháng 10 trở lại đây", "từ đầu tháng 10 vừa rồi",
          "từ dau thang 10 toi nay", "sản lượng g5592-ra0-cw từ đầu tháng 10 line 2"):
    check("1 %r -> 01/10..21/10" % q, khoang(q) == ("2026-10-01", "2026-10-21"), khoang(q))

# 2. Khong ra ky (thang vo nghia / dinh liền so)
for q in ("từ đầu tháng 13", "từ đầu tháng 0", "từ đầu tháng 100", "từ đầu tháng 1015", "từ đầu tháng 13 tới nay"):
    check("2 %r khong ra ky" % q, khoang(q) is None, khoang(q))

# 3. Khoang hai dau / ngay cu the sau thang: khong duoc ra since_month im lang
for q in ("từ đầu tháng 10 đến 15/10", "từ đầu tháng 10 tới 20/10", "từ đầu tháng 10 – 20/10", "từ đầu tháng 10 đến ngày 15",
          "từ đầu tháng 10 đến cuối tháng 10", "từ đầu tháng 10 tới hết tháng", "từ đầu tháng 10 tới cuối tuần",
          "từ đầu tháng 10 tới hôm qua", "từ đầu tháng 10 đến hết tuần này", "từ đầu tháng 9 đến đầu tháng 10",
          "từ đầu tháng 9 cho tới cuối tháng 10", "từ đầu tháng 10 tới tuần trước", "từ đầu tháng 10/15",
          "từ đầu tháng 10 so với tháng 9", "từ đầu tháng 10 và tháng 9", "đầu tháng 10", "sản lượng đầu tháng 10"):
    ks = keys(q)
    check("3 %r find=None (hoi lai) (%s)" % (q, ks), khoang(q) is None, khoang(q))

# 4. Moc khac khong bi anh huong
for q, ky in (("từ đầu năm", ("2026-01-01", "2026-10-21")), ("từ đầu tuần", ("2026-10-19", "2026-10-21")),
              ("từ đầu quý", ("2026-10-01", "2026-10-21")), ("từ đầu tháng này", ("2026-10-01", "2026-10-21")),
              ("từ đầu tháng 11", ("2025-11-01", "2026-10-21")), ("từ đầu tháng 9 năm 2025", ("2025-09-01", "2026-10-21"))):
    check("4 %r -> %s" % (q, ky), khoang(q) == ky, khoang(q))

# 5. Bien ngay: 31/12, 01/01, 29/02
for h, q, ky in ((dt.date(2026, 12, 31), "từ đầu tháng 12", ("2026-12-01", "2026-12-31")),
                 (dt.date(2026, 12, 31), "từ đầu tháng 1", ("2026-01-01", "2026-12-31")),
                 (dt.date(2027, 1, 1), "từ đầu tháng 12", ("2026-12-01", "2027-01-01")),
                 (dt.date(2027, 1, 1), "từ đầu tháng 1", ("2027-01-01", "2027-01-01")),
                 (dt.date(2028, 2, 29), "từ đầu tháng 2", ("2028-02-01", "2028-02-29")),
                 (dt.date(2028, 2, 29), "từ đầu tháng 3", ("2027-03-01", "2028-02-29"))):
    check("5 %s %r -> %s" % (h, q, ky), khoang(q, h) == ky, khoang(q, h))

# 6. en / ko
for q, ky in (("since the start of october", ("2026-10-01", "2026-10-21")), ("SINCE EARLY OCTOBER", ("2026-10-01", "2026-10-21")),
              ("since the beginning of October 2025", ("2025-10-01", "2026-10-21")),
              ("since early November", ("2025-11-01", "2026-10-21")),
              ("10월초부터", ("2026-10-01", "2026-10-21")), ("11월 초부터", ("2025-11-01", "2026-10-21")),
              ("2025년 10월 초부터", ("2025-10-01", "2026-10-21")), ("10월 1일부터", ("2026-10-01", "2026-10-01"))):
    check("6 %r -> %s" % (q, ky), khoang(q) == ky, khoang(q))
for q in ("10월 초부터 11월 말까지", "10월 초부터 15일까지", "10월 초부터 10월 15일까지", "9월 초부터 10월 초까지",
          "9월 초부터 9월 말까지", "10월 초", "10월 초부터 11월까지"):
    check("6 %r khong ra ky" % q, khoang(q) is None, khoang(q))

# 7. ReDoS
for s in ("từ đầu tháng " + "1" * 5000, "từ đầu tháng 10 " + "- " * 3000, "10월 초부터 " + "1 " * 3000, "từ đầu " * 2000 + "tháng 10"):
    t0 = time.time()
    TE.find(s, H)
    TE.hieu_thoi_gian(s, H)
    check("7 ReDoS %r %.2fs" % (s[:15], time.time() - t0), time.time() - t0 < 3.0)

# GHI NHAN (khong tinh loi): ko them tu ket thuc khac "지금" van ra since_month 01/10..hom nay, bo qua moc cuoi
# (BAN TRUOC B79 hoi lai) — silent nuoi/noi ky. Cung lop co san: "10월 초부터 지금 어제까지".
# B79 v2 (S1 quyet 06:03): cac ca GHI NHAN tren nay la CA KIEM — con duoi ket thuc / moc khac -> HOI LAI (khong ky),
# khong bao gio bo duoi im lang thanh 01/10..hom nay.
for q in ("10월 초부터 어제까지", "10월 초부터 이번 주까지", "10월 초부터 지난주까지", "10월 초부터 말일까지",
          "10월 초부터 작년까지", "từ đầu tháng 10 2025", "từ đầu tháng 10 năm ngoái", "từ đầu tháng 10 vs tháng 9",
          "từ đầu tháng 10 ngày 5", "từ đầu tháng 10 qua 15/10", "từ đầu tháng 9 tới 1/10",
          "10월 초부터 이번 달 말까지", "10월 초부터 월말까지", "10월 초부터 그저께까지",
          "since the beginning of October until yesterday", "since early October to the 15th",
          "từ đầu tháng 10 tới nay so với tháng 9", "từ đầu tháng 10 trừ chủ nhật", "từ đầu tháng 10 qua tuần trước"):
    check("8 B79v2 %r: con duoi/moc khac -> hoi lai, khong bo duoi (%s)" % (q, khoang(q)), khoang(q) is None, khoang(q))
if ghi_nhan:
    print("GHI NHAN %d ca ho (khong tinh loi): %s" % (len(ghi_nhan), "; ".join(ghi_nhan)))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
