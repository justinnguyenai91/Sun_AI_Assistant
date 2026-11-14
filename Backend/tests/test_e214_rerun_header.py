# -*- coding: utf-8 -*-
'''KHOAN-E214-HOI-LAI-KHONG-TIEU-DE-V1 (GS E214): the rerun title (rerun_previous) is attached only when the rerun turn actually produces an answer. A rerun turn ending in an ask-back gets NO title and no rerun_note / rerun_question keys; instead the understood part (the rerun question, verbatim) prefixes the ask-back text via the new ontology key rerun_clarify_prefix, and the service ask-back text stays intact. Cases: rerun -> data keeps the title; rerun -> dem_serial many-machine ask-back; rerun -> missing-period ask-back; an ask-back that is not a rerun is unchanged; en / ko one case each; unit checks of the clarify-signal helper (intent / decision mode / missing / needs_period / needs_factory). Scaffolding copied from test_e201_ask_back_context.py (fake selector tickets scripted as prod answered them; fake MES / catalogue made up, E54). Run: python tests/test_e214_rerun_header.py (from Backend).'''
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
    raise RuntimeError("e201ctx: Groq must not be called except selector")
def _nope_sync_ga(*a, **k):
    raise RuntimeError("e201ctx: Groq must not be called except selector")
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
        # Faithful mirror of test_b108_rerun.py Ctx (same in-memory store).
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
        if msgs and fs.is_selector_call(payload) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            plan = Groq.plan(fs.question_of(payload)) if callable(Groq.plan) else Groq.plan
            return {"choices": [{"message": {"content": json.dumps(plan)}}]}
        raise RuntimeError("31b: no LLM call except tool selection")
TODAY = gio_vn.hom_nay().isoformat()
YESTERDAY = (gio_vn.hom_nay() - __import__("datetime").timedelta(days=1)).isoformat()
MES_CALLS = [0]
MES_ROWS = [[]]
SCAN_ROWS = [[]]
MES_STATUS = [200]
def _segments(day):
    # Three fake shifts for one calendar day, line BA01 (workDate matches).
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
    return {"intent": "statistic", "source": "31b"}
async def fake_none(*a, **kw):
    return None
async def fake_analysis(**kw):
    return "fake comment"
def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"
# Fake machine catalogue: four near-identical plasma machines, TMS.
FAKE_MACHINES = [{"factory": "TMS", "equipment_code": "TMS-023-000%d" % (i + 1),
                  "equipment_name": "Plasma 1%s" % s, "equipment_class_name": "Plasma cleaning M/C",
                  "state": "RUNNING"} for i, s in enumerate(("A", "B", "C", "D"))] + [{"factory": "TMS", "equipment_code": "TMS-099-0009", "equipment_name": "Laser 9", "equipment_class_name": "Laser", "state": "RUNNING"}]
CODES4 = ["TMS-023-000%d" % (i + 1) for i in range(4)]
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
    fs.install(lambda q: Groq.plan(fs.question_of({"messages": [{}, {"content": q}]})) if False else (Groq.plan(q) if callable(Groq.plan) else Groq.plan))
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
def ask(text, plan, sid, factory="TMS", locale="vi"):
    Groq.plan, Groq.asked = plan, []
    fs.CALLS.clear()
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
def _note(body):
    return str(body.get("rerun_note") or "") + " " + str(body.get("chat_text") or "")
def _reset(sid):
    EXCH.pop(sid, None)
    Ctx.by_sid.pop(sid, None)
    Ctx.luu.pop(sid, None)
    FC.store.clear()
    MES_CALLS[0] = 0
    MES_ROWS[0] = []
    SCAN_ROWS[0] = []
    MES_STATUS[0] = 200
def _win(start, phrase):
    return {"start": start, "end": "bay_gio", "day": TODAY,
            "detail": "trong_ngay:%s-bay_gio" % start, "phrase": phrase}
def _intraday_frame(start, phrase):
    # Shape test_32s_current_shift.py validates: ngay + ket_thuc present.
    return {"kieu": "trong_ngay", "bat_dau": start, "ket_thuc": "bay_gio",
            "ngay": {"vi_tri": "nay"}, "nguyen_van": phrase}
def _sl_window(start, phrase):
    return fs.data("san_luong", {"factory": "TMS", "time_window": _win(start, phrase)},
                    period=_intraday_frame(start, phrase))
def _ds_window(phrase, ref=True):
    return fs.data("dem_serial", {"factory": "TMS", "time_window": _win("dau_ca", "s\u00e1ng gi\u1edd")},
                    period=_intraday_frame("dau_ca", "s\u00e1ng gi\u1edd"),
                    tham_chieu_cau_truoc=ref, doi_tuong=[{"nguyen_van": phrase, "loai": "may"}])
