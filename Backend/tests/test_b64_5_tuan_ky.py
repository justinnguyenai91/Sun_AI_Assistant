# -*- coding: utf-8 -*-
"""B64-5 — tuan ISO, khoang tuan, "<ky> hien tai / ngoai / vua roi", 2025-Q1, khoang thang ISO,
"truoc/sau ngay X" (tam hoi lai), "tuan 3" tran / "tuan gan nhat" (hoi lai), cau tan suat khong chia.

Mong doi TINH TAY tu lich (khong chep dau ra cua ham):
  - 12/10/2026 la thu 2 -> tuan nay T2 12/10 - CN 18/10, tuan truoc 05/10 - 11/10, quy 4 = 01/10 - 31/12.
  - 01/01/2026 la thu 5 -> tuan ISO 1/2026 = T2 29/12/2025 - CN 04/01/2026; tuan 3 = 12/01 - 18/01;
    tuan 6 ket thuc CN 08/02/2026; 2026 co 53 tuan (W53 = 28/12/2026 - 03/01/2027).
  - 01/01/2020 thu 4, nam nhuan -> 2020 co 53 tuan, W53 = 28/12/2020 - 03/01/2021.
  - 01/01/2025 thu 4, nam thuong -> 2025 chi 52 tuan: "tuan 53 nam 2025" khong ton tai -> hoi lai.
  - W50/2025: W01/2025 bat dau 30/12/2024, +49 tuan = 08/12/2025.
  - 01/01/2027 thu 6 -> tuan truoc = 21/12 - 27/12/2026; quy truoc = quy 4/2026.
  - 29/02/2028 (nhuan): thang hien tai 01/02 - 29/02/2028.
Khong goi Groq / MES. Chay:  python tests/test_b64_5_tuan_ky.py   (tu thu muc Backend).
"""
import io
import os
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D = date(2026, 10, 12)          # thu 2
DAU_NAM = date(2027, 1, 1)      # thu 6
NHUAN = date(2028, 2, 29)
NHUAN_T3 = date(2028, 3, 31)
M, H, C = "moc", "hoi_lai", "chia_nhom"

