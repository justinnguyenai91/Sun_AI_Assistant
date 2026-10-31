# -*- coding: utf-8 -*-
"""MUSE-B108: thu lai va sua cau cho luot ngay truoc, qua /analyze that.
Ky vong tu de bai: thu lai chay lai dung cau truoc va goi lai MES; sua nha may /
ky / line chi doi phan do; sua mo ho khong doan; khong luot truoc / qua han thi
la cau moi; cam on khong ghi de cau truoc; dang cho bo sung ma thu lai thi chay
lai cau dang cho. Chay: python tests/test_b108_thu_lai.py (tu Backend)."""
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io, json, logging, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-b108"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tokB108-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://b108:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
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
class Groq:
    plan = None
    asked = []
    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b108: khong goi LLM ngoai chon cong cu")
MES_CALLS = [0]
MES_ROWS = [[]]
MES_STATUS = [200]
async def fake_request(method, url, **kw):
    MES_CALLS[0] += 1
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": MES_ROWS[0], "totalElements": len(MES_ROWS[0])}))
    return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": []}))
async def fake_intent(query):
    return {"intent": "statistic", "source": "b108"}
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
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request}
def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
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
P_SL_LINE = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}
def ask(text, plan, sid, factory="TMS", locale="vi"):
    Groq.plan, Groq.asked = plan, []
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
def _filters(body):
    return ((body.get("decision") or {}).get("filters") or {})
def _asked():
    return Groq.asked[0] if Groq.asked else ""
def _note(body):
    return str(body.get("rerun_note") or "") + " " + str(body.get("chat_text") or "")
def _blocks_text(body):
    out = []
    for b in body.get("blocks") or []:
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("content"), str):
            out.append(b["content"])
    return " ".join(out)
def _reset(sid):
    Ctx.by_sid.pop(sid, None)
    FC.store.clear()
    MES_CALLS[0] = 0
    MES_ROWS[0] = []
    MES_STATUS[0] = 200