# Tickets as the real selector answered them on prod (scripted per question).
_DS_L3_FRAME = _intraday_frame("current_shift", "từ đầu ca tới giờ")
TICKETS = {
    "sang gio san luong tms sao roi": _sl_window("dau_ca", "sáng giờ"),
    "vay bao nhieu so serial di qua may plasma 1?": _ds_window("may plasma 1"),
    "tu dau ca toi gio": fs.data("dem_serial", {"factory": "TMS", "time_window": _win("current_shift", "từ đầu ca tới giờ")},
                                 period=_DS_L3_FRAME, tham_chieu_cau_truoc=True),
    "tu 7h sang": fs.data("dem_serial", {"factory": "TMS", "time_window": _win("07:00", "từ 7h sáng")},
                          period=_intraday_frame("07:00", "từ 7h sáng"), tham_chieu_cau_truoc=True),
    "hom qua": fs.data("dem_serial", {"factory": "TMS", "time_window": {"start": YESTERDAY + "T00:00", "end": YESTERDAY + "T23:59", "day": YESTERDAY, "detail": "trong_ngay:00:00-23:59", "phrase": "hôm qua"}},
                       period=fs.calendar("hôm qua", "ngay", "truoc"), tham_chieu_cau_truoc=True),
    "TMS-023-0001": fs.data("dem_serial", {"factory": "TMS"},
                            period={"kieu": "khong_co", "nguyen_van": "TMS-023-0001"}, tham_chieu_cau_truoc=True,
                            doi_tuong=[{"nguyen_van": "TMS-023-0001", "loai": "may"}]),
    "dem serial may Plasma 1B": fs.data("dem_serial", {"factory": "TMS"},
                                        doi_tuong=[{"nguyen_van": "Plasma 1B", "loai": "may"}]),
}
def reply_for(q):
    return TICKETS.get(q)
def _scan_rows(n=3):
    import datetime as _dt
    now = gio_vn.bay_gio()
    return [{"productionTime": (now - _dt.timedelta(minutes=15 + 5 * i)).isoformat(),
             "serialQty": 1, "serialNo": "SN-31B-%d" % (i + 1),
             "process": "TMS-PROC-FAKE", "lineCode": "BA01", "actualDate": TODAY} for i in range(n)]
def _prod_rows():
    return [{"planDate": TODAY, "line": {"code": "BA01", "name": "BA01"}, "planQty": 100,
             "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"},
             "process": {"code": "P"}, "tactTime": 1}]
def _asked_q():
    return fs.CALLS[0][0] if fs.CALLS else ""
def _rec(sid, idx):
    ex = EXCH.get(sid, [])
    return (ex[idx].get("turn_record") or {}) if len(ex) > idx else {}


P_SL_LINE = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}
def _sl_named():
    return fs.data("san_luong", {"group_by": ["line"]},
                   period=fs.named("tháng 8/2026", month="tháng 8", year="2026"),
                   chi_so=["actual_production_qty"])
def _merge_params():
    return fs.data("san_luong", {"group_by": ["line"]},
                   period={"kieu": "khong_co"}, chi_so=["actual_production_qty"],
                   tham_chieu_cau_truoc=True)
def _aug_rows():
    return [{"planDate": "2026-08-10", "line": {"code": "BA01", "name": "BA01"}, "planQty": 100,
             "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"},
             "process": {"code": "P"}, "tactTime": 1}]
def _blocks_text(body):
    out = []
    for b in body.get("blocks") or []:
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("content"), str):
            out.append(b["content"])
    return "\n".join(out)
Q_SL = "sản lượng line BA01 tháng 8/2026"
Q_PER = "sản lượng line BA01"
Q_DS = "vay bao nhieu so serial di qua may plasma 1?"
def sc_rerun_data():
    sid = "e214-data"
    _reset(sid)
    MES_ROWS[0] = _aug_rows()
    ask(Q_SL, _sl_named(), sid)
    code, b = ask("thử lại", _merge_params(), sid)
    check("DATA rerun keeps rerun_note with the rerun question (%s %s)" % (code, b.get("rerun_note")),
          code == 200 and b.get("rerun_question") == Q_SL and Q_SL in str(b.get("rerun_note") or ""))
    check("DATA rerun chat_text starts with the title (%s)" % (str(b.get("chat_text") or "")[:80],),
          str(b.get("chat_text") or "").startswith(str(b.get("rerun_note") or "x")))
    check("DATA rerun blocks match chat_text head (%s)" % (_blocks_text(b)[:80],),
          _blocks_text(b).startswith(str(b.get("rerun_note") or "x")))
