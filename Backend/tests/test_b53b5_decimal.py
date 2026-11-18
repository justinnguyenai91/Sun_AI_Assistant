# -*- coding: utf-8 -*-
"""B53b5 vong 3 — _so() doc decimal.Decimal nhu so (NUMERIC tu DB), khong Groq/MES/DB.

A. Lop Decimal qua _so: huu han -> float; NaN / sNaN / Infinity / qua lon -> None (khong nem loi).
B. Kieu la khac (Fraction, complex, list, bytes, bool) van None — chi mo rong dung Decimal, khong doan.
C. Decimal qua tra_loi / _tra_loi_giam: chon dung line, Decimal NaN o ten truoc roi qua ten sau.
D. Dot bien trong tempfile.mkdtemp(): bo nhanh Decimal -> A/C do.

Chay: python tests/test_b53b5_decimal.py (tu thu muc Backend).
"""
import copy
import importlib.util
import io
import os
import shutil
import sys
import tempfile
from decimal import Decimal
from fractions import Fraction

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

GOC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app", "ai", "chi_ra_top.py"))

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def nap(duong, ten):
    spec = importlib.util.spec_from_file_location(ten, duong)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


crt = nap(GOC, "b53b5_decimal_goc")

from app.planner import hieu_cau as _hc  # noqa: E402

_TOOL = {"production": "san_luong", "loss_time": "dung_may", "defect": "loi", "oee": "oee"}


def _khung(cau, chi_so, chieu=None, nguyen_van=None, entity="production"):
    # Frame as the LLM would fill it for this question, validated by kiem_khung (E574).
    khung = {"loai_cau": "data"}
    if chi_so:
        khung["chi_so"] = list(chi_so)
    if chieu:
        khung["sap_xep"] = {"chieu": chieu, "nguyen_van": nguyen_van}
    return _hc.kiem_khung({"kind": "data", "tool": _TOOL.get(entity, "san_luong"), "args": {},
                           "khung": khung}, cau, {}) or {}


def _spec(mod, cau, chi_so, chieu, nguyen_van, entity="production", group_by=None):
    plan = {"khung": _khung(cau, chi_so, chieu, nguyen_van, entity)}
    if group_by:
        plan["args"] = {"group_by": list(group_by)}
    return mod.nhan_dien_tu_phieu(plan, entity)


# Question -> (chi_so, chieu, nguyen_van): the ranking frame the LLM fills (E574).
_KHUNG_CAU = {
    "line nào đạt kế hoạch thấp nhất?": (["plan_attainment_percent"], "tang", "thấp nhất"),
    "line nào có sản lượng thấp nhất?": (["actual_production_qty"], "tang", "thấp nhất"),
    "line nào giảm nhiều nhất?": (["variance_qty"], "giam", "nhiều nhất"),
}

CAU_KH = "line nào đạt kế hoạch thấp nhất?"
CAU_SL = "line nào có sản lượng thấp nhất?"
CAU_GIAM = "line nào giảm nhiều nhất?"


def hoi(m, cau, rows):
    chi_so, chieu, nv = _KHUNG_CAU[cau]
    return m.tra_loi(_spec(m, cau, chi_so, chieu, nv), copy.deepcopy(rows), "vi")


def an_toan(m, v):
    try:
        return ("ok", m._so(v))
    except Exception as e:  # noqa: BLE001 — muon biet co nem loi khong
        return ("loi", type(e).__name__)


def ca_a(m):
    ca = [
        ("Decimal 82.24", Decimal("82.24"), 82.24),
        ("Decimal 0", Decimal("0"), 0.0),
        ("Decimal -0", Decimal("-0"), 0.0),
        ("Decimal -1", Decimal("-1"), -1.0),
        ("Decimal 1E+3", Decimal("1E+3"), 1000.0),
        ("Decimal 1E+400 (qua float)", Decimal("1E+400"), None),
        ("Decimal NaN", Decimal("NaN"), None),
        ("Decimal sNaN", Decimal("sNaN"), None),
        ("Decimal Infinity", Decimal("Infinity"), None),
        ("Decimal -Infinity", Decimal("-Infinity"), None),
    ]
    kq = []
    for ten, v, mong in ca:
        trang, gt = an_toan(m, v)
        kq.append((ten, trang == "ok" and gt == mong))
    return kq


