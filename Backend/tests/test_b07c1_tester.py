# -*- coding: utf-8 -*-
"""B07c1 tester: pha la_ma_bi_cat / _merge_ten_goi. Khong LLM/MES/DB."""
import io, os, sys
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner import ten_goi_map as tm  # noqa
from app.planner.planner import Planner  # noqa

fails = cases = 0
def check(n, c):
    global fails, cases
    cases += 1
    if not c:
        fails += 1; print("SAI ", n)

def merge(params, tg, cau=None, bo=None, fac="DJVN"):
    plan = {"params": dict(params)}
    req = {"_ten_goi": tg, "_ten_goi_bo": bo or {}, "context": {"factoryCode": fac}}
    if cau is not None: req["original_input"] = cau
    Planner._merge_ten_goi(plan, req)
    return plan["params"]

f = tm.la_ma_bi_cat
# tien to cua ma khac nhau o DJVN1: ARM tien to ARMC; ma that ARMA/ARMB/ARMD (khong YAML) phai giu
for v in ("ARMA", "ARMB", "ARMD", "ASSA", "ASSD", "BA01", "BA02", "ASSBB"):
    check("ma that %s khong bi thay bang ASSB/ARMC" % v, not f(v, "lineCode", "ASSB", "DJVN1") and not f(v, "lineCode", "ARMC", "DJVN1"))
# ma nha may kia
check("TMS CA01 o DJVN khong bi coi la cat", not f("CA01", "lineCode", "ASSB", "DJVN1"))
check("ASS o phien TMS khong thay", not f("ASS", "lineCode", "ASSB", "TMS"))
check("ASSB khong phai ma TMS", not f("ASS", "lineCode", "ASSB", "FAC01"))
# khoa sai: modelCode voi ma line
check("khoa model voi ma line", not f("ASS", "modelCode", "ASSB", "DJVN1"))
check("khoa la", not f("ASS", "khong_co", "ASSB", "DJVN1"))
# model: 10101R01 la ma that va la tien to cua 10101R01BTP -> giu
check("10101R01 vs BTP giu", not f("10101R01", "modelCode", "10101R01BTP", "FAC01"))
check("10101R01BTP vs 10101R01 giu", not f("10101R01BTP", "modelCode", "10101R01", "FAC01"))
# so am / kieu la
for v in (-1, -5.5, True, b"ASS", {"a": 1}, "\x00"):
    try:
        r = f(v, "lineCode", "ASSB", "DJVN1")
    except Exception as e:
        r = "EXC %r" % e
    check("kieu la %r khong no/khong thay" % (v,), r is False)
for ma in (None, "", 0, "  "):
    try: r = f("ASS", "lineCode", ma, "DJVN1")
    except Exception as e: r = "EXC"
    check("ma la %r" % (ma,), r is False)
# merge
M = {"lineCode": "ASSB"}
p = merge({"lineCode": "ASS"}, {"lineCode": "ASSB"}, "san luong line ass b thang 8")
check("merge ASS->ASSB %r" % p, p.get("lineCode") == "ASSB")
p = merge({"lineCode": "ASS"}, {"lineCode": "ASSB"}, "san luong line ass b thang 8", fac="TMS")
check("merge TMS giu ASS %r" % p, p.get("lineCode") == "ASS")
p = merge({"lineCode": "ASS"}, {"lineCode": "ASSB"}, "x", fac="")
check("merge khong nha may giu ASS %r" % p, p.get("lineCode") == "ASS")
p = merge({"lineCode": "ASS", "factoryCode": "DJVN"}, {"lineCode": "ASSB"}, "x", fac=None)
print("INFO factoryCode trong params, ctx None ->", p)
for params in ({"lineCode": "ARMA"}, {"lineCode": "ARMD"}, {"lineCode": "ARMC"}):
    p = merge(params, {"lineCode": "ARMC"}, "line arm c", {"line": "arm c"})
    check("merge %s" % params, p.get("lineCode") == params["lineCode"] or params["lineCode"] == "ARMC")
for v in (None, "", "   "):
    p = merge({"lineCode": v}, {"lineCode": "ASSB"}, "line ass b", {"line": "ass b"})
    check("None/rong %r -> ASSB" % (v,), p.get("lineCode") == "ASSB")
# 0 ma: tg rong khong dung params
p = merge({"lineCode": "ASS"}, {}, "line ass b")
check("0 ma giu nguyen", p == {"lineCode": "ASS"})
p = merge({}, {}, "x")
check("rong khong no", p == {})
# ma khac hoan toan: LLM ra ARMA ma ten goi ASSB -> giu ARMA
p = merge({"lineCode": "ARMA"}, {"lineCode": "ASSB"}, "line ass b", {"line": "ass b"})
check("LLM ma that khac -> khong doi sang ASSB (HIEN %s)" % p.get("lineCode"), p.get("lineCode") == "ARMA")
# khoa model khong anh huong line
p = merge({"modelCode": "5020", "lineCode": "ASSB"}, {"lineCode": "ASSB"}, "x", {"line": "ass b"})
check("model khac giu", p.get("modelCode") == "5020")
# tim_ten_goi that
for cau in ("line ass b", "san luong line arm c thang 8", "line ARM", "line ass", "line arm"):
    try: r = tm.tim_ten_goi(cau, "DJVN")
    except Exception as e: r = "EXC %r" % e
    print("INFO", cau, "->", r)
    check("tim_ten_goi khong no: " + cau, not (isinstance(r, str) and r.startswith("EXC")))

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT" if not fails else "HONG")
sys.exit(1 if fails else 0)
