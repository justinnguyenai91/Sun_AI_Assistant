# -*- coding: utf-8 -*-
"""MUSE-C35 tester 1: cau chat -> /analyze -> OEE that (MES gia o muc mes_gateway.request, LLM gia). Khong mang/DB/Groq.
Chay: python tests/test_muse_c35_t1_e2e.py (tu Backend)."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-c35t1"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokC35t1-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://c35:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.usage import meter  # noqa: E402

fails = 0
D = "2026-09-02"


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:900],))


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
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


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("c35t1: khong goi LLM ngoai chon cong cu")


DATA = {}
MES = []


async def fake_request(method, url, **kw):
    MES.append(str(url))
    for path, rows in DATA.items():
        if str(url).endswith(path):
            return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": rows, "totalPages": 1}}))
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1}}))


async def fake_post(self, url, *a, **kw):
    return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", str(url)))


async def fake_intent(query):
    return {"intent": "statistic", "source": "c35t1"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request, "finish": meter.finish_request,
        "post": httpx.AsyncClient.post}
groq_keys.has_keys = lambda: True
groq_keys.chat_async = Groq.chat_async
ts.ENABLED = True
appmod.intent_parser.parse = fake_intent
appmod.context_manager = Ctx()
history.record_exchange = fake_none
llm_router.route_llm = fake_route
synthesis.generate_analysis = fake_analysis
mes_gateway.request = fake_request
httpx.AsyncClient.post = fake_post
RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, fac, loc, data):
    DATA.clear()
    DATA.update(data)
    MES.clear()
    FC.store.clear()
    Groq.plan = {"kind": "data", "tool": "oee", "args": {"group_by": ["line", "date"]}}
    ctx = {"locale": loc, "session_id": "c35t1", "factoryCode": fac}
    r = client.post("/analyze", json={"input": text, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def cal(wt, D=D):
    return {"workCalendarSummaryItem": [{"process": {"code": "P1", "line": {"code": "L1"}}, "workDate": D,
                                         "shift": {"name": "SHIFT 1"}, "workTime": wt}]}


def po(q, D=D):
    return {"prodOrderNo": "PO1", "line": {"code": "L1"}, "planDate": D, "planQty": q, "tactTime": 60}


def scan(D=D):
    return {"prodOrderNo": "PO1", "lineCode": "L1", "actualDate": D, "serialQty": 10, "tactTime": 60, "planDate": D,
            "productionTime": D + "T03:00:00Z", "finalYn": "Y", "reflect": "Y", "process": "FINAL INSPECTION"}
SP = "/production-result/details/search"
from app.adapters.oee_service import SCAN_PATH  # noqa: E402

# moi ca mot ngay rieng: OeeService co cache theo tham so, cung ngay se doc du lieu cu
CASES = [
    ("OEE các line ngày 02/09/2026", "TMS", "vi", {"/work-calendar/search": [cal(None), cal("abc")],
                                                    "/productionOrder/search": [po(None)], SCAN_PATH: [scan()]}),
    ("What is the OEE of each production line on 2026-09-03?", "DJVN", "en", {"/work-calendar/search": [cal(True, "2026-09-03")],
                                                  "/productionOrder/search": [po("x", "2026-09-03")], SCAN_PATH: [scan("2026-09-03")]}),
    ("2026-09-04 라인별 OEE", "TMS", "ko", {"/work-calendar/search": [cal(float("nan"), "2026-09-04")],
                                          "/productionOrder/search": [po(float("inf"), "2026-09-04")], SCAN_PATH: [scan("2026-09-04")]}),
]
for text, fac, loc, data in CASES:
    code, body = ask(text, fac, loc, data)
    j = json.dumps(body, ensure_ascii=False)
    tag = "%s/%s" % (fac, loc)
    check(tag + " 200", code == 200, (code, j[:300]))
    check(tag + " MES that duoc goi (lich)", any("work-calendar" in u for u in MES), MES)
    check(tag + " co thong bao lich thieu", ("đoạn lịch" in j) or ("work calendar segments" in j) or ("calendar" in j.lower()), j[:600])
    check(tag + " co thong bao ke hoach thieu", ("thiếu số kế hoạch" in j) or ("plan quantity" in j) or ("plan" in j.lower()), j[:600])
    check(tag + " khong crash text", "Traceback" not in j and "ValueError" not in j, j[:300])
    pr = (body.get("planner_result") or {}).get("data") or body.get("data") or []
    print("INFO", tag, "rows:", json.dumps(pr, ensure_ascii=False)[:300])
# day du: khong ghi chu thieu
code, body = ask("OEE các line ngày 05/09/2026", "TMS", "vi", {"/work-calendar/search": [cal(600, "2026-09-05")],
                 "/productionOrder/search": [po(100, "2026-09-05")], SCAN_PATH: [scan("2026-09-05")]})
j = json.dumps(body, ensure_ascii=False)
check("day du 200", code == 200, j[:300])
check("day du khong ghi chu thieu", "đoạn lịch" not in j and "thiếu số kế hoạch" not in j, j[:600])
print("INFO full:", j[:500])

RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
mes_gateway.request = REAL["request"]
httpx.AsyncClient.post = REAL["post"]
if fails:
    print("KHONG DAT - %d loi" % fails)
    sys.exit(1)
print("DAT - 0 loi")
