# -*- coding: utf-8 -*-
"""KHOAN-SCAN-COUNT-CONG-CU-LLM-V1: the LLM ticket for scan_count reaches the service.
(a) tools() carries scan_count, and the select/ticket schema enums carry it;
(b) a scan_count stub ticket passes validation unchanged (never dem_serial);
(c) a scan_count plan posted to /analyze reaches app.py:5160, which calls
    scan_count_service.chay (fake service, call counted);
(d) a dem_serial stub for one machine in a time window still validates
    as dem_serial; (e) the dem_serial contract no longer describes the
    two-source scan count, and names a station (V2); (f) the prompt measured
    the way test_1b3_one_turn C2 measures it is <= 12400 chars (V2, GS E69
    ceiling 12450 minus 50). Run: python tests/test_scan_count_llm_tool.py
    (from the Backend directory). 0 LLM, 0 MES, 0 DB.
"""
import copy
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402  (only the /analyze caller helper)

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
USER_TOK = "tok-scan-count-llm-Nguoi-Hoi-41ab"
API_KEY = "khoa-thu-scan-count-llm"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!scan-count-llm#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-scan-count-llm-DichVu",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://scan-count-llm:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
for _k in ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
           "TRA_KHO_CHAT", "MES_FACTORY_API_CODES"):
    os.environ.pop(_k, None)

# groq_keys.py holds live keys and is absent from this tree (pre-existing:
# other suites hit the same ImportError here). Only for this test process,
# and only when the real module cannot be imported, register a minimal
# stub in sys.modules so `from app import app` can load; on a host with
# real keys the real module is used and this block does nothing. The stub
# never calls any LLM: every call raises.
import importlib as _il
import types as _types

try:
    _il.import_module("app.ai.groq_keys")
