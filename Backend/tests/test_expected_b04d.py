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

    # 6) to hop YEU (prodOrderNo+lineCode+planDate) khong duoc gop nham:
    # hai dong that khac productionTime/serialQty (serialNo None) -> 2 id
    w1 = {"prodOrderNo": "PO1", "lineCode": "L1", "planDate": "2024-07-10",
          "serialNo": None, "productionTime": "08:00", "serialQty": 10,
          "actualQty": 10}
    w2 = {"prodOrderNo": "PO1", "lineCode": "L1", "planDate": "2024-07-10",
          "serialNo": None, "productionTime": "09:00", "serialQty": 5,
          "actualQty": 5}
    ca("to hop yeu khac productionTime -> id khac nhau",
       ex._row_id(w1) != ex._row_id(w2))
    lot = [dict(w1), dict(w2),
           {"prodOrderNo": "PO1", "lineCode": "L1", "planDate": "2024-07-10",
            "serialNo": None, "productionTime": "10:00", "serialQty": 7,
            "actualQty": 7}]
    ids = [ex._row_id(r) for r in lot]
    jss = [json.dumps(r, sort_keys=True, ensure_ascii=False, default=str) for r in lot]
    ca("so id khac nhau == so dong JSON khac nhau (to hop yeu khong gop)",
       len(set(ids)) == len(set(jss)) == 3)

    # 7) khong khoa: dong giong het o 2 lan ghi chong -> gop; khac nhau -> giu
    n1 = {"ghiChu": "dong tu do", "soLuong": 3}
    n1b = {"soLuong": 3, "ghiChu": "dong tu do"}
    ca("khong khoa giong het (khac thu tu key) -> cung id",
       ex._row_id(n1) == ex._row_id(n1b))
    n2 = {"ghiChu": "dong tu do", "soLuong": 4}
    ca("khong khoa khac nhau -> id khac nhau",
       ex._row_id(n1) != ex._row_id(n2))
    ex._INDEX["T5"] = [_rec("/api/gr/purchase/search", [["from", "2024-07-01"], ["to", "2024-07-31"]], [n1]),
                        _rec("/api/gr/purchase/search", [["from", "2024-07-01"], ["to", "2024-07-31"]], [n1b, n2])]
    try:
        got = ex.rows("T5", "/gr/purchase/search", {"from": "2024-07-01", "to": "2024-07-31"})
        ca("rows() gop dong giong het con 2 (ghi chong khong dem doi)", len(got) == 2)
    except Exception as e:
        ca("rows() gop dong giong het con 2 (exc %r)" % (e,), False)

    # 8) NA/N/A chi loai khi CA gia tri la NA
    ca("khoa 'NA-001' la that", ex._key_part_ok("NA-001"))
    ca("khoa 'LINE_NA' la that", ex._key_part_ok("LINE_NA"))
    ca("khoa 'LINE_' (duoi phan cach thua) la that", ex._key_part_ok("LINE_"))
    ca("ca gia tri 'NA' bi loai", not ex._key_part_ok("NA"))
    ca("ca gia tri 'N/A' bi loai", not ex._key_part_ok("N/A"))

    # 8b) PHAN-HOI-v3: to hop co truong rac ('N/A'/'NA'/''/None) -> khong dung
    na1 = {"lineCode": "L9", "serialNo": "N/A", "productionTime": "08:00",
           "serialQty": 10}
    na2 = {"lineCode": "L9", "serialNo": "N/A", "productionTime": "08:00",
           "serialQty": 99}
    ca("serialNo 'N/A' khac serialQty -> id khac nhau",
       ex._row_id(na1) != ex._row_id(na2))
    junk_vals = ["N/A", "na", " NA ", "NA", "", "   ", None, "null", "NULL",
                 "none", "-", "n/a"]
    junk_rows = [dict(na1, serialNo=v, serialQty=i) for i, v in enumerate(junk_vals)]
    jids = [ex._row_id(r) for r in junk_rows]
    jjss = [json.dumps(r, sort_keys=True, ensure_ascii=False, default=str)
            for r in junk_rows]
    ca("so id khac nhau == so dong JSON khac nhau khi serial la rac",
       len(set(jids)) == len(set(jjss)) == len(junk_vals))
    na_same1 = dict(na1)
    na_same2 = dict(na1)
    ca("hai dong giong het (serial rac) -> cung id",
       ex._row_id(na_same1) == ex._row_id(na_same2))

    # 9) dau vao rac khong crash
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

    print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", len(fails), n[0]))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
