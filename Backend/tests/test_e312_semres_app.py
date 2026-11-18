# -*- coding: utf-8 -*-
'''KHOAN-E312-SEMRES-APP-SUA-V1: app.py must not depend on the retired regex resolver.
A (AST, source only): app.py imports no semantic_resolver module, names no SemanticResolver,
   accesses no .semantic_resolver attribute, and builds its planner with None in the resolver slot.
B (/analyze, selector scripted with a hand-written ticket, planner.execute stubbed so the turn
   response carries an execution plan but NO _semantic_plan): with context debug=True and
   planner.semantic_resolver replaced by an object whose resolve() raises, the turn still
   answers 200, resolve is never called, and the debug payload is built from the turn tool plan
   (semantic entity/params from the ticket, execution plan from the decision engine).
C (direct): Planner(None, DecisionEngine(), fake adapter) still runs execute() on a schema
   tool plan and returns the adapter rows plus the schema semantic plan.
No real LLM / MES / DB. Run: python tests/test_e312_semres_app.py (from Backend).'''
import os as _os_sr, sys as _sys_sr
_sys_sr.path.insert(0, _os_sr.path.dirname(_os_sr.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast, asyncio, io, json, logging, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
fails, total = 0, 0
def check(name, cond):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name)
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_PY = os.path.join(BACKEND, "app", "app.py")
# ---------------------------------------------------------------- A: AST
src = open(APP_PY, encoding="utf-8").read()
tree = ast.parse(src)
imp_mods = []
for n in ast.walk(tree):
    if isinstance(n, ast.ImportFrom):
        imp_mods.append(n.module or "")
    elif isinstance(n, ast.Import):
        imp_mods += [a.name for a in n.names]
check("A1 app.py imports no semantic_resolver module", not any("semantic_resolver" in m for m in imp_mods))
check("A2 app.py names no SemanticResolver", not any(isinstance(n, ast.Name) and n.id == "SemanticResolver" for n in ast.walk(tree)))
check("A3 app.py accesses no .semantic_resolver attribute", not any(isinstance(n, ast.Attribute) and n.attr == "semantic_resolver" for n in ast.walk(tree)))
_planner_none = False
for n in ast.walk(tree):
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "PlannerClass" and n.args:
        _planner_none = isinstance(n.args[0], ast.Constant) and n.args[0].value is None
check("A4 planner is built with None in the resolver slot", _planner_none)
# ---------------------------------------------------------------- harness
API_KEY = "khoa-thu-e312sr"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tokE312sr-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://e312sr:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
import types as _types_sr
_stub = _types_sr.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope_sr(*a, **k):
    raise RuntimeError("e312sr: Groq must not be called except selector")
def _nope_sync_sr(*a, **k):
    raise RuntimeError("e312sr: Groq must not be called except selector")
_stub.chat_async = _nope_sr
_stub.chat_sync = _nope_sync_sr
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
import _fake_selector as fs  # noqa: E402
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
EXCH = {}
async def fake_record_exchange(**kw):
    EXCH.setdefault(kw.get("session_id"), []).append({"question": kw.get("question"), "turn_record": kw.get("turn_record"), "chat_text": str((kw.get("payload") or {}).get("chat_text") or "")})
class Ctx:
    by_sid = {}
    luu = {}
    async def get_or_create_conversation(self, **kw):
        return 1
    async def save_message(self, **kw):
        Ctx.luu.setdefault(kw.get("session_id"), []).append({"role": kw.get("role"), "content": kw.get("content")})
    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        out = []
        for e in EXCH.get(session_id, [])[-limit:]:
            out.append({"question": e.get("question"), "answer": {"turn_record": e.get("turn_record"), "chat_text": e.get("chat_text")}})
        return out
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
    async def extract_and_save_context(self, session_id, semantic_plan, execution_plan):
        return None
async def fake_intent(query):
    return {"intent": "statistic", "source": "e312sr"}
async def fake_analysis(**kw):
    return "nhan xet gia"
def fake_route(messages, *a, **kw):
    return "TRA LOI BANG CU GIA"
TODAY = gio_vn.hom_nay().isoformat()
def _ticket():
    khung = {"loai_cau": "data", "tham_chieu_cau_truoc": False,
             "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "tháng 9/2026", "thang_nguyen_van": "tháng 9", "nam_nguyen_van": "2026"}}
    return {"kind": "data", "tool": "oee", "args": {"factory": "TMS"}, "khung": khung}
TICKETS = {}
def reply_for(q):
    return TICKETS.get(q)
EXEC = {"calls": []}
async def fake_execute(req):
    EXEC["calls"].append(req)
    return {"data": [{"actualQty": 5}], "count": 1, "_execution_plan": {"entity": "oee", "filters": {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}}}
class ExplodingResolver:
    called = False
    def resolve(self, *a, **k):
        ExplodingResolver.called = True
        raise AssertionError("e312sr: resolver.resolve must not be called")
FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
 "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "execute": appmod.planner.execute,
 "resolver": appmod.planner.semantic_resolver}
def install():
    groq_keys.has_keys = lambda: True
    fs.install(reply_for)
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_record_exchange
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    appmod.planner.execute = fake_execute
    appmod.planner.semantic_resolver = ExplodingResolver()
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    cm_mod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.planner.execute = REAL["execute"]
    appmod.planner.semantic_resolver = REAL["resolver"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
client = TestClient(appmod.app, raise_server_exceptions=False)

# ---------------------------------------------------------------- C: direct Planner(None, ...)
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
class FakeAdapter:
    async def execute(self, plan):
        return [{"factoryCode": "TMS", "actualQty": 5}]
def part_c():
    check("C0 app planner resolver slot is None", appmod.planner.semantic_resolver is None)
    pl = Planner(None, DecisionEngine(), FakeAdapter())
    req = {"_tool_plan": {"entity": "oee", "tool": "oee", "kind": "data",
                          "args": {"from": "2026-09-01", "to": "2026-09-30", "factoryCode": "TMS"}},
           "context": {"factoryCode": "TMS", "mesToken": "token-test-e312sr"},
           "user_input": "oee tms september 2026", "original_input": "oee tms september 2026"}
    try:
        out = asyncio.run(pl.execute(req))
        err = None
    except Exception as e:  # noqa: BLE001
        out, err = {}, type(e).__name__ + ": " + str(e)[:120]
    check("C1 Planner(None, ...) execute runs (err=%s)" % err, err is None and isinstance(out, dict))
    check("C2 execute returns the adapter rows", (out.get("data") or [{}])[0].get("actualQty") == 5)
    check("C3 semantic plan comes from the schema tool plan", (out.get("_semantic_plan") or {}).get("entity") == "oee")
# ---------------------------------------------------------------- B: /analyze debug
def main():
    logging.getLogger().setLevel(logging.WARNING)
    part_c()
    install()
    try:
        q = "oee tms tháng 9/2026"
        sid = "e312sr-debug"
        Ctx.by_sid.pop(sid, None)
        TICKETS[q] = _ticket()
        EXEC["calls"] = []
        ExplodingResolver.called = False
        ctx = {"locale": "vi", "session_id": sid, "factoryCode": "TMS", "mesToken": "token-test-e312sr", "debug": True}
        r = goi_analyze(client, "/analyze", json={"input": q, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
        try:
            b = r.json()
        except Exception:
            b = {}
        check("B1 debug turn HTTP 200 (code=%s)" % r.status_code, r.status_code == 200)
        check("B2 resolver.resolve was never called", ExplodingResolver.called is False)
        dbg = b.get("debug") if isinstance(b, dict) else None
        check("B3 debug payload built, not debug_plan_failed (debug=%s)" % str(dbg)[:140], isinstance(dbg, dict) and dbg.get("error") != "debug_plan_failed" and isinstance(dbg.get("semantic"), dict))
        tp = (EXEC["calls"][0].get("_tool_plan") if EXEC["calls"] else None) or {}
        check("B4 debug semantic entity is the tool plan entity (%s vs %s)" % ((dbg or {}).get("semantic", {}).get("entity"), tp.get("entity")), bool(tp.get("entity")) and (dbg or {}).get("semantic", {}).get("entity") == tp.get("entity"))
        check("B5 debug semantic params carry the ticket factory", ((dbg or {}).get("semantic", {}).get("params") or {}).get("factoryCode") == "TMS")
        check("B6 debug execution plan entity matches the tool plan entity", ((dbg or {}).get("execution_plan") or {}).get("entity") == tp.get("entity"))
    finally:
        restore()
    print("%s \u2014 %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
    sys.exit(1 if fails else 0)
if __name__ == "__main__":
    main()


