# -*- coding: utf-8 -*-
"""KHOAN-CT1511-DJVN-V2: nha may tuong minh cua luot danh_muc la ngu canh nha may cua phien trong ngay.

Goc (chat that bct-CT1511, phien TMS): luot 1 "cho minh xin ten danh muc may dang co cua DJVN di" tra danh muc DJVN dung; luot 2 "danh sach may moc ay" lai tra danh muc may TMS (TMS-BAS-05-0001, TMS-045-0001...) vi luot danh_muc khong ghi factory vao ngu canh phien (turn_record.save khong tong hop planner cho question_type catalogue, extract_and_save_context bo factory khi khong phai luot du lieu - GS E117).

Sua (V2): app.py nhanh danh_muc ghi factory_code = _fc_dm (routing key da kiem) khi context_manager.frame_names_factory(khung) dung (co span nha_may_nguyen_van + dung 1 ma) qua update_context; chi factory, khong cham data_topic / scope / last_entity.

E2E /analyze, MES gia, LLM stub theo khung that (tickets viet tay theo de bai, khong chep cau cua bo test khac). KG gia: moi nha may 1 line (DJVN-L1 / TMS-L1). Phien TMS, locale vi/en/ko.
Ca giu: luot 2 neu ro TMS -> TMS; sang ngay VN moi -> nha may phien (Q5); luot du lieu sau luot danh muc DJVN, khong neu nha may -> DJVN; data_topic doi tuong/ky khong doi sau luot danh muc (E117).
Dot bien (khoi phuc sach): bo ghi factory luot danh muc -> ca DJVN do; cho danh muc ghi de data_topic -> ca E117 do; bo dieu kien cung ngay -> ca ngay moi do.

Chay: python tests/test_catalogue_factory_followup.py (tu Backend). Dong cuoi: "test_catalogue_factory_followup: DAT \u2014 0 loi / N ca".
"""
import asyncio
import io
import json
import os
import sys
from datetime import timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-ct1511", "RATE_LIMIT": "100000",
 "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
 "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
 "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
 "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
 "EXTERNAL_API_TOKEN": "tok-ct1511", "DATABASE_ENABLED": "false",
 "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
import types as _t
_stub = _t.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope(*a, **k):
    raise RuntimeError("ct1511: Groq must not be called except selector")
_stub.chat_async = _nope
_stub.chat_sync = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ct1511 groq sync"))
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
import _fake_selector as fs  # noqa: E402
FAILS = []
TOTAL = [0]
def check(name, ok, detail=""):
    TOTAL[0] += 1
    if not ok:
        FAILS.append(name)
        print("SAI %s %s" % (name, detail))
    else:
        print("OK  %s" % name)
class FakeCache:
    def __init__(self):
        self.store = {}
    async def get(self, key):
        return self.store.get(key)
    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
    async def delete(self, key):
        self.store.pop(key, None)
EXCH = {}
async def fake_record_exchange(**kw):
    EXCH.setdefault(kw.get("session_id"), []).append({"q": kw.get("user_input"), "turn_record": kw.get("turn_record")})
    return None
