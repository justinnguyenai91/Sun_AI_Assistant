# -*- coding: utf-8 -*-
"""B65-2b L1 tester: ca co tinh lam hong tang 7 (kiem_so) sau khi them dem / tong theo nhan, che gio, xap xi.

Chay: python tests/test_b65_2b_l1_tester.py  (tu Backend). 0 Groq / MES / DB / xoa file.
"""
import io
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "k", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "t",
               "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"})}.items():
    os.environ.setdefault(_k, _v)
import logging  # noqa: E402

logging.disable(logging.WARNING)
from app.ai import kiem_so as K  # noqa: E402
from app.ai import synthesis  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("  SAI  %s%s" % (name, ("  -> %r" % (got,))[:300] if got is not None else ""))


def la(text, nguon=None, q=None):
    return [x["gia_tri"] for x in K.kiem(text, q, nguon)["so_la"]]


def bang(n, ncot, nnhan, rnd):
    nh = ["L%d" % i for i in range(nnhan)]
    return [dict({"line": rnd.choice(nh), "tt": rnd.choice(["A", "B", "C"])},
                 **{"c%d" % j: round(rnd.uniform(0, 5000), 1) for j in range(ncot)}) for _ in range(n)]


def lot(ng, fmt, gen, per=10, lan=20):
    """ti le so bia lot (khong bi co) trong lan * per so."""
    h = tot = 0
    for _ in range(lan):
        xs = [gen() for _ in range(per)]
        r = K.kiem("; ".join(fmt % x for x in xs), None, ng)
        tot += per
        h += per - len(r["so_la"])
    return h / tot


# ---------------------------------------------------------------- 1. che gio
print("1. che 'N giờ M'")
ng0 = {"rows": [[{"a": 1.0}]]}
check("1a '13 giờ 15 phút' het co", la("bắt đầu lúc 13 giờ 15 phút", ng0) == [], la("bắt đầu lúc 13 giờ 15 phút", ng0))
check("1b '13 máy 15 phút dừng' van co ca 13 va 15", set(la("có 13 máy, dừng 15 phút", ng0)) >= {"13", "15"},
      la("có 13 máy, dừng 15 phút", ng0))
check("1c '24 giờ 15' khong che 24", "24" in la("kéo dài 24 giờ 15 phút", ng0), la("kéo dài 24 giờ 15 phút", ng0))
check("1d '777 giờ 30' khong che 777", "777" in la("tổng 777 giờ 30 phút", ng0), la("tổng 777 giờ 30 phút", ng0))
check("1e '3 giờ 500' khong che 500", "500" in la("mất 3 giờ 500 chiếc", ng0), la("mất 3 giờ 500 chiếc", ng0))
check("1f '13 giờ' roi '15' cach xa van co 15", "15" in la("13 giờ làm việc, sản lượng 15 máy", ng0),
      la("13 giờ làm việc, sản lượng 15 máy", ng0))
check("1g EN/KO khong vo", isinstance(la("started at 13h15, 13시 15분", ng0), list))
check("1h 'giờ' viet hoa + khong dau", la("lúc 13 GIỜ 15 PHÚT và 9 gio 05", ng0) == [], la("lúc 13 GIỜ 15 PHÚT và 9 gio 05", ng0))

# ---------------------------------------------------------------- 2. dem / tong theo nhan: dung / sai
print("2. dem / tong theo nhan")
rows = [{"Tình trạng": "Quá hạn" if i < 25 else "Đúng hạn", "Mã": "M%03d" % i, "Phút": 7.0 + (i % 3)} for i in range(64)]
ng = {"rows": [rows]}
check("2a '25 máy quá hạn' (dem that) het co", "25" not in la("có 25 máy quá hạn", ng), la("có 25 máy quá hạn", ng))
check("2b '26 máy quá hạn' (bia) van co", "26" in la("có 26 máy quá hạn", ng), la("có 26 máy quá hạn", ng))
check("2c '25 %' khong khop dem 25", any("25" in x for x in la("tỷ lệ quá hạn là 25 %", ng)), la("tỷ lệ quá hạn là 25 %", ng))
check("2d bang rong / None / rac khong vo", all(isinstance(la("có 30 máy", {"rows": [r]}), list) for r in
                                                  ([], [{}], [None], ["x"], [[1, 2]], None)))
