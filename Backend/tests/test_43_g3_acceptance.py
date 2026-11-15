# -*- coding: utf-8 -*-
"""4.3 G3 ACCEPTANCE (written BEFORE the G3 code; the G3 coder must NOT edit this file):
wiring of tier-2 node resolution into /analyze, design 4.3 section 8 (lane M3, MUSE-43-G3-ACC).
Deterministic, no real MES / DB / network: /analyze runs on the real app with a scripted LLM frame
(tests/_mhm_p4p5_lib.py), a fake data adapter that records every data plan (a recorded plan is one
MES data run), a fake KG index monkeypatched onto dw_reader.kg_index from
tests/fixtures/kg_gia_43_g3.json, and a fake MES catalogue gateway (mes_gateway.request).

CONTRACT (design section 8; where the design leaves a shape open, this suite pins it as follows):
  - Flag HIEU_CAU_KHUNG: since 1B.5 (commit fdaecb82) tool_selector.che_do_khung() no longer
    reads it and always returns "bat", so tat and bong must behave exactly like bat (same
    answer, same kg_index calls); bat -> a turn whose frame has mappable doi_tuong items uses
    the new path, a warehouse failure (DwUnavailable from kg_index) falls back to the old path.
    (The pre-1B.5 tat/bong pins were replaced under KHOAN-MHM-P1-NO-V2, S2 classification (C).)
  - app.planner.node_filters.to_filters(resolve_result, cfg) is pure. cfg is a dict holding the
    ontology khung mapping under key "loc_theo_cap": {node_type: filter key or None}. The result is
    a dict in the _kiem_ma_go shape: "ma_go" {code: filter key}. A resolved node whose own node_type
    has a non-null key in loc_theo_cap contributes its own code with that key; a resolved node whose
    type maps to null / is absent (a group or class) contributes every leaf code with the leaf
    node_type key ("cac may air leak" -> every equipment_id leaf),
    "nhieu_line" ({"lines": [line codes in sentence order]} when at least two line leaves resolve on
    a tool whose group_by has the line dimension; the wiring fills pk/danh_muc with the old helpers),
    "hoi" for ambiguous / other-factory items. A node_type whose loc_theo_cap value is None is NOT
    handled by the new path: the item is reported (key "unhandled" or "chua_loc") so the whole
    sentence falls back to the old path. Garbage input must not raise.
  - app.adapters.mes_catalog.lookup_code(factory, code, node_type=None) performs ONE GET through
    mes_gateway.request to <factory base><prefix><endpoint for node_type from config key
    mes_catalog.<node_type>.path>, params page=0, size=5, factoryCode=<api factory code> and
    code=<code>, headers FeatureCode "user.get" and ScreenId "PP01010101" plus the requester
    Authorization from auth_plan. It reads data.content, re-checks item.code == code exactly (a
    near-miss code returned by MES is NOT accepted) and returns the matching items as a list of
    dicts whose "name" is a plain string: a process item whose name is an object yields that
    object's name string; a partner item has no name and yields englishName (then nationalName).
    A node_type with no configured endpoint makes NO request and returns an empty result.
    dw_reader.lookup_catalog_element(factory, code, adapter=mes_catalog) must therefore report
    found for an exact MES hit and available=False when the gateway fails.
  - Rights: indexes of other factories are loaded ONLY for factories the requester may see
    (thuc_the.nha_may_co_quyen, as in _kiem_ma_go); without the right, the other factory is never
    loaded and never mentioned.
  - INVARIANT (every case below): a sentence with a mappable item that yields no filter NEVER gets
    silent whole-factory numbers: either zero data plans run and the answer asks again or states
    the problem, or the plan carries the resolved filter.
  - Ratchet (AST, last section): app/planner/node_filters.py and app/adapters/mes_catalog.py hold
    no string constant that is a URL (contains "://" or starts with "/api/"), a level type name, or
    a natural-language keyword; those live in config / B only.
  - If node_filters or mes_catalog does not exist yet, every case that needs it fails with that
    reason printed (no whole-suite crash) and the final line stays in the _SCORE_RES form.

Expectations are HAND-WRITTEN from the fixture and the design text, never derived by calling the
code under test. Fake names/codes only (FC01/FC02 lines, AL-01/AL-02 machines in FAC01/TMS;
SP-01 and DJ01 only in DJVN1/DJVN).

MUTATIONS FOR THE GRADER (each must turn this suite red):
  1. Drop the rights filter when loading other-factory indexes -> other-factory no-right case red.
  2. Drop the second typed line code -> every two-code case red.
  3. not_found silently returns whole-factory numbers -> catalog empty/error cases red.
  4. che_do_khung reads HIEU_CAU_KHUNG again (tat/bong change the answer or the kg_index calls) -> 1B.5 cases red.
  5. to_filters ignores cfg / hard-codes filter keys -> cfg-swap and null-mapping cases red.
  6. mes_catalog accepts a near-miss code (no exact re-check) -> near-miss case red.

Run (from Backend): python tests/test_43_g3_acceptance.py
"""
import ast
import asyncio
import copy
import io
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
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import thuc_the  # noqa: E402

