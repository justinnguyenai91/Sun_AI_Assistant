# -*- coding: utf-8 -*-
"""MUSE-1B-G6b: the cleaned frame drives scope and name/code display.

Zero Groq / MES / DB / Redis: the warehouse service runs against a fake
_fetch, the frame functions run against the real ontology.yaml, and the
expected API codes are read from that ontology, never hardcoded here.
Run (from Backend): python3 tests/test_g6b_frame_scope_display.py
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

from app.planner import tool_selector as ts  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.planner.planner import apply_display_columns  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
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


# --- frame_scope_params -------------------------------------------------
frame = {"pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua"}},
         "hien_thi": {"ten_ma": "ten"}}
check("scope_purchase_for_nhap_kho", ts.frame_scope_params(frame, "nhap_kho").get("_scope") == {"loai_nhap": ont_code("loai_nhap", "mua")},
      ts.frame_scope_params(frame, "nhap_kho"))
check("scope_tool_mismatch_drops_key", "_scope" not in ts.frame_scope_params(frame, "xuat_kho"),
      ts.frame_scope_params(frame, "xuat_kho"))
check("scope_null_ontology_value_dropped",
      "_scope" not in ts.frame_scope_params({"pham_vi": {"ca": {"gia_tri": "ca_ngay"}}}, "san_luong"))
check("scope_absent_frame_no_key", "_scope" not in ts.frame_scope_params({}, "nhap_kho"))
check("display_ten_from_frame", ts.frame_scope_params(frame, "nhap_kho").get("_display") == {"name_code": "ten"})
check("display_invalid_mode_dropped", "_display" not in ts.frame_scope_params({"hien_thi": {"ten_ma": "both"}}, "nhap_kho"))
plan = ts.to_semantic_plan({"tool": "nhap_kho", "entity": "goods_receipt", "args": {"factory": "FAC01"}, "khung": frame}, "nhap kho")
check("semantic_plan_carries_scope", plan["params"].get("_scope") == {"loai_nhap": ont_code("loai_nhap", "mua")}, plan["params"])
check("semantic_plan_carries_display", plan["params"].get("_display") == {"name_code": "ten"}, plan["params"])
# --- warehouse service reads _scope ------------------------------------
auth_plan.token_nguoi_hoi = lambda: None
factory_registry.routing_key_bat_buoc = lambda code: code
factory_registry.api_code = lambda code: code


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
    if path == "/gr/purchase/search":
        return [gr_doc("VENDOR")]
    if path == "/gr/production/search":
        return [gr_doc("VENDOR")]
    if path == "/gi/shipping/search":
        return [gr_doc("VENDOR"), gr_doc("CUSTOMER"), gr_doc("INTERNAL")]
    if path == "/inspection/search":
        return [ins_doc("PURCHASE", "RAW"), ins_doc("PRODUCTION", "FINISHED GOOD"), ins_doc("PRODUCTION", "RAW")]
    return []


def wh_run(view, group_by, raw_query, scope=None):
    svc = wh.WhService.__new__(wh.WhService)
    svc._fetch = fake_fetch
    plan = {"filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-31"},
            "fixed_params": {"view": view}, "group_by": group_by, "raw_query": raw_query}
    if scope is not None:
        plan["filters"]["_scope"] = scope
    return asyncio.new_event_loop().run_until_complete(svc.execute(plan))


rows = wh_run("gr", ["type"], "nhap kho", {"loai_nhap": ont_code("loai_nhap", "mua")})
check("wh_scope_without_wording", {r["type"] for r in rows} == {ont_code("loai_nhap", "mua")}, rows)
rows = wh_run("gr", ["type"], "nhap kho mua hang", {"loai_nhap": ont_code("loai_nhap", "san_xuat")})
check("wh_scope_beats_contradicting_wording", {r["type"] for r in rows} == {ont_code("loai_nhap", "san_xuat")}, rows)
rows = wh_run("gi", ["partner_type"], "xuat kho", {"loai_doi_tac": ont_code("loai_doi_tac", "khach_hang")})
check("wh_scope_partner_type", {r["partner_type"] for r in rows} == {ont_code("loai_doi_tac", "khach_hang")}, rows)
rows = wh_run("inspection", ["qc_type"], "kiem tra", {"loai_kiem_tra": ont_code("loai_kiem_tra", "oqc")})
check("wh_scope_qc_type", {r["qc_type"] for r in rows} == {ont_code("loai_kiem_tra", "oqc")}, rows)
# E312-A1: a gr/gi plan with no scope now asks back (wh_hoi_loai, see
# test_e312_a1_wh_scope.py) instead of guessing from the wording, so
# these cases carry the frame scope as a real ticket would; the wording
# is ignored and the type filter result is what is checked.
rows = wh_run("gr", ["type"], "nhap kho mua hang", {"loai_nhap": ont_code("loai_nhap", "mua")})
check("wh_scope_purchase_wording_ignored", {r["type"] for r in rows} == {ont_code("loai_nhap", "mua")}, rows)
rows = wh_run("gi", ["partner_type"], "xuat kho cho khach hang", {"loai_doi_tac": ont_code("loai_doi_tac", "khach_hang")})
check("wh_scope_partner_wording_ignored", {r["partner_type"] for r in rows} == {ont_code("loai_doi_tac", "khach_hang")}, rows)
# --- one shared display helper -----------------------------------------
partner_rows = [{"partner": "S1", "partner_name": "Sup A", "docs": 2},
                {"partner": "S2", "partner_name": "Sup B", "docs": 1}]
out = apply_display_columns(partner_rows, {"name_code": "ten"})
check("display_ten_hides_code", all("partner" not in r and r["partner_name"] for r in out), out)
check("display_input_not_mutated", all("partner" in r for r in partner_rows), partner_rows)
missing = [{"partner": "S1", "partner_name": "Sup A"}, {"partner": "S2", "partner_name": ""}]
out = apply_display_columns(missing, {"name_code": "ten"})
check("display_ten_missing_name_keeps_code", all("partner" in r and "partner_name" in r for r in out), out)
absent = [{"partner": "S1", "partner_name": "Sup A"}, {"partner": "S2"}]
out = apply_display_columns(absent, {"name_code": "ten"})
check("display_ten_absent_name_keeps_code", all("partner" in r for r in out), out)
out = apply_display_columns(partner_rows, {"name_code": "ma"})
check("display_ma_hides_name", all("partner_name" not in r and r["partner"] for r in out), out)
out = apply_display_columns(partner_rows, {"name_code": "ca_hai"})
check("display_both_unchanged", out == partner_rows, out)
out = apply_display_columns(partner_rows, None)
check("display_absent_unchanged", out == partner_rows, out)
material_rows = [{"material_code": "M1", "material_name": "Mat A"}, {"material_code": "M2", "material_name": "Mat B"}]
out = apply_display_columns(material_rows, {"name_code": "ten"})
check("display_material_code_pair", all("material_code" not in r for r in out), out)
equipment_rows = [{"equipment": "E1", "equipment_name": "Machine A"}]
out = apply_display_columns(equipment_rows, {"name_code": "ma"})
check("display_equipment_name_pair", all("equipment_name" not in r for r in out), out)

# --- follow-up inheritance ---------------------------------------------
prev_frame = {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}, "tool": "nhap_kho"}
turn2 = hieu_cau.kiem_khung({"tool": "nhap_kho", "args": {}, "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": True}}, "con DJVN?", {}, prev_frame)
params2 = ts.frame_scope_params(turn2, "nhap_kho")
check("followup_inherits_scope_and_display", params2 == {"_scope": {"loai_nhap": ont_code("loai_nhap", "mua")}, "_display": {"name_code": "ten"}}, params2)
turn2_new = hieu_cau.kiem_khung({"tool": "nhap_kho", "args": {}, "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": True, "pham_vi": {"loai_nhap": {"gia_tri": "san_xuat", "nguyen_van": "san xuat"}}}}, "nhap kho san xuat", {}, prev_frame)
check("followup_new_value_wins", ts.frame_scope_params(turn2_new, "nhap_kho").get("_scope") == {"loai_nhap": ont_code("loai_nhap", "san_xuat")}, turn2_new)
turn2_plain = hieu_cau.kiem_khung({"tool": "nhap_kho", "args": {}, "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": False}}, "con DJVN?", {}, prev_frame)
check("no_followup_no_inheritance", ts.frame_scope_params(turn2_plain, "nhap_kho") == {}, turn2_plain)
turn2_switch = hieu_cau.kiem_khung({"tool": "xuat_kho", "args": {}, "khung": {"loai_cau": "data", "tham_chieu_cau_truoc": True}}, "con DJVN?", {}, prev_frame)
params_switch = ts.frame_scope_params(turn2_switch, "xuat_kho")
check("followup_tool_switch_scope_dropped_display_kept", params_switch == {"_display": {"name_code": "ten"}}, params_switch)

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