# (cau, ngay, [(loai, from, to, text)], find_from_to hoac None)
BANG = [
    # ---------------------------------------------------------------- tuan ISO mot tuan
    ("lỗi tuần 3 năm 2026", D, [(M, "2026-01-12", "2026-01-18", "tuần 3 năm 2026")], ("2026-01-12", "2026-01-18")),
    ("lỗi tuần 3/2026", D, [(M, "2026-01-12", "2026-01-18", "tuần 3/2026")], ("2026-01-12", "2026-01-18")),
    ("defects 2026-W03", D, [(M, "2026-01-12", "2026-01-18", "2026-W03")], ("2026-01-12", "2026-01-18")),
    ("defects week 3 of 2026", D, [(M, "2026-01-12", "2026-01-18", "week 3 of 2026")], ("2026-01-12", "2026-01-18")),
    ("LOI TUAN 3 NAM 2026", D, [(M, "2026-01-12", "2026-01-18", "TUAN 3 NAM 2026")], ("2026-01-12", "2026-01-18")),
    ("lỗi tuần thứ 3 của năm 2026", D, [(M, "2026-01-12", "2026-01-18", "tuần thứ 3 của năm 2026")],
     ("2026-01-12", "2026-01-18")),
    ("2026년 3주차 불량", D, [(M, "2026-01-12", "2026-01-18", "2026년 3주차")], ("2026-01-12", "2026-01-18")),
    # vat nam
    ("tuần 1 năm 2026", D, [(M, "2025-12-29", "2026-01-04", "tuần 1 năm 2026")], ("2025-12-29", "2026-01-04")),
    ("tuần 53 năm 2020", D, [(M, "2020-12-28", "2021-01-03", "tuần 53 năm 2020")], ("2020-12-28", "2021-01-03")),
    ("2026-W53", D, [(M, "2026-12-28", "2027-01-03", "2026-W53")], ("2026-12-28", "2027-01-03")),
    # tuan khong ton tai -> hoi lai (KHONG lui ve "nam 2025" ca nam)
    ("tuần 53 năm 2025", D, [(H, None, None, "tuần 53 năm 2025")], None),
    ("tuần 54 năm 2026", D, [(H, None, None, "tuần 54 năm 2026")], None),
    ("tuần 0 năm 2026", D, [(H, None, None, "tuần 0 năm 2026")], None),
    # ---------------------------------------------------------------- khoang tuan
    ("2026-W01 ~ 2026-W06", D, [(M, "2025-12-29", "2026-02-08", "2026-W01 ~ 2026-W06")], ("2025-12-29", "2026-02-08")),
    ("tuần 1 đến tuần 6 của năm 2026", D, [(M, "2025-12-29", "2026-02-08", "tuần 1 đến tuần 6 của năm 2026")],
     ("2025-12-29", "2026-02-08")),
    ("tuần 1 đến tuần 6 năm 2026", D, [(M, "2025-12-29", "2026-02-08", "tuần 1 đến tuần 6 năm 2026")],
     ("2025-12-29", "2026-02-08")),
    ("tuần 1-6 năm 2026", D, [(M, "2025-12-29", "2026-02-08", "tuần 1-6 năm 2026")], ("2025-12-29", "2026-02-08")),
    ("từ tuần 1/2026 đến tuần 6/2026", D, [(M, "2025-12-29", "2026-02-08", "từ tuần 1/2026 đến tuần 6/2026")],
     ("2025-12-29", "2026-02-08")),
    ("week 1 to week 6 2026", D, [(M, "2025-12-29", "2026-02-08", "week 1 to week 6 2026")], ("2025-12-29", "2026-02-08")),
    ("2025-W50 ~ 2026-W02", D, [(M, "2025-12-08", "2026-01-11", "2025-W50 ~ 2026-W02")], ("2025-12-08", "2026-01-11")),
    # ca hai dau ghi nam, viet nguoc -> chi doi cho
    ("2026-W06 ~ 2026-W01", D, [(M, "2025-12-29", "2026-02-08", "2026-W06 ~ 2026-W01")], ("2025-12-29", "2026-02-08")),
    # mot nam cho ca hai dau ma dao chieu: vat nam hay viet nguoc? -> hoi lai
    ("tuần 50 đến tuần 2 năm 2026", D, [(H, None, None, "tuần 50 đến tuần 2 năm 2026")], None),
    ("tuần 1 đến tuần 6", D, [(H, None, None, "tuần 1 đến tuần 6")], None),
    ("tuần 1 đến tuần 54 năm 2026", D, [(H, None, None, "tuần 1 đến tuần 54 năm 2026")], None),
    # ---------------------------------------------------------------- ky hien tai
    ("lỗi tuần hiện tại", D, [(M, "2026-10-12", "2026-10-18", "tuần hiện tại")], ("2026-10-12", "2026-10-18")),
    ("output current week", D, [(M, "2026-10-12", "2026-10-18", "current week")], ("2026-10-12", "2026-10-18")),
    ("OEE tháng hiện tại", D, [(M, "2026-10-01", "2026-10-31", "tháng hiện tại")], ("2026-10-01", "2026-10-31")),
    ("OEE THÁNG HIỆN TẠI", D, [(M, "2026-10-01", "2026-10-31", "THÁNG HIỆN TẠI")], ("2026-10-01", "2026-10-31")),
    ("OEE thang hien nay", D, [(M, "2026-10-01", "2026-10-31", "thang hien nay")], ("2026-10-01", "2026-10-31")),
    ("output current month", D, [(M, "2026-10-01", "2026-10-31", "current month")], ("2026-10-01", "2026-10-31")),
    ("sản lượng quý hiện tại", D, [(M, "2026-10-01", "2026-12-31", "quý hiện tại")], ("2026-10-01", "2026-12-31")),
    ("output current quarter", D, [(M, "2026-10-01", "2026-12-31", "current quarter")], ("2026-10-01", "2026-12-31")),
    ("sản lượng năm hiện tại", D, [(M, "2026-01-01", "2026-12-31", "năm hiện tại")], ("2026-01-01", "2026-12-31")),
    ("output current year", D, [(M, "2026-01-01", "2026-12-31", "current year")], ("2026-01-01", "2026-12-31")),
    ("tháng hiện tại", NHUAN, [(M, "2028-02-01", "2028-02-29", "tháng hiện tại")], ("2028-02-01", "2028-02-29")),
    # ---------------------------------------------------------------- ky truoc tron
    ("lỗi tuần ngoái", D, [(M, "2026-10-05", "2026-10-11", "tuần ngoái")], ("2026-10-05", "2026-10-11")),
    ("lỗi tuần vừa rồi", D, [(M, "2026-10-05", "2026-10-11", "tuần vừa rồi")], ("2026-10-05", "2026-10-11")),
    ("loi tuan vua qua", D, [(M, "2026-10-05", "2026-10-11", "tuan vua qua")], ("2026-10-05", "2026-10-11")),
    ("OEE tháng ngoái", D, [(M, "2026-09-01", "2026-09-30", "tháng ngoái")], ("2026-09-01", "2026-09-30")),
    ("OEE tháng vừa qua", D, [(M, "2026-09-01", "2026-09-30", "tháng vừa qua")], ("2026-09-01", "2026-09-30")),
    ("sản lượng quý ngoái", D, [(M, "2026-07-01", "2026-09-30", "quý ngoái")], ("2026-07-01", "2026-09-30")),
    ("sản lượng quý vừa rồi", D, [(M, "2026-07-01", "2026-09-30", "quý vừa rồi")], ("2026-07-01", "2026-09-30")),
    ("sản lượng năm vừa qua", D, [(M, "2025-01-01", "2025-12-31", "năm vừa qua")], ("2025-01-01", "2025-12-31")),
    ("sản lượng năm vừa rồi", D, [(M, "2025-01-01", "2025-12-31", "năm vừa rồi")], ("2025-01-01", "2025-12-31")),
    ("tuần ngoái", DAU_NAM, [(M, "2026-12-21", "2026-12-27", "tuần ngoái")], ("2026-12-21", "2026-12-27")),
    ("quý vừa qua", DAU_NAM, [(M, "2026-10-01", "2026-12-31", "quý vừa qua")], ("2026-10-01", "2026-12-31")),
    ("tháng vừa rồi", NHUAN_T3, [(M, "2028-02-01", "2028-02-29", "tháng vừa rồi")], ("2028-02-01", "2028-02-29")),
    # "N tuan vua qua" van la N tuan gan nhat, khong bi "tuan vua qua" an mat (12/10 - 20 ngay = 22/09)
    ("lỗi 3 tuần vừa qua", D, [(M, "2026-09-22", "2026-10-12", "3 tuần vừa qua")], ("2026-09-22", "2026-10-12")),
    # "ngoai" khong dau: co the la "ngoai" (ngoai cua so) -> khong doan
    ("thang ngoai cua so", D, [], None),
    ("tuan ngoai", D, [], None),
    # ---------------------------------------------------------------- mo ho -> hoi lai
    ("lỗi tuần 3", D, [(H, None, None, "tuần 3")], None),
    ("lỗi theo tuần 3", D, [(H, None, None, "theo tuần 3")], None),
    ("lỗi tuần 3 tháng 9", D, [(H, None, None, "tuần 3"), (M, "2026-09-01", "2026-09-30", "tháng 9")], None),
    ("defects week 3", D, [(H, None, None, "week 3")], None),
    ("lỗi tuần gần nhất", D, [(H, None, None, "tuần gần nhất")], None),
    ("lỗi theo tuần gần nhất", D, [(H, None, None, "theo tuần gần nhất")], None),
    ("lỗi tuần gần đây", D, [(H, None, None, "tuần gần đây")], None),
    ("thống kê lỗi trước ngày 15/9", D, [(H, None, None, "trước ngày 15/9")], None),
    ("sản lượng sau ngày 2026-01-15", D, [(H, None, None, "sau ngày 2026-01-15")], None),
    ("lỗi sau 15/9/2026", D, [(H, None, None, "sau 15/9/2026")], None),
    ("lỗi trước ngày 15 tháng 9", D, [(H, None, None, "trước ngày 15 tháng 9")], None),
    ("defects before 15/9", D, [(H, None, None, "before 15/9")], None),
    ("output after 2026-01-15", D, [(H, None, None, "after 2026-01-15")], None),
    ("9월 15일 이후 생산량", D, [(H, None, None, "9월 15일 이후")], None),
    # ---------------------------------------------------------------- dang semantic_resolver cu
    ("sản lượng 2025-Q1", D, [(M, "2025-01-01", "2025-03-31", "2025-Q1")], ("2025-01-01", "2025-03-31")),
    ("output 2025Q1", D, [(M, "2025-01-01", "2025-03-31", "2025Q1")], ("2025-01-01", "2025-03-31")),
    ("output from 10/2025 to 01/2026", D, [(M, "2025-10-01", "2026-01-31", "from 10/2025 to 01/2026")],
     ("2025-10-01", "2026-01-31")),
    ("lỗi từ 2026-01 đến 2026-03", D, [(M, "2026-01-01", "2026-03-31", "từ 2026-01 đến 2026-03")],
     ("2026-01-01", "2026-03-31")),
    ("defects from 2026-01 to 2026-03", D, [(M, "2026-01-01", "2026-03-31", "from 2026-01 to 2026-03")],
     ("2026-01-01", "2026-03-31")),
    ("kỳ 2026-12 -> 2027-01", D, [(M, "2026-12-01", "2027-01-31", "2026-12 -> 2027-01")], ("2026-12-01", "2027-01-31")),
    # ngay ISO khong bi doc thanh thang
    ("lỗi từ 2026-01-15 đến 2026-03-20", D, [(M, "2026-01-15", "2026-03-20", "từ 2026-01-15 đến 2026-03-20")],
     ("2026-01-15", "2026-03-20")),
    # liet ke hai thang ISO cach xa: khong gop thanh mot khoang 6 nam
    ("TMS giữ 2020-01, 2026-05", D, [], None),
    # tuan ISO + thu ("2026-W40-1" = mot ngay): khong doc thanh ca tuan
    ("ngày 2026-W40-1", D, [], None),
    # ---------------------------------------------------------------- nhieu cum
    ("so sánh tuần 3 năm 2026 với tuần hiện tại", D,
     [(M, "2026-01-12", "2026-01-18", "tuần 3 năm 2026"), (M, "2026-10-12", "2026-10-18", "tuần hiện tại")],
     ("2026-01-12", "2026-01-18")),
    ("tuần ngoái và tháng hiện tại", D,
     [(M, "2026-10-05", "2026-10-11", "tuần ngoái"), (M, "2026-10-01", "2026-10-31", "tháng hiện tại")],
     ("2026-10-01", "2026-10-31")),            # find: muc thang dung truoc muc tuan trong YAML
    # liet ke tuan ma mot dau thieu nam: khong lang le lay mot dau (loi B53b2 cua thang) -> hoi lai
    ("tuần 1 và tuần 6 năm 2026", D, [(H, None, None, "tuần 1 và tuần 6"), (M, "2026-01-01", "2026-12-31", "năm 2026")],
     None),
    ("tuần 6 năm 2026 và tuần 1", D, [(H, None, None, "tuần 6 năm 2026 và tuần 1")], None),
    ("week 1 and week 6 of 2026", D, [(H, None, None, "week 1 and week 6"), (M, "2026-01-01", "2026-12-31", "of 2026")],
     None),
    # hai dau deu co nam: hai moc rieng, find lay cum dau (giong "hôm qua với tuần trước")
    ("tuần 1 năm 2026 và tuần 1 năm 2025", D,
     [(M, "2025-12-29", "2026-01-04", "tuần 1 năm 2026"), (M, "2024-12-30", "2025-01-05", "tuần 1 năm 2025")],
     ("2025-12-29", "2026-01-04")),
    # nam chi gan dau DAU cua khoang: dau cuoi cung nam
    ("tuần 1/2026 đến tuần 6", D, [(M, "2025-12-29", "2026-02-08", "tuần 1/2026 đến tuần 6")], ("2025-12-29", "2026-02-08")),
    # NBSP giua cac tu
    ("lỗi\xa0tuần\xa03\xa0năm\xa02026", D, [(M, "2026-01-12", "2026-01-18", "tuần\xa03\xa0năm\xa02026")],
     ("2026-01-12", "2026-01-18")),
    # ky tu rong 0 (ZWSP) giua hai tu
    ("tuần​3 năm 2026", D, [(M, "2026-01-12", "2026-01-18", "tuần​3 năm 2026")], ("2026-01-12", "2026-01-18")),
    ("tháng​ hiện tại", D, [(M, "2026-10-01", "2026-10-31", "tháng​ hiện tại")], ("2026-10-01", "2026-10-31")),
]


