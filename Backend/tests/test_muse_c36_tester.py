# -*- coding: utf-8 -*-
"""MUSE-C36 (tester doc lap) — property test _dau / compute_*_rate / enrich_rows voi oracle viet rieng,
so sanh voi _dau THAT cua ban cu (git show bbe97b68) khi du lieu day du. Khong mang/DB/Docker/Groq.

Chay: python tests/test_muse_c36_tester.py (tu thu muc Backend)
"""
import itertools
import math
import os
import random
import subprocess
import sys
import types

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import chi_so  # noqa: E402
from app.planner import metrics_insights as MI  # noqa: E402

MC = MI.MetricsComputer
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if fails <= 40:
            print("SAI %s%s" % (name, ("" if got is None else " -> %r" % (got,))))


ABSENT = object()
# (gia tri, loai oracle, so neu la 'num'/'zero')
POOL = [
    (ABSENT, "miss", None), (None, "miss", None), ("", "miss", None),
    ("   ", "junk", None), ("x", "junk", None), ("abc", "junk", None), (True, "junk", None), (False, "junk", None),
    (float("nan"), "junk", None), (float("inf"), "junk", None), (float("-inf"), "junk", None), (10 ** 400, "junk", None),
    ([], "junk", None), ({}, "junk", None),
    (0, "zero", 0.0), (0.0, "zero", 0.0), (-0.0, "zero", 0.0), ("0", "zero", 0.0), ("0,0", "zero", 0.0), ("0%", "zero", 0.0),
    (5, "num", 5.0), (7.5, "num", 7.5), ("12", "num", 12.0), ("1,234", "num", 1234.0), ("95,5", "num", 95.5),
    (-5, "num", -5.0), (-3.25, "num", -3.25),
]


def oracle(vals):
    """vals: list[(raw, loai, so)] theo thu tu cot. Bat bien cuoi cung."""
    for _, k, n in vals:
        if k == "num":
            return n
    has0 = any(k == "zero" for _, k, _ in vals)
    junk = any(k == "junk" for _, k, _ in vals)
    return 0.0 if has0 and not junk else None


def mk(cols, vals):
    return {c: v[0] for c, v in zip(cols, vals) if v[0] is not ABSENT}


# ---- (1) _dau: vet can 2 va 3 cot
for n in (1, 2, 3):
    cols = ["a", "b", "c"][:n]
    for vals in itertools.product(POOL, repeat=n):
        row = mk(cols, vals)
        got = MC._dau(row, *cols)
        want = oracle(vals)
        check("dau %r" % (row,), got == want and (got is None) == (want is None), (got, want))

# ---- (2) compute_*_rate + enrich_rows: 4 cot (tong/don cua 3 dai luong) ngau nhien + vet can 2 cot moi dai luong
random.seed(36)
COLS = {"act": ("totalActualQty", "actualQty"), "plan": ("totalPlanQty", "planQty"), "def": ("totalDefectQty", "defectQty")}


def one_case(vals):
    row = {}
    ov = {}
    i = 0
    for k, cols in COLS.items():
        vs = vals[i:i + 2]
        i += 2
        ov[k] = oracle(list(vs))
        row.update(mk(cols, vs))
    a, p, d = ov["act"], ov["plan"], ov["def"]
    exp_att = chi_so.ty_le_dat(a, p) if (a is not None and p is not None) else None
    exp_def = chi_so.ty_le_loi(d, a) if (a is not None and d is not None) else None
    exp_yld = chi_so.yield_(a, d) if (a is not None and d is not None) else None
    check("att %r" % (row,), MC.compute_achievement_rate(dict(row)) == exp_att, (MC.compute_achievement_rate(dict(row)), exp_att))
    check("def %r" % (row,), MC.compute_defect_rate(dict(row)) == exp_def, (MC.compute_defect_rate(dict(row)), exp_def))
    check("yld %r" % (row,), MC.compute_yield_rate(dict(row)) == exp_yld, (MC.compute_yield_rate(dict(row)), exp_yld))
    r = dict(row)
    e = MC.enrich_rows([r])[0]
    for key, exp in (("plan_attainment_percent", exp_att), ("defect_percent", exp_def), ("yield_percent", exp_yld)):
        if exp is None:
            check("enrich khong khoa %s %r" % (key, row), key not in e, e.get(key))
        else:
            check("enrich co khoa %s %r" % (key, row), e.get(key) == exp, e.get(key))
    # khoa tinh san khong bi ghi de
    r2 = dict(row, plan_attainment_percent=42.5, defect_percent=1.5, yield_percent=98.5)
    e2 = MC.enrich_rows([r2])[0]
    check("khong ghi de %r" % (row,), (e2["plan_attainment_percent"], e2["defect_percent"], e2["yield_percent"]) == (42.5, 1.5, 98.5))