class Ctx:
    """Ngu canh phien trong bo nho, giong san pham o cho can thiet: get_context ap dung _drop_if_stale THAT (quy tac cung ngay VN cua Q5); update_context gop + dong dau thoi gian; extract_and_save_context la ban sao thu gon cua san pham (chi luot du lieu moi viet factory/topic/scope, luot danh muc khong viet gi) dung ham THAT next_data_topic / next_scope_frame. Rieng luot danh muc, san pham chi ghi factory qua update_context o app.py (cho sua cua vong nay)."""
    by_sid = {}
    async def get_or_create_conversation(self, session_id, user_id=None, factory_code=None, locale="vi"):
        return None
    async def get_context(self, session_id):
        return cm_mod._drop_if_stale(dict(self.by_sid.get(session_id) or {}))
    async def update_context(self, session_id, updates):
        d = dict(self.by_sid.get(session_id) or {})
        d.update(updates or {})
        d["updated_at"] = gio_vn.bay_gio().astimezone(timezone.utc).replace(tzinfo=None).isoformat()
        self.by_sid[session_id] = d
        return True
    async def extract_and_save_context(self, session_id, semantic_plan, execution_plan):
        execution_plan = execution_plan or {}
        semantic_plan = semantic_plan or {}
        if execution_plan.get("entity") == "catalogue":
            return None
        filters = execution_plan.get("filters") or {}
        try:
            _khung = ts.khung_luot()
        except Exception:
            _khung = None
        _sem_frame = semantic_plan.get("khung") if isinstance(semantic_plan, dict) else None
        _helper = getattr(cm_mod, "frame_names_factory", None)
        _has_span = bool(_helper and (_helper(_sem_frame) or _helper(_khung)))
        if not _has_span:
            _scope = execution_plan.get("_pham_vi_nha_may")
            _fc0 = filters.get("factoryCode")
            _has_span = bool(isinstance(_scope, (list, tuple)) and len(_scope) > 1
                             and isinstance(_fc0, str) and _fc0.strip()
                             and str(_scope[0]).strip().upper() == _fc0.strip().upper())
        updates = {}
        if _has_span and filters.get("factoryCode"):
            updates["factory_code"] = filters["factoryCode"]
        _fcs = execution_plan.get("_pham_vi_nha_may")
        updates["factory_codes"] = [str(x) for x in _fcs] if isinstance(_fcs, (list, tuple)) and len(_fcs) > 1 else []
        sem_tr = ((semantic_plan.get("params") or {}).get("time_range") or {})
        _tf = execution_plan.get("from") or filters.get("from") or (sem_tr.get("from") if isinstance(sem_tr, dict) else None)
        _tt = execution_plan.get("to") or filters.get("to") or (sem_tr.get("to") if isinstance(sem_tr, dict) else None)
        if _tf:
            updates["last_time_from"] = str(_tf)
        if _tt:
            updates["last_time_to"] = str(_tt)
        if execution_plan.get("entity"):
            updates["last_entity"] = execution_plan["entity"]
        if execution_plan.get("metrics"):
            updates["last_metrics"] = execution_plan["metrics"]
        if execution_plan.get("group_by"):
            gb = execution_plan["group_by"]
            updates["last_group_by"] = gb if isinstance(gb, list) else [gb]
        _cur = self.by_sid.get(session_id) or {}
        updates["last_scope_frame"] = cm_mod.next_scope_frame(_cur.get("last_scope_frame"), _khung, "data")
        _lc = filters.get("lineCodes") or ([filters["lineCode"]] if filters.get("lineCode") else [])
        updates["line_codes"] = list(_lc) if isinstance(_lc, (list, tuple)) else [_lc]
        if filters.get("modelCodes"):
            updates["model_codes"] = filters["modelCodes"]
        if filters.get("processTypes"):
            updates["process_types"] = filters["processTypes"]
        updates["data_topic"] = cm_mod.next_data_topic(_cur.get("data_topic"), {
            "loai": "data", "last_entity": updates.get("last_entity"), "factory_code": updates.get("factory_code"),
            "factory_codes": updates.get("factory_codes"), "last_time_from": updates.get("last_time_from"),
            "last_time_to": updates.get("last_time_to"), "last_group_by": updates.get("last_group_by"),
            "line_codes": updates.get("line_codes"), "model_codes": updates.get("model_codes"),
            "process_types": updates.get("process_types"), "last_metrics": updates.get("last_metrics"),
            "pham_vi": (updates.get("last_scope_frame") or {}).get("pham_vi"),
            "doi_tuong": (_khung or {}).get("doi_tuong") if isinstance(_khung, dict) else None})
        if updates:
            await self.update_context(session_id, updates)
        return None

    async def save_message(self, *a, **kw):
        return None
    async def recent_messages(self, session_id, user_id=None, limit=12, exclude_request_id=None, with_number_check=False):
        return []
    async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
        return []
    async def merge_context_with_request(self, session_id, request):
        return request

