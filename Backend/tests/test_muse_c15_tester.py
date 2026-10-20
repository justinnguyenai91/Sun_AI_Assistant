# -*- coding: utf-8 -*-
"""MUSE-C15 tester S1T: ca them theo lop cho nhieu_line (thuan, offline)."""
import os
import sys
import time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.planner import thuc_the as tt
from app.planner import nhieu_line as nl

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


CM = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "RA01"), ("line", "BA01")])
CMK = {"DJVN1": tt.tao_chi_muc_ma([("line", "FC01")])}


def ly(r):
    return [h.get("ly_do") for h in r.get("hoi_lai") or []]


def R(c, i, s="RUNNING"):
    return {"line_code": c, "line_id": i, "line_state": s}


# --- tim: ngon ngu / dau cau / lop khong_thay ---
for t, exp in [("line CA01 va RA01", ["CA01", "RA01"]), ("CA01、RA01", ["CA01", "RA01"]),
               ("CA01/RA01", ["CA01", "RA01"]), ("CA-01 va RA-01", ["CA01", "RA01"]),
               ("ＣＡ01 va RA01", ["CA01", "RA01"]), ("CA01 - RA01", ["CA01", "RA01"]),
               ("CA01와 RA01 vs BA01", ["CA01", "RA01", "BA01"]), ("ra01 CA01", ["RA01", "CA01"])]:
    check("tim:" + t, nl.tim_cac_line(t, "FAC01", CM)["lines"] == exp, nl.tim_cac_line(t, "FAC01", CM))
for t in ["line ZZ99", "Line: ZZ99", "day chuyen ZZ99", "dây chuyền ZZ99", "라인 ZZ99", "LINE zz99.", "line  ZZ99"]:
    r = nl.tim_cac_line(t + " va CA01", "FAC01", CM)
    check("kt:" + t, ly(r) == ["khong_thay"] and r["lines"] == ["CA01"], r)
for t in ["ZZ99 va CA01", "model ZZ99 va CA01", "may ZZ99", "CA01 ZZ99 RA01"]:
    check("kt-bo:" + t, "khong_thay" not in ly(nl.tim_cac_line(t, "FAC01", CM)), t)
# LOP: token lap lai, lan dau KHONG sau 'line', lan sau CO sau 'line'
for t in ["model ZZ99 va line ZZ99", "ZZ99 line ZZ99", "AZZ99 roi line ZZ99 va CA01"]:
    r = nl.tim_cac_line(t, "FAC01", CM)
    check("kt-lap:" + t, "khong_thay" in ly(r), r)
r = nl.tim_cac_line("CA01_RA01 va BA01", "FAC01", CM)
check("gach_", ly(r) == ["ghep_gach"] and r["lines"] == ["BA01"], r)
r = nl.tim_cac_line("CA01-RA01-BA01", "FAC01", CM)
check("gach3", ly(r) == ["ghep_gach"] and r["lines"] == [], r)
r = nl.tim_cac_line("CA01-ZZ99", "FAC01", CM)
check("gach-lan", "ghep_gach" not in ly(r), r)
r = nl.tim_cac_line("CA01 va FC01", "FAC01", CM, CMK)
check("nmk", ly(r) == ["nha_may_khac"] and r["lines"] == ["CA01"] and r["hoi_lai"][0]["ma_go"] == "FC01"
      and r["hoi_lai"][0]["lua_chon"][0].get("nha_may"), r)
