# -*- coding: utf-8 -*-
"""KHOAN-C4-E2E-HOI-LAI-MAY-SUA-V1 (M2): C4 ask-back end to end, via POST /analyze.

Turn 1 asks for a serial count on machine EOLE 1 with no time window, so the
product asks back for the window and stores a waiting item through the app
path (cho_bo_sung). Turn 2 sends only the window (08:00-09:30 today, no
machine) in vi/en/ko, with a hand-written LLM ticket whose frame carries the
window and tham_chieu_cau_truoc True or absent (2 variants x 3 languages).

Verdict per variant, from the returned answer plus the MES calls made:
 (a) merged: the scan MES call names EOLE 1 (process FAC01-77), the rows say
     3 serials, and the answer names EOLE 1 with 08:00-09:30; or
 (b) asks back for the machine: no scan MES call and the answer asks which
     machine.
 SAI: a count for another machine, or a count that does not name the machine
 plus the window. A variant passes only when it is DAT (a) or (b) and not SAI.

E371 overlap: none of test_32r*, test_one_brain_ask_back_reply (unit-level
apply_ticket only, C4 explicitly excluded), test_cho_bo_sung* (ghi/thu_ghep/
expiry) or fixture_duyet/CT-* covers this e2e case, so this suite is new.

0 real LLM / 0 real MES / 0 DB: the selector LLM is faked with a hand-written
ticket, the machine catalogue, process lookup and scan fetch are faked, and
groq_keys is stubbed in memory (the tree has no groq_keys.py). The window is
today in VN time, computed at run time, so it is always in the past by noon.

Run: cd Backend && python3 tests/test_c4_ask_back_e2e.py
"""
import io
import json
import os
import sys
import types
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-c4"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tokC4-DichVu", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://c4:x@127.0.0.1:1/khong_co"}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

# groq_keys stub in memory (probe_ton_hien_tai.py pattern): the cut tree has
# no app/ai/groq_keys.py, so install a stub before anything imports app.
import app.ai as _ai_pkg  # noqa: E402


async def _no_llm(*a, **k):
    raise RuntimeError("c4: stub groq_keys, no real LLM")


def _no_llm_sync(*a, **k):
    raise RuntimeError("c4: stub groq_keys, no real LLM")


_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.chat_async = _no_llm
_stub.chat_sync = _no_llm_sync
_stub.has_keys = lambda: True
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
_ai_pkg.groq_keys = _stub

import _fake_selector as fs  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
# E624: pin the VN clock to a fixed daytime hour so night runs (01:30-05:00 VN)
# see the same "sang gio" window as daytime runs.
_REAL_BAY_GIO_C4 = gio_vn.bay_gio
_REAL_HOM_NAY_C4 = gio_vn.hom_nay
_FIXED_NOW_C4 = _REAL_BAY_GIO_C4().replace(hour=10, minute=0, second=0, microsecond=0)
_FIXED_DAY_C4 = _FIXED_NOW_C4.date()
gio_vn.bay_gio = lambda now=None: _FIXED_NOW_C4 if now is None else _REAL_BAY_GIO_C4(now)
gio_vn.hom_nay = lambda now=None: _FIXED_DAY_C4 if now is None else _REAL_HOM_NAY_C4(now)
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import thuc_the  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
TODAY = gio_vn.hom_nay()
Q1 = "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1"
EOLE = [{"nguyen_van": "m\u00e1y EOLE 1", "loai": "may"}]
DM = [{"equipment_code": "TMS-EOLE-0001", "equipment_name": "EOLE 1",
       "equipment_class_name": "EOLE", "line_id": 1, "state": "RUNNING"},
      {"equipment_code": "TMS-EOLE-0002", "equipment_name": "EOLE 2",
       "equipment_class_name": "EOLE", "line_id": 1, "state": "RUNNING"}]
CONG_DOAN = {"TMS-EOLE-0001": {"process_id": 77, "so_may": 1},
             "TMS-EOLE-0002": {"process_id": 78, "so_may": 1}}
PROC = {"FAC01-77": "EOLE1", "FAC01-78": "EOLE2"}


def _row(utc, proc="EOLE1", serial=None, day=None):
    r = {"factoryCode": "FAC01", "process": proc, "serialQty": 1,
         "productionTime": utc, "actualDate": (day or TODAY).isoformat()}
    if serial is not None:
        r["serialNo"] = serial
    return r


