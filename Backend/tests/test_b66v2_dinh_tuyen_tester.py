# -*- coding: utf-8 -*-
"""B66 v2 S3 tester — dinh tuyen dem_serial (tool_selector.dem_serial_plan + select + bang loai tru tools.yaml).
0 Groq / 0 MES / 0 mang. Goc fb91508 khong co dem_serial trong selector => moi cau dem_serial_plan tra ke hoach la
cau "doi cong cu"; test khang dinh tap do chi gom cau dem serial theo may that.
Chay: python tests/test_b66v2_dinh_tuyen_tester.py (tu Backend). Thoat 1 neu co SAI.
"""
import asyncio
import glob
import io
import itertools
import ast
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner import tool_selector as T  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI  %s -> %r" % (name, got))


T.ENABLED = True


def ds(q):
    return bool(T.dem_serial_plan(q, {}))


# 1. cau dem serial theo may that -> dem_serial
THAT = ["máy airleak test 1 có bao nhiêu serial", "đếm serial máy CAS01-110 từ 7h đến 9h", "may serial may CAS01-110 hom nay",
        "how many serials did machine X do", "설비 X 시리얼 몇 개", "Máy CAS01-110 hôm nay mấy serial", "may airleak 1 co bao nhieu serial",
        "số lượng serial của thiết bị airleak 1 hôm nay", "so luong serial cua thiet bi CAS01-110 hom nay", "Number of serials on tester 2 today",
        "equipment CAS01-110 serial count today"]
for q in THAT:
    check("dem that: " + q, ds(q))
    sel = asyncio.run(T.select(q, {}, "vi")) if ds(q) else None
    check("select dem that: " + q, isinstance(sel, dict) and sel.get("tool") == "dem_serial", sel)

# 1b. sinh ~400 cau: nhan "d" = phai dem_serial, "k" = KHONG duoc dem_serial
MAY = {"vi": ["máy airleak test 1", "máy CAS01-110", "thiết bị TMS-012-0001", "máy X"],
       "kd": ["may airleak test 1", "may CAS01-110", "thiet bi TMS-012-0001", "may X"],
       "en": ["machine CAS01-110", "the air leak tester", "equipment X", "tester 2"],
       "ko": ["설비 X", "에어리크 설비 1"]}
GIO = ["", " hôm nay", " từ 19h đến 20h", " ca sáng", " hôm qua", " 31/12", " 01/01"]
GIO_KD = ["", " hom nay", " tu 19h den 20h", " ca sang", " hom qua"]
cau = []
for m, g in itertools.product(MAY["vi"], GIO):
    for f in ("{m}{g} có bao nhiêu serial", "đếm serial {m}{g}", "{m}{g} mấy serial", "số lượng serial {m}{g}"):
        cau.append((f.format(m=m, g=g), "d"))
for m, g in itertools.product(MAY["kd"], GIO_KD):
    for f in ("{m}{g} co bao nhieu serial", "dem serial {m}{g}", "{m}{g} may serial"):
        cau.append((f.format(m=m, g=g), "d"))
for m in MAY["en"]:
    for f in ("how many serials did {m} do", "count serials on {m}", "number of serials on {m} today"):
        cau.append((f.format(m=m), "d"))
for m in MAY["ko"]:
    for f in ("{m} 시리얼 몇 개", "{m} 시리얼 개수"):
        cau.append((f.format(m=m), "d"))
CHU_DE = {"vi": ["lỗi", "NG", "tồn kho", "PO 123", "lô L12", "truy vết", "lịch sử", "OEE", "sản lượng", "trùng"],
          "kd": ["loi", "ton kho", "lo hang", "truy vet", "lich su", "san luong", "trung"],
          "en": ["defects", "inventory", "lot A1", "trace", "history", "output", "duplicate"],
          "ko": ["불량", "재고", "추적", "중복"]}
for m in MAY["vi"][:2]:
    for c in CHU_DE["vi"]:
        cau.append(("%s bao nhiêu serial %s" % (m, c), "k"))
for m in MAY["kd"][:2]:
    for c in CHU_DE["kd"]:
        cau.append(("%s bao nhieu serial %s" % (m, c), "k"))
for m in MAY["en"][:2]:
    for c in CHU_DE["en"]:
        cau.append(("how many serials on %s %s" % (m, c), "k"))
for m in MAY["ko"]:
    for c in CHU_DE["ko"]:
        cau.append(("%s 시리얼 %s 몇 개" % (m, c), "k"))
# khong co serial / khong co tu dem / khong co tin hieu may
for q in ("bao nhiêu máy airleak", "đếm máy hôm nay", "serial là gì", "serial của máy CAS01-110", "hôm nay có bao nhiêu serial",
          "how many serials today", "시리얼 몇 개", "may I see the serial", "máy X sản xuất gì", "mấy giờ rồi", "bao nhiêu nhãn máy X",
          "serial hôm nay thế nào", "show serial numbers of machine X"):
    cau.append((q, "k"))
