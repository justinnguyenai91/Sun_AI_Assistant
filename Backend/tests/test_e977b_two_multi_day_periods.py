# -*- coding: utf-8 -*-
"""KHOAN-E977B-M2-HAI-KY-NHIEU-NGAY-V1: dem_serial hai_ky over TWO multi-day
periods (GS E977B, tiep E977; CAN-S2 (1) cua M2).

E977 counted ONE multi-day period (khung_tu_phieu -> (d1, d2, 06:00, 06:00),
one _fetch_all, DISTINCT). The /analyze dem_serial gate in app.py still
asked two multi-day periods back (all(from == to)). This test drives the
REAL /analyze path (fake selector plan, fake MES, 0 LLM / 0 MES / 0 DB) and
pins, for the hai_ky shape of test_e940_c2v2_two_runs (plan['hai_ky'] pair
+ khung.hai_ky element frames, dem_serial tool), today 22/11/2026 10:00:

  (a) hai_ky 'thang 9 so voi thang 6' (non-adjacent months) vi/en/ko ->
      2 runs; count window (row filter) per H59 production day D = D 06:00
      -> D+1 06:00: Sept 01/09 06:00 -> 01/10 06:00, June 01/06 06:00 ->
      01/07 06:00; MES params (from/to) are the widened E977 superset and
      are checked SEPARATELY from the count window; 2 separate numbers,
      difference = Sept - June from the shown numbers.
  (a2) the REAL ticket docs/phien/PHIEU-THAT-E977B.json (Oct vs Sept,
      adjacent): NO hai_ky (Sept lost), en/ko one range 01/09-31/10
      group_by month -> OUT OF SCOPE: only its STATE is printed, it is
      NOT pinned and NOT fixed here.
  (b) 2 single-day periods (test_e967) -> byte as base.
  (c) 1 multi-day period (E977) -> byte as base.
  (d) multi-day period + hour -> still asks back.
  (e) one run fails (fake MES error on the June run) -> the other run
      still answers, the failed part is the sentence June gets alone.

Run (from Backend): python tests/test_e977b_two_multi_day_periods.py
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

USER_TOK = "tok-e977b-Nguoi-Hoi"
API_KEY = "khoa-thu-e977b"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
       "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
       "MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://113.test:9082"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e977b", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e977b:x@127.0.0.1:1/khong_co"}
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
        raise RuntimeError("e977b: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e977b: real Groq must not be called")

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


# Fake scans (VN times). Sept window [01/09 06:00, 01/10 06:00): S1 on the
# start, S5 at 05:00 01/10 (prod day 30/09, in), S2 at 05:59 01/09 (prod
# day 31/08, out), S6 at 06:00 01/10 (the end, out); S3 twice -> distinct
# Sept = S1, S3, S4, S5, X = 5, so_luot 6. June window [01/06 06:00,
# 01/07 06:00): distinct J1, J3, J4, X = 4, so_luot 5; J2/J5 out. X is
# scanned in both months and counts in BOTH runs. Single days: 3 on
# 05/10, 5 on 12/10 (08:00, inside the whole-day 00:00-23:59 window).
ROWS = [
    _row("S1", 2026, 9, 1, 6, 0), _row("S3", 2026, 9, 15, 8, 0),
    _row("S3", 2026, 9, 20, 9, 0), _row("S4", 2026, 9, 30, 5, 59),
    _row("S5", 2026, 10, 1, 5, 0), _row("X", 2026, 9, 10, 8, 0),
    _row("S2", 2026, 9, 1, 5, 59), _row("S6", 2026, 10, 1, 6, 0),
    _row("J1", 2026, 6, 1, 6, 0), _row("J3", 2026, 6, 15, 8, 0),
    _row("J1", 2026, 6, 20, 9, 0), _row("J4", 2026, 7, 1, 5, 30),
    _row("X", 2026, 6, 10, 8, 0),
    _row("J2", 2026, 6, 1, 5, 59), _row("J5", 2026, 7, 1, 6, 0),
    _row("T1", 2026, 10, 5, 8, 0), _row("T2", 2026, 10, 5, 8, 0),
    _row("T3", 2026, 10, 5, 8, 0),
    _row("U1", 2026, 10, 12, 8, 0), _row("U2", 2026, 10, 12, 8, 0),
    _row("U3", 2026, 10, 12, 8, 0), _row("U4", 2026, 10, 12, 8, 0),
    _row("U5", 2026, 10, 12, 8, 0),
]

class FakeOee:
    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        return None

    async def _fetch_all(self, factory, path, params, token=None):
        if str(path) != oee_service.SCAN_PATH:
            return []
        State.mes_calls.append(((params or {}).get("from"), (params or {}).get("to")))
        if State.fail_from is not None and str((params or {}).get("from") or "") == State.fail_from:
            raise RuntimeError("e977b: fake MES failure")
        return list(ROWS)


class State:
    sel = None
    ds_calls = []
    ds_outs = []
    mes_calls = []
    upd = []
    saved = {}
    fail_from = None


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
    raise RuntimeError("e977b: real MES must not be called")


async def fake_chat_async(payload, timeout=None):
    raise RuntimeError("e977b: real Groq must not be called")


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
        ctx = {"locale": locale, "session_id": "e977b-" + name,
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


def _ranges_of(plan):
    _a = (plan or {}).get("args") or {}
    return (_a.get("from"), _a.get("to"))


def _parts(text):
    # A dem_serial answer with rows carries one leading title line
    # ('**So serial** <dot> FAC01 (Cloud/Test) <dot> <day>') separated
    # from the first run text by a blank line; it is the answer's title,
    # not a run part, so it is dropped.
    _ps = str(text or "").split("\n\n")
    if _ps and _ps[0].startswith("**") and "(Cloud/Test)" in _ps[0]:
        _ps = _ps[1:]
    return _ps

_A2 = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
_D2 = [("2026-10-05", "2026-10-05"), ("2026-10-12", "2026-10-12")]
_MES_A2 = [("2026-05-31", "2026-07-01"), ("2026-08-31", "2026-10-01")]
# Count windows [d1 06:00, (d2+1) 06:00) and their MES supersets above.
_WIN_A2 = [("2026-06-01", "2026-07-01"), ("2026-09-01", "2026-10-01")]
_EN_MONTH = {6: "June", 9: "September", 10: "October"}


def _month_frame(a, b, locale, with_hour=False):
    # The ticket's own ngay_ten element frame for one month, as the adapter
    # builds it (probed: khung_tu_phieu gives (d1, d2, '06:00', '06:00')).
    _m = int(str(a).split("-")[1])
    if locale == "en":
        _s = _EN_MONTH[_m]
    elif locale == "ko":
        _s = "%d\uc6d4" % _m
    else:
        _s = "thang %d" % _m
    _fr = {"kieu": "ngay_ten", "nguyen_van": _s, "thang_nguyen_van": _s}
    if with_hour:
        _fr["gio_bat_dau_nguyen_van"] = "19h04"
        _fr["gio_ket_thuc_nguyen_van"] = "20h04"
    return _fr


def _day_frame(a):
    _y, _m, _d = (int(x) for x in str(a).split("-"))
    _s = "ngay %d thang %d nam %d" % (_d, _m, _y)
    return {"kieu": "ngay_ten", "nguyen_van": _s, "ngay_nguyen_van": _s}


def _ds_plan(hai_ky, cau, locale="vi", with_hour=False, day_frames=False):
    plan = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": {"factory": "FAC01"},
            "khung": {"chi_so": ["so_serial"],
                      "thoi_gian": {"kieu": "khong_ro", "nguyen_van": cau},
                      "doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}}
    if hai_ky is not None:
        plan["hai_ky"] = [{"from": a, "to": b} for a, b in hai_ky]
        if day_frames:
            plan["khung"]["hai_ky"] = [_day_frame(a) for a, b in hai_ky]
        else:
            plan["khung"]["hai_ky"] = [_month_frame(a, b, locale, with_hour) for a, b in hai_ky]
    return plan


def _ds_single_month(a, b, cau, locale="vi"):
    # One multi-day period asked alone: the ticket's month frame, no from/to.
    plan = _ds_plan(None, cau, locale)
    plan["khung"]["thoi_gian"] = _month_frame(a, b, locale)
    return plan


_CAU_A = {
    "vi": "so serial may airleak test 1 thang 9 so voi thang 6",
    "en": "airleak test 1 serial count September versus June",
    "ko": "\uc5d0\uc5b4\ub9ac\ud06c \ud14c\uc2a4\ud2b8 1 \uc2dc\ub9ac\uc5bc \uac1c\uc218 9\uc6d4 \ub300 6\uc6d4",
}

try:
    from app.ai import day_start as _day_start  # noqa: E402
    check("0 day-start is 06:00", _day_start.current_day_start() == (6, 0),
          _day_start.current_day_start())

    # (a) hai_ky two multi-day months, vi/en/ko.
    _sept_part = [None]
    for _locale, _cau in (("vi", _CAU_A["vi"]), ("en", _CAU_A["en"]), ("ko", _CAU_A["ko"])):
        _tag = "a-" + _locale
        _code, _body = ask(_tag, _ds_plan(_A2, _cau, _locale), _locale, _cau)
        _calls = list(State.ds_calls)
        _mes = list(State.mes_calls)
        _rows = ((_body.get("planner_result") or {}).get("data") or [])
        _txt = _body.get("chat_text") or ""
        _pt = _parts(_txt)
        check(_tag + "-http", _code == 200, _code)
        check(_tag + "-two-service-calls", len(_calls) == 2, _calls)
        check(_tag + "-call-ranges-in-period-order", [_ranges_of(c) for c in _calls] == _A2,
              [_ranges_of(c) for c in _calls])
        check(_tag + "-mes-params-widened", _mes == _MES_A2, _mes)
        check(_tag + "-mes-params-superset-of-count-window",
              len(_mes) == 2 and all(_mes[i][0] <= _WIN_A2[i][0] and _mes[i][1] >= _WIN_A2[i][1] for i in range(2)), _mes)
        check(_tag + "-two-rows", len(_rows) == 2, _rows)
        check(_tag + "-row-june-count", (_rows[0].get("so_serial") if _rows else None) == 4, _rows)
        check(_tag + "-row-sept-count", (_rows[1].get("so_serial") if len(_rows) > 1 else None) == 5, _rows)
        check(_tag + "-two-parts", len(_pt) == 2, _pt)
        check(_tag + "-intent", (_body.get("intent") or {}).get("intent") == "query",
              _body.get("intent"))
        check(_tag + "-context-notes-the-pair",
              any(u.get("last_hai_ky") == [{"from": a, "to": b} for a, b in _A2] for u in State.upd),
              State.upd)
        check(_tag + "-difference-is-sept-minus-june",
              (_rows[1].get("so_serial") - _rows[0].get("so_serial")) == 1 if len(_rows) == 2 else False,
              _rows)
        if _locale == "vi":
            _sept_part[0] = _pt[1] if len(_pt) == 2 else None

    # (a2) REAL ticket PHIEU-THAT-E977B.json: STATE only, not pinned, not fixed.
    _phieu_path = os.path.join(HERE, "..", "..", "docs", "phien", "PHIEU-THAT-E977B.json")
    try:
        with open(_phieu_path, encoding="utf-8") as _f:
            _phieu = json.load(_f)
        _n_hk = sum(1 for _e in _phieu if isinstance((_e or {}).get("plan"), dict) and (_e.get("plan") or {}).get("hai_ky"))
        print("TRANG THAI phieu that E977B: %d muc, %d co plan.hai_ky (Oct vs Sept, mat thang 9)" % (len(_phieu), _n_hk))
    except Exception as _e_phieu:
        print("TRANG THAI phieu that E977B: khong doc duoc (%s)" % type(_e_phieu).__name__)

    # (b) 2 single-day periods (test_e967) -> byte as base.
    _CAU_D = "tram Final ngay 12 thang 10 nam 2026 so voi ngay 5 thang 10 nam 2026 dem bao nhieu serial?"
    _code, _body = ask("b-dem", _ds_plan(_D2, _CAU_D, "vi", day_frames=True), "vi", _CAU_D)
    _calls = list(State.ds_calls)
    _rows = ((_body.get("planner_result") or {}).get("data") or [])
    _txt = _body.get("chat_text") or ""
    _pt = _parts(_txt)
    check("b-dem-http", _code == 200, _code)
    check("b-dem-two-service-calls", len(_calls) == 2, _calls)
    check("b-dem-call-ranges-in-period-order", [_ranges_of(c) for c in _calls] == _D2,
          [_ranges_of(c) for c in _calls])
    check("b-dem-mes-fetches-in-day-order", list(State.mes_calls) ==
          [("2026-10-04", "2026-10-05"), ("2026-10-11", "2026-10-12")], State.mes_calls)
    check("b-dem-row-counts", [r.get("so_serial") for r in _rows] == [3, 5], _rows)
    check("b-dem-two-parts", len(_pt) == 2, _pt)

    # (c) 1 multi-day period (E977) -> byte as base: 1 call, Sept count,
    # same text as the Sept part of (a).
    _code, _body = ask("c-one", _ds_single_month("2026-09-01", "2026-09-30", _CAU_A["vi"], "vi"),
                      "vi", _CAU_A["vi"])
    _rows = ((_body.get("planner_result") or {}).get("data") or [])
    check("c-one-http", _code == 200, _code)
    check("c-one-service-call", len(State.ds_calls) == 1, State.ds_calls)
    check("c-one-mes-params", list(State.mes_calls) == [("2026-08-31", "2026-10-01")], State.mes_calls)
    check("c-one-sept-count", (_rows[0].get("so_serial") if _rows else None) == 5, _rows)
    check("c-one-text-is-sept-part", _parts(_body.get("chat_text") or "") == [_sept_part[0]],
          _parts(_body.get("chat_text") or ""))

    # (d) multi-day period + hour -> still asks back, byte as base.
    _code, _body = ask("d-hour", _ds_plan(_A2, _CAU_A["vi"], "vi", with_hour=True), "vi", _CAU_A["vi"])
    _txt = _body.get("chat_text") or ""
    _code_c, _body_c = ask("d-hour-ctrl", _ds_plan(None, _CAU_A["vi"], "vi"), "vi", _CAU_A["vi"])
    check("d-hour-http", _code == 200, _code)
    check("d-hour-one-service-call", len(State.ds_calls) == 1, State.ds_calls)
    check("d-hour-no-mes-fetch", list(State.mes_calls) == [], State.mes_calls)
    check("d-hour-answer-is-base-askback", _txt == (_body_c.get("chat_text") or ""), _txt)
    check("d-hour-intent-clarify", (_body.get("intent") or {}).get("intent") == "clarify",
          _body.get("intent"))

    # (e) one run fails (fake MES error on the June run) -> the other run
    # still answers, the failed part is the sentence June gets alone.
    State.fail_from = "2026-05-31"
    try:
        _code, _body = ask("e-fail", _ds_plan(_A2, _CAU_A["vi"], "vi"), "vi", _CAU_A["vi"])
    finally:
        State.fail_from = None
    _calls = list(State.ds_calls)
    _rows = ((_body.get("planner_result") or {}).get("data") or [])
    _pt = _parts(_body.get("chat_text") or "")
    State.fail_from = "2026-05-31"
    try:
        _code_c, _body_c = ask("e-fail-ctrl", _ds_single_month("2026-06-01", "2026-06-30", _CAU_A["vi"], "vi"),
                               "vi", _CAU_A["vi"])
    finally:
        State.fail_from = None
    check("e-fail-http", _code == 200, _code)
    check("e-fail-two-service-calls", len(_calls) == 2, _calls)
    check("e-fail-two-parts", len(_pt) == 2, _pt)
    _ctrl_pt = _parts(_body_c.get("chat_text") or "")
    check("e-fail-failed-part-is-june-alone", (_pt[0] if _pt else None) == (_ctrl_pt[0] if _ctrl_pt else None), _pt)
    check("e-fail-sept-part", (_pt[1] if len(_pt) == 2 else None) == _sept_part[0], _pt)
    check("e-fail-sept-row-only", [r.get("so_serial") for r in _rows] == [5], _rows)
finally:
    gio_vn.bay_gio = _ORIG_BAY_GIO

for _f in _FAILS:
    print("FAIL: " + _f)
print("Passed: %d/%d" % (_TOTAL[0] - len(_FAILS), _TOTAL[0]))
sys.exit(1 if _FAILS else 0)

