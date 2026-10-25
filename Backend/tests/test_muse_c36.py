# -*- coding: utf-8 -*-
"""MUSE-C36 — _dau khong duoc bien "thieu so" thanh 0.

Bat bien cua _dau (chi sua _dau, khong sua compute_*/enrich/planner; chu SP 24/10, vong 2):
  1. so khac 0 dau tien theo thu tu cot (cot tong = 0 thi roi sang cot tung lenh);
  2. neu khong co so khac 0, co it nhat MOT cot la 0 that, VA khong cot nao rac -> 0.0;
  3. con lai (moi cot deu vang / None / "" / khong doc duoc, hoac co cot rac) -> None.

Chay:  python tests/test_muse_c36.py   (tu thu muc Backend)
"""
import os
import sys
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner import chi_so  # noqa: E402
from app.planner import metrics_insights as MI  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

MC = MI.MetricsComputer
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI %s%s" % (name, ("" if got is None else " -> %r" % (got,))))


def _dau_cu(row, *cots):
    """BAN SAO CU cua _dau truoc MUSE-C36 (dung de so sanh, khong dung de tinh)."""
    hong = False
    for c in cots:
        raw = row.get(c)
        v = chi_so.so(raw)
        if v:
            return v
        if v is None and raw not in (None, ""):
            hong = True
    return None if hong else 0.0


# ---------------------------------------------------------------- (a) _dau
DAU_CASES = [
    ("tong khac 0 dau", {"t": 5, "d": 2}, ("t", "d"), 5.0),
    ("tong 0 roi sang don", {"t": 0, "d": 7}, ("t", "d"), 7.0),
    ("tong vang, don 7", {"d": 7}, ("t", "d"), 7.0),
    ("tong 0, don vang", {"t": 0}, ("t", "d"), 0.0),
    ("tong vang, don 0", {"d": 0}, ("t", "d"), 0.0),
    ("tong None, don rac", {"t": None, "d": "abc"}, ("t", "d"), None),
    ("tong rac, don vang", {"t": "abc"}, ("t", "d"), None),
    # Vong 2 (chu SP 24/10): o rac thang 0 that khi chua co so khac 0 nao.
    ("tong rac, don 0 that", {"t": "abc", "d": 0}, ("t", "d"), None),
    ("tong 0, don rac", {"t": 0, "d": "x"}, ("t", "d"), None),
    ("tong rac, don 0 that (dao)", {"t": "x", "d": 0}, ("t", "d"), None),
    ("tong 0, don None", {"t": 0, "d": None}, ("t", "d"), 0.0),
    ("tong 0, don ''", {"t": 0, "d": ""}, ("t", "d"), 0.0),
    ("tong 0, don 5", {"t": 0, "d": 5}, ("t", "d"), 5.0),
    ("tong rac, don 5", {"t": "x", "d": 5}, ("t", "d"), 5.0),
    ("tong '0,0'", {"t": "0,0"}, ("t", "d"), 0.0),
    ("tong '0%'", {"t": "0%"}, ("t", "d"), 0.0),
    ("tong False (bool khong phai so)", {"t": False}, ("t", "d"), None),
    ("tong True (bool khong phai so)", {"t": True}, ("t", "d"), None),
    ("tong NaN", {"t": float("nan")}, ("t", "d"), None),
    ("tong inf", {"t": float("inf")}, ("t", "d"), None),
    ("tong 10**400", {"t": 10 ** 400}, ("t", "d"), None),
    ("tong ''", {"t": ""}, ("t", "d"), None),
    ("tong khoang trang", {"t": "   "}, ("t", "d"), None),
    ("tong -0.0", {"t": -0.0}, ("t", "d"), 0.0),
    ("tong am", {"t": -5}, ("t", "d"), -5.0),
    ("tong 0, don am", {"t": 0.0, "d": -3}, ("t", "d"), -3.0),
    ("ca hai vang", {}, ("t", "d"), None),
    ("tong '95,5'", {"t": "95,5"}, ("t", "d"), 95.5),
    ("tong '1,234'", {"t": "1,234"}, ("t", "d"), 1234.0),
    ("tong '1,200', don '95.5'", {"t": "1,200", "d": "95.5"}, ("t", "d"), 1200.0),
    ("ca hai rac", {"t": "x", "d": "y"}, ("t", "d"), None),
    ("tong None, don ''", {"t": None, "d": ""}, ("t", "d"), None),
    ("tong 0, don 0", {"t": 0, "d": 0}, ("t", "d"), 0.0),
    ("don '0' dang chuoi", {"d": "0"}, ("t", "d"), 0.0),
    ("tong Decimal(0)", {"t": Decimal("0")}, ("t", "d"), 0.0),
    ("tong '0.0'", {"t": "0.0"}, ("t", "d"), 0.0),
]
for name, row, cots, want in DAU_CASES:
    check("_dau %s" % name, MC._dau(row, *cots) == want, MC._dau(row, *cots))

