# -*- coding: utf-8 -*-
"""KHOAN-E312-A1-WH-SUA-V2 (M2): gr/gi scope type comes from _scope only.

E312 / E554: WhService.execute reads loai_nhap / loai_doi_tac only from the
plan _scope (filters / params / plan). A missing or unknown scope type
raises ktl.CauLoi (wh_hoi_loai, caught by app.py) before any MES fetch --
the question wording is never used to guess the type. A present scope type
filters on that field even when raw_query says the opposite, and the same
plan with raw_query None or with wording gives the same result (E312
raw_query invariance). The inspection view follows the same rule since
KHOAN-E312-SUPPLY-INOUT-SUA-V1: _scope.loai_kiem_tra filters, a missing
scope means the full behaviour (no filter), never a wording guess.

Zero Groq / MES / DB: the service runs against a fake _fetch, the expected
API codes are read from ontology.yaml, never hardcoded here. Sample rows
are hand-written. Run (from Backend): python3 tests/test_e312_a1_wh_scope.py
"""
import asyncio
import io
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "MES_FACTORY_DEFAULT_PARAMS": "{}", "DW_READ_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

from app.adapters import wh_service as wh  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import factory_registry  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


ONT = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
SCOPE_DEF = (ONT.get("khung") or {}).get("pham_vi") or {}


def ont_code(key, value):
    return (SCOPE_DEF[key]["gia_tri"])[value]


PURCHASE = ont_code("loai_nhap", "mua")
PRODUCTION = ont_code("loai_nhap", "san_xuat")
VENDOR = ont_code("loai_doi_tac", "nha_cung_cap")
CUSTOMER = ont_code("loai_doi_tac", "khach_hang")
INTERNAL = ont_code("loai_doi_tac", "noi_bo")
OQC = ont_code("loai_kiem_tra", "oqc")

auth_plan.token_nguoi_hoi = lambda: None
factory_registry.routing_key_bat_buoc = lambda code: code
factory_registry.api_code = lambda code: code

CALLS = []


def gr_doc(partner_type):
    return {"planId": "P1", "grNo": "G1", "material": {"code": "M1", "name": "Mat"},
            "supplier": {"code": "S1", "name": "Sup", "type": {"name": partner_type}},
            "planDate": "2026-10-05", "planQty": 10, "actualQty": 9, "grStatus": {"name": "done"}}


def ins_doc(plan_type, material_type):
    return {"goodReceiptPlan": {"goodReceiptPlanType": plan_type, "grNo": "G1",
                               "material": {"code": "M1", "materialType": {"name": material_type}, "modelCode": "MO1"},
                               "planDate": "2026-10-05"},
            "qty": 5, "ngQty": 1, "sampleQty": 5, "qcResult": {"name": "PASS"}}


async def fake_fetch(factory, path, params, token=None):
    CALLS.append(path)
    if path == "/gr/purchase/search":
        return [gr_doc("VENDOR")]
    if path == "/gr/production/search":
        return [gr_doc("VENDOR")]
    if path == "/gi/shipping/search":
        return [gr_doc("VENDOR"), gr_doc("CUSTOMER"), gr_doc("INTERNAL")]
    if path == "/inspection/search":
        return [ins_doc("PURCHASE", "RAW"), ins_doc("PRODUCTION", "FINISHED GOOD"), ins_doc("PRODUCTION", "RAW")]
    return []


def wh_run(view, group_by, raw_query, scope=None, scope_in="filters"):
    svc = wh.WhService.__new__(wh.WhService)
    svc._fetch = fake_fetch
    plan = {"filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-31"},
            "fixed_params": {"view": view}, "group_by": group_by, "raw_query": raw_query}
    if scope is not None:
        if scope_in == "filters":
            plan["filters"]["_scope"] = scope
        elif scope_in == "params":
            plan["params"] = {"_scope": scope}
        else:
            plan["_scope"] = scope
    return asyncio.new_event_loop().run_until_complete(svc.execute(plan))


def askback(view, group_by, raw_query, scope=None, scope_in="filters"):
    CALLS.clear()
    try:
        rows = wh_run(view, group_by, raw_query, scope, scope_in)
    except ktl.CauLoi as e:
        return e, list(CALLS)
    return None, rows


