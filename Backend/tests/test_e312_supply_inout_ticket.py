# -*- coding: utf-8 -*-
"""E312 — the stock-movement report is chosen by the ticket, not the wording.

(A) DecisionEngine: a frame metric the stock template does not provide
(closingQty) reaches the new supply.stock_inout.default template
(fixed_params view=inout); a stock metric, the ton_kho frame metric, or no
metric at all still reaches supply.stock.default (view=stock).
(B) SupplyService.execute: the inout ticket takes the single
stock-closing-report (movement columns, 1 fetch); the stock ticket takes
the three stock reports; the same inout ticket with a different raw_query
(including the English example below, which appears in none of the
scoring sets) gives the same report and figures.
(C) WhService inspection follows the same scope-only rule: a present
_scope.loai_kiem_tra filters even when the wording says the opposite; a
missing scope returns every type; None vs wording gives the same result.

Run: python tests/test_e312_supply_inout_ticket.py (from Backend).
No Groq / MES / DB: mes_gateway.request is stubbed, the wh fetch is fake.
"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "MES_FACTORY_DEFAULT_PARAMS": "{}", "DW_READ_ENABLED": "false"})

import logging  # noqa: E402
logging.disable(logging.CRITICAL)

from app.adapters import auth_plan, data_notes, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402
from app.planner import factory_registry  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

from _khai_auth import chay_khai, ctx_tu_auth, hai_ca_v5  # noqa: E402


fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


def decide(frame_metrics):
    return DecisionEngine().decide({"raw_query": "nhập xuất tồn kho tháng 8/2026", "entity": "inventory",
                                     "_from_schema": True,
                                     "params": {"from": "2026-08-01", "to": "2026-08-31", "factoryCode": "TMS",
                                                "_frame_metrics": frame_metrics}})


# (A) the ticket's frame metric picks the template.
d = decide(["closingQty"])
check("(A) frame [closingQty] -> supply.stock_inout.default, view inout",
      d.get("template_id") == "supply.stock_inout.default" and (d.get("fixed_params") or {}).get("view") == "inout", d)
d = decide(["stock_qty"])
check("(A) frame [stock_qty] -> supply.stock.default, view stock",
      d.get("template_id") == "supply.stock.default" and (d.get("fixed_params") or {}).get("view") == "stock", d)
d = decide(["ton_kho"])
check("(A) frame [ton_kho] -> supply.stock.default, view stock",
      d.get("template_id") == "supply.stock.default" and (d.get("fixed_params") or {}).get("view") == "stock", d)
d = decide([])
check("(A) frame [] -> supply.stock.default, view stock",
      d.get("template_id") == "supply.stock.default" and (d.get("fixed_params") or {}).get("view") == "stock", d)


BASES = {k: "http://mes-prod.gia" for k in ("TMS",)}


class Mes:
    fetches = []

    @classmethod
    def reset(cls):
        cls.fetches = []

    async def request(self, method, url, params=None, **kw):
        path = url.split("/api/rest/v1", 1)[-1]
        self.fetches.append((path, dict(params or {})))
        if path == "/stock-closing-report/search":
            rows = [{"material": {"code": "A1", "name": "Api 1"}, "monthStartQty": 1,
                     "grToWH": 10, "giToLine": 4, "currentQty": 7, "closingQty": 7}]
        elif path == "/line-stock-report/search":
            rows = [{"material": {"code": "A1", "name": "Api 1"}, "currentQty": 3}]
        elif path == "/supplier-stock-report/search":
            rows = [{"material": {"code": "A1", "name": "Api 1"}, "currentQty": 2}]
        else:
            rows = []
        return mes_gateway.CachedResponse(200, json.dumps({"data": rows}))


MES = Mes()
REAL_REQUEST = mes_gateway.request
mes_gateway.request = MES.request


def splan(view="stock", raw="", month="2026-08"):
    filters = {"factoryCode": "TMS", "from": month + "-01", "to": month + "-28"}
    return {"filters": filters, "fixed_params": {"view": view}, "raw_query": raw}


def run(p):
    MES.reset()
    data_notes.begin()
    out = chay_khai(ss.SupplyService().execute(p), ctx=ctx_tu_auth(p.get("auth")))
    return out, [p for p, _q in MES.fetches]


EXAMPLE_EN = "show opening, receipts, issues and closing stock for August 2026"


def main():
    three = sorted(["/stock-closing-report/search", "/line-stock-report/search",
                     "/supplier-stock-report/search"])
    # (B) the inout ticket takes the single movement report.
    out, fetches = run(splan(view="inout", raw=EXAMPLE_EN))
    check("(B) inout ticket -> 1 closing report (%s)" % (fetches,), fetches == ["/stock-closing-report/search"], fetches)
    check("(B) inout ticket -> movement columns, no stock columns (%r)" % (out,),
          out and "grToWH" in out[0] and out[0]["grToWH"] == 10 and out[0]["closingQty"] == 7
          and "factory_stock_qty" not in out[0], out)
    # (B) the plain stock ticket still takes the three stock reports.
    out, fetches = run(splan(view="stock", raw="tồn kho tháng 8/2026"))
    check("(B) stock ticket -> 3 stock reports (%s)" % (fetches,), sorted(fetches) == three, fetches)
    check("(B) stock ticket -> stock columns, no movement columns (%r)" % (out,),
          out and "factory_stock_qty" in out[0] and "grToWH" not in out[0], out)
    # (B) raw invariance: the same inout ticket, another wording, same report.
    outs = []
    for raw in (EXAMPLE_EN, "", "tồn kho tháng 8/2026"):
        o, f = run(splan(view="inout", raw=raw))
        outs.append((o, f))
    check("(B) inout raw x3: same report", outs[0][1] == outs[1][1] == outs[2][1] == ["/stock-closing-report/search"], outs)
    check("(B) inout raw x3: same figures", outs[0][0] == outs[1][0] == outs[2][0], outs)


# (C) wh inspection: scope only.
def ins_doc(plan_type, material_type):
    return {"goodReceiptPlan": {"goodReceiptPlanType": plan_type, "grNo": "G1",
                                "material": {"code": "M1", "materialType": {"name": material_type}, "modelCode": "MO1"},
                                "planDate": "2026-10-05"},
            "qty": 5, "ngQty": 1, "sampleQty": 5, "qcResult": {"name": "PASS"}}


async def fake_fetch(factory, path, params, token=None):
    if path == "/inspection/search":
        return [ins_doc("PURCHASE", "RAW"), ins_doc("PRODUCTION", "FINISHED GOOD"), ins_doc("PRODUCTION", "RAW")]
    return []


def wh_run(raw_query, scope=None):
    svc = wh.WhService.__new__(wh.WhService)
    svc._fetch = fake_fetch
    plan = {"filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-31"},
            "fixed_params": {"view": "inspection"}, "group_by": ["qc_type"], "raw_query": raw_query}
    if scope is not None:
        plan["filters"]["_scope"] = scope
    return asyncio.new_event_loop().run_until_complete(svc.execute(plan))


def main_wh():
    # Stubs live only inside the wh part: hai_ca_v5 below needs the real routing.
    _tok = auth_plan.token_nguoi_hoi
    _rk = factory_registry.routing_key_bat_buoc
    _ac = factory_registry.api_code
    auth_plan.token_nguoi_hoi = lambda: None
    factory_registry.routing_key_bat_buoc = lambda code: code
    factory_registry.api_code = lambda code: code
    try:
        rows = wh_run("ket qua IQC", {"loai_kiem_tra": "PQC"})
        check("(C) wh scope PQC beats contradicting wording", {r["qc_type"] for r in rows} == {"PQC"}, rows)
        # E734 T: 1B-G6b — _scope wins; the wording regex is only the
        # fallback when the frame is off (wh_service.py:499-501,
        # 544-551; GS-QUYET-0411:132). 'ket qua IQC' with no scope
        # therefore filters to IQC only, while raw None matches no
        # regex and returns all types.
        rows = wh_run("ket qua IQC")
        check("(C) wh no scope + IQC wording -> IQC only (regex fallback)", {r["qc_type"] for r in rows} == {"IQC"}, rows)
        rows_none = wh_run(None)
        check("(C) wh raw None -> all types (no wording, no regex match)", {r["qc_type"] for r in rows_none} == {"IQC", "PQC", "OQC"}, rows_none)
        check("(C) wh raw None differs from IQC wording", rows_none != rows, (rows_none, rows))
    finally:
        auth_plan.token_nguoi_hoi = _tok
        factory_registry.routing_key_bat_buoc = _rk
        factory_registry.api_code = _ac


try:
    main()
    main_wh()
finally:
    mes_gateway.request = REAL_REQUEST

# BAI 54 v5: two mandatory cases of the suite.
for _t, _ok, _info in hai_ca_v5('supply'):
    check(_t, _ok)
print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
