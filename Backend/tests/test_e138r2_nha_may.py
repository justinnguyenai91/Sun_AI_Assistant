# -*- coding: utf-8 -*-
"""E138-R2 — one factory source: LLM args.factory (M1 round 2, trust law round 3).

Branches x scenarios (questions are synthetic, written for this test):
- truy_vet, danh_muc, scan_count, san_luong+time_window, dem_serial, planner path
  x (a) args.factory=TMS + session TMS + UI DJVN + no factory in text -> TMS (branch: trusted as known; planner case also carries khung)
    (b) args.factory=TMS + khung.nha_may_nguyen_van + DJVN token inside the object phrase -> TMS (trusted: span)
    (c) no args.factory + session TMS -> TMS
    (d) no args.factory + no session -> ask back for the factory
- unit table for _resolve_turn_factory (input classes + trust law)
- multi-factory question keeps the current route; B7 keeps the ticket signal.
Run: python3 tests/test_e138r2_nha_may.py (from Backend). No Groq / MES / DW / Redis / DB.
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

API_KEY = "khoa-thu-e138r2"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps(BASES), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-dich-vu-e138r2",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://e138r2:x@127.0.0.1:1/khong_co",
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
    raise RuntimeError("e138r2: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e138r2: Groq must not be called")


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


async def fake_intent(query):
    return {"intent": "statistic", "source": "e138r2"}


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
    ctx = {"locale": locale, "session_id": "e138r2"}
    ctx.update(ctx_extra or {})
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-e138r2", **ctx}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


HOI_VI = appmod._hoi_nha_may("vi")


def fac_of(body):
    try:
        return (body.get("decision") or {}).get("filters", {}).get("factoryCode")
    except Exception:
        return None


def plan_has_factory(plans, code):
    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("factoryCode", "factory") and v == code:
                    return True
                if walk(v):
                    return True
        elif isinstance(o, list):
            return any(walk(x) for x in o)
        return False
    return any(walk(p) for p in plans)


def branch(name, tool, base_args, q_a, q_b, svc_key):
    plan = {"kind": "data", "tool": tool, "args": dict(base_args, factory="TMS")}
    plan_khung = {"kind": "data", "tool": tool, "args": dict(base_args, factory="TMS"),
                  "khung": {"nha_may_nguyen_van": "nhà máy TMS"}}
    code, body = ask(q_a, plan, ctx_extra={"factoryCode": "DJVN"}, saved={"factory_code": "TMS"})
    check("%s (a) HTTP 200 (%s)" % (name, code), code == 200)
    check("%s (a) service factory TMS (%s)" % (name, CAPTURE.get(svc_key)),
          (CAPTURE.get(svc_key) or {}).get("filters", {}).get("factoryCode") == "TMS")
    check("%s (a) decision factory TMS (%s)" % (name, fac_of(body)), fac_of(body) == "TMS")
    code, body = ask(q_b, plan_khung, ctx_extra={"factoryCode": "DJVN"})
    check("%s (b) service factory TMS" % name,
          (CAPTURE.get(svc_key) or {}).get("filters", {}).get("factoryCode") == "TMS")
    check("%s (b) decision factory TMS (%s)" % (name, fac_of(body)), fac_of(body) == "TMS")
    plan_c = {"kind": "data", "tool": tool, "args": dict(base_args)}
    code, body = ask(q_a, plan_c, saved={"factory_code": "TMS"})
    check("%s (c) service factory TMS" % name,
          (CAPTURE.get(svc_key) or {}).get("filters", {}).get("factoryCode") == "TMS")
    check("%s (c) decision factory TMS (%s)" % (name, fac_of(body)), fac_of(body) == "TMS")
    code, body = ask(q_a, plan_c)
    check("%s (d) needs_factory (%s)" % (name, body.get("needs_factory")), body.get("needs_factory") is True)
    check("%s (d) ask-back text" % name, body.get("chat_text") == HOI_VI)
    check("%s (d) service not called" % name, svc_key not in CAPTURE)


try:
    install()
    R = appmod._resolve_turn_factory
    check("unit plan args TMS untrusted", R({"kind": "data", "args": {"factory": "TMS"}}) is None)
    check("unit trusted by khung", R({"kind": "data", "args": {"factory": "TMS"}, "khung": {"nha_may_nguyen_van": "nhà máy TMS"}}) == "TMS")
    check("unit trusted by khung list", R({"kind": "data", "args": {"factory": "TMS"}, "khung": {"nha_may_nguyen_van": ["nhà máy TMS"]}}) == "TMS")
    check("unit khung empty", R({"kind": "data", "args": {"factory": "TMS"}, "khung": {"nha_may_nguyen_van": "  "}}) is None)
    check("unit trusted by known", R({"kind": "data", "args": {"factory": "TMS"}}, "TMS") == "TMS")
    check("unit args lower/space untrusted", R({"factory": " tms "}) is None)
    check("unit plan lower untrusted", R({"kind": "data", "args": {"factory": "djvn"}}) is None)
    check("unit non-code", R({"factory": "KHONG-PHAI-MA"}) is None)
    check("unit empty", R({"factory": ""}) is None)
    check("unit none value", R({"factory": None}) is None)
    check("unit missing key", R({}) is None)
    check("unit None plan", R(None) is None)
    check("unit list", R({"factory": ["TMS"]}) is None)
    check("unit number", R({"factory": 123}) is None)
    check("unit raw value", R(" tms ") == "TMS")
    check("unit untrusted args falls to fallback", R({"factory": "TMS"}, "DJVN") == "DJVN")
    check("unit fallback next", R({"factory": "KHONG"}, "DJVN") == "DJVN")
    check("unit fallback session", R(None, None, "TMS") == "TMS")
    check("unit fallback none", R(None, None) is None)

    branch("truy_vet", "truy_vet", {"ma": "MA-TEST-001"},
           "truy vết serial MA-TEST-001", "truy vết serial MA-TEST-001 của máy DJVN", "truy_vet")
    branch("danh_muc", "danh_muc", {},
           "liệt kê máy", "liệt kê máy ở nhà máy DJVN", "danh_muc")
    branch("scan_count", "scan_count", {},
           "đếm lượt quét", "đếm lượt quét ở nhà máy DJVN", "scan_count")
    branch("khung_gio", "san_luong", {"time_window": {"start": "06:00", "end": "14:00", "day": "2026-11-10"}},
           "sản lượng từ 6 giờ đến 14 giờ", "sản lượng từ 6 giờ đến 14 giờ ở nhà máy DJVN", "san_luong")
    branch("dem_serial", "dem_serial", {},
           "đếm serial", "đếm serial máy DJVN", "dem_serial")

    # R5C: phieu that luon mang khung.thoi_gian cho ky cau hoi neu; D2 chi doc phieu,
    # khong doc lai cau tho nhu truoc — phieu gia thieu khung nay thi luot hoi ky chan dung luot.
    _tg_t9 = {"kieu": "ky_lich", "nguyen_van": "tháng 9", "don_vi": "thang", "vi_tri": "truoc"}
    plan_ab = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "TMS"}}
    plan_ab_khung = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "TMS"},
                     "khung": {"nha_may_nguyen_van": "nhà máy TMS", "thoi_gian": dict(_tg_t9)}}
    code, body = ask("sản lượng tháng 9", plan_ab_khung, ctx_extra={"factoryCode": "DJVN"}, saved={"factory_code": "TMS"})
    check("planner (a) HTTP 200 (%s)" % code, code == 200)
    check("planner (a) no needs_factory (%s)" % body.get("needs_factory"), body.get("needs_factory") is not True)
    check("planner (a) plan carries TMS (%s)" % len(PLANS), plan_has_factory(PLANS, "TMS"))
    check("planner (a) MES only TMS base (%s)" % MES.urls,
          all("19083" in u for u in MES.urls) and not any("19084" in u for u in MES.urls))
    code, body = ask("sản lượng tháng 9 ở nhà máy DJVN", plan_ab_khung, ctx_extra={"factoryCode": "DJVN"})
    check("planner (b) no needs_factory", body.get("needs_factory") is not True)
    check("planner (b) plan carries TMS", plan_has_factory(PLANS, "TMS"))
    plan_c = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {},
              "khung": {"thoi_gian": dict(_tg_t9)}}
    code, body = ask("sản lượng tháng 9", plan_c, saved={"factory_code": "TMS"})
    check("planner (c) needs_factory like 4b (%s)" % body.get("needs_factory"), body.get("needs_factory") is True)
    check("planner (c) ask-back text", body.get("chat_text") == HOI_VI)
    check("planner (c) 0 MES (%s)" % MES.urls, MES.urls == [])
    code, body = ask("sản lượng tháng 9", plan_c)
    check("planner (d) needs_factory", body.get("needs_factory") is True)
    check("planner (d) ask-back text", body.get("chat_text") == HOI_VI)
    check("planner (d) planner not reached", PLANS == [])

    plan_multi = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {},
                  "khung": {"thoi_gian": dict(_tg_t9)}}
    code, body = ask("so sánh sản lượng tháng 9 nhà máy DJVN và TMS", plan_multi,
                    ctx_extra={"factoryCode": "DJVN", "factoryCodes": ["DJVN", "TMS"]})
    check("multi no needs_factory", body.get("needs_factory") is not True)
    check("multi fan-out DJVN", plan_has_factory(PLANS, "DJVN"))
    check("multi fan-out TMS", plan_has_factory(PLANS, "TMS"))
    check("multi MES both bases (%s)" % MES.urls,
          any("19083" in u for u in MES.urls) and any("19084" in u for u in MES.urls))

    code, body = ask("sản lượng nhà máy của tôi tháng 9", plan_ab_khung, ctx_extra={"factoryCode": "DJVN"})
    check("B7 args factory: no needs_profile (%s)" % body.get("needs_profile"), body.get("needs_profile") is not True)
    check("B7 args factory: proceeds", body.get("needs_factory") is not True)
    code, body = ask("sản lượng nhà máy của tôi tháng 9", plan_c)
    check("B7 no args: needs_profile (%s)" % body.get("needs_profile"), body.get("needs_profile") is True)
    check("B7 no args: profile_field factory (%s)" % body.get("profile_field"), body.get("profile_field") == "factory")
finally:
    restore()

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)
