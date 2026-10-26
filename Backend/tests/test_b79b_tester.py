# -*- coding: utf-8 -*-
"""B79b tester S3 — phan DAU cau truoc since_month: lop dau MOI (loai tru khac, gio/khung gio, ky khac, so la, khong dau, HOA,
dau cau) -> HOI LAI; dau hop le da dang -> giu 01/N..hom nay; ReDoS 20k < 1 s. 0 Groq, 0 MES, 0 file."""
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


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def kq(q):
    try:
        f = TE.find(q, H)
    except Exception as e:  # noqa: BLE001
        return "EXC " + repr(e)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) and f.get("from") else None


CUM = {"vi": ("từ đầu tháng 10", "từ đầu tháng 10 tới nay"), "kd": ("tu dau thang 10", "tu dau thang 10 toi nay"),
       "en": ("since early October", "since the beginning of October"), "ko": ("10월 초부터", "10월 초부터 지금까지")}
KY = ("2026-10-01", "2026-10-21")

XAU = {
    "vi": ("bỏ ngày lễ", "ngoại trừ ca đêm", "chỉ ngày thường", "không tính ngày lễ", "bỏ chủ nhật", "chỉ tính ca đêm",
           "ca sáng 6h–14h", "từ 8 giờ", "6h-14h", "ca 2 14h", "tháng trước", "năm ngoái", "W42", "2025", "tuần này",
           "hôm kia", "quý 3", "KHÔNG TÍNH CHỦ NHẬT", "TRỪ CN", "không tính chủ nhật,", "(trừ CN)", "bỏ T7 và CN",
           "chỉ ca ngày", "sau 18h", "9 tháng", "tháng 8", "năm 2024", "giữa tuần", "cuối tuần", "mùa hè"),
    "kd": ("bo ngay le", "ngoai tru ca dem", "chi ngay thuong", "KHONG TINH CN", "tu 8 gio", "thang truoc", "nam ngoai",
           "cuoi tuan", "bo chu nhat"),
    "en": ("only weekdays", "except holidays", "excluding holidays", "EXCLUDING WEEKENDS", "weekdays only", "night shift only",
           "last month", "last year", "W42", "2025", "from 8am", "between 6am and 2pm", "this week", "no sundays"),
    "ko": ("공휴일 빼고", "공휴일 제외", "평일만", "야간 제외", "지난달", "작년", "6시-14시", "8시부터", "주말 빼고"),
}
for lg, daus in XAU.items():
    for d in daus:
        for c in CUM[lg][:2]:
            q = "%s %s" % (d, c)
            check("xau %r" % q, kq(q) is None, kq(q))

# dau xau ket hop voi dau tot (thong tin khac van bi nuot neu khong hoi lai)
for q in ("sản lượng line 2 không tính ngày lễ từ đầu tháng 10", "OEE trừ CN từ đầu tháng 10",
          "OEE only weekdays since early October", "defect rate except holidays since early October",
          "TMS 생산량 공휴일 빼고 10월 초부터", "san luong DJVN bo ngay le tu dau thang 10",
          "sản lượng ca sáng 6h–14h từ đầu tháng 10", "OEE tháng trước từ đầu tháng 10"):
    check("xau+tot %r" % q, kq(q) is None, kq(q))

TOT = {
    "vi": ("sản lượng", "tổng sản lượng", "OEE", "tỷ lệ lỗi TMS", "downtime DJVN", "tính OEE DJVN",
           "cho tôi xem sản lượng TMS", "thống kê dừng máy line 2", "hiệu suất máy 5",
           "tỷ lệ đạt FPY", "sản lượng model G5592-RA0-CW", "tình trạng máy HE01", "kiểm tra tồn kho"),
    "kd": ("san luong", "ty le loi TMS", "hieu suat DJVN", "OEE line 1", "tong san luong"),
    "en": ("OEE", "what is the output", "show me yield", "list the downtime", "give me production of DJVN",
           "average efficiency", "defect rate TMS", "tell me the OEE of line 2", "count of defects", "availability"),
    "ko": ("생산량", "TMS 생산량", "DJVN 가동률", "불량률", "평균 생산성", "라인 2 생산량"),
}
for lg, daus in TOT.items():
    for d in daus:
        for c in CUM[lg][:2]:
            q = ("%s %s" % (d, c)).strip()
            check("tot %r" % q, kq(q) == KY, kq(q))

# CANH BAO (hoi lai thua, chap nhan: khong ra ky sai): in ra, khong tinh hong
for q in ("năng suất line 4 từ đầu tháng 10", "sản lượng khuôn K-12 từ đầu tháng 10", "lỗi top 5 từ đầu tháng 10"):
    r = kq(q)
    check("canh bao %r khong ra ky sai" % q, r is None or r == KY, r)
    if r is None:
        print("CANH BAO hoi lai thua:", q)

# bien the dau cau: HOA, dau cau, khoang trang
for q in ("SẢN LƯỢNG TỪ ĐẦU THÁNG 10", "OEE SINCE EARLY OCTOBER", "sản lượng?? từ đầu tháng 10", "  sản lượng   từ đầu tháng 10 ",
          "OEE: since early October", "Sản lượng, từ đầu tháng 10", "TMS — OEE từ đầu tháng 10"):
    r = kq(q)
    check("hoa/dau cau %r khong ra ky sai" % q, r is None or r == KY, r)

# cac cum vo hai khac van dung
for q in ("sản lượng từ đầu tháng 10 tới nay", "sản lượng từ đầu tháng 10", "OEE since early October"):
    check("goc %r" % q, kq(q) == KY, kq(q))

# khong van / khong crash tren dau la
for q in ("", " ", "từ đầu tháng 10", "since early October", "10월 초부터", "tu dau thang 10", "​ từ đầu tháng 10",
          "-5 từ đầu tháng 10", "số -3 từ đầu tháng 10", "1e9 từ đầu tháng 10", "0 từ đầu tháng 10", "999999 since early October"):
    r = kq(q)
    check("khong van %r" % q, not (isinstance(r, str)), r)
for q in ("từ đầu tháng 10", "since early October", "10월 초부터", "tu dau thang 10"):
    check("chi cum %r -> 01/10..nay" % q, kq(q) == KY, kq(q))
for q in ("-5 từ đầu tháng 10", "số -3 từ đầu tháng 10", "999999 since early October"):
    check("so la %r khong ra ky" % q, kq(q) is None, kq(q))

# ReDoS
for i, s in enumerate(("sản lượng " * 2000, "a" * 20000 + " từ đầu tháng 10", "since " * 3400 + "early October",
                       "trừ " * 5000 + "từ đầu tháng 10", "g5592-ra0-cw " * 1600 + "10월 초부터")):
    t0 = time.process_time()
    try:
        TE.find(s, H)
    except Exception as e:  # noqa: BLE001
        check("redos %d exc" % i, False, e)
    dtm = time.process_time() - t0
    check("redos %d < 1 s (%.2fs)" % (i, dtm), dtm < 1.0, dtm)

print("DAT — 0 loi / %d ca" % total if fails == 0 else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
