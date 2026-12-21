# -*- coding: utf-8 -*-
"""KHOAN-E993B-M2-DEM-THEO-THANG-V1: dem_serial group_by month (GS E993B, tiep khoanh E993).

Drives the REAL /analyze path (fake selector plan, fake MES, 0 LLM / 0 MES / 0 DB),
today 22/11/2026 10:00, day start 06:00:

  (a) the REAL ticket docs/phien/PHIEU-THAT-E977B.json, file plans, en/ko:
      one range 01/09-31/10 group_by ['month'] -> 1 dem_serial call, 1 MES
      fetch, 2 bucket rows (Sept 4 / Oct 5, difference Oct-Sept = 1) + the
      total (8). Fake scans are handwritten for this ticket (de-bai (a)):
      A scanned 30/09 07:00 AND 05/10 08:00 -> in BOTH months (DISTINCT
      per bucket, M5); B scanned 01/10 05:30 -> production day 30/09 ->
      September (H59), not October. vi: STATE only, not pinned (the ticket
      keeps October only; September is lost in the ticket, BACKLOG
      E979-A/E986-P, out of this round).
      NOTE: the file plan is fed as-is (fake selector). On this tree the
      real selector would fill group_by ['line'] instead (khoanh E993 (A):
      _build_args reads ticket.chia_theo only, default_dimensions fills
      'line'); where the file plan's ['month'] comes from is CAN-S2 (1)
      of the khoanh, not fixed here.
  (b) 1 period / no group_by / group_by line / shift / day: byte as base,
      covered by the existing suites (test_e977*, test_e937b, test_e935*,
      test_e846*); run, not duplicated here.
  (c) group_by the service cannot split by ('model', 'process', 'MODEL')
      -> HoiLai 'chua_chia_theo' naming the dimension, 0 MES calls, no
      single merged number (direct chay() + one /analyze case).
  (d) _dem_theo_ky_sx directly: quarter (2026-Q3/Q4) and ISO week buckets
      over the same scans, and the whole-year bucket (2026 -> 8).

Chenh: the two bucket numbers are the answer's comparison (rows carry the
'month' period column phep_tinh.cot_ky already reads, so Oct-Sept = 1 is
computed from the shown rows). There is NO working chenh sentence path
for dem_serial in this branch (the single-run branch returns chay()'s
chat_text directly and never calls phep_tinh; so_serial is in neither
_COT_CONG nor _SL, so _chenh_ky cannot pick a column) -> CAN-S2, no new
phep_tinh invented here.

Run (from Backend): python3 tests/test_e993b_dem_serial_month.py
Last line 'Passed: <dat>/<tong>'.
"""
import asyncio
import copy
import io
import json
import os
import sys
import types as _types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

USER_TOK = "tok-e993b-Nguoi-Hoi"
API_KEY = "khoa-thu-e993b"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
       "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
       "MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://113.test:9082"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e993b", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e993b:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
           "TRA_KHO_CHAT", "MES_FACTORY_API_CODES"):
    os.environ.pop(_k, None)
import importlib as _il  # noqa: E402

try:
    _il.import_module("app.ai.groq_keys")
