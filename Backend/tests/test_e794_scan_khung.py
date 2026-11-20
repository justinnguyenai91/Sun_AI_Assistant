# -*- coding: utf-8 -*-
"""E794: the /analyze scan_count branch must pass the ticket frame (khung).

Bug (E791 khoanh, GS E794): the scan_count branch in app.py called
scan_count_service.chay with {filters, args, text, locale} only, while the
dem_serial branch also passes khung. The service reads the node from
args node_code/equipment or from khung.doi_tuong (_frame_node), so a
scan_count ticket whose station phrase lives only in khung.doi_tuong
failed with ScanClarify node_not_found and the user got the M9
'not in catalog' sentence for a station that exists.

Harness mirrors test_e622_scan_count_no_grouping.py (stub selector,
/analyze through TestClient, 0 LLM / 0 MES / 0 DB) but the scan_count
service is the REAL one, wrapped by a recording spy; the KG index and
the warehouse readers are hand-written fakes mirroring
test_e312_scan_from_ticket.py (line CA01, station Final WS1 with machine
TMS-012-0001, 50 serials source (i), 20 serials source (ii)).

GS E794: checks are on numbers / fields only (frame doi_tuong reaching
the service, the chosen node, counts (i) and (ii), the gap, the
ScanClarify reason and the M9 sentence KEY kg_not_in_catalog) — never on
the verbatim answer text (a parallel lane owns rendering).

Cases:
  a) frame-only station ticket, vi / en / ko: numbers answer, no
     machine ask-back;
  b) station name absent from the fake index: ScanClarify node_not_found
     and the answer is the kg_not_in_catalog sentence for the locale;
  c) control: args node_code ticket without khung still works as before.

Run: python tests/test_e794_scan_khung.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import json  # noqa: E402

USER_TOK = "tok-e794-Nguoi-Hoi"
API_KEY = "khoa-thu-e794"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084",
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
       "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
       "MES_FACTORY_BASE_URLS": json.dumps(BASES),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e794", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e794:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
           "TRA_KHO_CHAT", "MES_FACTORY_API_CODES"):
    os.environ.pop(_k, None)

import importlib as _il  # noqa: E402
import types as _types  # noqa: E402

try:
    _il.import_module("app.ai.groq_keys")
except ImportError:
    _stub = _types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: True

    async def _stub_chat_async(payload, timeout=None):
        raise RuntimeError("e794: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e794: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    _stub.soonest_wait = lambda: 0.0
    _stub.status = lambda: {}
    _stub.keys_overview = lambda: []
    sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, eq_raw_api, mes_catalog, mes_gateway  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.adapters import scan_count_service as scs  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as ktl, llm_router, synthesis  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))


# --- hand-written KG index + readers (mirror test_e312_scan_from_ticket) ---
INDEX = {
    "factory": "FAC01",
    "version": 1,
    "nodes": [
        {"node_type": "line", "node_id": 1, "code": "CA01", "name": "CA01"},
        {"node_type": "work_station", "node_id": 3, "code": "WS1", "name": "Final"},
        {"node_type": "equipment", "node_id": 10, "code": "TMS-012-0001", "name": "M1"},
    ],
    "edges": [
        {"rel": "chua", "src_type": "line", "src_id": 1, "dst_type": "work_station", "dst_id": 3},
        {"rel": "chua", "src_type": "work_station", "src_id": 3, "dst_type": "equipment", "dst_id": 10},
    ],
}

CALLS = {"stations": None, "equipment": None}


async def fake_index(factory):
    return INDEX


def counted(serials, cutoff):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": cutoff, "snapshot": "x"}


async def fake_scan_all(factory, codes, a, b):
    CALLS["stations"] = list(codes)
    return counted(50, b)


async def fake_raw(factory, ids, a, b):
    CALLS["equipment"] = list(ids)
    return counted(20, b)


async def fake_eq_api(factory, ids, a, b):
    return {"serials": 20, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0}


from datetime import datetime  # noqa: E402

_FIXED_NOW = datetime(2026, 10, 31, 10, 0, tzinfo=gio_vn.VN)
_ORIG_BAY_GIO = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)
SNAP = gio_vn.hom_nay().replace(day=1)


class State:
    sel = None
    scan_calls = []
    scan_out = None
    scan_err = None
    mes_calls = []
    saved = {}


async def fake_select(user_input, ctx, locale="vi"):
    return copy.deepcopy(State.sel)


REAL_CHAY = scs.chay


async def spy_chay(plan):
    """Record the plan the app branch built, then run the REAL service."""
    State.scan_calls.append(copy.deepcopy(plan))
    try:
        out = await REAL_CHAY(plan)
    except scs.ScanClarify as e:
        State.scan_err = e
        raise
    State.scan_out = out
    return out


async def fake_sinh(cau, factory, **kw):
    return {"ok": True, "sql": "SELECT ...", "cot": [], "dong": [], "so_dong": 0,
            "bang": [], "co_the_bi_cat": False, "giai_thich": "", "so_lan_goi_llm": 0,
            "lan_sua": 0, "tu_cache": False}


async def fake_snap(code):
    return SNAP


class FakeShiftCalendar:
    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        return None


class Svc:
    async def _token_ok(self, f, t, m):
        return True


async def fake_exec(plan):
    return []


async def fake_request(method, url, **kw):
    State.mes_calls.append(url)
    raise RuntimeError("e794: real MES must not be called")


async def fake_chat_async(payload, timeout=None):
    raise RuntimeError("e794: real Groq must not be called")


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(State.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_turns(self, *a, **kw):
        return []


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


REAL = {"request": mes_gateway.request, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "select": ts.select,
        "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager,
        "record": history.record_exchange, "route": llm_router.route_llm,
        "sinh": tra_kho_llm.sinh_va_chay, "snap": dw_reader.snapshot_date,
        "enabled": dw_reader.enabled, "svc": ss.get_supply_service,
        "exec": appmod.planner.data_adapter.execute, "oee_get": oee_service.get_oee_service,
        "chay": scs.chay, "kg_index": dw_reader.kg_index,
        "scan_all": dw_reader.scan_all_serials, "raw": dw_reader.raw_serials,
        "eq_api": eq_raw_api.fetch_raw_serials,
        "lookup": mes_catalog.MesCatalogAdapter.lookup_code}


# Fake live MES catalogue (V2 rule 3): _MES_MODE["found"] maps
# (node_type, code) to a name; error_types raise like a failed catalogue
# call; anything else answers 'not found'. install() patches
# MesCatalogAdapter.lookup_code with it, restore() puts the real one back.
# The fake never touches mes_gateway.request, so the 'no-real-mes' check
# still holds.
_MES_MODE = {"found": {}, "error_types": set()}


async def _fake_lookup(self, factory, code):
    if self.node_type in _MES_MODE["error_types"]:
        raise RuntimeError("catalogue: fake connection failure")
    hit = _MES_MODE["found"].get((self.node_type, str(code)))
    return {"code": str(code), "name": hit} if hit is not None else None


def _set_mes(found=None, error_types=()):
    _MES_MODE["found"] = dict(found or {})
    _MES_MODE["error_types"] = set(error_types)


def install():
    mes_catalog.MesCatalogAdapter.lookup_code = _fake_lookup
    mes_gateway.request = fake_request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    ts.ENABLED = True
    ts.select = fake_select
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    tra_kho_llm.sinh_va_chay = fake_sinh
    dw_reader.snapshot_date = fake_snap
    dw_reader.enabled = lambda: True
    ss.get_supply_service = lambda: Svc()
    appmod.planner.data_adapter.execute = fake_exec
    oee_service.get_oee_service = lambda: FakeShiftCalendar()
    scs.chay = spy_chay
    dw_reader.kg_index = fake_index
    dw_reader.scan_all_serials = fake_scan_all
    dw_reader.raw_serials = fake_raw
    eq_raw_api.fetch_raw_serials = fake_eq_api


def restore():
    mes_catalog.MesCatalogAdapter.lookup_code = REAL["lookup"]
    mes_gateway.request = REAL["request"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    ts.select = REAL["select"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    tra_kho_llm.sinh_va_chay = REAL["sinh"]
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader.enabled = REAL["enabled"]
    ss.get_supply_service = REAL["svc"]
    appmod.planner.data_adapter.execute = REAL["exec"]
    oee_service.get_oee_service = REAL["oee_get"]
    scs.chay = REAL["chay"]
    dw_reader.kg_index = REAL["kg_index"]
    dw_reader.scan_all_serials = REAL["scan_all"]
    dw_reader.raw_serials = REAL["raw"]
    eq_raw_api.fetch_raw_serials = REAL["eq_api"]
    gio_vn.bay_gio = _ORIG_BAY_GIO


def ask(name, plan, locale, question):
    State.sel = plan
    State.scan_calls = []
    State.scan_out = None
    State.scan_err = None
    State.mes_calls = []
    State.saved = {}
    CALLS["stations"] = None
    CALLS["equipment"] = None
    install()
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ctx = {"locale": locale, "session_id": "e794-" + name,
               "mesToken": USER_TOK, "factoryCode": "FAC01"}
        r = goi_analyze(client, "/analyze", json={"input": question, "context": ctx},
                        headers={"Authorization": "Bearer " + API_KEY})
        try:
            body = r.json()
        except Exception:
            body = {}
        return r.status_code, body
    finally:
        restore()


def frame_plan(phrase):
    return {"kind": "data", "tool": "scan_count", "entity": "scan_count", "args": {},
            "khung": {"doi_tuong": [{"nguyen_van": phrase, "loai": "tram"}],
                      "thoi_gian": {"from": "2026-10-01", "to": "2026-10-01"}}}


QUESTIONS = {
    "vi": "Tram Final ngay 2026-10-01 co bao nhieu serial quet qua?",
    "en": "How many serials were scanned at the Final station on 2026-10-01?",
    "ko": "2026-10-01 Final \uc9c0\uc810\uc758 \uc2a4\uce94 \uc218\ub294?",
}

# (a) frame-only station ticket: the station phrase lives only in khung.
for _locale in ("vi", "en", "ko"):
    _tag = "a-" + _locale
    _code, _body = ask(_tag, frame_plan("final"), _locale, QUESTIONS[_locale])
    _plan0 = State.scan_calls[0] if State.scan_calls else {}
    _res = (State.scan_out or {}).get("result") or {}
    check(_tag + "-http", _code, 200)
    check(_tag + "-service-called", len(State.scan_calls), 1)
    check(_tag + "-khung-doi_tuong", (_plan0.get("khung") or {}).get("doi_tuong"),
          [{"nguyen_van": "final", "loai": "tram"}])
    check(_tag + "-node", (_res.get("node") or {}).get("code"), "CA01")
    check(_tag + "-stations-read", CALLS["stations"], ["WS1"])
    check(_tag + "-equipment-read", CALLS["equipment"], [10])
    check(_tag + "-source1", (_res.get("source1") or {}).get("serials"), 50)
    check(_tag + "-source2", (_res.get("source2") or {}).get("serials"), 20)
    check(_tag + "-gap", _res.get("gap"), -30)
    check(_tag + "-gap-pct", _res.get("gap_pct"), -60.0)
    check(_tag + "-intent", (_body.get("intent") or {}).get("intent"), "query")
    check(_tag + "-no-machine-askback", _body.get("missing"), None)
    check(_tag + "-chat-text-is-service-text", _body.get("chat_text"),
          (State.scan_out or {}).get("chat_text"))

# (b) station name absent from the index: M9 sentence, keyed check only.
for _locale in ("vi", "en"):
    _tag = "b-" + _locale
    _code, _body = ask(_tag, frame_plan("Zqxwv"), _locale, QUESTIONS[_locale])
    check(_tag + "-http", _code, 200)
    check(_tag + "-service-called", len(State.scan_calls), 1)
    check(_tag + "-clarify-reason", getattr(State.scan_err, "reason", None), "node_not_found")
    check(_tag + "-intent", (_body.get("intent") or {}).get("intent"), "clarify")
    check(_tag + "-m9-key", _body.get("chat_text"), ktl.cau("kg_not_in_catalog", _locale))

# (d) V2 rule 1: catalogue connection failure -> one source-error line,
# then the old M9 output (reason stays node_not_found, intent clarify).
_set_mes(error_types={"work_station", "equipment_id", "line", "process"})
_code, _body = ask("d-mes-error", frame_plan("Zqxwv"), "vi", QUESTIONS["vi"])
check("d-http", _code, 200)
check("d-service-called", len(State.scan_calls), 1)
check("d-clarify-reason", getattr(State.scan_err, "reason", None), "node_not_found")
check("d-intent", (_body.get("intent") or {}).get("intent"), "clarify")
check("d-text", _body.get("chat_text"),
      ktl.cau_loi_mes_unreachable("vi") + "\n" + ktl.cau("kg_not_in_catalog", "vi"))
_set_mes()

# (c) control: args node_code ticket without khung behaves as before.
_code, _body = ask("c-node-code", {"kind": "data", "tool": "scan_count", "entity": "scan_count",
                                   "args": {"node_code": "WS1", "day": "2026-10-01"}}, "vi", QUESTIONS["vi"])
_plan0 = State.scan_calls[0] if State.scan_calls else {}
_res = (State.scan_out or {}).get("result") or {}
check("c-http", _code, 200)
check("c-service-called", len(State.scan_calls), 1)
check("c-no-khung-key", "khung" in _plan0, False)
check("c-node", (_res.get("node") or {}).get("code"), "CA01")
check("c-source1", (_res.get("source1") or {}).get("serials"), 50)
check("c-source2", (_res.get("source2") or {}).get("serials"), 20)
check("c-gap", _res.get("gap"), -30)
check("c-intent", (_body.get("intent") or {}).get("intent"), "query")
check("no-real-mes", State.mes_calls, [])

if FAILS:
    print("HONG \u2014 %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for _fail in FAILS:
        print("  SAI: " + _fail)
    sys.exit(1)
print("DAT \u2014 0 loi / %d ca" % TOTAL[0])