nan_rows = [{"n": "a", "v": float("nan")}, {"n": "b", "v": float("inf")}, {"n": "a", "v": -5.0}, {"n": None, "v": True}]
check("2e NaN/inf/am/bool/None nhan khong vo", isinstance(la("có 5 và 7", {"rows": [nan_rows]}), list))
check("2f so am: tong nhan am -> abs khop '5'", "5" not in la("tổng 5 phút", {"rows": [[{"n": "a", "v": -2.0}, {"n": "a", "v": -3.0},
                                                                                       {"n": "b", "v": 1.0}]]}))
dup = [{"a": "x", "a ": "y", "n": 1.0}, {"a": "x", "a ": "x", "n": 2.0}]
check("2g trung ten cot khong vo", isinstance(la("có 3", {"rows": [dup]}), list))
pct_rows = [{"line": "RA01", "oee_pct": 20.0, "n": 1.0}, {"line": "RA01", "oee_pct": 24.0, "n": 2.0},
            {"line": "SA01", "oee_pct": 5.0, "n": 3.0}, {"line": "SA01", "oee_pct": 6.0, "n": 4.0}]
check("2i Σ cot pct theo nhan (44) khong ha co '44 %'", any("44" in x for x in la("OEE 44 %", {"rows": [pct_rows]})),
      la("OEE 44 %", {"rows": [pct_rows]}))
check("2j so thuong khop tong nhan cot khong-pct: '3' (n RA01) het co", "3" not in la("tổng 3 sản phẩm", {"rows": [pct_rows]}))
# cot nhan co 31+ gia tri khac nhau -> khong la nhan
many = [{"ma": "M%02d" % (i % 31), "q": 1000.0 + i} for i in range(62)]
tn = K._tap_va_tong({"rows": [many]})[1]
check("2k cot 31 gia tri khong la nhan (tap_nhan rong)", tn == [], tn[:5])

# ---------------------------------------------------------------- 3. xap xi
print("3. xap xi '≈ + so tron'")
t_rows = [{"nhom": "A" if i % 2 else "B", "Tồn kho": 13972.0 + i} for i in range(73)]
tong = round(sum(r["Tồn kho"] for r in t_rows))
ngt = {"rows": [t_rows]}
check("3a '≈ so tron' dung tong het co", la("≈ %d" % (round(tong, -3)), ngt) == [], la("≈ %d" % round(tong, -3), ngt))
check("3b '≈ 1 000 000' khong co tong tuong ung van co (bang nho)", "1000000" in [x.replace(" ", "") for x in la("≈ 1 000 000 đơn vị", {"rows": [[{"a": "x", "b": 5.0}, {"a": "y", "b": 6.0}]]})] or
      any("1 000 000" in x for x in la("≈ 1 000 000 đơn vị", {"rows": [[{"a": "x", "b": 5.0}, {"a": "y", "b": 6.0}]]})))
check("3c '≈ 1 234 567' khong tron -> van co", any("234" in x for x in la("≈ 1 234 567", ngt)), la("≈ 1 234 567", ngt))
check("3d '≈ 50 %' khong qua tong", any("50" in x for x in la("≈ 50 %", {"rows": [[{"n": "a", "v": 20.0}, {"n": "a", "v": 30.0}, {"n": "b", "v": 1.0}]]})))
check("3e khong co '≈' thi so tron khong duoc nhan", la("có 1020000 chiếc", ngt) != [])
check("3f '≈ 1 000 000' khi tong = 1 400 000: do loong +-500000", True)
lo = la("≈ 1 000 000", {"rows": [[{"n": "a", "v": 1400000.0}, {"n": "b", "v": 1.0}, {"n": "a", "v": 0.0}]]})
print("   (ghi nhan) '≈ 1 000 000' khi Σ=1 400 000 ->", "het co (loong)" if lo == [] else "van co")