os.environ["DW_READ_ENABLED"] = "true"

PLANS = []
KG_CALLS = []
KG_MODE = ["ok"]
RIGHTS = []
CAT_MODE = ["empty"]
CAT_CALLS = []
CAT_ITEMS = {}


async def _fake_kg_index(factory, *a, **kw):
    KG_CALLS.append(str(factory))
    if KG_MODE[0] == "raise":
        raise dw_reader.DwUnavailable("fake warehouse unavailable")
    idx = INDEXES.get(str(factory)) or INDEXES.get(dw_reader.__dict__.get("api_code", lambda x: x)(factory))
    if idx is None:
        # api_code maps TMS->FAC01, DJVN->DJVN1 in the fake fixture keys
        idx = INDEXES.get({"TMS": "FAC01", "DJVN": "DJVN1"}.get(str(factory), ""))
    if idx is None:
        raise dw_reader.DwUnavailable("fake kg index: unknown factory %r" % (factory,))
    return copy.deepcopy(idx)


async def _fake_adapter(plan):
    PLANS.append(copy.deepcopy(plan))
    return [{"actualQty": 5843, "totalActualQty": 5843, "planQty": 6000, "totalPlanQty": 6000}]


async def _fake_gateway(method, url, **kw):
    params = dict(kw.get("params") or {})
    code = str(params.get("code") or "")
    if code and CAT_MODE[0] != "off":
        CAT_CALLS.append({"method": method, "url": str(url), "params": params,
                          "headers": dict(kw.get("headers") or {})})
        if CAT_MODE[0] == "error":
            raise RuntimeError("fake catalog timeout")
        items = CAT_ITEMS.get(code, [])
        return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": items, "totalElements": len(items)}}))
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}))


async def _fake_rights(fac, args=None):
    return list(RIGHTS[0])


RIGHTS = [[]]
LOG_RECORDS = []


class _LogSink(logging.Handler):
    def emit(self, record):
        try:
            LOG_RECORDS.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


def _install_fakes():
    hoi("khoi tao")  # builds the TestClient and the _mhm fakes once
    dw_reader.kg_index = _fake_kg_index
    appmod.planner.data_adapter.execute = _fake_adapter
    mes_gateway.request = _fake_gateway
    thuc_the.nha_may_co_quyen = _fake_rights
    logging.getLogger().addHandler(_LogSink())
    logging.disable(logging.NOTSET)


def _frame(items, period_text):
    return {"kind": "data", "tool": "san_luong", "args": {}, "khung": {
        "loai_cau": "data", "chi_so": ["actual_production_qty"], "doi_tuong": items,
        "cum_ky_nguyen_van": period_text,
        "thoi_gian": {"kieu": "ky_lich", "nguyen_van": period_text, "don_vi": "ngay", "vi_tri": "nay"}}}


def ask(question, items, period_text, flag="bat", loc="vi", fac="TMS"):
    LLM.xoa()
    LLM.dat(question.split()[0].lower() if False else _anchor(items, question), _frame(items, period_text))
    del PLANS[:]
    del KG_CALLS[:]
    del CAT_CALLS[:]
    del LOG_RECORDS[:]
    return hoi(question, loc=loc, fac=fac, khung=flag)


def _anchor(items, question):
    for it in items:
        nv = str(it.get("nguyen_van") or "")
        if nv and nv.lower() in question.lower():
            return nv.lower()
    return question.lower()


