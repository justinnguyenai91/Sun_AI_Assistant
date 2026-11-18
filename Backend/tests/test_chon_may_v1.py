# -*- coding: utf-8 -*-
'''KHOAN-CHON-MAY-V1 (GS E340(2), huong A): after a nhieu_may ask-back lists candidate machines, the
next turn's selector window must carry that structured list, so a fake LLM that reads the window (as a
real LLM would) picks dem_serial with the chosen machine and the original time frame, instead of truy_vet.
Fake selector tickets are scripted per question AND per window content: a reply naming a listed machine
(code / order number / name) yields a dem_serial ticket with that machine; the same reply with no
candidates in the window yields truy_vet (the reported bug). Fake MES / catalogue are made up (E54).
Run: python tests/test_chon_may_v1.py (from Backend).'''
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io, json, logging, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "khoa-thu-31b"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tok31B-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://b31b:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
import types as _types_ga
_stub = _types_ga.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope_ga(*a, **k):
    raise RuntimeError("chonmay: Groq must not be called except selector")
def _nope_sync_ga(*a, **k):
    raise RuntimeError("chonmay: Groq must not be called except selector")
_stub.chat_async = _nope_ga
_stub.chat_sync = _nope_sync_ga
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402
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
    async def get_or_create_conversation(self, **kw):
        return 1
    luu = {}
    async def save_message(self, **kw):
        Ctx.luu.setdefault(kw.get("session_id"), []).append(
            {"role": kw.get("role"), "content": kw.get("content")})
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
        from app.planner.context_manager import next_data_topic, next_scope_frame
        semantic_plan = semantic_plan or {}
        execution_plan = execution_plan or {}
        _la_du_lieu = execution_plan.get("entity") != "catalogue"
        filters = execution_plan.get("filters") or {}
        updates = {}
        if _la_du_lieu and filters.get("factoryCode"):
            updates["factory_code"] = filters["factoryCode"]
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
TODAY = gio_vn.hom_nay().isoformat()
YESTERDAY = (gio_vn.hom_nay() - __import__("datetime").timedelta(days=1)).isoformat()
MES_CALLS = [0]
MES_ROWS = [[]]
SCAN_ROWS = [[]]
MES_STATUS = [200]
ASKED = []  # full selector user message (NGU CANH + HISTORY + CAU HOI) of each selector call
PLANS = []  # (question, tool) the window-driven fake selector picked
FAKE_MACHINES = [{"factory": "TMS", "equipment_code": "TMS-023-000%d" % (i + 1),
                  "equipment_name": "Plasma 1%s" % s, "equipment_class_name": "Plasma cleaning M/C",
                  "state": "RUNNING"} for i, s in enumerate(("A", "B", "C", "D"))] + [{"factory": "TMS", "equipment_code": "TMS-099-0009", "equipment_name": "Laser 9", "equipment_class_name": "Laser", "state": "RUNNING"}]
CODES4 = ["TMS-023-000%d" % (i + 1) for i in range(4)]
NAMES4 = ["Plasma 1%s" % s for s in ("A", "B", "C", "D")]
L1_Q = "tu dau ca toi gio may plasma co bao nhieu so serial?"


def _win(start, phrase):
    return {"start": start, "end": "bay_gio", "day": TODAY,
            "detail": "trong_ngay:%s-bay_gio" % start, "phrase": phrase}


def _intraday_frame(start, phrase):
    return {"kieu": "trong_ngay", "bat_dau": start, "ket_thuc": "bay_gio",
            "ngay": {"vi_tri": "nay"}, "nguyen_van": phrase}


def _ds_ticket(phrase, choice=None):
    # A dem_serial ticket answering the pending choice: the machine the window-driven
    # fake LLM picked, the original shift frame kept via tham_chieu_cau_truoc.
    kw = {"tham_chieu_cau_truoc": True}
    if choice is not None:
        kw["doi_tuong"] = [{"nguyen_van": choice, "loai": "may"}]
    return fs.data("dem_serial", {"factory": "TMS"},
                    period={"kieu": "khong_co", "nguyen_van": phrase}, **kw)


