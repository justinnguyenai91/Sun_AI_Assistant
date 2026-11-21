# -*- coding: utf-8 -*-
"""E939 - the ask-back gate decides BEFORE the lazy grid read (F1/E928).

Through POST /analyze on the test_bai54_v5_tester harness (fake selector
ticket, real planner / adapters / synthesis, every MES HTTP call through a
MockTransport that records it):

- a bare gr turn (nhap_kho, no loai_nhap) asks back with 0 config reads and
  0 data calls (the E759 gate case of test_bai54_v5_tester, which was RED on
  base with exactly 1 factory-configuration/search call);
- a bare gi turn (xuat_kho, no loai_doi_tac) asks back the same way;
- a typed gr turn (loai_nhap mua) still makes exactly 1 config read and the
  same 2 data calls as base (purchase + production search), and the rows
  reach the answer;
- a typed gi turn (loai_doi_tac khach_hang) still makes exactly 1 config
  read and the same 1 data call as base (shipping search), and the rows
  reach the answer;
- the shared pure gate wh_service.missing_scope_type answers the same
  question the service itself asks, on probe plans.

The scope type lists live only in wh_service; app.py decides through
frame_scope_params (the same function the planner uses) plus that gate, and
never reads the question text. The e163/E928 harness cannot run this test:
its fake Planner intercepts every planner.execute, so a wh turn never
reaches the service. Run: python3 tests/test_e939_gate_before_grid.py (from Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

A = "NGUOIA-gia-e939-q1w2e3r4t5"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": A, "OEE_API_TOKEN": A, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-e939", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e939:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import _groq_keys_fallback  # noqa: E402

_groq_keys_fallback.install_if_missing()

import httpx  # noqa: E402

fails = 0
total = 0
CAP = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


def _gr_row(plan_id, gr_no):
    return {"planId": plan_id, "grNo": gr_no,
            "material": {"code": "M1", "name": "Mat 1"},
            "supplier": {"code": "S1", "type": {"code": "VENDOR"}, "name": "Sup 1"},
            "planDate": "2026-11-10", "planQty": 10, "actualQty": 10,
            "grStatus": {"code": "RECEIVED"}}


def _gi_row():
    return {"planId": "G1", "giNo": "GI1",
            "material": {"code": "M1", "name": "Mat 1"},
            "supplier": {"code": "C1", "type": {"code": "CUSTOMER"}, "name": "Cus 1"},
            "planDate": "2026-11-10", "planQty": 5, "actualQty": 5,
            "giStatus": {"code": "SHIPPED"}}


async def _handler(req):
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    if req.url.path.endswith("/factory-configuration/search"):
        rows = [{"code": "ST00000001", "paramValue": "07:00:00"}]
    elif req.url.path.endswith("/gr/purchase/search"):
        rows = [_gr_row("P1", "GR1")]
    elif req.url.path.endswith("/gr/production/search"):
        rows = [_gr_row("P2", "GR2")]
    elif req.url.path.endswith("/gi/shipping/search"):
        rows = [_gi_row()]
    else:
        rows = []
    return httpx.Response(200, json={"data": {"content": rows, "totalPages": 1,
                                              "totalElements": len(rows)}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.adapters import mes_gateway, oee_service, wh_service  # noqa: E402
from app.ai import day_start, groq_keys, llm_router, synthesis  # noqa: E402


class _Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def _cam(payload, timeout):
    raise RuntimeError("e939: khong Groq")


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
import _fake_selector as _fs  # noqa: E402
import _ticket as _tk  # noqa: E402

PLANS = {}
WH_RESULTS = []


def _reply(q):
    return PLANS.get(q)


_fs.install(_reply)
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

client = TestClient(appmod.app, raise_server_exceptions=False)
HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}


def reset():
    CAP.clear()
    WH_RESULTS.clear()
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    if oee_service._service is not None:
        oee_service._service._cache.clear()
    fn = getattr(day_start, "clear_cached_factory_day_starts", None)
    if callable(fn):
        fn()
    if hasattr(_dss, "_FACTORY_DAY_START_CACHE"):
        _dss._FACTORY_DAY_START_CACHE.clear()


def hoi(cau, locale, fc, them):
    ctx = {"locale": locale, "factoryCode": fc}
    ctx.update(them)
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=HDR)
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def _config_reads():
    return [c for c in CAP if "factory-configuration/search" in c["path"]]


def _data_paths():
    return sorted(c["path"] for c in CAP if c["path"].endswith(("/gr/purchase/search", "/gr/production/search", "/gi/shipping/search")))


def main():
    wh_svc = wh_service.get_wh_service()
    real_wh_execute = type(wh_svc).execute

    async def spy_wh_execute(self, plan):
        res = await real_wh_execute(self, plan)
        WH_RESULTS.append(copy.deepcopy(res))
        return res

    type(wh_svc).execute = spy_wh_execute
    try:
        YD = _tk.yesterday("hôm qua")
        PLANS["nhập kho hôm qua"] = _tk.ticket("nhap_kho", tf=YD)
        PLANS["xuất kho hôm qua"] = _tk.ticket("xuat_kho", tf=YD)
        PLANS["nhập kho mua hàng hôm qua"] = _tk.ticket("nhap_kho", tf=YD, scope=[
            {"khoa": "loai_nhap", "gia_tri": "mua", "nguyen_van": "mua hàng"}])
        PLANS["xuất kho cho khách hàng hôm qua"] = _tk.ticket("xuat_kho", tf=YD, scope=[
            {"khoa": "loai_doi_tac", "gia_tri": "khach_hang", "nguyen_van": "khách hàng"}])

        reset()
        code, b = hoi("nhập kho hôm qua", "vi", "TMS", {"mesToken": A})
        check("gr bare: HTTP 200", code == 200, (code, b.get("error")))
        check("gr bare: asks back for the type (wh_hoi_loai)",
              "Chưa rõ loại nhập / xuất kho" in str(b.get("chat_text") or ""),
              str(b.get("chat_text") or "")[:200])
        check("gr bare: 0 config reads", len(_config_reads()) == 0, CAP)
        check("gr bare: 0 data calls", len(_data_paths()) == 0, CAP)

        reset()
        code, b = hoi("xuất kho hôm qua", "vi", "TMS", {"mesToken": A})
        check("gi bare: HTTP 200", code == 200, (code, b.get("error")))
        check("gi bare: asks back for the type (wh_hoi_loai)",
              "Chưa rõ loại nhập / xuất kho" in str(b.get("chat_text") or ""),
              str(b.get("chat_text") or "")[:200])
        check("gi bare: 0 config reads", len(_config_reads()) == 0, CAP)
        check("gi bare: 0 data calls", len(_data_paths()) == 0, CAP)

        reset()
        code, b = hoi("nhập kho mua hàng hôm qua", "vi", "TMS", {"mesToken": A})
        check("gr typed: HTTP 200", code == 200, (code, b.get("error")))
        check("gr typed: exactly 1 config read", len(_config_reads()) == 1, CAP)
        check("gr typed: 2 data calls (purchase + production search)",
              _data_paths() == ["/api/rest/v1/gr/production/search", "/api/rest/v1/gr/purchase/search"],
              CAP)
        check("gr typed: the purchase row reaches the answer",
              any(r.get("type") == "PURCHASE" and r.get("docs") == 1 and r.get("plan_qty") == 10.0
                  for res in WH_RESULTS for r in (res or [])),
              WH_RESULTS)

        reset()
        code, b = hoi("xuất kho cho khách hàng hôm qua", "vi", "TMS", {"mesToken": A})
        check("gi typed: HTTP 200", code == 200, (code, b.get("error")))
        check("gi typed: exactly 1 config read", len(_config_reads()) == 1, CAP)
        check("gi typed: 1 data call (shipping search)",
              _data_paths() == ["/api/rest/v1/gi/shipping/search"], CAP)
        check("gi typed: the shipping row reaches the answer",
              any(r.get("partner_type") == "CUSTOMER" and r.get("docs") == 1 and r.get("plan_qty") == 5.0
                  for res in WH_RESULTS for r in (res or [])),
              WH_RESULTS)

        # The shared pure gate, on probe plans (no HTTP, no token, no text).
        check("gate: gr without a type -> thieu_loai_nhap",
              wh_service.missing_scope_type({"fixed_params": {"view": "gr"}, "params": {"_scope": {}}}) == "thieu_loai_nhap")
        check("gate: gi without a type -> thieu_loai_doi_tac",
              wh_service.missing_scope_type({"fixed_params": {"view": "gi"}, "params": {"_scope": {}}}) == "thieu_loai_doi_tac")
        check("gate: gr with PURCHASE -> None",
              wh_service.missing_scope_type({"fixed_params": {"view": "gr"},
                                             "params": {"_scope": {"loai_nhap": "PURCHASE"}}}) is None)
        check("gate: gi with CUSTOMER -> None",
              wh_service.missing_scope_type({"fixed_params": {"view": "gi"},
                                             "params": {"_scope": {"loai_doi_tac": "CUSTOMER"}}}) is None)
    finally:
        type(wh_svc).execute = real_wh_execute


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    main()
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)