def plan_filters():
    return [dict(p.get("filters") or {}) for p in PLANS]


def text_of(res):
    parts = [str(res["body"].get(k) or "") for k in ("chat_text", "analysis_text", "answer", "message")]
    for b in res["body"].get("blocks") or []:
        if isinstance(b, dict):
            parts.append(str(b.get("content") or b.get("question") or b.get("message") or ""))
    return "\n".join(parts)


def stripped_body(res):
    b = copy.deepcopy(res["body"])
    for k in ("request_id", "session_id"):
        b.pop(k, None)
    return json.dumps(b, ensure_ascii=False, sort_keys=True, default=str)


# ------------------------------------------------------------------ unit: to_filters (pure, section 8)
CFG = {"loc_theo_cap": {"line": "lineCode", "equipment_id": "equipmentCode", "process": "processCode",
                        "work_station": "stationCode", "stock": "stockCode", "zone": "zoneCode",
                        "bin": "binCode", "model": "modelCode", "material_master": "materialCode"}}


def _leaf(t, i, c):
    return {"node_type": t, "node_id": i, "code": c}


def _res(nv, t, i, c, leaves):
    return {"nguyen_van": nv, "node_type": t, "node_id": i, "code": c, "leaves": leaves}


def tf(label, result, expect_ma_go=None, expect_lines=None):
    if TO_FILTERS is None:
        check(label + " [node_filters module missing: %s]" % NF_ERR, False)
        return
    try:
        out = TO_FILTERS(result, copy.deepcopy(CFG))
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))
        return
    ok = isinstance(out, dict)
    if expect_ma_go is not None:
        ok = ok and out.get("ma_go") == expect_ma_go
    if expect_lines is not None:
        lines = ((out.get("nhieu_line") or {}).get("lines") if isinstance(out.get("nhieu_line"), dict) else None) or out.get("lineCodes")
        ok = ok and list(lines or []) == expect_lines
    check(label, ok, out)


tf("to_filters: single line leaf -> ma_go by cfg key",
   {"resolved": [_res("FC01", "line", 101, "FC01", [_leaf("line", 101, "FC01")])], "ambiguous": [], "not_found": []},
   expect_ma_go={"FC01": "lineCode"})
tf("to_filters: equipment group leaves via phan_loai -> every leaf equipment_id code with cfg key",
   {"resolved": [_res("air leak", "equipment_group", 401, "AIRG",
                      [_leaf("equipment_id", 301, "AL-01"), _leaf("equipment_id", 302, "AL-02")])],
    "ambiguous": [], "not_found": []},
   expect_ma_go={"AL-01": "equipmentCode", "AL-02": "equipmentCode"})
tf("to_filters: bin leaf -> warehouse key from cfg",
   {"resolved": [_res("A01-01", "bin", 621, "A01-01", [_leaf("bin", 621, "A01-01")])], "ambiguous": [], "not_found": []},
   expect_ma_go={"A01-01": "binCode"})
tf("to_filters: zone resolved -> the zone code with the warehouse key of its own type from cfg",
   {"resolved": [_res("Zone A", "zone", 611, "Z-A", [_leaf("bin", 621, "A01-01"), _leaf("bin", 622, "A01-02")])],
    "ambiguous": [], "not_found": []},
   expect_ma_go={"Z-A": "zoneCode"})
tf("to_filters: stock resolved -> the stock code with the warehouse key of its own type from cfg",
   {"resolved": [_res("Main Warehouse", "stock", 601, "WH-01", [_leaf("bin", 623, "B01-01")])],
    "ambiguous": [], "not_found": []},
   expect_ma_go={"WH-01": "stockCode"})
tf("to_filters: two line leaves -> nhieu_line lines in sentence order, both codes kept",
   {"resolved": [_res("FC01", "line", 101, "FC01", [_leaf("line", 101, "FC01")]),
                 _res("FC02", "line", 102, "FC02", [_leaf("line", 102, "FC02")])], "ambiguous": [], "not_found": []},
   expect_ma_go={"FC01": "lineCode", "FC02": "lineCode"}, expect_lines=["FC01", "FC02"])
