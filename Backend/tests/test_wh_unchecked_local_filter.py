# -*- coding: utf-8 -*-
"""KHOAN-LOC-CHUA-KIEM-V2 (GS E253, following E249 (3)): a wh view whose
normalized rows carry the field for a plan filter key filters the rows
LOCALLY on that field before grouping and keeps the field in the output
dimensions, so the answer phase verifies the filter against a real column
("matched" -> figures plus the direct-filter note) instead of reporting
it unverified.

Expectations come from the brief (chat-that #3174), not from product
tables: the fake /inspection/search ignores the filter parameter and
returns rows of several models; only the typed model's rows may be
counted, rows of other models and rows with an empty model are dropped,
and the result carries the model column. A view with no mapping for the
filter key (pm with modelCode) keeps the V1 behaviour, and a plan with
no filter key returns exactly the unfiltered figures.

Run: python tests/test_wh_unchecked_local_filter.py (from Backend).
"""
import asyncio
import contextlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-mhm-p4p5", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokMhmP4P5-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://mhm:x@127.0.0.1:1/khong_co"})

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if cond:
        print("  OK: %s" % name)
    else:
        fails += 1
        print("  SAI: %s %s" % (name, info))


def run(coro):
    from app.adapters import auth_plan
    dich_vu = getattr(auth_plan, "dich_vu", None)
    ctx = dich_vu("kiem_thu: test_wh_unchecked_local_filter goi thang adapter") if dich_vu else contextlib.nullcontext()
    with ctx:
        return asyncio.run(coro)


def ins_row(model, qty, plan_date, mat_code="MAT1"):
    return {"goodReceiptPlan": {"goodReceiptPlanType": "PRODUCTION", "grNo": "GR-%s" % mat_code,
                                "planDate": plan_date,
                                "material": {"code": mat_code, "modelCode": model,
                                             "materialType": {"name": "RAW MATERIAL"}}},
            "qty": qty, "ngQty": 0, "sampleQty": 0, "qcResult": {"name": "PASS"}}


INS_ROWS = [ins_row("CMP", 100, "2026-06-23"), ins_row("CMP", 50, "2026-07-01"),
            ins_row("XYZ", 777, "2026-06-24"), ins_row("", 555, "2026-06-25")]


def pm_row(eq_code):
    return {"pmNo": "PM-%s" % eq_code, "pmplanDate": "2026-06-10", "actualPMDate": "2026-06-09",
            "approvalStatus": {"name": "APPROVED"},
            "maintenanceEquipment": {"equipmentID": {"code": eq_code, "name": eq_code},
                                     "pmSchedule": {"pmType": {"name": "TYPE1"}, "pmCycle": {"name": "M1"}}}}


def gr_row(mat_code, plan_qty):
    return {"planId": "P-%s" % mat_code, "grNo": "GRN-%s" % mat_code, "planDate": "2026-06-15",
            "planQty": plan_qty, "actualQty": plan_qty, "grStatus": {"name": "DONE"},
            "material": {"code": mat_code, "name": mat_code}, "supplier": {"code": "SUP1", "name": "SUP1"}}


def make_service(raw_by_path):
    from app.adapters import wh_service
    svc = wh_service.WhService()

    async def fake_fetch(factory, path, params, token=None):
        return [dict(r) for r in raw_by_path.get(path, [])]

    svc._fetch = fake_fetch
    return svc


def plan(view, extra_filters=None, raw_query="", scope=None):
    filters = {"factoryCode": "TMS", "from": "2026-06-23", "to": "2026-11-13"}
    filters.update(extra_filters or {})
    if scope is not None:
        # Frame scope as the planner carries it (filters _scope).
        filters["_scope"] = scope
    return {"adapter": "wh", "filters": filters, "fixed_params": {"view": view},
            "group_by": [], "raw_query": raw_query}