def window_plan(q, hist):
    """Fake LLM that reads the selector window: it only knows a machine is a choice when the
    window lists it. A reply naming a listed machine (code / 2nd in the list / name) answers
    the pending dem_serial ask-back; with no list in the window the same reply reads as a bare
    code to trace (the reported bug)."""
    _hist_only = hist.split("HISTORY (oldest first):", 1)[-1].split("SUMMARY_OLDER:", 1)[0]
    listed = [c for c in CODES4 if c in _hist_only]
    if q == L1_Q:
        return fs.data("dem_serial", {"factory": "TMS", "time_window": _win("current_shift", "từ đầu ca tới giờ")},
                        period=_intraday_frame("current_shift", "từ đầu ca tới giờ"),
                        doi_tuong=[{"nguyen_van": "may plasma", "loai": "may"}])
    if q in ("TMS-023-0002", "2", "plasma 2", "may thu hai"):
        if not listed:
            return fs.data("truy_vet", {"ma": q, "chieu": "nguoc", "ten": "serial_no"})
        if q == "TMS-023-0002":
            return _ds_ticket(q, "TMS-023-0002")
        if q == "plasma 2":
            return _ds_ticket(q, "Plasma 1B")
        return _ds_ticket(q, listed[1])
    if q == "san luong DJVN hom qua":
        return fs.data("san_luong", {"factory": "DJVN", "time_window": {"start": YESTERDAY + "T00:00", "end": YESTERDAY + "T23:59", "day": YESTERDAY, "detail": "trong_ngay:00:00-23:59", "phrase": "hôm qua"}},
                        period=fs.calendar("hôm qua", "ngay", "truoc"))
    if q == "xin chao":
        return fs.chat()
    return None


async def _fake_chat_async(payload, timeout=None, *a, **k):
    msgs = payload.get("messages") or []
    if msgs and fs.is_selector_call(payload):
        usr = str(msgs[-1].get("content") or "")
        ASKED.append(usr)
        plan = window_plan(fs.question_of(payload), usr)
        PLANS.append((fs.question_of(payload), (plan or {}).get("tool") if isinstance(plan, dict) else None))
        if plan is not None:
            return {"choices": [{"message": {"content": json.dumps(plan, ensure_ascii=False)}}]}
    raise RuntimeError("chonmay: no LLM call except tool selection")


def _segments(day):
    import datetime as _dt
    out = []
    for i, (h0, h1, name) in enumerate(((6, 14, "Ca 1"), (14, 22, "Ca 2"), (22, 30, "Ca 3"))):
        d1 = day if h1 <= 24 else (_dt.date.fromisoformat(day) + _dt.timedelta(days=1)).isoformat()
        out.append({"workDate": day, "state": "ACTIVE",
                    "process": {"line": {"code": "BA01"}, "finalYn": "Y"},
                    "shift": {"name": name, "code": "S%d" % (i + 1)},
                    "startDateTime": "%sT%02d:00:00+07:00" % (day, h0),
                    "endDateTime": "%sT%02d:00:00+07:00" % (d1, h1 % 24)})
    return out


async def fake_request(method, url, **kw):
    MES_CALLS[0] += 1
    if "work-calendar/search" in str(url):
        rows = _segments(TODAY) + _segments(YESTERDAY)
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": rows}))
    if "/production-result/details/search" in str(url):
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": SCAN_ROWS[0]}))
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": MES_ROWS[0], "totalElements": len(MES_ROWS[0])}))
    return mes_gateway.CachedResponse(MES_STATUS[0], json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "chonmay"}
async def fake_none(*a, **kw):
    return None
async def fake_analysis(**kw):
    return "fake comment"
def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"
async def _fake_machines(factory):
    return [dict(m) for m in FAKE_MACHINES]
async def _fake_rights(factory):
    return []
async def _fake_process(fac_api, ma_may):
    return {"process_id": "PROC-FAKE", "so_may": 1}
FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
 "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
 "machines": tt.nap_danh_muc_may, "rights": tt.nha_may_co_quyen, "process": dss._cong_doan}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _fake_chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_record_exchange
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    tt.nap_danh_muc_may = _fake_machines
    tt.nha_may_co_quyen = _fake_rights
    dss._cong_doan = _fake_process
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
    mes_gateway.request = REAL["request"]
    tt.nap_danh_muc_may = REAL["machines"]
    tt.nha_may_co_quyen = REAL["rights"]
    dss._cong_doan = REAL["process"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, sid, factory="TMS", locale="vi"):
    ASKED.clear()
    PLANS.clear()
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


def _rec(sid, idx):
    ex = EXCH.get(sid, [])
    return (ex[idx].get("turn_record") or {}) if len(ex) > idx else {}


def _reset(sid):
    EXCH.pop(sid, None)
    Ctx.by_sid.pop(sid, None)
    Ctx.luu.pop(sid, None)
    FC.store.clear()
    MES_CALLS[0] = 0
    MES_ROWS[0] = []
    SCAN_ROWS[0] = []
    MES_STATUS[0] = 200
    ASKED.clear()
    PLANS.clear()


def _scan_rows(n=3):
    import datetime as _dt
    now = gio_vn.bay_gio()
    return [{"productionTime": (now - _dt.timedelta(minutes=15 + 5 * i)).isoformat(),
             "serialQty": 1, "serialNo": "SN-CM-%d" % (i + 1),
             "process": "TMS-PROC-FAKE", "lineCode": "BA01", "actualDate": TODAY} for i in range(n)]


