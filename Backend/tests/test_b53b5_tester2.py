# -*- coding: utf-8 -*-
"""B53b5 — kiem thu doc lap (tester2, vong 2). Chi ham thuan chi_ra_top, khong Groq/MES/DB.

LOI MOI TIM DUOC (chua co trong tester1 / coder vong 2):
  `_so(v)` trong chi_ra_top.py chi nhan int/float/str la "so"; moi kieu khac (ke ca `decimal.Decimal`)
  roi vao nhanh `else: return None` -> coi la "khong doc duoc" du gia tri la mot so HOP LE.
  Day la MAU SO CHUNG cua ca he thong (asyncpg/psycopg2 tra NUMERIC/DECIMAL thanh `Decimal`), va chinh
  codebase nay da co quy uoc nguoc lai o hai noi khac:
    - app/planner/planner.py:347 (order_by): "Decimal, "1,200", "95.5" deu la so" -> ep qua
      `float(str(v).replace(",", ""))` khi khong phai int/float, nen Decimal duoc doc dung.
    - app/adapters/dw_reader.py:397: comment "numeric -> float o day de lop tren khong cham Decimal" —
      tu nhan rang cac lop TREN (vd chi_ra_top) KHONG xu ly duoc Decimal, nen adapter phai tu ep truoc.
  chi_ra_top._so() la lop "tren" do nhung lai duoc B53b5 (vong 2) viet lai (_lay_so) ma khong theo quy
  uoc nay: cot moi (plan_qty/actual_production_qty) neu toi tu mot nguon CHUA ep Decimal->float (vd mot
  adapter khac dw_reader, hoac dong bo giua ky) se bi _so() loai oan nhu "rac" — dong bi bo qua HOAN TOAN
  (khong phai do cot cu hong, ma do CHINH cot moi la Decimal), chon sai line dung dau.

T1: ca hai ten MOI (khong co ten cu) la Decimal tren CA HAI dong -> van phai tinh dung (hien tai: ca hai
    dong bi bo, tra None / sai).
T2: chi mot dong (A) co actual_production_qty la Decimal, dong B la float thuong -> A van phai duoc tinh,
    khong duoc bo qua rieng dong A.
T3: san luong (khong can ke hoach) voi Decimal o ten moi -> van phai chon dung line thap nhat.
T4: _tra_loi_giam (bang line x thang) voi Decimal o actual_production_qty mot thang -> van tinh dung muc
    giam.
T5 (doi chung logic, KHONG phai bug): Decimal hop le qua `_so` phai cho ra dung gia tri so (kiem truc
    tiep ham _so, khong qua tra_loi) -> xac nhan can sua dung tai _so, khong phai o cho khac.

Chay: python tests/test_b53b5_tester2.py (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import copy
import io
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import chi_ra_top as crt  # noqa: E402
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

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def hoi(cau, rows, ky=None):
    chi_so, chieu, nv = _KHUNG_CAU[cau]
    return crt.tra_loi(_spec(crt, cau, chi_so, chieu, nv), copy.deepcopy(rows), "vi", ky=ky)


CAU_KH = "line nào đạt kế hoạch thấp nhất?"
CAU_SL = "line nào có sản lượng thấp nhất?"
CAU_GIAM = "line nào giảm nhiều nhất?"

# Question -> (chi_so, chieu, nguyen_van): the ranking frame the LLM fills (E574).
_KHUNG_CAU = {
    CAU_KH: (["plan_attainment_percent"], "tang", "thấp nhất"),
    CAU_SL: (["actual_production_qty"], "tang", "thấp nhất"),
    CAU_GIAM: (["variance_qty"], "giam", "nhiều nhất"),
}


def t1():
    # A: 50/100 = 50% (Decimal ca hai phia), B: 90/100 = 90% (float thuong) -> dap an DUNG la A
    rows = [{"lineCode": "A", "plan_qty": Decimal("100"), "actual_production_qty": Decimal("50")},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
    t = hoi(CAU_KH, rows)
    check("T1 Decimal ca hai dong (ten moi, khong ten cu) -> PHAI la A 50%% nhung code tra (%s)" % t,
          bool(t) and "A:" in t and "50,00%" in t and "B:" not in t)


def t2():
    # Chi A co actual_production_qty la Decimal; B la float thuong -> A 50% < B 90%
    rows = [{"lineCode": "A", "plan_qty": 100, "actual_production_qty": Decimal("50")},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
    t = hoi(CAU_KH, rows)
    check("T2 chi A la Decimal (B la float) -> PHAI la A nhung code tra (%s)" % t,
          bool(t) and "A:" in t and "50,00%" in t and "B:" not in t)


def t3():
    # San luong: A 50 (Decimal) < B 90 -> dap an A
    rows = [{"lineCode": "A", "actual_production_qty": Decimal("50")},
            {"lineCode": "B", "actual_production_qty": 90}]
    t = hoi(CAU_SL, rows)
    check("T3 san luong Decimal -> PHAI la A nhung code tra (%s)" % t,
          bool(t) and "A:" in t and "B:" not in t)


def t4():
    # Giam theo thang: A thang 7 (Decimal 100) -> thang 8 (10) giam 90, B 100 -> 80 giam 20 -> dap an A
    rows = [{"month": "2026-07", "lineCode": "A", "actual_production_qty": Decimal("100")},
            {"month": "2026-08", "lineCode": "A", "actual_production_qty": 10},
            {"month": "2026-07", "lineCode": "B", "actual_production_qty": 100},
            {"month": "2026-08", "lineCode": "B", "actual_production_qty": 80}]
    t = hoi(CAU_GIAM, rows)
    check("T4 giam voi Decimal thang 7 -> PHAI la A, giam 90 nhung code tra (%s)" % t,
          bool(t) and "A" in t and "90" in t)


def t5():
    # Doi chung: _so() tra dung gia tri Decimal hop le (khong phai None)
    check("T5 _so(Decimal('50')) PHAI la 50.0 nhung tra (%s)" % repr(crt._so(Decimal("50"))),
          crt._so(Decimal("50")) == 50.0)
    check("T5b _so(Decimal('-5')) PHAI la -5.0 nhung tra (%s)" % repr(crt._so(Decimal("-5"))),
          crt._so(Decimal("-5")) == -5.0)


t1()
t2()
t3()
t4()
t5()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