async def fake_kg(factory, node_types=None, alias_path=None):
    fc = str(factory or "").strip().upper()
    djvn = fc in ("DJVN", "DJVN1")
    code = "DJVN-L1" if djvn else "TMS-L1"
    name = "Line DJVN 1" if djvn else "Line TMS 1"
    return {"factory": fc, "version": 1, "nodes": [{"node_id": 1, "node_type": "line", "code": code, "name": name, "state": "ACTIVE"}], "edges": []}
TODAY = gio_vn.hom_nay().isoformat()
MES_URLS = []
def _prod_rows():
    return [{"planDate": TODAY, "line": {"code": "BA01", "name": "BA01"}, "planQty": 100, "actualQty": 90, "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}]
def _segments(day):
    import datetime as _dt
    out = []
    for i, (h0, h1, name) in enumerate(((6, 14, "Ca 1"), (14, 22, "Ca 2"), (22, 30, "Ca 3"))):
        d1 = day if h1 <= 24 else (_dt.date.fromisoformat(day) + _dt.timedelta(days=1)).isoformat()
        out.append({"workDate": day, "state": "ACTIVE", "process": {"line": {"code": "BA01"}, "finalYn": "Y"}, "shift": {"name": name, "code": "S%d" % (i + 1)}, "startDateTime": "%sT%02d:00:00+07:00" % (day, h0), "endDateTime": "%sT%02d:00:00+07:00" % (d1, h1 % 24)})
    return out
async def fake_request(method, url, **kw):
    MES_URLS.append(str(url))
    if "work-calendar/search" in str(url):
        return mes_gateway.CachedResponse(200, json.dumps({"data": _segments(TODAY)}))
    if "production" in str(url):
        return mes_gateway.CachedResponse(200, json.dumps({"data": _prod_rows(), "totalElements": 1}))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))
async def fake_intent(query):
    return {"intent": "statistic", "source": "ct1511"}
async def fake_analysis(**kw):
    return "fake comment"
def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"
FC = FakeCache()
RC = redis_cache.cache
CTX = Ctx()
def install():
    groq_keys.has_keys = lambda: True
    fs.install(reply_for)
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = CTX
    cm_mod.context_manager = CTX
    history.record_exchange = fake_record_exchange
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    dw_reader.kg_index = fake_kg
    mes_gateway.request = fake_request
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
client = TestClient(appmod.app, raise_server_exceptions=False)
def ask(text, sid, factory="TMS", locale="vi"):
    fs.CALLS.clear()
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    ctx = {"locale": locale, "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-gia", **ctx}}, headers={"Authorization": "Bearer khoa-thu-ct1511"})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}
def ctx_of(sid):
    return asyncio.new_event_loop().run_until_complete(CTX.get_context(sid))
def _reset(sid):
    EXCH.pop(sid, None)
    Ctx.by_sid.pop(sid, None)
    FC.store.clear()
    MES_URLS.clear()
def _fc(body):
    return ((body.get("decision") or {}).get("filters") or {}).get("factoryCode")
def _txt(body):
    return str(body.get("chat_text") or "")
def _rows(body):
    return (body.get("planner_result") or {}).get("data") or []