tf("to_filters: two line leaves reversed -> order follows the resolve result order",
   {"resolved": [_res("FC02", "line", 102, "FC02", [_leaf("line", 102, "FC02")]),
                 _res("FC01", "line", 101, "FC01", [_leaf("line", 101, "FC01")])], "ambiguous": [], "not_found": []},
   expect_lines=["FC02", "FC01"])

if TO_FILTERS is None:
    check("to_filters: cfg swap changes the filter key [module missing]", False)
    check("to_filters: loc_theo_cap null -> unhandled marker [module missing]", False)
    check("to_filters: ambiguous/not_found/garbage handling [module missing]", False)
else:
    try:
        _cfg2 = copy.deepcopy(CFG)
        _cfg2["loc_theo_cap"]["line"] = "swappedLineKey"
        _out2 = TO_FILTERS({"resolved": [_res("FC01", "line", 101, "FC01", [_leaf("line", 101, "FC01")])],
                            "ambiguous": [], "not_found": []}, _cfg2)
        check("to_filters: cfg swap changes the filter key", _out2.get("ma_go") == {"FC01": "swappedLineKey"}, _out2)
    except Exception as ex:  # noqa: BLE001
        check("to_filters: cfg swap changes the filter key", False, "%s: %s" % (type(ex).__name__, ex))
    try:
        _cfg3 = copy.deepcopy(CFG)
        _cfg3["loc_theo_cap"]["work_station"] = None
        _out3 = TO_FILTERS({"resolved": [_res("WS-A1", "work_station", 201, "WS-A1", [_leaf("work_station", 201, "WS-A1")])],
                            "ambiguous": [], "not_found": []}, _cfg3)
        _cfg4 = copy.deepcopy(CFG)
        _cfg4["loc_theo_cap"]["stock"] = None
        _out4 = TO_FILTERS({"resolved": [_res("Main Warehouse", "stock", 601, "WH-01", [_leaf("bin", 621, "A01-01"), _leaf("bin", 622, "A01-02")])],
                            "ambiguous": [], "not_found": []}, _cfg4)
        check("to_filters: container type mapped null -> expands to leaf codes with the leaf keys",
              _out4.get("ma_go") == {"A01-01": "binCode", "A01-02": "binCode"}, _out4)
        _marker = _out3.get("unhandled") or _out3.get("chua_loc") or _out3.get("fallback") or _out3.get("bo_qua")
        check("to_filters: loc_theo_cap null -> no ma_go for the item and an unhandled marker for old-path fallback",
              not (_out3.get("ma_go") or {}) and bool(_marker), _out3)
    except Exception as ex:  # noqa: BLE001
        check("to_filters: loc_theo_cap null -> unhandled marker", False, "%s: %s" % (type(ex).__name__, ex))
    try:
        _amb = TO_FILTERS({"resolved": [], "ambiguous": [{"nguyen_van": "Camera Tester",
                                                           "candidates": [_leaf("equipment_id", 321, "CM-01"), _leaf("equipment_id", 322, "CM-02")]}],
                           "not_found": []}, copy.deepcopy(CFG))
        check("to_filters: ambiguous -> no ma_go and a question signal",
              not (_amb.get("ma_go") or {}) and bool(_amb.get("hoi") or _amb.get("ambiguous")), _amb)
        _nf = TO_FILTERS({"resolved": [], "ambiguous": [],
                          "not_found": [{"nguyen_van": "Solder Printer", "other_factory": ["DJVN1"]}]}, copy.deepcopy(CFG))
        check("to_filters: not_found with other_factory -> no ma_go and a question/other-factory signal",
              not (_nf.get("ma_go") or {}) and bool(_nf.get("hoi") or _nf.get("not_found")), _nf)
        for _bad in (None, {}, {"resolved": [{"nguyen_van": "x"}]}, {"resolved": "no"}):
            _g = TO_FILTERS(_bad, copy.deepcopy(CFG))
            check("to_filters: garbage %r -> dict with empty ma_go, no raise" % (_bad,), isinstance(_g, dict) and not _g.get("ma_go"), _g)
    except Exception as ex:  # noqa: BLE001
        check("to_filters: ambiguous/not_found/garbage handling", False, "%s: %s" % (type(ex).__name__, ex))


