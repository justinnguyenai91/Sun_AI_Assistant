# -*- coding: utf-8 -*-
'''KHOAN-E201-1-HOI-LAI-NGU-CANH-V1 (GS E201(1)+E211+E212): a period-only follow-up of a pending machine ask-back must re-run dem_serial with the asked question object phrase plus its own new frame: the machine stays ambiguous, so the reply is the service own HoiLai nhieu_may (the 4-machine list) and the turn record reports asked_back_missing [may] from that HoiLai, never the [period] fallback. Variants: L3 07:00 frame, L3 yesterday, L4 picking a machine code counts with the L3 frame, and a genuine missing-period ask-back still records [khung_gio]. Fake selector tickets are scripted as prod answered them; fake MES / catalogue are made up (E54). Run: python tests/test_e201_ask_back_context.py (from Backend).'''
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
from datetime import datetime as _datetime_e624  # noqa: E402
# E624-GHIM-GIO: pin the product clock to 10:00 VN on 2026-10-21 (a weekday
# day shift, after the 06:00 shift start) so the shift-start frames do not
# depend on the real hour the suite runs at. Same pattern as
# test_1b_time_frame_place: only a None argument is pinned, an explicit
# argument still goes through the real conversion.
_PINNED_NOW = _datetime_e624(2026, 10, 21, 10, 0, tzinfo=gio_vn.VN)
_REAL_BAY_GIO = gio_vn.bay_gio
_REAL_HOM_NAY = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _REAL_BAY_GIO(now)
gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _REAL_HOM_NAY(now)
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


def _askback_ok(tag, sid, code, b, idx):
    txt = str(b.get("chat_text") or "")
    check(tag + " HTTP 200 clarify dem_serial (%s %s)" % (code, (b.get("intent") or {})),
          code == 200 and (b.get("intent") or {}).get("intent") == "clarify" and (b.get("intent") or {}).get("source") == "dem_serial")
    check(tag + " lists the 4 machines (%s)" % txt[:200], all(c in txt for c in CODES4))
    check(tag + " payload missing == [may] (%s)" % (b.get("missing"),), b.get("missing") == ["may"])
    check(tag + " record asked_back_missing == [may] (%s)" % (_rec(sid, idx).get("asked_back_missing"),),
          _rec(sid, idx).get("asked_back_missing") == ["may"])


def sc_main():
    sid = "e201-main"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    c1, b1 = ask("sang gio san luong tms sao roi", reply_for, sid)
    check("MAIN L1 runs san_luong (%s %s)" % (c1, (b1.get("intent") or {}).get("source")),
          c1 == 200 and (b1.get("intent") or {}).get("source") == "san_luong")
    c2, b2 = ask("vay bao nhieu so serial di qua may plasma 1?", reply_for, sid)
    _askback_ok("MAIN L2", sid, c2, b2, 1)
    c3, b3 = ask("tu dau ca toi gio", reply_for, sid)
    _askback_ok("MAIN L3", sid, c3, b3, 2)
    check("MAIN L3 is not san_luong", (b3.get("intent") or {}).get("source") != "san_luong")
    _per3 = _rec(sid, 2).get("period") or {}
    check("MAIN L3 record keeps its frame (%s)" % (_per3,), (_per3.get("frame") or {}).get("bat_dau") == "current_shift")
    check("MAIN L3 record keeps doi_tuong of L2 (%s)" % (_rec(sid, 2).get("doi_tuong"),),
          any("plasma 1" in str(d.get("nguyen_van") or "").lower() for d in (_rec(sid, 2).get("doi_tuong") or []) if isinstance(d, dict)))
    c4, b4 = ask("TMS-023-0001", reply_for, sid)
    rows = (b4.get("planner_result") or {}).get("data") or []
    check("MAIN L4 counts the chosen machine with L3 frame (%s %s)" % (c4, rows),
          c4 == 200 and len(rows) == 1 and rows[0].get("may") == "TMS-023-0001" and rows[0].get("so_serial") == 3)


