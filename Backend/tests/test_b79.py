# -*- coding: utf-8 -*-
"""B79 — hoi quy chan deploy (tu 6b45e9f B65-8b-b): "tong san luong g5592-ra0-cw tu dau thang 10" (khong "toi nay")
roi vao mot_phan_ky -> hoi lai thoi gian (test_b65_7_luot2 HONG 5/146). Dung: "tu DAU thang N" = 01/N -> hom nay (nhu
"tu dau thang N toi nay" B65-8b-b); "dau thang N" khong "tu" van hoi lai; khoang "tu dau thang 9 den cuoi thang 10"
khong bi nuot. ko "10월 초부터" cung lop. Sua trong time_expressions.yaml (mot bo doc chung, B64-0).
0 Groq, 0 MES, 0 file. Chay: python tests/test_b79.py (tu Backend).
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.planner import time_expressions as TE  # noqa: E402

fails = total = 0
H = dt.date(2026, 10, 21)


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def khoang(q, h=H):
    f = TE.find(q, h)
    return (f.get("from"), f.get("to")) if isinstance(f, dict) else None


# 1. "tu dau thang N" (khong "toi nay") -> 01/N .. hom nay; kem ma model / line / ca, co dau / khong dau
for tien_to in ("", "tổng sản lượng g5592-ra0-cw ", "sản lượng line A ", "OEE TMS ", "lỗi model G5592-RA0-CW "):
    for cau, ky in (("từ đầu tháng 10", ("2026-10-01", "2026-10-21")),          # thang hien tai
                    ("tu dau thang 10", ("2026-10-01", "2026-10-21")),
                    ("từ đầu tháng 9", ("2026-09-01", "2026-10-21")),           # thang da qua
                    ("từ đầu tháng 1", ("2026-01-01", "2026-10-21")),
                    ("từ đầu tháng 12", ("2025-12-01", "2026-10-21")),          # thang sau -> nam truoc (nhu 'toi nay')
                    ("từ đầu tháng 9 năm 2025", ("2025-09-01", "2026-10-21")),
                    ("từ đầu tháng 9/2025", ("2025-09-01", "2026-10-21")),
                    ("từ đầu tháng 10 tới nay", ("2026-10-01", "2026-10-21"))):
        q = tien_to + cau
        check("1 %r -> %s" % (q, ky), khoang(q) == ky, khoang(q))
check("1 '... từ đầu tháng 10 ca 1' -> 01/10..21/10", khoang("sản lượng từ đầu tháng 10 ca 1") == ("2026-10-01", "2026-10-21"),
      khoang("sản lượng từ đầu tháng 10 ca 1"))

# 2. Giu nguyen: khong "tu" -> hoi lai; khoang hai dau khong bi nuot; nam tuong lai
for q in ("sản lượng đầu tháng 10", "dau thang 10", "cuối tháng 9", "từ đầu tháng 9 đến cuối tháng 10",
          "từ đầu tháng 9 - 15/10", "từ đầu tháng 9 tới cuối tháng 10", "10월 초", "10월 초부터 11월 말까지"):
    ks = [x for x in TE.hieu_thoi_gian(q, H)]
    check("2 %r: khong ra since_month (%s)" % (q, [(x["key"], x.get("loai")) for x in ks]),
          not any(x["key"] == "since_month" for x in ks), ks)
check("2 'từ đầu tháng 9 năm 2030' (tuong lai) khong ra ky", khoang("từ đầu tháng 9 năm 2030") is None,
      khoang("từ đầu tháng 9 năm 2030"))
check("2 'từ tháng 9' giu nhu cu (thang 9)", khoang("từ tháng 9") == ("2026-09-01", "2026-09-30"), khoang("từ tháng 9"))
check("2 'từ đầu tháng' (thang nay) giu nhu cu", khoang("từ đầu tháng") == ("2026-10-01", "2026-10-21"),
      khoang("từ đầu tháng"))

# 3. en / ko cung lop
for q, ky in (("since the beginning of October", ("2026-10-01", "2026-10-21")),
              ("since early September", ("2026-09-01", "2026-10-21")),
              ("output of g5592-ra0-cw since October", ("2026-10-01", "2026-10-21")),
              ("10월 초부터", ("2026-10-01", "2026-10-21")), ("9월 초부터 생산량", ("2026-09-01", "2026-10-21")),
              ("2025년 9월 초부터", ("2025-09-01", "2026-10-21")), ("10월 초부터 지금", ("2026-10-01", "2026-10-21"))):
    check("3 %r -> %s" % (q, ky), khoang(q) == ky, khoang(q))

# 4. Bien: 01/01 hoi "tu dau thang 1" -> 01/01..01/01; 01/01 hoi "tu dau thang 12" -> 01/12 nam truoc
h1 = dt.date(2027, 1, 1)
check("4 01/01/2027 'từ đầu tháng 1'", khoang("từ đầu tháng 1", h1) == ("2027-01-01", "2027-01-01"), khoang("từ đầu tháng 1", h1))
check("4 01/01/2027 'từ đầu tháng 12'", khoang("từ đầu tháng 12", h1) == ("2026-12-01", "2027-01-01"),
      khoang("từ đầu tháng 12", h1))

# 5. B79 v2: "지금까지 / 현재까지" = toi nay (van ra ky); them moc ket thuc / loai tru sau do -> hoi lai
for q, ky in (("9월 초부터 지금까지", ("2026-09-01", "2026-10-21")), ("10월 초부터 현재까지", ("2026-10-01", "2026-10-21"))):
    check("5 %r -> %s" % (q, ky), khoang(q) == ky, khoang(q))
for q in ("10월 초부터 지금까지 어제까지", "10월 초부터 지금까지 제외", "10월 초부터 지금 어제까지", "10월 초부터 까지"):
    check("5 %r hoi lai" % q, khoang(q) is None, khoang(q))

# 6. B79 v3: DUOI HOP LE (danh sach trang) -> 01/10..hom nay; moi duoi khac (ca dang chua tung liet ke) -> hoi lai
OK = ("", "?", " nhé", " ạ", " tới nay", " đến giờ", " trở lại đây", " là bao nhiêu", " của line 2", " ca 3", " ca sáng",
      " tổ 2", " OEE TMS là bao nhiêu", " model HE01", " theo ngày", " theo tuần", " tới nay của line L01 nhé")
for x in OK:
    q = "từ đầu tháng 10" + x
    check("6 duoi hop le %r -> 01/10..21/10" % q, khoang(q) == ("2026-10-01", "2026-10-21"), khoang(q))
for q in ("since early October so far", "since the start of October for line HE01", "since early October by week",
          "10월 초부터 라인 2 생산량은", "10월 초부터 지금까지 불량률"):
    check("6 duoi hop le %r -> 01/10..21/10" % q, khoang(q) == ("2026-10-01", "2026-10-21"), khoang(q))
for x in (" sau lễ", " giữa tháng", " mùa cao điểm", " đợt 2", " T7", " Q3", " 15", " ca đêm trừ T7", " theo ngày trừ chủ nhật",
          " theo ngày tuần trước", " ngoài chủ nhật", " riêng ngày thường", " tạm thời", " gần đây", " lúc 8h", " sáng nay"):
    q = "từ đầu tháng 10" + x
    check("6 duoi la %r -> hoi lai" % q, khoang(q) is None, khoang(q))
for q in ("since early October to 20", "since early October around the 10th", "since early October during peaks",
          "10월 초부터 연휴 전까지", "10월 초부터 평일만"):
    check("6 duoi la %r -> hoi lai" % q, khoang(q) is None, khoang(q))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