# Window 08:00-09:30 VN = 01:00-02:30 UTC today: 3 serials inside, 1 at the
# end edge (excluded, [from, to)), 1 on the other machine, 1 another day.
ROWS = [_row("%sT01:05:00Z" % TODAY.isoformat(), serial="S1"),
        _row("%sT01:20:00Z" % TODAY.isoformat(), serial="S2"),
        _row("%sT02:29:59Z" % TODAY.isoformat(), serial="S3"),
        _row("%sT02:30:00Z" % TODAY.isoformat(), serial="S4"),
        _row("%sT01:10:00Z" % TODAY.isoformat(), proc="EOLE2", serial="S9"),
        _row("%sT01:10:00Z" % (TODAY - timedelta(days=1)).isoformat(),
             serial="S8", day=TODAY - timedelta(days=1))]

LOI = []
SO_CA = [0]
RESULTS = {}


def _kiem(ten, dk, got=None):
    SO_CA[0] += 1
    if dk:
        print("OK  ", ten)
    else:
        print("SAI ", ten, "->", repr(got)[:200])
        LOI.append(ten)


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
    luu = {}

    async def get_or_create_conversation(self, **kw):
        return 1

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
        # Faithful mirror of test_b108_rerun.Ctx (which mirrors
        # app.planner.context_manager.extract_and_save_context) with this
        # in-memory store standing in for Redis/DB.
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

MES_CALLS = []


async def fake_fetch(factory, path, params, token=None):
    MES_CALLS.append((factory, path, dict(params)))
    proc = PROC.get(params.get("processPks"))
    out = _Rows(r for r in ROWS
                if (proc is None or r["process"] == proc)
                and params["from"] <= r["actualDate"] <= params["to"])
    out.truncated = 0
    return out


async def fake_cong_doan(fac, ma):
    return CONG_DOAN.get(ma)


async def fake_nap(fac):
    return [dict(x, factory="FAC01") for x in DM]


async def fake_co_quyen(fac, args=None):
    return []


async def fake_kg_index(*a, **k):
    # KG warehouse is off: force the catalogue fallback in giai_may.
    raise RuntimeError("c4: KG index unavailable (fake)")


async def fake_request(method, url, **kw):
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "c4"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "fake comment"


def fake_route(messages, *a, **kw):
    return "FAKE ANSWER"


CURRENT = {"plan": None}


def _reply_for(question):
    return CURRENT["plan"]


FC = FakeCache()
RC = redis_cache.cache
REAL = {}


def install():
    svc = get_oee_service()
    REAL.update({"get": RC.get, "set": RC.set, "delete": RC.delete,
                 "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,
                 "parse": appmod.intent_parser.parse, "ctx": appmod.context_manager,
                 "record": history.record_exchange, "route": llm_router.route_llm,
                 "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
                 "fetch": svc._fetch_all, "cong_doan": dss._cong_doan,
                 "nap": thuc_the.nap_danh_muc_may, "quyen": thuc_the.nha_may_co_quyen,
                 "kg": dw_reader.kg_index})
    fs.install(_reply_for)
    groq_keys.has_keys = lambda: True
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    _ctx = Ctx()
    appmod.context_manager = _ctx
    cm_mod.context_manager = _ctx
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
    svc._fetch_all = fake_fetch
    dss._cong_doan = fake_cong_doan
    thuc_the.nap_danh_muc_may = fake_nap
    thuc_the.nha_may_co_quyen = fake_co_quyen
    dw_reader.kg_index = fake_kg_index


def restore():
    svc = get_oee_service()
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    cm_mod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    mes_gateway.request = REAL["request"]
    svc._fetch_all = REAL["fetch"]
    dss._cong_doan = REAL["cong_doan"]
    thuc_the.nap_danh_muc_may = REAL["nap"]
    thuc_the.nha_may_co_quyen = REAL["quyen"]
    dw_reader.kg_index = REAL["kg"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, plan, sid, locale="vi"):
    CURRENT["plan"] = plan
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-c4-gia",
                                                      "locale": locale, "session_id": sid,
                                                      "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _text(body):
    out = [str(body.get("chat_text") or "")]
    for b in body.get("blocks") or []:
        if isinstance(b, dict) and isinstance(b.get("content"), str):
            out.append(b["content"])
    return " ".join(out)


def _rows(body):
    return (body.get("planner_result") or {}).get("data") or []


def _reset(sid):
    Ctx.by_sid.pop(sid, None)
    Ctx.luu.pop(sid, None)
    FC.store.clear()
    MES_CALLS.clear()

def _plan_turn1():
    # Turn 1 ticket: dem_serial on EOLE 1, no time window at all.
    return fs.data("dem_serial", {}, doi_tuong=EOLE)


