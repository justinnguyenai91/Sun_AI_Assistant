# -*- coding: utf-8 -*-
'''KHOAN-E312-ASKBACK-APP-SUA-V1 (GS E554/E556): a plain khung_tra_loi.CauLoi raised by an adapter through planner.execute must become an ask-back turn in POST /analyze, not an unhandled error.
Cases: G generic CauLoi (hand-written vi/en/ko sentences, ly_do "khung_gio") -> HTTP 200, chat_text is the sentence of the turn locale. S1..S5 the five specific classes keep their old branch (if the generic branch came first, S2/S4 would return source "cau_loi"). X1 RuntimeError is NOT turned into an ask-back and records no waiting item. N1/N1b (GS E556 round 2): a CauLoi whose ly_do is a reason that maps to no slot (kho_loi) still asks back but records no waiting item and never overwrites one with the raw reason. N2: a CauLoi whose ly_do maps through the existing _CLARIFY_MISSING table (missing_period) records the MAPPED slot (period), not the raw reason. W two turns (GS E556): turn 1 CauLoi naming the missing slot -> waiting item recorded via cho_bo_sung.ghi; turn 2 hand-written ticket only fills that slot (time window, refers to previous question, names no object) -> merged into the waiting question (waiting object filled into the ticket the adapter receives), adapter succeeds, no second ask-back.
Adapter stubbed at planner.execute (the seam test_b93b_tester uses); selector scripted with hand-written tickets (_fake_selector). No real LLM / MES / DB.
Run: python tests/test_e312_askback_generic.py (from Backend).'''
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io, json, logging, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-e312"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tokE312-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://e312:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
import types as _types_ga
_stub = _types_ga.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope_ga(*a, **k):
    raise RuntimeError("e312: Groq must not be called except selector")
def _nope_sync_ga(*a, **k):
    raise RuntimeError("e312: Groq must not be called except selector")
_stub.chat_async = _nope_ga
_stub.chat_sync = _nope_sync_ga
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import hoi_sau_service as hss  # noqa: E402
from app.adapters import tra_kho_service as tks  # noqa: E402
from app.adapters.errors import ThieuNhaMay  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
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
async def fake_analysis(**kw):
    return "nhan xet gia"
def fake_route(messages, *a, **kw):
    return "TRA LOI BANG CU GIA"
TODAY = gio_vn.hom_nay().isoformat()
def _ticket(ref=False, window=False, period=None):
    args = {"factory": "TMS"}
    khung = {"loai_cau": "data", "tham_chieu_cau_truoc": ref}
    if window:
        khung["thoi_gian"] = {"kieu": "time_window", "from": TODAY + "T08:00:00+07:00", "to": TODAY + "T09:30:00+07:00"}
        args["from"] = TODAY + "T08:00:00+07:00"
        args["to"] = TODAY + "T09:30:00+07:00"
    else:
        khung["thoi_gian"] = period or {"kieu": "ngay_ten", "nguyen_van": "tháng 9/2026", "thang_nguyen_van": "tháng 9", "nam_nguyen_van": "2026"}
    return {"kind": "data", "tool": "oee", "args": args, "khung": khung}
TICKETS = {}
def reply_for(q):
    return TICKETS.get(q)
EXEC = {"exc": None, "calls": []}
async def fake_execute(req):
    EXEC["calls"].append(req)
    if EXEC["exc"] is not None:
        raise EXEC["exc"]
    return {"data": [{"actualQty": 5}], "count": 1, "_execution_plan": {"entity": "oee", "filters": {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}}, "_semantic_plan": {}}

FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,
 "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "execute": appmod.planner.execute}
