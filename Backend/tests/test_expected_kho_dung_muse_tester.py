# -*- coding: utf-8 -*-
"""Ca pha cua tester cho MUSE-C6 (eval/expected.py). Fixture tong hop, khong doc snapshot that, khong mang/DB.

Chay: cd Backend && python3 tests/test_expected_kho_dung_muse_tester.py
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
import expected as ex  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  " + name)


def _rec(path, params, rows):
    return {"path": path, "params": params, "body": json.dumps({"data": {"content": rows}}, ensure_ascii=False)}


def stock(rows, fac="T_KHO"):
    ex._INDEX[fac] = [_rec("/api/stock-closing-report/search", [["month", "2024-07"]], rows)]
    return ex.stock_total(fac, "2024-07")["_total"]


def loss(rows, fac="T_DUNG"):
    ex._INDEX[fac] = [_rec("/api/loss-time/machine/search-v2", [["from", "2024-07-01"], ["to", "2024-07-31"]], rows)]
    return ex.loss_by_machine(fac, "2024-07-01", "2024-07-31")


def insp(rows, fac="T_KIEM"):
    ex._INDEX[fac] = [_rec("/api/inspection/search", [["from", "2024-07-01"], ["to", "2024-07-31"]], rows)]
    return ex.inspection_total(fac, "2024-07-01", "2024-07-31")["_total"]


def m(code, **kw):
    r = {"material": {"code": code}}
    r.update(kw)
    return r


def e(code, **kw):
    r = {"equipmentID": {"code": code}}
    r.update(kw)
    return r


# ---- stock_total
t = stock([m("A", closingQty="12.5"), m("B", closingQty=" 7 ")])
check("S1 chuoi so strip 12.5 + 7", abs(t["qty"] - 19.5) < 1e-9)
t = stock([m("A", closingQty="nan"), m("B", closingQty="inf"), m("C", closingQty=float("-inf")), m("D", closingQty=3)])
check("S2 nan/inf/-inf bo, con 3: %r" % t, t["qty"] == 3.0 and math.isfinite(t["qty"]))
t = stock([m("A", closingQty=True), m("B", closingQty=[1]), m("C", closingQty={"x": 1}), m("D", closingQty="")])
check("S3 bool/list/dict/chuoi rong -> 0, khong vang: %r" % t, t["qty"] == 0.0 and t["materials"] == 4.0)
t = stock([{"closingQty": 5}, {"material": None, "closingQty": 5}, {"material": {"name": "x"}, "closingQty": 5}, {"material": "A", "closingQty": 5}])
check("S4 khong ma vat tu (thieu/None/dict thieu code/chuoi) -> bo ca qty lan dem: %r" % t, t["qty"] == 0.0 and t["materials"] == 0.0)
t = stock([m("A", closingQty=0, currentQty=4), m("B", closingQty=0, currentQty="6")])
check("S5 ky chua chot: toan 0 -> currentQty (10): %r" % t, t["qty"] == 10.0)
t = stock([m("A", closingQty=0, currentQty=4), m("B", closingQty=9, currentQty=6)])
check("S6 chi mot phan chua chot -> giu closingQty (9): %r" % t, t["qty"] == 9.0)
t = stock([m("A", closingQty=0, currentQty=0)])
check("S7 closing 0 current 0 -> 0", t["qty"] == 0.0 and t["materials"] == 1.0)
t = stock([m("A", closingQty=5, currentQty=0), m("A", closingQty=-5, currentQty=3)])
check("S8 cung vat tu closing +5/-5 tong 0 + current 3 -> coi chua chot (nhu Sun): %r" % t, t["qty"] == 3.0 and t["materials"] == 1.0)
t = stock([m("A", closingQty=None, currentQty=4)])
check("S9 closingQty None (khoa co mat) + current 4 -> 4 (khong rot duong cu monthEndQty): %r" % t, t["qty"] == 4.0)
t = stock([m("A", closingQty=None, monthEndQty=50, currentQty=0)])
check("S10 closingQty None, monthEndQty 50 khong duoc doc (khoa closingQty co mat): %r" % t, t["qty"] == 0.0)
t = stock([m("A", monthEndQty=None, endQty="8")])
check("S11 kieu cu monthEndQty None -> endQty chuoi '8': %r" % t, t["qty"] == 8.0)
t = stock([])
check("S12 rong", t == {"qty": 0.0, "materials": 0.0})
t = stock([m("A", closingQty=-3)])
check("S13 so am giu nguyen (bao dung so, khong giau)", t["qty"] == -3.0)
t = stock([m("A", closingQty=1e308), m("B", closingQty=1e308)])
check("S14 tran so khong sap: %r" % t, t["qty"] == t["qty"])

# ---- loss_by_machine
r = loss([e("E1", lossTime=86400), e("E1", lossTime=0), e("E1", lossTime=86400.5), e("E1", lossTime=-0.001)])
check("L1 bien 0/86400 hop le, 86400.5 va -0.001 bo (count 2): %r" % r, r.get("E1", {}).get("count") == 2.0 and abs(r["E1"]["minutes"] - 1440.0) < 1e-9)
r = loss([e("E1", lossTime="abc"), e("E1", lossTime="nan"), e("E1", lossTime="inf"), e("E1", lossTime=True), e("E1", lossTime=[60])])
check("L2 lossTime rac -> khong dong nao (khoa E1 khong sinh ra): %r" % r, r == {})
r = loss([e("E1", lossTime="", lossMinutes=5)])
check("L3 lossTime chuoi rong + lossMinutes 5 -> bo dong (lossTime khac None la nguon): %r" % r, r == {})
r = loss([e("E1", lossTime=None, lossMinutes=5), e("E1", lossMinutes=1440), e("E1", lossMinutes=1441), e("E1", lossMinutes=-1)])
check("L4 lossMinutes 5 va 1440 giu, 1441/-1 bo: %r" % r, r["E1"]["count"] == 2.0 and abs(r["E1"]["minutes"] - 1445.0) < 1e-9)
r = loss([e("E1"), e("E1", lossTime=None, lossMinutes=None)])
check("L5 ca hai vang -> bo: %r" % r, r == {})
r = loss([e("E1", lossTime=600), e("E1", lossTime=-5)])
check("L6 doan hong khong lam tang count: %r" % r, r["E1"]["count"] == 1.0 and abs(r["E1"]["minutes"] - 10.0) < 1e-9)
r = loss([e("E1", lossTime=" 120 ")])
check("L7 chuoi so co khoang trang = 2 phut: %r" % r, abs(r["E1"]["minutes"] - 2.0) < 1e-9)
r = loss([{"lossTime": 60}, {"equipmentID": None, "lossTime": 60}, {"equipmentID": {"name": "x"}, "lossTime": 60}])
check("L8 may khong ma -> bo: %r" % r, r == {})
r = loss([e("E1", lossTime=float("inf")), e("E1", lossTime=float("nan"))])
check("L9 inf/nan that bo: %r" % r, r == {})
r = loss([e("E1", lossTime=0.0, lossMinutes=77)])
check("L10 lossTime 0 (khong phai None) -> dung lossTime, 0 phut, khong sang lossMinutes: %r" % r,
      r["E1"]["count"] == 1.0 and r["E1"]["minutes"] == 0.0)
r = loss([])
check("L11 rong", r == {})

# ---- inspection_total
P = {"id": 1, "factoryCode": "F"}
t = insp([{"pk": P, "approvalStatus": {"code": "D018001"}, "qty": 10, "ngQty": 1},
          {"pk": None, "approvalStatus": {"version": 0}, "qty": 0}])
check("I1 chi dem dong co phieu (1): %r" % t, t["lots"] == 1.0 and t["qty"] == 10.0 and t["ng"] == 1.0)
for nm, ap in (("None", None), ("chuoi", "SAVED"), ("list", ["SAVED"]), ("code rong", {"code": ""}), ("code khoang trang", {"code": "  "}), ("code None", {"code": None}), ("thieu code", {"version": 1})):
    t = insp([{"pk": P, "approvalStatus": ap, "qty": 5}])
    check("I2 approvalStatus %s -> khong dem: %r" % (nm, t), t["lots"] == 0.0)
t = insp([{"approvalStatus": {"code": "SAVED"}, "qty": 5}])
check("I3 thieu khoa pk -> khong dem", t["lots"] == 0.0)
for nm, pk in (("None", None), ("chuoi rong", ""), ("True", True), ("dict thieu id", {"factoryCode": "F"}), ("dict id None", {"id": None}), ("dict id rong", {"id": ""})):
    t = insp([{"pk": pk, "approvalStatus": {"code": "SAVED"}, "qty": 5}])
    check("I4 pk %s -> khong dem: %r" % (nm, t), t["lots"] == 0.0)
t = insp([{"pk": 0, "approvalStatus": {"code": "SAVED"}, "qty": 5}])
check("I5 pk la so 0 (khong phai None) van dem (pk co mat): %r" % t, t["lots"] == 1.0)
t = insp([{"pk": P, "approvalStatus": {"code": "SAVED"}, "state": None, "qty": "abc", "ngQty": None}])
check("I6 qty rac khong sap, van dem lo: %r" % t, t["lots"] == 1.0 and t["qty"] == 0.0)
t = insp([])
check("I7 rong -> 0", t == {"lots": 0.0, "qty": 0.0, "ng": 0.0})

print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
