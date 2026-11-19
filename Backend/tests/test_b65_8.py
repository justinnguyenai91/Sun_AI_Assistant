# -*- coding: utf-8 -*-
"""B65-8 luot 1 — parser thoi gian (time_expressions.py + time_expressions.yaml). 0 Groq, 0 MES, 0 file.

Lop dau vao (khong chi cau mau trong planner):
A. Ky LIEN noi "va / , / & / and / with / vs / 와 / 과 / 및", co / khong dau, ZWSP / NBSP quanh noi -> MOT moc lien
   (H34 chu SP 14/10: Q3..Q4 = 01/07–31/12). Nam viet sau, truoc, moi ky mot nam, khong nam (luat mot ky).
B. Ky ROI ("Q1 va Q3", "thang 1 va thang 3", "T6 T8") -> moi ky mot phan tu loai hoi_lai + nhom "roi", from/to rieng;
   find() None (L4 moi lay rieng). Lon xon ("T2 T8 T3"), "quy 4 va quy 1" khong nam -> hoi lai, khong from/to.
C. Quy khong ton tai (0, 5..99, V, "05") -> hoi lai; "Q5"/"may Q5" tran (ma) khong hoi lai; "tung quy 2026" khong bi bat.
D. Khoang quy / quy-thang: "3~4분기" (khong nam) hoi lai; "2026년 1분기에서 3분기까지", "tu quy 3 toi het quy 4 nam nay",
   "Q3 nam 2026 toi thang 11" -> khoang. Mot dau "Q3 nam 2026 den 15/11" -> hoi lai.
E. 0 ky (지난/최근 0, "0 ngay gan nhat", "last 0 days") -> hoi lai. "dau / cuoi nam 2026", early / end of, 2026년 말 -> hoi lai.
F. Ngay dinh trong ma chu-so (SN / lo / PO / LOT) -> bo qua, khong thanh khoang. Ma "Q1-Q2" + ngay ro -> lay ngay;
   "Q1-Q2" tran -> hoi lai.
G. Moi dau gach Unicode (- ‐ ‑ ‒ – — ― − ~ ～ 〜) va ZWSP quanh gach: khoang ngay / thang / quy. Vat nam.
H. Bat bien find() <-> hieu_thoi_gian(): co hoi_lai -> None; co moc lien phu cau -> find tra moc do.
I. ReDoS: 20 000 ky tu dung cac cau truc moi < 1 s.

Chay: python tests/test_b65_8.py (tu Backend).
"""
import io
import os
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

D = date(2026, 10, 11)          # chu nhat; Q4/2026 dang chay
NGAY = (D, date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 29))
GACH = ("-", "‐", "‑", "‒", "–", "—", "―", "−", "~", "～", "〜")
ZW, NB = "​", " "
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def ft(q, d=D):
    f = te.find(q, d)
    return (f["from"], f["to"]) if f else None


def hs(q, d=D):
    return te.hieu_thoi_gian(q, d)


def gon(q, d=D):
    return [(x["loai"], x.get("nhom"), x["from"], x["to"]) for x in hs(q, d)]


def co_hoi_lai(q, d=D):
    return ft(q, d) is None and any(x["loai"] == "hoi_lai" for x in hs(q, d))


# ---------------------------------------------------------------- A. ky lien
def phan_a():
    lien_q34 = ("2026-07-01", "2026-12-31")
    for q in ("sản lượng Q3 và Q4 năm 2026", "san luong Q3 va Q4 nam 2026", "Q3, Q4 2026", "Q3 & Q4 2026",
              "Q3 and Q4 2026", "quý 3 và quý 4 năm 2026", "quy 3 va quy 4 nam 2026", "QUÝ 3 VÀ QUÝ 4 NĂM 2026",
              "quý 3 với quý 4 năm 2026", "Q3 vs Q4 2026", "Q3 Q4 2026", "2026년 3분기와 4분기", "2026년 3분기 및 4분기",
              "Q3%sva%sQ4%s2026" % (NB, NB, NB), "Q3%s,%sQ4 2026" % (ZW, ZW), "quý 3%svà%squý 4 năm 2026" % (ZW, ZW),
              "quý 3 và quý IV năm 2026", "quý 03 và quý 04 năm 2026", "năm 2026 quý 3 và quý 4"):
        check("A lien %r" % q, ft(q) == lien_q34, (ft(q), gon(q)))
        lien = [x for x in hs(q) if x["loai"] == "moc" and x.get("nhom") == "lien"]
        check("A lien %r: dung 1 moc nhom lien" % q, len(lien) == 1 and len(hs(q)) == 1, gon(q))
    # khong nam: nam cua ky dau theo luat mot ky (lan gan nhat da qua)
    for d, y in ((D, 2026), (date(2027, 1, 1), 2026), (date(2028, 2, 29), 2027)):
        check("A lien khong nam 'quý 3 và quý 4' @%s" % d, ft("quý 3 và quý 4", d) == ("%d-07-01" % y, "%d-12-31" % y),
              ft("quý 3 và quý 4", d))
    check("A nam ngoai", ft("quý 3 và quý 4 năm ngoái") == ("2025-07-01", "2025-12-31"), ft("quý 3 và quý 4 năm ngoái"))
    for q, mong in (("tháng 7 và tháng 8", ("2026-07-01", "2026-08-31")),
                    ("thang 7 va thang 8", ("2026-07-01", "2026-08-31")),
                    ("T7 và T8", ("2026-07-01", "2026-08-31")),
                    ("T8, T9 và T10", ("2026-08-01", "2026-10-31")),
                    ("T8 T9 T10", ("2026-08-01", "2026-10-31")),
                    ("July and August 2026", ("2026-07-01", "2026-08-31")),
                    ("7월과 8월", ("2026-07-01", "2026-08-31")),
                    ("2026년 7월과 8월", ("2026-07-01", "2026-08-31")),
                    ("tháng 12 và tháng 1", ("2025-12-01", "2026-01-31")),          # vat nam, lien
                    ("Q4 2025 và Q1 2026", ("2025-10-01", "2026-03-31")),           # vat nam, moi ky mot nam
                    ("T12/2025 và T1/2026", ("2025-12-01", "2026-01-31")),
                    ("tháng 9 và quý 4 năm 2026", ("2026-09-01", "2026-12-31")),    # khac don vi, lien
                    ("Q1 2026 và Q1 2026", ("2026-01-01", "2026-03-31")),           # lap lai = mot ky
                    ("T8/2026 và T8/2026", ("2026-08-01", "2026-08-31")),
                    ("between November and February", ("2025-11-01", "2026-02-28")),  # between ... and = khoang
                    ("between Q1 and Q3 2026", ("2026-01-01", "2026-09-30"))):
        check("A lien %r" % q, ft(q) == mong, (ft(q), gon(q)))


