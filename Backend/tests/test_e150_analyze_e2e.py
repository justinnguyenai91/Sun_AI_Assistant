# -*- coding: utf-8 -*-
"""E150 — end-to-end /analyze for the CT-1111 chain (GS E150 hotfix).

Probe 11/11 on 94822179: first turn of a NEW session, UI factory DJVN, question naming TMS
-> HTTP 500 UnboundLocalError (merged_ctx was bound only inside the factory-guard branch,
which runs for intents report/statistic/query; real turns carry intent "data").
This suite goes through POST /analyze (app._analyze_impl), not only the selector:
- intents data / chat-routed-to-data / statistic x tools planner (san_luong), danh_muc, dem_serial
  x new session + UI DJVN + LLM args.factory TMS trusted by khung span -> 200, TMS reaches the plan/service
- same with en / ko locale
- span-less args.factory on a new session -> not trusted, no 500.
Questions are synthetic. Run: python3 tests/test_e150_analyze_e2e.py (from Backend). No Groq / MES / DW / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # noqa: E402
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-e150"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps(BASES), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-dich-vu-e150",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://e150:x@127.0.0.1:1/khong_co",
}
POP = ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

# groq_keys.py is absent from this cut package (pre-existing: test_b108_rerun is red on
# base for the same reason). This stub only supplies import-time names; any real Groq call raises.
_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("e150: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e150: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import truy_vet_service, danh_muc_service, scan_count_service, dem_serial_service  # noqa: E402
from app.adapters import production_intraday  # noqa: E402
from app.ai import synthesis, llm_router  # noqa: E402
from app.planner import tool_selector, turn_record  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Ctx:
    """Fake session memory (B10g pattern). merge returns the request unchanged."""
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_turns(self, *a, **kw):
        return []


class Mes:
    """Fake mes_gateway.request: record URL, return 200 empty. One call = one MES hit."""

    def __init__(self):
        self.urls = []

    async def request(self, method, url, *a, **kw):
        self.urls.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()


INTENT = {"name": "data"}


async def fake_intent(query):
    return {"intent": INTENT["name"], "source": "e150"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


PLAN = {}


async def fake_select(user_input, ctx, locale):
    return copy.deepcopy(PLAN)


async def fake_prior_table(session_id, token):
    return False


PLANS = []
CAPTURE = {}


def _svc(name):
    async def _run(plan, *a, **kw):
        CAPTURE[name] = copy.deepcopy(plan)
        return {"chat_text": name + "-OK",
                "rows": [{"day": "2026-11-10", "serial": "MA-TEST-001", "count": 1, "code": "DM1"}]}
    return _run


REAL = {"intent": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
        "ctx": appmod.context_manager, "record": history.record_exchange,
        "route": llm_router.route_llm, "select": tool_selector.select,
        "prior": turn_record.has_prior_table, "data_phase": appmod.planner._data_phase,
        "tv": truy_vet_service.chay, "dm": danh_muc_service.chay,
        "sc": scan_count_service.chay, "ds": dem_serial_service.chay,
        "pi": production_intraday.run, "req": mes_gateway.request}


async def spy_data_phase(execution_plan):
    PLANS.append(json.loads(json.dumps(execution_plan, default=str)))
    return await REAL["data_phase"](execution_plan)


def install():
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    tool_selector.select = fake_select
    turn_record.has_prior_table = fake_prior_table
    appmod.planner._data_phase = spy_data_phase
    truy_vet_service.chay = _svc("truy_vet")
    danh_muc_service.chay = _svc("danh_muc")
    scan_count_service.chay = _svc("scan_count")
    dem_serial_service.chay = _svc("dem_serial")
    production_intraday.run = _svc("san_luong")
    mes_gateway.request = MES.request


def restore():
    mes_gateway.request = REAL["req"]
    appmod.intent_parser.parse = REAL["intent"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    tool_selector.select = REAL["select"]
    turn_record.has_prior_table = REAL["prior"]
    try:
        del appmod.planner._data_phase
    except AttributeError:
        pass
    truy_vet_service.chay = REAL["tv"]
    danh_muc_service.chay = REAL["dm"]
    scan_count_service.chay = REAL["sc"]
    dem_serial_service.chay = REAL["ds"]
    production_intraday.run = REAL["pi"]
    sys.modules.pop("app.ai.groq_keys", None)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, plan, ctx_extra=None, saved=None, locale="vi"):
    global PLAN
    PLAN = copy.deepcopy(plan)
    MES.urls = []
    PLANS.clear()
    CAPTURE.clear()
    Ctx.saved = dict(saved or {})
    ctx = {"locale": locale, "session_id": "e150"}
    ctx.update(ctx_extra or {})
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-e150", **ctx}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body




def has_factory(obj, code):
    if isinstance(obj, dict):
        return any((k in ("factoryCode", "factory") and v == code) or has_factory(v, code) for k, v in obj.items())
    if isinstance(obj, list):
        return any(has_factory(x, code) for x in obj)
    return False


CASES = [
    # (name, tool, extra plan keys, service capture key or None for planner path, question)
    ("planner", "san_luong", {"entity": "production"}, None, "kế hoạch sản xuất hôm nay của nhà máy TMS"),
    ("danh_muc", "danh_muc", {}, "danh_muc", "liệt kê máy của nhà máy TMS"),
    ("dem_serial", "dem_serial", {}, "dem_serial", "đếm serial hôm nay nhà máy TMS"),
]

try:
    install()
    for intent in ("data", "statistic", "query", "report", "render"):
        INTENT["name"] = intent
        for locale, span in (("vi", "nhà máy TMS"), ("en", "TMS factory"), ("ko", "TMS 공장")):
            for name, tool, extra, svc, question in CASES:
                tag = "%s/%s/%s" % (intent, locale, name)
                plan = dict(extra, kind="data", tool=tool, args={"factory": "TMS"},
                            khung={"nha_may_nguyen_van": span})
                if name == "planner":
                    # R5C: phieu that luon mang khung.thoi_gian cho ky cau hoi neu; D2 chi doc phieu.
                    plan["khung"]["thoi_gian"] = {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"}
                code, body = ask(question, plan, ctx_extra={"factoryCode": "DJVN", "session_id": "e150-" + tag},
                                 locale=locale)
                check("%s HTTP 200 (%s)" % (tag, code), code == 200)
                check("%s no needs_factory" % tag, body.get("needs_factory") is not True)
                if svc is None:
                    check("%s planner plan carries TMS" % tag, has_factory(PLANS, "TMS"))
                    check("%s planner plan not DJVN" % tag, not has_factory(PLANS, "DJVN"))
                    check("%s MES only TMS base (%s)" % (tag, MES.urls),
                          all("19083" in u for u in MES.urls) and not any("19084" in u for u in MES.urls))
                else:
                    check("%s service factory TMS (%s)" % (tag, CAPTURE.get(svc)),
                          (CAPTURE.get(svc) or {}).get("filters", {}).get("factoryCode") == "TMS")

    INTENT["name"] = "data"
    for name, tool, extra, svc, question in CASES:
        plan = dict(extra, kind="data", tool=tool, args={"factory": "TMS"})
        code, body = ask(question, plan, ctx_extra={"factoryCode": "DJVN", "session_id": "e150-nospan-" + name})
        check("no-span %s HTTP 200 (%s)" % (name, code), code == 200)
finally:
    restore()

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)