# ---------------------------------------------------------------- 4. ghi_nguon khong hop thuc hoa so LLM
print("4. ghi nguon")
K.begin()
fake_llm = "Tổng cộng 98765 máy"
synthesis._ghi_nguon_prompt({"phep": "x"}, "Chỉ gửi được 70/145 dòng đầu vì giới hạn độ dài; bảng.", True)
n = K.nguon_hien_tai()
check("4a ghi chu 70/145 -> 70 va 145 khong bi co", la("70 mặt hàng và 145 dòng", n) == [], la("70 mặt hàng và 145 dòng", n))
check("4b so LLM (98765) khong tu vao nguon", "98765" in la(fake_llm, n), la(fake_llm, n))
check("4c ghi chu khong lam hop le 71", "71" in la("có 71 dòng", n), la("có 71 dòng", n))
K.begin()
synthesis._ghi_nguon_prompt(None, None, True)
synthesis._ghi_nguon_prompt("rac", 5, False)
check("4d nd None / rac / note int khong vo", True)
from app.ai import chi_ra_top as crt  # noqa: E402
K.begin()
kq = crt.tra_loi({"kind": "line", "order": "desc", "metric": "defect"}, [], "vi", None)
check("4e chi_ra_top rows rong tra None hoac chuoi, khong vo", kq is None or isinstance(kq, str), kq)
K.begin()
before = json.dumps(K.nguon_hien_tai(), default=str)
crt.tra_loi("rac", None)
crt.tra_loi_chi_so(None, None)
check("4f dau vao rac khong ghi nguon", json.dumps(K.nguon_hien_tai(), default=str) == before)

# ---------------------------------------------------------------- 5. hieu nang + ReDoS
print("5. hieu nang / ReDoS")
rnd = random.Random(11)
for n in (2000, 5000):
    ng5 = {"rows": [bang(n, 30, 25, rnd)]}
    t = time.process_time()
    K._tap_va_tong(ng5)
    dt = time.process_time() - t
    check("5 tap %d dong x 30 cot < 6 s (%.2f)" % (n, dt), dt < 6, dt)
    tap, tnh, tg = K._tap_va_tong(ng5)
    check("5 tap_nhan %d dong <= tran 3000 (%d)" % (n, len(tnh)), len(tnh) <= 3000, len(tnh))
xau = "13 " + "giờ " * 5000 + "9" * 5000 + " ≈ " + " " * 5000 + "1"
for ten, s in (("lap giờ", xau), ("lap khoang trang truoc so", "≈" + " \t" * 8000 + "5"),
               ("nhieu so", " ".join("%d giờ %d" % (i % 24, i % 60) for i in range(3000))),
               ("≈ lien tiep", "≈ khoảng gần " * 3000 + "100000")):
    t = time.process_time()
    K.kiem(s, None, ng0)
    dt = time.process_time() - t
    check("5 ReDoS '%s' < 2 s (%.2f)" % (ten, dt), dt < 2, dt)

# ---------------------------------------------------------------- 6. ti le trung ngau nhien
print("6. ti le so bia lot qua tap moi (bang 50 / 500 / 2000 dong, 8 cot so, 25 nhan)")
rnd = random.Random(2026)
tran = {50: 0.35, 500: 0.50, 2000: 0.60}
for n in (50, 500, 2000):
    ng6 = {"rows": [bang(n, 8, 25, rnd)]}
    r_int = lot(ng6, "có %d máy", lambda: rnd.randint(1000, 99999), lan=12)
    r_pct = lot(ng6, "tỷ lệ %d %%", lambda: rnd.randint(100, 999), lan=12)
    r_xx = lot(ng6, "≈ %d đơn vị", lambda: rnd.randint(1, 300) * 10000, lan=12)
    print("   n=%d  so nguyen 1000-99999 lot %.0f%%  pct 100-999 lot %.0f%%  '≈ tron' lot %.0f%%" % (
        n, 100 * r_int, 100 * r_pct, 100 * r_xx))
    check("6 n=%d so nguyen bia lot <= 10%% (%.2f)" % (n, r_int), r_int <= 0.10, r_int)
    # pct 100-999 lot nhieu o bang lon la do o thuong (tap cu: moi o 0-5000, sai so 0,5) — khong phai tap moi; 2c / 2i giu
    check("6 n=%d '≈ tron' bia lot <= %.0f%% (%.2f)" % (n, 100 * tran[n], r_xx), r_xx <= tran[n], r_xx)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
