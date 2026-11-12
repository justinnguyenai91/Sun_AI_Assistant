# -*- coding: utf-8 -*-
"""E158 V2: narrowing of decision_engine._metrics_beyond_default (dedicated test).

A frame metric no template provides and nothing can compute must answer
mes_chua_co_api (no sample table, no MES call) -- but ONLY when the metric
is this entity's own question. A metric of another entity is that other
entity's question: defect_count on a root_cause (hoi_sau) plan is the
service's evidence for ranking suspects, not an unanswerable statistic
question, so cause / follow-up / trace questions keep their service route.

MUST be mes_chua_co_api (via /analyze, 200, 0 MES calls, quick path hit):
  hang phe / scrap_qty, tong luong mat / total_loss_qty, takt time.
MUST NOT be mes_chua_co_api (via /analyze, 200, MES calls happen):
  san luong / loi with a provided metric.
Gate unit checks: root_cause + defect_count -> None (old path kept);
  defect + scrap_qty / total_loss_qty and production + takt_time -> carried.

Tokens are fake. Run from Backend: python tests/test_e158_mes_chua_co_api.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import sys

USER = "NGUOIHOI-gia-e158-0123456789"
SVC = "DICHVU-gia-e158-9876543210"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-e158", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e158:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_API_TOKEN"]:
    os.environ.pop(_k, None)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

CAP = []


async def _handler(req):
    CAP.append({"method": req.method, "path": req.url.path, "url": str(req.url),
                "auth": req.headers.get("authorization"), "body": req.content.decode("utf-8", "replace")})
    return httpx.Response(200, json={"data": [{"modelId": "M1", "totalActualQty": 7,
                                               "defectCount": 3, "lineCode": "FC01"}]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_api_adapter, mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.decision_engine import _metrics_beyond_default  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F)
import _mig_plan as mp  # noqa: E402  (1B gate F)

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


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
    raise RuntimeError("e158: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "e158"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


NHANH = []
_goc_api = mes_api_adapter.ApiDataAdapter._execute_api


async def _spy_api(self, plan):
    NHANH.append({"endpoint": plan.get("endpoint"), "action": plan.get("action"),
                  "co_auth": isinstance(plan.get("auth"), dict) and bool(plan.get("auth"))})
    return await _goc_api(self, plan)


mes_api_adapter.ApiDataAdapter._execute_api = _spy_api
groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)
API_KEY = os.environ["API_KEYS"]


def hoi(cau, ctx_them):
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    CAP.clear()
    NHANH.clear()
    ctx = {"locale": "vi", "factoryCode": "TMS"}
    ctx.update(ctx_them)
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


_HQ = fs.calendar("hôm qua", "ngay", "truoc")
_PLANS = {
    "hàng phế theo line TMS hôm qua": mp.plan("loi", "TMS", _HQ, gb="line", nm="TMS", cs=["scrap_qty"]),
    "tổng lượng mất TMS hôm qua": mp.plan("loi", "TMS", _HQ, nm="TMS", cs=["total_loss_qty"]),
    "takt time theo line TMS hôm qua": mp.plan("san_luong", "TMS", _HQ, gb="line", nm="TMS", cs=["takt_time"]),
    "sản lượng theo line TMS hôm qua": mp.plan("san_luong", "TMS", _HQ, gb="line", nm="TMS"),
    "lỗi theo line TMS hôm qua": mp.plan("loi", "TMS", _HQ, gb="line", nm="TMS"),
}
fs.install(lambda q: _PLANS.get(q))
ts.ENABLED = True

# MUST be mes_chua_co_api: no template provides the metric, nothing computes it.
# scrap_qty / takt_time answer with no MES call at all; total_loss_qty is a
# computed metric (defect_count + scrap_qty), so its join fetches the available
# defect leg first and only then finds scrap_qty has no source: like
# test_bai53_e2e, that case requires the no-endpoint quick path, no POST /report
# and error mes_chua_co_api, but not zero MES calls.
for cau in ("hàng phế theo line TMS hôm qua", "takt time theo line TMS hôm qua"):
    code, b = hoi(cau, {"mesToken": USER})
    nhanh_report = [n for n in NHANH if not n["endpoint"] and n["action"] != "production_order_search"]
    check("PHAI %s: /analyze 200, toi DUNG nhanh khong endpoint, 0 luot MES, error mes_chua_co_api" % cau[:30],
          code == 200 and nhanh_report and not CAP and b.get("error") == "mes_chua_co_api",
          (code, b.get("error"), NHANH, [(c["method"], c["path"]) for c in CAP]))
code, b = hoi("tổng lượng mất TMS hôm qua", {"mesToken": USER})
nhanh_report = [n for n in NHANH if not n["endpoint"] and n["action"] != "production_order_search"]
rep = [c for c in CAP if c["method"] == "POST" and c["path"].endswith("/report")]
check("PHAI tổng lượng mất TMS hôm qua: /analyze 200, toi DUNG nhanh khong endpoint, 0 luot POST /report, error mes_chua_co_api",
      code == 200 and nhanh_report and not rep and b.get("error") == "mes_chua_co_api",
      (code, b.get("error"), NHANH, [(c["method"], c["path"]) for c in CAP]))

# MUST NOT be mes_chua_co_api: the metric is provided by a template.
for cau in ("sản lượng theo line TMS hôm qua", "lỗi theo line TMS hôm qua"):
    code, b = hoi(cau, {"mesToken": USER})
    check("KHONG %s: /analyze 200, khong error, co luot MES" % cau[:30],
          code == 200 and not b.get("error") and CAP, (code, b.get("error"), [(c["method"], c["path"]) for c in CAP]))

# Gate unit checks: cause questions keep the old path, own-entity metrics are carried.
check("gate hoi_sau root_cause + defect_count -> None (duong cu)",
      _metrics_beyond_default("root_cause", "statistic", None, ["defect_count"]) is None)
check("gate defect + scrap_qty -> [scrap_qty]",
      _metrics_beyond_default("defect", "statistic", "line", ["scrap_qty"]) == ["scrap_qty"])
check("gate defect + total_loss_qty -> [total_loss_qty]",
      _metrics_beyond_default("defect", "statistic", None, ["total_loss_qty"]) == ["total_loss_qty"])
check("gate production + takt_time -> [takt_time]",
      _metrics_beyond_default("production", "statistic", "line", ["takt_time"]) == ["takt_time"])
check("gate defect + defect_count -> None (da co template)",
      _metrics_beyond_default("defect", "statistic", None, ["defect_count"]) is None)

print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
