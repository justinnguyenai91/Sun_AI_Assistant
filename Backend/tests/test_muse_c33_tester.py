# -*- coding: utf-8 -*-
"""MUSE-C33N (tester) - so voi HAM THAT o bc117e90 (git show, nap vao module tam), khong dung ban chep tay.

(1) _so moi vs _so cu: >= 25 gia tri kieu EN hop le phai khop tuyet doi; gia tri doi hanh vi theo luat chi_so.so.
(2) _defect_rows_all_zero moi vs cu tren cung gia tri.
(3) Noi goi that: dem() voi serialQty (cu vs moi), _undeclared_defect_note voi hang '0,0'.
0 mang / DB / Docker / Groq. Chay: python tests/test_muse_c33_tester.py (tu Backend).
"""
import asyncio
import io
import math
import os
import subprocess
import sys
import types
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner import chi_so  # noqa: E402

GOC = "bc117e90"
REPO = os.environ.get("MUSE_C33_REPO") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))  # bien moi truong: chay tren ban sao dot bien
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def nap_cu(ten_file, ten_mod):
    """Nap file THAT o commit goc vao module tam (cung package de import tuong doi chay)."""
    src = subprocess.run(["git", "-C", REPO, "show", "%s:Backend/app/adapters/%s" % (GOC, ten_file)],
                         check=True, capture_output=True).stdout.decode("utf-8")
    m = types.ModuleType("app.adapters." + ten_mod)
    m.__package__ = "app.adapters"
    m.__file__ = "<%s:%s>" % (GOC, ten_file)
    sys.modules[m.__name__] = m
    exec(compile(src, m.__file__, "exec"), m.__dict__)
    return m


DC = nap_cu("dem_serial_service.py", "_goc_dem_serial_service")
MC = nap_cu("mes_api_adapter.py", "_goc_mes_api_adapter")
check("ban cu la ban that (float(v) trong _so)", "x = float(v)" in subprocess.run(
    ["git", "-C", REPO, "show", "%s:Backend/app/adapters/dem_serial_service.py" % GOC], capture_output=True).stdout.decode())
check("ban cu khac ban moi (khong tu so voi chinh no)", DC._so is not D._so and MC.ApiDataAdapter is not maa.ApiDataAdapter)

# ---------------------------------------------------------------- (1) _so
EN = [0, 1, 2, 3, 7, 10, 100, 12345, -1, -100, 0.5, 1.5, 2.5, -0.25, -2.5, 0.0, 1.0, 1e10, 1e-3,
      "0", "1", "2", "7", "100", "1.5", "1e3", "-0.25", "0.0", "1.0", "2.5", "1e-3", "+5", "-7", ".5", "5.", "1_0",
      " 3 ", "\t4\n", "1E2", "0.000", "-0", "007", Decimal("2"), Decimal("1.5")]
check(">= 25 gia tri EN", len(EN) >= 25, len(EN))
for v in EN:
    a, b = D._so(v), DC._so(v)
    check("EN _so %r moi==cu" % (v,), a == b and type(a) == type(b), (a, b))
    check("EN _so %r == chi_so.so" % (v,), a == chi_so.so(v), a)

# Gia tri doi hanh vi: phai ra DUNG luat chi_so.so (so voi gia tri tuyet doi, khong chi so voi chi_so.so)
DOI = [(True, None), (False, None), ("1,0", 1.0), ("0,0", 0.0), ("0%", 0.0), ("95%", 95.0), ("1,234", 1234.0),
       ("95,5", 95.5), ("0,125", 0.125), (10 ** 400, None), (float("nan"), None), (float("inf"), None),
       (float("-inf"), None), ("nan", None), ("inf", None), ("1e400", None), ("abc", None), ("", None), (None, None),
       ([], None), ({}, None), ("1,2,3", None), ("1.234.567", 1234567.0), ("1,234.5", 1234.5), ("1​0", 10.0)]
for v, want in DOI:
    check("DOI _so %r == %r" % (v, want), D._so(v) == want, D._so(v))