def sc_rerun_machine():
    sid = "e214-mach-ref"
    _reset(sid)
    code, bref = ask(Q_DS, _ds_window("may plasma 1"), sid)
    pure = str(bref.get("chat_text") or "")
    check("MACH ref turn is a plain dem_serial ask-back (%s %s)" % (code, (bref.get("intent") or {})),
          code == 200 and (bref.get("intent") or {}).get("intent") == "clarify" and not bref.get("rerun_note"))
    sid = "e214-mach"
    _reset(sid)
    ask(Q_DS, _ds_window("may plasma 1"), sid)
    code, b = ask("thử lại", _ds_window("may plasma 1"), sid)
    txt = str(b.get("chat_text") or "")
    check("MACH rerun ask-back has no rerun_note / rerun_question keys (%s %s)" % (code, sorted(k for k in b if k.startswith("rerun"))),
          code == 200 and "rerun_note" not in b and "rerun_question" not in b)
    check("MACH rerun ask-back has no rerun title (%s)" % (txt[:80],), "Chạy lại câu trước" not in txt)
    check("MACH rerun ask-back = understood prefix + intact ask-back text (%s)" % (txt[:80],),
          txt == "Câu trước: " + Q_DS + " —\n\n" + pure)
    check("MACH rerun ask-back blocks match chat_text (%s)" % (_blocks_text(b)[:80],), _blocks_text(b) == txt)


def sc_rerun_period():
    sid = "e214-per"
    _reset(sid)
    ask(Q_PER, P_SL_LINE, sid)
    code, b = ask("thử lại", P_SL_LINE, sid)
    txt = str(b.get("chat_text") or "")
    check("PER rerun ask-back is a period clarify (%s %s %s)" % (code, b.get("needs_period"), b.get("missing")),
          code == 200 and b.get("needs_period") is True)
    check("PER rerun ask-back has no rerun_note and no title (%s)" % (txt[:80],),
          "rerun_note" not in b and "Chạy lại câu trước" not in txt)
    check("PER rerun ask-back starts with the understood prefix (%s)" % (txt[:80],),
          txt.startswith("Câu trước: " + Q_PER + " —"))
    check("PER rerun ask-back blocks match chat_text (%s)" % (_blocks_text(b)[:80],), _blocks_text(b) == txt)
def sc_clarify_not_rerun():
    sid = "e214-plain"
    _reset(sid)
    code, b = ask(Q_PER, P_SL_LINE, sid)
    txt = str(b.get("chat_text") or "")
    check("PLAIN period ask-back (not a rerun) has no prefix and no note (%s)" % (txt[:80],),
          code == 200 and not txt.startswith("Câu trước:") and "rerun_note" not in b)
def sc_rerun_en_ko():
    sid = "e214-en"
    _reset(sid)
    ask(Q_PER, P_SL_LINE, sid, locale="en")
    code, b = ask("try again", P_SL_LINE, sid, locale="en")
    txt = str(b.get("chat_text") or "")
    check("EN rerun period ask-back: English prefix, no title, no note (%s)" % (txt[:80],),
          code == 200 and txt.startswith("Previous question: " + Q_PER + " —") and "Re-running" not in txt and "rerun_note" not in b)
    sid = "e214-ko"
    _reset(sid)
    ask(Q_PER, P_SL_LINE, sid, locale="ko")
    code, b = ask("다시 해줘", P_SL_LINE, sid, locale="ko")
    txt = str(b.get("chat_text") or "")
    check("KO rerun period ask-back: Korean prefix, no title, no note (%s)" % (txt[:80],),
          code == 200 and txt.startswith("이전 질문: " + Q_PER + " —") and "다시 실행합니다" not in txt and "rerun_note" not in b)
def sc_unit_signals():
    fn = getattr(appmod, "_payload_is_clarify", None)
    check("UNIT helper _payload_is_clarify exists", callable(fn))
    if not callable(fn):
        return
    check("UNIT intent clarify -> True", fn({"intent": {"intent": "clarify"}}) is True)
    check("UNIT decision mode clarify only -> True", fn({"intent": {"intent": "query"}, "decision": {"mode": "clarify"}}) is True)
    check("UNIT missing only -> True", fn({"intent": {"intent": "query"}, "missing": ["may"]}) is True)
    check("UNIT needs_period only -> True", fn({"needs_period": True}) is True)
    check("UNIT needs_factory only -> True", fn({"needs_factory": True}) is True)
    check("UNIT data payload -> False", fn({"intent": {"intent": "query"}, "decision": {"mode": "table"}, "missing": None}) is False)
    check("UNIT chat payload -> False", fn({"intent": {"intent": "chat"}, "decision": {"mode": "chat"}}) is False)
try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_rerun_data()
    sc_rerun_machine()
    sc_rerun_period()
    sc_clarify_not_rerun()
    sc_rerun_en_ko()
    sc_unit_signals()
finally:
    restore()
print("%s — %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