except ImportError:
    _stub = _types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: True

    async def _stub_chat_async(payload, timeout=None):
        raise RuntimeError("e993b: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e993b: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    sys.modules["app.ai.groq_keys"] = _stub

from datetime import date as _date, datetime as _dt, timezone as _tz  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as _tr  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

_TOTAL = [0]
_FAILS = []


def check(name, ok, detail=""):
    _TOTAL[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


_HN = _date(2026, 11, 22)
_FIXED_NOW = _dt(2026, 11, 22, 10, 0, tzinfo=gio_vn.VN)
_ORIG_BAY_GIO = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)
gio_vn.hom_nay = lambda now=None: _HN
SNAP = _HN.replace(day=1)

_MAY = {"ma": "AIRLEAK TEST 1", "ten": "Airleak Test 1", "process_id": 77, "so_may": 1}


async def _giai_may(text, routing, cum=None):
    return dict(_MAY)


def _row(serial, y, mo, d, hh, mi, qty=1):
    """One fake MES scan row; the VN scan time is stored as UTC 'Z' like MES."""
    vn = _dt(y, mo, d, hh, mi, tzinfo=gio_vn.VN)
    utc = vn.astimezone(_tz.utc)
    return {"productionTime": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "serialQty": qty,
            "serialNo": serial, "process": "P1", "lineCode": "L1",
            "modelCode": "M1", "prodOrderNo": "PO1", "workstation": "WS1"}

# Fake scans (VN times), handwritten for this ticket (de-bai (a)). Sept
# window [01/09 06:00, 01/10 06:00), Oct window [01/10 06:00, 01/11 06:00),
# production day D = D 06:00 -> D+1 06:00 (H59):
#   A scanned 30/09 07:00 AND 05/10 08:00 -> in BOTH months (DISTINCT per bucket);
#   B scanned 01/10 05:30 -> production day 30/09 -> September, not October;
#   C 01/09 06:00 (start, in), D twice in Sept (distinct once), E 01/09 05:59 (out);
#   F 01/10 06:00 (start, in), G 12/10, H 31/10, I 01/11 05:30 (prod 31/10 -> Oct),
#   J 01/11 06:00 (out).
# Sept distinct = A, B, C, D = 4 (scans 5); Oct distinct = A, F, G, H, I = 5
# (scans 5); whole-window distinct = 8 (scans 10).
ROWS = [
    _row("A", 2026, 9, 30, 7, 0), _row("A", 2026, 10, 5, 8, 0),
    _row("B", 2026, 10, 1, 5, 30),
    _row("C", 2026, 9, 1, 6, 0),
    _row("D", 2026, 9, 15, 8, 0), _row("D", 2026, 9, 20, 9, 0),
    _row("E", 2026, 9, 1, 5, 59),
    _row("F", 2026, 10, 1, 6, 0),
    _row("G", 2026, 10, 12, 8, 0), _row("H", 2026, 10, 31, 8, 0),
    _row("I", 2026, 11, 1, 5, 30),
    _row("J", 2026, 11, 1, 6, 0),
]


class FakeOee:
    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        return None

    async def _fetch_all(self, factory, path, params, token=None):
        if str(path) != oee_service.SCAN_PATH:
            return []
        State.mes_calls.append(((params or {}).get("from"), (params or {}).get("to")))
        return list(ROWS)


class State:
    sel = None
    ds_calls = []
    ds_outs = []
    mes_calls = []
    upd = []
    saved = {}


async def fake_select(user_input, ctx, locale="vi"):
    return copy.deepcopy(State.sel)


REAL_DS_CHAY = dss.chay


async def spy_ds(plan):
    State.ds_calls.append(copy.deepcopy(plan))
    out = await REAL_DS_CHAY(plan)
    State.ds_outs.append(copy.deepcopy(out))
    return out


async def fake_sinh(cau, factory, **kw):
    return {"ok": True, "sql": "SELECT ...", "cot": [], "dong": [], "so_dong": 0,
            "bang": [], "co_the_bi_cat": False, "giai_thich": "", "so_lan_goi_llm": 0,
            "lan_sua": 0, "tu_cache": False}


class Svc:
    async def _token_ok(self, f, t, m):
        return True


async def fake_exec(plan):
    return []


async def fake_request(method, url, **kw):
    raise RuntimeError("e993b: real MES must not be called")


async def fake_chat_async(payload, timeout=None):
    raise RuntimeError("e993b: real Groq must not be called")


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


async def fake_snap(code):
    return SNAP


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


_note_orig = _tr.note_context_updates


def _note_cap(updates):
    State.upd.append(copy.deepcopy(updates))
    return _note_orig(updates)


REAL = {"request": mes_gateway.request, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "select": ts.select,
        "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager,
        "record": history.record_exchange, "route": llm_router.route_llm,
        "sinh": tra_kho_llm.sinh_va_chay, "snap": dw_reader.snapshot_date,
        "enabled": dw_reader.enabled, "svc": ss.get_supply_service,
        "exec": appmod.planner.data_adapter.execute, "oee_get": oee_service.get_oee_service,
        "note": _tr.note_context_updates, "giai_may": dss.giai_may}


def install():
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
    oee_service.get_oee_service = lambda: FakeOee()
    dss.chay = spy_ds
    dss.giai_may = _giai_may
    _tr.note_context_updates = _note_cap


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
    dss.chay = REAL_DS_CHAY
    dss.giai_may = REAL["giai_may"]
    _tr.note_context_updates = REAL["note"]


def ask(name, plan, locale, question):
    State.sel = plan
    State.ds_calls = []
    State.ds_outs = []
    State.mes_calls = []
    State.upd = []
    State.saved = {}
    install()
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        # TMS in the file plan is a routing key, not a factory code ([Context]
        # ignores it); FAC01 is its API code (factory_registry.api_code).
        ctx = {"locale": locale, "session_id": "e993b-" + name,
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

try:
    from app.ai import day_start as _day_start  # noqa: E402
    check("0 day-start is 06:00", _day_start.current_day_start() == (6, 0),
          _day_start.current_day_start())

    # (a) REAL ticket PHIEU-THAT-E977B.json, file plans, en/ko.
    _phieu_path = os.path.join(HERE, "..", "..", "docs", "phien", "PHIEU-THAT-E977B.json")
    with open(_phieu_path, encoding="utf-8") as _f:
        _phieu = json.load(_f)
    _by_locale = {str(_e.get("locale")): _e for _e in _phieu}
    for _locale in ("en", "ko"):
        _e = _by_locale[_locale]
        _tag = "a-" + _locale
        _code, _body = ask(_tag, copy.deepcopy(_e["plan"]), _locale, _e["question"])
        _calls = list(State.ds_calls)
        _mes = list(State.mes_calls)
        _rows = ((_body.get("planner_result") or {}).get("data") or [])
        _txt = _body.get("chat_text") or ""
        check(_tag + "-http", _code == 200, _code)
        check(_tag + "-one-service-call", len(_calls) == 1, _calls)
        check(_tag + "-plan-group-by-month",
              ((_calls[0].get("args") or {}).get("group_by") if _calls else None) == ["month"], _calls)
        check(_tag + "-mes-params", _mes == [("2026-08-31", "2026-11-01")], _mes)
        check(_tag + "-two-rows", len(_rows) == 2, _rows)
        check(_tag + "-row-sept",
              (_rows[0].get("month"), _rows[0].get("so_serial"), _rows[0].get("bucket"),
               _rows[0].get("ngay")) == ("2026-09", 4, "2026-09", "2026-09-01") if _rows else False, _rows)
        check(_tag + "-row-oct",
              (_rows[1].get("month"), _rows[1].get("so_serial"), _rows[1].get("bucket"),
               _rows[1].get("ngay")) == ("2026-10", 5, "2026-10", "2026-10-01") if len(_rows) > 1 else False, _rows)
        check(_tag + "-difference-is-oct-minus-sept",
              (_rows[1].get("so_serial") - _rows[0].get("so_serial")) == 1 if len(_rows) == 2 else False, _rows)
        check(_tag + "-text-sept-line", "2026-09: 4" in _txt, _txt)
        check(_tag + "-text-oct-line", "2026-10: 5" in _txt, _txt)
        check(_tag + "-text-total-8", "**8**" in _txt, _txt)
        check(_tag + "-intent", (_body.get("intent") or {}).get("intent") == "query",
              _body.get("intent"))
    # vi: STATE only, not pinned (the ticket keeps October only; September
    # is lost in the ticket, BACKLOG E979-A/E986-P, out of this round).
    _e_vi = _by_locale["vi"]
    _code, _body = ask("a-vi-state", copy.deepcopy(_e_vi["plan"]), "vi", _e_vi["question"])
    print("TRANG THAI phieu that E977B vi: http=%s mes=%s rows=%s chat=%r" % (
        _code, State.mes_calls, (_body.get("planner_result") or {}).get("data"),
        _body.get("chat_text")))

    # (c) group_by the service cannot split by -> HoiLai, 0 MES calls.
    def _plan_la(gb, locale="vi"):
        return {"filters": {"factoryCode": "TMS"},
                "args": {"factory": "TMS", "equipment": "AIRLEAK TEST 1",
                         "from": "2026-09-01", "to": "2026-10-31", "group_by": gb},
                "text": "so serial may airleak test 1 thang 10 so voi thang 9", "locale": locale}

    # S2 21/12: the dimension is named by its ontology label per locale
    # (labels.dimension), the raw key only when unlabelled; 'equipment'
    # must read as the machine word, never the raw English key in vi/ko.
    _NHAN = {"model": ("model", "model", "\ubaa8\ub378"), "process": ("process", "process", "process"),
             "MODEL": ("model", "model", "model"),
             "equipment": ("m\u00e1y", "machine", "\uc124\ube44")}
    for _gb, _ten in ((["model"], "model"), (["process"], "process"), (["MODEL"], "MODEL"),
                      (["month", "model"], "month+model"), (["equipment"], "equipment")):
        _dim = _ten.split("+")[-1]
        try:
            asyncio.run(REAL_DS_CHAY(_plan_la(_gb)))
            check("c-direct-" + _ten + "-asks-back", False, "no HoiLai raised")
        except dss.HoiLai as _e_hl:
            check("c-direct-" + _ten + "-asks-back", _e_hl.ly_do == "chua_chia_theo", _e_hl.ly_do)
            for _i, _lg in enumerate(("vi", "en", "ko")):
                check("c-direct-" + _ten + "-names-dim-" + _lg,
                      _NHAN[_dim][_i].lower() in _e_hl.text(_lg).lower(), _e_hl.text(_lg))
            if _dim == "equipment":
                check("c-direct-equipment-no-raw-key-vi", "equipment" not in _e_hl.text("vi"), _e_hl.text("vi"))
    # The same ask-back through /analyze (fake selector plan, group_by model).
    _plan_c = copy.deepcopy(_by_locale["en"]["plan"])
    _plan_c["args"]["group_by"] = ["model"]
    _code, _body = ask("c-analyze-model", _plan_c, "en", _by_locale["en"]["question"])
    _txt_c = _body.get("chat_text") or ""
    _rows_c = ((_body.get("planner_result") or {}).get("data") or [])
    check("c-analyze-http", _code == 200, _code)
    check("c-analyze-one-service-call", len(State.ds_calls) == 1, State.ds_calls)
    check("c-analyze-no-mes-fetch", list(State.mes_calls) == [], State.mes_calls)
    check("c-analyze-no-rows", _rows_c == [], _rows_c)
    check("c-analyze-intent-clarify", (_body.get("intent") or {}).get("intent") == "clarify",
          _body.get("intent"))
    check("c-analyze-names-model", "model" in _txt_c, _txt_c)
    check("c-analyze-no-merged-number", "**8**" not in _txt_c and "**9**" not in _txt_c, _txt_c)

    # (d) _dem_theo_ky_sx directly: quarter, ISO week, year over the same scans.
    _t0 = _dt(2026, 9, 1, 6, 0, tzinfo=gio_vn.VN)
    _t1 = _dt(2026, 11, 1, 6, 0, tzinfo=gio_vn.VN)
    _d1, _d2 = _date(2026, 9, 1), _date(2026, 10, 31)
    _q = dss._dem_theo_ky_sx(ROWS, _t0, _t1, _d1, _d2, "quarter")
    check("d-quarter", [(_r["quarter"], _r["so_serial"]) for _r in _q] == [("2026-Q3", 4), ("2026-Q4", 5)], _q)
    _w = dss._dem_theo_ky_sx(ROWS, _t0, _t1, _d1, _d2, "week")
    check("d-week", [(_r["week"], _r["so_serial"]) for _r in _w] ==
          [("2026-W36", 1), ("2026-W37", 0), ("2026-W38", 1), ("2026-W39", 0),
           ("2026-W40", 3), ("2026-W41", 1), ("2026-W42", 1), ("2026-W43", 0),
           ("2026-W44", 2)], _w)
    _y = dss._dem_theo_ky_sx(ROWS, _t0, _t1, _d1, _d2, "year")
    check("d-year", [(_r["year"], _r["so_serial"]) for _r in _y] == [(2026, 8)], _y)
finally:
    gio_vn.bay_gio = _ORIG_BAY_GIO

for _f in _FAILS:
    print("FAIL: " + _f)
print("Passed: %d/%d" % (_TOTAL[0] - len(_FAILS), _TOTAL[0]))
sys.exit(1 if _FAILS else 0)
