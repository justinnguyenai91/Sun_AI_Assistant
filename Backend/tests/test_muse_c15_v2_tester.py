# -*- coding: utf-8 -*-
"""MUSE-C15 v2 tester S1T: ca them theo lop (thuan, offline)."""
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


def ly(r):
    return [h.get("ly_do") for h in r.get("hoi_lai") or []]


def R(c, i, s="RUNNING"):
    return {"line_code": c, "line_id": i, "line_state": s}


# token lap / hoa thuong / dau cau / khong dau
for t in ["LINE ZZ99", "ZZ99 ZZ99 line zz99", "line ZZ99.", "LINE：ZZ99 CA01", "DAY CHUYEN ZZ99 CA01",
          "line ZZ99 line ZZ99 CA01", "airline ZZ99 CA01 va line ZZ99"]:
    check("lap:" + t, "khong_thay" in ly(nl.tim_cac_line(t, "FAC01", CM)), t)
for t in ["AZZ99 va CA01", "ZZ99X va CA01", "model ZZ99 va CA01"]:
    check("khong-sub:" + t, "khong_thay" not in ly(nl.tim_cac_line(t, "FAC01", CM)), t)
# LOI: xuong dong / tab giua 'line' va ma bi _sach nuot -> dinh 'lineZZ99'
for t in ["line\nZZ99 CA01", "line\tZZ99 CA01", "line ZZ99\nCA01", "line ZZ99\r\nva CA01"]:
    check("xuong-dong:" + repr(t), "khong_thay" in ly(nl.tim_cac_line(t, "FAC01", CM)), nl.tim_cac_line(t, "FAC01", CM))
# LOI: hieu nang van ban dai khong co khoang trang / dau gach (regex _quet_gach bac hai)
for t in ["x" * 30000 + " CA01", "A1" * 15000 + " line ZZ99"]:
    t0 = time.perf_counter()
    nl.tim_cac_line(t, "FAC01", CM)
    d = time.perf_counter() - t0
    check("perf-dai:%d" % len(t), d < 1.0, d)
# rong / None
for bad in (None, "", 0, [], {}):
    check("tim-bad", nl.tim_cac_line(bad, "FAC01", CM) == {"lines": [], "hoi_lai": []}, bad)
check("tim-cm-rong", nl.tim_cac_line("line CA01", "FAC01", {}) == {"lines": [], "hoi_lai": []})
# anh_xa_pk: nha may / id kieu
for f, exp in [("fac01", "FAC01-3"), (" FAC01 ", "FAC01-3"), ("djvn1", "DJVN1-3")]:
    check("nm:" + f, nl.anh_xa_pk(["CA01"], f, [R("CA01", 3)])["pk"] == {"CA01": exp}, f)
for f in ("ZZZ", "", None, 5, "FAC02", "fac-01"):
    r = nl.anh_xa_pk(["CA01"], f, [R("CA01", 3)])
    check("nm-la:%r" % (f,), r["pk"] == {} and ly(r) == ["khong_co_pk"], r)
check("id-str", nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", "101")])["pk"] == {"CA01": "FAC01-101"})
check("id-str-int-trung", nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", "101"), R("CA01", 101)])["pk"] == {"CA01": "FAC01-101"})
for bad in (True, -1, 0, 3.0, "abc", None, ""):
    r = nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", bad)])
    check("id-xau:%r" % (bad,), r["pk"] == {} and ly(r) == ["khong_co_pk"], r)
r = nl.anh_xa_pk(["CA01"], "FAC01", [R("CA01", 1), R("CA01", 2)])
check("nhieu-pk", ly(r) == ["nhieu_pk"] and r["hoi_lai"][0]["ids"] == [1, 2], r)
check("xoa-het", ly(nl.anh_xa_pk(["CA01"], "FAC01", [R("ca01", 1, "deleted")])) == ["khong_co_pk"])
for bad in (None, [], {}, "x", 5):
    check("lines-bad", nl.anh_xa_pk(bad, "FAC01", [R("CA01", 1)]) == {"pk": {}, "hoi_lai": []}, bad)
# bang_tung_line: id trung
r = nl.bang_tung_line([{"lineId": 101}, {"lineId": 102}, {"lineCode": "zz"}, {"lineId": 0}], ["CA01", "RA01"],
                      {"CA01": "FAC01-101", "RA01": "FAC01-101"})
check("trung-id", all(not t["dong"] for t in r["theo_line"]) and r["khong_ma"] == 3 and r["ngoai"] == 1, r)
r = nl.bang_tung_line([{"lineId": 101}], ["CA01", "RA01"], {"CA01": "FAC01-101", "RA01": "FAC01-0101"})
check("trung-id-so-0", all(not t["dong"] for t in r["theo_line"]) and r["khong_ma"] == 1, r)
r = nl.bang_tung_line([{"lineId": "101"}, {"line": {"id": 101}}, {"lineCode": "ca01"}], ["CA01", "RA01"], {"CA01": "FAC01-101"})
check("id-str-bang", len(r["theo_line"][0]["dong"]) == 3 and r["khong_dong"] == ["RA01"], r)
check("bang-bad", nl.bang_tung_line(None, None, None) == {"theo_line": [], "khong_dong": [], "ngoai": 0, "khong_ma": 0})
t0 = time.perf_counter()
nl.bang_tung_line([{"lineId": i % 200 + 1} for i in range(100000)], ["L%d" % i for i in range(200)],
                  {"L%d" % i: "FAC01-%d" % (i + 1) for i in range(200)})
check("perf-200", time.perf_counter() - t0 < 1.0)
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(0 if fails == 0 else 1)