# ---------------------------------------------------------------- (b) enrich_rows
KEYS = ("plan_attainment_percent", "defect_percent", "yield_percent")


def enrich(row):
    r = dict(row)
    MC.enrich_rows([r])
    return r


r = enrich({"totalPlanQty": 100, "totalActualQty": 50})
check("tai hien 1: defect thieu -> khong defect_percent", "defect_percent" not in r, r)
check("tai hien 1: defect thieu -> khong yield_percent", "yield_percent" not in r, r)
check("tai hien 1: dat van 50%", r.get("plan_attainment_percent") == 50.0, r)

r = enrich({"totalPlanQty": 100, "totalDefectQty": 5})
check("tai hien 2: actual thieu -> khong attainment", "plan_attainment_percent" not in r, r)
check("tai hien 2: actual thieu -> khong defect_percent", "defect_percent" not in r, r)
check("tai hien 2: actual thieu -> khong yield_percent", "yield_percent" not in r, r)

r = enrich({"totalPlanQty": 100, "totalActualQty": 50, "totalDefectQty": 5})
check("du lieu du: 50/10/90", (r.get("plan_attainment_percent"), r.get("defect_percent"),
                              r.get("yield_percent")) == (50.0, 10.0, 90.0), r)

r = enrich({"totalPlanQty": 100, "totalActualQty": 50, "totalDefectQty": 0})
check("loi 0 that: defect 0, yield 100", (r.get("defect_percent"), r.get("yield_percent")) == (0.0, 100.0), r)

r = enrich({"totalPlanQty": 100, "totalActualQty": 0, "totalDefectQty": 5})
check("actual 0 that: attainment 0", r.get("plan_attainment_percent") == 0.0, r)

r = enrich({"plan_attainment_percent": 90, "totalPlanQty": 100, "totalActualQty": 90,
            "totalDefectQty": 9})
check("template da tinh: khong ghi de attainment", r.get("plan_attainment_percent") == 90, r)
check("template da tinh: defect van tinh", r.get("defect_percent") == 10.0, r)

r = enrich({"plan_attainment_percent": "", "totalPlanQty": 100, "totalActualQty": 50,
            "totalDefectQty": 5})
check("key '' duoc lap day", r.get("plan_attainment_percent") == 50.0, r)

r = enrich({"totalPlanQty": 100, "totalActualQty": -20, "totalDefectQty": 0})
check("actual am: van ra so nhu cu", r.get("plan_attainment_percent") == -20.0, r)

rows = [{"totalPlanQty": 100, "totalActualQty": 50, "totalDefectQty": 5}, "khong phai dict"]
MC.enrich_rows(rows)
check("dong khong phai dict bi bo qua", rows[0].get("plan_attainment_percent") == 50.0 and rows[1] == "khong phai dict", rows)

# ---------------------------------------------------------------- (c) cu vs moi, du lieu DU
OLD_FNS = (("plan_attainment_percent", lambda row: chi_so.ty_le_dat(
                _dau_cu(row, "totalActualQty", "actualQty"), _dau_cu(row, "totalPlanQty", "planQty"))),
           ("defect_percent", lambda row: chi_so.ty_le_loi(
                _dau_cu(row, "totalDefectQty", "defectQty"), _dau_cu(row, "totalActualQty", "actualQty"))),
           ("yield_percent", lambda row: chi_so.yield_(
                _dau_cu(row, "totalActualQty", "actualQty"), _dau_cu(row, "totalDefectQty", "defectQty"))))
