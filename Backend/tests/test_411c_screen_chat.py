# -*- coding: utf-8 -*-
"""KHOAN-411C — the man_hinh plan is answered through /analyze (slice C).

The branch in app.py runs screen_service.answer_screen_question for a
validated man_hinh plan (flag on + asker identified by email) and builds
the answer from fixed khung_tra_loi sentences only: a row table, the B54
source note (screen code + name, path without host, parameters actually
sent, VN period) and a field-level "why" sentence, in vi/en/ko.

Questions name the screen by CODE (a legitimate question form per
tools.yaml: "screen code such as PP01010101"). Short menu names do not
resolve in slice B (find_screens matches the full menu label only) — see
CAN-S2 item 7; the number cases here use code spans, which _validate
accepts and find_screens resolves.

Run from Backend: python3 tests/test_411c_screen_chat.py — no Groq /
real MES / DW / Redis / DB. The fake MES answers the role lookup with a
hand-written permission tree and the screen API with hand-written rows.
"""
import asyncio
import io
import json
import os
import re
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-411c"
APP_ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({
        "TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19083"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-411c",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
}
POP = ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
       "MES_FACTORY_API_CODES", "TRA_KHO_CHAT")
FLAG = "HOI_MAN_HINH"
SAVED = {k: os.environ.get(k) for k in list(APP_ENV) + list(POP) + [FLAG]}
os.environ.update(APP_ENV)
for _k in POP:
    os.environ.pop(_k, None)

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra if extra is not None else "")


def set_flag(value):
    if value is None:
        os.environ.pop(FLAG, None)
    else:
        os.environ[FLAG] = value


