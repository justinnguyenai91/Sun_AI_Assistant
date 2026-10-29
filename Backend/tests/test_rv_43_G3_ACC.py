# -*- coding: utf-8 -*-
"""Cross-review probes for MUSE-43-G3-ACC (reviewer M2, lane MUSE-R-43-G3-ACC).

Extra section-8 probes in the SAME classes the article acceptance suite
covers, using fixture names and catalogue endpoints the article suite does
not list. They are NOT counted as errors of the article suite in REVIEW.md:
the article brief required only the listed cases, not an exhaustive
enumeration of every fixture name or catalogue endpoint. Their status is:
  - RED on the pre-G3 tree in this package (the same status as the article
    acceptance suite itself, 32/34 red) because no G3 code exists yet.
  - GREEN on an independent minimal section-8 reference built in /tmp
    during the review (it also passes the article suite's unit and
    ratchet cases), which shows the probed classes generalise and are
    not per-value patches.
Expectations are hand-written from tests/fixtures/kg_gia_43_g3.json and
from kem/api-danh-muc-tu-nhat-ky.md (endpoint paths only), never derived
by calling the code under test, and no product table or regex is copied.

Run (from Backend): python3 tests/test_rv_43_G3_ACC.py
"""
import asyncio
import copy
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


with open(os.path.join(HERE, "fixtures", "kg_gia_43_g3.json"), encoding="utf-8") as _f:
    INDEXES = json.load(_f)

try:
    from app.planner import node_filters
    TO_FILTERS = node_filters.to_filters
    NF_ERR = None
except Exception as e:  # noqa: BLE001
    TO_FILTERS, NF_ERR = None, "%s: %s" % (type(e).__name__, e)

try:
    from app.adapters import mes_catalog
    LOOKUP_CODE = mes_catalog.lookup_code
    MC_ERR = None
except Exception as e:  # noqa: BLE001
    LOOKUP_CODE, MC_ERR = None, "%s: %s" % (type(e).__name__, e)

import _mhm_p4p5_lib as L  # noqa: E402
from _mhm_p4p5_lib import LLM, appmod, hoi  # noqa: E402
from _khai_auth import chay_khai  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.planner import thuc_the  # noqa: E402

CFG = {"loc_theo_cap": {"line": "lineCode", "equipment_id": "equipmentCode", "process": "processCode",
                        "work_station": "stationCode", "stock": "stockCode", "zone": "zoneCode",
                        "bin": "binCode", "model": "modelCode", "material_master": "materialCode"}}


def _leaf(t, i, c):
    return {"node_type": t, "node_id": i, "code": c}


def _res(nv, t, i, c, leaves):
    return {"nguyen_van": nv, "node_type": t, "node_id": i, "code": c, "leaves": leaves}


def tf(label, result, expect_ma_go):
    if TO_FILTERS is None:
        check(label + " [node_filters module missing: %s]" % NF_ERR, False)
        return
    try:
        out = TO_FILTERS(result, copy.deepcopy(CFG))
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))
        return
    check(label, isinstance(out, dict) and out.get("ma_go") == expect_ma_go, out)


tf("rv to_filters: process leaf -> ma_go by cfg key",
   {"resolved": [_res("Process A", "process", 110, "PR-A", [_leaf("process", 110, "PR-A")])], "ambiguous": [], "not_found": []},
   {"PR-A": "processCode"})
tf("rv to_filters: work_station leaf -> ma_go by cfg key",
   {"resolved": [_res("Station A1", "work_station", 201, "WS-A1", [_leaf("work_station", 201, "WS-A1")])], "ambiguous": [], "not_found": []},
   {"WS-A1": "stationCode"})
tf("rv to_filters: equipment_code leaves via phan_loai -> every leaf equipment_id code",
   {"resolved": [_res("Air Leak Tester", "equipment_code", 411, "ALT",
                      [_leaf("equipment_id", 301, "AL-01"), _leaf("equipment_id", 302, "AL-02")])], "ambiguous": [], "not_found": []},
   {"AL-01": "equipmentCode", "AL-02": "equipmentCode"})
tf("rv to_filters: zone B -> ma_go by cfg key",
   {"resolved": [_res("Zone B", "zone", 612, "Z-B", [_leaf("bin", 623, "B01-01")])], "ambiguous": [], "not_found": []},
   {"Z-B": "zoneCode"})
tf("rv to_filters: bin B01-01 -> ma_go by cfg key",
   {"resolved": [_res("B01-01", "bin", 623, "B01-01", [_leaf("bin", 623, "B01-01")])], "ambiguous": [], "not_found": []},
   {"B01-01": "binCode"})
tf("rv to_filters: DJVN stock -> ma_go by cfg key",
   {"resolved": [_res("DJVN Warehouse", "stock", 651, "WH-DJ", [_leaf("bin", 671, "D01-01")])], "ambiguous": [], "not_found": []},
   {"WH-DJ": "stockCode"})
CAT_CALLS = []
CAT_ITEMS = {}


async def _fake_gateway(method, url, **kw):
    params = dict(kw.get("params") or {})
    code = str(params.get("code") or "")
    CAT_CALLS.append({"method": method, "url": str(url), "params": params,
                      "headers": dict(kw.get("headers") or {})})
    items = CAT_ITEMS.get(code, [])
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": items, "totalElements": len(items)}}))


mes_gateway.request = _fake_gateway


def run_lookup(factory, code, node_type=None):
    async def _call():
        r = LOOKUP_CODE(factory, code, node_type) if node_type is not None else LOOKUP_CODE(factory, code)
        if asyncio.iscoroutine(r):
            r = await r
        return r
    return chay_khai(_call, token="token-mes-test-tang1-gia")


