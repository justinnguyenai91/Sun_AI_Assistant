# -*- coding: utf-8 -*-
"""Test B04d cho Backend/tests/eval/expected.py (fixture tong hop tu viet).

Chay: cd Backend && python3 tests/test_expected_b04d.py
Chi dung thu vien chuan Python, khong doc file ngoai, khong mang/DB.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
import expected as ex


def _rec(path, params, content_rows):
    return {"path": path, "params": params,
            "body": json.dumps({"data": {"content": content_rows}}, ensure_ascii=False)}


def main():
    fails = []
    n = [0]

    def ca(ten, cond):
        n[0] += 1
        print(("DAT" if cond else "LOI") + " #%d %s" % (n[0], ten))
        if not cond:
            fails.append(ten)

    # 1) dong loi khac nhau, truong ngoai null -> khong gop
    r1 = {"pk": None, "factoryPk": None,
          "processDefect": {"factoryPk": "FAC01-1", "defectDate": "2024-07-01",
                            "defectQty": 2,
                            "workStation": {"code": "WS-A", "process": {"code": "P1", "line": {"code": "L1"}}},
                            "defectSymptomDetail": {"code": "S1"}}}
    r2 = {"pk": None, "factoryPk": None,
          "processDefect": {"factoryPk": "FAC01-2", "defectDate": "2024-07-02",
                            "defectQty": 3,
                            "workStation": {"code": "WS-B", "process": {"code": "P2", "line": {"code": "L2"}}},
                            "defectSymptomDetail": {"code": "S2"}}}
    ca("loi khac nhau khoa ngoai null -> id khac nhau", ex._row_id(r1) != ex._row_id(r2))
    ex._INDEX["T1"] = [_rec("/api/process-defect/search-v2", [["from", "2024-07-01"], ["to", "2024-07-31"]], [r1, r2])]
    try:
        got = ex.rows("T1", "/process-defect/search-v2", {"from": "2024-07-01", "to": "2024-07-31"})
        ca("rows() giu 2 dong loi khac nhau", len(got) == 2)
    except Exception as e:
        ca("rows() giu 2 dong loi khac nhau (exc %r)" % (e,), False)

    # 2) hai dong that su trung khoa -> gop
    a = {"factoryPk": "FAC01-123", "planQty": 5}
    b = {"factoryPk": "FAC01-123", "planQty": 5}
    ca("trung khoa that -> cung id", ex._row_id(a) == ex._row_id(b))
    ex._INDEX["T2"] = [_rec("/api/gr/purchase/search", [["from", "2024-07-01"], ["to", "2024-07-31"]], [a, b])]
    try:
        got = ex.rows("T2", "/gr/purchase/search", {"from": "2024-07-01", "to": "2024-07-31"})
        ca("rows() gop 2 dong trung khoa con 1", len(got) == 1)
    except Exception as e:
        ca("rows() gop 2 dong trung khoa con 1 (exc %r)" % (e,), False)

    # 3) ton kho FAC01-null nhieu dong -> khong gop thanh 1
    s1 = {"factoryPk": "FAC01-null", "material": {"code": "M1"}, "monthEndQty": 10}
    s2 = {"factoryPk": "FAC01-null", "material": {"code": "M2"}, "monthEndQty": 20}
    s3 = {"factoryPk": "FAC01-null", "material": {"code": "M3"}, "monthEndQty": 30}
    ca("khoa FAC01-null bi loai", not ex._key_part_ok("FAC01-null"))
    ca("ton kho FAC01-null -> id doi mot khac nhau",
       len({ex._row_id(s1), ex._row_id(s2), ex._row_id(s3)}) == 3)
    ex._INDEX["T3"] = [_rec("/api/stock-closing-report/search", [["month", "2024-07"]], [s1, s2, s3])]
    try:
        got = ex.rows("T3", "/stock-closing-report/search", {"month": "2024-07"})
        ca("rows() giu 3 dong ton kho FAC01-null", len(got) == 3)
    except Exception as e:
        ca("rows() giu 3 dong ton kho FAC01-null (exc %r)" % (e,), False)

    # 4) don vi lossTime (giay) / lossMinutes (phut)
    ca("lossTime 120 giay -> 2 phut", abs(ex._loss_minutes({"lossTime": 120}) - 2.0) < 1e-9)
    ca("lossTime dang chuoi '120' -> 2 phut", abs(ex._loss_minutes({"lossTime": "120"}) - 2.0) < 1e-9)
    ca("lossMinutes 5 giu nguyen 5 phut", abs(ex._loss_minutes({"lossMinutes": 5}) - 5.0) < 1e-9)
    ca("uu tien lossTime (giay) khi co ca hai",
       abs(ex._loss_minutes({"lossTime": 60, "lossMinutes": 99}) - 1.0) < 1e-9)
    ex._INDEX["T4"] = [_rec("/api/loss-time/machine/search-v2",
                            [["from", "2024-07-01"], ["to", "2024-07-31"]],
                            [{"equipmentID": {"code": "MC1", "name": "May 1"}, "lossTime": 120},
                             {"equipmentID": {"code": "MC1", "name": "May 1"}, "lossTime": 120,
                              "serialNo": "DIFF-1"}])]
    try:
        out = ex.loss_by_machine("T4", "2024-07-01", "2024-07-31")
        ca("loss_by_machine 120s+120s = 4 phut",
           abs(out.get("MC1", {}).get("minutes", -1) - 4.0) < 1e-9)
    except Exception as e:
        ca("loss_by_machine 120s+120s = 4 phut (exc %r)" % (e,), False)

    # 5) dau vao rac khong crash
    try:
        ex._row_id(None)
        ex._row_id({})
        ex._row_id({"pk": None, "factoryPk": "null", "id": ""})
        ex._row_id({"factoryPk": "FAC01-", "pk": None})
        ex._loss_minutes({})
        ex._loss_minutes({"lossTime": None})
        ex._loss_minutes({"lossTime": "abc"})
        ex._loss_minutes({"lossMinutes": "xyz"})
        ex._f(None)
        ex._f("12.5")
        ex._f("rac")
        ex._key_part_ok("")
        ex.rows("KHONG-CO-FACTORY", "/gr/purchase/search", {"from": "2024-07-01", "to": "2024-07-31"})
        ex._content({"body": "khong-phai-json"})
        ex._content({"body": json.dumps({"data": []})})
        ca("dau vao rac khong crash", True)
    except Exception as e:
        ca("dau vao rac khong crash (exc %r)" % (e,), False)

    print("DAT \u2014 %d loi / %d ca" % (len(fails), n[0]))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