r = nl.tim_cac_line("CA01 va FC01", "FAC01", CM, None)
check("nmk-khong-truyen", "nha_may_khac" not in ly(r), r)
cm2 = tt.tao_chi_muc_ma([("line", "CA01"), ("model", "CA01"), ("line", "RA01")])
r = nl.tim_cac_line("CA01 va RA01", "FAC01", cm2)
check("mo_ho", "mo_ho" in ly(r) and r["lines"] == ["RA01"], r)
cm3 = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "CA-01")])
r = nl.tim_cac_line("CA01 va RA01", "FAC01", cm3)
check("khong-nem", isinstance(r, dict) and "lines" in r, r)
# kieu la
for x in [None, "", 123, b"CA01", [], {}, 1.5, True, ["CA01 va RA01"]]:
    for args in [(x, "FAC01", CM), ("CA01 va RA01", x, CM), ("CA01 va RA01", "FAC01", x), ("CA01 va RA01", "FAC01", CM, x)]:
        try:
            r = nl.tim_cac_line(*args)
            check("kieu-la-tim", isinstance(r, dict) and set(r) == {"lines", "hoi_lai"}, r)
        except Exception as e:
            check("kieu-la-tim-nem", False, repr(e))
    for fn, args in [(nl.anh_xa_pk, (x, x, x)), (nl.anh_xa_pk, (["CA01"], x, x)), (nl.bang_tung_line, (x, x, x)),
                     (nl.ghi_chu_khong_dong, (x, x))]:
        try:
            fn(*args)
            check("kieu-la", True)
        except Exception as e:
            check("kieu-la-nem:" + fn.__name__, False, repr(e))
check("chi_muc-rong", nl.tim_cac_line("CA01 va RA01", "FAC01", {}) == {"lines": [], "hoi_lai": []})
# ReDoS
for tx, n in [("CA01 va ", 12500), ("line ", 20000), ("CA01-", 20000), ("CA01_RA01 ", 10000), ("line ZZ99 ", 10000), ("a-", 50000)]:
    s = time.time()
    nl.tim_cac_line(tx * n, "FAC01", CM)
    check("redos:" + tx, time.time() - s < 0.5, time.time() - s)

# --- PK ---
r = nl.anh_xa_pk(["CA01", "RA01", "BA01"], "TMS", [R("CA01", 101), R("CA01", 101), R("RA01", 5, "DELETED"), R("RA01", 6),
                                                   R("BA01", 7, "HIDDEN"), R("BA01", 8, " deleted ")])
check("pk-mix", r["pk"] == {"CA01": "FAC01-101", "RA01": "FAC01-6", "BA01": "FAC01-7"} and not r["hoi_lai"], r)
r = nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", 7), R("CA01", 9)])
check("pk-2id", r["hoi_lai"] == [{"ma": "CA01", "ly_do": "nhieu_pk", "ids": [7, 9]}] and not r["pk"], r)
r = nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", 1, "DELETED"), R("CA01", 2, "DELETED")])
check("pk-chi-del", r["hoi_lai"][0]["ly_do"] == "khong_co_pk", r)
r = nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", i) for i in range(1, 20)])
check("pk-cat10", r["hoi_lai"][0]["ids"] == list(range(1, 11)), r)
for bad in [True, False, 1.5, "12a", None, 0, -3, "0", "-3", "１０２", [], {}, "1e3", "", " "]:
    r = nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", bad)])
    check("pk-bad:%r" % (bad,), r["pk"] == {} and r["hoi_lai"][0]["ly_do"] == "khong_co_pk", r)
check("pk-str", nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", "101")])["pk"] == {"CA01": "FAC01-101"})
check("pk-DJVN", nl.anh_xa_pk(["CA01"], "DJVN", [R("CA01", 3)])["pk"] == {"CA01": "DJVN1-3"})
check("pk-tms-lower", nl.anh_xa_pk(["CA01"], " tms ", [R("CA01", 3)])["pk"] == {"CA01": "FAC01-3"})
for f in [None, "", "  ", 5, b"FAC01"]:
    r = nl.anh_xa_pk(["CA01"], f, [R("CA01", 3)])
    check("pk-fac:%r" % (f,), r["pk"] == {} and r["hoi_lai"][0]["ly_do"] == "khong_co_pk", r)
# LOP: nha may la -> khong duoc dung lam tien to PK (khong doan)
r = nl.anh_xa_pk(["CA01"], "ZZZ", [R("CA01", 3)])
check("pk-fac-la", r["pk"] == {}, r)
check("pk-ca-01", nl.anh_xa_pk(["ca-01"], "FAC01", [R("CA01", 3)])["pk"] == {"ca-01": "FAC01-3"})
check("pk-dong-la", nl.anh_xa_pk(["CA01"], "FAC01", [None, 5, "x", [], {}, {"line_code": "CA01"}, {"line_id": 3}, R(5, 3), R("CA01", 4)])["pk"] == {"CA01": "FAC01-4"})
check("pk-trung-khoa", len(nl.anh_xa_pk(["CA01", "ca-01", "CA 01"], "FAC01", [R("CA01", 3)])["pk"]) == 1)
check("pk-state-none", nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 3, "line_state": None}])["pk"] == {"CA01": "FAC01-3"})
check("pk-khong-doan-theo-ten", nl.anh_xa_pk(["CA01"], "FAC01", [R("CA02", 3)])["hoi_lai"][0]["ly_do"] == "khong_co_pk")