def sc_retry():
    sid = "b108-retry"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    code, b1 = ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    check("R1 luot 1 co MES (%s %s)" % (code, c1), code == 200 and c1 >= 1)
    code, b2 = ask("thử lại", P_SL_LINE, sid)
    check("R2 thu lai chay lai dung cau (%s)" % _asked(), q in _asked())
    check("R3 thu lai goi lai MES (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1)
    check("R4 thu lai noi ro cau chay lai (%s)" % _note(b2)[:120], q in _note(b2))
    f1, f2 = _filters(b1), _filters(b2)
    check("R5 thu lai giu loc (%s %s)" % (f1, f2), f2.get("factoryCode") == f1.get("factoryCode") and str(f2.get("from"))[:7] == "2026-08")
def sc_fresh():
    sid = "b108-fresh"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    MES_ROWS[0] = [{"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 100, "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}]
    ask(q, P_SL_LINE, sid)
    MES_ROWS[0] = [{"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 200, "actualQty": 190, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}]
    code, b2 = ask("thử lại", P_SL_LINE, sid)
    rows = (b2.get("planner_result") or {}).get("data") or []
    ke = [r for r in rows if isinstance(r, dict) and r.get("lineCode") == "BA01"]
    ke_hoach = ke[0].get("totalPlanQty") if ke else None
    check("F1 thu lai lay so moi, khong phat lai cu (%s)" % (ke_hoach,), ke_hoach == 200.0)
def sc_sua():
    sid = "b108-sua"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    ask(q, P_SL_LINE, sid)
    code, b = ask("ý tôi là DJVN", P_SL_LINE, sid)
    check("S1 sua nha may -> DJVN (%s %s)" % (_asked(), _filters(b)), "DJVN" in _asked() and _filters(b).get("factoryCode") == "DJVN")
    check("S2 sua nha may giu ky thang 8 (%s)" % _filters(b), str(_filters(b).get("from"))[:7] == "2026-08")
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    code, b = ask("không, tháng 9", P_SL_LINE, sid)
    check("S3 sua ky -> thang 9 (%s %s)" % (_asked(), _filters(b)), "tháng 9" in _asked() and str(_filters(b).get("from"))[:7] == "2026-09")
    check("S4 sua ky giu line BA01 (%s)" % _filters(b), "BA01" in str(_filters(b)))
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    code, b = ask("I meant line BA02", P_SL_LINE, sid)
    check("S5 sua line -> BA02 (%s %s)" % (_asked(), _filters(b)), "BA02" in _asked() and "BA02" in str(_filters(b)))
    check("S6 sua line giu ky thang 8 (%s)" % _filters(b), str(_filters(b).get("from"))[:7] == "2026-08")
def sc_khac():
    sid = "b108-khac"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    ask("cảm ơn", {"kind": "chat"}, sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("K1 cam on khong ghi de: thu lai van chay Q (%s)" % _asked(), q in _asked())
    check("K2 cam on khong goi MES (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1)
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    code, b = ask("không phải", {"kind": "chat"}, sid)
    check("K3 sua mo ho khong chay lai MES (%s)" % MES_CALLS[0], MES_CALLS[0] == c1)
    check("K4 sua mo ho khong ghi chu chay lai (%s)" % _note(b)[:80], q not in _note(b))
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("K5 sau sua mo ho, thu lai van chay Q (%s)" % _asked(), q in _asked())
    _reset(sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("K6 khong luot truoc thi la cau moi (%s)" % _asked(), "thử lại" in _asked() and q not in _note(b))
    _reset(sid)
    Ctx.by_sid[sid] = {"cau_truoc": {"cau": q, "luc": "2020-01-01T00:00:00+07:00"}}
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("K7 qua han thi la cau moi (%s)" % _asked(), "thử lại" in _asked() and q not in _note(b))
def sc_cho_ko():
    from datetime import datetime, timedelta, timezone
    sid = "b108-cho"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    now = datetime.now(timezone(timedelta(hours=7))).isoformat()
    Ctx.by_sid[sid] = {"cho_bo_sung": {"tool": "san_luong", "cau_goc": q, "thieu": "khung_gio", "luc": now}, "factory_code": "TMS"}
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("C1 dang cho ma thu lai -> chay cau dang cho (%s)" % _asked(), q in _asked())
    sid = "b108-ko"
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    code, b = ask("다시 해줘", P_SL_LINE, sid)
    check("C2 thu lai tieng Han chay lai Q (%s)" % _asked(), q in _asked())
    sid = "b108-loi"
    _reset(sid)
    MES_STATUS[0] = 500
    ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    MES_STATUS[0] = 200
    code, b = ask("try again", P_SL_LINE, sid)
    check("C3 thu lai sau MES loi goi lai MES (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1 and q in _asked())
def sc_vong2():
    sid = "b108-v2-hoilai"
    _reset(sid)
    q = "sản lượng line BA01"
    ask(q, P_SL_LINE, sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("V1 thu lai -> hoi lai thieu ky co ghi chu (%s)" % _note(b)[:120], q in _note(b) and b.get("rerun_question") == q)
    check("V2 thu lai -> hoi lai thieu ky co ghi chu trong blocks (%s)" % _blocks_text(b)[:120], q in _blocks_text(b))
    sid = "b108-v2-khongdulieu"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    MES_ROWS[0] = []
    ask(q, P_SL_LINE, sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("V3 thu lai -> khong du lieu co ghi chu (%s)" % _note(b)[:120], q in _note(b) and b.get("rerun_question") == q)
    check("V4 thu lai -> khong du lieu co ghi chu trong blocks (%s)" % _blocks_text(b)[:120], q in _blocks_text(b))
    sid = "b108-v2-loimes"
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    MES_STATUS[0] = 500
    code, b = ask("thử lại", P_SL_LINE, sid)
    MES_STATUS[0] = 200
    check("V5 thu lai -> loi MES co ghi chu (%s)" % _note(b)[:120], q in _note(b) and b.get("rerun_question") == q)
    sid = "b108-v2-thuong"
    _reset(sid)
    code, b = ask(q, P_SL_LINE, sid)
    check("V6 cau thuong khong co ghi chu", not b.get("rerun_note") and "rerun_question" not in b)
    sid = "b108-v2-en"
    _reset(sid)
    q = "sản lượng line BA01"
    ask(q, P_SL_LINE, sid, locale="en")
    code, b = ask("try again", P_SL_LINE, sid, locale="en")
    check("V7 thu lai en co ghi chu tieng Anh (%s)" % _note(b)[:120], "Re-running" in str(b.get("rerun_note") or "") and q in _note(b))
    sid = "b108-v2-ko"
    _reset(sid)
    ask(q, P_SL_LINE, sid, locale="ko")
    code, b = ask("다시 해줘", P_SL_LINE, sid, locale="ko")
    check("V8 thu lai ko co ghi chu tieng Han (%s)" % _note(b)[:120], "다시 실행" in str(b.get("rerun_note") or "") and q in _note(b))
try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_retry()
    sc_fresh()
    sc_sua()
    sc_khac()
    sc_cho_ko()
    sc_vong2()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
