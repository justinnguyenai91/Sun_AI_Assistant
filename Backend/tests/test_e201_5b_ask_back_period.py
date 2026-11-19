# -*- coding: utf-8 -*-
'''KHOAN-E201-5B-HOI-LAI-GIU-KY-V1: a rule plan answering an ask-back for a slot other than the period inherits the asked turn period frame (select common path); DmClarify / ScanClarify / intraday HoiLai replies carry their missing slot. A clarify reply that asks for a slot other than the period (line, code) must carry that slot as its missing list, so the turn record names the asked slot instead of the ['period'] fallback and the answering turn keeps the asked question period frame (frame_from_pending). Chains of 2 turns per session through /analyze, fake selector tickets scripted as prod answered them, fake MES / warehouse made up (E54): (1) deep-dive yesterday without a line -> L1 payload and record name the line slot (its answering turn is blocked upstream of this package's files, see XONG); (2) an ambiguous approved name ('main box', 5 material codes at FAC01 in the real name map) with a period -> L2 picks a code and keeps yesterday; (3) a trace without a code -> L1 payload and record name the code slot, L2 traces the given code; (control) a genuine period question still records ['period']. Run: python tests/test_e201_5b_ask_back_period.py (from Backend).'''
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy, io, json, logging, os, sys
from datetime import date
from decimal import Decimal
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
API_KEY = "test-key-e201-5"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
 "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core", "DW_READER_PASSWORD": "Pw!e2015#x",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tokE2015-DichVu", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://be2015:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
import types as _types_ga
_stub = _types_ga.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope_ga(*a, **k):
    raise RuntimeError("e201-5: Groq must not be called except selector")
def _nope_sync_ga(*a, **k):
    raise RuntimeError("e201-5: Groq must not be called except selector")
_stub.chat_async = _nope_ga
_stub.chat_sync = _nope_sync_ga
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
# E624: pin the VN clock to a fixed daytime hour so night runs (01:30-05:00 VN)
# see the same shift frame as daytime runs (ca_chua_tach at 04:30 otherwise).
_REAL_BAY_GIO_E2015B = gio_vn.bay_gio
_REAL_HOM_NAY_E2015B = gio_vn.hom_nay
_FIXED_NOW_E2015B = _REAL_BAY_GIO_E2015B().replace(hour=10, minute=0, second=0, microsecond=0)
_FIXED_DAY_E2015B = _FIXED_NOW_E2015B.date()
gio_vn.bay_gio = lambda now=None: _FIXED_NOW_E2015B if now is None else _REAL_BAY_GIO_E2015B(now)
gio_vn.hom_nay = lambda now=None: _FIXED_DAY_E2015B if now is None else _REAL_HOM_NAY_E2015B(now)
from app.dw import hoi_sau as hs  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
import _fake_selector as fs  # noqa: E402
from app.adapters import danh_muc_service as dms_mod  # noqa: E402
from app.adapters import scan_count_service as scs_mod  # noqa: E402
from app.adapters import production_intraday as pi_mod  # noqa: E402
from app.adapters import dem_serial_service as dss_mod  # noqa: E402
from app.planner import hieu_cau as hc_mod  # noqa: E402
from app.planner import ticket_adapter as ta_mod  # noqa: E402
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
        raise RuntimeError("e201-5: no LLM call except tool selection")