def _prod_rows():
    return [{"planDate": TODAY, "line": {"code": "BA01", "name": "BA01"}, "planQty": 100,
             "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"},
             "process": {"code": "P"}, "tactTime": 1}]


def _askback_ok(tag, sid, code, b, idx):
    txt = str(b.get("chat_text") or "")
    check(tag + " HTTP 200 clarify dem_serial (%s %s)" % (code, (b.get("intent") or {})),
          code == 200 and (b.get("intent") or {}).get("intent") == "clarify" and (b.get("intent") or {}).get("source") == "dem_serial")
    check(tag + " lists the 4 machines (%s)" % txt[:200], all(c in txt for c in CODES4))
    check(tag + " payload missing == [may] (%s)" % (b.get("missing"),), b.get("missing") == ["may"])
    check(tag + " record asked_back_missing == [may] (%s)" % (_rec(sid, idx).get("asked_back_missing"),),
          _rec(sid, idx).get("asked_back_missing") == ["may"])
    check(tag + " record carries structured candidates (%s)" % (_rec(sid, idx).get("may_ung_vien"),),
          _rec(sid, idx).get("may_ung_vien") == [{"ma": c, "ten": n, "tram": ""} for c, n in zip(CODES4, NAMES4)])


def _choice_ok(tag, sid, code, b, want):
    rows = (b.get("planner_result") or {}).get("data") or []
    check(tag + " counts the chosen machine (%s %s)" % (code, rows),
          code == 200 and len(rows) == 1 and rows[0].get("may") == want and rows[0].get("so_serial") == 3)
    check(tag + " selector picked dem_serial (%s)" % (PLANS,), any(t == "dem_serial" for _, t in PLANS))
    check(tag + " window showed the candidates (%s)" % (ASKED[-1][:400] if ASKED else "",),
          bool(ASKED) and all(c in ASKED[-1] for c in CODES4))
    _per = _rec(sid, 1).get("period") or {}
    check(tag + " record keeps the original shift frame (%s)" % (_per,),
          (_per.get("frame") or {}).get("bat_dau") == "current_shift")


def sc_reply(reply, want, tag):
    sid = "cm-" + tag
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    c1, b1 = ask(L1_Q, sid)
    _askback_ok(tag + " L1", sid, c1, b1, 0)
    c2, b2 = ask(reply, sid)
    _choice_ok(tag + " L2", sid, c2, b2, want)


def sc_am():
    sid = "cm-am"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    c1, b1 = ask(L1_Q, sid)
    _askback_ok("AM L1", sid, c1, b1, 0)
    c2, b2 = ask("san luong DJVN hom qua", sid)
    check("AM new question runs san_luong, not dem_serial (%s %s)" % (c2, (b2.get("intent") or {})),
          c2 == 200 and (b2.get("intent") or {}).get("source") != "dem_serial"
          and "Sản lượng" in str(b2.get("chat_text") or "") and "DJVN" in str(b2.get("chat_text") or "")
          and "15/11/2026" in str(b2.get("chat_text") or ""))
    c3, b3 = ask("xin chao", sid)
    check("AM greeting is not dem_serial (%s %s)" % (c3, (b3.get("intent") or {})),
          c3 == 200 and (b3.get("intent") or {}).get("source") != "dem_serial"
          and not (b3.get("planner_result") or {}).get("data"))


def sc_mutation():
    # Drop the candidate list from the selector window: the same reply must fall back to
    # truy_vet, proving the list (not any other change) drives the choice.
    sid = "cm-mut"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    c1, b1 = ask(L1_Q, sid)
    _askback_ok("MUT L1", sid, c1, b1, 0)
    _orig_describe = ts.describe_turn
    def _no_candidates(answer):
        if isinstance(answer, dict):
            rec = answer.get("turn_record")
            if isinstance(rec, dict) and "may_ung_vien" in rec:
                answer = dict(answer, turn_record={k: v for k, v in rec.items() if k != "may_ung_vien"})
        return _orig_describe(answer)
    ts.describe_turn = _no_candidates
    try:
        c2, b2 = ask("TMS-023-0002", sid)
    finally:
        ts.describe_turn = _orig_describe
    check("MUT window without candidates lists no machine (%s)" % (ASKED[-1][:300] if ASKED else "",),
          bool(ASKED) and "may_ung_vien" not in ASKED[-1] and "TMS-023-0001" not in ASKED[-1])
    check("MUT same reply falls back to truy_vet (%s)" % (PLANS,),
          any(t == "truy_vet" for _, t in PLANS))