# ---------------------------------------------------------------- B. ky roi / lon xon
def phan_b():
    for q, mong in (("lỗi Q1 và Q3 năm 2026", [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]),
                    ("loi Q1 va Q3 nam 2026", [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]),
                    ("Q1 and Q3 2026", [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]),
                    ("2026년 1분기와 3분기", [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]),
                    ("tháng 1 và tháng 3", [("2026-01-01", "2026-01-31"), ("2026-03-01", "2026-03-31")]),
                    ("thang 1 va thang 3 nam 2026", [("2026-01-01", "2026-01-31"), ("2026-03-01", "2026-03-31")]),
                    ("T1, T3, T5", [("2026-01-01", "2026-01-31"), ("2026-03-01", "2026-03-31"),
                                    ("2026-05-01", "2026-05-31")]),
                    ("T6 T8", [("2026-06-01", "2026-06-30"), ("2026-08-01", "2026-08-31")]),
                    ("T11 và T2", [("2025-11-01", "2025-11-30"), ("2026-02-01", "2026-02-28")]),
                    ("T8/2025 và T9/2026", [("2025-08-01", "2025-08-31"), ("2026-09-01", "2026-09-30")]),
                    ("11/2025 và 02/2026", [("2025-11-01", "2025-11-30"), ("2026-02-01", "2026-02-28")]),
                    ("January and March 2026", [("2026-01-01", "2026-01-31"), ("2026-03-01", "2026-03-31")]),
                    ("quý 1, quý 2 và quý 4 năm 2026", [("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30"),
                                                       ("2026-10-01", "2026-12-31")]),
                    ("Q1 và tháng 9", [("2026-01-01", "2026-03-31"), ("2026-09-01", "2026-09-30")])):
        g = gon(q)
        check("B roi %r: find None" % q, ft(q) is None, ft(q))
        check("B roi %r: moi ky mot phan tu roi" % q,
              [(x[0], x[1]) for x in g] == [("hoi_lai", "roi")] * len(mong) and [(x[2], x[3]) for x in g] == mong, g)
    # khong chac -> hoi lai tron (khong from/to)
    for q in ("T2 T8 T3", "quý 4 và quý 1", "Q3 2025 và Q4", "Q3 2026 và tháng 11", "Q3 và tháng 11",
              "Q1, Q2 đến Q4", "T7-T9 và T11"):
        check("B khong chac %r -> hoi lai" % q, co_hoi_lai(q), gon(q))
        check("B khong chac %r: khong phan tu roi nao" % q, not any(x[1] == "roi" for x in gon(q)), gon(q))


# ---------------------------------------------------------------- C. quy khong ton tai
def phan_c():
    for q in ("Q0 năm 2026", "quý 5 năm 2026", "quý V năm 2026", "quy 5 nam 2026", "quý 0", "quý 5", "quý V", "quý 05",
              "quý 10", "Q5 2026", "Q5/2026", "năm 2026 Q5", "2026 Q0", "quarter 5", "quarter 0 2026", "5분기", "0분기",
              "năm 2026 quý 5", "năm 2026 quý 0", "Q12 2026"):
        for d in NGAY:
            check("C quy sai %r @%s -> hoi lai" % (q, d), co_hoi_lai(q, d), gon(q, d))
    # Q<so> tran la ma, khong hoi lai; "tung quy 2026" / "4th quarter 2026" khong bi muc quy sai bat
    for q in ("máy Q5", "model Q5-Q6", "mã Q0-12", "Q5"):
        check("C ma %r khong hoi lai" % q, not any(x["key"] == "quarter_invalid" for x in hs(q)), gon(q))
    for q in ("từng quý 2026", "3rd quarter and 4th quarter 2026", "quý Vạn"):
        check("C %r khong phai quy sai" % q, not any(x["key"] == "quarter_invalid" for x in hs(q)), gon(q))
    check("C 'quý 03 năm 2026' = Q3", ft("quý 03 năm 2026") == ("2026-07-01", "2026-09-30"), ft("quý 03 năm 2026"))


# ---------------------------------------------------------------- D. khoang quy
def phan_d():
    for q in ("3~4분기", "3-4분기", "Q3~Q4", "Q3 - Q4"):
        check("D khoang quy khong nam %r -> hoi lai" % q, co_hoi_lai(q), gon(q))
    for q, mong in (("2026년 1분기에서 3분기까지", ("2026-01-01", "2026-09-30")),
                    ("2026년 3분기~4분기", ("2026-07-01", "2026-12-31")),
                    ("2025년 3분기~2026년 1분기", ("2025-07-01", "2026-03-31")),
                    ("từ quý 3 tới hết quý 4 năm nay", ("2026-07-01", "2026-12-31")),
                    ("tu quy 3 toi het quy 4 nam nay", ("2026-07-01", "2026-12-31")),
                    ("quý 3 đến hết quý 4 2026", ("2026-07-01", "2026-12-31")),
                    ("Q3 năm 2026 tới tháng 11", ("2026-07-01", "2026-11-30")),
                    ("Q3 2026 - Q4 2026", ("2026-07-01", "2026-12-31")),
                    ("Q4 2025 - Q1 2026", ("2025-10-01", "2026-03-31"))):
        check("D khoang %r" % q, ft(q) == mong, (ft(q), gon(q)))
    for q in ("sản lượng Q3 năm 2026 đến 15/11", "Q3 2025 đến hết Q4"):
        check("D mot dau %r -> hoi lai" % q, co_hoi_lai(q), gon(q))


# ---------------------------------------------------------------- E. 0 ky, dau / cuoi nam
def phan_e():
    for q in ("지난 0일간", "최근 0일", "지난 0개월", "최근 0주", "0 ngày gần nhất", "0 ngay gan nhat", "last 0 days",
              "last 0 weeks", "0 tháng gần nhất"):
        check("E 0 ky %r -> hoi lai" % q, co_hoi_lai(q), gon(q))
    for q in ("đầu năm 2026", "dau nam 2026", "cuối năm 2025", "cuối tháng 9", "đầu quý 3", "early 2026", "end of 2025",
              "mid-2026", "2026년 말", "9월 초", "3분기 말"):
        check("E mot phan ky %r -> hoi lai" % q, co_hoi_lai(q), gon(q))
    # doi chung: khong bi bat nham
    for q, mong in (("so sánh giữa tháng 9 và tháng 10", ("2026-09-01", "2026-10-31")),
                    ("năm 2026", ("2026-01-01", "2026-12-31")),
                    ("7 ngày gần nhất", ("2026-10-05", "2026-10-11"))):
        check("E doi chung %r" % q, ft(q) == mong, (ft(q), gon(q)))


# ---------------------------------------------------------------- F. ma chu-so
def phan_f():
    for q in ("SN 3/9/2026-20/9/2026-001", "lo A-3/9/2026-20/9/2026", "lô A-3/9/2026-20/9/2026", "PO 20/9/2026-001",
              "LOT-2026-10-04-A123", "SN-3/9/2026", "mã 3/9/2026-A", "LOT-01-31/08/2026"):
        check("F ma %r: khong moc, khong khoang" % q, ft(q) is None and not any(x["loai"] == "moc" for x in hs(q)),
              gon(q))
    check("F 'lỗi mã Q1-Q2 ngày 5/10/2026' -> ngay 5/10",
          ft("lỗi mã Q1-Q2 ngày 5/10/2026") == ("2026-10-05", "2026-10-05"), gon("lỗi mã Q1-Q2 ngày 5/10/2026"))
    check("F 'máy Q3-Q4 tháng 9/2026' -> thang 9",
          ft("máy Q3-Q4 tháng 9/2026") == ("2026-09-01", "2026-09-30"), gon("máy Q3-Q4 tháng 9/2026"))
    check("F 'Q1-Q2' tran -> hoi lai", co_hoi_lai("Q1-Q2"), gon("Q1-Q2"))
    # "01-31/08/2026" gon: ca thang (truoc chi 31/08); "line 3 - 20/9/2026" = ngay 20/9; phut khong la ngay
    check("F gon '01-31/08/2026'", ft("lệnh 01-31/08/2026") == ("2026-08-01", "2026-08-31"), gon("lệnh 01-31/08/2026"))
    check("F 'line 3 - 20/9/2026' = 20/9", ft("line 3 - 20/9/2026") == ("2026-09-20", "2026-09-20"),
          gon("line 3 - 20/9/2026"))
    q = "từ 30/06/2026 16:11 đến 31/07/2026 16:03"
    check("F gio:phut khong thanh ngay", "11 đến" not in " ".join(x["text"] for x in hs(q)), gon(q))


# ---------------------------------------------------------------- G. gach Unicode, ZWSP, vat nam
def phan_g():
    for g in GACH:
        for sep in (g, " %s " % g, "%s%s%s" % (ZW, g, ZW)):
            q = "3/9/2026%s20/9/2026" % sep
            check("G ngay %r" % q, ft(q) == ("2026-09-03", "2026-09-20"), gon(q))
            q = "31/12/2025%s01/01/2026" % sep
            check("G vat nam %r" % q, ft(q) == ("2025-12-31", "2026-01-01"), gon(q))
            q = "T8%sT9" % sep
            check("G thang %r" % q, ft(q) == ("2026-08-01", "2026-09-30"), gon(q))
            q = "Q3%sQ4 2026" % sep
            check("G quy %r" % q, ft(q) == ("2026-07-01", "2026-12-31"), gon(q))
            q = "tháng 8%stháng 9" % sep
            check("G thang chu %r" % q, ft(q) == ("2026-08-01", "2026-09-30"), gon(q))
    check("G T12/2025 - T1/2026", ft("T12/2025 - T1/2026") == ("2025-12-01", "2026-01-31"), gon("T12/2025 - T1/2026"))


