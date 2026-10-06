# -*- coding: utf-8 -*-
"""B07g — ten goi LLM dat vao params ("ROTOR A") phai doi thanh ma RA01; khoa bo cham factory cho cau hoi lai ten goi.

  (a) la_ten_cua_ma: bo tu chi loai dung dau ("line rotor a" ~ "rotor a"), loc theo nha may (factory=None giu cu).
  (b) Planner._merge_ten_goi: LLM line="ROTOR A" -> RA01; ma nguoi dung go (CA01) van thang; "rotor ab" khong thay.
  (c) Checker.factory (bo cham eval, KHONG sua): TG06 hoi lai co decision.filters.factoryCode -> dat; thieu/sai -> loi.
  (d) dot bien: bo loc nha may -> ca hai nha may phai do; bo phan bo tu loai -> ca ROTOR A phai do.

Chay: python tests/test_b07g_ten_goi.py (tu thu muc Backend). Khong goi LLM / MES / DB.
Ten / ma lay tu app/config/ten_goi.yaml that (RA01 = "line rotor a", chi FAC01; 10106-C04 REAR COVER o ca hai nha may).
"""
import inspect
import io
import os
import sys
import types

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import ten_goi_map as tm  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
import run_eval  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def la(mod, v, khoa, ma, **kw):
    try:
        return mod.la_ten_cua_ma(v, khoa, ma, **kw)
    except Exception as e:  # ham cu khong nhan factory= -> tinh la sai, khong dung ca bo
        print("  loi:", type(e).__name__, e)
        return None


# ---------------------------------------------------------------- (a) la_ten_cua_ma
def case_a(mod=tm, tag="(a)"):
    for v in ("ROTOR A", "rotor a", "ROTOR A", "  Rotor   A ", "line rotor a", "LINE ROTOR A"):
        check("%s %r la ten RA01" % (tag, v), la(mod, v, "lineCode", "RA01") is True)
        check("%s %r la ten RA01 (TMS)" % (tag, v), la(mod, v, "lineCode", "RA01", factory="TMS") is True)
    check("%s ten danh muc van dung" % tag, la(mod, "ROTOR ASS'Y - A", "lineCode", "RA01") is True)
    for v in ("rotor ab", "rotor", "ROTOR B", "line", "line rotor", "a", "RA01"):
        check("%s %r KHONG la ten RA01" % (tag, v), la(mod, v, "lineCode", "RA01") is False)
    check("%s khoa modelCode -> False" % tag, la(mod, "ROTOR A", "modelCode", "RA01") is False)
    check("%s khoa modelCode + factory -> False" % tag, la(mod, "ROTOR A", "modelCode", "RA01", factory="TMS") is False)
    check("%s tu loai sai loai (model rotor a) -> False" % tag, la(mod, "model rotor a", "lineCode", "RA01") is False)


def case_a_nha_may(mod=tm, tag="(a)"):
    # RA01 chi co o FAC01: phien DJVN thi "ROTOR A" khong phai ten cua ma nao do nha may do
    check("%s RA01 + factory DJVN -> False" % tag, la(mod, "ROTOR A", "lineCode", "RA01", factory="DJVN") is False)
    check("%s RA01 + factory DJVN1 -> False" % tag, la(mod, "line rotor a", "lineCode", "RA01", factory="DJVN1") is False)
    check("%s ma trung hai nha may + factory la (XYZ) -> False" % tag,
          la(mod, "REAR COVER", "modelCode", "10106-C04", factory="XYZ") is False)


def case_a_giu_cu():
    check("(a) RA01 + factory FAC01 -> True", la(tm, "ROTOR A", "lineCode", "RA01", factory="FAC01") is True)
    check("(a) ma trung hai nha may + TMS -> True", la(tm, "REAR COVER", "modelCode", "10106-C04", factory="TMS") is True)
    check("(a) ma trung hai nha may + DJVN -> True", la(tm, "rear cover", "modelCode", "10106-C04", factory="DJVN") is True)
    check("(a) factory=None giu cu", la(tm, "REAR COVER", "modelCode", "10106-C04", factory=None) is True)
    check("(a) factory='' giu cu", la(tm, "ROTOR A", "lineCode", "RA01", factory="") is True)
    check("(a) goi cu 3 tham so van chay", la(tm, "rotor bell", "modelCode", "10101-R01") is True)
    check("(a) gia tri rong -> False", la(tm, "", "lineCode", "RA01") is False and la(tm, None, "lineCode", "RA01") is False)
    check("(a) ma rong -> False", la(tm, "ROTOR A", "lineCode", "") is False)
    # ca bien chuoi: tab / dau hai cham sau tu loai, toan kho (_fold NFKC) -> nhan; zero-width -> KHONG thay (giu gia
    # tri LLM nhu truoc B07g, khong doan); chuoi dai 10k ky tu khong treo (regex neo dau, khong long nhau)
    check("(a) 'line:\\trotor a' -> True", la(tm, "line:\trotor a", "lineCode", "RA01") is True)
    check("(a) toan kho -> True", la(tm, "ＲＯＴＯＲ Ａ", "lineCode", "RA01") is True)
    check("(a) zero-width giua -> False", la(tm, "ROTOR​A", "lineCode", "RA01") is False)
    import time
    t0 = time.time()
    r = la(tm, "line " * 2000, "lineCode", "RA01")
    check("(a) 'line '*2000 -> False, nhanh (%.3f s)" % (time.time() - t0), r is False and time.time() - t0 < 1)