def sc_units():
    # turn_record: candidates are noted, shaped, capped; a non-machine ask-back keeps none.
    tr.begin()
    tr.note_plan({"kind": "data", "tool": "dem_serial", "args": {"factory": "TMS"}, "khung": {}})
    tr.note_candidates([{"ma": c, "ten": n, "tram": "", "extra": 1} for c, n in zip(CODES4, NAMES4)] + [{"ma": "X-%d" % i, "ten": "", "tram": ""} for i in range(12)] + [{"ten": "no code"}, "junk"])
    rec = tr.build({"missing": ["may"], "decision": {"mode": "clarify"}, "planner_result": {"data": [], "count": 0}})
    check("UNIT record keeps 10 shaped candidates (%s)" % (rec or {}).get("may_ung_vien"),
          isinstance(rec, dict) and len(rec.get("may_ung_vien") or []) == 10
          and rec["may_ung_vien"][0] == {"ma": "TMS-023-0001", "ten": "Plasma 1A", "tram": ""})
    check("UNIT pending candidates read back from history",
          tr.pending_machine_candidates([{"answer": {"turn_record": rec}}]) == rec["may_ung_vien"])
    # Real build form (turn_record.build): a khung_gio ask-back records no
    # candidates -- may_ung_vien is only written when 'may' is asked back.
    rec_time = tr.build({"missing": ["khung_gio"], "decision": {"mode": "clarify"}, "planner_result": {"data": [], "count": 0}})
    check("UNIT no candidates when the last turn asked for a period",
          tr.pending_machine_candidates([{"answer": {"turn_record": rec_time}}]) == [])
    # history_block shows the candidates.
    check("UNIT history_block lists the candidates",
          "TMS-023-0001 Plasma 1A" in ts.history_block([{"question": L1_Q, "answer": {"turn_record": rec}}]))
    # Restore: a listed code / name the frame cleaning dropped comes back; an unlisted code does not.
    _hist = [{"question": L1_Q, "answer": {"turn_record": rec}}]
    _ctx = {"history": _hist}
    _frame = {"thoi_gian": {}}
    _obj = {"khung": {"doi_tuong": [{"nguyen_van": "TMS-023-0002", "loai": "may"}]}}
    _out = ts._restore_pending_machine_choice(_frame, _obj, _ctx)
    check("UNIT restore brings back a listed code (%s)" % (_out.get("doi_tuong"),),
          any(d.get("nguyen_van") == "TMS-023-0002" for d in (_out.get("doi_tuong") or []) if isinstance(d, dict)))
    _obj_bad = {"khung": {"doi_tuong": [{"nguyen_van": "TMS-023-9999", "loai": "may"}]}}
    check("UNIT restore refuses an unlisted code",
          ts._restore_pending_machine_choice(_frame, _obj_bad, _ctx).get("doi_tuong") in (None, []))
    # Fabrication drop: a listed code written for a bare "2" survives; an unlisted code is dropped.
    _frame2 = {"doi_tuong": [{"nguyen_van": "TMS-023-0002", "loai": "may"}], "thoi_gian": {}}
    _plan2 = {"kind": "data", "tool": "dem_serial", "args": {"equipment": "TMS-023-0002", "factory": "TMS"}, "khung": _frame2}
    _res2 = {"kind": "data", "tool": "dem_serial", "args": dict(_plan2["args"]), "khung": dict(_frame2)}
    _kept = ts._drop_fabricated_ticket_spans(_res2, _plan2, "2", _ctx)
    check("UNIT fabrication drop keeps a listed code for reply '2' (%s)" % (_kept.get("args"),),
          _kept.get("args", {}).get("equipment") == "TMS-023-0002")
    _frame3 = {"doi_tuong": [{"nguyen_van": "TMS-023-9999", "loai": "may"}], "thoi_gian": {}}
    _plan3 = {"kind": "data", "tool": "dem_serial", "args": {"equipment": "TMS-023-9999", "factory": "TMS"}, "khung": _frame3}
    _res3 = {"kind": "data", "tool": "dem_serial", "args": dict(_plan3["args"]), "khung": dict(_frame3)}
    _dropped = ts._drop_fabricated_ticket_spans(_res3, _plan3, "2", _ctx)
    check("UNIT fabrication drop removes an unlisted code (%s)" % (_dropped.get("args"),),
          "equipment" not in (_dropped.get("args") or {}) and "may" in (_dropped.get("missing") or []))


try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_reply("TMS-023-0002", "TMS-023-0002", "code")
    sc_reply("2", "TMS-023-0002", "ord")
    sc_reply("plasma 2", "TMS-023-0002", "name")
    sc_reply("may thu hai", "TMS-023-0002", "second")
    sc_am()
    sc_mutation()
    sc_units()
finally:
    restore()
print("%s — %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
