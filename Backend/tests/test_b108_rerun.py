# -*- coding: utf-8 -*-
"""MUSE-B108: retry and correction of the previous turn, through a real /analyze.
Expectations from the assignment: a retry reruns the previous question and calls
MES again; a factory / period / line correction changes only that part; a vague
correction is not guessed; no previous turn / expired means a new question;
thanks does not overwrite the previous question; a retry during a pending supplement runs the pending question. Run: python tests/test_b108_rerun.py (from Backend)."""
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
from _groq_keys_fallback import install_if_missing as _gk_fallback  # noqa: E402
_gk_fallback()  # GS E655: stub app.ai.groq_keys only when the cut package lacks it
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
import _fake_selector as fs  # noqa: E402  (question_of: the text the selector was asked)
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
    luu = {}
    async def save_message(self, **kw):
        # E138-R1 V2: keep the in-memory exchange log so recent_turns can
        # rebuild the selector HISTORY window (DB is off in this suite).
        Ctx.luu.setdefault(kw.get("session_id"), []).append(
            {"role": kw.get("role"), "content": kw.get("content")})
    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        turns = []
        for m in Ctx.luu.get(session_id, []):
            if m.get("role") == "user":
                turns.append({"question": m.get("content"), "answer": None})
            elif m.get("role") == "assistant" and turns and turns[-1]["answer"] is None:
                turns[-1]["answer"] = {"query_type": None, "entity": None,
                                        "execution_plan": None, "result_rows": None}
        return turns[-int(limit):] if int(limit) > 0 else []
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
        # E138-R1 V2: faithful mirror of app.planner.context_manager.extract_and_save_context
        # (lines 711-843) with this in-memory store standing in for Redis/DB. The stub used to
        # return None, so a data turn never saved factory/period/topic and no follow-up could
        # inherit them; turn_record.save() calls this through the module-global context_manager,
        # so install() must replace that reference too. Diverges in one place only: the Redis
        # "chua_co_so" mark is skipped (no cache in this suite; no check here reads staleness).
        from app.planner.context_manager import next_data_topic, next_scope_frame
        semantic_plan = semantic_plan or {}
        execution_plan = execution_plan or {}
        _la_du_lieu = execution_plan.get("entity") != "catalogue"
        filters = execution_plan.get("filters") or {}
        updates = {}
        if _la_du_lieu and filters.get("factoryCode"):
            updates["factory_code"] = filters["factoryCode"]
        else:
            _params = execution_plan.get("params") if isinstance(execution_plan.get("params"), dict) else {}
            if _la_du_lieu and _params.get("factoryCode"):
                updates["factory_code"] = _params["factoryCode"]
        _fcs = execution_plan.get("_pham_vi_nha_may")
        if _la_du_lieu:
            updates["factory_codes"] = [str(x) for x in _fcs] if isinstance(_fcs, (list, tuple)) and len(_fcs) > 1 else []
        sem_tr = ((semantic_plan.get("params") or {}).get("time_range") or {})
        time_from = execution_plan.get("from") or filters.get("from") or (sem_tr.get("from") if isinstance(sem_tr, dict) else None)
        time_to = execution_plan.get("to") or filters.get("to") or (sem_tr.get("to") if isinstance(sem_tr, dict) else None)
        if _la_du_lieu and time_from:
            updates["last_time_from"] = str(time_from)
        if _la_du_lieu and time_to:
            updates["last_time_to"] = str(time_to)
        if _la_du_lieu and execution_plan.get("entity"):
            updates["last_entity"] = execution_plan["entity"]
        if _la_du_lieu and execution_plan.get("metrics"):
            updates["last_metrics"] = execution_plan["metrics"]
        if _la_du_lieu and execution_plan.get("group_by"):
            gb = execution_plan["group_by"]
            updates["last_group_by"] = gb if isinstance(gb, list) else [gb]
        try:
            from app.planner.tool_selector import khung_luot
            _khung = khung_luot()
        except Exception:
            _khung = None
        _cur = Ctx.by_sid.get(session_id) or {}
        if _la_du_lieu:
            updates["last_scope_frame"] = next_scope_frame(_cur.get("last_scope_frame"), _khung, "data")
        _lc = filters.get("lineCodes") or ([filters["lineCode"]] if filters.get("lineCode") else [])
        if _la_du_lieu:
            updates["line_codes"] = list(_lc) if isinstance(_lc, (list, tuple)) else [_lc]
        if filters.get("modelCodes"):
            updates["model_codes"] = filters["modelCodes"]
        if filters.get("processTypes"):
            updates["process_types"] = filters["processTypes"]
        if _la_du_lieu:
            updates["data_topic"] = next_data_topic(_cur.get("data_topic"), {
                "loai": "data",
                "last_entity": updates.get("last_entity"),
                "factory_code": updates.get("factory_code"),
                "factory_codes": updates.get("factory_codes"),
                "last_time_from": updates.get("last_time_from"),
                "last_time_to": updates.get("last_time_to"),
                "last_group_by": updates.get("last_group_by"),
                "line_codes": updates.get("line_codes"),
                "model_codes": updates.get("model_codes"),
                "process_types": updates.get("process_types"),
                "last_metrics": updates.get("last_metrics"),
                "pham_vi": (updates.get("last_scope_frame") or {}).get("pham_vi"),
                "doi_tuong": (_khung or {}).get("doi_tuong") if isinstance(_khung, dict) else None,
            })
        if updates:
            await self.update_context(session_id, updates)
        return None
