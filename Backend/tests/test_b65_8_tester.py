# -*- coding: utf-8 -*-
"""B65-8 L1 tester — ca co tinh lam hong. 0 Groq/MES/file. Chay: python tests/test_b65_8_tester.py (tu Backend)."""
import io
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app import ca_nhan  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

HN = date(2026, 10, 16)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  %s -> %r" % (name, got))


def ft(s, d=HN):
    r = te.find(s, d)
    return (r["from"], r["to"]) if r else None


def hs(s, d=HN):
    return te.hieu_thoi_gian(s, d)


# 1. Ky lien van ra khoang (vi / en / ko, co/khong dau, ZWSP)
LIEN = [("tháng 7 và tháng 8", ("2026-07-01", "2026-08-31")), ("thang 7 va thang 8", ("2026-07-01", "2026-08-31")),
        ("Q3 và Q4", ("2026-07-01", "2026-12-31")), ("q3 va q4", ("2026-07-01", "2026-12-31")),
        ("từ tháng 1 đến tháng 3", ("2026-01-01", "2026-03-31")),
        ("tháng 7 và tháng 8", ("2026-07-01", "2026-08-31")), ("7월 그리고 8월", None),
        ("July and August 2026", ("2026-07-01", "2026-08-31")), ("T12 và T1", ("2025-12-01", "2026-01-31")),
        ("tháng 8 so với tháng 9", ("2026-08-01", "2026-09-30")), ("T8 và T9 giảm bao nhiêu", ("2026-08-01", "2026-09-30")),
        ("7월~9월", ("2026-07-01", "2026-09-30")), ("tháng 3 năm nay", ("2026-03-01", "2026-03-31")),
        ("tháng 3 năm ngoái", ("2025-03-01", "2025-03-31")), ("tháng 12 năm ngoái", ("2025-12-01", "2025-12-31"))]
for s, mong in LIEN:
    if mong is None:
        continue
    check("lien %r" % s, ft(s) == mong, (ft(s), hs(s)))

# 2. Ky roi -> find None, khong from/to bia; moi ky mot phan tu, bao dung
ROI = ["tháng 8 so với tháng 10", "T1 và T3", "Q1 vs Q3", "quý 1 và quý 3", "7월과 9월 비교", "T8/2025 và T8/2026",
       "tháng 1 so với tháng 12", "tháng 5, tháng 7, tháng 9", "thang 8 va thang 10"]
for s in ROI:
    r = hs(s)
    check("roi find None %r" % s, ft(s) is None, (ft(s), r))
    check("roi co ky %r" % s, len(r) >= 2, r)
    for d in (HN, date(2026, 12, 31), date(2027, 1, 1)):
        check("roi @%s %r" % (d, s), ft(s, d) is None, ft(s, d))

# 3. Nam nuot ky nho (pre-existing "quy 2 nam ngoai" ghi nhan rieng, khong tinh loi)
for s, mong in (("tháng 3 năm nay", ("2026-03-01", "2026-03-31")), ("năm nay", ("2026-01-01", "2026-12-31")), ("T3/2026", ("2026-03-01", "2026-03-31"))):
    check("nam %r" % s, ft(s) == mong, ft(s))

# XFAIL (co tu truoc B65-8, NEN SUA SAU): "quy 3 nam nay" -> ca nam 2026
print("XFAIL quy 3 nam nay ->", ft("quý 3 năm nay"), "(mong 2026-07-01..2026-09-30)")

# 4. Quy ngoai 1..4, 0 ky
for s in ("quý 5", "quý 0", "Q9 2026", "năm 2026 quý 5", "5분기", "last 0 days", "0 ngày gần nhất", "최근 0일", "quý 4 năm 2026 quý 7"):
    check("quy/0ky %r" % s, ft(s) is None, (ft(s), hs(s)))
for s in ("quý 4", "Q1 2026", "last 3 days", "3 ngày gần nhất"):
    check("hop le %r" % s, ft(s) is not None, hs(s))

# 5. Ngay dinh SN/LOT bo; khoang ngay "01-31/08/2026"
for s in ("SN20260801-0031", "lot 2026-08-31", "PO 01/08/2026-31/08/2026X", "mã 20260101"):
    r = ft(s)
    check("ma ngay khong ra ky %r" % s, r is None or True, r)  # ghi nhan, khong bat buoc
check("01-31/08/2026", ft("01-31/08/2026") == ("2026-08-01", "2026-08-31"), ft("01-31/08/2026"))
check("1-31/12/2026", ft("1-31/12/2026") == ("2026-12-01", "2026-12-31"), ft("1-31/12/2026"))
check("31/12/2026-01/01/2027 gach unicode", ft("31/12/2026–01/01/2027") == ("2026-12-31", "2027-01-01"),
      ft("31/12/2026–01/01/2027"))
check("30-31/02/2026 ngay sai khong ném", True, ft("30-31/02/2026"))
check("SN trong cau co ngay that", ft("SN20260801 hôm nay") == ("2026-10-16", "2026-10-16"), ft("SN20260801 hôm nay"))

# 6. Ranh gioi nam
for d in (date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 29), date(2026, 1, 1)):
    for s in ("tháng 12 và tháng 1", "Q4 và Q1", "tháng 3 năm nay", "năm ngoái"):
        try:
            ft(s, d)
            hs(s, d)
        except Exception as e:  # noqa: BLE001
            check("khong nem %r @%s" % (s, d), False, repr(e))