# (1) Scope present -> filter on the field, wording never wins.
rows = wh_run("gr", ["type"], "nhap kho san xuat", {"loai_nhap": PURCHASE})
check("gr scope PURCHASE beats contradicting wording", {r["type"] for r in rows} == {PURCHASE}, rows)
rows = wh_run("gr", ["type"], "nhap kho mua hang", {"loai_nhap": PRODUCTION})
check("gr scope PRODUCTION beats contradicting wording", {r["type"] for r in rows} == {PRODUCTION}, rows)
rows = wh_run("gi", ["partner_type"], "xuat kho cho nha cung cap", {"loai_doi_tac": CUSTOMER})
check("gi scope CUSTOMER beats contradicting wording", {r["partner_type"] for r in rows} == {CUSTOMER}, rows)
rows = wh_run("gi", ["partner_type"], "xuat kho cho khach hang", {"loai_doi_tac": VENDOR})
check("gi scope VENDOR beats contradicting wording", {r["partner_type"] for r in rows} == {VENDOR}, rows)
rows = wh_run("gi", ["partner_type"], "xuat kho", {"loai_doi_tac": INTERNAL})
check("gi scope INTERNAL", {r["partner_type"] for r in rows} == {INTERNAL}, rows)
rows = wh_run("gr", ["type"], "nhap kho", {"loai_nhap": PURCHASE}, scope_in="params")
check("gr scope in params works", {r["type"] for r in rows} == {PURCHASE}, rows)
rows = wh_run("gi", ["partner_type"], "xuat kho", {"loai_doi_tac": VENDOR}, scope_in="plan")
check("gi scope at plan top level works", {r["partner_type"] for r in rows} == {VENDOR}, rows)

# (2) Scope missing -> ask back (CauLoi), no MES fetch, never guessed.
err, calls = askback("gr", ["type"], "nhap kho mua hang")
check("gr no scope asks back", isinstance(err, ktl.CauLoi) and err.ly_do == "thieu_loai_nhap", err)
check("gr no scope fetches nothing", calls == [], calls)
check("gr ask-back sentences vi/en/ko non-empty",
      bool(err) and all(err.cau(lg).strip() for lg in ("vi", "en", "ko")),
      [err.cau(lg) for lg in ("vi", "en", "ko")] if err else None)
check("gr ask-back ko differs from vi/en", bool(err) and err.cau("ko") not in (err.cau("vi"), err.cau("en")),
      err.cau("ko") if err else None)
err, calls = askback("gi", ["partner_type"], "xuat kho cho khach hang")
check("gi no scope asks back", isinstance(err, ktl.CauLoi) and err.ly_do == "thieu_loai_doi_tac", err)
check("gi no scope fetches nothing", calls == [], calls)
check("gi ask-back sentences vi/en/ko non-empty",
      bool(err) and all(err.cau(lg).strip() for lg in ("vi", "en", "ko")),
      [err.cau(lg) for lg in ("vi", "en", "ko")] if err else None)
err, calls = askback("gr", ["type"], "nhap kho", {"loai_nhap": "FOO"})
check("gr unknown scope value asks back", isinstance(err, ktl.CauLoi) and calls == [], (err, calls))
err, calls = askback("gi", ["partner_type"], "xuat kho", {"loai_doi_tac": "vendor"})
check("gi lowercase scope value asks back", isinstance(err, ktl.CauLoi) and calls == [], (err, calls))

# (3) raw_query invariance: None vs wording -> the same ask-back.
err_none, _ = askback("gr", ["type"], None)
err_word, _ = askback("gr", ["type"], "nhap kho mua hang")
check("gr raw None vs wording: same ask-back",
      isinstance(err_none, ktl.CauLoi) and isinstance(err_word, ktl.CauLoi)
      and err_none.cau("vi") == err_word.cau("vi") and err_none.ly_do == err_word.ly_do,
      (err_none, err_word))
err_none, _ = askback("gi", ["partner_type"], None)
err_word, _ = askback("gi", ["partner_type"], "xuat kho cho khach hang")
check("gi raw None vs wording: same ask-back",
      isinstance(err_none, ktl.CauLoi) and isinstance(err_word, ktl.CauLoi)
      and err_none.cau("vi") == err_word.cau("vi") and err_none.ly_do == err_word.ly_do,
      (err_none, err_word))

# Inspection follows the same scope-only rule: scope filters even when the
# wording says the opposite; a missing scope returns every type (the fake
# inspection feed holds one IQC, one PQC and one OQC row); None vs wording
# gives the same full result.
rows = wh_run("inspection", ["qc_type"], "kiem tra", {"loai_kiem_tra": OQC})
check("inspection scope OQC unchanged", {r["qc_type"] for r in rows} == {OQC}, rows)
rows = wh_run("inspection", ["qc_type"], "ket qua IQC", {"loai_kiem_tra": "PQC"})
check("inspection scope PQC beats contradicting wording", {r["qc_type"] for r in rows} == {"PQC"}, rows)
rows = wh_run("inspection", ["qc_type"], "ket qua IQC")
check("inspection no scope returns all types", {r["qc_type"] for r in rows} == {"IQC", "PQC", "OQC"}, rows)
rows_none = wh_run("inspection", ["qc_type"], None)
check("inspection raw None vs wording: same full result", {r["qc_type"] for r in rows_none} == {"IQC", "PQC", "OQC"} and rows_none == rows, (rows_none, rows))

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
