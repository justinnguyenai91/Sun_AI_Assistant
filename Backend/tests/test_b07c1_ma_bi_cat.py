# -*- coding: utf-8 -*-
"""B07c1 — LLM cat duoi ma ten goi ("line ass b" -> line='ASS', can ASSB; "line arm c" -> 'ARM', can ARMC).

  (a) la_ma_bi_cat: tien to cua ma ten goi, khong phai ma khac cua nha may -> True; con lai False.
  (b) Planner._merge_ten_goi: thay ASS -> ASSB; ma that nguoi go (CA01, ARMA, 10101-R01) van giu; None/rong -> ma.
  (c) ten goi ra 0 / 1 / >= 2 ma qua tim_ten_goi that (cau TG51/TG52 cua eval).
  (d) dot bien: bo dieu kien "khong phai ma khac" -> 10101-R01 bi thay; bo kiem nha may -> ASS doi o TMS.

Chay: python tests/test_b07c1_ma_bi_cat.py (tu thu muc Backend). Khong goi LLM / MES / DB.
Ma lay tu app/config/ten_goi.yaml that: ASSB/ARMC chi DJVN1; CA01/RA01 chi FAC01; 10101-R01 va 10101-R01-BTP la hai
model FAC01 (ma nay la tien to cua ma kia).
"""
import io
import os
import sys
import types

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import ten_goi_map as tm  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def merge(params, tg, ctx=None, bo=None, cau=None):
    plan = {"params": dict(params)}
    req = {"_ten_goi": tg, "_ten_goi_bo": bo or {}}
    if ctx is not None:
        req["context"] = ctx
    if cau is not None:
        req["original_input"] = cau
    Planner._merge_ten_goi(plan, req)
    return plan["params"]


# ---------------------------------------------------------------- (a) la_ma_bi_cat
def case_a(mod=tm, tag="(a)"):
    f = mod.la_ma_bi_cat
    for fac in ("DJVN", "DJVN1", "djvn", " DJVN1 "):
        check("%s ASS tien to ASSB (%r)" % (tag, fac), f("ASS", "lineCode", "ASSB", factory=fac) is True)
        check("%s ARM tien to ARMC (%r)" % (tag, fac), f("ARM", "lineCode", "ARMC", factory=fac) is True)
    for v in ("ass", " Ass ", "A", "AS", "ＡＳＳ", "ÁSS", "assb", "ASS B", "ass-b", "ＡＳＳＢ"):
        check("%s %r -> ASSB" % (tag, v), f(v, "lineCode", "ASSB", factory="DJVN") is True)
    for v in ("", "   ", None, 0, ["ASS"], "-", "ASSBX", "ASB", "SSB", "ARMA", "ARMC", "CA01", "line ass b x"):
        check("%s %r KHONG la ASSB bi cat" % (tag, v), f(v, "lineCode", "ASSB", factory="DJVN") is False)
    # nha may: ASSB chi o DJVN1; khong biet nha may -> khong chac -> khong thay
    for fac in ("TMS", "FAC01", "", None, "XYZ"):
        check("%s ASS/ASSB o nha may %r -> False" % (tag, fac), f("ASS", "lineCode", "ASSB", factory=fac) is False)
    check("%s CA0 -> CA01 (TMS)" % tag, f("CA0", "lineCode", "CA01", factory="TMS") is True)
    check("%s CA0 -> CA01 o DJVN (ma TMS) -> False" % tag, f("CA0", "lineCode", "CA01", factory="DJVN") is False)
    # khoa sai: ASSB la lineCode, khong phai modelCode
    check("%s khoa modelCode -> False" % tag, f("ASS", "modelCode", "ASSB", factory="DJVN") is False)
    # gia tri la ma that khac (tien to cua ma ten goi): 10101-R01 la model that -> giu
    check("%s 10101-R01 la ma that -> False" % tag,
          f("10101-R01", "modelCode", "10101-R01-BTP", factory="TMS") is False)
    check("%s 10101-R0 (khong phai ma) -> True" % tag,
          f("10101-R0", "modelCode", "10101-R01-BTP", factory="TMS") is True)
    check("%s 10101 -> 10101-R01 (TMS)" % tag, f("10101", "modelCode", "10101-R01", factory="TMS") is True)
    # ky tu trang la / vo hinh: chi dua ve ma ten goi da chot tu cau, khong tao ma moi
    for v in ("\xa0ASS\xa0", "\tass\n", "AS​S", "﻿ASS"):
        check("%s %r -> ASSB" % (tag, v), f(v, "lineCode", "ASSB", factory="DJVN") is True)
    import time
    t0 = time.process_time()
    check("%s chuoi dai 5000 ky tu -> False" % tag, f("ASSX" * 1250, "lineCode", "ASSB", factory="DJVN") is False)
    check("%s chuoi dai < 0.5 s" % tag, time.process_time() - t0 < 0.5)
    check("%s ma ten goi khong co trong danh muc -> False" % tag,
          f("ASS", "lineCode", "ASSZ", factory="DJVN") is False)