def rut(x):
    return (x["loai"], x["from"], x["to"], x["text"])


def case_bang():
    for q, ref, want, f_want in BANG:
        got = te.hieu_thoi_gian(q, ref)
        check("(1) %r [%s]" % (q, ref), [rut(x) for x in got] == want, [rut(x) for x in got])
        for x in got:
            a, b = x["span"]
            check("(1) span %r" % q, q[a:b] == x["text"], x["span"])
        f = te.find(q, ref)
        check("(1) find %r" % q, (f and (f["from"], f["to"])) == f_want, f)


# ---------------------------------------------------------------- cau tan suat
def case_tan_suat():
    def lay(q):
        return [(x["loai"], x["key"], x["text"]) for x in te.hieu_thoi_gian(q, D)]
    for q in ("mỗi ngày làm 2 ca", "mỗi tuần một lần bảo trì", "each day shift", "MOI NGAY LAM 2 CA",
              "mỗi tuần 2 lần", "bảo trì per week 3 times", "mỗi ngày chạy hai ca", "each week twice",
              "mỗi tháng một lượt kiểm kê"):
        # ("mỗi tháng 1 lượt": "tháng 1" la moc thang 1 tu truoc B64-5 — khong doi o day)
        check("(2) tan suat khong chia: %r" % q, lay(q) == [], lay(q))
        check("(2) tan suat find None: %r" % q, te.find(q, D) is None)
    # van la xin chia
    check("(2) moi thang bao nhieu luot -> chia",
          lay("mỗi tháng quét bao nhiêu lượt") == [(C, "month", "mỗi tháng")], lay("mỗi tháng quét bao nhiêu lượt"))
    q = "sản lượng mỗi ngày tháng 9"
    check("(2) moi ngay thang 9 -> chia + moc", lay(q) == [(C, "day", "mỗi ngày"), (M, "month", "tháng 9")], lay(q))
    check("(2) theo ngay (khong phai tu dan tan suat) van chia", lay("lỗi theo ngày") == [(C, "day", "theo ngày")])
    # tan suat chi xet ngay sau don vi: "moi tuan" xong ca cau khac van chia
    check("(2) moi tuan + 2 ca o xa", lay("lỗi mỗi tuần của line 2 ca đêm")[0][:2] == (C, "week"),
          lay("lỗi mỗi tuần của line 2 ca đêm"))


