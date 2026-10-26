# -*- coding: utf-8 -*-
"""B64-5c — cac dang thoi gian con hieu sai: nam dung TRUOC thang/quy ("nam 2026 thang 12"), khoang
"D thang M den D thang M", "N thang dau/cuoi nam Y", 지난 N개월/일/주/년, en dash "2026–5".

Mong doi TINH TAY tu lich (khong chep dau ra cua ham), 4 ngay bien:
  - 13/10/2026 (hom nay khi lap ke hoach), 31/12/2026, 01/01/2027, 29/02/2028 (nhuan).
  - Ky co nam ro (thang 12/2026, quy 3/2025, 6 thang dau 2026 = 01/01-30/06, 3 thang cuoi 2025 =
    01/10-31/12) KHONG doi theo ngay.
  - "3 thang 9 den 20 thang 9" thieu nam -> lan gan nhat da bat dau: 13/10/2026, 31/12/2026, 01/01/2027
    -> 2026; 29/02/2028 -> 2027 (03/09/2028 chua toi).
  - "line 2 thang 9" (khong phai khoang) giu luat thang: 2026, 2026, 2026, 2027.
  - 지난 3개월 = 최근 3개월 = tron 3 thang lich ket thuc hom nay: 13/10/2026 -> 14/07..13/10;
    31/12/2026 -> 01/10..31/12; 01/01/2027 -> 02/10/2026..01/01/2027; 29/02/2028 -> 30/11/2027..29/02/2028.
Khong goi Groq / MES. Chay:  python tests/test_b64_5c.py   (tu thu muc Backend).
"""
import io
import os
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D13 = date(2026, 10, 13)
D31 = date(2026, 12, 31)
D01 = date(2027, 1, 1)
D29 = date(2028, 2, 29)
NGAY = (D13, D31, D01, D29)


def ft(q, d):
    f = te.find(q, d)
    return (f["from"], f["to"]) if f else None


def loai(q, d):
    return [x["loai"] for x in te.hieu_thoi_gian(q, d)]


def hoi_lai(q, d):
    return ft(q, d) is None and "hoi_lai" in loai(q, d)


T12_26 = ("2026-12-01", "2026-12-31")
T9_26 = ("2026-09-01", "2026-09-30")
Q3_25 = ("2025-07-01", "2025-09-30")
Y26 = ("2026-01-01", "2026-12-31")


