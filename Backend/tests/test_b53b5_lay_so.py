# -*- coding: utf-8 -*-
"""B53b5 vong sua 2 — doc so theo thu tu ten cot: ten truoc HONG thi roi qua ten sau (theo LOP gia tri).

Loi tester1 (T1-T3): _lay chi roi qua ten sau khi ten truoc la None -> NaN / "inf" / rac o ten cu che mat
ten moi hop le, dong bi loai, chon sai line. Sua: _lay_so lay so HUU HAN dau tien (parse bang _so).

A. Ten truoc thuoc moi lop hong (None, NaN, inf, -inf, "", "abc", "inf", "nan", bool, dict, list, "1.234")
   + ten sau hop le -> dung ten sau; ca dat_ke_hoach (plan + actual), san_luong, giam theo thang.
B. Ca hai ten hop le -> ten truoc thang (giu C3 cua coder); ba ten (totalPlanQty) cung roi dung thu tu.
C. Ca hai hong -> bo dong + ghi chu nhu cu; moi dong hong -> None nhu cu.
D. So am / 0 o ten truoc la so hop le -> giu hanh vi cu (am: bo dong; plan 0: bo line; actual 0: 0%).
E. Dot bien trong tempfile.mkdtemp(): _lay_so quay ve kiem `is not None` -> A do.

Chay:  python tests/test_b53b5_lay_so.py   (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import copy
import importlib.util
import io
import os
import shutil
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
# B65-1: chi_ra_top goi app.planner.chi_so (mot nguon phep chia) -> Backend phai co tren sys.path; chi_so chi dung
# stdlib nen van khong keo env cua app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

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
    # Nap thang file (module chi dung stdlib) -> khong keo app.ai.__init__ va env cua app
    spec = importlib.util.spec_from_file_location(ten, duong)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


crt = nap(GOC, "b53b5_lay_so_goc")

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

HONG = [("None", None), ("NaN", float("nan")), ("inf", float("inf")), ("-inf", float("-inf")),
        ("rong", ""), ("abc", "abc"), ("chuoi inf", "inf"), ("chuoi nan", "nan"), ("True", True),
        ("False", False), ("dict", {"v": 1}), ("list", [1]), ("1.234 mo ho", "1.234"), ("khoang trang", "  ")]

CAU_KH = "line nào đạt kế hoạch thấp nhất?"
CAU_SL = "line nào có sản lượng thấp nhất?"
CAU_GIAM = "line nào giảm nhiều nhất?"


# Question -> (chi_so, chieu, nguyen_van): the ranking frame the LLM fills (E574).
_KHUNG_CAU = {
    "line nào đạt kế hoạch thấp nhất?": (["plan_attainment_percent"], "tang", "thấp nhất"),
    "line nào có sản lượng thấp nhất?": (["actual_production_qty"], "tang", "thấp nhất"),
    "line nào giảm nhiều nhất?": (["variance_qty"], "giam", "nhiều nhất"),
}


def hoi(m, cau, rows, ky=None):
    chi_so, chieu, nv = _KHUNG_CAU[cau]
    return m.tra_loi(_spec(m, cau, chi_so, chieu, nv), copy.deepcopy(rows), "vi", ky=ky)


def ca_a(m):
    """[(ten, dat?)] — moi lop hong o ten truoc + ten sau hop le -> dung ten sau."""
    kq = []
    for ten, v in HONG:
        # A 50/100 = 50% thap hon B 90%; neu dong A bi loai thi tra B (sai)
        rows = [{"lineCode": "A", "planQty": v, "plan_qty": 100, "actualQty": v, "actual_production_qty": 50},
                {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
        t = hoi(m, CAU_KH, rows)
        kq.append(("A1 ca hai ten cu %s -> A 50%% (%s)" % (ten, t),
                   bool(t) and "A:" in t and "50,00%" in t and "B:" not in t and "Bỏ qua" not in t))
        rows = [{"lineCode": "A", "planQty": v, "plan_qty": 100, "actual_production_qty": 50},
                {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
        t = hoi(m, CAU_KH, rows)
        kq.append(("A2 chi planQty %s -> A 50%% (%s)" % (ten, t), bool(t) and "A:" in t and "50,00%" in t))
        rows = [{"lineCode": "A", "plan_qty": 100, "actualQty": v, "actual_production_qty": 50},
                {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
        t = hoi(m, CAU_KH, rows)
        kq.append(("A3 chi actualQty %s -> A 50%% (%s)" % (ten, t), bool(t) and "A:" in t and "50,00%" in t))
        # San luong: A 50 < B 90
        rows = [{"lineCode": "A", "actualQty": v, "actual_production_qty": 50},
                {"lineCode": "B", "actual_production_qty": 90}]
        t = hoi(m, CAU_SL, rows)
        kq.append(("A4 san luong actualQty %s -> A 50 (%s)" % (ten, t),
                   bool(t) and "A:" in t and "B:" not in t and "Bỏ qua" not in t))
        # Giam theo thang: A 100 -> 10 (giam 90) nhieu hon B 100 -> 80; dong A thang 8 co ten cu hong
        rows = [{"month": "2026-07", "lineCode": "A", "actual_production_qty": 100},
                {"month": "2026-08", "lineCode": "A", "actualQty": v, "actual_production_qty": 10},
                {"month": "2026-07", "lineCode": "B", "actual_production_qty": 100},
                {"month": "2026-08", "lineCode": "B", "actual_production_qty": 80}]
        t = hoi(m, CAU_GIAM, rows)
        kq.append(("A5 giam actualQty %s -> A, khong bo dong (%s)" % (ten, t),
                   bool(t) and "A" in t and "Bỏ qua" not in t))
    return kq


def phan_a():
    for ten, ok in ca_a(crt):
        check(ten, ok)


def phan_b():
    # Ca hai hop le -> ten truoc thang (planQty 200, actualQty 50 -> 25%, khong phai 90/100)
    rows = [{"lineCode": "A", "planQty": 200, "plan_qty": 100, "actualQty": 50, "actual_production_qty": 90},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("B1 ca hai hop le -> ten truoc: A 25%% (%s)" % t, bool(t) and "A:" in t and "25,00%" in t)
    # Chuoi so hop le o ten truoc ("1,000" phay nghin) van la so -> thang
    rows = [{"lineCode": "A", "planQty": "1,000", "plan_qty": 100, "actualQty": "100", "actual_production_qty": 90},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("B2 chuoi '1,000' o ten truoc -> A 10%% (%s)" % t, bool(t) and "A:" in t and "10,00%" in t)
    # Ba ten: totalPlanQty NaN, planQty "abc", plan_qty 100 -> roi toi ten thu ba
    rows = [{"lineCode": "A", "totalPlanQty": float("nan"), "planQty": "abc", "plan_qty": 100,
             "totalActualQty": float("inf"), "actualQty": None, "actual_production_qty": 30},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("B3 ba ten, hai ten dau hong -> A 30%% (%s)" % t, bool(t) and "A:" in t and "30,00%" in t)
    # totalPlanQty hop le, planQty NaN, plan_qty khac -> dung totalPlanQty (ten dau)
    rows = [{"lineCode": "A", "totalPlanQty": 400, "planQty": float("nan"), "plan_qty": 100,
             "actual_production_qty": 40},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("B4 ten dau hop le -> A 10%% (%s)" % t, bool(t) and "A:" in t and "10,00%" in t)


def phan_c():
    # Ca hai ten hong -> bo dong + ghi chu nhu cu
    rows = [{"lineCode": "A", "planQty": float("nan"), "plan_qty": "abc", "actual_production_qty": 10},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60},
            {"lineCode": "C", "plan_qty": 100, "actual_production_qty": 70}]
    t = hoi(crt, CAU_KH, rows)
    check("C1 plan ca hai hong -> bo A, B 60%%, ghi chu 1 dong (%s)" % t,
          bool(t) and "B:" in t and "A:" not in t and "Bỏ qua 1 dòng" in t)
    rows = [{"lineCode": "A", "plan_qty": 100, "actualQty": "inf", "actual_production_qty": float("nan")},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("C2 actual ca hai hong -> bo A, ghi chu (%s)" % t,
          bool(t) and "B:" in t and "A:" not in t and "Bỏ qua 1 dòng" in t)
    # Moi dong hong het -> khong tinh duoc -> None (LLM lo) nhu cu
    rows = [{"lineCode": "A", "planQty": float("nan"), "actualQty": "x"},
            {"lineCode": "B", "plan_qty": "", "actual_production_qty": float("inf")}]
    check("C3 moi dong hong -> None", hoi(crt, CAU_KH, rows) is None)
    # Khong co cot nao -> None nhu cu
    check("C4 khong co cot so -> None", hoi(crt, CAU_KH, [{"lineCode": "A"}, {"lineCode": "B"}]) is None)


def phan_d():
    # Am o ten truoc la so hop le -> giu: dong bi bo (khong roi qua ten sau)
    rows = [{"lineCode": "A", "plan_qty": 100, "actualQty": -5, "actual_production_qty": 10},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("D1 actualQty am -> bo A nhu cu (%s)" % t, bool(t) and "B:" in t and "A:" not in t and "Bỏ qua 1 dòng" in t)
    # plan 0 o ten truoc -> bo line (ke hoach <= 0) nhu cu
    rows = [{"lineCode": "A", "planQty": 0, "plan_qty": 100, "actual_production_qty": 10},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("D2 planQty 0 -> bo A, ke hoach <= 0 (%s)" % t,
          bool(t) and "B:" in t and "A:" not in t and "kế hoạch ≤ 0" in t)
    # actual 0 o ten truoc -> 0 hop le, A 0%
    rows = [{"lineCode": "A", "plan_qty": 100, "actualQty": 0, "actual_production_qty": 50},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("D3 actualQty 0 -> A 0%% (%s)" % t, bool(t) and "A:" in t and "0,00%" in t)
    # plan am o ten truoc -> bo line
    rows = [{"lineCode": "A", "planQty": -100, "plan_qty": 100, "actual_production_qty": 10},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi(crt, CAU_KH, rows)
    check("D4 planQty am -> bo A (%s)" % t, bool(t) and "B:" in t and "A:" not in t)


def phan_e():
    t = tempfile.mkdtemp(prefix="b53b5_lay_so_")
    try:
        goc = open(GOC, encoding="utf-8").read()
        cu = ("    for c in cots:\n        f = _so(r.get(c))\n        if f is not None:\n            return f\n")
        moi = ("    for c in cots:\n        if c in r and r.get(c) is not None:\n            return _so(r.get(c))\n")
        check("E0 tim thay than _lay_so de dot bien", cu in goc)
        duong = os.path.join(t, "dot_bien.py")
        with open(duong, "w", encoding="utf-8") as f:
            f.write(goc.replace(cu, moi))
        db = nap(duong, "b53b5_lay_so_dot_bien")
        do = [ten for ten, ok in ca_a(db) if not ok]
        # Lop None van roi qua o ban cu -> chi cac lop khac None phai do
        check("E1 dot bien is not None -> A do (%d)" % len(do), len(do) >= 40)
        check("E2 lop None khong do o ban cu", not any(" None " in ten for ten in do))
    finally:
        shutil.rmtree(t, ignore_errors=True)


phan_a()
phan_b()
phan_c()
phan_d()
phan_e()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