# ---------------------------------------------------------------- (b) _merge_ten_goi
def case_b():
    D, T = {"factoryCode": "DJVN"}, {"factoryCode": "TMS"}
    p = merge({"lineCode": "ASS", "factoryCode": "DJVN"}, {"lineCode": "ASSB"}, D)
    check("(b) ASS -> ASSB %r" % p, p.get("lineCode") == "ASSB")
    p = merge({"lineCode": "ARM"}, {"lineCode": "ARMC"}, {"factoryCode": "DJVN1"})
    check("(b) ARM -> ARMC (DJVN1) %r" % p, p.get("lineCode") == "ARMC")
    p = merge({"lineCode": "ass "}, {"lineCode": "ASSB"}, {"factory": "DJVN"})
    check("(b) 'ass ' (context.factory) -> ASSB %r" % p, p.get("lineCode") == "ASSB")
    p = merge({"lineCode": "ＡＲＭ"}, {"lineCode": "ARMC"}, D)
    check("(b) toan kho ARM -> ARMC %r" % p, p.get("lineCode") == "ARMC")
    p = merge({"lineCode": "ass b"}, {"lineCode": "ASSB"}, D)
    check("(b) 'ass b' -> ASSB %r" % p, p.get("lineCode") == "ASSB")
    p = merge({"lineCode": "assb"}, {"lineCode": "ASSB"}, D)
    check("(b) chu thuong assb -> ASSB %r" % p, p.get("lineCode") == "ASSB")
    for v in ("", "  ", None):
        p = merge({"lineCode": v}, {"lineCode": "ASSB"}, D)
        check("(b) LLM %r -> ASSB %r" % (v, p), p.get("lineCode") == "ASSB")
    # ma nguoi go thang
    p = merge({"lineCode": "ARMA"}, {"lineCode": "ARMC"}, D, cau="so sanh line ARMA va line arm c")
    check("(b) ARMA (ma that khong co ten goi) giu %r" % p, p.get("lineCode") == "ARMA")
    p = merge({"lineCode": "CA01"}, {"lineCode": "RA01"}, T)
    check("(b) CA01 nguoi go van thang RA01 %r" % p, p.get("lineCode") == "CA01")
    p = merge({"lineCode": "CA01"}, {"lineCode": "CA01"}, T, cau="san luong line CA01 thang 8/2026")
    check("(b) ten goi 'line CA01' trung ma that -> CA01 %r" % p, p.get("lineCode") == "CA01")
    p = merge({"lineCode": "CA01"}, {"lineCode": "ASSB"}, D)
    check("(b) ma nha may khac (CA01 o DJVN) khong doan -> giu %r" % p, p.get("lineCode") == "CA01")
    # nha may khac / khong biet nha may -> khong thay
    p = merge({"lineCode": "ASS"}, {"lineCode": "ASSB"}, T)
    check("(b) phien TMS: ASS khong doi thanh ASSB (ma DJVN) %r" % p, p.get("lineCode") == "ASS")
    p = merge({"lineCode": "ASS"}, {"lineCode": "ASSB"})
    check("(b) khong co nha may -> giu ASS (khong chac) %r" % p, p.get("lineCode") == "ASS")
    p = merge({"lineCode": "ASS", "factoryCode": "DJVN"}, {"lineCode": "ASSB"}, T)
    check("(b) nha may trong params thang context %r" % p, p.get("lineCode") == "ASSB")
    # nhieu khoa cung luc
    p = merge({"lineCode": "CA0", "modelCode": "10101-R0"}, {"lineCode": "CA01", "modelCode": "10101-R01-BTP"}, T)
    check("(b) line + model cung bi cat -> ca hai thay %r" % p,
          p.get("lineCode") == "CA01" and p.get("modelCode") == "10101-R01-BTP")
    p = merge({"lineCode": "CA0", "modelCode": "10101-R01"}, {"lineCode": "CA01", "modelCode": "10101-R01-BTP"}, T)
    check("(b) line bi cat thay, model ma that giu %r" % p,
          p.get("lineCode") == "CA01" and p.get("modelCode") == "10101-R01")
    # co lineCode thi bo lineName nhu cu
    p = merge({"lineCode": "ASS", "lineName": "ass"}, {"lineCode": "ASSB"}, D)
    check("(b) bo lineName %r" % p, p == {"lineCode": "ASSB"})
    # khong vo voi kieu la
    p = merge({"lineCode": ["ASS"]}, {"lineCode": "ASSB"}, D)
    check("(b) gia tri list giu nguyen %r" % p, p.get("lineCode") == ["ASS"])