TODAY = gio_vn.hom_nay().isoformat()
YESTERDAY = (gio_vn.hom_nay() - __import__("datetime").timedelta(days=1)).isoformat()
MES_ROWS = [[]]
async def fake_request(method, url, **kw):
    if str(url).endswith(ss.TOKEN_CHECK_PATH):
        return mes_gateway.CachedResponse(200, json.dumps({"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(200, json.dumps({"data": MES_ROWS[0], "totalElements": len(MES_ROWS[0])}))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))
async def fake_none(*a, **kw):
    return None
async def fake_analysis(**kw):
    return "fake comment"
def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"
def run_fake(metric, mode="du"):
    def run(sql, params):
        if sql == hs.sql_cham_diem(metric):
            rows = [("mau", None, None, True, 1000, 10, 1000), ("mau", None, None, False, 4000, 28, 4000)]
            if metric == "loi":
                rows += [("tu", "symptom", "S1", True, 50, 5, None), ("tu", "symptom", "S1", False, 40, 4, None),
                         ("tu", "symptom", "S2", True, 5, 1, None), ("tu", "symptom", "S2", False, 40, 4, None)]
            else:
                rows += [("tu", "equipment", "E1", True, 120, 4, None), ("tu", "equipment", "E1", False, 60, 2, None)]
            return rows
        if sql == hs.sql_lich():
            return [(date(2026, 9, 1), True, 480, "A,B", 30, 2, 3, 12, "A", 500)]
        return []
    return run
class FakeWarehouse:
    calls = []
    @staticmethod
    async def snapshot_date(factory):
        FakeWarehouse.calls.append(("snap", factory))
        return gio_vn.hom_nay()
    @staticmethod
    async def hoi_sau(factory, chi_so, line_code, model, d0, d1):
        FakeWarehouse.calls.append(("hoi_sau", factory, chi_so, line_code, model, d0, d1))
        out = hs.phan_tich(factory, chi_so, 50, model, d0, d1, run_fake(chi_so))
        out["line_code"] = line_code
        return out
    @staticmethod
    async def truy_vet(factory, chieu, ma, ten="label_no", tran=None):
        FakeWarehouse.calls.append(("truy_vet", factory, chieu, ma, ten))
        return {"trang_thai": "khong_tim_thay", "ly_do": "code not in the fake warehouse"}
SVC = {"dm": None, "sc": None}
async def fake_dm_run(plan, index_loader=None):
    if SVC["dm"] == "missing_factory":
        raise dms_mod.DmClarify("missing_factory")
    if SVC["dm"] == "node_not_found":
        raise dms_mod.DmClarify("node_not_found", text="fake node text")
    return {"chat_text": "fake dm", "rows": [], "result": {}}
async def fake_sc_run(plan, index_loader=None):
    if SVC["sc"] == "missing_period":
        raise scs_mod.ScanClarify("missing_period")
    if SVC["sc"] == "node_not_found":
        raise scs_mod.ScanClarify("node_not_found", text="fake node text")
    return {"chat_text": "fake sc", "rows": [], "result": {}}
async def fake_pi_run(plan):
    raise dss_mod.HoiLai("thieu_khung")
FAKE_MACHINES = [{"factory": "TMS", "equipment_code": "TMS-023-0001", "equipment_name": "Plasma 1A", "equipment_class_name": "Plasma cleaning M/C", "state": "RUNNING"}]
async def _fake_machines(factory):
    return [dict(m) for m in FAKE_MACHINES]
async def _fake_rights(factory):
    return []
FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,  "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
 "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
 "machines": tt.nap_danh_muc_may, "rights": tt.nha_may_co_quyen,
 "snap": dw_reader.snapshot_date, "hoi_sau": dw_reader.hoi_sau, "truy_vet": dw_reader.truy_vet,
 "dm": dms_mod.chay, "sc": scs_mod.chay, "pi": pi_mod.run}
def install():
    groq_keys.has_keys = lambda: True
    fs.install(lambda q: Groq.plan(q) if callable(Groq.plan) else Groq.plan)
    ts.ENABLED = True
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_record_exchange
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    tt.nap_danh_muc_may = _fake_machines
    tt.nha_may_co_quyen = _fake_rights
    dw_reader.snapshot_date = FakeWarehouse.snapshot_date
    dw_reader.hoi_sau = FakeWarehouse.hoi_sau
    dw_reader.truy_vet = FakeWarehouse.truy_vet
    dms_mod.chay = fake_dm_run
    scs_mod.chay = fake_sc_run
    pi_mod.run = fake_pi_run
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
    tt.nap_danh_muc_may = REAL["machines"]
    tt.nha_may_co_quyen = REAL["rights"]
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader.hoi_sau = REAL["hoi_sau"]
    dw_reader.truy_vet = REAL["truy_vet"]
    dms_mod.chay = REAL["dm"]
    scs_mod.chay = REAL["sc"]
    pi_mod.run = REAL["pi"]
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
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-e2015", **ctx}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}
def _reset(sid):
    EXCH.pop(sid, None)
    Ctx.by_sid.pop(sid, None)
    Ctx.luu.pop(sid, None)
    FC.store.clear()
    MES_ROWS[0] = []
    FakeWarehouse.calls = []
def _rec(sid, idx):
    ex = EXCH.get(sid, [])
    return (ex[idx].get("turn_record") or {}) if len(ex) > idx else {}
def _filters(body):
    return ((body.get("decision") or {}).get("filters") or {})
def _prod_rows():
    return [{"planDate": TODAY, "line": {"code": "BA01", "name": "BA01"}, "planQty": 100,
             "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"},
             "process": {"code": "P"}, "tactTime": 1}]
_YDAY = fs.calendar("hôm qua", "ngay", "truoc")
def _trace_ticket(code=None):
    # Ticket-shaped reply, as prod's selector answers a trace (ticket_adapter
    # fills args.ma from the ticket's own object; a plan-shaped reply never
    # reaches the adapter). L1 carries yesterday; the code answer carries none.
    tg = {"kieu": "ky_lich", "nguyen_van": "hôm qua", "don_vi": "ngay", "vi_tri": "truoc",
          "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "",
          "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
          "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    if code:
        tg = dict(tg, kieu="khong_co", nguyen_van="", don_vi="", vi_tri="")
    t = {"loai_cau": "du_lieu", "cong_cu": "truy_vet", "chi_so": [], "y_dinh": "",
         "nha_may": "TMS", "nha_may_nguyen_van": "TMS", "thoi_gian": tg,
         "doi_tuong": [], "pham_vi": [], "chia_theo": [],
         "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
         "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
         "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
         "tham_chieu": "cau_truoc" if code else "khong", "thieu": [],
         "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    if code:
        t["doi_tuong"] = [{"loai": "nhan", "nguyen_van": code}]
    return t
def _no_period(code_text):
    return {"kieu": "khong_co", "nguyen_van": code_text}
# E701: real ticket shape for the scan-count / dem_serial cases below.
# A ticket is built by hand (same flat field list as test_ticket_adapter),
# then converted exactly as production does in goi_tool_select:
# ticket -> ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung.
# The day frame is a named day (ngay_ten 2026-10-01), a past single day
# with no hours, so dem_serial counts the whole day 00:00-23:59.
def _ticket_day():
    return {"kieu": "ngay_ten", "nguyen_van": "ngày 2026-10-01", "don_vi": "",
            "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "2026-10-01",
            "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
            "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
def _ticket(cong_cu, chi_so, doi_tuong, thoi_gian=None):
    return {"loai_cau": "du_lieu", "cong_cu": cong_cu, "chi_so": list(chi_so),
            "y_dinh": "", "nha_may": "TMS", "nha_may_nguyen_van": "TMS",
            "thoi_gian": thoi_gian if thoi_gian is not None else _ticket_day(),
            "doi_tuong": list(doi_tuong), "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
def _ticket_frame(ticket, question):
    legacy = ta_mod.to_legacy_obj(copy.deepcopy(ticket))
    return legacy, hc_mod.kiem_khung(legacy, question, {})
_SCAN_Q = "Lượt quét ở line L1 ngày 2026-10-01 là bao nhiêu?"
_SCAN_TICKET = _ticket("scan_count", ["so_luot_quet"],
                       [{"loai": "line", "nguyen_van": "L1"}])
_DS_DAY_Q = "Máy Plasma 1A đếm được bao nhiêu serial ngày 2026-10-01?"
_DS_DAY_TICKET = _ticket("dem_serial", ["so_serial"],
                         [{"loai": "may", "nguyen_van": "Plasma 1A"}])
_DS_NO_FRAME_Q = "Máy Plasma 1A đếm được bao nhiêu serial?"
_DS_NO_FRAME_TICKET = _ticket("dem_serial", ["so_serial"],
                              [{"loai": "may", "nguyen_van": "Plasma 1A"}],
                              thoi_gian={"kieu": "khong_co", "nguyen_van": "",
                                          "don_vi": "", "vi_tri": "", "so_nguyen_van": "",
                                          "ngay_nguyen_van": "", "thang_nguyen_van": "",
                                          "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
                                          "gio_bat_dau_nguyen_van": "",
                                          "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                                          "tu_nguyen_van": "", "den_nguyen_van": ""})
TICKETS = {
    "vì sao lỗi hôm qua tăng?": fs.data("hoi_sau", {"factory": "TMS", "chi_so": "loi"}, period=_YDAY),
    "RA01": fs.data("hoi_sau", {"factory": "TMS", "chi_so": "loi", "line": "RA01"}, period=_no_period("RA01"), tham_chieu_cau_truoc=True),
    "vì sao lỗi line RA01 tăng?": fs.data("hoi_sau", {"factory": "TMS", "chi_so": "loi", "line": "RA01"}, period=_no_period("vì sao lỗi line RA01 tăng?"), tham_chieu_cau_truoc=True),
    "vì sao lỗi line RA01 tuần này tăng?": fs.data("hoi_sau", {"factory": "TMS", "chi_so": "loi", "line": "RA01"}, period=fs.calendar("tuần này", "tuan", "nay")),
    "danh mục trạm của line RA01": fs.data("danh_muc", {"factory": "TMS"}),
    _SCAN_Q: _SCAN_TICKET,
    _DS_DAY_Q: _DS_DAY_TICKET,
    _DS_NO_FRAME_Q: _DS_NO_FRAME_TICKET,
    "sản lượng từ đầu ca tới giờ": fs.data("san_luong", {"factory": "TMS"}, period={"kieu": "trong_ngay", "nguyen_van": "từ đầu ca tới giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}),
    "sản lượng tms": fs.data("san_luong", {"factory": "TMS"}),
}
def reply_for(q):
    return TICKETS.get(q)
def _hs_calls():
    return [c for c in FakeWarehouse.calls if c[0] == "hoi_sau"]
def sc_hoi_sau_line():
    sid = "e2015b-hs"
    _reset(sid)
    c1, b1 = ask("vì sao lỗi hôm qua tăng?", reply_for, sid)
    check("HS L1 clarify hoi_sau_line (%s %s)" % (c1, (b1.get("intent") or {})),
          c1 == 200 and (b1.get("intent") or {}).get("source") == "hoi_sau_line")
    check("HS L1 payload missing == [line] (%s)" % (b1.get("missing"),), b1.get("missing") == ["line"])
    check("HS L1 record asked_back_missing == [line] (%s)" % (_rec(sid, 0).get("asked_back_missing"),),
          _rec(sid, 0).get("asked_back_missing") == ["line"])
    c2, b2 = ask("RA01", reply_for, sid)
    hs = _hs_calls()
    check("HS L2 runs hoi_sau RA01 with yesterday, no period ask-back (%s %s %s)" % (c2, b2.get("needs_period"), hs),
          c2 == 200 and not b2.get("needs_period") and any(h[3] == "RA01" and str(h[5])[:10] == YESTERDAY and str(h[6])[:10] == YESTERDAY for h in hs))
def sc_hoi_sau_rule():
    sid = "e2015b-hsr"
    _reset(sid)
    ask("vì sao lỗi hôm qua tăng?", reply_for, sid)
    c2, b2 = ask("vì sao lỗi line RA01 tăng?", reply_for, sid)
    hs = _hs_calls()
    check("HSR L2 rule plan runs with yesterday (%s %s %s)" % (c2, b2.get("needs_period"), hs),
          c2 == 200 and not b2.get("needs_period") and any(h[3] == "RA01" and str(h[5])[:10] == YESTERDAY and str(h[6])[:10] == YESTERDAY for h in hs))
def sc_hoi_sau_own_period():
    sid = "e2015b-hso"
    _reset(sid)
    ask("vì sao lỗi hôm qua tăng?", reply_for, sid)
    c2, b2 = ask("vì sao lỗi line RA01 tuần này tăng?", reply_for, sid)
    hs = _hs_calls()
    check("HSO L2 keeps its own week period, not yesterday (%s %s %s)" % (c2, b2.get("needs_period"), hs),
          c2 == 200 and not b2.get("needs_period") and any(h[3] == "RA01" and not (str(h[5])[:10] == YESTERDAY and str(h[6])[:10] == YESTERDAY) for h in hs))
def sc_dm():
    sid = "e2015b-dm"
    _reset(sid)
    SVC["dm"] = "missing_factory"
    c1, b1 = ask("danh mục trạm của line RA01", reply_for, sid)
    check("DM payload missing == [factory] (%s %s)" % (c1, b1.get("missing")),
          c1 == 200 and b1.get("missing") == ["factory"])
    check("DM record asked_back_missing == [factory] (%s)" % (_rec(sid, 0).get("asked_back_missing"),),
          _rec(sid, 0).get("asked_back_missing") == ["factory"])
    SVC["dm"] = "node_not_found"
    c2, b2 = ask("danh mục trạm của line RA01", reply_for, sid)
    check("DM node_not_found payload missing is None, no existing slot (%s %s)" % (c2, b2.get("missing")),
          c2 == 200 and b2.get("missing") is None)
    SVC["dm"] = None
def sc_scan():
    sid = "e2015b-sc"
    _reset(sid)
    # E701: the ticket itself carries line L1 and the named day 2026-10-01
    # through the production conversion chain, not a hand-built frame.
    _legacy, _frame = _ticket_frame(_SCAN_TICKET, _SCAN_Q)
    check("SC ticket legacy args line L1 (%s)" % ((_legacy.get("args") or {}),),
          (_legacy.get("args") or {}).get("line") == "L1")
    check("SC ticket frame keeps named day 2026-10-01 (%s)" % ((_frame or {}).get("thoi_gian"),),
          isinstance(_frame, dict) and ((_frame.get("thoi_gian") or {}).get("kieu") == "ngay_ten"
          and (_frame.get("thoi_gian") or {}).get("ngay_nguyen_van") == "2026-10-01"))
    _legacy_nf, _frame_nf = _ticket_frame(_DS_NO_FRAME_TICKET, _DS_NO_FRAME_Q)
    check("SC frameless ticket carries no named day (%s)" % ((_frame_nf or {}).get("thoi_gian"),),
          ((_frame_nf or {}).get("thoi_gian") or {}).get("kieu") == "khong_co")
    SVC["sc"] = "missing_period"
    c1, b1 = ask("Lượt quét ở line L1 ngày 2026-10-01 là bao nhiêu?", reply_for, sid)
    check("SC payload missing == [period] (%s %s)" % (c1, b1.get("missing")),
          c1 == 200 and b1.get("missing") == ["period"])
    check("SC record asked_back_missing == [period] (%s)" % (_rec(sid, 0).get("asked_back_missing"),),
          _rec(sid, 0).get("asked_back_missing") == ["period"])
    SVC["sc"] = "node_not_found"
    c2, b2 = ask("Lượt quét ở line L1 ngày 2026-10-01 là bao nhiêu?", reply_for, sid)
    check("SC node_not_found payload missing is None, no existing slot (%s %s)" % (c2, b2.get("missing")),
          c2 == 200 and b2.get("missing") is None)
    SVC["sc"] = None
def sc_dem_serial_day():
    # E701: a dem_serial ticket with the named day 2026-10-01 (a past
    # single day, no hours) counts the whole day 00:00-23:59 and must NOT
    # ask back for khung_gio. Dropping the frame (mutation) must ask back.
    sid = "e2015b-ds"
    _reset(sid)
    _legacy, _frame = _ticket_frame(_DS_DAY_TICKET, _DS_DAY_Q)
    check("DS ticket frame keeps named day 2026-10-01 (%s)" % ((_frame or {}).get("thoi_gian"),),
          isinstance(_frame, dict) and ((_frame.get("thoi_gian") or {}).get("ngay_nguyen_van") == "2026-10-01"))
    # Whole-day window, read straight from the frame (DB-free): the MES
    # count itself needs the warehouse DB, which this suite has none of,
    # so the /analyze turn below only proves the ask-back behaviour.
    check("DS day frame resolves to the whole day 00:00-23:59 on 2026-10-01 (%s)" % (dss_mod.khung_tu_phieu(_frame),),
          dss_mod.khung_tu_phieu(_frame) == (date(2026, 10, 1), "00:00", "23:59"))
    c1, b1 = ask(_DS_DAY_Q, reply_for, sid)
    check("DS day ticket does NOT ask khung_gio (%s %s)" % (c1, b1.get("missing")),
          c1 == 200 and b1.get("missing") is None)
    _reset(sid)
    c2, b2 = ask(_DS_NO_FRAME_Q, reply_for, sid)
    check("DS mutation: no frame asks khung_gio (%s %s)" % (c2, b2.get("missing")),
          c2 == 200 and b2.get("missing") == ["khung_gio"])
def sc_intraday():
    sid = "e2015b-pi"
    _reset(sid)
    c1, b1 = ask("sản lượng từ đầu ca tới giờ", reply_for, sid)
    check("PI payload missing == [khung_gio] (%s %s %s)" % (c1, (b1.get("intent") or {}), b1.get("missing")),
          c1 == 200 and (b1.get("intent") or {}).get("intent") == "clarify" and b1.get("missing") == ["khung_gio"])
    check("PI record asked_back_missing == [khung_gio] (%s)" % (_rec(sid, 0).get("asked_back_missing"),),
          _rec(sid, 0).get("asked_back_missing") == ["khung_gio"])
def sc_select_unit():
    import asyncio as _aio
    def hist(missing, frm, to):
        rec = {"question_type": "ask_back", "asked_back_missing": missing, "tool": "hoi_sau",
               "period": {"kind": "ky_lich", "from": frm, "to": to,
                          "frame": {"kieu": "ky_lich", "nguyen_van": "hôm qua", "don_vi": "ngay", "vi_tri": "truoc"}}}
        return [{"question": "vì sao lỗi hôm qua tăng?", "answer": {"turn_record": rec}}]
    def sel(missing, frm, to):
        Groq.plan, Groq.asked = reply_for, []
        for k in [k for k in FC.store if k.startswith("toolsel:")]:
            FC.store.pop(k, None)
        p = _aio.run(ts.select("RA01", {"history": hist(missing, frm, to), "factory_code": "TMS"}, "vi"))
        return (p or {}).get("args") or {}
    a1 = sel(["line"], YESTERDAY, YESTERDAY)
    check("UNIT select inherits pending period for [line] ask-back (%s)" % (a1,),
          str(a1.get("from") or "")[:10] == YESTERDAY and str(a1.get("to") or "")[:10] == YESTERDAY)
    a2 = sel(["period"], "2026-01-05", "2026-01-05")
    check("UNIT select does NOT inherit when ask-back was for the period (%s)" % (a2,),
          str(a2.get("from") or "")[:10] != "2026-01-05")
    a3 = sel(["khung_gio"], YESTERDAY, YESTERDAY)
    check("UNIT select does NOT inherit when ask-back was for the time window (%s)" % (a3,),
          str(a3.get("from") or "")[:10] != YESTERDAY)
def sc_period_control():
    sid = "e2015b-per"
    _reset(sid)
    c1, b1 = ask("sản lượng tms", reply_for, sid)
    check("PER L1 clarify needs_period (%s %s)" % (c1, b1.get("needs_period")), c1 == 200 and b1.get("needs_period") is True)
    check("PER L1 record asked_back_missing == [period] (%s)" % (_rec(sid, 0).get("asked_back_missing"),),
          _rec(sid, 0).get("asked_back_missing") == ["period"])
try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    sc_hoi_sau_line()
    sc_hoi_sau_rule()
    sc_hoi_sau_own_period()
    sc_dm()
    sc_scan()
    sc_dem_serial_day()
    sc_intraday()
    sc_period_control()
    sc_select_unit()
finally:
    restore()
print("%s — %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
