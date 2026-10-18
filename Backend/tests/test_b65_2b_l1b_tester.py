# -*- coding: utf-8 -*-
"""B65-2b L1b tester — siet khop "≈ so tron" (kiem_so._tron_khop_tong, _XAP_XI, _XAP_XI_SAU).

Bang nguon: cot "Ton" cong 1 019 894. Cac lop ca:
 A. so tron that (khop tong) khong co; B. so bia (khac tong > min(nua don vi, 5 %), 1 chu so co nghia, qua tho) van co;
 C. cum xap xi: chi ngay truoc so; "tam/chung/chung ta/gan day" khong phai xap xi; 약 / 정도;
 D. dinh dang: NBSP, 202f, dau cham/phay, chu hoa, **, dau am, don vi dinh (k, M, trieu), %;
 E. bang nho (<= 10 000), bang khong co tong, bang rong, dau vao rac.
Chay: python tests/test_b65_2b_l1b_tester.py (tu Backend). 0 Groq / MES / DB."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-l1b", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tok-l1b",
               "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"})}.items():
    os.environ.setdefault(_k, _v)
import logging  # noqa: E402

logging.disable(logging.WARNING)
from app.ai import kiem_so as K  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("  SAI  %s%s" % (name, ("  -> %r" % (got,))[:300] if got is not None else ""))


def la(text, nguon):
    return [x["gia_tri"] for x in K.kiem(text, "q", nguon)["so_la"]]


BIG = {"rows": [[{"Mã": "A%d" % i, "Tồn": v} for i, v in enumerate([400000, 300000, 200000, 100000, 19894])]]}  # 1 019 894
NHO = {"rows": [[{"Mã": "A", "Số": v} for v in (1200, 1500, 2280)]]}  # 4 980
NEG = {"rows": [[{"Mã": "A", "Δ": v} for v in (-300000, -400000, -319894)]]}  # -1 019 894


def ok(s, nguon=BIG):
    check("khong co: %r" % s, la(s, nguon) == [], la(s, nguon))


def co(s, nguon=BIG):
    check("van co: %r" % s, la(s, nguon) != [], la(s, nguon))


print("A. so tron that khong co")
for s in ("khoảng 1 020 000", "≈ 1 019 900", "xấp xỉ 1 020 000", "xap xi 1 020 000", "gần 1 020 000",
          "chừng 1 020 000", "tầm 1 020 000", "about 1,020,000", "Approx. 1 020 000", "approximately 1 020 000",
          "roughly 1020000", "~1 020 000", "∼1 020 000", "≈1 020 000", "khoảng 1020000", "khoảng 1.020.000",
          "khoảng 1,020,000", "Khoảng 1 020 000", "KHOẢNG 1 020 000", "KHOANG 1 020 000", "TẦM 1 020 000",
          "khoảng **1 020 000**", "khoảng: 1 020 000", "khoảng khoảng 1 020 000", "khoảng gần 1 020 000",
          "khoảng 1 020 000", "khoảng 1 020 000", "khoảng   1 020 000",
          "약 1 020 000", "1 020 000 정도", "1020000정도", "1 019 894 정도", "khoảng -1 020 000 đơn vị"):
    ok(s)

print("B. so bia van co")
for s in ("khoảng 1 000 000", "≈ 1 000 000", "khoảng 2 000 000", "khoảng 1 100 000", "khoảng 1 050 000",
          "khoảng 1 030 000", "khoảng 1 010 000", "khoảng 1 021 000", "khoảng 1 000 000 000", "≈ 1 019 000", "≈ 700 000", "≈ 500 000",
          "khoảng 1 020 000,5", "khoảng 1 020 000%", "1 500 000 정도", "khoảng 1 500 000", "khoảng 5 000"):
    co(s)
# hai so: chi so dung truoc cum xap xi duoc mien
check("'khoảng A đến B' B bia van co", la("khoảng 1 020 000 đến 1 030 000", BIG) == ["1 030 000"],
      la("khoảng 1 020 000 đến 1 030 000", BIG))
check("'khoảng A, B' B bia van co", la("khoảng 1 020 000, 1 500 000", BIG) == ["1 500 000"],
      la("khoảng 1 020 000, 1 500 000", BIG))
check("'A 정도 va B 정도' B bia van co", la("1 020 000 정도 và 1 500 000 정도", BIG) == ["1 500 000"],
      la("1 020 000 정도 và 1 500 000 정도", BIG))
check("'A 정도 A' so thu hai khong 정도 van co", la("1 020 000 정도 1 020 000", BIG) == ["1 020 000"],
      la("1 020 000 정도 1 020 000", BIG))

print("C. cum xap xi khong ngay truoc so / khong phai xap xi")
for s in ("tâm 1 020 000", "TÂM 1 020 000", "tam 1 020 000", "chúng 1 020 000", "chung 1 020 000", "chúng ta 1 020 000",
          "tầm quan trọng 1 020 000", "chừng nào 1 020 000", "gần đây 1 020 000", "gần đây có 1 020 000",
          "khoảng cách 1 020 000", "cách khoảng, 1 020 000", "khoảng tồn 1 020 000", "khoảng một tổng 1 020 000",
          "khoảng 10 máy, tổng 1 020 000", "khoảng ... 1 020 000", "khoảng, 1 020 000", "khoảng (1 020 000)",
          "aboutto 1 020 000", "rabout 1 020 000", "tabout 1 020 000", "vịkhoảng 1 020 000", "tổngkhoảng 1 020 000",
          "1 020 000 khoảng", "khoảng\n\n1 020 000", "정도 1 020 000", "100 정도 1 020 000", "1 020 000 도",
          "1 020 000 정", "1 020 000 정 도", "có 1 020 000 máy 정도", "tổng là 1 020 000"):
    co(s)

print("D. dinh dang / don vi dinh")
for s in ("khoảng 1,02 triệu", "khoảng 1.02M", "khoảng 1 020k", "khoảng 1 triệu"):
    # he_so da duoc xu ly boi duong cu; chi can khong vo
    check("khong vo %r" % s, isinstance(la(s, BIG), list))
for s in ("khoảng 1,5 triệu", "khoảng 1.5M", "khoảng 1 500k", "khoảng 1,6 triệu"):
    co(s)
ok("khoảng -1 020 000", BIG)  # dau am bi bo khi doc (hanh vi cu); khong bat buoc co
ok("khoảng -1 020 000", NEG)
ok("khoảng −1 020 000", NEG)
co("khoảng -1 019 000", BIG)
co("khoảng 1 500 000", NEG)

print("E. bang nho / khong tong / rong / rac")
ok("khoảng 5 000", NHO)
ok("≈ 5 000", NHO)
co("khoảng 5 100", NHO)
co("khoảng 4 900", NHO)
co("khoảng 5 500", NHO)
co("khoảng 5 050", NHO)
co("khoảng 4 950", NHO)
co("khoảng 1 020 000", NHO)
for nguon in ({"rows": []}, {"rows": [[]]}, {}, None, "rac", {"rows": [[{"Mã": "A"}]]}, {"rows": [[{"Mã": "A", "Số": "abc"}]]}):
    for s in ("khoảng 1 020 000", "약 1 020 000", "1 020 000 정도", "khoảng 100", "khoảng 99", ""):
        try:
            r = K.kiem(s, "q", nguon)
            check("khong vo %r %r" % (s, str(nguon)[:20]), isinstance(r, dict) and "so_la" in r)
        except Exception as e:  # noqa: BLE001
            check("KHONG nem loi %r" % s, False, repr(e))
co("khoảng 1 020 000", {"rows": [[{"Mã": "A"}]]})
co("khoảng 1 020 000", {"rows": []})
check("_tron_khop_tong rong / <100 / thap phan", not K._tron_khop_tong([], 1000.0) and not K._tron_khop_tong([100.0], 90.0)
      and not K._tron_khop_tong([1000.5], 1000.5))
check("_tron_khop_tong 1 chu so co nghia > 10000 tu choi", not K._tron_khop_tong([1019894.0], 1000000.0))
check("_tron_khop_tong 1 chu so <= 10000 nhan", K._tron_khop_tong([4980.0], 5000.0))
check("_tron_khop_tong 5 %", K._tron_khop_tong([1019894.0], 1020000.0) and not K._tron_khop_tong([1019894.0], 1070000.0))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
