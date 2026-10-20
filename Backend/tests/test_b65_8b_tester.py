# -*- coding: utf-8 -*-
"""B65-8b tester S1 — pha bo doc thoi gian moi (hqua / tuan trc / D.M / "thang N toi" / nua nam / ky tuong lai). 0 Groq / 0 MES.

Uu tien DUONG TINH GIA: cau KHONG phai ngay bi doc thanh ngay -> ra so sai ky.
  A. "thang N toi" vao cac "hom nay" khac nhau (15/01, 15/12, 31/12), thang sau vao thang 12, tuan trc vao thu 2, hqua vao 1/1,
     ngay 29.2 nam khong nhuan, 31/4, 32/10 (khong van, khong ra ngay)
  B. so dem / do luong dung dau cau ("3.5 tan", "20.9 tr", "12.5 ngay", "12.5 hours"...) KHONG la ngay
  C. "tu thang 8 toi hom qua" / "thang 9 toi hqua": "toi" = DEN, khong phai "thang 9 NAM SAU" (9/2027 chua toi)
  D. doi chung phai GIU (da dung): ky hieu, ma, "version 15.10", "H2O", "line H1", "1/2 ca", "7월 8월" hoi lai ...

Chay:  python tests/test_b65_8b_tester.py   (tu thu muc Backend)
"""
import os
import sys
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG: %s -> %r" % (name, got))


def doc(q, d):
    return [(x["key"], x["loai"], str(x.get("from")), str(x.get("to"))) for x in te.hieu_thoi_gian(q, d)]


def mocs(q, d):
    return [(a, c, e) for a, b, c, e in doc(q, d) if b == "moc"]


def t_a_nay_khac_nhau():
    for d, q, ky in (
            (date(2026, 1, 15), "tháng 12 tới", ("2026-12-01", "2026-12-31")),
            (date(2026, 1, 15), "tháng 1 tới", ("2027-01-01", "2027-01-31")),
            (date(2026, 12, 15), "tháng 12 tới", ("2027-12-01", "2027-12-31")),
            (date(2026, 12, 31), "tháng 12 tới", ("2027-12-01", "2027-12-31")),
            (date(2026, 12, 31), "tháng 12 sắp tới", ("2027-12-01", "2027-12-31")),
            (date(2026, 12, 15), "tháng sau", ("2027-01-01", "2027-01-31")),
            (date(2026, 12, 31), "tháng sau", ("2027-01-01", "2027-01-31")),
            (date(2026, 12, 31), "ngày mai", ("2027-01-01", "2027-01-01")),
            (date(2026, 12, 31), "tuần sau", ("2027-01-04", "2027-01-10")),
            (date(2026, 10, 12), "tuần trc", ("2026-10-05", "2026-10-11")),   # thu 2
            (date(2026, 10, 18), "tuần trc", ("2026-10-05", "2026-10-11")),   # chu nhat
            (date(2026, 10, 18), "tuần sau", ("2026-10-19", "2026-10-25")),
            (date(2027, 1, 1), "hqua", ("2026-12-31", "2026-12-31")),
            (date(2027, 1, 1), "hôm wa", ("2026-12-31", "2026-12-31")),
            (date(2026, 12, 31), "31/12", ("2026-12-31", "2026-12-31")),
            (date(2026, 12, 31), "1/1", ("2026-01-01", "2026-01-01")),
            (date(2028, 2, 29), "ngày 29.2", ("2028-02-29", "2028-02-29"))):
        m = mocs(q, d)
        check("A %s %r -> %s" % (d, q, ky), len(m) == 1 and (m[0][1], m[0][2]) == ky, m)
    d = date(2026, 10, 14)
    for q in ("ngày 29.2", "29.2", "ngày 29/2", "31/4", "32/10", "ngày 31.4", "ngày 32.10", "0.5", "13.13", "ngày 31-4",
              "ngày 0-5", "ngày 45-50", "ngày 15-13", "tháng 13 tới", "tháng 0 tới", "5/0", "0/5"):
        try:
            r = doc(q, d)
        except Exception as e:  # noqa: BLE001
            check("A khong van %r" % q, False, repr(e))
            continue
        check("A ngay khong ton tai %r -> khong ra moc" % q, not [x for x in r if x[1] == "moc"], r)


DON_VI_RO = ("tấn", "tan", "tr", "độ", "ngày", "tuần", "tháng", "năm", "tiếng", "hours", "hour", "units", "pieces", "kW", "kV",
             "bar", "lít")


def t_b_so_do_luong():
    d = date(2026, 10, 14)
    for dv in DON_VI_RO:
        for so in ("3.5", "12.5", "20.9"):
            q = "%s %s" % (so, dv)
            m = [x for x in doc(q, d) if x[0].startswith("day_month")]
            check("B do luong/thoi luong dung dau cau %r khong la ngay" % q, not m, m)
    for q in ("20.9 tr line A", "tổng 12.5 ngày dừng", "dừng 12.5 tiếng", "sản lượng 3.5 tấn", "3.5 tấn hôm qua"):
        m = [x for x in doc(q, d) if x[0].startswith("day_month")]
        check("B %r khong la ngay" % q, not m, m)