def main():
    from app import app as appmod
    from app.adapters import mes_catalog, wh_service

    fields = getattr(wh_service, "_local_filter_fields", None)
    check("mapping helper exists", fields is not None)
    if fields is None:
        return
    check("mapping: inspection maps modelCode -> model and materialCode -> material",
          fields("inspection") == {"modelCode": "model", "materialCode": "material"}, str(fields("inspection")))
    check("mapping: pm has no modelCode entry", "modelCode" not in fields("pm"), str(fields("pm")))
    check("mapping: an unknown view has no entries", fields("nope") == {}, str(fields("nope")))

    svc = make_service({"/inspection/search": INS_ROWS})

    # #3174: the API ignores the parameter; only CMP rows may be counted.
    res = run(svc.execute(plan("inspection", {"modelCode": "CMP"}, "Ket qua PQC TMS 23/06-13/11 model CMP")))
    check("#3174: every result row carries the model column = CMP",
          bool(res) and all(r.get("model") == "CMP" for r in res), str(res))
    check("#3174: the counted qty is the CMP total only (100 + 50)",
          sum(r.get("qty") or 0 for r in res) == 150, str(res))
    check("#3174: the other model's figure (777) appears nowhere",
          all(r.get("qty") != 777 for r in res), str(res))
    check("#3174: the empty-model figure (555) appears nowhere",
          all(r.get("qty") != 555 for r in res), str(res))
    check("#3174: the answer-phase row check now reports matched (direct note, not unverified)",
          appmod._unchecked_filter_status(res, "CMP", mes_catalog.response_columns("modelCode")) == "matched",
          str(res))

    # Filter value normalisation: lower case / spaces still match.
    res = run(svc.execute(plan("inspection", {"modelCode": " cmp "})))
    check("normalisation: filter ' cmp ' keeps the CMP rows only",
          bool(res) and all(r.get("model") == "CMP" for r in res) and sum(r.get("qty") or 0 for r in res) == 150, str(res))

    # All rows foreign -> empty result (the answer phase gives no-data).
    svc_foreign = make_service({"/inspection/search": [ins_row("XYZ", 777, "2026-06-24"), ins_row("", 555, "2026-06-25")]})
    res = run(svc_foreign.execute(plan("inspection", {"modelCode": "CMP"})))
    check("all foreign rows: the result is empty (unchecked_filter_no_data path)", res == [], str(res))

    # No filter key -> the unfiltered figures of the root, no model column.
    res = run(svc.execute(plan("inspection")))
    by_month = {r.get("month"): r for r in res}
    check("no filter: June keeps every row (100 + 777 + 555 = 1432, 3 checks)",
          by_month.get("2026-06", {}).get("qty") == 1432 and by_month.get("2026-06", {}).get("checks") == 3, str(res))
    check("no filter: July keeps the CMP row (50, 1 check)",
          by_month.get("2026-07", {}).get("qty") == 50 and by_month.get("2026-07", {}).get("checks") == 1, str(res))
    check("no filter: no model column is added", all("model" not in r for r in res), str(res))

    # A view with no mapping for the key (pm + modelCode) keeps V1 behaviour.
    svc_pm = make_service({"/pm-result/search": [pm_row("EQ1"), pm_row("EQ2")]})
    res_pm_filter = run(svc_pm.execute(plan("pm", {"modelCode": "CMP"})))
    res_pm_plain = run(svc_pm.execute(plan("pm")))
    check("pm + modelCode: result identical to the no-filter result (V1 path)",
          res_pm_filter == res_pm_plain, "%s vs %s" % (res_pm_filter, res_pm_plain))
    check("pm + modelCode: no model column and no row dropped",
          all("model" not in r for r in res_pm_filter) and sum(r.get("planned") or 0 for r in res_pm_filter) == 2,
          str(res_pm_filter))

    # gr view: materialCode maps to the material field of gr rows. The
    # fake gr rows come from the purchase search, so the plan carries
    # the frame scope loai_nhap PURCHASE as a real ticket would; without
    # it the gr view asks back (wh_hoi_loai, E312-A1) before any fetch.
    svc_gr = make_service({"/gr/purchase/search": [gr_row("MAT-A", 10), gr_row("MAT-B", 20)],
                           "/gr/production/search": []})
    res = run(svc_gr.execute(plan("gr", {"materialCode": "MAT-A"}, scope={"loai_nhap": "PURCHASE"})))
    check("gr + materialCode: only MAT-A rows are counted and the material column is kept",
          bool(res) and all(r.get("material") == "MAT-A" for r in res)
          and sum(r.get("plan_qty") or 0 for r in res) == 10, str(res))


if __name__ == "__main__":
    main()
    print("test_wh_unchecked_local_filter: DAT — 0 loi / %d ca" % total if fails == 0
          else "test_wh_unchecked_local_filter: HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1 if fails else 0)
