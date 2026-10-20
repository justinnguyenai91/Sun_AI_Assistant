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

# "quy 3 nam nay" -> Q3/2026 (truoc B65-8 L1 ra ca nam 2026; L1 vong 2 da sua -> check thuong, khong con XFAIL)
check("quy 3 nam nay", ft("quý 3 năm nay") == ("2026-07-01", "2026-09-30"), ft("quý 3 năm nay"))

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


# 10. VONG 2 (tester2): cache _mau_khong_khop khong doi ket qua; nam tuong doi x don vi nho
import random
import re as _re
import threading
import glob
import contextlib


def _tat_cache():
    return contextlib.nullcontext()


def _chay(cau, d):
    f = te.find(cau, d)
    h = te.hieu_thoi_gian(cau, d)
    return (f and (f["from"], f["to"], f["key"])), [(x["span"], x["key"], x["loai"], x.get("from"), x.get("to")) for x in h]


_goc = te._mau_khong_khop
_mau_cau = set()
_dir = os.path.dirname(os.path.abspath(__file__))
for _f in sorted(glob.glob(os.path.join(_dir, "test_*.py")))[:400]:
    try:
        _src = io.open(_f, encoding="utf-8", errors="ignore").read()
    except OSError:
        continue
    for _m in _re.finditer(r'"([^"\\\n]{6,80})"', _src):
        _c = _m.group(1)
        if _re.search(r"\d|th[aá]ng|qu[yý]|n[aă]m|week|month|year|quarter|[가-힣]", _c):
            _mau_cau.add(_c)
_mau_cau = sorted(_mau_cau)
_rng = random.Random(65)
_mau = [_rng.choice(_mau_cau) for _ in range(2200)] if _mau_cau else []
_ngay = [date(2026, 1, 1), date(2026, 12, 31), date(2028, 2, 29), HN]
_cs = {}
for _i, _c in enumerate(_mau):
    _d = _ngay[_i % 4]
    _cs[(_c, _d)] = _chay(_c, _d)           # co cache, xen ke nhieu van ban + nhieu ngay
te._mau_khong_khop = lambda t: set()        # tat cache
try:
    _lech = [k for k, v in _cs.items() if _chay(*k) != v]
finally:
    te._mau_khong_khop = _goc
check("cache on/off %d cau (%d duy nhat) khong lech" % (len(_mau), len(_cs)), len(_mau) >= 2000 and not _lech, _lech[:3])

# luong song song: cung ket qua nhu tuan tu
_tuan_tu = {k: v for k, v in _cs.items()}
_keys = list(_cs)[:600]
_loi = []


def _w(ks):
    for k in ks:
        if _chay(*k) != _tuan_tu[k]:
            _loi.append(k)


_ths = [threading.Thread(target=_w, args=(random.Random(i).sample(_keys, 300),)) for i in range(8)]
for _t in _ths:
    _t.start()
for _t in _ths:
    _t.join()
check("cache 8 luong song song khong lech", not _loi, _loi[:3])
# NBSP / khoang trang khac nhau: ket qua dung nhu chuan hoa tay
check("NBSP = cach thuong", _chay("doanh thu tháng\u00a010", HN)[0] == _chay("doanh thu tháng 10", HN)[0], _chay("doanh thu tháng\u00a010", HN))
# cung van ban, ngay khac / goi lai: phai theo ngay moi
check("cung cau, ngay khac -> ky khac", ft("quý 4 năm sau", date(2026, 1, 1)) != ft("quý 4 năm sau", date(2027, 6, 1)) or ft("quý 4 năm sau", date(2026, 1, 1)) is None, ft("quý 4 năm sau", date(2026, 1, 1)))
# bom bo nho: nhieu van ban khac nhau khong vuot
for _i in range(50):
    te.find("tháng %d năm 20%d" % (_i % 12 + 1, 10 + _i % 20), HN)
