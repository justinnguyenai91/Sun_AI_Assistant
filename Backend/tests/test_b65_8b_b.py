# -*- coding: utf-8 -*-
"""B65-8b-b — so sai ky o mau "dau thang" + vai ngay tran con sot. 0 Groq / 0 MES. Hom nay co dinh 20/10/2026.

  (1) "tu dau thang 9 toi nay" / "since early September" / "9월 초부터 지금" = 01/09 -> hom nay (truoc: 01/10, mau
      "tu dau thang" bo so thang). "dau thang" khong so van la thang nay; "cuoi/giua thang 9", "thang 13" khong doc bua.
  (2) ngay tran truoc khung gio dang chu so: "31/12 8.30-9.30" -> ngay + khung; "7h-9h 10/10" (khung TRUOC ngay) van hoi lai.
  (3) "20/9 ca sang" -> ngay 20/9 (ca lam viec); "1/2 ca" (phan so + ca tran) van khong la ngay.
  (4) "2.5 may chay", "5/5 may", "10.5 NG" dau cau: danh tu dem MES liền sau -> khong phai ngay. "다음 주요" khong la tuan sau.
  (5) ReDoS 20k ky tu < 1 s.
Chay:  python tests/test_b65_8b_b.py   (tu thu muc Backend)
"""
import os
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.planner import time_expressions as te  # noqa: E402

T = date(2026, 10, 20)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def doc(cau):
    """-> 'ASK' | None | (from, to, key)."""
    r = te.find(cau, T)
    hs = te.hieu_thoi_gian(cau, T)
    if any(x["loai"] == "hoi_lai" for x in hs):
        return "ASK"
    if r is None:
        return None
    return (str(r["from"]), str(r["to"]), r["key"])


def ky(cau, a, b):
    d = doc(cau)
    check("%s -> %s..%s" % (cau, a, b), isinstance(d, tuple) and d[:2] == (a, b), d)


def khong_doc(cau):
    d = doc(cau)
    check("khong la ngay/ky: %s" % cau, not isinstance(d, tuple), d)


def hoi_lai(cau):
    check("hoi lai: %s" % cau, doc(cau) == "ASK", doc(cau))


def t_thang():
    for c in ("sản lượng từ đầu tháng 9 tới nay", "từ đầu tháng 9 đến giờ", "tu dau thang 9 toi nay",
              "từ đầu tháng 9/2026 đến nay", "từ đầu tháng 09 đến hiện tại", "since early September",
              "since the beginning of September", "since the start of September",
              "from the beginning of September to now", "from early September until today",
              "9월 초부터 지금까지", "2026년 9월 초부터 지금"):
        ky(c, "2026-09-01", "2026-10-20")
    ky("từ đầu tháng 8 tới nay", "2026-08-01", "2026-10-20")
    ky("từ tháng 9 đến nay", "2026-09-01", "2026-10-20")          # cu khong doi
    ky("since September", "2026-09-01", "2026-10-20")
    # doi chung
    ky("từ đầu tháng tới nay", "2026-10-01", "2026-10-20")         # khong so = thang nay
    ky("từ đầu tháng", "2026-10-01", "2026-10-20")
    ky("month to date", "2026-10-01", "2026-10-20")
    ky("이번 달 초부터", "2026-10-01", "2026-10-20")
    for c in ("từ cuối tháng 9 tới nay", "từ giữa tháng 9 đến nay", "since mid September", "since late September",
              "cuối tháng 13"):
        hoi_lai(c)
    # B79 (QUYET S1 21/10, hoi quy test_b65_7_luot2): "tu DAU thang N" / "N월초부터" KHONG "toi nay/지금" = 01/N -> hom
    # nay (cung lop "tu dau thang N toi nay"); truoc B79 ca nay ky vong hoi lai.
    ky("từ đầu tháng 9", "2026-09-01", "2026-10-20")
    ky("9월초부터", "2026-09-01", "2026-10-20")
    khong_doc("từ đầu tháng 13 tới nay")


def t_gio():
    ky("31/12 8.30-9.30", "2025-12-31", "2025-12-31")
    ky("15/10 8.30-9.30", "2026-10-15", "2026-10-15")
    ky("15/10 8h30-9h30", "2026-10-15", "2026-10-15")
    d = te.hieu_thoi_gian("15/10 8.30-9.30", T)
    check("gio_tu/gio_den", any(x.get("gio_tu") == "08:30" and x.get("gio_den") == "09:30" for x in d), d)
    hoi_lai("7h-9h 10/10")                                         # khung TRUOC ngay: giu hoi lai
    khong_doc("8.30-9.30 kg")
    khong_doc("version 15.10")
    khong_doc("version 15.10 8.30-9.30")


def t_ca():
    ky("20/9 ca sáng", "2026-09-20", "2026-09-20")
    ky("20/9 ca chiều", "2026-09-20", "2026-09-20")
    ky("20/9 ca tối", "2026-09-20", "2026-09-20")
    ky("20/9 ca đêm", "2026-09-20", "2026-09-20")
    ky("20/9 ca sang", "2026-09-20", "2026-09-20")
    ky("20/9 ca 2", "2026-09-20", "2026-09-20")
    ky("ngày 20/9 ca sáng", "2026-09-20", "2026-09-20")
    khong_doc("1/2 ca")
    khong_doc("tiêu hao 1/2 ca")
    khong_doc("20/9 ca")
    khong_doc("1/2 ca trước")


def t_may():
    for c in ("2.5 máy chạy", "5/5 máy", "10.5 NG", "2.5 may chay"):
        khong_doc(c)
    ky("15.10 oee", "2026-10-15", "2026-10-15")                    # van doc ngay khi tu sau khong phai danh tu dem
    ky("20/9 sản lượng", "2026-09-20", "2026-09-20")
    ky("다음 주 생산량", "2026-10-26", "2026-11-01")
    ky("다음 주는", "2026-10-26", "2026-11-01")
    khong_doc("다음 주요")
    khong_doc("이번 주요 라인")
    khong_doc("지난 주문")
    ky("이번 주", "2026-10-19", "2026-10-25")


def t_redos():
    for s in ("từ đầu tháng " * 1500, "since early " * 1700, "15/10 8.30" * 2000, "20/9 ca " * 2500, "다음 주" * 5000,
              "1" * 20000, "9월 초부터" * 3000):
        s = s[:20000]
        t0 = time.process_time()
        te.find(s, T)
        te.hieu_thoi_gian(s, T)
        dt = time.process_time() - t0
        check("ReDoS %.2fs | %r" % (dt, s[:20]), dt < 1.0)


def main():
    for fn in (t_thang, t_gio, t_ca, t_may, t_redos):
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
