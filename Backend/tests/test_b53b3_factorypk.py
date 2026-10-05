# -*- coding: utf-8 -*-
"""B53b3 — lenh productionOrder gui factoryPk (templates.yaml khai params `factoryPk`, env chi co `factoryPks`).

Chay ApiDataAdapter.execute + QueryBuilder THAT; chi thay mes_gateway.request (bat url + params gui MES):
  (a) prod.query.raw / prod.stat.line / prod.achievement.month: TMS -> factoryPk=FAC01-6, DJVN -> DJVN1-13, dung base URL
  (b) template chi khai factoryPks (quality.defect_rate.line, prod.result.actual.daily) -> khong them factoryPk;
      template map factoryPks -> factoryPk (prod.plan.daily) -> mot gia tri, khong doi
  (c) khong co nha may -> khong gan pk (khong roi ve FAC01 / TMS)
  (d) env MES_FACTORY_DEFAULT_PARAMS thieu / JSON hong / factoryPks rong, trang, NBSP, None -> khong gui; 0 / list /
      ZWSP -> gui dung dieu kien _apply_fixed_and_mapped (None / chuoi trang moi bo)
  (e) nguoi goi dat factoryPk rieng -> giu; factoryPk rong -> lay factoryPks
  (f) cong kho lenh SX (B09d2) khong doi: factoryPk khong phai tham so pham vi -> T8 dong van doc kho
  (g) dot bien: bo dong chep factoryPk -> ca (a) phai hong
Chay:  python tests/test_b53b3_factorypk.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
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


def sent(p, mod=maa):
    """(url, params) cua lan goi MES duy nhat."""
    BAT.calls.clear()
    data_notes.begin()
    asyncio.run(mod.ApiDataAdapter().execute(p))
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
    for tid, gb in PO_TPLS:
        url, ps = sent(plan(tid, gb, None))
        check("(c) %s khong nha may -> khong pk %r" % (tid, ps), "factoryPk" not in ps and "factoryPks" not in ps)
        check("(c) %s khong roi ve base TMS/DJVN %r" % (tid, url),
              bool(url) and not url.startswith(H.PROD_TMS) and not url.startswith(H.PROD_DJVN))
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