def cat_case(label, code, node_type, items, expect_url_part):
    if LOOKUP_CODE is None:
        check(label + " [mes_catalog module missing: %s]" % MC_ERR, False)
        return
    CAT_ITEMS.clear()
    CAT_ITEMS[code] = items
    del CAT_CALLS[:]
    try:
        rows = run_lookup("FAC01", code, node_type)
        rows = rows if isinstance(rows, list) else ([rows] if isinstance(rows, dict) and rows.get("code") else [])
        ok = [r.get("code") for r in rows] == [code] and len(CAT_CALLS) == 1 and expect_url_part in CAT_CALLS[0]["url"]
        check(label, ok, {"rows": rows, "calls": CAT_CALLS})
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))


cat_case("rv mes_catalog: work_station lookup hits the workstation endpoint",
         "WS-99", "work_station", [{"code": "WS-99", "name": "New Station"}], "/operation/workstation/search-v2")
cat_case("rv mes_catalog: stock lookup hits the stock endpoint",
         "WH-99", "stock", [{"code": "WH-99", "name": "New Warehouse"}], "/stock-management/stock/search-v2")
cat_case("rv mes_catalog: zone lookup hits the zone endpoint",
         "Z-99", "zone", [{"code": "Z-99", "name": "New Zone"}], "/stock-management/zone/search-v2")
cat_case("rv mes_catalog: bin lookup hits the bin endpoint",
         "B-99", "bin", [{"code": "B-99", "name": "New Bin"}], "/stock-management/bin/search-v2")

PLANS = []
KG_CALLS = []


async def _fake_kg_index(factory, *a, **kw):
    KG_CALLS.append(str(factory))
    idx = INDEXES.get(str(factory)) or INDEXES.get({"TMS": "FAC01", "DJVN": "DJVN1"}.get(str(factory), ""))
    if idx is None:
        raise dw_reader.DwUnavailable("fake kg index: unknown factory %r" % (factory,))
    return copy.deepcopy(idx)


async def _fake_adapter(plan):
    PLANS.append(copy.deepcopy(plan))
    return [{"actualQty": 5843, "totalActualQty": 5843, "planQty": 6000, "totalPlanQty": 6000}]


async def _fake_rights(fac, args=None):
    return []


def _install_fakes():
    hoi("khoi tao")
    dw_reader.kg_index = _fake_kg_index
    appmod.planner.data_adapter.execute = _fake_adapter
    mes_gateway.request = _fake_gateway
    thuc_the.nha_may_co_quyen = _fake_rights


_install_fakes()


def _frame(items, period_text):
    return {"kind": "data", "tool": "san_luong", "args": {}, "khung": {
        "loai_cau": "data", "chi_so": ["actual_production_qty"], "doi_tuong": items,
        "cum_ky_nguyen_van": period_text,
        "thoi_gian": {"kieu": "ky_lich", "nguyen_van": period_text, "don_vi": "ngay", "vi_tri": "nay"}}}


def _anchor(items, question):
    for it in items:
        nv = str(it.get("nguyen_van") or "")
        if nv and nv.lower() in question.lower():
            return nv.lower()
    return question.lower()


def ask(question, items, period_text, loc="vi"):
    LLM.xoa()
    LLM.dat(_anchor(items, question), _frame(items, period_text))
    del PLANS[:]
    del KG_CALLS[:]
    return hoi(question, loc=loc, fac="TMS", khung="bat")


def plan_filters():
    return [dict(p.get("filters") or {}) for p in PLANS]


try:
    res = ask("s\u1ea3n l\u01b0\u1ee3ng FC02 v\u00e0 FC01 h\u00f4m nay",
              [{"loai": "line", "nguyen_van": "FC02"}, {"loai": "line", "nguyen_van": "FC01"}], "h\u00f4m nay")
    fs = plan_filters()
    v = (fs[0].get("lineCodes") if fs else None) or (fs[0].get("lineCode") if fs else None)
    codes = list(v) if isinstance(v, list) else ([v] if v else [])
    check("rv e2e: two typed line codes reversed (FC02 va FC01) -> one plan, lineCodes [FC02, FC01] in sentence order",
          res["status"] == 200 and len(PLANS) == 1 and codes == ["FC02", "FC01"],
          {"status": res["status"], "plans": fs})
except Exception as ex:  # noqa: BLE001
    check("rv e2e: two typed line codes reversed", False, "%s: %s" % (type(ex).__name__, ex))

try:
    res = ask("s\u1ea3n l\u01b0\u1ee3ng c\u00e1c m\u00e1y air leak h\u00f4m nay",
              [{"loai": "may", "nguyen_van": "air leak"}], "h\u00f4m nay")
    fs = plan_filters()
    txt = str(fs)
    # Design 4.3 section 8, ruling C2 (after R-43-G3): >=2 machine codes go through the old
    # `may` block, never a silent whole-factory answer. Either no plan and the reply names
    # both leaves, or a plan that carries both leaves in its filters.
    reply = res.get("text") or ""
    blocked = len(PLANS) == 0 and "AL-01" in reply and "AL-02" in reply
    filtered = len(PLANS) == 1 and "AL-01" in txt and "AL-02" in txt
    check("rv e2e: machine group 'air leak' -> may block naming AL-01/AL-02, or one plan filtered by both",
          res["status"] == 200 and (blocked or filtered),
          {"status": res["status"], "plans": fs, "text": reply[:300]})
except Exception as ex:  # noqa: BLE001
    check("rv e2e: machine group air leak", False, "%s: %s" % (type(ex).__name__, ex))

print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

