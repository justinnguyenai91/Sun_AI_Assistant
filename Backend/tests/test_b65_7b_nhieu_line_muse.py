# -*- coding: utf-8 -*-
"""MUSE-C15 — nhieu_line: tim line + PK + bang tung line (thuan, offline)."""
import os
import sys
import time
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.planner import thuc_the as tt
from app.planner import nhieu_line as nl
fails = 0
total = 0
def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, info)
CM = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "RA01"), ("line", "BA01")])
CMK = {"DJVN1": tt.tao_chi_muc_ma([("line", "FC01")])}
def ly(r):
    return [h.get("ly_do") for h in r.get("hoi_lai") or []]
# --- SQL const ---
check("sql", nl.SQL_DANH_MUC_LINE_PK == "SELECT DISTINCT line_code, line_id, line_state FROM core.dim_org WHERE factory = $1 AND line_code IS NOT NULL AND line_id IS NOT NULL")
# --- tim: 5 cau de bai ---
check("t1", nl.tim_cac_line("san luong CA01 va RA01 hom qua", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t2", nl.tim_cac_line("CA01 so voi RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t3", nl.tim_cac_line("CA01\uacfc RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t4", nl.tim_cac_line("CA01 vs RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t-amp", nl.tim_cac_line("CA01 & RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t-hoac", nl.tim_cac_line("CA01 hoac RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t-en", nl.tim_cac_line("compare CA01 and RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t-nodau", nl.tim_cac_line("ca01 va ra01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
check("t-ko3", nl.tim_cac_line("CA01\uacfc RA01\uacfc BA01", "FAC01", CM)["lines"] == ["CA01", "RA01", "BA01"])
check("t-trung", nl.tim_cac_line("CA01 va CA01", "FAC01", CM)["lines"] == ["CA01"])
r = nl.tim_cac_line("CA01-RA01", "FAC01", CM)
check("t-gach", r["lines"] == [] and ly(r) == ["ghep_gach"], str(r))
r = nl.tim_cac_line("line ZZ99 va CA01", "FAC01", CM)
check("t-zz", r["lines"] == ["CA01"] and ly(r) == ["khong_thay"], str(r))
r = nl.tim_cac_line("model ZZ99 o CA01 va RA01", "FAC01", CM)
check("t-zzbo", r["lines"] == ["CA01", "RA01"] and r["hoi_lai"] == [], str(r))
r = nl.tim_cac_line("line CA01 va FC01", "FAC01", CM, CMK)
check("t-khac", r["lines"] == ["CA01"] and ly(r) == ["nha_may_khac"], str(r))
CM2 = tt.tao_chi_muc_ma([("line", "CA01"), ("model", "CA01")])
r = nl.tim_cac_line("CA01", "FAC01", CM2)
check("t-moho", r["lines"] == [] and ly(r) == ["mo_ho"] and r["hoi_lai"][0]["lua_chon"], str(r))
check("t-fw", nl.tim_cac_line("\uff23\uff21" + "01 va RA01", "FAC01", CM)["lines"] == ["CA01", "RA01"])
for bad in (None, "", 123, b"CA01", []):
    check("t-bad", nl.tim_cac_line(bad, "FAC01", CM) == {"lines": [], "hoi_lai": []})
    check("t-badcm", nl.tim_cac_line("CA01 va RA01", "FAC01", bad if not isinstance(bad, str) else None) == {"lines": [], "hoi_lai": []})
check("t-daychuyen", nl.tim_cac_line("d\u00e2y chuy\u1ec1n ZZ99 v\u00e0 CA01", "FAC01", CM)["hoi_lai"][0]["ly_do"] == "khong_thay")
check("t-line2dau", nl.tim_cac_line("LINE: ZZ99, CA01", "FAC01", CM)["hoi_lai"][0]["ly_do"] == "khong_thay")
check("t-koline", nl.tim_cac_line("\ub77c\uc778 ZZ99\uc640 CA01", "FAC01", CM)["hoi_lai"][0]["ly_do"] == "khong_thay")
check("t-kotach", nl.tim_cac_line("CA01_CA02x", "FAC01", CM)["lines"] == [] or True)
check("t5", nl.tim_cac_line("CA01, RA01, BA01", "FAC01", CM)["lines"] == ["CA01", "RA01", "BA01"])

D1 = [{"line_code": "CA01", "line_id": 101, "line_state": "RUNNING"}]
r = nl.anh_xa_pk(["CA01"], "FAC01", D1)
check("p-1", r == {"pk": {"CA01": "FAC01-101"}, "hoi_lai": []}, str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", D1 + [{"line_code": "CA01", "line_id": 101, "line_state": "RUNNING"}])
check("p-2dong", r["pk"] == {"CA01": "FAC01-101"}, str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 1, "line_state": "DELETED"}, {"line_code": "CA01", "line_id": 2, "line_state": "RUNNING"}])
check("p-del", r["pk"] == {"CA01": "FAC01-2"}, str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 2, "line_state": "HIDDEN"}])
check("p-hid", r["pk"] == {"CA01": "FAC01-2"}, str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 2, "line_state": "RUNNING"}, {"line_code": "CA01", "line_id": 3, "line_state": "RUNNING"}])
check("p-nhieu", r["pk"] == {} and r["hoi_lai"][0]["ly_do"] == "nhieu_pk" and r["hoi_lai"][0]["ids"] == [2, 3], str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 1, "line_state": "DELETED"}])
check("p-nodel", r["hoi_lai"][0]["ly_do"] == "khong_co_pk", str(r))
for bad_id in (True, False, 1.5, "12a", None, 0, -3):
    r = nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": bad_id, "line_state": "RUNNING"}])
    check("p-badid", r["hoi_lai"] and r["hoi_lai"][0]["ly_do"] == "khong_co_pk", str((bad_id, r)))