def _plan_turn2(refers, reply, start, end):
    # Turn 2 ticket, hand-written: the window 08:00-09:30 today, no machine.
    # Realistic tier-1 frame (trong_ngay, bat_dau/ket_thuc 'gio' with the hour
    # spans copied from the reply words, as in test_31a_hour_ahead.py).
    # refers=True adds tham_chieu_cau_truoc; refers=False leaves the key out.
    window = {"kieu": "trong_ngay", "nguyen_van": reply, "ngay": {"vi_tri": "nay"},
              "bat_dau": "gio", "gio_bat_dau_nguyen_van": start,
              "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": end}
    if refers:
        return fs.data("dem_serial", {}, period=window, tham_chieu_cau_truoc=True)
    return fs.data("dem_serial", {}, period=window)


# Turn 2 replies: only the window, in each language (locale, reply, hour spans
# copied into the ticket frame). Korean in \u escapes.
REPLIES = {
    "vi": ("vi", "T\u1eeb 8 gi\u1edd \u0111\u1ebfn 9 gi\u1edd 30 h\u00f4m nay",
           "8 gi\u1edd", "9 gi\u1edd 30"),
    "en": ("en", "from 8:00 to 9:30 today", "8:00", "9:30"),
    "ko": ("ko", "\uc624\ub298 8\uc2dc\ubd80\ud130 9\uc2dc 30\ubd84\uae4c\uc9c0",
           "8\uc2dc", "9\uc2dc 30\ubd84"),
}
MACHINE_WORDS = ("m\u00e1y", "machine", "\uae30\uacc4", "\uc124\ube44")


def _verdict(body):
    """(outcome, detail): outcome is 'merged', 'ask_machine', 'wrong_machine'
    or 'count_unnamed'; detail carries the evidence for the report."""
    text = _text(body)
    rows = _rows(body)
    scans = [c for c in MES_CALLS if c[1] == SCAN_PATH]
    pks = [str(c[2].get("processPks") or "") for c in scans]
    count = rows[0].get("so_serial") if rows and isinstance(rows[0], dict) else None
    names_machine = "EOLE 1" in text
    names_window = "08:00" in text and "09:30" in text
    if "FAC01-78" in pks or (rows and rows[0].get("may") not in (None, "TMS-EOLE-0001")):
        return "wrong_machine", "pks=%s rows=%s text=%s" % (pks, rows, text[:160])
    if "FAC01-77" in pks and count == 3 and names_machine and names_window:
        return "merged", "pks=%s count=3 text=%s" % (pks, text[:160])
    if count is not None:
        return "count_unnamed", "pks=%s count=%s text=%s" % (pks, count, text[:160])
    if not scans and any(w in text for w in MACHINE_WORDS):
        return "ask_machine", "text=%s" % text[:160]
    return "other", "pks=%s rows=%s text=%s" % (pks, rows, text[:160])


def _run_variant(name, refers, lang):
    locale, reply, start, end = REPLIES[lang]
    sid = "c4-%s-%s" % (name, lang)
    _reset(sid)
    code1, b1 = ask(Q1, _plan_turn1(), sid, locale="vi")
    waiting = (Ctx.by_sid.get(sid) or {}).get("cho_bo_sung")
    _kiem("%s turn1 asks back, waiting item set via app" % name,
          code1 == 200 and isinstance(waiting, dict)
          and waiting.get("tool") == "dem_serial" and waiting.get("thieu") == "khung_gio"
          and waiting.get("cau_goc") == Q1,
          (code1, waiting, _text(b1)[:160]))
    _kiem("%s turn1 makes no scan MES call" % name,
          not [c for c in MES_CALLS if c[1] == SCAN_PATH], MES_CALLS)
    MES_CALLS.clear()
    code2, b2 = ask(reply, _plan_turn2(refers, reply, start, end), sid, locale=locale)
    outcome, detail = _verdict(b2)
    RESULTS[name] = outcome
    dat = outcome in ("merged", "ask_machine")
    sai = outcome in ("wrong_machine", "count_unnamed")
    _kiem("%s turn2 DAT (%s), not SAI" % (name, outcome), code2 == 200 and dat and not sai,
          (code2, outcome, detail))
    print("  [%s] %s" % (name, detail))


def main():
    try:
        install()
        for refers in (True, False):
            for lang in ("vi", "en", "ko"):
                _run_variant("ref-%s-%s" % ("yes" if refers else "no", lang), refers, lang)
        # One selector call per turn: 6 variants x 2 turns.
        _kiem("one selector call per turn (12)", len(fs.CALLS) == 12, len(fs.CALLS))
    finally:
        restore()
    print("RESULTS:", json.dumps(RESULTS, ensure_ascii=False, sort_keys=True))
    print("%s — %d loi / %d ca" % ("DAT" if not LOI else "HONG", len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
