# -*- coding: utf-8 -*-
"""KHOAN-31B-HOI-MAY-GIU-CONG-CU V1: a time-only follow-up of a pending
machine ask-back keeps the pending tool; the "rerun previous question"
note only names a question this turn actually reruns (same tool).

Real chain (aidev 12/11, TMS): L1 "sang gio san luong tms sao roi" ->
san_luong; L2 "vay bao nhieu so serial di qua may plasma 1?" -> dem_serial,
four near-identical machines -> ask back to pick one; L3 "tu dau ca toi gio"
-> san_luong with a wrong "Chay lai cau truoc: <L2>" title, and L2 itself
carried a wrong "Chay lai cau truoc: <L1>" title. Through a real /analyze
with a fake selector (tickets scripted per question, as the real LLM
answered them) and fake MES / machine catalogue. Note: L3 is spelled 'tu dau ca toi gio' (the real turn typed 'gjo'); the text-side frame reader cannot parse 'gjo', so the scripted question uses the correct spelling - the ticket is unchanged; its frame phrase is 'từ đầu ca tới giờ' to match the question after normalization ('đến' would be dropped). EN L1 uses dau_ca + 'so far this morning' and KO L1 dau_ca + '오늘 아침' (the phrases kiem_khung_thoi_gian accepts for a morning question). Run: python
tests/test_31b_ask_back_keeps_tool.py (from Backend)."""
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
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
# E863: pin the VN clock FULLY to one fixed instant for every path. The old
# E624 pin kept the real run DATE (only the time of day was fixed), so the
# suite still depended on the day it ran. The fixed instant is absolute
# (2026-11-20, a Friday) and is chosen by E863_CLOCK: "day" (default) ->
# 10:00 VN, "night" -> 22:30 VN of the same VN day; both instants keep the
# scenarios' morning frame on the same production day, and the suite must
# give the same result under both. Every clock read in app/ funnels through
# the gio_vn.bay_gio / gio_vn.hom_nay module attributes (the single
# datetime.now(VN) source is app/dw/gio_vn.py:19), so replacing those two
# module attributes pins every path; a call with an explicit instant keeps
# the real conversion. restore() puts the real functions back.
import datetime as _dt31b
_PIN_NIGHT_31B = os.environ.get("E863_CLOCK") == "night"
_REAL_BAY_GIO_31B = gio_vn.bay_gio
_REAL_HOM_NAY_31B = gio_vn.hom_nay
_FIXED_NOW_31B = _dt31b.datetime(2026, 11, 20, 22 if _PIN_NIGHT_31B else 10,
                                 30 if _PIN_NIGHT_31B else 0, tzinfo=gio_vn.VN)
_FIXED_DAY_31B = _FIXED_NOW_31B.date()
gio_vn.bay_gio = lambda now=None: _FIXED_NOW_31B if now is None else _REAL_BAY_GIO_31B(now)
gio_vn.hom_nay = lambda now=None: _FIXED_DAY_31B if now is None else _REAL_HOM_NAY_31B(now)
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
class Ctx:
    by_sid = {}
    async def get_or_create_conversation(self, **kw):
        return 1
    luu = {}
    async def save_message(self, **kw):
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
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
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
async def fake_none(*a, **kw):
    return None
async def fake_analysis(**kw):
    return "fake comment"
def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"
# Fake machine catalogue: four near-identical plasma machines, TMS.
FAKE_MACHINES = [{"factory": "TMS", "equipment_code": "PLASMA-1%s" % s,
                  "equipment_name": "Plasma 1%s" % s, "equipment_class_name": "Plasma",
                  "state": "RUNNING"} for s in ("A", "B", "C", "D")]
async def _fake_machines(factory):
    return [dict(m) for m in FAKE_MACHINES]
async def _fake_rights(factory):
    return []
async def _fake_process(fac_api, ma_may):
    return {"process_id": "PROC-FAKE", "so_may": 1}
FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,  "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
 "machines": tt.nap_danh_muc_may, "rights": tt.nha_may_co_quyen, "process": dss._cong_doan}