# ---------------------------------------------------------------- H. bat bien find <-> hieu_thoi_gian
CAU_H = ("sản lượng Q3 và Q4 năm 2026", "lỗi Q1 và Q3 năm 2026", "tháng 1 và tháng 3", "T8, T9 và T10", "quý 5 năm 2026",
         "3~4분기", "Q3 năm 2026 tới tháng 11", "SN 3/9/2026-20/9/2026-001", "lỗi mã Q1-Q2 ngày 5/10/2026",
         "tháng 9 và quý 4 năm 2026", "between November and February", "đầu năm 2026", "so sánh T9-T7",
         "sản lượng hôm nay và Q3 và Q4 năm 2026")


def phan_h():
    for q in CAU_H:
        for d in NGAY:
            xs, f = hs(q, d), te.find(q, d)
            if any(x["loai"] == "hoi_lai" for x in xs):
                check("H co hoi_lai -> find None %r @%s" % (q, d), f is None, f)
            for x in xs:
                check("H span %r: cau[span] == text" % q, q[x["span"][0]:x["span"][1]] == x["text"], x)
                if x.get("nhom") == "roi":
                    check("H roi %r: loai hoi_lai co from/to" % q, x["loai"] == "hoi_lai" and x["from"] and x["to"], x)
            if f is not None:
                cung = [x for x in xs if x["loai"] == "moc" and (x["from"], x["to"], x["text"]) == (f["from"], f["to"], f["text"])]
                check("H find co moc tuong ung %r @%s" % (q, d), len(cung) == 1, (f, xs))


# ---------------------------------------------------------------- I. ReDoS
def phan_i():
    mau = ("Q3 và " * 3400, "T1, " * 5000, "quý " + " " * 20000 + "x", "đầu năm " * 2500, "3/9/2026-" * 2200,
           "between " * 2500, "và " * 6700, "T8 " + ZW * 20000 + "T9", "1-" * 10000 + "31/08/2026",
           "tháng 9 " + " " * 10000 + "tháng 9 " + " " * 10000, "T1 và " + " " * 20000 + "T3", "Q3 " + "- " * 10000 + "Q4",
           "2026년 3분기~" * 1600, "Q3 2026 và tháng 11 " * 1000, "quý 5 " * 3400, "SN-3/9/2026-" * 1600,
           "T8/2025 " + "," * 20000 + " T9", "1분기와 " * 3400, "early " * 3400, "T1 T3 " * 3400)
    for q in mau:
        t0 = time.process_time()
        try:
            te.find(q, D)
            te.hieu_thoi_gian(q, D)
            loi = None
        except Exception as e:  # noqa: BLE001 — chuoi rac khong duoc nem loi
            loi = e
        dt = time.process_time() - t0
        check("I ReDoS %r... (%d ky tu) < 1 s" % (q[:16], len(q)), dt < 1.0 and loi is None, (round(dt, 2), loi))


# ---------------------------------------------------------------- J. don vi nho + nam tuong doi (dieu phoi 16/10)
# "quy 3 nam nay" truoc ra CA nam (so sai lang le). Gia tri tinh tay theo nam cua ngay chay d.
def _quy(y, q):
    return ("%d-%02d-01" % (y, 3 * q - 2), "%d-%02d-%s" % (y, 3 * q, "31" if q in (1, 4) else "30"))


def _nua(y, h):
    return ("%d-01-01" % y, "%d-06-30" % y) if h == 1 else ("%d-07-01" % y, "%d-12-31" % y)


J_NAY = ("năm nay", "nam nay", "this year", "올해", "금년", "năm  nay")
J_NGOAI = ("năm ngoái", "nam ngoai", "năm trước", "nam truoc", "last year", "작년", "지난해")