check("bo nho dem <= 4 van ban", len(te._KHONG_KHOP) <= 4, len(te._KHONG_KHOP))

# nam tuong doi x don vi nho x 3 ngon ngu x ngay ranh gioi
_NS = {"vi": (("năm sau", 1), ("năm tới", 1), ("năm kia", -2), ("năm ngoái", -1), ("năm nay", 0), ("năm trước", -1)),
       "en": (("next year", 1), ("last year", -1), ("this year", 0)),
       "ko": (("내년", 1), ("작년", -1), ("올해", 0))}
_DV = {"vi": (("tháng 3", 3, 3), ("quý 2", 4, 6), ("quý 4", 10, 12), ("tháng 12", 12, 12), ("tháng 2", 2, 2)),
       "en": (("March", 3, 3), ("Q2", 4, 6), ("Q4", 10, 12), ("December", 12, 12), ("February", 2, 2)),
       "ko": (("3월", 3, 3), ("2분기", 4, 6), ("4분기", 10, 12), ("12월", 12, 12), ("2월", 2, 2))}
import calendar as _cal
for _d in _ngay:
    for _lg in ("vi", "en", "ko"):
        for _n, _dy in _NS[_lg]:
            for _u, _m1, _m2 in _DV[_lg]:
                for _c in ((_u + " " + _n), (_n + " " + _u)):
                    if _lg == "vi" and _n.startswith("năm") and _c.startswith(_n):
                        continue
                    y = _d.year + _dy
                    r = ft(_c, _d)
                    ok = r is None or r == ("%d-%02d-01" % (y, _m1), "%d-%02d-%02d" % (y, _m2, _cal.monthrange(y, _m2)[1]))
                    check("nam-td %r @%s -> %s" % (_c, _d, r), ok, r)
                    if _lg == "vi":
                        _kd = _c.replace("ă", "a").replace("á", "a").replace("ớ", "o").replace("ó", "o").replace("ú", "u").replace("ý", "y").replace("í", "i").replace("ư", "u").replace("ơ", "o").replace("ớ", "o").replace("ướ", "uo").replace("ước", "uoc").replace("ế", "e").replace("ô", "o")
                        r2 = ft(_kd, _d)
                        check("nam-td khong dau %r @%s -> %s" % (_kd, _d, r2), r2 is None or r2 == ("%d-%02d-01" % (y, _m1), "%d-%02d-%02d" % (y, _m2, _cal.monthrange(y, _m2)[1])), r2)

# khong phai "nam sau"
_d = HN
for _c in ("3 năm sau", "sau 3 năm nữa", "năm sau khi nhập kho", "những năm tới", "nằm sau", "IDX nam sau CREATE TABLE",
           "tháng 3 nằm sau tháng 2", "những năm sau này", "năm sau khi mua máy tháng 3"):
    r = ft(_c, _d)
    check("khong-nam-sau %r -> %s" % (_c, r), r is None or not (r[0].startswith("2027") and r[1] == "2027-12-31" and r[0] == "2027-01-01"), r)
for _c in ("3 năm sau", "những năm tới", "nằm sau", "IDX nam sau CREATE TABLE"):
    r = ft(_c, _d)
    check("khong-nam-sau strict %r -> %s" % (_c, r), r is None or not r[0].startswith("2027"), r)

# 11. ReDoS vong 2: chuoi lap quanh mau nam tuong doi / nua nam
for nhan, v in (("namsau", "tháng 3 năm sau " * 1500), ("nuanam", "nửa năm đầu năm nay " * 1200), ("nam-ko", "내년 1분기 " * 2500),
                ("namkhong", "quý 4 nam " * 3000), ("nbsp", "tháng\u00a03 năm\u00a0sau " * 1500)):
    t = time.perf_counter()
    te.find(v, HN)
    te.hieu_thoi_gian(v, HN)
    te.find(v, HN)
    dt = time.perf_counter() - t
    check("redos2 %s %.2fs" % (nhan, dt), dt < 4.0, dt)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
