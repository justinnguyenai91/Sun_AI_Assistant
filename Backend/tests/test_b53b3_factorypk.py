# -*- coding: utf-8 -*-
"""B53b3 — lenh productionOrder gui factoryPk (templates.yaml khai params `factoryPk`, env chi co `factoryPks`).

Chay ApiDataAdapter.execute + QueryBuilder THAT; chi thay mes_gateway.request (bat url + params gui MES):
  (a) prod.query.raw / prod.stat.line / prod.achievement.month: TMS -> factoryPk=FAC01-6, DJVN -> DJVN1-13, dung base URL
  (b) template chi khai factoryPks (quality.defect_rate.line, prod.result.actual.daily) -> khong them factoryPk;
      template map factoryPks -> factoryPk (prod.plan.daily) -> mot gia tri, khong doi
  (c) khong co nha may -> ThieuNhaMay (B10g hoi lai), 0 luot MES, khong gan pk
  (d) env MES_FACTORY_DEFAULT_PARAMS thieu / JSON hong / factoryPks rong, trang, NBSP, None -> khong gui; 0 / list /
      ZWSP -> gui dung dieu kien _apply_fixed_and_mapped (None / chuoi trang moi bo)
  (e) nguoi goi dat factoryPk rieng -> giu; factoryPk rong -> lay factoryPks
  (f) cong kho lenh SX (B09d2) khong doi: factoryPk khong phai tham so pham vi -> T8 dong van doc kho
  (g) dot bien: bo dong chep factoryPk -> ca (a) phai hong
Chay:  python tests/test_b53b3_factorypk.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import inspect
import json
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc sys.stdout utf-8, kho gia cho ca (f))
from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


ENV_KEYS = H.ENV_KEYS + ("EXTERNAL_API_FEATURE_CODE",)
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
DEFAULTS = {"TMS": {"state": "RUNNING", "factoryPks": "FAC01-6"},
            "DJVN": {"state": "RUNNING", "factoryPks": "DJVN1-13"}}
FALLBACK = "http://khong-duoc-dung:1"


class Bat:
    """mes_gateway.request gia: ghi (method, url, params), tra 200 rong."""

    def __init__(self):
        self.calls = []

    async def request(self, method, url, *, params=None, json_body=None, headers=None, **kw):
        self.calls.append((method, url, dict(params or {})))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


BAT = Bat()


def env(defaults=DEFAULTS):
    H.env()
    os.environ["DW_READ_ENABLED"] = "false"
    os.environ.pop("EXTERNAL_API_FEATURE_CODE", None)
    os.environ["EXTERNAL_API_BASE_URL"] = FALLBACK
    if defaults is None:
        os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    elif isinstance(defaults, str):
        os.environ["MES_FACTORY_DEFAULT_PARAMS"] = defaults
    else:
        os.environ["MES_FACTORY_DEFAULT_PARAMS"] = json.dumps(defaults)


def plan(tid, group_by, factory="TMS", extra=None):
    f = {"from": "2026-08-01", "to": "2026-08-31"}
    if factory is not None:
        f["factoryCode"] = factory
    f.update(extra or {})
    return QueryBuilder().build({"entity": "production", "action": "statistic", "group_by": group_by,
                                 "filters": f, "metrics": None, "template_id": tid})


# BAI 54 v3 — ly do khai o file nay: sent() goi thang ApiDataAdapter().execute de lay url/params; plan khong token = che do dich vu
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f(ly_do) if f else contextlib.nullcontext()


def _khai_theo_loi_goi(coro):
    """BAI 54 v4: plan["auth"] / tham so token KHONG con la nguon token nguoi hoi (chi khai bao). Ca goi thang adapter
    voi plan mang token (hoac tham so token=) = nguoi hoi CO token -> KHAI nguoi hoi nhu cua vao that, tu auth cua plan
    / tham so ma ca truyen vao coroutine (doc doi so da gan: cr_frame.f_locals truoc lan chay dau). Khong token ->
    khai dich vu nhu v3. Cay truoc v4 (plan con la nguon) -> giu khai dich vu."""
    ly_do = os.path.basename(__file__) + ": goi thang adapter"
    try:
        from app.adapters import auth_plan as _ap, mes_token as _mt
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _dich_vu(ly_do)
    loc = getattr(getattr(coro, "cr_frame", None), "f_locals", None) or {}
    pl = loc.get("plan", loc.get("execution_plan"))
    a = pl.get("auth") if isinstance(pl, dict) else None
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    if not ctx and loc.get("token") is not None:
        ctx["mes_token"] = loc.get("token")
    if all(_mt.rong(v) for v in ctx.values()):
        return _dich_vu(ly_do)
    return _ap.nguoi_hoi(ctx)


def _chay_dich_vu(coro):
    """asyncio.run trong khai bao cua ca (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _khai_theo_loi_goi(coro):
        return asyncio.run(coro)


def sent(p, mod=maa):
    """(url, params) cua lan goi MES duy nhat."""
    BAT.calls.clear()
    data_notes.begin()
    _chay_dich_vu(mod.ApiDataAdapter().execute(p))
    if len(BAT.calls) != 1:
        return None, {"_so_luot": len(BAT.calls)}
    return BAT.calls[0][1], BAT.calls[0][2]


PO_TPLS = (("prod.query.raw", "line"), ("prod.stat.line", "line"), ("prod.achievement.month", "month"))


# ---------------------------------------------------------------- (a) TMS / DJVN gui dung pk
def case_two_factories():
    env()
    for tid, gb in PO_TPLS:
        for fac, base, pk in (("TMS", H.PROD_TMS, "FAC01-6"), ("DJVN", H.PROD_DJVN, "DJVN1-13")):
            url, ps = sent(plan(tid, gb, fac))
            check("(a) %s %s factoryPk=%s %r" % (tid, fac, pk, ps), ps.get("factoryPk") == pk)
            check("(a) %s %s base %r" % (tid, fac, url), bool(url) and url.startswith(base + "/api/rest/v1/productionOrder"))
            # chi them dung mot khoa: factoryPks / state / factoryCode khong lot sang MES
            check("(a) %s %s khong them khoa khac %r" % (tid, fac, sorted(ps)),
                  "factoryPks" not in ps and "state" not in ps and "factoryCode" not in ps)
    # ma goc DJVN1_PROD cung la routing key hop le
    env({"DJVN1_PROD": {"factoryPks": "DJVN1-13"}})
    url, ps = sent(plan("prod.query.raw", "line", "DJVN1_PROD"))
    check("(a) DJVN1_PROD -> DJVN1-13 %r" % ps, ps.get("factoryPk") == "DJVN1-13")


# ---------------------------------------------------------------- (b) template chi khai factoryPks / da map
def case_other_templates():
    env()
    for tid, gb in (("quality.defect_rate.line", "line"), ("prod.result.actual.daily", "date")):
        url, ps = sent(plan(tid, gb, "DJVN"))
        check("(b) %s chi gui factoryPks %r" % (tid, ps), ps.get("factoryPks") == "DJVN1-13" and "factoryPk" not in ps)
    url, ps = sent(plan("prod.plan.daily", "date", "TMS"))
    check("(b) prod.plan.daily van mot factoryPk=FAC01-6 %r" % ps,
          ps.get("factoryPk") == "FAC01-6" and "factoryPks" not in ps)


# ---------------------------------------------------------------- (c) khong nha may
def case_no_factory():
    env()
    # B10g: khong nha may -> ThieuNhaMay (app hoi lai), 0 luot MES; truoc day lui ve EXTERNAL_API_BASE_URL (MES test)
    from app.adapters.errors import ThieuNhaMay
    for tid, gb in PO_TPLS:
        try:
            url, ps = sent(plan(tid, gb, None))
            err = None
        except ThieuNhaMay as e:
            err = e
        check("(c) %s khong nha may -> ThieuNhaMay (%r)" % (tid, err), isinstance(err, ThieuNhaMay))
        check("(c) %s khong nha may -> 0 luot MES (%d)" % (tid, len(BAT.calls)), not BAT.calls)
    # nha may khong co trong env default -> khong muon pk cua nha may khac
    url, ps = sent(plan("prod.query.raw", "line", "FAC01"))
    check("(c) FAC01 (khong co default) -> khong pk %r" % ps, "factoryPk" not in ps)


# ---------------------------------------------------------------- (d) env thieu / hong / gia tri bien
def case_env():
    for name, d in (("thieu", None), ("JSON hong", '{"TMS": {"factoryPks": "FAC01-6"'), ("khong phai dict", "[1,2]"),
                    ("TMS khong phai dict", json.dumps({"TMS": "FAC01-6"}))):
        env(d)
        try:
            url, ps = sent(plan("prod.query.raw", "line", "TMS"))
            ok = "factoryPk" not in ps
        except Exception as e:  # noqa: BLE001
            ok, ps = False, repr(e)
        check("(d) env %s -> khong pk, khong no %r" % (name, ps), ok)
    for v in ("", "   ", "\xa0", "\t\n", None):
        env({"TMS": {"factoryPks": v}})
        url, ps = sent(plan("prod.query.raw", "line", "TMS"))
        check("(d) factoryPks=%r -> khong gui %r" % (v, ps), "factoryPk" not in ps)
    # cung dieu kien voi _apply_fixed_and_mapped / _dw_param_set: khong phai None/chuoi trang thi gui
    for v, want in ((0, "0"), (["FAC01-6", "FAC01-7"], "FAC01-6,FAC01-7"), ("​", "​"),
                    (" FAC01-6 ", " FAC01-6 ")):
        env({"TMS": {"factoryPks": v}})
        url, ps = sent(plan("prod.query.raw", "line", "TMS"))
        check("(d) factoryPks=%r -> factoryPk=%r %r" % (v, want, ps), ps.get("factoryPk") == want)
        check("(d) factoryPks=%r khop _dw_param_set" % (v,), maa._dw_param_set(v) is ("factoryPk" in ps))


# ---------------------------------------------------------------- (e) nguoi goi dat factoryPk
def case_caller():
    env()
    url, ps = sent(plan("prod.query.raw", "line", "TMS", extra={"factoryPk": "FAC01-9"}))
    check("(e) factoryPk rieng giu nguyen %r" % ps, ps.get("factoryPk") == "FAC01-9")
    for v in ("", "  ", None):
        url, ps = sent(plan("prod.query.raw", "line", "TMS", extra={"factoryPk": v}))
        check("(e) factoryPk=%r -> lay factoryPks %r" % (v, ps), ps.get("factoryPk") == "FAC01-6")
    # factoryPks tu cau hoi de len default env -> pk theo cau hoi
    url, ps = sent(plan("prod.query.raw", "line", "TMS", extra={"factoryPks": "FAC01-8"}))
    check("(e) factoryPks trong filters -> factoryPk=FAC01-8 %r" % ps, ps.get("factoryPk") == "FAC01-8")


# ---------------------------------------------------------------- (f) cong kho khong doi
def case_dw_gate():
    check("(f) factoryPk khong phai tham so pham vi kho", "factoryPk" not in maa.DW_PO_SCOPE_PARAMS)
    env()
    os.environ["DW_READ_ENABLED"] = "true"
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        for fac in ("TMS", "DJVN"):
            r = H.run(H.splan("prod.stat.line", "line", factory=fac))
            # kho = 0 luot MES lay du lieu, 1 luot doc lenh tu kho, dong gop co poCount
            check("(f) %s T8 dong co factoryPks default -> van doc kho %r" % (fac, r[2]),
                  isinstance(r[0], list) and not r[2] and len(r[3]) == 1 and all("poCount" in x for x in r[0]))
    finally:
        mes_gateway.request = BAT.request
        dw_reader._run = REAL_RUN


# ---------------------------------------------------------------- (g) dot bien
def case_mutation():
    src = inspect.getsource(maa)
    line = 'effective["factoryPk"] = fpks'
    check("(g) dong sua co trong nguon dung mot lan", src.count(line) == 1)
    mut = types.ModuleType("app.adapters._mut_b53b3")
    mut.__package__ = "app.adapters"
    mut.__file__ = maa.__file__
    exec(compile(src.replace(line, "pass"), maa.__file__, "exec"), mut.__dict__)
    env()
    url, ps = sent(plan("prod.query.raw", "line", "DJVN"), mod=mut)
    check("(g) dot bien: bo dong chep -> khong con factoryPk (ca (a) phai bat) %r" % ps, "factoryPk" not in ps)
    url, ps = sent(plan("prod.query.raw", "line", "DJVN"))
    check("(g) ban that van gui %r" % ps, ps.get("factoryPk") == "DJVN1-13")


# ---------------------------------------------------------------- (h) tester vong 1 them: ca co y lam hong
def case_tester_them():
    env()
    # (h1) nhieu nha may cung luc trong mot factoryCode (chuoi phay) -> khong duoc doan 1 nha may, khong crash
    url, ps = sent(plan("prod.query.raw", "line", "TMS,DJVN"))
    check("(h1) factoryCode=TMS,DJVN -> khong pk, khong crash %r" % ps, "factoryPk" not in ps)
    # (h1b) factoryCode la list hai nha may (JSON tu LLM hong dang) -> khong doan, khong crash
    # B10g: factoryCode khong phai chuoi = thieu nha may -> ThieuNhaMay (app hoi lai), 0 luot MES, khong doan
    from app.adapters.errors import ThieuNhaMay
    try:
        sent(plan("prod.query.raw", "line", factory=None, extra={"factoryCode": ["TMS", "DJVN"]}))
        err = None
    except ThieuNhaMay as e:
        err = e
    check("(h1b) factoryCode=[TMS,DJVN] (list) -> ThieuNhaMay, 0 luot MES (%r, %d)" % (err, len(BAT.calls)),
          isinstance(err, ThieuNhaMay) and not BAT.calls)
    # (h2) ten nha may tieng Anh/Han ngau nhien -> khong khop ma nao, khong pk, khong roi ve TMS/DJVN
    for fc in ("FACTORY", "공장1", "공장", "工場"):
        url, ps = sent(plan("prod.query.raw", "line", fc))
        check("(h2) factoryCode=%r la -> khong pk %r" % (fc, ps), "factoryPk" not in ps)
        check("(h2) factoryCode=%r khong roi ve base TMS/DJVN %r" % (fc, url),
              bool(url) and not url.startswith(H.PROD_TMS) and not url.startswith(H.PROD_DJVN))
    # (h3) ranh gioi nam 31/12 -> 01/01: factoryPk van gui dung, khong bi logic ngay lam rot
    f = {"from": "2026-12-31", "to": "2027-01-01", "factoryCode": "DJVN"}
    p = QueryBuilder().build({"entity": "production", "action": "statistic", "group_by": "line",
                              "filters": f, "metrics": None, "template_id": "prod.query.raw"})
    url, ps = sent(p)
    check("(h3) ranh gioi 31/12-01/01 van gui factoryPk=DJVN1-13 %r" % ps, ps.get("factoryPk") == "DJVN1-13")
    check("(h3) ranh gioi: from/to khong doi %r" % ps, ps.get("from") == "2026-12-31" and ps.get("to") == "2027-01-01")
    # (h4) template bi hong trung ten cot (params liet ke factoryPk 2 lan) -> van chi gui 1 gia tri, khong loi
    p2 = plan("prod.query.raw", "line", "TMS")
    p2["params"] = list(p2["params"]) + ["factoryPk"]
    url, ps = sent(p2)
    check("(h4) params trung factoryPk 2 lan -> van 1 gia tri dung %r" % ps, ps.get("factoryPk") == "FAC01-6")
    # (h5) factoryPks la bang trong ([]) -> khong crash; dung dieu kien _dw_param_set ([] = "co hieu luc", khac None/chuoi
    # trang) nen van chep sang factoryPk, _to_query_value noi bang rong thanh chuoi rong -> giong het cach he thong xu ly
    # cac tham so list rong khac (linePks...), khong phai loi rieng cua B53b3.
    env({"TMS": {"factoryPks": []}})
    url, ps = sent(plan("prod.query.raw", "line", "TMS"))
    check("(h5) factoryPks=[] -> khop _dw_param_set(True) + factoryPk='' (khong crash) %r" % ps,
          ps.get("factoryPk") == "" and maa._dw_param_set([]) is True)
    # (h6) factoryPks la so am (gia tri la, khong phai ma nha may hop le) -> van gui nguyen theo luat hien co (khong tu loc)
    env({"TMS": {"factoryPks": -1}})
    url, ps = sent(plan("prod.query.raw", "line", "TMS"))
    check("(h6) factoryPks=-1 -> gui nguyen (-1 khong phai None/chuoi trang) %r" % ps, ps.get("factoryPk") == "-1")
    env()


REAL_REQ = mes_gateway.request
REAL_RUN = dw_reader._run


def main():
    mes_gateway.request = BAT.request
    try:
        case_two_factories()
        case_other_templates()
        case_no_factory()
        case_env()
        case_caller()
        case_dw_gate()
        case_mutation()
        case_tester_them()
    finally:
        mes_gateway.request = REAL_REQ
        dw_reader._run = REAL_RUN
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