# ---------------------------------------------------------------- today=None doc gio_vn
def case_hom_nay():
    goc = gio_vn.hom_nay
    try:
        gio_vn.hom_nay = lambda now=None: DAU_NAM
        x = te.hieu_thoi_gian("lỗi tuần ngoái")
        check("(3) today=None tuan ngoai", [(y["from"], y["to"]) for y in x] == [("2026-12-21", "2026-12-27")], x)
        f = te.find("quý vừa qua")
        check("(3) today=None find quy vua qua", f and (f["from"], f["to"]) == ("2026-10-01", "2026-12-31"), f)
        f = te.find("tuần hiện tại")
        check("(3) today=None tuan hien tai vat nam", f and (f["from"], f["to"]) == ("2026-12-28", "2027-01-03"), f)
    finally:
        gio_vn.hom_nay = goc


# ---------------------------------------------------------------- semantic_resolver sau khi xoa phan trung
def case_resolver():
    from app.planner.semantic_resolver import SemanticResolver
    R = SemanticResolver()
    goc = gio_vn.hom_nay
    try:
        gio_vn.hom_nay = lambda now=None: D

        def tr(q):
            return (R.resolve({"context": {}, "user_input": q}).get("params") or {}).get("time_range")
        for q, want in (("sản lượng 2025-Q1", ("2025-01-01", "2025-03-31")),
                        ("output from 10/2025 to 01/2026", ("2025-10-01", "2026-01-31")),
                        ("sản lượng từ 2026-01 đến 2026-03", ("2026-01-01", "2026-03-31")),
                        ("output from 2026-01 to 2026-03", ("2026-01-01", "2026-03-31")),
                        ("Actual output by week from 2026-W01 to 2026-W06", ("2025-12-29", "2026-02-08")),
                        ("sản lượng tuần 1 đến tuần 6 của năm 2026", ("2025-12-29", "2026-02-08")),
                        ("lỗi tuần hiện tại", ("2026-10-12", "2026-10-18"))):
            got = tr(q)
            check("(4) resolver %r" % q, isinstance(got, dict) and (got.get("from"), got.get("to")) == want, got)
        # truoc/sau ngay: khong con "100 nam truoc" / "10 nam sau" theo date.today UTC
        for q in ("thống kê lỗi trước ngày 2026-01-10", "sản lượng sau ngày 2026-01-01"):
            got = tr(q)
            check("(4) resolver khong tu che khoang: %r" % q, not got or (got.get("to") or "") <= "2026-12-31", got)
    finally:
        gio_vn.hom_nay = goc
    src = open(os.path.join(BACKEND, "app", "planner", "semantic_resolver.py"), encoding="utf-8").read()
    check("(4) semantic_resolver khong con date.today()", "date.today()" not in src)
    check("(4) semantic_resolver khong con regex tuan ISO", "fromisocalendar" not in src)


