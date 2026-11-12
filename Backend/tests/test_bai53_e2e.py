# -*- coding: utf-8 -*-
"""BAI 53 — dau-cuoi (luat kiem S2 13:50): cau chat -> /analyze (TestClient) -> planner + ApiDataAdapter THAT ->
nhanh POST /report (plan khong endpoint / action) -> body gui MES khong chua token.

Cau that toi POST /report (do 22/10 tren e470fff, duong ngu nghia khi Groq chet): chi so ontology KHONG template nao
`provides` (scrap_qty, total_loss_qty = defect_count + scrap_qty, takt_time...) -> buoc tinh dong (planner, template_metric)
QueryBuilder khong khop template -> plan khong endpoint, action "statistic" -> ApiDataAdapter._execute_api nhanh else
(POST self.base_url = .../report). ("Thống kê theo model" cua eval B104 T.1 nay da khop /productionOrder/search.)
0 Groq (chat_async nem loi), MES gia = httpx.MockTransport (host .invalid), khong DB.
Chung minh dung nhanh: dem luot ApiDataAdapter._execute_api co plan KHONG endpoint va action != production_order_search
(dung dieu kien nhanh POST /report trong _execute_api) + luot HTTP POST */report.
Token trong test la chuoi GIA. Chay tu Backend: python tests/test_bai53_e2e.py. Do tren e470fff (truoc BAI 53).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import sys

USER = "NGUOIHOI-gia-bai53e2e-0123456789"
SVC = "DICHVU-gia-bai53e2e-9876543210"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai53e2e", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai53:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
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
    return httpx.Response(200, json={"data": [{"modelId": "M1", "totalActualQty": 7}]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_api_adapter, mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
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
    raise RuntimeError("bai53 e2e: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "bai53e2e"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


# Bat nhanh: moi luot _execute_api (cua adapter THAT ma planner dung), ghi plan co endpoint / action hay khong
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
    ctx = {"locale": "en" if "yesterday" in cau else "vi", "factoryCode": "TMS"}
    ctx.update(ctx_them)
    # B111-t1: token do noi goi dat trong ctx_them; ctx_them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


CAU = ["hàng phế theo line TMS hôm qua", "tổng lượng mất TMS hôm qua", "takt time theo line TMS hôm qua",
       "total loss quantity by line TMS yesterday"]

# 1B gate F (E158): chi so ontology khong template nao `provides` -> nhanh mes_chua_co_api.
_HQ = fs.calendar("hôm qua", "ngay", "truoc")
_YD = fs.calendar("yesterday", "ngay", "truoc")
_PLANS = {
    "hàng phế theo line TMS hôm qua": mp.plan("loi", "TMS", _HQ, gb="line", nm="TMS", cs=["scrap_qty"]),
    "tổng lượng mất TMS hôm qua": mp.plan("loi", "TMS", _HQ, nm="TMS", cs=["total_loss_qty"]),
    "takt time theo line TMS hôm qua": mp.plan("san_luong", "TMS", _HQ, gb="line", nm="TMS", cs=["takt_time"]),
    "total loss quantity by line TMS yesterday": mp.plan("loi", "TMS", _YD, gb="line", nm="TMS", cs=["total_loss_qty"]),
}
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
ts.ENABLED = True
for cau in CAU:
    for ten, ctx, mong in (("token nguoi hoi (mesToken)", {"mesToken": USER}, USER),
                           ("token nguoi hoi 'Bearer x' (mes_token)", {"mes_token": "Bearer " + USER}, USER),
                           ("che do dich vu", {}, SVC)):
        code, b = hoi(cau, ctx)
        rep = [c for c in CAP if c["method"] == "POST" and c["path"].endswith("/report")]
        nhanh_report = [n for n in NHANH if not n["endpoint"] and n["action"] != "production_order_search"]
        # BAI 55 (chu SP qua S2): nhanh khong endpoint KHONG goi MES nua -> MesChuaCoApi -> error mes_chua_co_api
        if mong == SVC:
            # B111 (luat B1, nhu test_bai55 8d65362a): context khong token -> "can dang nhap MES" (mes_login_required),
            # 0 luot MES, KHONG dung token dich vu (truoc: che do dich vu toi nhanh khong endpoint bang token env).
            check("E %s | %s (truoc: che do dich vu): /analyze 200 mes_login_required, can dang nhap MES, 0 luot MES, "
                  "0 luot POST /report, khong token dich vu" % (cau[:30], ten),
                  code == 200 and b.get("error") == "mes_login_required" and not CAP and not rep
                  and b.get("chat_text") == __import__("app.response_blocks", fromlist=["x"]).cau_theo_ma(
                      "mes_login_required", "en" if "yesterday" in cau else "vi") and not any(c["auth"] == "Bearer " + SVC for c in CAP),
                  (code, b.get("error"), NHANH, [(c["method"], c["path"]) for c in CAP]))
        else:
            check("E %s | %s: /analyze 200, toi DUNG nhanh khong endpoint (>=1 luot) va 0 luot POST /report"
                  % (cau[:30], ten), code == 200 and nhanh_report and not rep and b.get("error") == "mes_chua_co_api",
                  (code, b.get("error"), NHANH, [(c["method"], c["path"]) for c in CAP]))
        if mong == USER:
            # BAI 54 vong 2: token di theo CONTEXT yeu cau, khong chep vao plan -> kiem o header cua tung luot MES
            # (gop BAI 55: khong con luot POST /report -> kiem moi luot MES con lai)
            check("E %s | %s: moi luot MES mang Bearer <token nguoi hoi>" % (cau[:30], ten),
                  all(c["auth"] == "Bearer " + USER for c in CAP), [c["auth"] for c in CAP])
        check("E %s | %s: body / URL moi luot gui MES KHONG chua token" % (cau[:30], ten),
              not any(t in c["body"] + c["url"] for c in CAP for t in (USER, SVC)),
              [c["body"][:200] for c in CAP])
        check("E %s | %s: body khong co khoa auth" % (cau[:30], ten),
              all('"auth"' not in c["body"] for c in CAP), [c["body"][:200] for c in CAP])
        check("E %s | %s: token van o header Authorization" % (cau[:30], ten),
              all(c["auth"] == "Bearer " + mong for c in CAP), [c["auth"] and c["auth"][:20] for c in CAP])
        check("E %s | %s: response /analyze khong echo token" % (cau[:30], ten),
              USER not in json.dumps(b, ensure_ascii=False) and SVC not in json.dumps(b, ensure_ascii=False))

mes_api_adapter.ApiDataAdapter._execute_api = _goc_api
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