# doi_tuong ghi cum doi tuong moi luot neu (nhu khung that): hai luot goi doi tuong bang cum khac nhau ("danh muc" / "danh sach"), nen he rerun khong coi luot 2 la chay lai cau truoc (plan_changes_parameter so toan bo khung, tru tham_chieu). Cum phai la danh tu chi danh sach, khong chua dau hieu loai may/tram: cum "may moc" lam dich vu danh muc coi la ten may da go nhung KG gia khong co -> hoi lai (DmClarify), trong khi KG that co may that nen khong hoi; de doi_tuong=[] o ca hai luot cung sai: no lam luot 2 bi gan nhan rerun.
def _dm(args, span, codes, follow=False, doi=None):
    return fs.data("danh_muc", args, period={"kieu": "khong_co", "nguyen_van": ""}, nha_may_nguyen_van=span, nha_may=codes, tham_chieu_cau_truoc=follow, doi_tuong=doi or [])
TICKETS = {
    "cho mình xin tên danh mục máy đang có của DJVN đi": _dm({"factory": "DJVN"}, "DJVN", ["DJVN1"], doi=[{"nguyen_van": "danh mục", "loai": "may"}]),
    "liệt kê danh mục máy của DJVN đi": _dm({"factory": "DJVN"}, "DJVN", ["ZZZ9"], doi=[{"nguyen_van": "danh mục", "loai": "may"}]),
    "danh sách máy móc ấy": _dm({}, None, [], follow=True, doi=[{"nguyen_van": "danh sách", "loai": "may"}]),
    "danh sách máy móc của TMS": _dm({"factory": "TMS"}, "TMS", ["FAC01"], doi=[{"nguyen_van": "danh sách", "loai": "may"}]),
    "sản lượng hôm nay": fs.data("san_luong", {}, period=fs.calendar("hôm nay", "ngay", "nay")),
    "list the machines we have now at DJVN": _dm({"factory": "DJVN"}, "DJVN", ["DJVN1"], doi=[{"nguyen_van": "machines", "loai": "may"}]),
    "that list of machines": _dm({}, None, [], follow=True, doi=[{"nguyen_van": "list of machines", "loai": "may"}]),
    "DJVN에 있는 설비 목록 알려줘": _dm({"factory": "DJVN"}, "DJVN", ["DJVN1"], doi=[{"nguyen_van": "설비", "loai": "may"}]),
    "그 기계 목록": _dm({}, None, [], follow=True, doi=[{"nguyen_van": "기계", "loai": "may"}]),
}
def reply_for(q):
    return TICKETS.get(q)
# --- Helper unit: frame_names_factory (bool) ----------------------------------
# getattr: tren goc (chua co helper) cac ca nay do thay vi vo ca file.
_hm = getattr(cm_mod, "frame_names_factory", lambda frame: "THIEU_HELPER")
check("H span + 1 ma -> True", _hm({"nha_may_nguyen_van": "DJVN", "nha_may": ["DJVN1"]}) is True)
check("H khong span + co ma -> False", _hm({"nha_may": ["DJVN1"]}) is False)
check("H span + 2 ma -> False", _hm({"nha_may_nguyen_van": "DJVN TMS", "nha_may": ["DJVN1", "FAC01"]}) is False)
check("H span + khong ma -> False", _hm({"nha_may_nguyen_van": "DJVN", "nha_may": []}) is False)
check("H khung None -> False", _hm(None) is False)
check("H span dang list -> True", _hm({"nha_may_nguyen_van": ["DJVN"], "nha_may": ["DJVN1", "DJVN1"]}) is True)
check("H span rong -> False", _hm({"nha_may_nguyen_van": "  ", "nha_may": ["DJVN1"]}) is False)
check("H span + ma la -> True", _hm({"nha_may_nguyen_van": "DJVN", "nha_may": ["ZZZ9"]}) is True)

# --- Luot du lieu: extract_and_save_context (ban sao harness) ------------------
# factory luu goc = patch o 3 dang: co span / khong span / nhieu nha may.
# Goi truc tiep Ctx gia; ts.khung_luot duoc gan tam de khoa duong khung luot.
def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)
_orig_khung_luot = ts.khung_luot
def _extract_case(sid, sem, exe, turn_frame):
    _reset(sid)
    ts.khung_luot = lambda: turn_frame
    try:
        _run(CTX.extract_and_save_context(sid, sem, exe))
    finally:
        ts.khung_luot = _orig_khung_luot
    return ctx_of(sid)