# ---------------------------------------------------------------- (c) tim_ten_goi that: 0 / 1 / >= 2 ma
def chay(cau, fac, llm):
    tg = tm.tim_ten_goi(cau, fac)
    plan = {"params": dict(llm)}
    # E312: Planner no longer recomputes the set key; pass it like app.py.
    Planner._merge_ten_goi(plan, {"_ten_goi": tg.get("filters"), "_ten_goi_bo": dict(tg.get("bo") or {}),
                                  "original_input": cau, "context": {"factoryCode": fac}})
    return tg, plan["params"]


def case_c():
    tg, p = chay("sản lượng line ass b tháng 8/2026", "DJVN", {"lineCode": "ASS", "factoryCode": "DJVN"})
    check("(c) TG51 ten goi 1 ma %r" % tg, tg.get("filters") == {"lineCode": "ASSB"})
    check("(c) TG51 -> ASSB %r" % p, p.get("lineCode") == "ASSB")
    tg, p = chay("sản lượng line arm c tháng 8/2026", "DJVN1", {"lineCode": "ARM"})
    check("(c) TG52 -> ARMC %r" % p, p.get("lineCode") == "ARMC")
    tg, p = chay("SẢN LƯỢNG LINE ASS B THÁNG 8/2026", "DJVN", {"lineCode": "ASS"})
    check("(c) chu hoa co dau -> ASSB %r" % p, p.get("lineCode") == "ASSB")
    # 0 ma: khong co ten goi -> giu gia tri LLM
    tg, p = chay("sản lượng line ass tháng 8/2026", "DJVN", {"lineCode": "ASS"})
    check("(c) 0 ma: filters rong %r" % tg, not tg.get("filters"))
    check("(c) 0 ma: giu ASS %r" % p, p.get("lineCode") == "ASS")
    tg, p = chay("sản lượng line ass b tháng 8/2026", "TMS", {"lineCode": "ASS"})
    check("(c) TMS khong co ten 'line ass b' -> giu ASS %r" % p, p.get("lineCode") == "ASS")
    # >= 2 ma: khoa bo, go lineCode, khong thay bang mot ma
    tg, p = chay("sản lượng line ass b và line arm c tháng 8/2026", "DJVN", {"lineCode": "ASS"})
    check("(c) 2 ma: bo %r" % tg, tg.get("bo") == {"lineCode": ["ASSB", "ARMC"]})
    check("(c) 2 ma: khong loc lineCode %r" % p, "lineCode" not in p)
    # ten goi mo ho (BASE DJVN -> BA01/BA02): filters rong -> giu
    tg, p = chay("sản lượng line base tháng 8/2026", "DJVN", {"lineCode": "BA"})
    check("(c) mo ho: hoi lai, khong loc %r" % tg, tg.get("mo_ho") and not tg.get("filters"))
    check("(c) mo ho: giu BA %r" % p, p.get("lineCode") == "BA")


# ---------------------------------------------------------------- (d) dot bien
def mutant(old, new):
    src = open(tm.__file__, encoding="utf-8").read()
    assert old in src, old
    m = types.ModuleType("tm_mutant")
    m.__dict__["__name__"] = "tm_mutant"
    m.__dict__["__package__"] = "app.planner"
    m.__dict__["__file__"] = tm.__file__
    exec(compile(src.replace(old, new), "tm_mutant", "exec"), m.__dict__)
    m._data = tm._load()
    return m


def con_dat(fn, mod):
    global fails, cases
    f0, c0 = fails, cases
    so = sys.stdout
    sys.stdout = io.StringIO()
    try:
        fn(mod, "(d)")
    finally:
        sys.stdout = so
    n = fails - f0
    fails, cases = f0, c0
    return n


def case_d():
    m = mutant("return g not in ds and m.startswith(g)", "return m.startswith(g)")
    check("(d) bo 'khong phai ma khac' -> 10101-R01 do", con_dat(case_a, m) >= 1)
    m = mutant("    if not fac:\n        return False\n    g, m", "    g, m")
    m._ma_cua_khoa = lambda khoa, fac, _f=m._ma_cua_khoa: set().union(
        *[_f(khoa, x) for x in m._load()])
    check("(d) bo kiem nha may -> ca nha may do", con_dat(case_a, m) >= 1)


case_a()
case_b()
case_c()
case_d()

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