def ca_c(m):
    kq = []
    rows = [{"lineCode": "A", "plan_qty": Decimal("100"), "actual_production_qty": Decimal("50")},
            {"lineCode": "B", "plan_qty": 100.0, "actual_production_qty": 90.0}]
    t = hoi(m, CAU_KH, rows)
    kq.append(("C1 KH Decimal -> A 50%", bool(t) and "A:" in t and "50,00%" in t and "B:" not in t))
    rows = [{"lineCode": "A", "actual_production_qty": Decimal("82.24")},
            {"lineCode": "B", "actual_production_qty": 90}]
    t = hoi(m, CAU_SL, rows)
    kq.append(("C2 SL Decimal le -> A", bool(t) and "A:" in t and "B:" not in t))
    # Decimal NaN o ten cu phai roi qua ten moi hop le (cung lop voi float NaN o vong 2)
    rows = [{"lineCode": "A", "planQty": Decimal("NaN"), "plan_qty": Decimal("100"),
             "actual_production_qty": Decimal("10")},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(m, CAU_KH, rows)
    kq.append(("C3 planQty Decimal NaN roi qua plan_qty -> A 10%", bool(t) and "A:" in t and "10,00%" in t))
    rows = [{"month": "2026-07", "lineCode": "A", "actual_production_qty": Decimal("100")},
            {"month": "2026-08", "lineCode": "A", "actual_production_qty": Decimal("10")},
            {"month": "2026-07", "lineCode": "B", "actual_production_qty": 100},
            {"month": "2026-08", "lineCode": "B", "actual_production_qty": 80}]
    t = hoi(m, CAU_GIAM, rows)
    kq.append(("C4 giam Decimal -> A giam 90", bool(t) and "A" in t and "90" in t))
    return kq


def phan_a():
    for ten, ok in ca_a(crt):
        check("A " + ten, ok)


def phan_b():
    for ten, v in [("Fraction 1/2", Fraction(1, 2)), ("complex", 1 + 0j), ("list", [1]),
                   ("bytes", b"5"), ("bool True", True), ("bool False", False), ("object", object())]:
        trang, gt = an_toan(crt, v)
        check("B %s -> None, khong nem (%s %r)" % (ten, trang, gt), trang == "ok" and gt is None)


def phan_c():
    for ten, ok in ca_c(crt):
        check(ten, ok)


def phan_d():
    t = tempfile.mkdtemp(prefix="b53b5_decimal_")
    try:
        goc = open(GOC, encoding="utf-8").read()
        # B65-2 luot 2: _so chuyen phan doc so sang chi_so.so; Decimal duoc nhan o bo loc kieu truoc khi goi
        # -> dot bien bo Decimal khoi bo loc = Decimal thanh "kieu la" (y het dot bien nhanh Decimal cu)
        cu = "not isinstance(v, (bool, int, float, decimal.Decimal)):"
        moi = "not isinstance(v, (bool, int, float)):"
        check("D0 tim thay nhanh Decimal de dot bien", cu in goc)
        duong = os.path.join(t, "dot_bien.py")
        with open(duong, "w", encoding="utf-8") as f:
            f.write(goc.replace(cu, moi))
        db = nap(duong, "b53b5_decimal_dot_bien")
        do_a = [ten for ten, ok in ca_a(db) if not ok]
        do_c = [ten for ten, ok in ca_c(db) if not ok]
        # Ban dot bien tra None cho moi Decimal -> chi cac ca huu han do, cac ca mong None van "dung"
        check("D1 dot bien -> A do ca Decimal huu han (%s)" % do_a, len(do_a) == 5)
        check("D2 dot bien -> C do het (%s)" % do_c, len(do_c) == 4)
    finally:
        shutil.rmtree(t, ignore_errors=True)


phan_a()
phan_b()
phan_c()
phan_d()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