def t_c_toi_la_den():
    d = date(2026, 10, 14)
    for q in ("từ tháng 9 tới hôm nay", "tháng 9 tới hôm qua", "từ tháng 8 tới hqua", "từ tháng 8 tới hôm qua",
              "từ tháng 9 tới hnay", "tháng 8 tới tuần trc", "tháng 8 tới tuần này", "tháng 8 tới cuối tháng",
              "tháng 9 tới hiện tại", "tháng 9 tới bây giờ", "tháng 9 tới today", "tháng 9 sau hôm qua"):
        r = doc(q, d)
        check("C %r: 'toi' = den, khong phai thang N nam sau" % q, not [x for x in r if x[0] == "month_next"], r)
        for x in te.hieu_thoi_gian(q, d):
            check("C %r khong ky tuong lai 2027" % q, not (x["loai"] == "moc" and str(x.get("from")).startswith("2027")), x)


def t_d_doi_chung_giu():
    d = date(2026, 10, 14)
    for q in ("version 15.10", "15.10 kg", "ver 20.9", "model 12/8", "line 3/9", "ca 1/2", "PO 15.10.001", "OEE 85.5 hôm qua",
              "lô 20/9-001", "H1 line", "H2O", "h1 máy", "7.5% NG", "1.5 giờ dừng", "2.5 chiếc máy", "3 tháng tới",
              "vài tuần tới", "thứ 2 tuần sau", "tuần sau khi chốt", "tháng sau khi", "6 h qua", "ahqua", "hqua123"):
        m = [x for x in doc(q, d) if x[0] in ("day_month", "day_month_gach", "half_year", "month_next", "next_week",
                                              "next_month", "tomorrow") and x[1] == "moc"]
        check("D doi chung giu %r" % q, not m, m)
    for q in ("7월 8월", "7월 8월 CA01 생산량", "hôm nay và ngày mai", "ngày 5-9", "nửa năm sau", "H1", "H2"):
        r = doc(q, d)
        check("D hoi lai / khong ra moc %r" % q, not [x for x in r if x[1] == "moc" and x[0] != "month"], r)
        check("D find None (khong ra so) %r" % q, te.find(q, d) is None, te.find(q, d))
    for q, key in (("hqua", "yesterday"), ("hôm wa", "yesterday"), ("tuần trc", "last_week"), ("H1 năm nay", "half_year"),
                   ("nửa cuối năm", "half_year"), ("상반기", "half_year"), ("내일", "tomorrow"), ("다음 주", "next_week")):
        f = te.find(q, d)
        check("D doc dung %r" % q, f is not None and f["key"] == key, f)


def t_e_vong2():
    d = date(2026, 10, 20)
    # "tu ... toi ..." khong bao gio ra nam sau (2027)
    for q in ("từ đầu tháng 9 tới nay", "kể từ tháng 9 tới giờ", "since September to now", "tháng 9 tới tháng 10",
              "từ tháng 9 đến tháng 12 tới", "từ tháng 9 tới", "from tháng 9 tới hôm qua", "từ tháng 9 tới ngày 5"):
        for k, f, e in mocs(q, d):
            check("khong 2027 trong %r" % q, not str(f).startswith("2027") and not str(e).startswith("2027"), (k, f, e))
    check("thang 9 toi (tuong lai) van 9/2027", ("month_next", "2027-09-01", "2027-09-30") in mocs("sản lượng tháng 9 tới", d), mocs("sản lượng tháng 9 tới", d))
    check("tu thang 9 toi khong hoi/khong 2027", ("month", "2026-09-01", "2026-09-30") in mocs("từ tháng 9 tới", d), doc("từ tháng 9 tới", d))
    # so do dau cau KHONG la ngay
    for q in ("3.5 m", "2.5 cm", "1.5 h", "4.5 ppm", "3.5 sigma", "20.9 USD", "2.5 lần", "3.5 kg", "3.5 tấn", "8.5 độ", "7.5 kW",
              "2.5 bar", "12.5 lít", "20.9 tr", "12.5 ngày"):
        check("so do %r khong la ngay" % q, not [x for x in doc(q, d) if x[0] == "day_month"], doc(q, d))
    # ngay that van doc
    for q, f in (("20.9 line BA01 lỗi nhiều ko", "2026-09-20"), ("15/10 sản lượng", "2026-10-15"), ("15.10 sản lượng", "2026-10-15"),
                 ("ngày 3.5", "2026-05-03"), ("vào 20.9 có lỗi không", "2026-09-20"), ("15.10?", "2026-10-15")):
        check("ngay that %r" % q, ("day_month", f, f) in mocs(q, d), doc(q, d))


def main():
    for fn in (t_a_nay_khac_nhau, t_b_so_do_luong, t_c_toi_la_den, t_d_doi_chung_giu, t_e_vong2):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