# ------------------------------------------------------------------ unit: mes_catalog adapter
mes_gateway.request = _fake_gateway  # the fake gateway must be in place before any adapter call


def run_lookup(factory, code, node_type=None):
    async def _call():
        r = LOOKUP_CODE(factory, code, node_type) if node_type is not None else LOOKUP_CODE(factory, code)
        if asyncio.iscoroutine(r):
            r = await r
        return r
    return chay_khai(_call, token="token-mes-test-tang1-gia")


def _rows_of(result):
    if result is None:
        return []
    if isinstance(result, dict):
        return [result] if result.get("code") else []
    return [r for r in result if isinstance(r, dict)]


def cat_case(label, factory, code, node_type, items, expect_codes, expect_name=None, expect_url_part=None):
    if LOOKUP_CODE is None:
        check(label + " [mes_catalog module missing: %s]" % MC_ERR, False)
        return
    CAT_MODE[0] = "found"
    CAT_ITEMS.clear()
    CAT_ITEMS[code] = items
    del CAT_CALLS[:]
    try:
        rows = _rows_of(run_lookup(factory, code, node_type))
    except Exception as ex:  # noqa: BLE001
        check(label, False, "%s: %s" % (type(ex).__name__, ex))
        return
    ok = [r.get("code") for r in rows] == expect_codes
    if expect_name is not None:
        ok = ok and rows and str(rows[0].get("name") or "") == expect_name
    ok = ok and len(CAT_CALLS) == 1
    if CAT_CALLS:
        c = CAT_CALLS[0]
        ok = ok and str(c["method"]).upper() == "GET" and c["params"].get("code") == code \
            and int(c["params"].get("page", -1)) == 0 and int(c["params"].get("size", -1)) == 5 \
            and c["headers"].get("FeatureCode") == "user.get" and c["headers"].get("ScreenId") == "PP01010101" \
            and str(c["headers"].get("Authorization") or "").endswith("token-mes-test-tang1-gia")
        if expect_url_part:
            ok = ok and expect_url_part in c["url"]
    check(label, ok, {"rows": rows, "calls": CAT_CALLS})


cat_case("mes_catalog: line lookup hits the line endpoint, exact code only (near miss rejected)",
         "FAC01", "FC99", "line",
         [{"code": "FC99-X", "name": "Near Miss"}, {"code": "FC99", "name": "New Line"}],
         ["FC99"], expect_name="New Line", expect_url_part="/operation/line/search-v2")
cat_case("mes_catalog: process name is an object -> plain string name",
         "FAC01", "PR-99", "process",
         [{"code": "PR-99", "name": {"code": "P99", "name": "New Process", "groupId": 1}}],
         ["PR-99"], expect_name="New Process", expect_url_part="/operation/process/search-v2")
cat_case("mes_catalog: partner has no name -> englishName is used",
         "FAC01", "SUP-9", "partner",
         [{"code": "SUP-9", "englishName": "Acme Supply", "nationalName": "Acme VN"}],
         ["SUP-9"], expect_name="Acme Supply", expect_url_part="/partner/code/search-v2")
cat_case("mes_catalog: equipment_id lookup hits the equipment-id endpoint",
         "FAC01", "EQ-99", "equipment_id",
         [{"code": "EQ-99", "name": "New Machine"}],
         ["EQ-99"], expect_name="New Machine", expect_url_part="/equipment-id/search-v2")

if LOOKUP_CODE is None:
    check("mes_catalog: type without endpoint makes no request [module missing]", False)
    check("mes_catalog: dw_reader.lookup_catalog_element integration [module missing]", False)