def phan_j():
    for d in NGAY:
        for rel, dy in [(r, 0) for r in J_NAY] + [(r, -1) for r in J_NGOAI]:
            y = d.year + dy
            for q in (1, 2, 3, 4):
                ky = _quy(y, q)
                cau = ["quý %d %s" % (q, rel), "quy %d %s" % (q, rel), "Q%d %s" % (q, rel), "q%d %s" % (q, rel),
                       "%s quý %d" % (rel, q), "%s Q%d" % (rel, q), "Q%d of %s" % (q, rel), "quý %d, %s" % (q, rel),
                       "quý %d trong %s" % (q, rel), "%d분기 %s" % (q, rel), "%s %d분기" % (rel, q),
                       "quý %d%s%s" % (q, ZW, rel), "quý %d%s%s" % (q, NB, rel), "doanh số Q%d %s line A" % (q, rel)]
                for c in cau:
                    check("J quy+nam td %r @%s" % (c, d), ft(c, d) == ky, ft(c, d))
            for h, chu in ((1, ("nửa đầu", "nua dau", "H1", "first half of", "1st half of", "상반기")),
                           (2, ("nửa cuối", "nua cuoi", "nửa sau", "H2", "second half of", "2nd half of", "하반기"))):
                for c0 in chu:
                    if c0.startswith(("nửa", "nua")):
                        if not rel.startswith(("năm", "nam")):
                            continue
                        c = "%s %s" % (c0, rel)
                    elif c0[0] in "상하":
                        c = "%s %s" % (rel, c0)
                    elif c0.endswith(" of") and not rel.endswith("year"):
                        continue                   # "first half of" chi di voi nam tieng Anh
                    else:
                        c = "%s %s" % (c0, rel)
                    check("J nua nam+nam td %r @%s" % (c, d), ft(c, d) == _nua(y, h), ft(c, d))
            for m in (1, 2, 12):
                c = "%s tháng %d" % (rel, m)
                last = {1: 31, 2: 29 if y % 4 == 0 else 28, 12: 31}[m]
                check("J nam td truoc thang %r @%s" % (c, d), ft(c, d) == ("%d-%02d-01" % (y, m), "%d-%02d-%d" % (y, m, last)),
                      ft(c, d))
            # don vi tuong doi / so thu tu khong chac + nam tuong doi -> hoi lai
            for c in ("tuần 3 %s" % rel, "tuần trước %s" % rel,
                      "week 3 %s" % rel, "Q5 %s" % rel, "Q0 %s" % rel, "quý 0 %s" % rel):
                check("J hoi lai %r @%s" % (c, d), ft(c, d) is None and co_hoi_lai(c, d), gon(c, d))
            # GS E508: 'thang/quy nay + nam truoc/ngoai' = same period last year, whole (was B65-8 ask back)
            if dy == -1:
                check("J E508 'quy nay %s' @%s" % (rel, d), ft("quý này %s" % rel, d) == _quy(y, (d.month - 1) // 3 + 1),
                      ft("quý này %s" % rel, d))
                check("J E508 'thang nay %s' @%s" % (rel, d), ft("tháng này %s" % rel, d) == _thang(y, d.month),
                      ft("tháng này %s" % rel, d))
            else:
                for c in ("quý này %s" % rel, "tháng này %s" % rel):
                    check("J hoi lai %r @%s" % (c, d), ft(c, d) is None and co_hoi_lai(c, d), gon(c, d))
    # nam so van dung; nua nam khong nam -> hoi lai; ma "line H1" khong la ky
    for c, ky in (("quý 3 năm 2026", _quy(2026, 3)), ("H1 2026", _nua(2026, 1)), ("2026 H2", _nua(2026, 2)),
                  ("nửa cuối năm 2025", _nua(2025, 2)), ("first half of 2026", _nua(2026, 1)),
                  ("2026년 하반기", _nua(2026, 2)), ("3rd quarter 2026", _quy(2026, 3)),
                  ("third quarter of 2025", _quy(2025, 3)), ("3rd quarter this year", _quy(2026, 3)),
                  ("quarter 2 last year", _quy(2025, 2)), ("this year's Q3", _quy(2026, 3))):
        check("J nam so %r" % c, ft(c) == ky, ft(c))
    for c in ("first half of the year", "nửa đầu tháng này", "first half of this month", "nửa cuối quý 3"):
        check("J nua khong nam / nua thang -> hoi lai %r" % c, ft(c) is None and co_hoi_lai(c), gon(c))
    # B65-8b (chu SP S2): "nua dau/cuoi nam" / 상반기 / 하반기 TRAN = nua cua NAM NAY (khong con hoi lai)
    for c, ky in (("nửa đầu năm", _nua(2026, 1)), ("nửa cuối năm", _nua(2026, 2)), ("상반기", _nua(2026, 1)),
                  ("하반기", _nua(2026, 2)), ("6 tháng đầu năm", _nua(2026, 1)), ("6 tháng cuối năm", _nua(2026, 2))):
        check("J2 B65-8b nua nam tran = nam nay %r" % c, ft(c) == ky, ft(c))
    for c in ("line H1", "máy H2 chạy", "ca H1"):
        check("J ma H1/H2 khong la ky %r" % c, ft(c) is None and not hs(c), gon(c))
    # noi voi ky khac: roi / lien / khoang -> theo luat H34, khoang qua nam tuong doi -> hoi lai
    check("J roi 'quy 3 nam nay va quy 4 nam ngoai'", ft("quý 3 năm nay và quý 4 năm ngoái") is None
          and [x.get("nhom") for x in hs("quý 3 năm nay và quý 4 năm ngoái")] == ["roi", "roi"],
          gon("quý 3 năm nay và quý 4 năm ngoái"))
    check("J lien 'quy 4 nam ngoai va quy 1 nam nay'", ft("quý 4 năm ngoái và quý 1 năm nay") == ("2025-10-01", "2026-03-31"),
          ft("quý 4 năm ngoái và quý 1 năm nay"))
    for c in ("từ quý 3 năm ngoái đến nay", "quý 3 năm ngoái đến quý 2 năm nay", "Q3 last year to now"):
        check("J khoang -> hoi lai %r" % c, ft(c) is None and co_hoi_lai(c), gon(c))
    # khong gop qua "so voi" / "va" (hai ky khac nhau) — giu hanh vi cu
    check("J 'quy 3 va nam ngoai' khong gop thanh Q3/2025", ft("quý 3 và năm ngoái") != _quy(2025, 3), ft("quý 3 và năm ngoái"))
    # dot bien: bo buoc gop -> lai ra CA nam (test phai bat duoc)
    goc = te._ky_nam_tuong_doi
    te._ky_nam_tuong_doi = lambda *a, **k: None
    try:
        check("J dot bien bo _ky_nam_tuong_doi -> 'quy 3 nam nay' sai", ft("quý 3 năm nay") != _quy(2026, 3),
              ft("quý 3 năm nay"))
    finally:
        te._ky_nam_tuong_doi = goc
    # ReDoS cau truc moi
    for q in ("quý 3 năm nay " * 1500, "H1 " * 7000, "nửa đầu " * 2500 + "năm", "올해 3분기 " * 2500,
              "Q3" + ZW * 20000 + "năm nay", "first half of " * 1500):
        t0 = time.process_time()
        te.find(q, D)
        te.hieu_thoi_gian(q, D)
        dt = time.process_time() - t0
        check("J ReDoS %r... (%d) < 1 s" % (q[:12], len(q)), dt < 1.0, round(dt, 2))


# ---------------------------------------------------------------- K. vong 2 (tester 17/10): nam sau / nam kia,
# nua nam / N thang dau + nam tuong doi, bo nho "mau khong khop". Truoc: "quy 4 nam sau" ra Q4 NAM NAY, "재작년"
# ra nam ngoai, "nua nam dau nam nay" ra ca nam (sai so lang le).
K_SAU = ("năm sau", "nam sau", "năm tới", "nam toi", "năm kế tiếp", "next year", "내년", "명년")
K_KIA = ("năm kia", "năm trước nữa", "nam truoc nua", "the year before last", "재작년", "지지난해")
K_VI = ("năm", "nam")


def _thang(y, m):
    import calendar
    return ("%d-%02d-01" % (y, m), "%d-%02d-%02d" % (y, m, calendar.monthrange(y, m)[1]))


def phan_k():
    rels = [(r, 1) for r in K_SAU] + [(r, -2) for r in K_KIA] + [(r, 0) for r in J_NAY[:4]] + [(r, -1) for r in J_NGOAI[:5]]
    for d in NGAY:
        for rel, dy in rels:
            y = d.year + dy
            vi = rel.startswith(K_VI)
            en = rel.isascii() and not vi
            ko = not rel.isascii() and not vi
            for q in (1, 2, 3, 4):
                cau = ["Q%d %s" % (q, rel), "%s Q%d" % (rel, q)]
                if vi:
                    cau += ["quý %d %s" % (q, rel), "quy %d %s" % (q, rel), "quý %d, %s" % (q, rel), "quý %d%s%s" % (q, ZW, rel),
                            "quý %d%s%s" % (q, NB, rel), "QUÝ %d %s" % (q, rel.upper())]
                if en:
                    cau += ["Q%d of %s" % (q, rel)]
                if ko:
                    cau += ["%s %d분기" % (rel, q), "%d분기 %s" % (q, rel)]
                for c in cau:
                    check("K quy+nam %r @%s" % (c, d), ft(c, d) == _quy(y, q), ft(c, d))
            for m in (1, 2, 12):
                cau = ["%s tháng %d" % (rel, m)] if vi else []
                if vi:
                    cau += ["tháng %d %s" % (m, rel), "thang %d %s" % (m, rel), "tháng %d, %s" % (m, rel)]
                if ko:
                    cau += ["%s %d월" % (rel, m)]
                for c in cau:
                    check("K thang+nam %r @%s" % (c, d), ft(c, d) == _thang(y, m), ft(c, d))
            # nua nam / N thang dau-cuoi (lop 3 tester)
            cau = []
            if vi:
                cau = [("nửa đầu %s" % rel, _nua(y, 1)), ("nửa năm đầu %s" % rel, _nua(y, 1)),
                       ("nửa năm sau %s" % rel, _nua(y, 2)), ("nửa năm cuối %s" % rel, _nua(y, 2)),
                       ("nua nam dau %s" % rel, _nua(y, 1)), ("6 tháng đầu %s" % rel, _nua(y, 1)),
                       ("6 tháng cuối %s" % rel, _nua(y, 2)), ("3 tháng đầu %s" % rel, ("%d-01-01" % y, "%d-03-31" % y)),
                       ("H1 %s" % rel, _nua(y, 1))]
            if en:
                cau = [("first half of %s" % rel, _nua(y, 1)), ("second half of %s" % rel, _nua(y, 2)),
                       ("H2 %s" % rel, _nua(y, 2))]
                if rel in ("next year", "this year", "last year"):
                    cau += [("first 6 months of %s" % rel, _nua(y, 1)), ("last 6 months of %s" % rel, _nua(y, 2))]
            if ko:
                cau = [("%s 상반기" % rel, _nua(y, 1)), ("%s 하반기" % rel, _nua(y, 2)), ("상반기 %s" % rel, _nua(y, 1))]
            for c, ky in cau:
                check("K nua nam %r @%s" % (c, d), ft(c, d) == ky, ft(c, d))
            # khoang / liet ke lien ghep nam tuong doi o cuoi
            if vi:
                for c, ky in (("tháng 1 đến tháng 3 %s" % rel, (_thang(y, 1)[0], _thang(y, 3)[1])),
                              ("Q1 đến Q2 %s" % rel, (_quy(y, 1)[0], _quy(y, 2)[1])),
                              ("quý 3 và quý 4 %s" % rel, (_quy(y, 3)[0], _quy(y, 4)[1]))):
                    check("K khoang+nam %r @%s" % (c, d), ft(c, d) == ky, ft(c, d))
            # don vi tuong doi / so khong ton tai + nam -> hoi lai (khong doan)
            for c in ("tuần 3 %s" % rel, "Q5 %s" % rel, "quý 0 %s" % rel):
                if vi or not c.startswith(("tuần", "quý 0")):
                    check("K hoi lai %r @%s" % (c, d), co_hoi_lai(c, d), gon(c, d))
            # GS E508: 'thang/quy nay + nam truoc/ngoai' = same period last year, whole (was B65-8 ask back)
            if vi:
                if dy == -1:
                    check("K E508 'quy nay %s' @%s" % (rel, d), ft("quý này %s" % rel, d) == _quy(y, (d.month - 1) // 3 + 1),
                          ft("quý này %s" % rel, d))
                    check("K E508 'thang nay %s' @%s" % (rel, d), ft("tháng này %s" % rel, d) == _thang(y, d.month),
                          ft("tháng này %s" % rel, d))
                else:
                    for c in ("quý này %s" % rel, "tháng này %s" % rel):
                        check("K hoi lai %r @%s" % (c, d), co_hoi_lai(c, d), gon(c, d))
        # cum nam dung rieng
        for c, dy in (("năm sau", 1), ("next year", 1), ("내년", 1), ("Sang năm", 1), ("năm kia", -2), ("재작년", -2),
                      ("năm trước nữa", -2), ("the year before last", -2), ("năm ngoái", -1), ("작년", -1)):
            check("K nam rieng %r @%s" % (c, d), ft(c, d) == ("%d-01-01" % (d.year + dy), "%d-12-31" % (d.year + dy)), ft(c, d))
    # khong phai nam sau: so luong nam, "nam sau" khong dau dung rieng (= nằm sau), "sau khi"
    for c in ("3 năm sau", "một năm sau", "những năm tới", "các năm tới", "IDX nam SAU CREATE TABLE", "sang nam",
              "hằng năm sau khi chốt sổ", "năm sau khi lắp máy", "nửa năm"):
        check("K khong la ky %r" % c, ft(c) is None and not any(x["loai"] == "moc" for x in hs(c)), gon(c))
    # hoi lai giu nguyen (dieu phoi): khong nam / tuan / ky khong ton tai
    for c in ("tuần 3 năm nay", "tuần 1 năm sau", "quý 5", "tuần 53", "nửa năm sau", "tháng 13 năm sau",
              "quý 5 năm sau", "first 6 months of the year", "Q0 next year"):
        check("K hoi lai giu %r" % c, co_hoi_lai(c), gon(c))
    # 재작년 / nam truoc nua KHONG con la nam ngoai
    for c in ("재작년 3분기", "quý 3 năm trước nữa", "재작년 3월", "tháng 3 năm trước nữa"):
        check("K khong ra nam ngoai %r" % c, ft(c) is not None and ft(c)[0].startswith("2024"), ft(c))
    # bo nho mau khong khop: lan goi lai cung ket qua; thay _compute sau khi da nho van thay doi hanh vi
    for c in ("quý 4 năm sau", "1" * 3000, "nửa năm đầu năm nay doanh số", "tháng 8 và tháng 10"):
        a = (te.hieu_thoi_gian(c, D), te.find(c, D))
        b = (te.hieu_thoi_gian(c, D), te.find(c, D))
        check("K bo nho cung ket qua %r" % c[:20], a == b, (a, b))
    goc = te._compute
    te._compute = lambda *a, **k: None
    try:
        check("K bo nho khong giu ket qua (thay _compute)", te.find("quý 4 năm sau", D) is None
              and not te.hieu_thoi_gian("quý 4 năm sau", D), gon("quý 4 năm sau"))
    finally:
        te._compute = goc
    # dot bien: bo nam tuong doi trong N thang dau -> "6 thang dau nam sau" khong con ra H1/2027
    goc = te._nam_tu_nhom
    te._nam_tu_nhom = lambda *a, **k: None
    try:
        check("K dot bien _nam_tu_nhom bi bat", ft("6 tháng đầu năm sau") != _nua(2027, 1), ft("6 tháng đầu năm sau"))
    finally:
        te._nam_tu_nhom = goc
    # ReDoS mau moi (find + hieu; nguong rong tranh HONG gia do tai)
    for q in ("năm sau " * 2500, "tháng 1 năm sau " * 1200, "nửa năm đầu năm nay " * 1000, "재작년 3분기 " * 2500,
              "Q3" + ZW * 20000 + "năm sau", "thang 1" + " " * 20000 + "nam sau", "6 tháng đầu năm " * 1500,
              "năm trước " * 2500 + "nữa", "tháng 1 " * 3000 + "năm tới"):
        t0 = time.process_time()
        te.find(q, D)
        te.hieu_thoi_gian(q, D)
        dt = time.process_time() - t0
        check("K ReDoS %r... (%d) < 1 s" % (q[:12], len(q)), dt < 1.0, round(dt, 2))


# ============================================================== L2 (dieu phoi 17/10/2026)
# L. "nay" dung rieng = hom nay khi cau co dau; khong dau / cum khac nghia giu nhu cu.
L_NAY_CO = ("sản lượng TMS nay thế nào", "Bạn thấy sản lượng TMS nay thế nào ?", "lỗi DJVN1 nay bao nhiêu",
            "SẢN LƯỢNG TMS NAY THẾ NÀO", "sản lượng TMS" + ZW + "nay" + ZW + "thế nào", "sản lượng TMS" + NB + "nay thế nào",
            "FAC01 nay chạy mấy line?", "sáng nay lỗi gì", "OEE nay, nhà máy TMS")
L_NAY_KHONG = ("san luong TMS nay the nao", "may nay loi gi", "nay mai giao hàng", "giao hàng nay mai", "NAY MAI giao",
               "sản lượng từ nay về sau", "sản lượng từ nay", "từ" + ZW + " nay lỗi gì", "đến nay sản lượng bao nhiêu",
               "tới nay lỗi gì", "lỗi xưa nay", "lâu nay lỗi gì", "trước nay lỗi gì", "từ trước tới nay lỗi gì",
               "dạo nay lỗi gì", "ngày nay lỗi gì", "mấy nay lỗi gì", "bấy nay lỗi gì", "tháng nay lỗi gì",
               "lỗi bonay", "nayy lỗi", "lỗi nay2 gì", "sản lượng hiện nay")


def _co_today_nay(q, d=D):
    return any(x["key"] == "today" and x["text"].lower() == "nay" for x in hs(q, d))


def phan_l():
    import unicodedata
    for d in NGAY:
        for q in L_NAY_CO + tuple(unicodedata.normalize("NFD", q) for q in L_NAY_CO[:3]):
            check("L nay=hom nay %r @%s" % (q, d), ft(q, d) == (d.isoformat(), d.isoformat()), (ft(q, d), hs(q, d)))
        for q in L_NAY_KHONG:
            check("L nay khong phai hom nay %r @%s" % (q, d), not _co_today_nay(q, d), hs(q, d))
    # cu giu: "tháng nay" = thang nay, "hiện nay" = now, "nay ban the nao" dau cau van la today (find) nhu cu
    check("L thang nay", te.find("tháng nay lỗi gì", D)["key"] == "this_month", te.find("tháng nay lỗi gì", D))
    check("L hien nay = now", te.find("sản lượng hiện nay", D)["key"] == "now", te.find("sản lượng hiện nay", D))
    for q in ("nay ban the nao", "nay bạn thế nào", "nay nhà máy TMS chạy mấy line"):
        check("L dau cau %r find nhu cu (today)" % q, ft(q) == (D.isoformat(), D.isoformat()), ft(q))
    check("L 'nay mai' dau cau -> None", te.find("nay mai giao hàng", D) is None, te.find("nay mai giao hàng", D))


# M. Khung gio: mot ngay (mac dinh hom nay) + gio_tu/gio_den; hoi lai khi qua nua dem / gio dau tuong lai / sai.
def _gio_gia(d, h, mi):
    import datetime as _dt
    from app.dw import gio_vn
    cu = gio_vn.bay_gio
    gio_vn.bay_gio = lambda now=None: _dt.datetime(d.year, d.month, d.day, h, mi, tzinfo=gio_vn.VN)
    return cu


def _khung(q, d=D):
    f = te.find(q, d)
    return (f["from"], f["gio_tu"], f["gio_den"]) if f and f.get("key") == "time_window" else f


M_CO = (("sản lượng từ 19h04 đến 20h04", "19:04", "20:04"), ("19:04–20:04 lỗi gì", "19:04", "20:04"),
        ("19:04 - 20:04", "19:04", "20:04"), ("lỗi 7h-9h30", "07:00", "09:30"), ("lỗi 7H—9H30", "07:00", "09:30"),
        ("từ 7 giờ đến 9 giờ 30 phút", "07:00", "09:30"), ("từ lúc 19h04 đến 20h04 có bao nhiêu serial", "19:04", "20:04"),
        ("tu 19h04 den 20h04", "19:04", "20:04"), ("từ 19h04" + ZW + " đến" + ZW + "20h04", "19:04", "20:04"),
        ("output from 7pm to 8pm", "19:00", "20:00"), ("7-8pm output", "19:00", "20:00"),
        ("7:30 am to 9 am", "07:30", "09:00"), ("12am to 1am", "00:00", "01:00"), ("19:00 to 20:00", "19:00", "20:00"),
        ("19시~20시 생산량", "19:00", "20:00"), ("19시부터 20시까지", "19:00", "20:00"), ("오후 7시~8시", "19:00", "20:00"),
        ("19시 30분~20시", "19:30", "20:00"), ("từ 0h đến 1h", "00:00", "01:00"), ("từ 20h đến 24h", "20:00", "24:00"))
M_HOI = ("từ 22h đến 2h", "từ 9h đến 9h", "từ 21h45 đến 23h", "từ 25h đến 26h", "19:75–20:00", "13pm to 14pm",
         "tháng 9 từ 7h đến 9h", "từ 7h đến 8h và từ 9h đến 10h", "tuần này từ 7h đến 9h", "từ 24h đến 1h")
M_KHONG = ("từ 19 đến 20", "from 7 to 8", "line 7-9", "tỉ lệ 1:2", "lô 3/9-5/9", "model 7h", "T7-T9", "ca 1-2",
           "1:30", "lot A19:04-20:04", "19.04-20.04")


def phan_m():
    cu = _gio_gia(D, 21, 30)
    try:
        for q, a, b in M_CO:
            check("M khung %r" % q, _khung(q) == (D.isoformat(), a, b), (_khung(q), hs(q)))
            x = [y for y in hs(q) if y["key"] == "time_window"]
            check("M khung 1 cum moc, span = text %r" % q, len(x) == 1 and x[0]["loai"] == "moc"
                  and q[x[0]["span"][0]:x[0]["span"][1]] == x[0]["text"], x)
        for q in M_HOI:
            check("M hoi lai %r" % q, te.find(q, D) is None
                  and any(y["loai"] == "hoi_lai" and y["key"] == "time_window" for y in hs(q)), (te.find(q, D), hs(q)))
        for q in M_KHONG:
            check("M khong phai khung gio %r" % q, not any(y["key"] == "time_window" for y in hs(q)), hs(q))
        # ngay khac trong cau
        check("M hom qua", _khung("lỗi 7h-9h30 hôm qua") == ("2026-10-10", "07:00", "09:30"), _khung("lỗi 7h-9h30 hôm qua"))
        check("M ngay ro", _khung("ngày 5/10/2026 từ 7h đến 9h") == ("2026-10-05", "07:00", "09:00"),
              _khung("ngày 5/10/2026 từ 7h đến 9h"))
        check("M hom qua gio 'tuong lai' cua hom nay van duoc", _khung("hôm qua từ 22h đến 23h")
              == ("2026-10-10", "22:00", "23:00"), _khung("hôm qua từ 22h đến 23h"))
        check("M tu 21h den 22h (gio cuoi chua toi, gio dau da qua) -> ky mo, duoc",
              _khung("từ 21h đến 22h") == (D.isoformat(), "21:00", "22:00"), _khung("từ 21h đến 22h"))
        check("M ky theo hom nay (app tra nguyen van khung gio)", te.ky_theo_hom_nay("time_window"))
    finally:
        from app.dw import gio_vn
        gio_vn.bay_gio = cu
    # ranh nua dem / 31-12
    cu = _gio_gia(D, 0, 5)
    try:
        check("M 00:05 tu 0h den 0h04", _khung("từ 0h đến 0h04") == (D.isoformat(), "00:00", "00:04"), _khung("từ 0h đến 0h04"))
        check("M 00:05 tu 0h10 den 1h -> hoi lai", te.find("từ 0h10 đến 1h", D) is None, hs("từ 0h10 đến 1h"))
    finally:
        from app.dw import gio_vn
        gio_vn.bay_gio = cu
    c31, n1 = date(2026, 12, 31), date(2027, 1, 1)
    cu = _gio_gia(c31, 23, 30)
    try:
        check("M 31/12 23:30 tu 22h den 23h", _khung("từ 22h đến 23h", c31) == ("2026-12-31", "22:00", "23:00"),
              _khung("từ 22h đến 23h", c31))
        check("M 31/12 tu 23h den 24h", _khung("từ 23h đến 24h", c31) == ("2026-12-31", "23:00", "24:00"),
              _khung("từ 23h đến 24h", c31))
    finally:
        from app.dw import gio_vn
        gio_vn.bay_gio = cu
    cu = _gio_gia(n1, 0, 30)
    try:
        check("M 01/01 hom qua 22h-23h = 31/12", _khung("hôm qua từ 22h đến 23h", n1) == ("2026-12-31", "22:00", "23:00"),
              _khung("hôm qua từ 22h đến 23h", n1))
        check("M 01/01 00:30 tu 23h den 24h hom nay -> hoi lai", te.find("từ 23h đến 24h", n1) is None)
    finally:
        from app.dw import gio_vn
        gio_vn.bay_gio = cu


# N. Ky hoan toan o tuong lai: co tuong_lai (find + hieu_thoi_gian); mot phan tuong lai / qua khu khong co.
N_TL = (("năm sau", "2027-01-01"), ("sản lượng quý 1 năm sau", "2027-01-01"), ("next year output", "2027-01-01"),
        ("내년 생산량", "2027-01-01"), ("tháng 1 năm sau", "2027-01-01"), ("ngày 20/10/2026", "2026-10-20"))
N_KHONG = ("tháng này", "năm nay", "quý này", "tuần này", "hôm nay", "sản lượng TMS nay thế nào", "năm ngoái",
           "tháng 9", "this year", "올해")


def phan_n():
    for q, tu in N_TL:
        f = te.find(q, D)
        check("N tuong_lai %r" % q, bool(f) and f["from"] == tu and f.get("tuong_lai") is True, f)
        check("N tuong_lai trong hieu_thoi_gian %r" % q,
              any(x.get("tuong_lai") is True for x in hs(q) if x["loai"] == "moc"), hs(q))
    for q in N_KHONG:
        f = te.find(q, D)
        check("N khong tuong_lai %r" % q, f is None or "tuong_lai" not in f, f)
        check("N khong tuong_lai (hs) %r" % q, not any("tuong_lai" in x for x in hs(q)), hs(q))
    # 31/12: "năm sau" van tuong lai; 01/01: "năm nay" khong
    check("N 31/12 nam sau", te.find("năm sau", date(2026, 12, 31)).get("tuong_lai") is True)
    check("N 01/01 nam nay", "tuong_lai" not in te.find("năm nay", date(2027, 1, 1)))


# Q. Vong sua 2 (tester L2): sua theo LOP.
#  Q1 phut chi dinh lien gio ("9h10", "9h10p", "9:10", "9 giờ 10 phút"); so / ngay dung sau la thanh phan rieng.
#  Q2 khung + tu chi ngay/thu chua doc (bang time_window_tu_ngay) -> hoi lai, khong ngam hom nay.
#  Q3 >= 2 moc gio le ngoai khung ("tu 7h hom qua den 9h") -> hoi lai, khong tra ca ngay.
#  Q4 cau tron ky tuong lai + ky da qua: find giu moc khong tuong lai, _cau_ky_tuong_lai khong bao "chua toi".
#  Q5 bang danh tu huong tuong lai (du bao, muc tieu, don hang, due, 납기...) -> di tiep.
Q_PHUT = (("từ 7h10 đến 9h10", "07:10", "09:10"), ("từ 7h10p đến 9h10p", "07:10", "09:10"),
          ("từ 7 giờ 10 phút đến 9 giờ 20 phút", "07:10", "09:20"), ("từ 7:10 đến 9:10", "07:10", "09:10"),
          ("7h-9h 10 máy", "07:00", "09:00"), ("7h-9h 20 lỗi", "07:00", "09:00"), ("7h-9h, 15 serial", "07:00", "09:00"))
Q_NGAY_RO = (("từ 7h đến 9h 31/12/2025", "2025-12-31"), ("7h-9h ngày 10/10", "2026-10-10"),
             ("7h-9h hôm qua", "2026-10-10"), ("7h-9h hôm kia", "2026-10-09"), ("어제 7시-9시", "2026-10-10"), ("yesterday 7:00-9:00", "2026-10-10"))
Q_HOI = ("7h-9h 10/10", "7h-9h 10-10", "7h-9h 10.10", "7h-9h ngày mai", "7h-9h mai", "7h-9h ngày kia",
         "7h-9h thứ hai", "7h-9h thứ 3", "7h-9h chủ nhật", "7h-9h hôm trước", "ngày mai từ 7h đến 9h",
         "7am to 9am tomorrow", "7am to 9am on Monday", "7am-9am sat", "내일 7시-9시", "월요일 7시~9시",
         "từ 7h hôm qua đến 9h", "từ 7h ngày 10/10/2026 đến 9h", "7h sáng hôm qua tới 9h", "from 7am yesterday to 9am",
         "어제 7시부터 오늘 9시까지")
Q_KHONG_DOI = ("sản lượng lúc 7h", "model 7h sản lượng hôm qua", "sản lượng 24h qua", "line 12h")
Q_TRON = ("sản lượng năm sau và năm nay", "sản lượng năm nay và năm sau", "sản lượng tháng này và tháng sau",
          "next year vs this year output", "올해와 내년 생산량")
# ky tuyet doi tron: find giu nhu cu (ra 2027, co tuong_lai) nhung van KHONG bao "chua toi" (con nam 2026)
Q_TRON_TUYET_DOI = ("so sánh năm 2027 với năm 2026", "sản lượng 2026 và 2027", "Q1 2027 vs Q3 2026")
Q_DI_TIEP = ("dự kiến sản lượng năm 2027", "du bao san luong nam sau", "mục tiêu sản lượng năm sau",
             "chỉ tiêu năm 2027", "đơn hàng tháng 1 năm 2027", "lịch giao hàng năm sau", "hạn giao năm sau",
             "forecast for next year", "target output next year", "orders due January 2027", "delivery schedule 2027",
             "PO tháng 1 năm 2027", "내년 생산 목표", "내년 납기", "2027년 수주", "내년 예측", "2027년 일정")


def phan_q():
    cu = _gio_gia(D, 21, 30)
    try:
        for q, a, b in Q_PHUT:
            check("Q1 phut dinh lien gio %r" % q, _khung(q) == (D.isoformat(), a, b), (_khung(q), hs(q)))
        for q, ng in Q_NGAY_RO:
            r = _khung(q)
            check("Q1 khung dung ngay neu trong cau %r" % q, isinstance(r, tuple) and r[0] == ng, (r, hs(q)))
        for q in Q_HOI:
            r = te.find(q, D)
            check("Q2/Q3 hoi lai %r" % q, r is None and any(y["loai"] == "hoi_lai" for y in hs(q)), (r, hs(q)))
            check("Q2/Q3 khong bao gio ngam hom nay %r" % q, not any(
                y["key"] == "time_window" and y["loai"] == "moc" for y in hs(q)), hs(q))
        # cum gio le gom ca phut di kem: kiem_so che theo span hieu_thoi_gian, de lai "5" / "59" thanh so la
        for q, can in (("lúc 0 giờ 5 phút và 23 gio 59", ["0 giờ 5 phút", "23 gio 59"]),
                       ("lúc 13 GIỜ 15 PHÚT và 9 gio 05", ["13 GIỜ 15 PHÚT", "9 gio 05"]),
                       ("từ 7h10p hôm qua đến 9h", ["7h10p", "9h"])):
            check("Q3 cum gio le gom phut %r" % q, [y["text"] for y in hs(q) if y["key"] == "time_window"] == can, hs(q))
        for q in Q_KHONG_DOI:
            check("Q3 mot moc gio le khong thanh hoi lai %r" % q, not any(
                y["key"] == "time_window" for y in hs(q)), hs(q))
        # bat bien find <-> hieu_thoi_gian giu nguyen tren cac cau moi
        for q in Q_HOI + tuple(x[0] for x in Q_PHUT + Q_NGAY_RO):
            f = te.find(q, D)
            if f is not None:
                check("Q bat bien find trong hs %r" % q, any(
                    x["loai"] == "moc" and (x["from"], x["to"], x["key"], x["text"]) == (f["from"], f["to"], f["key"],
                                                                                          f["text"]) for x in hs(q)), (f, hs(q)))
        t0 = time.process_time()
        te.hieu_thoi_gian("7h " * 6000, D)
        te.hieu_thoi_gian("7h-9h ngày mai " * 1500, D)
        te.hieu_thoi_gian("thứ hai 1/2 " * 1500, D)
        check("Q ReDoS gio le / tu ngay < 1 s", time.process_time() - t0 < 1.0, time.process_time() - t0)
    finally:
        from app.dw import gio_vn
        gio_vn.bay_gio = cu
    from app import app as appmod
    def _phieu_tl(q):
        # Phieu tuong duong cau tho: khoang = span cac moc (hs); cum ke hoach -> y_dinh=kiem_tra_ke_hoach (D1 mien).
        _hs = [x for x in hs(q) if x.get("loai") == "moc" and x.get("from") and x.get("to")]
        _p = {"kind": "data", "entity": "production", "khung": {"thoi_gian": {"nguyen_van": q}}}
        if _hs:
            _p["args"] = {"from": min(x["from"] for x in _hs), "to": max(x["to"] for x in _hs)}
        if appmod._HOI_KE_HOACH.search(q):
            _p["khung"]["y_dinh"] = "kiem_tra_ke_hoach"
        return appmod._cau_ky_tuong_lai(None, D, _p)
    for q in Q_TRON:
        f = te.find(q, D)
        check("Q4 find cau tron giu moc khong tuong lai %r" % q, bool(f) and not f.get("tuong_lai"), f)
        check("Q4 khong bao chua toi khi con ky da qua %r" % q, _phieu_tl(q) is None,
              _phieu_tl(q))
    for q in Q_TRON_TUYET_DOI:
        check("Q4 ky tuyet doi tron khong bao chua toi %r" % q, _phieu_tl(q) is None,
              _phieu_tl(q))
    check("Q4 chi ky tuong lai van bao", bool(_phieu_tl("sản lượng năm sau và năm 2028")),
          hs("sản lượng năm sau và năm 2028"))
    for q in Q_DI_TIEP:
        check("Q5 cau huong tuong lai di tiep %r" % q, _phieu_tl(q) is None,
              _phieu_tl(q))


# O. ReDoS L2: chuoi dai 20 000 ky tu dung cau truc moi < 1 s
def phan_o():
    for q in ("nay " * 5000, "từ nay " * 3000, "sản lượng nay " * 1500, "7h-" * 6000, "19:04–" * 3000,
              "từ 19h04 đến " * 1500, "7 " * 10000 + "pm", "19시~" * 5000, "1" + " " * 20000 + "h đến 2h",
              "từ 7h" + ZW * 20000 + "đến 9h", "lúc " * 5000 + "7h-9h", "nay" + ZW * 20000 + "mai"):
        t0 = time.process_time()
        te.find(q, D)
        te.hieu_thoi_gian(q, D)
        dt = time.process_time() - t0
        check("O ReDoS %r... (%d) < 1 s" % (q[:12], len(q)), dt < 1.0, round(dt, 2))
    # ky tu la (Cc, surrogate le, toan khoang) khong nem loi
    for q in ("\ud800 nay thế nào", "\x00từ 7h đến 9h", "sản lượng\x07nay", "ｎａｙ lỗi gì", "７ｈ－９ｈ", "﻿nay bạn"):
        try:
            te.find(q, D)
            te.hieu_thoi_gian(q, D)
            ok = True
        except Exception as e:  # noqa: BLE001
            ok = "LOI %s" % type(e).__name__
        check("O ky tu la %r khong loi" % q, ok is True, ok)


_GIU = []


# P. app.py: cau co dinh cho ky tuong lai (khong LLM, khong MES); _cum_thoi_gian giu "nay" giua cau
def phan_p():
    here = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(here, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
    ns = {"__name__": "dtc", "__file__": os.path.join(here, "test_dinh_tuyen_chung.py")}
    out = sys.stdout
    exec(compile(src[:src.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), ns)  # noqa: S102
    # harness boc lai sys.stdout tren cung buffer: giu song ca hai ban boc (ban bi thu gom se dong buffer)
    _GIU.append(sys.stdout)
    sys.stdout = out
    appmod = ns["appmod"]

    def f(q, loc="vi", today=D):
        # R5C: D1 chi doc phieu — cum ky = text moc dau (hs), khoang = span moc; cau ke hoach
        # danh dau y_dinh=kiem_tra_ke_hoach (khong doc lai cau tho).
        _hs = [x for x in hs(q or "") if x.get("loai") == "moc" and x.get("from") and x.get("to")]
        _p = {"kind": "data", "entity": "production",
              "khung": {"thoi_gian": {"nguyen_van": (_hs[0].get("text") if _hs else (q or ""))}}}
        if _hs:
            _p["args"] = {"from": min(x["from"] for x in _hs), "to": max(x["to"] for x in _hs)}
        if q and appmod._HOI_KE_HOACH.search(q):
            _p["khung"]["y_dinh"] = "kiem_tra_ke_hoach"
        return appmod._cau_ky_tuong_lai(loc, today, _p)
    vi = f("sản lượng năm sau", "vi", D)
    check("P vi", bool(vi) and vi.startswith("Kỳ năm sau (01/01/2027–31/12/2027) chưa tới nên chưa có dữ liệu thực tế"), vi)
    en = f("production next year", "en", D)
    # vong sua 2 (muc 6): nhan en/ko dich tu from/to, khong giu chu nguoi dung go (cau vi tra en khong lo "năm sau")
    check("P en", bool(en) and en.startswith("The period 2027 (01/01/2027–31/12/2027) has not started"), en)
    ko = f("내년 생산량", "vi", D)
    check("P ko (chu Han trong cau)", bool(ko) and ko.startswith("2027년(01/01/2027–31/12/2027)"), ko)
    for q, loc, can in (("sản lượng năm 2027", "en", "The period 2027 ("),
                        ("sản lượng tháng 1 năm 2027", "en", "The period January 2027 ("),
                        ("sản lượng quý 1 năm 2027", "ko", "2027년 1분기("),
                        ("sản lượng 05/01/2027", "en", "The period 05/01/2027 has"),
                        ("sản lượng tháng 1 năm 2027", "ko", "2027년 1월(")):
        r = f(q, loc, D) or ""
        check("P nhan dich %s %s" % (loc, q), r.startswith(can) and not re.search("[ăâêôơưđ]", r.split("(")[0]), r)
    for q in ("kế hoạch sản xuất năm sau", "ke hoach san xuat nam sau", "production plan next year", "내년 생산 계획",
              "sản lượng năm nay", "sản lượng tháng này", "sản lượng TMS nay thế nào", "", None, "năm"):
        check("P khong chan %r" % (q,), f(q, "vi", D) is None, f(q, "vi", D))
    # B65-8b: "thang sau" nay la ky tuong lai doc duoc (muc next_month) -> bao chua toi, khong goi MES
    check("P B65-8b 'thang sau' -> chua toi", "chưa tới" in (f("sản lượng tháng sau", "vi", D) or ""), f("sản lượng tháng sau", "vi", D))
    check("P cau khong dau 'nam sau' rieng -> hoi lai o lop parser, khong chan o day",
          f("san luong nam sau", "vi", D) is None or "chưa tới" in f("san luong nam sau", "vi", D))
    # _cum_thoi_gian: 'nay' giua cau co dau giu, dau cau (loi chao) bo
    check("P _has_time_phrase nay giua cau", appmod._has_time_phrase("sản lượng TMS nay thế nào", today=D))
    for q in ("nay bạn thế nào ?", "nay ban the nao", ZW + "nay bạn thế nào", "nay nhà máy TMS chạy mấy line"):
        check("P _has_time_phrase dau cau %r False" % q, not appmod._has_time_phrase(q, today=D))
    check("P khung gio la cum thoi gian", appmod._has_time_phrase("serial từ lúc 19h04 đến 20h04", today=D))
    # Duong /analyze that (gia Groq/MES/planner): ky tuong lai -> cau co dinh, 0 planner, 0 MES
    ns["install"]()
    try:
        c = ns["TestClient"](appmod.app, raise_server_exceptions=False)
        dp = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
        dp_ns = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
                 "khung": {"loai_cau": "data", "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "năm sau", "don_vi": "nam", "vi_tri": "sau"}}}
        code, b = ns["ask"](c, "sản lượng TMS năm sau", dp_ns, "b658p1")
        check("P /analyze nam sau -> cau co dinh (%s %s)" % (code, (b.get("intent") or {}).get("source")),
              code == 200 and (b.get("intent") or {}).get("source") == "period_future"
              and "chưa tới" in str(b.get("chat_text")) and not ns["Planner"].requests and ns["Dem"].mes == 0, b)
        # R5C: cau ke hoach that duoc bo chon danh dau bang khung.y_dinh (san_luong la tool cho
        # "ke hoach dung ra sao" theo tools.yaml); phieu khong co y_dinh nay thi D1 chan nhu ky tuong lai.
        dp_kh = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
                 "khung": {"y_dinh": "kiem_tra_ke_hoach"}}
        code, b = ns["ask"](c, "kế hoạch sản lượng TMS năm sau", dp_kh, "b658p2")
        check("P /analyze ke hoach nam sau -> di tiep (%s)" % code,
              (b.get("intent") or {}).get("source") != "period_future", b.get("intent"))
        code, b = ns["ask"](c, "sản lượng TMS nay thế nào", dp, "b658p3")
        check("P /analyze 'nay' giua cau -> khong hoi ky (%s)" % code,
              code == 200 and not b.get("needs_period") and (b.get("intent") or {}).get("source") != "period_future",
              b.get("chat_text"))
        code, b = ns["ask"](c, "sản lượng TMS năm sau", {"kind": "chat"}, "b658p4")
        check("P /analyze chat -> khong chan", (b.get("intent") or {}).get("source") != "period_future", b.get("intent"))
    finally:
        ns["restore"]()


try:
    phan_l()
    phan_m()
    phan_n()
    phan_o()
    phan_p()
    phan_q()
    phan_k()
    phan_j()
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_f()
    phan_g()
    phan_h()
    phan_i()
except Exception as e:  # loi bat ngo van in dong ket qua cho run_all
    import traceback
    traceback.print_exc()
    fails += 1
    total += 1

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