_exe_data = {"entity": "production", "filters": {"factoryCode": "DJVN"}}
_ctx = _extract_case("ct1511-x1", {"khung": {"nha_may_nguyen_van": "DJVN", "nha_may": ["DJVN1"]}}, dict(_exe_data), None)
check("X1 du lieu co span -> luu DJVN", _ctx.get("factory_code") == "DJVN", str(_ctx))
_ctx = _extract_case("ct1511-x2", {"khung": {}}, dict(_exe_data), None)
check("X2 du lieu khong span -> khong luu", "factory_code" not in _ctx, str(_ctx))
_ctx = _extract_case("ct1511-x3", {"khung": {"nha_may_nguyen_van": "DJVN TMS", "nha_may": ["DJVN1", "FAC01"]}}, {"entity": "production", "filters": {"factoryCode": "DJVN"}, "_pham_vi_nha_may": ["DJVN", "TMS"]}, None)
check("X3 du lieu nhieu nha may, fc0 la ma dau -> luu DJVN", _ctx.get("factory_code") == "DJVN", str(_ctx))
_ctx = _extract_case("ct1511-x4", {"khung": {"nha_may_nguyen_van": "DJVN TMS", "nha_may": ["DJVN1", "FAC01"]}}, {"entity": "production", "filters": {"factoryCode": "DJVN"}, "_pham_vi_nha_may": ["TMS", "DJVN"]}, None)
check("X4 du lieu nhieu nha may, fc0 khong phai ma dau -> khong luu", "factory_code" not in _ctx, str(_ctx))
_ctx = _extract_case("ct1511-x5", {}, dict(_exe_data), {"nha_may_nguyen_van": "DJVN", "nha_may": ["DJVN1"]})
check("X5 du lieu khung luot co span -> luu DJVN", _ctx.get("factory_code") == "DJVN", str(_ctx))

install()
def _locale_pair(sid, q1, q2, locale, tag):
    _reset(sid)
    c1, b1 = ask(q1, sid, locale=locale)
    check(tag + " L1 di DJVN (%s %s)" % (c1, _fc(b1)), c1 == 200 and _fc(b1) in ("DJVN", "DJVN1"), str(b1)[:300])
    check(tag + " L1 tra loi khong chua TMS-", "TMS-" not in _txt(b1), _txt(b1)[:200])
    check(tag + " ctx sau L1 factory_code DJVN", ctx_of(sid).get("factory_code") == "DJVN", str(ctx_of(sid)))
    c2, b2 = ask(q2, sid, locale=locale)
    check(tag + " L2 di DJVN (%s %s)" % (c2, _fc(b2)), c2 == 200 and _fc(b2) in ("DJVN", "DJVN1"), str(b2)[:300])
    check(tag + " L2 tra loi khong chua TMS- / khong chay lai cau truoc", "TMS-" not in _txt(b2) and "Chạy lại câu trước" not in _txt(b2), _txt(b2)[:300])
    check(tag + " L2 rows deu DJVN", bool(_rows(b2)) and all(str(r.get("code") or "").startswith("DJVN") for r in _rows(b2)), str(_rows(b2)))
