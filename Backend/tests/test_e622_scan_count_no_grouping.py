# -*- coding: utf-8 -*-
"""E622 round 2 (S2 review of round 1): scan_count has no grouping.

Round 1 part A merged follow-up dimensions into the scan_count plan
group_by, but the round-2 brief shows the premise was wrong: the
scan_count entry in tools.yaml carries group_by == [] and its
contract says 'No grouping', and the scan_count service never reads
group_by. So the merge is removed and this suite pins the no-op:

- the runtime tool registry entry for scan_count has group_by == [];
- a scan_count plan whose frame refers to the previous turn and
  states dims_mode 'add', posted through /analyze with a saved
  last_group_by, reaches the (fake) scan_count service with args
  that carry NO new group_by key;
- a ticket group_by on the plan passes to the service verbatim
  (the branch neither merges nor drops it);
- app.py no longer defines or calls the round-1 merge helper.

If scan_count ever gains real dimensions, the first check fails on
purpose and the merge question must be reopened. The /analyze
harness mirrors test_scan_count_llm_tool.py: stub selector, fake
service, 0 LLM / 0 MES / 0 DB.

Run: python tests/test_e622_scan_count_no_grouping.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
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

USER_TOK = "tok-e622-v2-Nguoi-Hoi"
API_KEY = "khoa-thu-e622-v2"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084",
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
       "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
       "MES_FACTORY_BASE_URLS": json.dumps(BASES),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e622-v2", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e622v2:x@127.0.0.1:1/khong_co"}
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
        raise RuntimeError("e622-v2: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e622-v2: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    _stub.soonest_wait = lambda: 0.0
    _stub.status = lambda: {}
    _stub.keys_overview = lambda: []
    sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.adapters import scan_count_service as scs  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))


_sc = next((t for t in ts.tools() if isinstance(t, dict) and t.get("name") == "scan_count"), None)
check("registry-scan_count-exists", isinstance(_sc, dict), True)
check("registry-scan_count-group_by-empty", (_sc or {}).get("group_by"), [])

with open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8") as fh:
    _src = fh.read()
check("src-no-merge-helper", "_scan_count_follow_up_group_by" in _src, False)
check("src-branch-passes-plan-args",
      '_kq_sc = await _scs.chay({"filters": {"factoryCode": _fc_sc}, "args": tool_plan.get("args") or {},' in _src, True)

from datetime import datetime  # noqa: E402

from app.dw import gio_vn  # noqa: E402

_FIXED_NOW = datetime(2026, 10, 31, 10, 0, tzinfo=gio_vn.VN)
_ORIG_BAY_GIO = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)
SNAP = gio_vn.hom_nay().replace(day=1)


class State:
    sel = None
    scan_calls = []
    mes_calls = []
    saved = {}


async def fake_select(user_input, ctx, locale="vi"):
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
    raise RuntimeError("e622-v2: real MES must not be called")


async def fake_chat_async(payload, timeout=None):
    raise RuntimeError("e622-v2: real Groq must not be called")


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
    return {"intent": "statistic", "source": "e622-v2"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


REAL = {"request": mes_gateway.request, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "select": ts.select,
        "analysis": synthesis.generate_analysis,
        "ctx": appmod.context_manager, "record": history.record_exchange,
        "route": llm_router.route_llm, "sinh": tra_kho_llm.sinh_va_chay,
        "snap": dw_reader.snapshot_date, "enabled": dw_reader.enabled,
        "svc": ss.get_supply_service, "exec": appmod.planner.data_adapter.execute,
        "oee_get": oee_service.get_oee_service, "chay": scs.chay}


def install():
    mes_gateway.request = fake_request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    ts.ENABLED = True
    ts.select = fake_select
    # V2: dot-11 app.py no longer exposes intent_parser (removed with the
    # module), so there is no parse stub to install; /analyze reaches the
    # selector through ts.select only, like test_scan_count_llm_tool.py.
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


FRAME_ADD = {"loai_cau": "du_lieu", "locale": "en", "tham_chieu_cau_truoc": True, "dims_mode": "add"}
QUESTION = "How many scans were recorded at station WS9 on 2026-09-15?"


def run_case(name, ticket_args):
    State.sel = {"kind": "data", "tool": "scan_count", "entity": "scan_count",
                 "args": dict(ticket_args), "khung": dict(FRAME_ADD)}
    State.scan_calls = []
    State.mes_calls = []
    State.saved = {"last_group_by": ["line"]}
    install()
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ctx = {"locale": "en", "session_id": "e622-v2-" + name,
               "mesToken": USER_TOK, "factoryCode": "TMS"}
        r = goi_analyze(client, "/analyze", json={"input": QUESTION, "context": ctx},
                        headers={"Authorization": "Bearer " + API_KEY})
        check(name + "-http", r.status_code, 200)
        check(name + "-service-called", len(State.scan_calls), 1)
        return (State.scan_calls[0].get("args") or {}) if State.scan_calls else {}
    finally:
        restore()


_args1 = run_case("add-no-ticket-dims", {"factory": "TMS"})
check("add-no-ticket-dims-no-group_by-key", "group_by" in _args1, False)
_args2 = run_case("add-ticket-dims", {"factory": "TMS", "group_by": ["shift"]})
check("add-ticket-dims-verbatim", _args2.get("group_by"), ["shift"])
check("no-real-mes", State.mes_calls, [])

if FAILS:
    print("HONG \u2014 %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT \u2014 0 loi / %d ca" % TOTAL[0])