def sc_variant_hour():
    sid = "e201-hour"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    ask("sang gio san luong tms sao roi", reply_for, sid)
    ask("vay bao nhieu so serial di qua may plasma 1?", reply_for, sid)
    c3, b3 = ask("tu 7h sang", reply_for, sid)
    _askback_ok("HOUR L3", sid, c3, b3, 2)


def sc_variant_yesterday():
    sid = "e201-yday"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    ask("sang gio san luong tms sao roi", reply_for, sid)
    ask("vay bao nhieu so serial di qua may plasma 1?", reply_for, sid)
    c3, b3 = ask("hom qua", reply_for, sid)
    # A whole-day period ('hom qua') is a closed full day for dem_serial:
    # the service asks which machine (nhieu_may), not an hour window, so
    # the ky_lich period and the asked question object phrase must survive
    # so a later machine answer still re-runs the same question for yesterday.
    check("YDAY L3 clarify dem_serial asks may (%s %s)" % (c3, b3.get("missing")),
          c3 == 200 and (b3.get("intent") or {}).get("source") == "dem_serial" and b3.get("missing") == ["may"])
    check("YDAY L3 record asked_back_missing == [may] (%s)" % (_rec(sid, 2).get("asked_back_missing"),),
          _rec(sid, 2).get("asked_back_missing") == ["may"])
    check("YDAY L3 record keeps doi_tuong of L2 (%s)" % (_rec(sid, 2).get("doi_tuong"),),
          any("plasma 1" in str(d.get("nguyen_van") or "").lower() for d in (_rec(sid, 2).get("doi_tuong") or []) if isinstance(d, dict)))
    _per3 = _rec(sid, 2).get("period") or {}
    check("YDAY L3 record period is ky_lich (%s)" % (_per3,), _per3.get("kind") == "ky_lich")
    check("YDAY L3 record period covers the whole yesterday (%s)" % (_per3,),
          _per3.get("from") == YESTERDAY and _per3.get("to") == YESTERDAY)


def sc_before_shift():
    # Deliberate 04:30 case: before the 06:00 shift start, the same
    # san_luong 'since shift start' turn cannot run yet -- the product asks
    # back for the period (needs_period, 'shift not started yet' wording).
    # This pins that current behaviour instead of hiding it behind the
    # 10:00 pin above.
    sid = "e201-early"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    early = _PINNED_NOW.replace(hour=4, minute=30)
    gio_vn.bay_gio = lambda now=None: early if now is None else _REAL_BAY_GIO(now)
    gio_vn.hom_nay = lambda now=None: early.date() if now is None else _REAL_HOM_NAY(now)
    try:
        code, b = ask("sang gio san luong tms sao roi", reply_for, sid)
    finally:
        gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _REAL_BAY_GIO(now)
        gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _REAL_HOM_NAY(now)
    check("EARLY 04:30 san_luong asks back period, shift not started (%s %s %s)" % (code, b.get("missing"), b.get("needs_period")),
          code == 200 and (b.get("intent") or {}).get("source") == "period" and b.get("missing") == ["period"]
          and b.get("needs_period") is True and "ch\u01b0a v\u00e0o ca" in str(b.get("chat_text") or ""))


def sc_period_missing():
    sid = "e201-noperiod"
    _reset(sid)
    SCAN_ROWS[0] = _scan_rows(3)
    MES_ROWS[0] = _prod_rows()
    code, b = ask("dem serial may Plasma 1B", reply_for, sid)
    check("NOPERIOD record asked_back_missing == [khung_gio] (%s %s)" % (code, _rec(sid, 0)),
          _rec(sid, 0).get("asked_back_missing") == ["khung_gio"])


try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_main()
    sc_variant_hour()
    sc_variant_yesterday()
    sc_period_missing()
    sc_before_shift()
finally:
    restore()
print("%s — %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
