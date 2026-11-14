# -*- coding: utf-8 -*-
"""E138-R1 — the selector receives the user's verbatim sentence (no rerun rewrite).

Synthetic questions written for this test (no real chat sentences):
- (a) a retry phrase, polite / without diacritics / misspelled: the fake selector
  is asked the exact typed sentence, with the previous question in HISTORY;
  MES is called again and the rerun note names the previous question.
- (b) a factory phrase after an answered data question: the selector is
  asked the exact typed phrase (nothing joined onto the previous question);
  the factory changed, so it is a new question with no rerun note (GS E237,
  like a period change in E138-R1 V4). A true ask-back supplement keeps the
  note: covered by tests/test_rerun_full_params.py.
- (c) an ordinary question: unchanged, no note.
- the rerun note follows the ticket (khung.tham_chieu_cau_truoc), not only the
  retry closed set: a polite retry with the ticket flag gets the note, and an
  exact retry without the flag still gets it (fallback, CAN-S2).
- no previous question / expired previous question -> no note.
- a retry never stores the retry phrase as the previous question.

Run: python3 tests/test_e138r1_cau_goc.py (from Backend). No Groq / MES / DW / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # noqa: E402
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io, json, logging, os, sys, types
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-e138r1"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tokB108-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://e138r1:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

# groq_keys.py is absent from this cut package (pre-existing: test_b108_rerun is red on
# base for the same reason). This stub only supplies import-time names; the selector
# call below replaces chat_async with the fake, any other Groq call raises.
_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("e138r1: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e138r1: Groq must not be called")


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
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name)


class FakeCache:
    def __init__(self):
        self.store, self.ttl = {}, {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
    by_sid = {}
    turns = {}

    async def get_or_create_conversation(self, **kw):
        return 1

    async def save_message(self, **kw):
        pass

    async def get_context(self, session_id):
        return dict(Ctx.by_sid.get(session_id, {}))

    async def update_context(self, session_id, updates):
        cur = Ctx.by_sid.setdefault(session_id, {})
        for k, v in (updates or {}).items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        return True

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        return list(Ctx.turns.get(session_id, []))

PLAN = {"fn": None}
SEEN = []
LAST_PROMPT = [""]
MES_CALLS = [0]
MES_ROWS = [[]]
MES_STATUS = [200]
ROW_BA01 = {"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 100, "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}


async def fake_chat(payload, timeout=None, *a, **k):
    if fs.is_selector_call(payload):
        msgs = payload.get("messages") or []
        LAST_PROMPT[0] = str(msgs[-1].get("content") or "")
        q = fs.question_of(payload)
        SEEN.append(q)
        fn = PLAN["fn"]
        plan = fn(q) if callable(fn) else fn
        return {"choices": [{"message": {"content": json.dumps(plan, ensure_ascii=False)}}]}
    raise RuntimeError("e138r1: no LLM call except tool selection")


async def fake_request(method, url, **kw):
    MES_CALLS[0] += 1
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": MES_ROWS[0], "totalElements": len(MES_ROWS[0])}))
    return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "e138r1"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "fake comment"


def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
 "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    mes_gateway.request = REAL["request"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def plan_q1(flag=False):
    kh = {"tham_chieu_cau_truoc": True} if flag else {}
    return fs.data("san_luong", {"group_by": ["line"], "line": "BA01"},
                    period=fs.named("tháng 8/2026", month="tháng 8", year="2026"),
                    chi_so=["actual_production_qty"], **kh)


def plan_q1_djvn(flag=False):
    kh = {"tham_chieu_cau_truoc": True, "nha_may_nguyen_van": "DJVN"} if flag else {}
    return fs.data("san_luong", {"group_by": ["line"], "line": "BA01", "factory": "DJVN"},
                    period=fs.named("tháng 8/2026", month="tháng 8", year="2026"),
                    chi_so=["actual_production_qty"], **kh)


def plan_q2(flag=False):
    kh = {"tham_chieu_cau_truoc": True} if flag else {}
    return fs.data("san_luong", {"group_by": ["line"], "line": "BA02"},
                    period=fs.named("tháng 9/2026", month="tháng 9", year="2026"),
                    chi_so=["actual_production_qty"], **kh)


def ask(text, plan, sid, factory="TMS", locale="vi"):
    PLAN["fn"] = plan
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    ctx = {"locale": locale, "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **ctx}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def record_turn(sid, text):
    Ctx.turns.setdefault(sid, []).append({"question": text, "answer": "fake"})


def _filters(body):
    return ((body.get("decision") or {}).get("filters") or {})


def _note(body):
    return str(body.get("rerun_note") or "") + " " + str(body.get("chat_text") or "")


def _names_previous(body, question):
    """The rerun turn names the previous question. E214: an ask-back payload
    carries it only as the chat_text prefix (no rerun_note / rerun_question);
    any other payload keeps rerun_question plus the note."""
    if (body.get("intent") or {}).get("intent") == "clarify":
        return (str(body.get("chat_text") or "").startswith("Câu trước: %s —" % question)
                and not body.get("rerun_question") and not body.get("rerun_note"))
    return body.get("rerun_question") == question and question in _note(body)


def _reset(sid):
    Ctx.by_sid.pop(sid, None)
    Ctx.turns.pop(sid, None)
    FC.store.clear()
    MES_CALLS[0] = 0
    MES_ROWS[0] = [ROW_BA01]
    MES_STATUS[0] = 200

Q1 = "sản lượng line BA01 tháng 8/2026"
Q2 = "sản lượng line BA02 tháng 9/2026"


def sc_retry_phrases():
    sid = "e138r1-retry"
    _reset(sid)
    ask(Q1, plan_q1(), sid)
    record_turn(sid, Q1)
    code, b = ask("thử lại nhé", plan_q1(flag=True), sid)
    check("A1 polite retry: selector asked verbatim", SEEN[-1] == "thử lại nhé")
    check("A2 polite retry: HISTORY has previous question", Q1 in (LAST_PROMPT[0] or ""))
    check("A4 polite retry with ticket flag: note names previous question",
          _names_previous(b, Q1))
    record_turn(sid, "thử lại nhé")
    code, b = ask("thu lai", plan_q1(flag=True), sid)
    check("A5 no-diacritics retry: selector asked verbatim", SEEN[-1] == "thu lai")
    record_turn(sid, "thu lai")
    code, b = ask("thử lịa", plan_q1(flag=True), sid)
    check("A6 misspelled retry: selector asked verbatim", SEEN[-1] == "thử lịa")
    record_turn(sid, "thử lịa")
    code, b = ask("thử lại", plan_q1(), sid)
    check("A7 exact retry without ticket flag: note still present", _names_previous(b, Q1))
    check("A8 retry never stores the retry phrase as previous question",
          (Ctx.by_sid.get(sid, {}).get("previous_question") or {}).get("question") == Q1)


def sc_supplement():
    sid = "e138r1-supplement"
    _reset(sid)
    ask(Q1, plan_q1(), sid)
    record_turn(sid, Q1)
    code, b = ask("của nhà máy DJVN", plan_q1_djvn(flag=True), sid)
    check("B1 supplement: selector asked verbatim, nothing joined", SEEN[-1] == "của nhà máy DJVN")
    check("B3 factory change after an answered turn: no rerun note (GS E237)", not _names_previous(b, Q1))


def sc_ordinary():
    sid = "e138r1-ordinary"
    _reset(sid)
    code, b = ask(Q2, plan_q2(), sid)
    check("C1 ordinary: selector asked verbatim", SEEN[-1] == Q2)
    check("C2 ordinary: no rerun note", not b.get("rerun_note") and "rerun_question" not in b)


def sc_no_previous():
    sid = "e138r1-noprev"
    _reset(sid)
    code, b = ask("thử lại", plan_q1(flag=True), sid)
    check("D1 retry with no previous question: no note", not b.get("rerun_note") and "rerun_question" not in b)
    sid = "e138r1-expired"
    _reset(sid)
    Ctx.by_sid[sid] = {"previous_question": {"question": Q1, "recorded_at": "2020-01-01T00:00:00+07:00"}}
    code, b = ask("thử lại", plan_q1(flag=True), sid)
    check("D2 retry with expired previous question: no note", not b.get("rerun_note") and "rerun_question" not in b)


try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_retry_phrases()
    sc_supplement()
    sc_ordinary()
    sc_no_previous()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