# ------------------------------------------------------------- groq stub
_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("411c: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("411c: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from _goi_analyze import goi_analyze  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.mes_screens import read_client, screen_service  # noqa: E402
from app.mes_screens.catalog import load_catalog  # noqa: E402
from app.mes_screens.role_screens import RoleScreens, clear_role_cache  # noqa: E402
from app.planner import turn_record  # noqa: E402

CATALOG = load_catalog()
EMAIL = "tester@example.com"
ROWS_PO = [{"poNo": "PO-1", "qty": 13}, {"poNo": "PO-2", "qty": 17}]

# The fake selector answers from this case state; the fake MES answers
# from it too. Each case sets it through _setup().
CURRENT = {"span": "PP01020101", "factory": "TMS",
            "role_codes": {"PP01020101"}, "rows": ROWS_PO}

class Ctx:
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
    def __init__(self):
        self.urls = []
        self.screen_urls = []

    async def request(self, method, url, *a, **kw):
        self.urls.append(url)
        if "/user/email/" in url:
            nodes = []
            for code in sorted(CURRENT["role_codes"]):
                scr = CATALOG.get("FAC01", code) or CATALOG.get("DJVN1", code)
                name = str(scr.menu_en).split(">")[-1].strip() if scr else code
                nodes.append({"name": name, "kind": "PAGE", "permissions": ["READ"],
                              "description": "/pages/" + code, "subFeatures": []})
            body = {"data": {"profile": {"code": "R411C", "name": "Tester",
                                          "featureGroupPermission": nodes}}}
            return mes_gateway.CachedResponse(200, json.dumps(body))
        self.screen_urls.append(url)
        # A real MES screen API answers rows at the top level (no
        # "data" wrapper); _parse_body keeps the body as parsed.
        return mes_gateway.CachedResponse(
            200, json.dumps({"rows": CURRENT["rows"],
                               "total": len(CURRENT["rows"])}))


MES = Mes()
REAL_APP = {"intent": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
            "ctx": appmod.context_manager, "record": history.record_exchange,
            "route": llm_router.route_llm, "select": ts.select,
            "prior": turn_record.has_prior_table, "req": mes_gateway.request}


async def fake_intent(query):
    return {"intent": "data", "source": "411c"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


async def fake_select(user_input, ctx, locale):
    plan = ts._validate({"kind": "data", "tool": "man_hinh",
                         "args": {"factory": CURRENT["factory"],
                                  "screen": CURRENT["span"]}},
                        {}, question=user_input)
    if plan:
        # Like the real select: dates come from the question text, never
        # from the fake selector (reconcile fills from/to from the text).
        plan = ts.reconcile_with_text(plan, user_input, ctx)
    return plan


async def fake_prior(session_id, token):
    return False


def _setup(span, factory, role_codes, rows):
    CURRENT.update({"span": span, "factory": factory,
                    "role_codes": set(role_codes), "rows": rows})
    MES.urls = []
    MES.screen_urls = []
    clear_role_cache()


def _analyze(client, question, locale, session):
    r = goi_analyze(client, "/analyze",
                    json={"input": question,
                          "context": {"mesToken": "token-test-411c", "locale": locale,
                                      "session_id": session, "factoryCode": CURRENT["factory"],
                                      "userId": EMAIL}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


def _text(body):
    return str(body.get("chat_text") or "")


def _has_source(text):
    """The B54 source note is present: the marker word and the screen code."""
    return ("Nguồn:" in text or "Source:" in text or "출처:" in text) \
        and "PP01020101" in text


# The answer follows the question's language (effective_locale), so
# each locale gets its own question. Dates stay DD/MM/YYYY, which
# reconcile reads in every language.
Q_NUM = ("On screen PP01020101, how many production orders were there "
         "at TMS from 01/11/2026 to 07/11/2026?")
Q_NUM_VI = ("Trên màn hình PP01020101, TMS có bao nhiêu lệnh sản xuất "
            "từ 01/11/2026 đến 07/11/2026?")
Q_NUM_KO = ("PP01020101 화면에서 TMS 생산 오더는 01/11/2026 - "
            "07/11/2026 몇 개입니까?")  # reconcile reads spaced DD/MM/YYYY
Q_ASK = "Trên màn hình PP01020101, TMS có bao nhiêu lệnh sản xuất?"
Q_MASKED = ("Trên màn hình MM01010201, DJVN có bao nhiêu lệnh mua hàng "
            "từ 01/11/2026 đến 07/11/2026?")
Q_UNKNOWN = ("Trên màn hình ABC123, TMS có bao nhiêu lệnh sản xuất "
              "từ 01/11/2026 đến 07/11/2026?")

try:
    set_flag("1")
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    ts.select = fake_select
    turn_record.has_prior_table = fake_prior
    mes_gateway.request = MES.request
    client = TestClient(appmod.app, raise_server_exceptions=False)

    # ---------------------------------------------------------- number (vi)
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_NUM_VI, "vi", "411c-num-vi")
    check("number vi: HTTP 200", st == 200, st)
    check("number vi: the fake rows come back", body.get("planner_result", {}).get("data") == ROWS_PO,
          body.get("planner_result"))
    check("number vi: the numbers are the data's own (13, 17)",
          "13" in json.dumps(body.get("blocks") or [], ensure_ascii=False)
          and "17" in json.dumps(body.get("blocks") or [], ensure_ascii=False),
          json.dumps(body.get("blocks") or [], ensure_ascii=False)[:400])
    check("number vi: source note has code + name + path + params + VN period",
          "Nguồn:" in _text(body) and "PP01020101" in _text(body)
          and "Production Order" in _text(body)
          and "/api/rest/v1/productionOrder/search" in _text(body)
          and "from=2026-11-01" in _text(body) and "to=2026-11-07" in _text(body)
          and "01/11/2026-07/11/2026" in _text(body), _text(body))
    check("number vi: exactly one role fetch + one screen read",
          len(MES.urls) == 2 and len(MES.screen_urls) == 1
          and "productionOrder/search" in MES.screen_urls[0], MES.urls)
    check("number vi: decision is a table of the screen entity",
          (body.get("decision") or {}).get("mode") == "table"
          and (body.get("decision") or {}).get("entity") == "mes_screen", body.get("decision"))
    blocks = body.get("blocks") or []
    check("number vi: a source block names the screen code",
          any("PP01020101" in json.dumps(b, ensure_ascii=False) for b in blocks), blocks)

    # ---------------------------------------------------------- number (en)
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_NUM, "en", "411c-num-en")
    check("number en: HTTP 200 and the source note is English",
          st == 200 and "Source:" in _text(body) and "PP01020101" in _text(body), _text(body))

    # ---------------------------------------------------------- number (ko)
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_NUM_KO, "ko", "411c-num-ko")
    check("number ko: HTTP 200 and the source note is Korean",
          st == 200 and "출처:" in _text(body) and "PP01020101" in _text(body), _text(body))

    # ------------------------------------------------------- ask back (period)
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_ASK, "vi", "411c-ask")
    check("ask period: HTTP 200 + needs_clarification",
          st == 200 and body.get("needs_clarification") is True, st)
    check("ask period: missing is exactly from/to",
          body.get("missing") == ["from", "to"], body.get("missing"))
    check("ask period: the sentence names the period and suggests a date",
          "từ ngày" in _text(body) and re.search(r"\d{2}/\d{2}/\d{4}", _text(body)) is not None,
          _text(body))
    check("ask period: no MES screen call was made", MES.screen_urls == [], MES.screen_urls)

    # ------------------------------------------------------- no permission
    _setup("PP01020101", "TMS", {"MM01010405"}, ROWS_PO)
    st, body = _analyze(client, Q_NUM_VI, "vi", "411c-noperm")
    check("no permission: HTTP 200 + the fixed no-permission sentence",
          st == 200 and "không có quyền xem màn hình" in _text(body), _text(body))
    check("no permission: no MES screen call was made", MES.screen_urls == [], MES.screen_urls)
    check("no permission: no rows come back", body.get("planner_result", {}).get("data") == [],
          body.get("planner_result"))

    # ------------------------------------------------------- blocked (masked)
    _setup("MM01010201", "DJVN", {"MM01010201"}, ROWS_PO)
    st, body = _analyze(client, Q_MASKED, "vi", "411c-blocked")
    check("blocked masked: HTTP 200 + the fixed blocked sentence",
          st == 200 and "chưa lấy số liệu" in _text(body), _text(body))
    check("blocked masked: no MES screen call was made", MES.screen_urls == [], MES.screen_urls)
    check("blocked masked: no rows come back", body.get("planner_result", {}).get("data") == [],
          body.get("planner_result"))

    # ------------------------------------------------------- unknown screen
    _setup("ABC123", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_UNKNOWN, "vi", "411c-unknown")
    check("unknown screen: HTTP 200 + needs_clarification",
          st == 200 and body.get("needs_clarification") is True, st)
    check("unknown screen: missing is exactly screen",
          body.get("missing") == ["screen"], body.get("missing"))
    check("unknown screen: the sentence suggests a known screen",
          "Production Order" in _text(body) and "PP01020101" in _text(body), _text(body))

    # ------------------------------------------------------- flag off
    set_flag(None)
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_NUM, "vi", "411c-off")
    # Flag off: _validate drops man_hinh, so no screen plan exists and
    # the turn never reaches the screen branch (no MES call, no screen
    # data, no source note); the normal pipeline answers instead.
    check("flag off: no MES call at all", MES.urls == [], MES.urls)
    check("flag off: no screen rows come back",
          body.get("planner_result", {}).get("data") == [], body.get("planner_result"))
    check("flag off: the answer names no screen",
          "PP01020101" not in _text(body), _text(body))
    set_flag("1")

    # ------------------------------------------- mutation (a): source note
    _real_source = appmod.ktl.khoi_nguon_man_hinh
    try:
        appmod.ktl.khoi_nguon_man_hinh = lambda *a, **k: ""
        _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
        st, body = _analyze(client, Q_NUM_VI, "vi", "411c-mut-src")
        check("mutation (a): dropping the source note removes it from the answer",
              st == 200 and "Nguồn:" not in _text(body), _text(body))
        check("mutation (a): the source check catches the dropped note",
              not _has_source(_text(body)), _text(body))
    finally:
        appmod.ktl.khoi_nguon_man_hinh = _real_source
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    st, body = _analyze(client, Q_NUM_VI, "vi", "411c-mut-src-ok")
    check("mutation (a): the source note is back once the builder is restored",
          _has_source(_text(body)), _text(body))

    # --------------------------------------- mutation (b): counter reset
    _real_reset = screen_service.reset_turn_calls

    async def _fake_mes(*a, **k):
        return {"status": 200, "data": {"rows": ROWS_PO, "total": 2}}

    _role = RoleScreens(role_code="R411C", role_name="Tester",
                        screens={"PP01020101": "Production Order"})
    # The real read path (no injected mes): read_screen_api counts the
    # call against the turn counter, so an exhausted counter blocks.
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    try:
        screen_service.reset_turn_calls = lambda: None
        read_client._TURN_CALLS.set(3)
        r = asyncio.run(screen_service.answer_screen_question(
            "PP01020101", "FAC01", EMAIL, {"from": "2026-11-01", "to": "2026-11-07"},
            {"Authorization": "Bearer token-test-411c"}))
        check("mutation (b): without the reset an exhausted counter blocks the read",
              r.get("kind") == "blocked" and r.get("reason") == "turn_call_limit", r)
    finally:
        screen_service.reset_turn_calls = _real_reset
    _setup("PP01020101", "TMS", {"PP01020101"}, ROWS_PO)
    read_client._TURN_CALLS.set(3)
    r = asyncio.run(screen_service.answer_screen_question(
        "PP01020101", "FAC01", EMAIL, {"from": "2026-11-01", "to": "2026-11-07"},
        {"Authorization": "Bearer token-test-411c"}))
    check("mutation (b): with the reset the same exhausted counter answers again",
          r.get("kind") == "ready" and r.get("rows") == ROWS_PO, r)
finally:
    mes_gateway.request = REAL_APP["req"]
    appmod.intent_parser.parse = REAL_APP["intent"]
    synthesis.generate_analysis = REAL_APP["analysis"]
    appmod.context_manager = REAL_APP["ctx"]
    history.record_exchange = REAL_APP["record"]
    llm_router.route_llm = REAL_APP["route"]
    ts.select = REAL_APP["select"]
    turn_record.has_prior_table = REAL_APP["prior"]
    sys.modules.pop("app.ai.groq_keys", None)
    set_flag(None)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)