except ImportError:
    _stub = _types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: True

    async def _stub_chat_async(payload, timeout=None):
        raise RuntimeError("scan-count-llm: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("scan-count-llm: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    _stub.soonest_wait = lambda: 0.0
    _stub.status = lambda: {}
    _stub.keys_overview = lambda: []
    sys.modules["app.ai.groq_keys"] = _stub


from app.planner import select_schema  # noqa: E402
from app.planner import ticket_schema  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.multi_metric import _tool_for_metric  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


def _tools_by_name():
    return {str(t.get("name")): t for t in ts.tools() if isinstance(t, dict)}


def schema_cases():
    by = _tools_by_name()
    check("(a) tools() carries scan_count", "scan_count" in by)
    sc = by.get("scan_count") or {}
    check("(a) scan_count entity is scan_count", sc.get("entity") == "scan_count")
    check("(a) scan_count metrics are the scan keys",
          [str(m) for m in (sc.get("metrics") or [])] == ["so_luot_quet"])
    check("(a) scan_count has no group_by", not (sc.get("group_by") or []))
    check("(a) scan_count is in supported_entities", "scan_count" in ts.supported_entities())
    check("(a) select schema enum carries scan_count",
          "scan_count" in str(select_schema.build_select_schema()))
    check("(a) ticket schema enum carries scan_count",
          "scan_count" in (ticket_schema.ticket_enums().get("cong_cu") or []))
    block = ts.tool_contract_block()
    check("(a) prompt contract block lists scan_count", "- scan_count:" in block)
    check("(a) scan_count contract names its boundaries",
          "dem_serial" in str(sc.get("contract") or "") and "tra_kho" in str(sc.get("contract") or "")
          and "san_luong" in str(sc.get("contract") or ""))
    check("(a) scan_count desc is ASCII", str(sc.get("desc") or "").isascii())
    dm = by.get("dem_serial") or {}
    check("(e) dem_serial contract has no two-source wording",
          "two sources" not in str(dm.get("contract") or "")
          and "how far apart" not in str(dm.get("contract") or ""))
    check("(e) dem_serial contract points at scan_count for node scans",
          "scan_count" in str(dm.get("contract") or ""))
    check("(e) dem_serial contract names a station",
          "station" in str(dm.get("contract") or ""))
    check("(e) dem_serial desc names a station",
          "tram" in str(dm.get("desc") or ""))


def validate_cases():
    scan = ts._validate({"kind": "data", "tool": "scan_count",
                         "args": {"factory": "TMS", "node_code": "WS1",
                                  "from": "2026-10-01", "to": "2026-10-01"}},
                        {"factory_code": "TMS"})
    check("(b) scan stub validates (not rejected)", isinstance(scan, dict))
    check("(b) scan stub keeps tool scan_count",
          isinstance(scan, dict) and scan.get("tool") == "scan_count")
    check("(b) scan stub entity is scan_count",
          isinstance(scan, dict) and scan.get("entity") == "scan_count")
    line = ts._validate({"kind": "data", "tool": "scan_count",
                         "args": {"factory": "TMS", "line": "L1"}},
                        {"factory_code": "TMS"})
    check("(b) scan stub keeps the line arg",
          isinstance(line, dict) and (line.get("args") or {}).get("line") == "L1")
    dem = ts._validate({"kind": "data", "tool": "dem_serial",
                        "args": {"factory": "TMS"}}, {"factory_code": "TMS"})
    check("(d) dem_serial stub still validates as dem_serial",
          isinstance(dem, dict) and dem.get("tool") == "dem_serial"
          and dem.get("entity") == "serial_count")
    plan = {"kind": "data", "tool": "scan_count", "entity": "scan_count", "args": {}}
    check("(b) no rule parser rewrites a scan_count plan",
          ts._rule_tool_params(plan, "How many scans at station WS9?", {}) is None)
    # GS E516: scan_count carries scan keys only; a serial-only frame belongs
    # to dem_serial (tool contracts). The both-keys frame is not pinned here:
    # _align keeps the plan when any key is covered, while the unique-metric
    # law names dem_serial for the pair (see the regression checks below).
    for keys, want in ((["so_serial"], "dem_serial"), (["so_luot_quet"], "scan_count")):
        kept = ts._align_tool_with_frame_metrics(dict(plan), {"chi_so": keys})
        check("(b) frame metrics %s -> %s" % (keys, want), kept.get("tool") == want)
    pair = ts._unique_metrics_tool({"chi_so": ["so_serial", "so_luot_quet"]})
    check("(b) unique metrics tool for [so_serial, so_luot_quet] is dem_serial",
          isinstance(pair, dict) and pair.get("name") == "dem_serial")
    check("(b) tool for so_luot_quet is scan_count",
          _tool_for_metric([dict(t) for t in ts.tools()], "so_luot_quet", None) == "scan_count")



# --- (f) prompt length (V2): the same measure as test_1b3_one_turn C2 —
# ts._build_messages("san luong hom qua", 3-turn history, khung + thoi_gian)
# — system + user length. NOTE (measured, not assumed): this legacy prompt
# carries the tool DESCS via _tool_lines, not the contracts (a probe of the
# built system prompt finds no "two sources" in it); the contracts enter
# only the spec prompt via tool_contract_block. So the +200-char mutation
# that must break (f) is applied to the DESC, while the +200-char CONTRACT
# mutation is checked against the spec contract block (it must grow by
# exactly 200, proving the contract text is live in the production prompt).
_PROMPT_TURNS = [
    {"question": "san luong TMS hom qua", "answer": {"query_type": "report", "entity": "production",
                                                    "execution_plan": {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}},
                                                    "result_rows": 4}},
    {"question": "xin chao", "answer": {"query_type": None, "entity": None, "execution_plan": None, "result_rows": None}},
    {"question": "theo tung line", "answer": {"query_type": "report", "entity": "production",
                                                 "execution_plan": {"entity": "production", "group_by": ["line"], "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}},
                                                 "result_rows": 12}},
    {"question": "con defect thi sao", "answer": {"query_type": "report", "entity": "defect",
                                                 "execution_plan": {"turn_record": {"question_type": "data", "tool": "loi", "entity": "defect", "factory": "FAC01",
                                                                                    "period": {"kind": "ky_lich", "from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}},
                                                 "result_rows": 7}},
]


def _prompt_len():
    msgs = ts._build_messages("san luong hom qua",
                              {"factory_code": "FAC01", "history": _PROMPT_TURNS},
                              "vi", khung=True, thoi_gian=True)
    return len(msgs[0]["content"]) + len(msgs[1]["content"])


def prompt_cases():
    n = _prompt_len()
    check("(f) prompt <= 12400 (test_1b3 C2 measure)", n <= 12400, "chars=%d" % n)
    doc = ts._doc()
    sc = next((t for t in (doc.get("tools") or []) if t.get("name") == "scan_count"), None)
    check("(f) scan_count entry exists for the mutation", isinstance(sc, dict))
    if isinstance(sc, dict):
        old_desc = sc.get("desc") or ""
        try:
            sc["desc"] = old_desc + "x" * 200
            grown = _prompt_len()
            check("(f) mutation: +200 chars on scan_count desc breaks (f)",
                  grown > 12400, "chars=%d" % grown)
        finally:
            sc["desc"] = old_desc
        check("(f) desc restored after mutation", _prompt_len() == n, "chars=%d" % _prompt_len())
    mut = copy.deepcopy(doc)
    msc = next((t for t in (mut.get("tools") or []) if t.get("name") == "scan_count"), None)
    check("(f) scan_count entry exists in the copied doc", isinstance(msc, dict))
    if isinstance(msc, dict):
        msc["contract"] = str(msc.get("contract") or "") + "x" * 200
        delta = len(ts.tool_contract_block(mut)) - len(ts.tool_contract_block(doc))
        check("(f) mutation: +200 chars on scan_count contract grows the spec block by 200",
              delta == 200, "delta=%d" % delta)



# --- (c) live /analyze: stub selector returns the scan plan, fake service counts calls
from datetime import datetime, timedelta, timezone  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.adapters import scan_count_service as scs  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.dw import gio_vn  # noqa: E402

_FIXED_NOW = datetime(2026, 10, 31, 10, 0, tzinfo=gio_vn.VN)
_ORIG_BAY_GIO = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)
SNAP = gio_vn.hom_nay().replace(day=1)


class State:
    sel = None
    sel_calls = 0
    scan_calls = []
    mes_calls = []
    groq_calls = 0
    saved = {}


SCAN_PLAN = {"kind": "data", "tool": "scan_count", "entity": "scan_count",
             "args": {"factory": "TMS"}}
QUESTION = "How many scans were recorded at station WS9 on 2026-09-15?"


async def fake_select(user_input, ctx, locale="vi"):
    State.sel_calls += 1
    return json.loads(json.dumps(State.sel))


async def fake_chay(plan):
    State.scan_calls.append(plan)
    return {"chat_text": "FAKE SCAN 42 at WS9", "rows": [{"node": "WS9", "scans": 42}]}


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
    raise RuntimeError("scan-count-llm: real MES must not be called")


async def fake_chat_async(payload, timeout=None):
    State.groq_calls += 1
    raise RuntimeError("scan-count-llm: real Groq must not be called")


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



async def fake_intent(query):
    return {"intent": "statistic", "source": "scan-count-llm"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


REAL = {
    "request": mes_gateway.request, "has_keys": groq_keys.has_keys,
    "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "select": ts.select,
    "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange,
    "route": llm_router.route_llm, "sinh": tra_kho_llm.sinh_va_chay,
    "snap": dw_reader.snapshot_date, "enabled": dw_reader.enabled,
    "svc": ss.get_supply_service, "exec": appmod.planner.data_adapter.execute,
    "oee_get": oee_service.get_oee_service, "chay": scs.chay,
}


def install():
    mes_gateway.request = fake_request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    ts.ENABLED = True
    ts.select = fake_select
    appmod.intent_parser.parse = fake_intent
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
    scs.chay = fake_chay


def restore():
    mes_gateway.request = REAL["request"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    ts.select = REAL["select"]
    appmod.intent_parser.parse = REAL["parse"]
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
    gio_vn.bay_gio = _ORIG_BAY_GIO


def live_cases():
    State.sel = SCAN_PLAN
    State.sel_calls = 0
    State.scan_calls = []
    State.mes_calls = []
    State.groq_calls = 0
    State.saved = {}
    install()
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ctx = {"locale": "vi", "session_id": "scan-count-llm-1",
               "mesToken": USER_TOK, "factoryCode": "TMS"}
        r = goi_analyze(client, "/analyze", json={"input": QUESTION, "context": ctx},
                        headers={"Authorization": "Bearer " + API_KEY})
        try:
            body = r.json()
        except Exception:
            body = {}
        check("(c) POST /analyze returns HTTP 200", r.status_code == 200, str(r.status_code))
        check("(c) intent source is scan_count",
              (body.get("intent") or {}).get("source") == "scan_count", str(body.get("intent")))
        check("(c) chat_text comes from the fake scan service",
              "FAKE SCAN 42" in str(body.get("chat_text") or ""), str(body.get("chat_text"))[:80])
        check("(c) decision entity is scan_count",
              (body.get("decision") or {}).get("entity") == "scan_count", str(body.get("decision")))
        check("(c) scan_count_service.chay called exactly once", len(State.scan_calls) == 1,
              str(len(State.scan_calls)))
        if State.scan_calls:
            call = State.scan_calls[0]
            check("(c) service called for factory TMS",
                  (call.get("filters") or {}).get("factoryCode") == "TMS", str(call.get("filters")))
            check("(c) service got the question text", "WS9" in str(call.get("text") or ""),
                  str(call.get("text")))
        check("(c) 0 real MES calls", not State.mes_calls, str(State.mes_calls))
        check("(c) 0 Groq calls", State.groq_calls == 0, str(State.groq_calls))
    finally:
        restore()


schema_cases()
validate_cases()
prompt_cases()
live_cases()

print("%d/%d cases passed" % (cases - fails, cases))
print("DAT - 0 failures" if not fails else "HONG - %d failures" % fails)
sys.exit(1 if fails else 0)