else:
    CAT_MODE[0] = "found"
    CAT_ITEMS.clear()
    del CAT_CALLS[:]
    try:
        _none_rows = _rows_of(run_lookup("FAC01", "XX-1", "shift_info"))
        check("mes_catalog: type without endpoint (shift_info) makes no request and returns empty",
              _none_rows == [] and CAT_CALLS == [], {"rows": _none_rows, "calls": CAT_CALLS})
    except Exception as ex:  # noqa: BLE001
        check("mes_catalog: type without endpoint makes no request", False, "%s: %s" % (type(ex).__name__, ex))
    try:
        CAT_MODE[0] = "found"
        CAT_ITEMS.clear()
        CAT_ITEMS["FC99"] = [{"code": "FC99", "name": "New Line"}]

        async def _via_dw():
            return await dw_reader.lookup_catalog_element("FAC01", "FC99", adapter=mes_catalog)
        _found = chay_khai(_via_dw, token="token-mes-test-tang1-gia")
        check("mes_catalog: dw_reader.lookup_catalog_element(adapter=mes_catalog) reports found + mes_api source",
              _found.get("found") is True and _found.get("source") == "mes_api", _found)
        CAT_MODE[0] = "error"

        async def _via_dw2():
            return await dw_reader.lookup_catalog_element("FAC01", "FC99", adapter=mes_catalog)
        _err = chay_khai(_via_dw2, token="token-mes-test-tang1-gia")
        check("mes_catalog: gateway failure -> lookup_catalog_element available=False (not 'not found')",
              _err.get("found") is False and _err.get("available") is False, _err)
    except Exception as ex:  # noqa: BLE001
        check("mes_catalog: dw_reader.lookup_catalog_element integration", False, "%s: %s" % (type(ex).__name__, ex))
CAT_MODE[0] = "empty"
CAT_ITEMS.clear()


# ------------------------------------------------------------------ e2e: /analyze with fake MES + fake KG index
_install_fakes()
logging.getLogger().setLevel(logging.INFO)


def line_codes_of(filters):
    v = filters.get("lineCodes") or filters.get("lineCode")
    if isinstance(v, list):
        return list(v)
    return [v] if v else []


def e2e_two_lines(label, question, loc, period):
    items = [{"loai": "line", "nguyen_van": "FC01"}, {"loai": "line", "nguyen_van": "FC02"}]
    res = ask(question, items, period, loc=loc)
    fs = plan_filters()
    ok = res["status"] == 200 and len(PLANS) == 1 and fs and line_codes_of(fs[0]) == ["FC01", "FC02"]
    check(label, ok, {"status": res["status"], "plans": fs, "text": text_of(res)[:200]})


try:
    res = ask("sản lượng FC01 hôm nay", [{"loai": "line", "nguyen_van": "FC01"}], "hôm nay")
    _fs = plan_filters()
    check("e2e: one typed line code FC01 -> one data plan filtered lineCode=FC01",
          res["status"] == 200 and len(PLANS) == 1 and _fs and _fs[0].get("lineCode") == "FC01",
          {"status": res["status"], "plans": _fs})
except Exception as ex:  # noqa: BLE001
    check("e2e: one typed line code FC01", False, "%s: %s" % (type(ex).__name__, ex))

for _label, _q, _loc, _per in [
        ("vi 'FC01 va FC02'", "sản lượng FC01 và FC02 hôm nay", "vi", "hôm nay"),
        ("vi 'FC01, FC02'", "sản lượng FC01, FC02 hôm nay", "vi", "hôm nay"),
        ("vi 'FC01/FC02'", "sản lượng FC01/FC02 hôm nay", "vi", "hôm nay"),
        ("en 'line FC01 and FC02'", "production line FC01 and FC02 today", "en", "today"),
        ("ko 'FC01-FC02 line'", "FC01·FC02 라인 생산량 오늘", "ko", "오늘")]:
    try:
        e2e_two_lines("e2e: two typed line codes %s -> one plan, lineCodes [FC01, FC02] in sentence order, no code lost" % _label,
                      _q, _loc, _per)
    except Exception as ex:  # noqa: BLE001
        check("e2e: two typed line codes %s" % _label, False, "%s: %s" % (type(ex).__name__, ex))

try:
    res = ask("production of Alpha Line and Beta Line today",
              [{"loai": "line", "nguyen_van": "Alpha Line"}, {"loai": "line", "nguyen_van": "Beta Line"}],
              "today", loc="en")
    _fs = plan_filters()
    check("e2e: two line NAMES (Alpha Line, Beta Line) -> one plan, lineCodes [FC01, FC02]",
          res["status"] == 200 and len(PLANS) == 1 and _fs and line_codes_of(_fs[0]) == ["FC01", "FC02"],
          {"status": res["status"], "plans": _fs, "text": text_of(res)[:200]})
except Exception as ex:  # noqa: BLE001
    check("e2e: two line names", False, "%s: %s" % (type(ex).__name__, ex))