for m, g in itertools.product(MAY["vi"] + MAY["kd"], GIO + GIO_KD):
    cau.append(("%s%s có bao nhiêu số serial lên hệ thống" % (m, g), "d" if m in MAY["vi"] else "d"))
for m, g in itertools.product(MAY["en"], (" today", " yesterday", " from 8:00 to 9:00", " on 12/31", " on 01/01")):
    cau.append(("how many serials did %s do%s" % (m, g), "d"))
check("sinh >= 370 cau (%d)" % len(cau), len(cau) >= 370, len(cau))
for q, nhan in cau:
    check("sinh [%s] %s" % (nhan, q), ds(q) == (nhan == "d"), T.dem_serial_plan(q, {}))

# 1c. quet moi chuoi trong cac test dinh tuyen goc: moi cau dem_serial_plan khop phai chua 'serial'/시리얼 va tu dem va tin hieu may
base = os.path.dirname(os.path.abspath(__file__))
tap = set()
for pat in ("test_dinh_tuyen_chung*.py", "test_truy_vet*.py", "test_tra_kho_chat*.py", "test_b66_*.py"):
    for f in glob.glob(os.path.join(base, pat)):
        if f.endswith("test_b66v2_dinh_tuyen_tester.py"):
            continue
        try:
            tr = ast.parse(open(f, encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        for n in ast.walk(tr):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and 3 < len(n.value) < 300:
                tap.add(n.value)
for q in sorted(tap):
    if ds(q):
        low = q.lower()
        ok = ("serial" in low or "시리얼" in q) and any(x in low for x in ("máy", "may", "machine", "tester", "airleak", "air leak", "equipment", "thiết bị", "thiet bi", "설비"))
        check("quet chuoi goc: dem_serial chi cho cau dem serial theo may: " + q, ok)

# 3. bien
BIEN = [("nhan hom nay bao nhieu serial", False),
        ("SERIALNO-1 bao nhiêu máy", False), ("máy SERIALNO-1 có bao nhiêu", False), ("CAS01-110 có bao nhiêu serial", False),
        ("serial máy", False), ("MÁY CAS01-110 BAO NHIÊU SERIAL", True), ("Máy CAS01-110 Bao Nhieu Serial", True)]
for q, mong in BIEN:
    check("bien %r -> %s" % (q, mong), ds(q) == mong, T.dem_serial_plan(q, {}))
for q in ("may I see the serial count", "may mắn có bao nhiêu serial", "may may may serial", "CAS01-110 có bao nhiêu serial", "SERIALNO-1 bao nhiêu máy", "nhan hom nay bao nhieu serial"):
    pl = T.dem_serial_plan(q, {})
    print("GHI  bien %r -> dem_serial_plan=%s" % (q, pl and pl["tool"]))

# 4. loai tru co an nham cau dem that?
NHAM = [("đếm serial máy lô hàng", False), ("số lượng serial máy X ca sáng", True), ("số lượng serial máy X sản lượng", False),
        ("máy X lô 3 bao nhiêu serial", False), ("máy po bao nhiêu serial", False), ("máy lo bao nhiêu serial", False),
        ("máy NG bao nhiêu serial", False), ("máy ng bao nhiêu serial", False), ("máy ngọc bao nhiêu serial", True),
        ("máy tồn bao nhiêu serial", True), ("máy yield bao nhiêu serial", False), ("máy Lô-1 hôm nay bao nhiêu serial", False)]
for q, mong in NHAM:
    r = ds(q)
    print("GHI  loai tru %r -> %s" % (q, "dem_serial" if r else "nhuong"))
    if mong:
        check("loai tru khong an nham %r" % q, r)
# dam bao mot cau dem that dung tu 'lo' khong dau trong ten may khong bi mat: ghi nhan
# 5. ReDoS
for ten, s in [("serial may", "serial máy " * 1820), ("may", "may " * 5000), ("hon hop", "serial máy lỗi bao nhiêu lô truy vết " * 600),
               ("hon hop2", "serial may dem loi ton kho po lo " * 700), ("a", "a" * 20000), ("han", "시리얼 설비 몇 " * 2000),
               ("khoang", "serial" + " " * 20000 + "may bao nhieu")]:
    t0 = time.process_time()
    T.dem_serial_plan(s, {})
    dt = time.process_time() - t0
    check("ReDoS %s %d ky tu %.3fs < 1s" % (ten, len(s), dt), dt < 1.0, dt)
    t0 = time.process_time()
    asyncio.run(T.select(s[:20000], {}, "vi")) if False else None

print("%d ca, %d SAI" % (n_ca, fails))
sys.exit(1 if fails else 0)