def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    tt.nap_danh_muc_may = _fake_machines
    tt.nha_may_co_quyen = _fake_rights
    dss._cong_doan = _fake_process
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
def restore():
    gio_vn.bay_gio = _REAL_BAY_GIO_31B
    gio_vn.hom_nay = _REAL_HOM_NAY_31B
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
def _frame_trong_ngay(start, phrase):
    # Shape test_32s_current_shift.py validates: ngay + ket_thuc present.
    return {"kieu": "trong_ngay", "bat_dau": start, "ket_thuc": "bay_gio",
            "ngay": {"vi_tri": "nay"}, "nguyen_van": phrase}
def _sl_window(start, phrase):
    return fs.data("san_luong", {"factory": "TMS", "time_window": _win(start, phrase)},
                    period=_frame_trong_ngay(start, phrase))
def _ds_window(phrase, ref=True):
    return fs.data("dem_serial", {"factory": "TMS", "time_window": _win("dau_ca", "s\u00e1ng gi\u1edd")},
                    period=_frame_trong_ngay("dau_ca", "s\u00e1ng gi\u1edd"),
                    tham_chieu_cau_truoc=ref, doi_tuong=[{"loai": "may", "nguyen_van": phrase}])
# Tickets the real LLM returned for the chain (scripted per question text).
TICKETS = {
    "sang gio san luong tms sao roi": _sl_window("dau_ca", "sáng giờ"),
    "vay bao nhieu so serial di qua may plasma 1?": _ds_window("may plasma 1"),
    "tu dau ca toi gio": fs.data("san_luong", {"factory": "TMS", "time_window": _win("current_shift", "từ đầu ca tới giờ")},
                                 period=_frame_trong_ngay("current_shift", "từ đầu ca tới giờ"), tham_chieu_cau_truoc=True),
    "sản lượng line BA01 từ đầu ca đến giờ": fs.data("san_luong", {"factory": "TMS", "group_by": ["line"], "line": "BA01", "time_window": _win("current_shift", "từ đầu ca đến giờ")}, period=_frame_trong_ngay("current_shift", "từ đầu ca đến giờ")),
    "Plasma 1B": fs.data("dem_serial", {"factory": "TMS", "time_window": _win("dau_ca", "sáng giờ")},
                         period=_frame_trong_ngay("dau_ca", "sáng giờ"),
                         tham_chieu_cau_truoc=True, doi_tuong=[{"loai": "may", "nguyen_van": "Plasma 1B"}]),
    "how is TMS output so far this morning": _sl_window("dau_ca", "so far this morning"),
    "so how many serials went through machine plasma 1?": _ds_window("machine plasma 1"),
    "from the start of the shift until now": fs.data("san_luong", {"factory": "TMS", "time_window": _win("current_shift", "from the start of the shift until now")},
                                                    period=_frame_trong_ngay("current_shift", "from the start of the shift until now"), tham_chieu_cau_truoc=True),
    "\uc624\ub298 \uc544\uce68 TMS \uc0dd\uc0b0\ub7c9\uc740 \uc5b4c\ud574\uc694?": _sl_window("dau_ca", "오늘 아침"),
    "플라즈마 1번 기계(Plasma 1)를 통과한 시리얼이 몇 개야?": _ds_window("Plasma 1"),
    "\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0": fs.data("san_luong", {"factory": "TMS", "time_window": _win("current_shift", "\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0")},
                                                            period=_frame_trong_ngay("current_shift", "\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0"), tham_chieu_cau_truoc=True),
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
    a = Groq.asked[0] if Groq.asked else ""
    return fs.question_of({"messages": [{}, {"content": a}]})
def _chain(sid, q1, q2, q3, locale="vi"):
    code1, b1 = ask(q1, reply_for, sid, locale=locale)
    code2, b2 = ask(q2, reply_for, sid, locale=locale)
    code3, b3 = ask(q3, reply_for, sid, locale=locale)
    return (code1, b1), (code2, b2), (code3, b3)
def _check_chain(sid, q1, q2, q3, locale, tag):
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    (c1, b1), (c2, b2), (c3, b3) = _chain(sid, q1, q2, q3, locale)
    check(tag + " L1 runs san_luong (%s %s)" % (c1, (b1.get("intent") or {}).get("source")),
          c1 == 200 and (b1.get("intent") or {}).get("source") == "san_luong")
    check(tag + " L1 has no rerun title", not b1.get("rerun_note") and "rerun_question" not in b1)
    check(tag + " L2 asks back listing 4 machines (%s)" % str(b2.get("chat_text") or "")[:160],
          c2 == 200 and (b2.get("intent") or {}).get("intent") == "clarify" and all(
              ("PLASMA-1%s" % s) in str(b2.get("chat_text") or "") for s in "ABCD"))
    check(tag + " L2 has no rerun title (new question, other tool than L1)",
          not b2.get("rerun_note") and "rerun_question" not in b2)
    check(tag + " L3 runs san_luong (%s)" % ((b3.get("intent") or {}).get("source"),),
          c3 == 200 and (b3.get("intent") or {}).get("source") == "san_luong")
    check(tag + " L3 has no rerun title (other tool than the asked question)",
          not b3.get("rerun_note") and "rerun_question" not in b3)
    check(tag + " L3 selector asked verbatim (%s)" % _asked_q(), _asked_q() == q3)
def sc_chain_vi():
    _check_chain("31b-vi", "sang gio san luong tms sao roi",
                  "vay bao nhieu so serial di qua may plasma 1?", "tu dau ca toi gio", "vi", "VI")
def sc_chain_en():
    _check_chain("31b-en", "how is TMS output so far this morning",
                  "so how many serials went through machine plasma 1?",
                  "from the start of the shift until now", "en", "EN")
def sc_chain_ko():
    _check_chain("31b-ko", "\uc624\ub298 \uc544\uce68 TMS \uc0dd\uc0b0\ub7c9\uc740 \uc5b4c\ud574\uc694?",
                  "플라즈마 1번 기계(Plasma 1)를 통과한 시리얼이 몇 개야?",
                  "\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "ko", "KO")
def sc_control_topic():
    sid = "31b-topic"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    ask("sang gio san luong tms sao roi", reply_for, sid)
    ask("vay bao nhieu so serial di qua may plasma 1?", reply_for, sid)
    code, b = ask("sản lượng line BA01 từ đầu ca đến giờ", reply_for, sid)
    check("TOPIC explicit other topic switches tool (%s)" % ((b.get("intent") or {}).get("source"),),
          code == 200 and (b.get("intent") or {}).get("source") == "san_luong")
    check("TOPIC explicit other topic has no rerun title", not b.get("rerun_note") and "rerun_question" not in b)
def sc_control_machine():
    sid = "31b-may"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    ask("sang gio san luong tms sao roi", reply_for, sid)
    ask("vay bao nhieu so serial di qua may plasma 1?", reply_for, sid)
    code, b = ask("Plasma 1B", reply_for, sid)
    rows = (b.get("planner_result") or {}).get("data") or []
    check("MAY machine reply counts that machine (%s)" % (rows,),
          code == 200 and len(rows) == 1 and rows[0].get("so_serial") == 3 and rows[0].get("may") == "PLASMA-1B")
    # GS E866 Q21 (docs/kho-du-lieu-MES.md): L2 was an ASK-BACK (no number
    # answered yet), so this reply only fills the asked slot and completes
    # that question - it is NOT a rerun, hence no rerun note/question. The
    # old expectation ('keeps the rerun title naming L2') was a wrong pin (G).
    check("MAY machine reply has no rerun title (GS E866 Q21: ask-back slot fill) (%s)" % _note(b)[:160],
          not b.get("rerun_note") and "rerun_question" not in b)
try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_chain_vi()
    sc_chain_en()
    sc_chain_ko()
    sc_control_topic()
    sc_control_machine()
finally:
    restore()
print("%s — %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