# --- bang ---
PK = {"CA01": "FAC01-101", "RA01": "FAC01-102", "BA01": "FAC01-103"}
a = {"lineCode": "CA01"}
b = {"line": {"code": "ra01"}}
r = nl.bang_tung_line([a, b, {"lineId": 101}, {"lineId": "102"}, {"line": {"id": 101}}, {"line": {"pk": {"id": 102}}},
                       {"lineCode": "ZZ"}, {"lineCode": " "}, None, [], 5, {"x": 1}], ["CA01", "RA01", "BA01"], PK)
check("bang-mix", [len(t["dong"]) for t in r["theo_line"]] == [3, 3, 0] and r["khong_dong"] == ["BA01"]
      and r["ngoai"] == 1 and r["khong_ma"] == 5, r)
check("bang-is", r["theo_line"][0]["dong"][0] is a and r["theo_line"][1]["dong"][0] is b)
check("bang-khong-cong", all(set(t) == {"line", "dong"} for t in r["theo_line"]) and set(r) == {"theo_line", "khong_dong", "ngoai", "khong_ma"})
check("bang-pk-none", nl.bang_tung_line([{"lineId": 101}], ["CA01"], None)["khong_ma"] == 1)
check("bang-ma-uu-tien", nl.bang_tung_line([{"lineCode": "CA01", "lineId": 102}], ["CA01", "RA01"], PK)["theo_line"][0]["dong"] != [])
check("bang-thu-tu", [t["line"] for t in nl.bang_tung_line([], ["RA01", "CA01", "ra01"])["theo_line"]] == ["RA01", "CA01"])
check("bang-lines-str", nl.bang_tung_line([a], "CA01")["theo_line"] == [])
# LOP: hai line cung id trong pk -> mo ho, khong gan lang cho line dau
r = nl.bang_tung_line([{"lineId": 101}], ["CA01", "RA01"], {"CA01": "FAC01-101", "RA01": "FAC01-101"})
check("bang-id-trung", r["theo_line"][0]["dong"] == [] and r["theo_line"][1]["dong"] == [], r)
# hieu nang: 100k dong x 5 line, duong id
rows = [{"lineId": i % 5} for i in range(100000)]
ls = ["L%d" % i for i in range(5)]
pk = {"L%d" % i: "FAC01-%d" % i for i in range(5)}
s = time.time()
r = nl.bang_tung_line(rows, ls, pk)
check("bang-perf-id", time.time() - s < 1.0, time.time() - s)
s = time.time()
nl.bang_tung_line([{"lineCode": "CA01"}] * 100000, ["CA01", "RA01"])
check("bang-perf-ma", time.time() - s < 1.0, time.time() - s)

# --- ghi chu ---
check("gc-vi", nl.ghi_chu_khong_dong(["RA01"], "vi") == "Line RA01: không có dòng dữ liệu nào trong kết quả (không có số).")
check("gc-en", nl.ghi_chu_khong_dong(["RA01"], "EN-us") == "Line RA01: no rows in the result (no figures).")
check("gc-ko", nl.ghi_chu_khong_dong(["RA01"], "ko-KR").startswith("라인 RA01"))
check("gc-rong", nl.ghi_chu_khong_dong([], "en") == "" and nl.ghi_chu_khong_dong([None, ""], "en") == "" and nl.ghi_chu_khong_dong("RA01", "en") == "")
g = nl.ghi_chu_khong_dong(["RA\x0001‮", "x" * 100], "en")
check("gc-sach", "\x00" not in g and "‮" not in g and "x" * 41 not in g and "RA01" in g, g)
check("gc-khong-so", not any(ch.isdigit() for ch in nl.ghi_chu_khong_dong(["RA"], "en")))

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