_locale_pair("ct1511-vi", "cho mình xin tên danh mục máy đang có của DJVN đi", "danh sách máy móc ấy", "vi", "VI")
_locale_pair("ct1511-en", "list the machines we have now at DJVN", "that list of machines", "en", "EN")
_locale_pair("ct1511-ko", "DJVN에 있는 설비 목록 알려줘", "그 기계 목록", "ko", "KO")
# --- G1: luot 2 neu ro TMS -> TMS (giu) ---------------------------------------
_sid = "ct1511-g1"
_reset(_sid)
ask("cho mình xin tên danh mục máy đang có của DJVN đi", _sid)
c, b = ask("danh sách máy móc của TMS", _sid)
check("G1 luot 2 neu ro TMS -> TMS (%s %s)" % (c, _fc(b)), c == 200 and _fc(b) in ("TMS", "FAC01"), str(b)[:300])
check("G1 tra loi chua TMS-", "TMS-" in _txt(b), _txt(b)[:200])
check("G1 ctx sau luot TMS la TMS", ctx_of(_sid).get("factory_code") == "TMS", str(ctx_of(_sid)))
# --- G2: sang ngay VN moi -> nha may phien (Q5) --------------------------------
_sid = "ct1511-g2"
_reset(_sid)
ask("cho mình xin tên danh mục máy đang có của DJVN đi", _sid)
_stored = dict(Ctx.by_sid.get(_sid) or {})
_stored["updated_at"] = (gio_vn.bay_gio() - timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None).isoformat()
Ctx.by_sid[_sid] = _stored
check("G2 ctx ngay moi da roi factory", ctx_of(_sid).get("factory_code") is None, str(ctx_of(_sid)))
c, b = ask("danh sách máy móc ấy", _sid)
check("G2 ngay moi luot 2 ve TMS (%s %s)" % (c, _fc(b)), c == 200 and _fc(b) in ("TMS", "FAC01"), str(b)[:300])
check("G2 ngay moi tra loi chua TMS-", "TMS-" in _txt(b), _txt(b)[:200])

# --- G3: luot du lieu sau luot danh muc DJVN, khong neu nha may -> DJVN ------
_sid = "ct1511-g3"
_reset(_sid)
ask("cho mình xin tên danh mục máy đang có của DJVN đi", _sid)
MES_URLS.clear()
c, b = ask("sản lượng hôm nay", _sid)
check("G3 luot du lieu ke thua DJVN (%s %s)" % (c, _fc(b)), c == 200 and _fc(b) in ("DJVN", "DJVN1"), str(b)[:400])
check("G3 MES goi ve DJVN (19084)", any("19084" in u for u in MES_URLS), str(MES_URLS))
# --- G4: data_topic khong doi sau luot danh muc (E117) ------------------------
_sid = "ct1511-g4"
_reset(_sid)
c0, b0 = ask("sản lượng hôm nay", _sid)
check("G4 luot du lieu chay (%s)" % c0, c0 == 200 and (b0.get("decision") or {}).get("entity") == "production", str(b0)[:300])
_topic_truoc = dict((ctx_of(_sid).get("data_topic") or {}))
check("G4 co data_topic sau luot du lieu", bool(_topic_truoc) and _topic_truoc.get("last_entity") == "production", str(_topic_truoc))
c, b = ask("cho mình xin tên danh mục máy đang có của DJVN đi", _sid)
check("G4 danh muc DJVN chay (%s %s)" % (c, _fc(b)), c == 200 and _fc(b) in ("DJVN", "DJVN1"), str(b)[:300])
check("G4 data_topic khong doi sau danh muc", (ctx_of(_sid).get("data_topic") or {}) == _topic_truoc, str(ctx_of(_sid).get("data_topic")))
check("G4 last_entity van production", ctx_of(_sid).get("last_entity") == "production", str(ctx_of(_sid)))
check("G4 factory_code phien la DJVN", ctx_of(_sid).get("factory_code") == "DJVN", str(ctx_of(_sid)))