for _ in range(6000):
    one_case([random.choice(POOL) for _ in range(6)])
# vet can: moi dai luong 2 cot, 'act' x 'plan' x 'def' chi dung 1 cot dau (gia tri la dai dien)
rep = [POOL[i] for i in (0, 1, 3, 14, 20, 26, 19)]
for combo in itertools.product(rep, repeat=3):
    one_case([combo[0], POOL[0], combo[1], POOL[0], combo[2], POOL[0]])
# bool/NaN/inf khong duoc thanh 0 % hay 100 %
check("bool/nan khong thanh 0%", MC.compute_defect_rate({"totalDefectQty": 3, "totalActualQty": float("nan")}) is None)
check("thieu defect khong 0%", MC.compute_defect_rate({"totalPlanQty": 100, "totalActualQty": 50}) is None)
check("thieu defect khong yield 100%", MC.compute_yield_rate({"totalPlanQty": 100, "totalActualQty": 50}) is None)
check("thieu actual khong attainment 0%", MC.compute_achievement_rate({"totalPlanQty": 100, "totalDefectQty": 5}) is None)
check("0 that giu 0%", MC.compute_defect_rate({"totalActualQty": 50, "totalDefectQty": 0}) == 0.0)
check("0 that giu yield 100", MC.compute_yield_rate({"totalActualQty": 50, "totalDefectQty": 0}) == 100.0)
check("0 that actual=0 -> attainment 0", MC.compute_achievement_rate({"totalPlanQty": 100, "totalActualQty": 0}) == 0.0)

# ---- (3) du lieu day du: giong het _dau THAT cua ban cu (bbe97b68)
try:
    src = subprocess.run(["git", "show", "bbe97b68:Backend/app/planner/metrics_insights.py"], cwd=BACKEND,
                         capture_output=True, text=True, timeout=30, check=True).stdout
    old = types.ModuleType("mi_old")
    old.__dict__["__name__"] = "app.planner.metrics_insights_old"
    old.__dict__["__package__"] = "app.planner"
    exec(compile(src, "metrics_insights_OLD", "exec"), old.__dict__)
    OC = old.MetricsComputer
except Exception as ex:  # noqa: BLE001
    OC = None
    check("nap ban cu that", False, repr(ex)[:200])

if OC is not None:
    check("ban cu khac ban moi (sanity)", OC._dau({}, "a") == 0.0 and MC._dau({}, "a") is None)
    rnd = random.Random(7)
    sets = 0
    for si in range(30):
        rows = []
        for _ in range(40):
            row = {}
            for cols in COLS.values():
                for c in cols:
                    t = rnd.random()
                    if t < 0.25:
                        v = 0
                    elif t < 0.3:
                        v = 0.0
                    elif t < 0.35:
                        v = "0"
                    elif t < 0.4:
                        v = -rnd.randint(1, 50)
                    elif t < 0.7:
                        v = rnd.randint(1, 5000)
                    elif t < 0.85:
                        v = round(rnd.uniform(0.1, 999), 3)
                    else:
                        v = str(rnd.randint(1, 9999))
                    row[c] = v
            rows.append(row)
        sets += 1
        for row in rows:
            for fn in ("compute_achievement_rate", "compute_defect_rate", "compute_yield_rate"):
                a = getattr(OC, fn)(dict(row))
                b = getattr(MC, fn)(dict(row))
                check("giong ban cu %s %r" % (fn, row), a == b, (a, b))
        ro = OC.enrich_rows([dict(r) for r in rows])
        rn = MC.enrich_rows([dict(r) for r in rows])
        check("enrich giong ban cu bo %d" % si, ro == rn)
    check("du 20 bo", sets >= 20)

print("TONG %d, SAI %d" % (total, fails))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)  # gop-2610-fix: mau run_all
sys.exit(1 if fails else 0)