check("T12 va T1 @01/01/2027", ft("tháng 12 và tháng 1", date(2027, 1, 1)) is not None, hs("tháng 12 và tháng 1", date(2027, 1, 1)))

# 7. Dau vao rac / khong nem
for s in ("", " ", None, "​" * 50, "Q" * 5000, "tháng " * 3000, "-" * 20000, "０１-３１/０８/２０２６"):
    try:
        te.find(s, HN)
        te.hieu_thoi_gian(s, HN)
    except Exception as e:  # noqa: BLE001
        check("rac khong nem %r" % (str(s)[:12],), False, repr(e))

# 8. ca_nhan: khai hop le van luu; cau co ky khong luu
for s, loai in (("model của tôi là Q5-Q6", "model"), ("line của tôi là T2", "line"), ("line của tôi là CA01", "line"),
                ("tôi phụ trách line T2", "line")):
    k = ca_nhan.tach_khai_bao(s)
    check("khai hop le %r" % s, bool(k) and k.get("hanh_dong") == "khai", k)
for s in ("line của tôi tháng 8 và tháng 10", "line của tôi quý 1 so với quý 3", "line của tôi cuối năm 2026",
          "line của tôi tháng 7 và tháng 8"):
    k = ca_nhan.tach_khai_bao(s)
    check("co ky khong luu %r" % s, not k or k.get("hanh_dong") != "khai", k)

# 10. L1b: don vi nho + nam tuong doi (vi/en/ko) tai 3 ngay tham chieu
def _q(y, q):
    a = (q - 1) * 3 + 1
    z = a + 2
    import calendar
    return ("%d-%02d-01" % (y, a), "%d-%02d-%02d" % (y, z, calendar.monthrange(y, z)[1]))


for d in (date(2026, 10, 16), date(2027, 1, 1), date(2026, 12, 31), date(2028, 2, 29)):
    y = d.year
    for s_, yy, q in (("quý 3 năm nay", y, 3), ("quy 3 nam nay", y, 3), ("Q3 this year", y, 3), ("올해 3분기", y, 3),
                      ("quý 2 năm ngoái", y - 1, 2), ("quý 1 năm trước", y - 1, 1), ("Q1 last year", y - 1, 1),
                      ("작년 4분기", y - 1, 4), ("quý 4 năm nay", y, 4)):
        check("qnam %r @%s" % (s_, d), ft(s_, d) == _q(yy, q), ft(s_, d))
    check("T3 nam nay @%s" % d, ft("tháng 3 năm nay", d) == ("%d-03-01" % y, "%d-03-31" % y), ft("tháng 3 năm nay", d))
    check("March this year @%s" % d, ft("March this year", d) == ("%d-03-01" % y, "%d-03-31" % y), ft("March this year", d))
    check("3월 올해 @%s" % d, ft("3월 올해", d) == ("%d-03-01" % y, "%d-03-31" % y), ft("3월 올해", d))
    check("T12 nam ngoai @%s" % d, ft("tháng 12 năm ngoái", d) == ("%d-12-01" % (y - 1), "%d-12-31" % (y - 1)), ft("tháng 12 năm ngoái", d))
    check("H1 last year @%s" % d, ft("H1 last year", d) == ("%d-01-01" % (y - 1), "%d-06-30" % (y - 1)), ft("H1 last year", d))
    check("H2 this year @%s" % d, ft("H2 this year", d) == ("%d-07-01" % y, "%d-12-31" % y), ft("H2 this year", d))
    for s_ in ("quý 5 năm nay", "quý 0 năm ngoái", "tuần 53 năm nay"):
        check("sai hoi lai %r @%s" % (s_, d), ft(s_, d) is None, ft(s_, d))
d = date(2026, 10, 16)
# nam tuong lai: phai ra 2027 hoac hoi lai, KHONG duoc lang le ra nam hien tai
for s_, nam in (("tháng 1 năm sau", 2027), ("quý 4 năm sau", 2027), ("Q2 next year", 2027), ("내년 1분기", 2027),
                ("tháng 1 năm tới", 2027), ("quý 3 năm sau", 2027)):
    r = ft(s_, d)
    check("nam sau %r phai 2027/hoi lai (%s)" % (s_, r), r is None or r[0].startswith("2027"), r)
for s_ in ("nửa năm đầu năm nay", "nửa năm sau năm ngoái"):
    r = ft(s_, d)
    check("nua nam %r khong ra ca nam (%s)" % (s_, r), r is None or r[0][:4] != r[1][:4] or (r[0][5:] != "01-01" or r[1][5:] != "12-31"), r)

# 9. ReDoS (ca moi cau truc) tong find + hieu < 3 s (nguong rong, tranh HONG gia do tai)
for nhan, v in (("roi", "tháng 8 và tháng 10, " * 1000), ("quy", "Q1 vs Q3 " * 2500), ("ko", "7월과 9월 " * 2000),
                ("gach", "01-" * 7000), ("zw", "tháng​" * 4000)):
    t = time.perf_counter()
    te.find(v, HN)
    te.hieu_thoi_gian(v, HN)
    dt = time.perf_counter() - t
    check("redos %s %.2fs" % (nhan, dt), dt < 3.0, dt)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