try:
    res = ask("sản lượng máy Camera Tester hôm nay", [{"loai": "may", "nguyen_van": "Camera Tester"}], "hôm nay")
    _txt = text_of(res)
    check("e2e: ambiguous name (2 nodes match) -> asks again with both choices, 0 data plans",
          res["status"] == 200 and PLANS == [] and "CM-01" in _txt and "CM-02" in _txt,
          {"status": res["status"], "plans": plan_filters(), "text": _txt[:300]})
except Exception as ex:  # noqa: BLE001
    check("e2e: ambiguous name", False, "%s: %s" % (type(ex).__name__, ex))

try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("sản lượng máy Solder Printer hôm nay", [{"loai": "may", "nguyen_van": "Solder Printer"}], "hôm nay")
    _txt = text_of(res)
    check("e2e: node only in another factory, requester HAS the right -> suggests that factory, 0 data plans, its index was loaded",
          res["status"] == 200 and PLANS == [] and "DJVN" in _txt and any("DJVN" in c for c in KG_CALLS),
          {"status": res["status"], "plans": plan_filters(), "kg": KG_CALLS, "text": _txt[:300]})
except Exception as ex:  # noqa: BLE001
    check("e2e: other factory with right", False, "%s: %s" % (type(ex).__name__, ex))
finally:
    RIGHTS[0] = []

try:
    RIGHTS[0] = []
    CAT_MODE[0] = "empty"
    res = ask("sản lượng máy Solder Printer hôm nay", [{"loai": "may", "nguyen_van": "Solder Printer"}], "hôm nay")
    _txt = text_of(res)
    check("e2e: node only in another factory, NO right -> other factory never loaded nor mentioned, no silent whole-factory numbers",
          res["status"] == 200 and PLANS == [] and "DJVN" not in _txt
          and not any("DJVN" in c for c in KG_CALLS) and ktl.cau("kg_catalog_not_found", "vi", typed="Solder Printer") in _txt,
          {"status": res["status"], "plans": plan_filters(), "kg": KG_CALLS, "text": _txt[:300]})
except Exception as ex:  # noqa: BLE001
    check("e2e: other factory without right", False, "%s: %s" % (type(ex).__name__, ex))

try:
    CAT_MODE[0] = "found"
    CAT_ITEMS.clear()
    CAT_ITEMS["FC99"] = [{"code": "FC99", "name": "New Line"}]
    res = ask("sản lượng FC99 hôm nay", [{"loai": "line", "nguyen_van": "FC99"}], "hôm nay")
    _fs = plan_filters()
    check("e2e: not_found in the warehouse, catalog API finds it -> one data plan filtered by that code",
          res["status"] == 200 and len(PLANS) == 1 and _fs and line_codes_of(_fs[0]) == ["FC99"],
          {"status": res["status"], "plans": _fs, "cat": CAT_CALLS})
except Exception as ex:  # noqa: BLE001
    check("e2e: not_found catalog found", False, "%s: %s" % (type(ex).__name__, ex))
finally:
    CAT_MODE[0] = "empty"
    CAT_ITEMS.clear()

try:
    res = ask("sản lượng FC99 hôm nay", [{"loai": "line", "nguyen_van": "FC99"}], "hôm nay")
    _txt = text_of(res)
    check("e2e: not_found, catalog returns empty -> named 'not found in the MES catalogue' sentence, 0 data plans",
          res["status"] == 200 and PLANS == [] and ktl.cau("kg_catalog_not_found", "vi", typed="FC99") in _txt,
          {"status": res["status"], "plans": plan_filters(), "text": _txt[:300]})
except Exception as ex:  # noqa: BLE001
    check("e2e: not_found catalog empty", False, "%s: %s" % (type(ex).__name__, ex))

try:
    CAT_MODE[0] = "error"
    res = ask("sản lượng FC99 hôm nay", [{"loai": "line", "nguyen_van": "FC99"}], "hôm nay")
    _txt = text_of(res)
    check("e2e: not_found, catalog error/timeout -> answer states the problem explicitly, 0 data plans (never silent whole-factory numbers)",
          res["status"] == 200 and PLANS == [] and _txt.strip() != "" and ktl.cau("kg_not_in_catalog", "vi") not in _txt,
          {"status": res["status"], "plans": plan_filters(), "text": _txt[:300]})