# ---------------------------------------------------------------- bien
def case_bien():
    for q in ("", "   ", None, "​"):
        check("(5) rong %r" % (q,), te.hieu_thoi_gian(q, D) == [] and te.find(q, D) is None)
    # bat bien: find() khac None -> co moc cung from/to
    for q, ref, _w, _f in BANG:
        f = te.find(q, ref)
        if f:
            ok = any(x["loai"] == M and (x["from"], x["to"], x["text"]) == (f["from"], f["to"], f["text"])
                     for x in te.hieu_thoi_gian(q, ref))
            check("(5) bat bien find/hieu %r" % q, ok, f)
    # ReDoS: cau dai lap cac mau moi
    for L in ("tuần 1 đến " * 2000, "2026-W01 ~ " * 2000, "trước ngày 1/" * 2000, "mỗi ngày " * 2500,
              "tuần " * 4000 + "1", "from 10/2025 to " * 1500, "tuần​" * 4000, "theo tuần gần " * 1500,
              "tuần 1 và " * 2000, "tuần 1 năm 2026 và " * 1000, "week 1 and " * 2000):
        for f in (te.hieu_thoi_gian, te.find):
            t0 = time.time()
            f(L, D)
            dt = time.time() - t0
            check("(5) ReDoS %s %r... %d ky tu" % (f.__name__, L[:12], len(L)), dt < 0.5, round(dt, 3))


def main():
    for fn in (case_bang, case_tan_suat, case_hom_nay, case_resolver, case_bien):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%s — %d loi (%d ca, %d cau bang)" % ("DAT" if not fails else "HONG", fails, total, len(BANG)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