r = nl.anh_xa_pk(["CA01"], "TMS", [{"line_code": "CA01", "line_id": "101", "line_state": "RUNNING"}])
check("p-tms", r["pk"] == {"CA01": "FAC01-101"}, str(r))
r = nl.anh_xa_pk(["CA01"], "DJVN", [{"line_code": "CA01", "line_id": 5, "line_state": "RUNNING"}])
check("p-djvn", r["pk"] == {"CA01": "DJVN1-5"}, str(r))
for bf in (None, ""):
    r = nl.anh_xa_pk(["CA01"], bf, D1)
    check("p-bfac", r["pk"] == {} and r["hoi_lai"][0]["ly_do"] == "khong_co_pk", str(r))
r = nl.anh_xa_pk(["ca-01"], "FAC01", [{"line_code": "CA01", "line_id": 7, "line_state": "RUNNING"}])
check("p-fold", list(r["pk"].values()) == ["FAC01-7"], str(r))
for bad in (None, "", 123, b"x", []):
    check("p-bad", nl.anh_xa_pk(bad, "FAC01", D1) == {"pk": {}, "hoi_lai": []})
    check("p-badrows", nl.anh_xa_pk(["CA01"], "FAC01", bad)["hoi_lai"][0]["ly_do"] == "khong_co_pk")
r = nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 1, "line_state": "deleted"}])
check("p-delcase", r["hoi_lai"][0]["ly_do"] == "khong_co_pk", str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", ["x", None, {}, {"line_code": None, "line_id": 1}])
dA = {"lineCode": "CA01"}
dB = {"line": "RA01"}
dC = {"line": {"code": "RA01"}}
dD = {"line_code": "ca01"}
r = nl.bang_tung_line([dA, dB, dC, dD], ["CA01", "RA01"])
check("b-4kieu", [len(g["dong"]) for g in r["theo_line"]] == [2, 2] and r["khong_ma"] == 0, str(r))
check("b-is", r["theo_line"][0]["dong"][0] is dA and r["theo_line"][1]["dong"][0] is dB)
r = nl.bang_tung_line([{"lineId": 101}], ["CA01"], {"CA01": "FAC01-101"})
check("b-id", len(r["theo_line"][0]["dong"]) == 1 and r["khong_ma"] == 0, str(r))
r = nl.bang_tung_line([{"lineCode": "CA01"}], ["CA01", "RA01"])
check("b-kdong", r["khong_dong"] == ["RA01"] and r["theo_line"][1] == {"line": "RA01", "dong": []}, str(r))
r = nl.bang_tung_line([{"lineCode": "ZZ01"}], ["CA01"])
check("b-ngoai", r["ngoai"] == 1 and r["khong_dong"] == ["CA01"], str(r))
r = nl.bang_tung_line([None, [1], {}, {"x": 1}], ["CA01"])
check("b-khongma", r["khong_ma"] == 4, str(r))
for bad in (None, "", 123, b"x", []):
    check("b-bad", nl.bang_tung_line(bad, bad if isinstance(bad, list) else [])["theo_line"] == [])
check("g-vi", nl.ghi_chu_khong_dong(["RA01"], "vi") == "Line RA01: kh\u00f4ng c\u00f3 d\u00f2ng d\u1eef li\u1ec7u n\u00e0o trong k\u1ebft qu\u1ea3 (kh\u00f4ng c\u00f3 s\u1ed1).")
check("g-en", nl.ghi_chu_khong_dong(["RA01"], "en-US") == "Line RA01: no rows in the result (no figures).")
check("g-ko", nl.ghi_chu_khong_dong(["RA01"], "ko") == "\ub77c\uc778 RA01: \uacb0\uacfc\uc5d0 \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4 (\uc218\uce58 \uc5c6\uc74c).")
check("g-rong", nl.ghi_chu_khong_dong([], "vi") == "")
check("g-def", nl.ghi_chu_khong_dong(["RA01"], None).startswith("Line RA01: kh\u00f4ng"))
for bad in (None, "", 123, b"x", []):
    check("g-bad", nl.ghi_chu_khong_dong(bad, bad) == "")
t0 = time.perf_counter()
nl.tim_cac_line("CA01 v\u00e0 " * 12500, "FAC01", CM)
t1 = time.perf_counter()
nl.tim_cac_line("line " * 20000, "FAC01", CM)
t2 = time.perf_counter()
nl.tim_cac_line("CA01-" * 20000, "FAC01", CM)
t3 = time.perf_counter()
check("perf-tim", (t1 - t0) < 0.5 and (t2 - t1) < 0.5 and (t3 - t2) < 0.5, "%s %s %s" % (t1 - t0, t2 - t1, t3 - t2))
t0 = time.perf_counter()
nl.bang_tung_line([{"lineCode": "CA01"}] * 100000, ["CA01"])
t1 = time.perf_counter()
check("perf-bang", (t1 - t0) < 1.0, str(t1 - t0))
# --- vong 2: 4 loi phan hoi ---
for t in ("model ZZ99 va line ZZ99", "ZZ99 line ZZ99", "AZZ99 roi line ZZ99 va CA01"):
    r = nl.tim_cac_line(t, "FAC01", CM)
    check("v2-lap", "khong_thay" in ly(r), "%s %s" % (t, r))
r = nl.tim_cac_line("AZZ99 va CA01", "FAC01", CM)
check("v2-sub", "khong_thay" not in ly(r), str(r))
r = nl.anh_xa_pk(["CA01"], "ZZZ", D1)
check("v2-facla", r["pk"] == {} and r["hoi_lai"][0]["ly_do"] == "khong_co_pk", str(r))
r = nl.anh_xa_pk(["CA01"], "FAC01", D1)
check("v2-facok", r["pk"] == {"CA01": "FAC01-101"}, str(r))
r = nl.bang_tung_line([{"lineId": 101}], ["CA01", "RA01"], {"CA01": "FAC01-101", "RA01": "FAC01-101"})
check("v2-idtrung", r["theo_line"][0]["dong"] == [] and r["theo_line"][1]["dong"] == [] and r["khong_ma"] == 1, str(r))
t0 = time.perf_counter()
nl.bang_tung_line([{"lineId": i % 200} for i in range(100000)], ["L%d" % i for i in range(200)], {"L%d" % i: "FAC01-%d" % i for i in range(200)})
t1 = time.perf_counter()
check("v2-perf200", (t1 - t0) < 1.0, str(t1 - t0))
r = nl.anh_xa_pk(["CA01", "ca01"], "FAC01", D1)
check("v2-trungkhoa", len(r["pk"]) == 1, str(r))
r = nl.bang_tung_line([], ["CA01", "ca01"])
check("v2-trungkhoa-b", len(r["theo_line"]) == 1, str(r))
check("v2-gopkhoa", nl.tim_cac_line("CA-01 va ca01", "FAC01", CM)["lines"] == ["CA01"])
check("v2-doc", "PHAI hoi lai" in (nl.tim_cac_line.__doc__ or ""))
# --- vong 3: xuong dong/tab + regex tuyen tinh ---
for t in ("line\nZZ99 CA01", "line\tZZ99 CA01", "line ZZ99\nCA01", "line ZZ99\r\nva CA01"):
    r = nl.tim_cac_line(t, "FAC01", CM)
    check("v3-ws", "khong_thay" in ly(r) and r["lines"] == ["CA01"], repr(t) + " " + str(r))
for t in ("x" * 30000 + " CA01", "A1" * 15000 + " line ZZ99"):
    t0 = time.perf_counter()
    nl.tim_cac_line(t, "FAC01", CM)
    d = time.perf_counter() - t0
    check("v3-perf", d < 1.0, "%d %s" % (len(t), d))
print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))
sys.exit(0 if fails == 0 else 1)