except Exception as ex:  # noqa: BLE001
    check("e2e: not_found catalog error", False, "%s: %s" % (type(ex).__name__, ex))
finally:
    CAT_MODE[0] = "empty"

try:
    KG_MODE[0] = "raise"
    res = ask("sản lượng FC01 hôm nay", [{"loai": "line", "nguyen_van": "FC01"}], "hôm nay")
    check("e2e: warehouse unavailable (DwUnavailable) -> old path still answers as on the root (200, data plan runs)",
          res["status"] == 200 and len(PLANS) >= 1,
          {"status": res["status"], "plans": plan_filters(), "text": text_of(res)[:200]})
except Exception as ex:  # noqa: BLE001
    check("e2e: warehouse unavailable fallback", False, "%s: %s" % (type(ex).__name__, ex))
finally:
    KG_MODE[0] = "ok"

try:
    _items2 = [{"loai": "line", "nguyen_van": "FC01"}, {"loai": "line", "nguyen_van": "FC02"}]
    _q2 = "sản lượng FC01 và FC02 hôm nay"
    # 1B.5 (commit fdaecb82, KE-HOACH-VIEC line 295: the old path and the frame modes were
    # removed on purpose): tool_selector.che_do_khung() no longer reads HIEU_CAU_KHUNG and
    # always returns "bat". Setting the flag to tat or bong must therefore change nothing:
    # the answer and the kg_index calls are exactly the bat ones (S2 classification (C),
    # KHOAN-MHM-P1-NO-V2 item 4; the dead tat/bong branches left in app.py are a separate
    # ticket, not this suite).
    res_bat = ask(_q2, _items2, "hôm nay", flag="bat")
    _kg_bat = list(KG_CALLS)
    _plans_bat = plan_filters()
    check("e2e: 1B.5 reference run (flag bat) uses the new path (kg_index called, data plan runs)",
          _kg_bat != [] and len(_plans_bat) >= 1,
          {"kg": _kg_bat, "plans_bat": _plans_bat})
    for _flag in ("tat", "bong"):
        res_f = ask(_q2, _items2, "hôm nay", flag=_flag)
        check("e2e: 1B.5 flag %s -> answer and kg_index calls identical to bat (flag no longer read)" % _flag,
              stripped_body(res_f) == stripped_body(res_bat) and list(KG_CALLS) == _kg_bat,
              {"kg": list(KG_CALLS), "kg_bat": _kg_bat})
except Exception as ex:  # noqa: BLE001
    check("e2e: flag 1B.5", False, "%s: %s" % (type(ex).__name__, ex))


# ------------------------------------------------------------------ ratchet (AST)
_FORBIDDEN_TYPES = {"line", "process", "work_station", "equipment_id", "equipment_group", "equipment_code",
                    "stock", "zone", "bin", "shift_info", "material_master", "material_group", "partner",
                    "model"}  # "factory" is a required dict key of the old cau_ma_nha_may_khac, not a level table (S2 29/10)
_FORBIDDEN_WORDS = {"machine", "may", "line", "ca", "shift", "bin", "kho", "cong doan", "설비", "라인", "공정"}


def _ratchet(path):
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            if "://" in s or s.startswith("/api/") or s in _FORBIDDEN_TYPES:
                bad.append(s)
            elif s.strip().lower() in _FORBIDDEN_WORDS and len(s.strip()) <= 12:
                bad.append(s)
    return bad


for _mod_path, _mod_label in ((os.path.join(HERE, "..", "app", "planner", "node_filters.py"), "node_filters.py"),
                              (os.path.join(HERE, "..", "app", "adapters", "mes_catalog.py"), "mes_catalog.py")):
    if not os.path.exists(_mod_path):
        check("ratchet: %s has no URL / level-type / language-keyword string constants [module missing]" % _mod_label, False)
    else:
        try:
            _bad = _ratchet(_mod_path)
            check("ratchet: %s has no URL / level-type / language-keyword string constants" % _mod_label, _bad == [], _bad)
        except Exception as ex:  # noqa: BLE001
            check("ratchet: %s" % _mod_label, False, "%s: %s" % (type(ex).__name__, ex))

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