# --- G5: ma API la (khong co trong registry) o khung danh muc ------------------
# Selector tra khung neu span DJVN nhung ma ZZZ9 (khong map duoc): khung da kiem
# (kiem_khung) giai ma lai tu span nen nhanh danh muc chi thay DJVN1; ca nay
# chung minh ma la trong JSON tho khong lot vao ngu canh. Quy tac "khong ghi ma
# tho" o nhanh danh muc do helper chi tra bool + nhanh ghi _fc_dm da kiem; ca
# helper "H span + ma la -> True" o tren ghim phan do.
_sid = "ct1511-g5"
_reset(_sid)
c, b = ask("liệt kê danh mục máy của DJVN đi", _sid)
check("G5 ma la: L1 di DJVN (%s %s)" % (c, _fc(b)), c == 200 and _fc(b) in ("DJVN", "DJVN1"), str(b)[:300])
check("G5 ma la: ctx sau L1 la DJVN, khong phai ZZZ9", ctx_of(_sid).get("factory_code") == "DJVN", str(ctx_of(_sid)))
c, b = ask("danh sách máy móc ấy", _sid)
check("G5 ma la: L2 di DJVN (%s %s)" % (c, _fc(b)), c == 200 and _fc(b) in ("DJVN", "DJVN1"), str(b)[:300])

# --- Dot bien (khoi phuc sach sau moi dot bien) --------------------------------
_orig_helper = getattr(cm_mod, "frame_names_factory", None)
cm_mod.frame_names_factory = lambda frame: False
_sid = "ct1511-m1"
_reset(_sid)
ask("cho mình xin tên danh mục máy đang có của DJVN đi", _sid)
c, b = ask("danh sách máy móc ấy", _sid)
check("MUT bo ghi factory danh muc -> luot 2 ve TMS (do)", c == 200 and _fc(b) in ("TMS", "FAC01"), str(b)[:300])
if _orig_helper is None:
    if hasattr(cm_mod, "frame_names_factory"):
        delattr(cm_mod, "frame_names_factory")
else:
    cm_mod.frame_names_factory = _orig_helper
_orig_topic = cm_mod.next_data_topic
_prev = {"doi_tuong": [], "last_entity": "production"}
cm_mod.next_data_topic = lambda prev, turn: {**(prev or {}), "doi_tuong": turn.get("doi_tuong")}
_got = cm_mod.next_data_topic(_prev, {"loai": "danh_muc", "doi_tuong": [{"nguyen_van": "may"}]})
check("MUT cho danh muc ghi de data_topic -> ca E117 do", _got.get("doi_tuong") != _prev.get("doi_tuong"), str(_got))
cm_mod.next_data_topic = _orig_topic
check("MUT khoi phuc: next_data_topic that giu topic", cm_mod.next_data_topic(_prev, {"loai": "danh_muc", "doi_tuong": [{"nguyen_van": "may"}]}) == _prev, str(cm_mod.next_data_topic(_prev, {"loai": "danh_muc"})))
_orig_drop = cm_mod._drop_if_stale
cm_mod._drop_if_stale = lambda ctx: ctx
_sid = "ct1511-m3"
_reset(_sid)
ask("cho mình xin tên danh mục máy đang có của DJVN đi", _sid)
_stored = dict(Ctx.by_sid.get(_sid) or {})
_stored["updated_at"] = (gio_vn.bay_gio() - timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None).isoformat()
Ctx.by_sid[_sid] = _stored
c, b = ask("danh sách máy móc ấy", _sid)
check("MUT bo dieu kien cung ngay -> ngay moi van giu DJVN (do)", c == 200 and _fc(b) in ("DJVN", "DJVN1"), str(b)[:300])
cm_mod._drop_if_stale = _orig_drop
cm_mod.frame_names_factory = lambda frame: True
_sid = "ct1511-m4"
_reset(_sid)
c, b = ask("danh sách máy móc ấy", _sid)
check("MUT helper span luon True -> luot khong span ghi factory phien (do)", ctx_of(_sid).get("factory_code") == "TMS", str(ctx_of(_sid)))
cm_mod.frame_names_factory = _orig_helper
print("test_catalogue_factory_followup: %s \u2014 %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), TOTAL[0]))
if FAILS:
    print("SAI:", FAILS)
sys.exit(1 if FAILS else 0)