FULL = [
    (100, 100, 50, 50, 5, 5), (100, 100, 0, 0, 0, 0), (0, 0, 0, 0, 0, 0),
    (200, 200, 200, 200, 0, 0), (80, 80, 120, 120, 10, 10), (100, 100, 50, 50, 50, 50),
    (1, 1, 1, 1, 1, 1), (0, 100, 10, 10, 2, 2), (100, 100, 0, 50, 5, 5),
    (100, 100, 50, 50, 0, 5), (1000, 1000, 999, 999, 1, 1), (33, 33, 11, 11, 3, 3),
    (100, 100, 100, 100, 100, 100), (7, 7, 3, 3, 0, 0), (90, 90, 45, 45, 9, 9),
    (60, 60, 0, 0, 0, 0), (0, 0, 0, 0, 5, 5), (120, 120, 60, 60, 30, 30),
    (250, 250, 125, 125, 25, 25), (10, 10, 9, 9, 1, 1),
]
for i, (tp, pq, ta, aq, td, dq) in enumerate(FULL):
    ds = {"totalPlanQty": tp, "planQty": pq, "totalActualQty": ta, "actualQty": aq,
          "totalDefectQty": td, "defectQty": dq}
    moi = enrich(ds)
    moi_pct = {k: moi[k] for k in KEYS if k in moi}
    cu_pct = {}
    for k, fn in OLD_FNS:
        v = fn(ds)
        if v is not None:
            cu_pct[k] = v
    check("du lieu du %d: moi == cu" % i, moi_pct == cu_pct, (moi_pct, cu_pct))

# ---------------------------------------------------------------- (d) qua _response_phase that


def _pl():
    return Planner(None, None, maa.ApiDataAdapter())


def _resp(rows):
    return _pl()._response_phase([dict(r) for r in rows], {"group_by": "line"})


out = _resp([{"lineCode": "L1", "modelCode": "M1", "planQty": 100, "actualQty": 50, "tactTime": 10}])
data = out.get("data") or []
check("response_phase tai hien 1: 1 nhom L1", len(data) == 1 and data[0].get("lineCode") == "L1", data)
# QUAN SAT (goi nay, planner truoc C34): tong thieu da bi che thanh 0.0 truoc khi enrich,
# nen % tho van la 0.0/100.0. Khong assert % tho; chi assert phan mo phong tong None kieu C34.
print("QUAN SAT R1 %% tho (planner truoc C34): %r" % ({k: data[0].get(k) for k in KEYS} if data else None,))
if data:
    sim = dict(data[0])
    for k in KEYS:
        sim.pop(k, None)
    sim["totalDefectQty"] = None
    MC.enrich_rows([sim])
    check("mo phong C34 R1: khong defect_percent", "defect_percent" not in sim, sim)
    check("mo phong C34 R1: khong yield_percent", "yield_percent" not in sim, sim)
    check("mo phong C34 R1: attainment 50", sim.get("plan_attainment_percent") == 50.0, sim)

out = _resp([{"lineCode": "L1", "modelCode": "M1", "planQty": 100, "defectQty": 5, "tactTime": 10}])
data = out.get("data") or []
check("response_phase tai hien 2: 1 nhom L1", len(data) == 1 and data[0].get("lineCode") == "L1", data)
print("QUAN SAT R2 %% tho (planner truoc C34): %r" % ({k: data[0].get(k) for k in KEYS} if data else None,))
if data:
    sim = dict(data[0])
    for k in KEYS:
        sim.pop(k, None)
    sim["totalActualQty"] = None
    MC.enrich_rows([sim])
    check("mo phong C34 R2: khong attainment", "plan_attainment_percent" not in sim, sim)
    check("mo phong C34 R2: khong defect_percent", "defect_percent" not in sim, sim)
    check("mo phong C34 R2: khong yield_percent", "yield_percent" not in sim, sim)

print("DAT %d SAI %d" % (total - fails, fails))
print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))  # gop-2610-fix: mau run_all
sys.exit(1 if fails else 0)
