# -*- coding: utf-8 -*-
"""MUSE-C23 vong 2 (S1 tester) — lop so bia cua _column_notes: tran, inf/NaN tron dong tot, SL lo 0, 1e-300, chuoi VN/EN.
0 Groq / MES / DB. Chay: python tests/test_c23v2_tester.py (tu Backend)."""
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, BACKEND)
from app.ai import synthesis as S  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


def dem(rows, vi=True):
    try:
        ns = S._column_notes(rows, vi)
    except Exception as e:  # noqa: BLE001
        return "EXC " + repr(e)
    for n in ns:
        if n.startswith("SỐ ĐẾM CHÍNH XÁC") or n.startswith("EXACT COUNTS"):
            return n
    return ""


def R(lot, ng):
    return {"report_file": "bb.pdf", "ng_percent": 1.0, "lot_qty": lot, "ng_qty": ng}


BIG = 1e308
INF, NAN = float("inf"), float("nan")
good = [R(100, 5), R(200, 10)]
CHUA = "chưa tính được"
for vi in (True, False):
    kw = CHUA if vi else "not computable"
    kw2 = CHUA if vi else "cannot compute"
    # tran SL lo / NG / ca hai
    for nm, rows in (("lot", [R(BIG, 1), R(BIG, 1)]), ("ng", [R(10, BIG), R(10, BIG)]),
                     ("ca2", [R(BIG, BIG), R(BIG, BIG)])):
        n = dem(rows, vi)
        check("tran %s vi=%s: chua tinh duoc" % (nm, vi), kw2 in n, n)
        check("tran %s: khong 0.000%%" % nm, "0.000%" not in n, n)
        check("tran %s: khong inf/nan" % nm, not re.search(r"inf|nan", n, re.I), n)
    # inf/NaN tron dong tot -> bo dong xau, tinh dong tot
    for bad in (INF, -INF, NAN):
        for pos in (0, 1, 2):
            rows = list(good)
            rows.insert(pos, R(bad, 3))
            n = dem(rows, vi)
            check("bad lot %r pos %d: 300/15 5.000%%" % (bad, pos), "300" in n and "15" in n and "5.000%" in n, n)
            rows = list(good)
            rows.insert(pos, R(7, bad))
            n = dem(rows, vi)
            check("bad ng %r pos %d" % (bad, pos), "300" in n and "5.000%" in n, n)
            check("bad: khong inf/nan", not re.search(r"inf|nan", n, re.I), n)
    # toan dong xau
    n = dem([R(INF, NAN), R(NAN, 1)], vi)
    check("toan xau chua tinh duoc", kw in n and "0.000%" not in n, n)
    # tong SL lo 0 tren dong du
    n = dem([R(0, 0), R(0, 0)], vi)
    check("lo 0: chua tinh duoc, khong 0.000%", kw in n and "0.000%" not in n, n)
    n = dem([R(0, 5)], vi)
    check("lo 0 ng 5: chua tinh duoc", kw in n and "%" not in n.replace("tỷ lệ", ""), n)
    # 1e-300 / tiny
    for rows in ([R(1e-300, 1e-300)], [R(1e-300, 5)], [R(5e-324, 1)], [R(1e-300, 0)]):
        n = dem(rows, vi)
        check("tiny %r khong vo/inf/nan" % rows[0]["lot_qty"], not n.startswith("EXC") and not re.search(r"inf|nan", n, re.I), n)
    # chuoi VN/EN
    n = dem([R("95,5", "5"), R("4,5", "0")], vi)
    check("chuoi VN 95,5+4,5 = 100 -> 5.000%", "100" in n and "5.000%" in n, n)
    n = dem([R("1,200", "60")], vi)
    check("chuoi EN 1,200 -> 1200 -> 5.000%", "1,200" in n and "5.000%" in n, n)
    for s in ("inf", "nan", "Infinity", "-inf", "NaN", "1e999", "abc", "", "  "):
        n = dem([R(s, 1), R(100, 5)], vi)
        check("chuoi %r tron dong tot" % s, not n.startswith("EXC") and "100" in n and not re.search(r"\binf|nan", n, re.I), n)
    # am
    n = dem([R(-5, 1), R(100, 5)], vi)
    check("am bi bo", "5.000%" in n, n)
    # bang rong / khong list / dong khong dict / thieu cot
    check("rong khong vo", not dem([], vi).startswith("EXC"))
    check("None khong vo", not dem(None, vi).startswith("EXC"))
    n = dem([None, 3, "x", R(100, 5)], vi)
    check("dong rac", "5.000%" in n, n)
    n = dem([{"report_file": "a", "ng_percent": 1.0}], vi)
    check("thieu SL lo/NG: chua tinh duoc", kw in n and "0.000%" not in n, n)
# so lon vua phai khong bi coi la tran
n = dem([R(1e300, 1e299)], True)
check("1e300 chua tran: 10%", "10.000%" in n, n)
# skip count
n = dem([R(None, 1), R(100, 5)], True)
check("ghi chu bo 1 dong", "bỏ 1 dòng" in n, n)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