def case_nam_truoc_thang():
    for d in NGAY:
        for q in ("năm 2026 tháng 12", "năm 2026 - tháng 12", "của 2026 tháng 12", "trong 2026 tháng 12",
                  "year 2026 December", "in 2026 December", "NĂM 2026 THÁNG 12", "lỗi năm 2026, tháng 12 line 3",
                  "nam 2026 thang 12", "cua 2026 thang 12", "năm 2026 tháng 12?", "năm 2026​tháng 12",
                  "  năm 2026\xa0tháng 12  ", "year 2026, December", "of 2026 month 12"):
            check("thang 12/2026 %r %s" % (q, d), ft(q, d) == T12_26, (ft(q, d), loai(q, d)))
        check("in 2026 September %s" % d, ft("in 2026 September", d) == T9_26, ft("in 2026 September", d))
        check("nam 2026 thang 09 %s" % d, ft("năm 2026 tháng 09", d) == T9_26, ft("năm 2026 tháng 09", d))
        for q in ("của 2025 quý 3", "năm 2025 quý 3", "in 2025 Q3", "năm 2025 quý III", "trong 2025 - quý 3",
                  "in 2025 quarter 3", "of 2025 Q3"):
            check("quy 3/2025 %r %s" % (q, d), ft(q, d) == Q3_25, (ft(q, d), loai(q, d)))
        # khong chac -> hoi lai
        for q in ("năm 2026 tháng 13", "của 2026 tháng 0", "year 2026 month 13", "của 2026 tuần 3",
                  "của 2026–5", "of 2026–5", "2026–12", "lỗi 2026–5 line A"):
            check("hoi lai %r %s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # ca am: giu ca nam
        for q in ("lỗi năm 2026 - 5 lỗi", "năm 2026 tháng nào cao nhất", "của 2026 theo tháng", "năm 2026",
                  "năm 2026 – 5 lỗi", "năm 2026 quý nào cao nhất", "in 2026 may I see"):
            check("ca nam %r %s" % (q, d), ft(q, d) == Y26 and "hoi_lai" not in loai(q, d), (ft(q, d), loai(q, d)))
        # ca am: khong nuot dang khac
        check("2026-12 van thang 12 %s" % d, ft("2026-12", d) == T12_26, ft("2026-12", d))
        check("thang 9 nam 2026 khong doi %s" % d, ft("tháng 9 năm 2026", d) == T9_26, ft("tháng 9 năm 2026", d))
        check("quy 3/2025 khong doi %s" % d, ft("quý 3/2025", d) == Q3_25, ft("quý 3/2025", d))
        # "nam 2026 thang 12/2025": hai nam mau thuan -> KHONG duoc ra thang 12/2026
        check("nam 2026 thang 12/2025 khong ra 12/2026 %s" % d, ft("năm 2026 tháng 12/2025", d) != T12_26,
              ft("năm 2026 tháng 12/2025", d))
        # khoang thang sau nam: muc khoang van chiem truoc, khong con mot thang 12
        check("nam 2026 thang 12 - thang 1 khong ra mot thang %s" % d,
              ft("năm 2026 tháng 12 - tháng 1", d) != T12_26, ft("năm 2026 tháng 12 - tháng 1", d))
        check("for 2026 quarter 3 van hoi lai %s" % d, hoi_lai("for 2026 quarter 3", d), loai("for 2026 quarter 3", d))
        # tu khac "nam" ("line 2026") khong phai tien to nam
        check("line 2026 thang 9 khong ra 9/2026 theo nam truoc %s" % d,
              ft("line 2026 tháng 9", d) == ft("tháng 9", d), ft("line 2026 tháng 9", d))


def case_khoang_ngay():
    w = {D13: "2026", D31: "2026", D01: "2026", D29: "2027"}
    for d in NGAY:
        y = w[d]
        for q in ("3 tháng 9 đến 20 tháng 9", "từ 3 tháng 9 đến 20 tháng 9", "từ ngày 3 tháng 9 đến ngày 20 tháng 9",
                  "3 tháng 9 - 20 tháng 9", "3 tháng 9 tới 20 tháng 9", "3 thang 9 den 20 thang 9",
                  "3 tháng 9 -> 20 tháng 9", "3 tháng 9 → 20 tháng 9", "3 tháng 9 ~ 20 tháng 9",
                  "3​ tháng 9​ đến​ 20 tháng\xa09", "TỪ 3 THÁNG 9 ĐẾN 20 THÁNG 9"):
            check("khoang %r %s" % (q, d), ft(q, d) == (y + "-09-03", y + "-09-20"), (ft(q, d), loai(q, d)))
        for q, wt in (("từ 1 tháng 9 năm 2025 đến 15 tháng 10 năm 2025", ("2025-09-01", "2025-10-15")),
                      ("1 tháng 9 đến 15 tháng 10 năm 2025", ("2025-09-01", "2025-10-15")),
                      ("20 tháng 12 năm 2025 đến 5 tháng 1 năm 2026", ("2025-12-20", "2026-01-05")),
                      ("1 tháng 2 năm 2028 đến 29 tháng 2 năm 2028", ("2028-02-01", "2028-02-29")),
                      ("1 tháng 9/2025 đến 15 tháng 10/2025", ("2025-09-01", "2025-10-15"))):
            check("khoang co nam %r %s" % (q, d), ft(q, d) == wt, (ft(q, d), loai(q, d)))
        # khong chac -> hoi lai: ngay khong ton tai, vat nam khong ghi nam, viet nguoc
        # vong 3 (dieu phoi): ghi du hai nam ma viet nguoc cung hoi lai — ca cu khoa "tu doi cho" da bo
        for q in ("31 tháng 9 đến 5 tháng 10", "20 tháng 12 đến 5 tháng 1", "20 tháng 9 đến 3 tháng 9",
                  "20 tháng 9 năm 2026 đến 3 tháng 9 năm 2026", "5 tháng 1 năm 2026 đến 20 tháng 12 năm 2025",
                  "1 tháng 12 đến 15 tháng 1 năm 2026", "29 tháng 2 năm 2027 đến 3 tháng 3 năm 2027"):
            check("khoang hoi lai %r %s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # ca am: khong phai khoang -> giu luat thang
        tm = (w[d] + "-09-01", w[d] + "-09-30")
        for q in ("line 2 tháng 9", "2 tháng 9", "lỗi 2 tháng 9 line 3", "tháng 9"):
            check("khong phai khoang %r %s" % (q, d), ft(q, d) == tm, (ft(q, d), loai(q, d)))
        check("3 thang 9 den 20 thang 13 khong la khoang %s" % d,
              (te.find("3 tháng 9 đến 20 tháng 13", d) or {}).get("key") != "date_range",
              te.find("3 tháng 9 đến 20 tháng 13", d))
        # dang cu D/M khong doi
        check("tu 3/9 den 20/9 khong doi %s" % d, ft("từ 3/9 đến 20/9", d) == (y + "-09-03", y + "-09-20"),
              ft("từ 3/9 đến 20/9", d))


def case_n_thang_dau():
    for d in NGAY:
        for q, wt in (("6 tháng đầu năm 2026", ("2026-01-01", "2026-06-30")),
                      ("first 6 months of 2026", ("2026-01-01", "2026-06-30")),
                      ("3 tháng cuối năm 2025", ("2025-10-01", "2025-12-31")),
                      ("lỗi 6 thang dau nam 2026 line 3", ("2026-01-01", "2026-06-30")),
                      ("2 tháng đầu năm 2028", ("2028-01-01", "2028-02-29")),
                      ("1 tháng cuối năm 2026", ("2026-12-01", "2026-12-31")),
                      ("12 tháng đầu năm 2026", Y26),
                      ("6 tháng đầu của năm 2026", ("2026-01-01", "2026-06-30")),
                      ("last 3 months of 2025", ("2025-10-01", "2025-12-31")),
                      ("first 6 months of year 2026", ("2026-01-01", "2026-06-30"))):
            check("N thang dau/cuoi %r %s" % (q, d), ft(q, d) == wt, (ft(q, d), loai(q, d)))
        # B65-8b (chu SP S2): "6 thang dau nam" KHONG nam = nam nay (khong con hoi lai); en "of the year" van hoi lai
        check("6 thang dau nam (vi, khong nam) = nam nay %s" % d, ft("6 tháng đầu năm", d) == ("%d-01-01" % d.year, "%d-06-30" % d.year),
              ft("6 tháng đầu năm", d))
        for q in ("0 tháng đầu năm 2026", "13 tháng đầu năm 2026",
                  "100 tháng cuối năm 2025", "first 6 months of the year", "first 0 months of 2026",
                  "first 13 months of 2026", "6 tháng"):
            check("N thang dau hoi lai %r %s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # B65-8 L1 vong 2 (dieu phoi 17/10): "nam nay" la nam ro -> 6 thang dau cua nam chay, khong hoi lai nua
        check("6 thang dau nam nay %s" % d, ft("6 tháng đầu năm nay", d) == ("%d-01-01" % d.year, "%d-06-30" % d.year),
              ft("6 tháng đầu năm nay", d))
        # ca am: "N thang gan nhat" / "last N months" giu nhu cu
        check("6 thang gan nhat khong doi %s" % d, ft("6 tháng gần nhất", d) == tuple(x.isoformat() for x in te.last_n_range(6, "month", d))
              and ft("6 tháng gần nhất", d) is not None, ft("6 tháng gần nhất", d))
        check("last 6 months khong doi %s" % d, ft("last 6 months", d) == ft("6 tháng gần nhất", d), ft("last 6 months", d))
        check("dau nam 2026 khong co N -> ca nam %s" % d, ft("đầu năm 2026", d) == Y26 or ft("đầu năm 2026", d) is None,
              ft("đầu năm 2026", d))


def case_han():
    w3 = {D13: ("2026-07-14", "2026-10-13"), D31: ("2026-10-01", "2026-12-31"),
          D01: ("2026-10-02", "2027-01-01"), D29: ("2027-11-30", "2028-02-29")}
    for d in NGAY:
        check("지난 3개월 %s" % d, ft("지난 3개월", d) == w3[d], (ft("지난 3개월", d), loai("지난 3개월", d)))
        check("지난3개월 dinh %s" % d, ft("지난3개월 불량", d) == w3[d], ft("지난3개월 불량", d))
        for a, b in (("지난 3달", "최근 3달"), ("지난 2주", "최근 2주"), ("지난 2년", "최근 2년"),
                     ("지난 5일간", "최근 5일"), ("지난 5일 동안", "최근 5일")):
            check("%r == %r %s" % (a, b, d), ft(a, d) == ft(b, d) and ft(b, d) is not None, (ft(a, d), ft(b, d)))
        check("지난 2주 tay %s" % d, ft("지난 2주", d) == ((d.fromordinal(d.toordinal() - 13)).isoformat(), d.isoformat()))
        # "지난 5일" tran: tieng Han hay dung cho "ngay mung 5 vua qua" -> khong chac, hoi lai
        check("지난 5일 hoi lai %s" % d, hoi_lai("지난 5일", d), (ft("지난 5일", d), loai("지난 5일", d)))
        # ca am
        check("지난주 van tuan truoc %s" % d, ft("지난주", d) == ft("last week", d), ft("지난주", d))
        check("지난달 van thang truoc %s" % d, ft("지난달", d) == ft("last month", d), ft("지난달", d))
        check("지난 3주차 khong la 3 tuan gan nhat %s" % d,
              (te.find("지난 3주차", d) or {}).get("key") != "last_n_weeks", te.find("지난 3주차", d))
        check("지난 2026년 khong la last_n %s" % d,
              (te.find("지난 2026년", d) or {}).get("key") != "last_n_years", te.find("지난 2026년", d))


def case_vong2():
    # Vong 2 (tester B64-5c): moi lop co ca am di kem
    for d in NGAY:
        # (1) nam dung truoc khoang thang ap cho ca hai dau
        check("nam 2025 thang 9 den thang 12 @%s" % d, ft("năm 2025 tháng 9 đến tháng 12", d) == ("2025-09-01", "2025-12-31"),
              ft("năm 2025 tháng 9 đến tháng 12", d))
        check("cua 2024 thang 3 - thang 5 @%s" % d, ft("của 2024 tháng 3 - tháng 5", d) == ("2024-03-01", "2024-05-31"),
              ft("của 2024 tháng 3 - tháng 5", d))
        for q in ("năm 2026 tháng 12 đến tháng 1",              # vat sang 2027 hay viet nguoc?
                  "năm 2025 tháng 9 đến tháng 12 năm 2026",     # hai nam
                  "năm 2025 tháng 9 đến tháng 12/2026"):
            check("hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # am: khong tien to nam -> giu luat cu (khong lay nam la)
        check("am: line 2025 thang 9 den thang 12 khong 2025 @%s" % d,
              not (ft("line 2025 tháng 9 đến tháng 12", d) or ("2025",))[0].startswith("2025-09")
              or d.year == 2026, ft("line 2025 tháng 9 đến tháng 12", d))
        # (2) D/M vat nam: dau ngay nam truoc
        for q in ("từ 20/12 đến 5/1", "từ 20/12 tới 5/1"):
            r = ft(q, d)
            check("vat nam %r @%s" % (q, d), r is not None and r[0][5:] == "12-20" and r[1][5:] == "01-05"
                  and int(r[0][:4]) + 1 == int(r[1][:4]) and r[0] <= d.isoformat(), r)  # dau da qua (dang chay thi cuoi o tuong lai, nhu month_span)
        # am: khoang thuan van cung nam; vat xa (> 6 thang) khong chac -> hoi lai
        r = ft("từ 5/1 đến 20/12", d)
        check("am: 5/1 den 20/12 cung nam @%s" % d, r is not None and r[0][:4] == r[1][:4], r)
        check("am: 20/9 den 3/9 hoi lai @%s" % d, hoi_lai("từ 20/9 đến 3/9", d), (ft("từ 20/9 đến 3/9", d), loai("từ 20/9 đến 3/9", d)))
        # vong 3 (dieu phoi): du hai nam ma viet nguoc -> hoi lai, KHONG doi cho (vong 2 khoa doi cho, da bo)
        for q in ("từ 20/12/2026 đến 5/1/2026", "từ 20/9/2026 đến 3/9/2026", "20/9/2026 - 3/9/2026",
                  "20/9/2026 đến 3/9/2026", "from 20 September 2026 to 3 September 2026", "from 20/9/2026 to 3/9/2026"):
            check("du hai nam viet nguoc hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # khong "tu", du nam: thuan chieu ra khoang (truoc chi ra ngay dau)
        for q, wt in (("3/9/2026 đến 20/9/2026", ("2026-09-03", "2026-09-20")),
                      ("3/9/2026 - 20/9/2026", ("2026-09-03", "2026-09-20")),
                      ("20/12/2025 - 5/1/2026", ("2025-12-20", "2026-01-05"))):
            check("khoang D/M/Y khong tu %r @%s" % (q, d), ft(q, d) == wt, ft(q, d))
        check("am: 3/9 - 20/9 (khong nam) khong thanh khoang @%s" % d,
              (te.find("3/9 - 20/9", d) or {}).get("key") != "date_range", te.find("3/9 - 20/9", d))
        check("ngay khong ton tai 31/9/2026 - 3/10/2026 hoi lai @%s" % d, hoi_lai("31/9/2026 - 3/10/2026", d),
              ft("31/9/2026 - 3/10/2026", d))
        # quy: nam dung truoc khoang quy
        for q, wt in (("năm 2026 quý 3 đến quý 4", ("2026-07-01", "2026-12-31")),
                      ("của 2025 quý 1 - quý 2", ("2025-01-01", "2025-06-30")),
                      ("năm 2026 quý III đến IV", ("2026-07-01", "2026-12-31"))):
            check("khoang quy %r @%s" % (q, d), ft(q, d) == wt, ft(q, d))
        for q in ("năm 2026 quý 4 đến quý 3", "năm 2026 quý 3 đến quý 4/2025", "năm 2026 quý 3 đến quý 4 năm 2027"):
            check("khoang quy hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        check("am: nam 2026 quy 3 van mot quy @%s" % d, ft("năm 2026 quý 3", d) == ("2026-07-01", "2026-09-30"),
              ft("năm 2026 quý 3", d))
        # (3) moi gach Unicode nhu en dash
        for g in ("–", "—", "‒", "―", "−"):
            for q in ("năm 2026%s5" % g, "lỗi năm 2026%s5 line 3" % g, "2026%s5 và tháng 9" % g):
                check("gach %r: %r hoi lai @%s" % (g, q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
            # am: co khoang trang hai ben = so dem, giu ca nam
            q = "năm 2026 %s 5 lỗi" % g
            check("am gach %r: %r ca nam @%s" % (g, q, d), ft(q, d) == ("2026-01-01", "2026-12-31"), ft(q, d))
        # (4)(5) nam ngoai 1900..2100: hoi lai, khong nem loi, khong doi thanh 2000
        # khoang ngay: 1900..2100 nhu muc "year"; thang/quy: chi nam 0 (khong dung duoc date) -> hoi lai,
        # 1000/9999 doc nhu cu (cac test bien date.min/date.max o bo khac dua vao "thang 12/9999")
        for z in ("0000", "1000", "9999"):
            kh = ["3 tháng 9 năm %s đến 5 tháng 9 năm %s" % (z, z), "từ 1/9/%s đến 5/9/%s" % (z, z),
                  "năm %s tháng 9" % z]
            th = ["tháng 9 năm %s" % z, "tháng 9/%s" % z, "T9/%s" % z, "quý 3 năm %s" % z,
                  "tháng 9/%s đến tháng 10/%s" % (z, z)]
            for q in kh + th:
                try:
                    ok = hoi_lai(q, d)
                    r = ft(q, d)
                except Exception as e:  # noqa: BLE001
                    ok, r = e, None
                if q in kh or z == "0000":
                    check("nam la %r hoi lai @%s" % (q, d), ok is True, ok)
                else:
                    check("nam la %r khong nem, khong doi nam @%s" % (q, d),
                          not isinstance(ok, Exception) and (r is None or r[0].startswith(z)), (ok, r))
        check("am: thang 9/26 van la 9/2026 @%s" % d, ft("tháng 9/26", d) is not None, ft("tháng 9/26", d))
        # (6) nam truoc thang + ngay; Q<so> nam YYYY
        check("nam 2026 thang 9 ngay 5 @%s" % d, ft("năm 2026 tháng 9 ngày 5", d) == ("2026-09-05", "2026-09-05"),
              ft("năm 2026 tháng 9 ngày 5", d))
        for q in ("năm 2026 tháng 9 ngày 31", "năm 2026 tháng 9 ngày 5/2025", "năm 2026 tháng 9/2025"):
            check("hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        check("Q3 nam 2026 @%s" % d, ft("Q3 năm 2026", d) == ("2026-07-01", "2026-09-30"), ft("Q3 năm 2026", d))
        check("am: LQ3 nam 2026 khong phai quy @%s" % d, ft("LQ3 năm 2026", d) == ("2026-01-01", "2026-12-31"),
              ft("LQ3 năm 2026", d))
        # (7) tieng Anh "D Month to D Month"
        check("3 September to 20 September @%s" % d, (ft("3 September to 20 September", d) or ("",))[0][5:] == "09-03"
              and ft("3 September to 20 September", d)[1][5:] == "09-20", ft("3 September to 20 September", d))
        check("September 3 to September 20, 2025 @%s" % d,
              ft("September 3 to September 20, 2025", d) == ("2025-09-03", "2025-09-20"),
              ft("September 3 to September 20, 2025", d))
        check("31 September to 5 October hoi lai @%s" % d, hoi_lai("31 September to 5 October", d),
              (ft("31 September to 5 October", d), loai("31 September to 5 October", d)))
        check("am: September to October van la khoang thang @%s" % d,
              (te.find("September to October", d) or {}).get("key") == "month_span", te.find("September to October", d))


def case_vong4():
    # Reviewer vong 4: khoang quy khong duoc thu ve mot quy im lang
    Q34 = ("2026-07-01", "2026-12-31")
    for d in NGAY:
        for q, wt in (("năm 2026 quý 3 đến q4", Q34), ("năm 2026 quý 3 đến Q4", Q34), ("năm 2026 Q3 đến Q4", Q34),
                      ("năm 2026 quý 3 đến quý 4", Q34), ("Q3 đến Q4 năm 2026", Q34), ("quý 3 đến quý 4 năm 2026", Q34),
                      ("Q3-Q4 2026", Q34), ("Q3 to Q4 2026", Q34), ("quý 3 đến quý 4/2026", Q34),
                      ("Q3 2025 đến Q4 2026", ("2025-07-01", "2026-12-31")),
                      ("quý 3/2025 - quý 1/2026", ("2025-07-01", "2026-03-31"))):
            check("khoang quy %r @%s" % (q, d), ft(q, d) == wt, ft(q, d))
        for q in ("quý 3 đến quý 4", "Q3-Q4", "Q3 đến Q4", "quý 4 đến quý 3 năm 2026", "Q4 2026 đến Q3 2025",
                  "năm 2026 quý 3 đến Q4 2027", "năm 2026 quý 4 đến Q3",
                  "năm 2026 quý 3 đến quý 5", "quý 3 đến quý 12"):
            check("khoang quy hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # am: khong phai khoang quy -> giu nhu cu
        check("am: q3 loi den 5 = Q3 @%s" % d, (te.find("q3 lỗi đến 5", d) or {}).get("key") == "quarter",
              te.find("q3 lỗi đến 5", d))
        check("am: line Q3 den line Q4 khong thanh khoang @%s" % d,
              (te.find("line Q3 đến line Q4", d) or {}).get("key") == "quarter", te.find("line Q3 đến line Q4", d))
        # B65-8 (H34 chu SP 14/10): hai quy LIEN noi "va" = MOT khoang Q3..Q4 (truoc: hai moc, find lay Q3)
        check("am: quy 3 va quy 4 = mot khoang Q3..Q4 @%s" % d,
              loai("quý 3 và quý 4", d) == ["moc"] and ft("quý 3 và quý 4", d)[0][5:] == "07-01"
              and ft("quý 3 và quý 4", d)[1][5:] == "12-31", (loai("quý 3 và quý 4", d), ft("quý 3 và quý 4", d)))
        check("am: LQ3-LQ4 khong phai quy @%s" % d, te.find("LQ3-LQ4", d) is None and "hoi_lai" not in loai("LQ3-LQ4", d),
              (te.find("LQ3-LQ4", d), loai("LQ3-LQ4", d)))
        check("am: Q3 nam 2026 van mot quy @%s" % d, ft("Q3 năm 2026", d) == ("2026-07-01", "2026-09-30"), ft("Q3 năm 2026", d))


def case_vong5():
    # Dieu phoi vong 5: hai dau la quy (ke ca 0 / >= 5), noi KHOANG -> chi khoang quy dung hoac hoi lai
    Q34 = ("2026-07-01", "2026-12-31")
    for d in NGAY:
        for q, wt in (("2026년 3분기~4분기", Q34), ("2026년 3분기 ~ 4분기", Q34), ("2026년 3분기부터 4분기까지", Q34),
                      ("2026년 3분기-4분기", Q34), ("2025년 3분기~2026년 1분기", ("2025-07-01", "2026-03-31")),
                      ("from the 3rd quarter to the 4th quarter of 2026", Q34),
                      ("the third quarter to the fourth quarter of 2026", Q34),
                      ("3rd quarter through 4th quarter 2026", Q34), ("quarter 3 to quarter 4 2026", Q34),
                      ("the 1st quarter to the 2nd quarter of the year 2025", ("2025-01-01", "2025-06-30"))):
            check("v5 khoang quy %r @%s" % (q, d), ft(q, d) == wt, ft(q, d))
        for q in ("năm 2026 quý 5 đến quý 6", "Q0 đến Q2 năm 2026", "Q0 đến Q4 năm 2026", "năm 2026 Q0 đến Q2",
                  "quý 0 đến quý 2", "Q5-Q6 2026", "Q3 đến Q5 năm 2026", "quý 3 2025 đến quý 9 2026",
                  "3분기 ~ 4분기", "3분기부터 4분기까지", "2026년 4분기~3분기", "2026년 0분기~2분기",
                  "2026년 3분기~5분기", "2026년 4분기~2025년 1분기", "3rd quarter to 4th quarter",
                  "the 4th quarter to the 3rd quarter of 2026", "the 5th quarter to the 6th quarter of 2026",
                  "Q3 2025 đến Q4", "quarter 0 to quarter 2 2026"):
            check("v5 hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # am: mot quy / liet ke / so khong phai quy -> giu nhu cu
        check("v5 am: 2026년 3분기 mot quy @%s" % d, ft("2026년 3분기", d) == ("2026-07-01", "2026-09-30"),
              ft("2026년 3분기", d))
        check("v5 am: 3rd quarter of 2026 mot quy @%s" % d,
              "hoi_lai" not in loai("3rd quarter of 2026", d), loai("3rd quarter of 2026", d))
        # B65-8 (H34 chu SP 14/10): hai quy LIEN noi "va" = MOT khoang Q3..Q4 (truoc: hai moc, find lay Q3)
        check("v5 am: quy 3 va quy 4 mot moc lien @%s" % d, loai("quý 3 và quý 4", d) == ["moc"],
              loai("quý 3 và quý 4", d))
        check("v5 am: 3분기 실적 khong hoi lai @%s" % d, "hoi_lai" not in loai("3분기 실적", d), loai("3분기 실적", d))
        check("v5 am: may 3 den may 5 khong phai quy @%s" % d, "hoi_lai" not in loai("máy 3 đến máy 5", d),
              loai("máy 3 đến máy 5", d))
        check("v5 am: LQ0-LQ5 khong phai quy @%s" % d, loai("LQ0-LQ5", d) == [], loai("LQ0-LQ5", d))


def case_redos():
    mau = ["năm 2026 ", "của 2026 tháng ", "1 tháng 9 ", "6 tháng đầu ", "지난 ", "2026–", "year 2026 ",
           "3 tháng 9 năm ", "first 6 months of ", "năm 2026 - ",
           # vong 2
           "3 September ", "September 3 ", "3 September to ", "Q3 ", "năm 2026 tháng 9 ", "2026—",
           "năm 2025 tháng 9 đến ", "năm 2026 quý 3 ", "năm 2026 quý 3 đến ", "3/9/2026 ", "3/9/2026 - ", "Q3 ", "Q3 đến ", "Q3 đến Q4 ", "quý 3 ", "Q3 2025 ", "Q3 2025 đến Q4 ", "năm 2026 quý 3 đến Q4 ",
           # vong 5: day so dai (mau Han/thu tu \d+ tung bac hai), Han, thu tu, quy 0/5
           "1", "2026년 ", "2026년 3분기~", "3분기 ~ ", "the 3rd quarter to ", "3rd quarter to the ", "Q0 đến ",
           "năm 2026 quý 5 đến ", "quarter 3 to "]
    for m in mau:
        for s in (m * (20000 // len(m)), m + " " * 20000 + "x", m + "​" * 20000):
            t0 = time.process_time()
            te.find(s, D13)
            te.hieu_thoi_gian(s, D13)
            dt = time.process_time() - t0
            check("ReDoS %r x%d < 1s" % (m, len(s)), dt < 1.0, round(dt, 3))


def main():
    for fn in (case_nam_truoc_thang, case_khoang_ngay, case_n_thang_dau, case_han, case_vong2, case_vong4, case_vong5, case_redos):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
