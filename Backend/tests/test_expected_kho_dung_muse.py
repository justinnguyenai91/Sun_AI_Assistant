# -*- coding: utf-8 -*-
"""Test MUSE-C6 cho Backend/tests/eval/expected.py (fixture tong hop tu viet).

Chay: cd Backend && python3 tests/test_expected_kho_dung_muse.py
Chi dung thu vien chuan Python, khong doc file ngoai, khong mang/DB.
So lieu tu viet, khong so lieu san xuat that.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
import expected as ex


def _rec(path, params, content_rows):
    return {"path": path, "params": params,
            "body": json.dumps({"data": {"content": content_rows}}, ensure_ascii=False)}


def _stock(rows_list, fac="KHO"):
    ex._INDEX[fac] = [_rec("/api/stock-closing-report/search", [["month", "2024-07"]], rows_list)]
    return ex.stock_total(fac, "2024-07")["_total"]


def _loss(rows_list, fac="DUNG"):
    ex._INDEX[fac] = [_rec("/api/loss-time/machine/search-v2",
                           [["from", "2024-07-01"], ["to", "2024-07-31"]], rows_list)]
    return ex.loss_by_machine(fac, "2024-07-01", "2024-07-31")


def _insp(rows_list, fac="KIEM"):
    ex._INDEX[fac] = [_rec("/api/inspection/search",
                           [["from", "2024-07-01"], ["to", "2024-07-31"]], rows_list)]
    return ex.inspection_total(fac, "2024-07-01", "2024-07-31")["_total"]


def _eq(code, **kw):
    r = {"equipmentID": {"code": code}}
    r.update(kw)
    return r


def main():
    fails = []
    n = [0]

    def ca(ten, cond):
        n[0] += 1
        print(("DAT" if cond else "LOI") + " #%d %s" % (n[0], ten))
        if not cond:
            fails.append(ten)

    ok = lambda a, b: abs(a - b) < 1e-9
    t = _stock([{"material": {"code": "M1"}, "closingQty": 10, "monthEndQty": 99, "endQty": 98}])
    ca("stock doc closingQty (10, khong phai 99/98)", ok(t["qty"], 10.0) and ok(t["materials"], 1.0))
    ca("MUT stock uu tien closingQty truoc monthEndQty", ok(t["qty"], 10.0))
    t = _stock([{"material": {"code": "M1"}, "monthEndQty": 7},
                {"material": {"code": "M2"}, "endQty": 5}])
    ca("stock kieu cu dung monthEndQty/endQty (12)", ok(t["qty"], 12.0) and ok(t["materials"], 2.0))
    t = _stock([{"closingQty": 100}, {"material": {}, "closingQty": 50},
                {"material": {"code": ""}, "closingQty": 30},
                {"material": {"code": "M1"}, "closingQty": 4}])
    ca("stock bo dong khong ma vat tu (qty 4, materials 1)", ok(t["qty"], 4.0) and ok(t["materials"], 1.0))
    t = _stock([{"material": {"code": "M1"}, "closingQty": None},
                {"material": {"code": "M2"}, "closingQty": "12.5"},
                {"material": {"code": "M3"}, "closingQty": "abc"},
                {"material": {"code": "M4"}, "closingQty": True},
                {"material": {"code": "M5"}, "closingQty": [1]},
                {"material": {"code": "M6"}, "closingQty": "nan"}])
    ca("stock o so rac khong cong (qty 12.5)", ok(t["qty"], 12.5) and ok(t["materials"], 6.0))
    t = _stock([{"material": {"code": "M1"}, "closingQty": 3},
                {"material": {"code": "M1"}, "closingQty": 2, "currentQty": 100},
                {"material": {"code": "M2"}, "closingQty": 0, "currentQty": 0}])
    ca("stock gop theo ma vat tu (5)", ok(t["qty"], 5.0) and ok(t["materials"], 2.0))
    t = _stock([{"material": {"code": "M1"}, "closingQty": 0, "currentQty": 10},
                {"material": {"code": "M2"}, "closingQty": 0, "currentQty": 20}])
    ca("stock ky chua chot closing 0 het -> currentQty (30)", ok(t["qty"], 30.0))
    t = _stock([{"material": {"code": "M1"}, "closingQty": 0, "currentQty": 0},
                {"material": {"code": "M2"}, "closingQty": 0, "currentQty": 0}])
    ca("stock closing 0 va current 0 het -> qty 0", ok(t["qty"], 0.0))
    t = _stock([{"material": {"code": "M1"}, "closingQty": 5, "currentQty": 100},
                {"material": {"code": "M2"}, "closingQty": 0, "currentQty": 50}])
    ca("stock mot phan closing 0 -> giu so MES (5)", ok(t["qty"], 5.0))
    t = _stock([])
    ca("stock rong -> qty 0 materials 0", ok(t["qty"], 0.0) and ok(t["materials"], 0.0))
    o = _loss([_eq("E1", lossTime=3600), _eq("E1", lossTime=1800, serialNo="X"),
               _eq("E2", lossTime=600, serialNo="Y"), _eq("E3", lossMinutes=5, serialNo="Z")])
    ca("loss hop le E1 90 phut count 2", ok(o["E1"]["minutes"], 90.0) and ok(o["E1"]["count"], 2.0))
    ca("loss hop le E2 10 phut / E3 5 phut", ok(o["E2"]["minutes"], 10.0) and ok(o["E3"]["minutes"], 5.0))
    o = _loss([_eq("B", lossTime=0), _eq("B", lossTime=86400, serialNo="S2")])
    ca("loss bien 0 va 86400 hop le (1440p, count 2)", ok(o["B"]["minutes"], 1440.0) and ok(o["B"]["count"], 2.0))
    ca("MUT loss can 86400 (86400 ok, 86400.5 loai)",
       _loss([_eq("M", lossTime=86400)])["M"]["count"] == 1.0
       and "M" not in _loss([_eq("M", lossTime=86400.5)]))
    ca("MUT loss can 0 (0 ok, -0.001 loai)",
       _loss([_eq("M", lossTime=0)])["M"]["count"] == 1.0
       and "M" not in _loss([_eq("M", lossTime=-0.001)]))
    o = _loss([_eq("X", lossTime=-5), _eq("X", lossTime=90000, serialNo="S2"),
               _eq("X", lossTime="abc", serialNo="S3"), _eq("X", lossTime=True, serialNo="S4"),
               _eq("X", lossTime="nan", serialNo="S5"), _eq("X", lossTime="inf", serialNo="S6"),
               _eq("X", lossTime=float("nan"), serialNo="S7"), _eq("X", lossMinutes=-1, serialNo="S8"),
               _eq("X", lossMinutes=1500, serialNo="S9"), _eq("X", serialNo="S10"),
               _eq("X", lossTime=None, lossMinutes=None, serialNo="S11"),
               _eq("X", lossTime=60, serialNo="S12")])
    ca("loss doan hong khong cong phut lan count (1p, count 1)",
       ok(o.get("X", {}).get("minutes", -1), 1.0) and ok(o.get("X", {}).get("count", -1), 1.0))
    o = _loss([_eq("C", lossTime="120"), _eq("C", lossMinutes="7.5", serialNo="S2")])
    ca("loss chuoi so hop le (9.5p, count 2)", ok(o["C"]["minutes"], 9.5) and ok(o["C"]["count"], 2.0))
    o = _loss([_eq("D", lossTime=[1]), _eq("D", lossMinutes={"a": 1}, serialNo="S2")])
    ca("loss list/dict -> bo dong (D vang)", "D" not in o)
    o = _loss([])
    ca("loss rong -> {}", o == {})
    try:
        c1 = ok(ex._loss_minutes({"lossTime": 120}), 2.0)
        c2 = ok(ex._loss_minutes({"lossMinutes": 5}), 5.0)
        ex._loss_minutes({})
        ex._loss_minutes({"lossTime": None})
        ex._loss_minutes({"lossTime": "abc"})
        ex._loss_minutes({"lossMinutes": "xyz"})
        ca("_loss_minutes hop le giu nguyen, rac khong crash", c1 and c2)
    except Exception as e:
        ca("_loss_minutes rac khong crash (exc %r)" % (e,), False)
    t = _insp([{"pk": "P1", "approvalStatus": {"code": "SAVED"}, "qty": 10, "ngQty": 1},
               {"pk": "P2", "approvalStatus": {"code": "APPROVED"}, "qty": 20, "ngQty": 2},
               {"approvalStatus": {"version": 1}, "qty": 0},
               {"pk": "P3", "approvalStatus": {"version": 2}, "qty": 0},
               {"pk": None, "approvalStatus": {"code": "SAVED"}, "qty": 5},
               {"pk": "P4", "approvalStatus": None, "qty": 6},
               {"pk": "P5", "approvalStatus": "SAVED", "qty": 7},
               {"pk": "P6", "approvalStatus": {"code": ""}, "qty": 8},
               {"pk": "P7", "qty": 9}])
    ca("inspection chi dem dong co phieu (lots 2, qty 30, ng 3)",
       ok(t["lots"], 2.0) and ok(t["qty"], 30.0) and ok(t["ng"], 3.0))
    ca("inspection state null khong anh huong",
       ok(_insp([{"pk": "P1", "state": None, "approvalStatus": {"code": "SAVED"}, "qty": 3}])["lots"], 1.0))
    ca("inspection rong -> 0", _insp([]) == {"lots": 0.0, "qty": 0.0, "ng": 0.0})
    print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", len(fails), n[0]))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