# ---------------------------------------------------------------- (b) _merge_ten_goi
def merge(params, tg, ctx=None, bo=None):
    plan = {"params": dict(params)}
    req = {"_ten_goi": tg, "_ten_goi_bo": bo or {}}
    if ctx is not None:
        req["context"] = ctx
    Planner._merge_ten_goi(plan, req)
    return plan["params"]


def case_b():
    p = merge({"lineCode": "ROTOR A"}, {"lineCode": "RA01"}, {"factoryCode": "TMS"})
    check("(b) LLM line=ROTOR A -> RA01 %r" % p, p.get("lineCode") == "RA01")
    p = merge({"lineCode": "ROTOR A", "lineName": "rotor"}, {"lineCode": "RA01"}, {"factoryCode": "TMS"})
    check("(b) co lineCode thi bo lineName %r" % p, p == {"lineCode": "RA01"})
    p = merge({"lineCode": "rotor a"}, {"lineCode": "RA01"})
    check("(b) khong co context -> van thay (giu cu) %r" % p, p.get("lineCode") == "RA01")
    p = merge({"lineCode": "ROTOR A", "factoryCode": "TMS"}, {"lineCode": "RA01"}, {"factoryCode": "DJVN"})
    check("(b) nha may trong params (nguoi dung go) thang context %r" % p, p.get("lineCode") == "RA01")
    p = merge({"lineCode": "CA01"}, {"lineCode": "RA01"}, {"factoryCode": "TMS"})
    check("(b) CA01 nguoi go van thang %r" % p, p.get("lineCode") == "CA01")
    p = merge({"lineCode": "rotor ab"}, {"lineCode": "RA01"}, {"factoryCode": "TMS"})
    check("(b) rotor ab khong thay %r" % p, p.get("lineCode") == "rotor ab")
    p = merge({"lineCode": "ROTOR A"}, {"lineCode": "RA01"}, {"factoryCode": "DJVN"})
    check("(b) phien DJVN: ROTOR A khong doi thanh RA01 (ma TMS) %r" % p, p.get("lineCode") == "ROTOR A")
    p = merge({}, {"lineCode": "RA01"}, {"factoryCode": "TMS"})
    check("(b) params rong -> them RA01 %r" % p, p == {"lineCode": "RA01"})
    plan = {"params": {"lineCode": "ROTOR A"}}
    Planner._merge_ten_goi(plan, {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {}, "context": "TMS"})
    check("(b) context khong phai dict khong vo %r" % plan, plan["params"].get("lineCode") == "RA01")


# ---------------------------------------------------------------- (c) Checker.factory (TG06)
def case_c():
    tg06 = {"id": "TG06", "factory": "TMS", "expect": {"factory": "TMS", "behavior": "clarify",
                                                        "hoi_ten_goi": ["TMS-029-0001", "TMS-030-0001"]}}

    def resp(filters):
        d = {"needs_name": True, "decision": {"filters": filters} if filters is not None else None,
             "name_options": [{"value": "TMS-029-0001"}, {"value": "TMS-030-0001"}],
             "blocks": [{"type": "clarify", "field": "ten_goi"}]}
        return d

    ck = run_eval.Checker(tg06, resp({"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"}))
    check("(c) TG06 hoi lai co factoryCode -> dat", ck.factory("TMS") == [])
    check("(c) TG06 hoi lai co factoryCode -> hoi_ten_goi dat", ck.hoi_ten_goi(tg06["expect"]["hoi_ten_goi"]) == [])
    check("(c) filters None (ma truoc B53b1) -> loi", run_eval.Checker(tg06, resp(None)).factory("TMS") != [])
    check("(c) thieu factoryCode -> loi", run_eval.Checker(tg06, resp({"from": "2026-08-01"})).factory("TMS") != [])
    check("(c) sai nha may -> loi", run_eval.Checker(tg06, resp({"factoryCode": "DJVN"})).factory("TMS") != [])
    check("(c) ma API thay ten (FAC01) -> loi (bo cham doi TMS)",
          run_eval.Checker(tg06, resp({"factoryCode": "FAC01"})).factory("TMS") != [])


# ---------------------------------------------------------------- (d) dot bien
def mutant(old, new):
    src = inspect.getsource(tm)
    check("(d) dong %r co dung mot lan trong nguon" % old, src.count(old) == 1)
    mod = types.ModuleType("app.planner._mut_b07g")
    mod.__package__ = "app.planner"
    mod.__file__ = tm.__file__
    exec(compile(src.replace(old, new), tm.__file__, "exec"), mod.__dict__)
    return mod


def con_dat(fn, mod):
    """So ca SAI khi chay fn tren ban dot bien (khong tinh vao tong)."""
    global fails, cases
    f0, c0 = fails, cases
    out = io.StringIO()
    so, sys.stdout = sys.stdout, out
    try:
        fn(mod, "(d)")
    finally:
        sys.stdout = so
    n = fails - f0
    fails, cases = f0, c0
    return n


def case_d():
    m = mutant("if fac and nha_may != fac:", "if False:")
    check("(d) bo loc nha may -> ca hai nha may do", con_dat(case_a_nha_may, m) >= 2)
    m = mutant("kb, tb = _bo_tu_loai(k, it[\"loai\"]), _bo_tu_loai(ten, it[\"loai\"])", "kb, tb = k, ten")
    check("(d) bo phan bo tu loai -> ca ROTOR A do", con_dat(case_a, m) >= 5)


case_a()
case_a_nha_may()
case_a_giu_cu()
case_b()
case_c()
case_d()

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
