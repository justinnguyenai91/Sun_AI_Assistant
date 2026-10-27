# -*- coding: utf-8 -*-
"""B79 v4 (MUSE-C26) — "tu dau thang N" / "since (early) <Month>" / "N월 초부터": ky 01/N..hom nay CHI khi phan sau cum la
DUOI VO HAI (danh sach TRANG). Test theo LOP duoi (khong lap lai cau cua 4 oracle test_b79*): duoi hop le -> ky; moi duoi
thoi gian / loai tru / so sanh / ma dung mot minh / chu HOA la -> HOI LAI (khong bao gio tra 01/N..hom nay roi bo duoi).
0 Groq, 0 MES. Chay: python tests/test_b79v4.py (tu Backend).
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

# tien to: ba ngon ngu, co / khong dau, hoa thuong
TIEN_TO = ("từ đầu tháng 10", "tu dau thang 10", "TỪ ĐẦU THÁNG 10", "since early October", "since the beginning of October",
           "SINCE EARLY OCTOBER", "10월 초부터")


def khoang(q):
    f = TE.find(q, H)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) else None


def ra_ky(q):
    """True neu co phan tu since_month la moc (tra khoang) — dung noi dung that, khong chi find()."""
    return any(x["key"] == "since_month" and x["loai"] == "moc" for x in TE.hieu_thoi_gian(q, H))


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def dung(q):
    check("duoi vo hai %r -> 01/10..21/10" % q, khoang(q) == KY, khoang(q))


def hoi_lai(q):
    # khong duoc la ky 01/10..hom nay (bo duoi im lang) va khong duoc con since_month la moc
    check("duoi la %r -> hoi lai" % q, khoang(q) != KY and not ra_ky(q), (khoang(q), ra_ky(q)))


# 1. Duoi vo hai theo lop (vi / vi khong dau / en / ko)
HOP_LE = {
    "từ đầu tháng 10": ("", ".", "?!", " ", " nhé", " nha ạ", " đến bây giờ", " tới hiện tại", " hiện tại", " vừa rồi",
                        " trở lại đây là bao nhiêu", " tới nay thế nào", " cho em xem nhé", " của TMS", " của DJVN",
                        " FAC01", " DJVN1", " NG", " OEE", " tỷ lệ lỗi", " sản lượng", " yield", " line 3", " line A3",
                        " máy 3", " tổ 2", " model G5592-RA0-CW", " của line CA01", " tới nay của máy 5 ạ",
                        " OEE của line 2 nhé"),
    "tu dau thang 10": ("", " toi nay", " den gio", " hien tai", " nhe", " la bao nhieu", " cua line 4", " san luong",
                        " ty le loi", " model HE01"),
    "since early October": ("", " so far", " to date", " please", " thanks", " for TMS", " for line 3", " on line A3",
                            " OEE", " how much?", " show me the output", " of model G5592-RA0-CW", " total yield",
                            " defect rate"),
    "10월 초부터": ("", " 지금", " 현재", " 지금까지", " 현재까지", " 불량률", " 생산량", " 라인 3", " TMS 생산량은",
                  " 모델 G5592"),
}
for pre, duois in HOP_LE.items():
    for d in duois:
        dung(pre + d)
# ten chi so / nha may o dau cau (tien to) khong lam hong ky
for tien in ("OEE TMS ", "sản lượng DJVN ", "yield of line 2 ", "tổng sản lượng g5592-ra0-cw ", "NG model G5592-RA0-CW "):
    dung(tien + "từ đầu tháng 10")
    dung(tien + "since early October")

# 2. Duoi LA chua co trong 4 oracle: lop gio
GIO = ("lúc 9h", "9h30", "vào 23h", "10h sáng", "lúc 6 giờ", "7:30", "at 7pm", "11am", "lúc 22h30", "10시", "9시부터")
# lop khoang nhin lai / don vi viet tat
KHOANG = ("9d", "12w", "6mo", "2y", "45 days", "3 weeks", "last 14 days", "2 tuần", "5 ngày qua", "14일", "3주")
# lop quy / nua nam / nam tai chinh
QUY = ("Q2", "q1", "H2", "FY26", "FY2026", "quý 2", "nửa năm", "half 2", "1분기", "하반기")
# lop thu / tuan / buoi
THU = ("thứ 3", "thứ tư", "thu 5", "thứ bảy", "chủ nhật", "cuối tuần", "tuần này", "tuần sau", "buổi chiều", "ca sáng hôm qua",
       "on Friday", "this week", "next Monday", "weekend", "월요일", "토요일")
# lop ngay le / su kien
LE = ("sau Tết", "trước Noel", "dịp Giáng sinh", "ngày lễ", "nghỉ lễ", "sau lễ 2/9", "around Christmas", "after Easter",
      "after the holiday", "추석 연휴", "설날 이후")
# lop loai tru / so sanh / dieu kien
LOAI = ("trừ T7", "bỏ chủ nhật", "ngoại trừ ca 3", "không tính ngày nghỉ", "except weekends", "excluding Sundays",
        "without holidays", "so với tháng 9", "so với cùng kỳ", "vs last month", "compared to September", "주말 빼고",
        "일요일 제외", "지난달과 비교", "nhưng bỏ line 2", "và tháng 9")
# lop moc ket thuc khac
KET = ("đến cuối tháng", "tới 25/10", "đến hết quý", "đến ngày 30", "until Friday", "to the end of the month", "through 25th",
       "until October 25", "20일까지", "월말까지", "đến thứ 6", "to 30")
# lop chu HOA la / so tran / ma dung mot minh
HOA = ("ABC", "XYZ KPI2", "SUNDAYS ONLY", "PEAK", "WEEKDAYS", "NIGHT", "HOLIDAY", "RUSH", "BETA", "ZETA")
TRAN = ("15", "20 25", "100", "0", "at 5", "for 2025", "cho tới 20", "of 9")
MA = ("G5592-RA0-CW", "HE01", "CA01", "L01", "a3", "x7", "ab12", "G5592", "12ab", "T7", "W42", "4Q")
KHAC = ("sau đó", "tạm thời", "gần đây", "mùa cao điểm", "đợt 3", "giữa tháng", "hôm qua", "sáng nay", "trước đây", "lần trước",
        "peak season", "recently", "during peaks", "yesterday", "this morning", "last quarter", "휴일", "어제", "오늘까지")

moi = 0
for lop in (GIO, KHOANG, QUY, THU, LE, LOAI, KET, HOA, TRAN, MA, KHAC):
    for pre in ("từ đầu tháng 10", "since early October", "10월 초부터"):
        for d in lop:
            hoi_lai(pre + " " + d)
            moi += 1
check("so duoi la >= 60 (moi lop x 3 tien to)", moi >= 180 and len({d for lop in (GIO, KHOANG, QUY, THU, LE, LOAI, KET, HOA, TRAN, MA, KHAC) for d in lop}) >= 60, moi)
# tien to khong dau / hoa: mau chot
for q in ("tu dau thang 10 luc 9h", "tu dau thang 10 tru chu nhat", "tu dau thang 10 den cuoi thang", "tu dau thang 10 sau tet",
          "TỪ ĐẦU THÁNG 10 EXCEPT SUNDAYS", "SINCE EARLY OCTOBER FY26", "Since Early October 7d"):
    hoi_lai(q)

# 3. Ma co chu so CHI hop le ngay sau danh tu thuc the; chu HOA chi la ten nha may / chi so
for q in ("từ đầu tháng 10 line 3", "từ đầu tháng 10 model HE01", "since early October line A3", "since October machine 5"):
    dung(q)
for q in ("từ đầu tháng 10 G5592-RA0-CW", "từ đầu tháng 10 HE01", "từ đầu tháng 10 của HE01", "since early October CA01",
          "từ đầu tháng 10 line 3 HE01", "từ đầu tháng 10 line T7", "từ đầu tháng 10 line 2026", "từ đầu tháng 10 model 8h",
          "từ đầu tháng 10 TMS ABC", "từ đầu tháng 10 DJVN9", "từ đầu tháng 10 OEEX"):
    hoi_lai(q)

# 4. "until now / till today / up to now" -> hoi lai (chu SP quyet); "so far / to date" van ra ky
for q in ("since early October until now", "since early October till today", "since October up to now"):
    hoi_lai(q)
for q in ("since early October so far", "since October to date"):
    dung(q)

# 5. Doi chung: cac cach noi khac van doc dung
check("doi chung: 'từ đầu tháng 9 tới nay' -> 01/09..21/10", khoang("từ đầu tháng 9 tới nay") == ("2026-09-01", "2026-10-21"))
check("doi chung: 'since early September' -> 01/09..21/10", khoang("since early September") == ("2026-09-01", "2026-10-21"))
check("doi chung: '9월 초부터 지금' -> 01/09..21/10", khoang("9월 초부터 지금") == ("2026-09-01", "2026-10-21"))
check("doi chung: 'tổng sản lượng g5592-ra0-cw từ đầu tháng 10' -> ky", khoang("tổng sản lượng g5592-ra0-cw từ đầu tháng 10") == KY)
check("doi chung: 'tháng 9' van la thang 9", khoang("tháng 9") == ("2026-09-01", "2026-09-30"), khoang("tháng 9"))
check("doi chung: 'từ tháng 9' van la thang 9", khoang("từ tháng 9") == ("2026-09-01", "2026-09-30"), khoang("từ tháng 9"))

# 6. ReDoS: 5 chuoi 20.000 ky tu < 1 s moi chuoi (tong cuc bo: dung "x" cuoi de buoc quet het chuoi)
for q in ("từ đầu tháng 10" + " " * 19980 + "x", "từ đầu tháng 10 " + "nhé " * 4990, "since early October " + "line 2 " * 2850,
          "từ đầu tháng 10 " + "8h " * 6600, "10월 초부터" + " 지금" * 6600 + "x", "since October " + "A" * 19980,
          "từ đầu tháng 10 " + "a-" * 9990):
    t0 = time.process_time()
    TE.find(q[:20000], H)
    TE.hieu_thoi_gian(q[:20000], H)
    dt_s = time.process_time() - t0
    check("ReDoS %r < 1 s (%.2f s)" % (q[:24], dt_s), dt_s < 1.0, dt_s)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