class Groq:
    plan = None
    asked = []
    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            # a callable plan = the fake LLM reading the (possibly corrected) question text, like a real selector
            plan = Groq.plan(fs.question_of(payload)) if callable(Groq.plan) else Groq.plan
            return {"choices": [{"message": {"content": json.dumps(plan)}}]}
        raise RuntimeError("b108: no LLM call except tool selection")
MES_CALLS = [0]
MES_ROWS = [[]]
MES_STATUS = [200]
async def fake_request(method, url, **kw):
    MES_CALLS[0] += 1
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": MES_ROWS[0], "totalElements": len(MES_ROWS[0])}))
    return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": []}))
async def fake_none(*a, **kw):
    return None
async def fake_analysis(**kw):
    return "fake comment"
def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"
FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,  "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request}
def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx  # turn_record.save() reads the module-global reference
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
    appmod.context_manager = REAL["ctx"]
    cm_mod.context_manager = REAL["ctx"]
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
def llm_sl_line(q):
    """The real ticket a correct LLM returns for 'san luong line BAxx [thang N[/YYYY]] [DJVN]'.

    E312: the period comes ONLY from the words of CAU HOI (the verbatim typed question,
    never the merged/history text), so a correction naming only 'thang 9' carries no year
    and doi_moc defaults it to the current year. The object filter is the opposite side
    of the same rule: _ONE_BRAIN_RULES tells the selector to keep the factory and filters
    of the table on screen, so a period-only correction keeps the line from the HISTORY
    window (the frame drops it as unanchored to CAU HOI, the topic fill restores it, and
    _build_args trusts the ticket, so args.line reaches the filter). The ticket goes through
    the real path (ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung); no frameless
    legacy plan is ever faked. The fake selector calls this with the typed question, so
    a rerun/correction turn's ticket is built from what the user typed this turn plus the
    HISTORY window of the prompt it was asked with."""
    import re
    ticket = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"], "chia_theo": ["line"]}
    if "DJVN" in q:
        ticket["nha_may"] = "DJVN"
    codes = re.findall(r"\bBA\d\d\b", q)
    if codes:
        ticket["doi_tuong"] = [{"nguyen_van": codes[-1], "loai": "line"}]
    m = re.search(r"tháng (\d+)(?:/(\d{4}))?", q)
    if m:
        tg = {"kieu": "ngay_ten", "nguyen_van": m.group(0), "thang_nguyen_van": "tháng " + m.group(1)}
        if m.group(2):
            tg["nam_nguyen_van"] = m.group(2)
        ticket["thoi_gian"] = tg
    if "thoi_gian" in ticket and "doi_tuong" not in ticket and "nha_may" not in ticket:
        # A period-only fragment ('khong, thang 9') says nothing on its own: it refers to
        # the previous question, so the ticket flags tham_chieu and the frame inherits the
        # object (line BA01) from the session data topic. Without the flag _scope_follow_up
        # never fires for a ticket carrying chi_so.
        ticket["tham_chieu"] = "cau_truoc"
        # Keep the line filter from the HISTORY window of the selector prompt this fake
        # was just asked with (Groq.asked[-1]): the real LLM resolves a follow-up from
        # that window and keeps the filters of the table on screen (_ONE_BRAIN_RULES),
        # while the period above comes only from CAU HOI. The last line code in the
        # window is the most recent one; without it the MES query runs factory-wide (S4).
        hist = ""
        try:
            asked = Groq.asked[-1] if Groq.asked else ""
            if "HISTORY (oldest first):" in asked:
                hist = asked.split("HISTORY (oldest first):", 1)[-1].split("SUMMARY_OLDER:", 1)[0]
        except Exception:  # noqa: BLE001 - no history window -> no filter to keep
            hist = ""
        codes = re.findall(r"\bBA\d\d\b", hist)
        if codes:
            ticket["doi_tuong"] = [{"nguyen_van": codes[-1], "loai": "line"}]
    return ticket