check("hanh vi cu cua True la 1.0 (xac nhan goc)", DC._so(True) == 1.0)
check("hanh vi cu cua '1,0' la None (xac nhan goc)", DC._so("1,0") is None)

# ---------------------------------------------------------------- (2) _defect_rows_all_zero
def rows(*vs):
    return [{"processDefect": {"defectQty": v}} for v in vs]


def dz(mod, plan, rs):
    a = object.__new__(mod.ApiDataAdapter)
    try:
        return a._defect_rows_all_zero(plan, rs)
    except Exception as e:  # noqa: BLE001
        return "EXC:" + type(e).__name__


EN_D = [0, "0", 0.0, "0.0", " 0 ", "0e5", -0.0, 1, "1", "1.5", 0.5, -1, "-3", "-0.25", 7, 100, "1e3", "1e-3", Decimal(0),
        Decimal(5), "nan", "inf", "abc", "", "   ", {"a": 0}, [0], "1e400", float("nan"), float("-inf")]
check(">= 25 gia tri EN defect", len(EN_D) >= 25)
for v in EN_D:
    for plan in ({}, {"measure": {"op": "sum"}}):
        a, b = dz(maa, plan, rows(v)), dz(MC, plan, rows(v))
        check("defect EN %r moi==cu" % (v,), a == b, (a, b))
for combo in ([0, 0], [0, "0", 0.0], [0, 1], ["0", "abc"], [0, "nan"], [-1, 1]):
    check("defect tap %r moi==cu" % (combo,), dz(maa, {}, rows(*combo)) == dz(MC, {}, rows(*combo)))
for plan in ({"measure": {"op": "count"}}, {"measure": {"assume_one_if_missing": True}}, {"measure": {"field": ["qty"]}}):
    for rs in ([], [{}], [{"processDefect": {}}], [{"qty": 0}], [{"qty": 2}], [5], "x", None):
        check("defect nhanh %r %r moi==cu" % (plan, rs), dz(maa, plan, rs) == dz(MC, plan, rs))
DOI_D = [(True, False), (False, False), ("0,0", True), ("0%", True), ("0,00", True), ("1,000", False), ("1,5", False),
         (10 ** 400, False), (float("nan"), False), ("inf", False), ("abc", False)]
for v, want in DOI_D:
    check("defect DOI %r moi=%r" % (v, want), dz(maa, {}, rows(v)) is want, dz(maa, {}, rows(v)))
check("defect cu '0,0' = False (goc)", dz(MC, {}, rows("0,0")) is False)
check("defect cu 10**400 = EXC OverflowError (goc)", dz(MC, {}, rows(10 ** 400)) == "EXC:OverflowError")
check("defect moi 10**400 khong nem", dz(maa, {}, rows(10 ** 400)) is False)

# ---------------------------------------------------------------- (3) noi goi that: dem()
NGAY = date(2026, 10, 19)


def drow(qty, utc="2026-10-19T03:30:00Z", serial=None):
    r = {"factoryCode": "FAC01", "process": "P1", "serialQty": qty, "productionTime": utc}
    if serial:
        r["serialNo"] = serial
    return r


def dem_ket(mod, rs):
    return mod.dem(rs, NGAY, "09:00", "12:00")


for qty in (1, 2, "1", "2.0", 3, "1e0", 0, -1, "0", None, "abc", "nan", "inf", 1e400):
    rs = [drow(qty, serial="S1"), drow(1, serial="S2")]
    check("dem EN serialQty=%r moi==cu" % (qty,), dem_ket(D, rs) == dem_ket(DC, rs), (dem_ket(D, rs), dem_ket(DC, rs)))
for qty in (True, False):
    rs = [drow(qty, serial="S1"), drow(1, serial="S2")]
    moi, cu = dem_ket(D, rs), dem_ket(DC, rs)
    check("dem serialQty=%r moi: bo dong, khong dem" % (qty,), moi["so_luot"] == 1 and moi["bo_dong"] == 1, moi)
    check("dem serialQty=%r cu (goc): True dem 1 luot" % (qty,), (cu["so_luot"] == 2) if qty is True else (cu["bo_dong"] == 1), cu)
    check("dem serialQty=%r khong lot vao MANUAL" % (qty,), moi["manual_dong"] == 0, moi)