def install():
    groq_keys.has_keys = lambda: True
    fs.install(reply_for)
    ts.ENABLED = True
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_record_exchange
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    appmod.planner.execute = fake_execute
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.context_manager = REAL["ctx"]
    cm_mod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.planner.execute = REAL["execute"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
client = TestClient(appmod.app, raise_server_exceptions=False)
def ask(text, sid, locale="vi"):
    fs.CALLS.clear()
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    ctx = {"locale": locale, "session_id": sid, "factoryCode": "TMS", "mesToken": "token-test-e312"}
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}
VI = "Ban muon xem trong khung gio nao?"
EN = "Which time window do you want to see?"
KO = "\uc5b4\ub5a4 \uc2dc\uac04\ub300\ub97c \ubcf4\uc2dc\uaca0\uc2b5\ub2c8\uae4c?"
def main():
    logging.getLogger().setLevel(logging.WARNING)
    install()
    try:
        for loc, q, want, period in (("vi", "oee tms tháng 9/2026", VI, None), ("en", "show the oee at tms for september 2026", EN, {"kieu": "ngay_ten", "nguyen_van": "september 2026", "thang_nguyen_van": "september", "nam_nguyen_van": "2026"}), ("ko", "tms 2026\ub144 9\uc6d4 oee \ubcf4\uc5ec\uc918", KO, {"kieu": "ngay_ten", "nguyen_van": "2026\ub144 9\uc6d4", "thang_nguyen_van": "9\uc6d4", "nam_nguyen_van": "2026\ub144"})):
            sid = "e312-g-" + loc
            Ctx.by_sid.pop(sid, None)
            TICKETS[q] = _ticket(period=period)
            EXEC["exc"] = ktl.CauLoi(VI, EN, "khung_gio", KO)
            EXEC["calls"] = []
            code, b = ask(q, sid, loc)
            check("G-%s HTTP 200" % loc, code == 200)
            check("G-%s chat_text is the %s sentence (%s)" % (loc, loc, str(b.get("chat_text"))[:80]), b.get("chat_text") == want)
            check("G-%s intent source cau_loi" % loc, (b.get("intent") or {}).get("source") == "cau_loi")

        cases = [
            ("S1 HoiSauVeDuongCu", hss.HoiSauVeDuongCu("HS-CU-VI", "HS-CU-EN", "ly_do_cu", "HS-CU-KO"), lambda b: "HS-CU-VI" in str(b.get("chat_text") or "") and (b.get("intent") or {}).get("source") == "hoi_sau_ve_duong_cu"),
            ("S2 HoiSauTraLoi", hss.HoiSauTraLoi("HS-VI", "HS-EN", "ly_do_hs", "HS-KO"), lambda b: b.get("chat_text") == "HS-VI" and (b.get("intent") or {}).get("source") == "hoi_sau"),
            ("S3 TraKhoVeDuongCu", tks.TraKhoVeDuongCu("TK-CU-VI", "TK-CU-EN", "ly_do_cu", "TK-CU-KO"), lambda b: "TK-CU-VI" in str(b.get("chat_text") or "") and (b.get("intent") or {}).get("source") == "tra_kho_ve_duong_cu"),
            ("S4 TraKhoTraLoi", tks.TraKhoTraLoi("TK-VI", "TK-EN", "ly_do_tk", "TK-KO"), lambda b: b.get("chat_text") == "TK-VI" and (b.get("intent") or {}).get("source") == "tra_kho"),
            ("S5 ThieuNhaMay", ThieuNhaMay("planner"), lambda b: b.get("needs_factory") is True),
        ]
        for i, (name, exc, ok) in enumerate(cases):
            sid = "e312-s%d" % i
            q = "oee tms tháng 9/2026 s%d" % i
            Ctx.by_sid.pop(sid, None)
            TICKETS[q] = _ticket()
            EXEC["exc"] = exc
            EXEC["calls"] = []
            code, b = ask(q, sid)
            check("%s HTTP 200" % name, code == 200)
            check("%s old branch kept (%s)" % (name, str(b)[:160]), ok(b))
        sid = "e312-x1"
        q = "oee tms tháng 9/2026 x1"
        Ctx.by_sid.pop(sid, None)
        TICKETS[q] = _ticket()
        EXEC["exc"] = RuntimeError("e312 boom")
        EXEC["calls"] = []
        code, b = ask(q, sid)
        check("X1 RuntimeError not an ask-back (code=%s)" % code, not (code == 200 and b.get("chat_text") == VI))
        check("X1 no waiting item recorded", not (Ctx.by_sid.get(sid) or {}).get("cho_bo_sung"))
        sid = "e312-n1"
        Ctx.by_sid.pop(sid, None)
        q = "oee tms tháng 9/2026 n1"
        TICKETS[q] = _ticket()
        EXEC["exc"] = ktl.CauLoi(VI, EN, "kho_loi", KO)
        EXEC["calls"] = []
        code, b = ask(q, sid)
        check("N1 unmapped reason ask-back 200 + sentence", code == 200 and b.get("chat_text") == VI)
        check("N1 unmapped reason records no waiting item (%s)" % ((Ctx.by_sid.get(sid) or {}).get("cho_bo_sung"),), not (Ctx.by_sid.get(sid) or {}).get("cho_bo_sung"))
        sid = "e312-n1b"
        Ctx.by_sid[sid] = {"cho_bo_sung": {"tool": "oee", "cau_goc": "earlier question", "thieu": "khung_gio", "luc": "2026-11-18T00:00:00+07:00"}}
        q = "oee tms tháng 9/2026 n1b"
        TICKETS[q] = _ticket()
        EXEC["exc"] = ktl.CauLoi(VI, EN, "kho_loi", KO)
        EXEC["calls"] = []
        code, b = ask(q, sid)
        muc = (Ctx.by_sid.get(sid) or {}).get("cho_bo_sung") or {}
        check("N1b unmapped reason does not overwrite the waiting item with the raw reason (%s)" % (muc,), muc.get("thieu") != "kho_loi")
        sid = "e312-n2"
        Ctx.by_sid.pop(sid, None)
        q = "oee tms tháng 9/2026 n2"
        TICKETS[q] = _ticket()
        EXEC["exc"] = ktl.CauLoi(VI, EN, "missing_period", KO)
        EXEC["calls"] = []
        code, b = ask(q, sid)
        check("N2 mapped reason ask-back 200 + sentence", code == 200 and b.get("chat_text") == VI)
        muc = (Ctx.by_sid.get(sid) or {}).get("cho_bo_sung") or {}
        check("N2 waiting item records the mapped slot period, not the raw reason (%s)" % (muc,), muc.get("tool") == "oee" and muc.get("thieu") == "period")
        sid = "e312-w"
        Ctx.by_sid.pop(sid, None)
        q1 = "oee tms tháng 9/2026 w1"
        TICKETS[q1] = _ticket()
        EXEC["exc"] = ktl.CauLoi(VI, EN, "khung_gio", KO)
        EXEC["calls"] = []
        code1, b1 = ask(q1, sid)
        check("W1 turn1 ask-back 200 + sentence", code1 == 200 and b1.get("chat_text") == VI)
        muc = (Ctx.by_sid.get(sid) or {}).get("cho_bo_sung") or {}
        check("W1 waiting item recorded (%s)" % (muc,), muc.get("tool") == "oee" and muc.get("cau_goc") == q1 and muc.get("thieu") == "khung_gio" and bool(muc.get("luc")))
        cur = Ctx.by_sid.setdefault(sid, {})
        cur["previous_question"] = {"params": {"frame/doi_tuong": [{"nguyen_van": "may plasma 1", "loai": "may"}]}}
        q2 = "tháng 9/2026"  # the reply only fills the missing slot: its hand-written ticket carries that period as a concrete window (the selector resolves it to args from/to) and refers to the previous question
        TICKETS[q2] = _ticket(ref=True)
        EXEC["exc"] = None
        EXEC["calls"] = []
        code2, b2 = ask(q2, sid)
        check("W2 turn2 HTTP 200 (%s)" % code2, code2 == 200)
        check("W2 turn2 is not a second ask-back", b2.get("chat_text") != VI)
        plan2 = (EXEC["calls"][0].get("_tool_plan") or {}) if EXEC["calls"] else {}
        check("W2 adapter received merged ticket with waiting object (%s)" % (plan2.get("khung"),), (plan2.get("khung") or {}).get("doi_tuong") == [{"nguyen_van": "may plasma 1", "loai": "may"}])
    finally:
        restore()
    print("%s \u2014 %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
    sys.exit(1 if fails else 0)
if __name__ == "__main__":
    main()