# The fake plan for a san_luong/line turn is the ticket builder above: the fake selector
# calls it with the verbatim typed question, exactly like a real LLM answering that turn.
P_SL_LINE = llm_sl_line

def _ghep(args):
    """Merged plan a real LLM returns from its history window: only the
    dimension the typed question names is explicit; the rest is inherited
    from the table on screen (thoi_gian khong_co + tham_chieu_cau_truoc)."""
    return fs.data("san_luong", dict({"group_by": ["line"]}, **args),
                   period={"kieu": "khong_co"}, chi_so=["actual_production_qty"],
                   tham_chieu_cau_truoc=True)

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
def _cau_hoi():
    # (a) the exact question the selector was asked (text after CAU HOI:).
    return fs.question_of({"messages": [{}, {"content": _asked()}]})
def _lich_su():
    # (b) the HISTORY window of the selector prompt.
    a = _asked()
    return a.split("HISTORY (oldest first):", 1)[-1].split("SUMMARY_OLDER:", 1)[0] if "HISTORY (oldest first):" in a else ""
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
    Ctx.luu.pop(sid, None)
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
    check("R1 first turn calls MES (%s %s)" % (code, c1), code == 200 and c1 >= 1)
    # (c) the fake selector returns the merged plan a real LLM returns from its
    # history window; the selector itself is asked the verbatim "thu lai".
    code, b2 = ask("thử lại", _ghep({}), sid)
    check("R2 (a) rerun selector asked exactly 'thu lai' (%s)" % _cau_hoi(), _cau_hoi() == "thử lại")
    check("R2 (b) rerun selector history holds the rerun question (%s)" % _lich_su()[:120], ("Q: " + q) in _lich_su())
    check("R3 rerun calls MES again (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1)
    check("R4 rerun states the question it reruns (%s)" % _note(b2)[:120], q in _note(b2))
    f1, f2 = _filters(b1), _filters(b2)
    check("R5 rerun keeps filters (%s %s)" % (f1, f2), f2.get("factoryCode") == f1.get("factoryCode") and str(f2.get("from"))[:7] == "2026-08")
def sc_fresh():
    sid = "b108-fresh"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    MES_ROWS[0] = [{"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 100, "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}]
    ask(q, P_SL_LINE, sid)
    MES_ROWS[0] = [{"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 200, "actualQty": 190, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}]
    code, b2 = ask("thử lại", _ghep({}), sid)
    rows = (b2.get("planner_result") or {}).get("data") or []
    ke = [r for r in rows if isinstance(r, dict) and r.get("lineCode") == "BA01"]
    ke_hoach = ke[0].get("totalPlanQty") if ke else None
    check("F1 rerun fetches fresh numbers, no replay (%s)" % (ke_hoach,), ke_hoach == 200.0)
def sc_correct():
    sid = "b108-correct"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    ask(q, llm_sl_line, sid)
    code, b = ask("ý tôi là DJVN", _ghep({"factory": "DJVN"}), sid)
    check("S1 (a) correct selector asked exactly 'y toi la DJVN' (%s)" % _cau_hoi(), _cau_hoi() == "ý tôi là DJVN")
    check("S1 (b) correct selector history holds the corrected question (%s)" % _lich_su()[:120], ("Q: " + q) in _lich_su())
    check("S1 (c) correct factory -> DJVN (%s)" % _filters(b), _filters(b).get("factoryCode") == "DJVN")
    check("S2 correct factory keeps August period (%s)" % _filters(b), str(_filters(b).get("from"))[:7] == "2026-08")
    _reset(sid)
    ask(q, llm_sl_line, sid)
    code, b = ask("không, tháng 9", llm_sl_line, sid)
    check("S3 (a) correct selector asked exactly 'khong, thang 9' (%s)" % _cau_hoi(), _cau_hoi() == "không, tháng 9")
    check("S3 (b) correct selector history holds the corrected question (%s)" % _lich_su()[:120], ("Q: " + q) in _lich_su())
    check("S3 (c) correct period -> September (%s)" % _filters(b), str(_filters(b).get("from"))[:7] == "2026-09")
    check("S4 correct period keeps line BA01 (%s)" % _filters(b), "BA01" in str(_filters(b)))
    _reset(sid)
    ask(q, llm_sl_line, sid)
    code, b = ask("I meant line BA02", _ghep({"line": "BA02"}), sid)
    check("S5 (a) correct selector asked exactly 'I meant line BA02' (%s)" % _cau_hoi(), _cau_hoi() == "I meant line BA02")
    check("S5 (b) correct selector history holds the corrected question (%s)" % _lich_su()[:120], ("Q: " + q) in _lich_su())
    check("S5 (c) correct line -> BA02 (%s)" % _filters(b), "BA02" in str(_filters(b)))
    check("S6 correct line keeps August period (%s)" % _filters(b), str(_filters(b).get("from"))[:7] == "2026-08")
def sc_other():
    sid = "b108-other"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    ask("cảm ơn", {"kind": "chat"}, sid)
    code, b = ask("thử lại", _ghep({}), sid)
    check("K1 thanks does not overwrite: rerun still runs Q (%s)" % _asked(), q in _asked())
    check("K2 after thanks, rerun still calls MES (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1)
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    code, b = ask("không phải", {"kind": "chat"}, sid)
    check("K3 vague correction does not rerun MES (%s)" % MES_CALLS[0], MES_CALLS[0] == c1)
    check("K4 vague correction has no rerun note (%s)" % _note(b)[:80], q not in _note(b))
    code, b = ask("thử lại", _ghep({}), sid)
    check("K5 after vague correction, rerun still runs Q (%s)" % _asked(), q in _asked())
    _reset(sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("K6 no previous turn means a new question (%s)" % _asked(), "thử lại" in _asked() and q not in _note(b))
    _reset(sid)
    Ctx.by_sid[sid] = {"previous_question": {"question": q, "recorded_at": "2020-01-01T00:00:00+07:00"}}
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("K7 expired means a new question (%s)" % _asked(), "thử lại" in _asked() and q not in _note(b))
def sc_pending_ko():
    # C1 (E138-R1 V3, khe 2 = (a)): the preset was wrong — cho_bo_sung with no
    # history. Real chain: ask -> Sun asks back (factory) -> "thu lai". The
    # selector HISTORY already holds the original question + the ask-back
    # turn, so the rerun needs no pending channel and no history fix.
    sid = "b108-pending"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    ask(q, P_SL_LINE, sid, factory="")
    c1 = MES_CALLS[0]
    code, b = ask("thử lại", _ghep({}), sid)
    check("C1 (a) rerun selector asked exactly 'thu lai' (%s)" % _cau_hoi(), _cau_hoi() == "thử lại")
    check("C1 (b) rerun selector history holds the asked question (%s)" % _lich_su()[:120], ("Q: " + q) in _lich_su())
    check("C1 (c) rerun after ask-back calls MES again (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1)
    check("C1 (d) rerun states the question it reruns (%s)" % _note(b)[:120], q in _note(b))
    check("C1 (e) rerun keeps factory + August period (%s)" % _filters(b), _filters(b).get("factoryCode") == "TMS" and str(_filters(b).get("from"))[:7] == "2026-08")
    sid = "b108-ko"
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    code, b = ask("다시 해줘", _ghep({}), sid)
    check("C2 Korean rerun runs Q (%s)" % _asked(), q in _asked())
    sid = "b108-loi"
    _reset(sid)
    MES_STATUS[0] = 500
    ask(q, P_SL_LINE, sid)
    c1 = MES_CALLS[0]
    MES_STATUS[0] = 200
    code, b = ask("try again", _ghep({}), sid)
    check("C3 rerun after MES error calls MES again (%s -> %s)" % (c1, MES_CALLS[0]), MES_CALLS[0] > c1 and q in _asked())
def sc_round2():
    sid = "b108-v2-hoilai"
    _reset(sid)
    q = "sản lượng line BA01"
    ask(q, P_SL_LINE, sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    # E214: an ask-back ending drops the rerun title / rerun_* keys; the rerun question prefixes the ask-back.
    check("V1 rerun -> missing-period clarification: understood prefix, no rerun title (%s)" % _note(b)[:120],
          str(b.get("chat_text") or "").startswith("Câu trước: %s —" % q) and not b.get("rerun_note")
          and "rerun_question" not in b and "Chạy lại câu trước" not in _note(b))
    check("V2 rerun -> missing-period clarification has note in blocks (%s)" % _blocks_text(b)[:120], q in _blocks_text(b))
    sid = "b108-v2-khongdulieu"
    _reset(sid)
    q = "sản lượng line BA01 tháng 8/2026"
    MES_ROWS[0] = []
    ask(q, P_SL_LINE, sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    check("V3 rerun -> no-data answer has note (%s)" % _note(b)[:120], q in _note(b) and b.get("rerun_question") == q)
    check("V4 rerun -> no-data answer has note in blocks (%s)" % _blocks_text(b)[:120], q in _blocks_text(b))
    sid = "b108-v2-loimes"
    _reset(sid)
    ask(q, P_SL_LINE, sid)
    MES_STATUS[0] = 500
    code, b = ask("thử lại", P_SL_LINE, sid)
    MES_STATUS[0] = 200
    check("V5 rerun -> MES-error answer has note (%s)" % _note(b)[:120], q in _note(b) and b.get("rerun_question") == q)
    sid = "b108-v2-thuong"
    _reset(sid)
    code, b = ask(q, P_SL_LINE, sid)
    check("V6 ordinary question has no note", not b.get("rerun_note") and "rerun_question" not in b)
    sid = "b108-v2-en"
    _reset(sid)
    q = "sản lượng line BA01"
    ask(q, P_SL_LINE, sid, locale="en")
    code, b = ask("try again", P_SL_LINE, sid, locale="en")
    check("V7 rerun en ask-back has English prefix (%s)" % _note(b)[:120],
          str(b.get("chat_text") or "").startswith("Previous question: %s —" % q) and not b.get("rerun_note"))
    sid = "b108-v2-ko"
    _reset(sid)
    ask(q, P_SL_LINE, sid, locale="ko")
    code, b = ask("다시 해줘", P_SL_LINE, sid, locale="ko")
    check("V8 rerun ko ask-back has Korean prefix (%s)" % _note(b)[:120],
          str(b.get("chat_text") or "").startswith("이전 질문: %s —" % q) and not b.get("rerun_note"))
try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_retry()
    sc_fresh()
    sc_correct()
    sc_other()
    sc_pending_ko()
    sc_round2()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