rs = [drow("1,0", serial="S1")]
check("dem '1,0': cu bo_dong, moi dem 1 luot SERIAL", dem_ket(DC, rs)["bo_dong"] == 1 and dem_ket(D, rs)["so_luot"] == 1)
rs = [drow("1,234", serial="S1")]
check("dem '1,234' moi = MANUAL 1234", dem_ket(D, rs)["manual_dong"] == 1 and dem_ket(D, rs)["manual_qty"] == 1234, dem_ket(D, rs))
rs = [drow(10 ** 400, serial="S1")]
check("dem 10**400 khong nem, bo dong", dem_ket(D, rs)["bo_dong"] == 1)
rs = [drow("0,0", serial="S1")]
check("dem '0,0' bo dong (q<=0) ca cu lan moi", dem_ket(D, rs)["bo_dong"] == 1 and dem_ket(DC, rs)["bo_dong"] == 1)

# ---------------------------------------------------------------- (3b) _undeclared_defect_note
DEFECT = "/process-defect/search-v2"
MEAS = {"var": "defect_count", "op": "sum", "field": ["processDefect.defectQty", "defectQty"]}


def plan_nm():
    return {"entity": "defect", "action": "statistic", "endpoint": DEFECT, "method": "GET", "measure": dict(MEAS),
            "filters": {"from": "2025-12-31", "to": "2026-01-01", "factoryCode": "DJVN"}}


def ghi_chu(mod, rs, count):
    """Goi _undeclared_defect_note THAT; kho gia: product_defect_span tra {'count': count}."""
    real = (dw_reader.enabled, dw_reader.product_defect_span)
    goi = []

    async def span(code):
        goi.append(code)
        return {"count": count}

    dw_reader.enabled = lambda: True
    dw_reader.product_defect_span = span
    data_notes.begin()
    try:
        a = object.__new__(mod.ApiDataAdapter)
        asyncio.run(a._undeclared_defect_note(plan_nm(), rs))
        return data_notes.snapshot()["notes"], goi
    finally:
        dw_reader.enabled, dw_reader.product_defect_span = real


for v in ("0,0", "0%"):
    n_moi, g_moi = ghi_chu(maa, rows(v), 0)
    n_cu, g_cu = ghi_chu(MC, rows(v), 0)
    check("note %r kho 0 dong: moi CO ghi chu DJVN" % (v,), len(n_moi) == 1 and n_moi[0][0].startswith("DJVN:") and g_moi, n_moi)
    check("note %r kho 0 dong: cu KHONG ghi chu (goc)" % (v,), n_cu == [] and g_cu == [], n_cu)
    n2, _ = ghi_chu(maa, rows(v), 3585)
    check("note %r kho 3585 dong: moi khong ghi chu (nha may da tung khai bao)" % (v,), n2 == [], n2)
for v in (0, "0", 0.0, " 0 "):
    n_moi, _ = ghi_chu(maa, rows(v), 0)
    n_cu, _ = ghi_chu(MC, rows(v), 0)
    check("note EN %r moi==cu (co ghi chu)" % (v,), len(n_moi) == 1 and n_moi == n_cu, (n_moi, n_cu))
for v in (1, "1,000", "abc", "nan", True, False, 10 ** 400, -1):
    n_moi, g_moi = ghi_chu(maa, rows(v), 0)
    check("note %r khong toan 0 -> khong ghi chu, khong doc kho" % (v,), n_moi == [] and g_moi == [], (n_moi, g_moi))
# 10**400: cu nem OverflowError ra khoi _undeclared_defect_note (khong bi nuot) -> moi khong nem
try:
    ghi_chu(MC, rows(10 ** 400), 0)
    cu_nem = False
except OverflowError:
    cu_nem = True
check("note 10**400: goc nem OverflowError, moi khong", cu_nem)

if fails:
    print("KHONG DAT - %d loi / %d ca" % (fails, total))
    sys.exit(1)
print("DAT - 0 loi / %d ca" % total)
