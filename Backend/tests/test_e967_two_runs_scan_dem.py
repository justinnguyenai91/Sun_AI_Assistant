# -*- coding: utf-8 -*-
"""E967: hai_ky two-run for the scan_count and dem_serial fast branches.

GS E967: a question comparing two NON-contiguous periods runs BOTH periods
through the same service call a one-period question uses, once per element.
The generic tools already do that via plan['hai_ky'] in app.py, but the
scan_count and dem_serial branches branch off before the hai_ky gate, so
two-period questions for these tools asked the period back. This test
runs the REAL /analyze path (fake selector plan, fake warehouse / MES,
0 LLM / 0 MES / 0 DB) and pins, vi/en/ko:

  (a) scan_count 'thang 9 so voi thang 6 nam 2026': 2 service calls with
      the right periods in order, answer has both periods' numbers;
  (b) dem_serial pair of 2 single days: 2 runs, right days, right counts;
  (c) dem_serial multi-day pair: byte as base (one call, ask-back);
  (d) one run fails (scan warehouse down / dem future day): that run's
      part is the sentence when the period is asked alone, the other
      run still answers;
  (e) both runs fail: answer is the first period asked alone;
  (f) single-period scan_count / dem_serial: byte as base (1 call, same
      text as the matching single run of the pair).

Checks are on numbers / fields / call ranges only, never on the verbatim
answer text except where a check IS the byte-equality of two answers.

Run: python tests/test_e967_two_runs_scan_dem.py (from Backend).
Last line 'Passed: <dat>/<tong>'.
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

USER_TOK = "tok-e967-Nguoi-Hoi"
API_KEY = "khoa-thu-e967"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084",
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
       "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
       "MES_FACTORY_BASE_URLS": json.dumps(BASES),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e967", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e967:x@127.0.0.1:1/khong_co"}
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
        raise RuntimeError("e967: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e967: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    sys.modules["app.ai.groq_keys"] = _stub

from datetime import date as _date, datetime as _dt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import eq_raw_api  # noqa: E402
from app.adapters import mes_catalog  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.adapters import scan_count_service as scs  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as ktl, llm_router, synthesis  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as _tr  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want, show=None):
    # Boolean checks pass want=True and the examined value as show, so a
    # passing condition is never recorded as a failure.
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r%s" % (name, got, want, (" show %r" % (show,)) if show is not None else ""))


_HN = _date(2026, 12, 31)
_FIXED_NOW = _dt(2026, 12, 31, 10, 0, tzinfo=gio_vn.VN)
_ORIG_BAY_GIO = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)
gio_vn.hom_nay = lambda now=None: _HN
SNAP = _HN.replace(day=1)

# --- hand-written KG index + readers (mirror test_e794_scan_khung) -----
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

_IDX_MODE = {"fail": "never"}  # never | first | always
_IDX_FAILED = [False]


async def fake_index(factory):
    if _IDX_MODE["fail"] == "always" or (_IDX_MODE["fail"] == "first" and not _IDX_FAILED[0]):
        _IDX_FAILED[0] = True
        raise dw_reader.DwUnavailable("e967: fake warehouse down")
    return INDEX


def counted(serials, cutoff):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": cutoff, "snapshot": "x"}


async def fake_scan_all(factory, codes, a, b):
    return counted(111 if a.month == 6 else 222, b)


async def fake_raw(factory, ids, a, b):
    return counted(11 if a.month == 6 else 22, b)


async def fake_eq_api(factory, ids, a, b):
    return {"serials": 20, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0}


async def fake_snap(code):
    return SNAP


# dem_serial: one fake MES fetch per day; the day is params['to'].
_DEM_COUNTS = {"2026-10-05": 3, "2026-10-12": 5}


class FakeOee:
    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        return None

    async def _fetch_all(self, factory, path, params, token=None):
        if str(path) != oee_service.SCAN_PATH:
            return []
        _to = str((params or {}).get("to") or "")
        State.mes_calls.append(((params or {}).get("from"), _to))
        _n = _DEM_COUNTS.get(_to, 0)
        return [{"serialNo": "S-%s-%d" % (_to, i), "serialQty": 1,
                 "productionTime": "%sT03:00:00.000Z" % _to} for i in range(_n)]


async def fake_cong_doan(fac_api, ma_may):
    return {"process_id": 10, "so_may": 1}


class State:
    sel = None
    scan_calls = []
    scan_outs = []
    ds_calls = []
    ds_outs = []
    mes_calls = []
    upd = []
    saved = {}


async def fake_select(user_input, ctx, locale="vi"):
    return copy.deepcopy(State.sel)


REAL_SC_CHAY = scs.chay
REAL_DS_CHAY = dss.chay


async def spy_sc(plan):
    State.scan_calls.append(copy.deepcopy(plan))
    out = await REAL_SC_CHAY(plan)
    State.scan_outs.append(copy.deepcopy(out))
    return out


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
    raise RuntimeError("e967: real MES must not be called")


async def fake_chat_async(payload, timeout=None):
    raise RuntimeError("e967: real Groq must not be called")


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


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
        "kg_index": dw_reader.kg_index, "scan_all": dw_reader.scan_all_serials,
        "raw": dw_reader.raw_serials, "eq_api": eq_raw_api.fetch_raw_serials,
        "cong_doan": dss._cong_doan, "note": _tr.note_context_updates,
        "lookup": mes_catalog.MesCatalogAdapter.lookup_code}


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
    scs.chay = spy_sc
    dss.chay = spy_ds
    dss._cong_doan = fake_cong_doan
    dw_reader.kg_index = fake_index
    dw_reader.scan_all_serials = fake_scan_all
    dw_reader.raw_serials = fake_raw
    eq_raw_api.fetch_raw_serials = fake_eq_api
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
    scs.chay = REAL_SC_CHAY
    dss.chay = REAL_DS_CHAY
    dss._cong_doan = REAL["cong_doan"]
    dw_reader.kg_index = REAL["kg_index"]
    dw_reader.scan_all_serials = REAL["scan_all"]
    dw_reader.raw_serials = REAL["raw"]
    eq_raw_api.fetch_raw_serials = REAL["eq_api"]
    _tr.note_context_updates = REAL["note"]


def ask(name, plan, locale, question):
    State.sel = plan
    State.scan_calls = []
    State.scan_outs = []
    State.ds_calls = []
    State.ds_outs = []
    State.mes_calls = []
    State.upd = []
    State.saved = {}
    install()
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ctx = {"locale": locale, "session_id": "e967-" + name,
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


def _ticket(tool, chi_so, tg):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": chi_so, "thoi_gian": tg}


def _kiem(tool, cau, khung):
    return kiem_khung({"loai_cau": "du_lieu", "tool": tool, "args": None,
                       "missing": [], "khung": copy.deepcopy(khung)}, cau, {})


def _plan(tool, entity, cau, khung):
    plan = {"kind": "data", "tool": tool, "entity": entity, "args": {},
            "khung": copy.deepcopy(khung)}
    plan = ts.reconcile_with_text(plan, cau, {})
    plan["args"]["factory"] = "FAC01"
    return plan


def _ranges(plan):
    hk = plan.get("hai_ky") if isinstance(plan, dict) else None
    return [(r.get("from"), r.get("to")) for r in hk] if isinstance(hk, list) else None


def _parts(text):
    # A dem_serial answer with rows carries one leading title line
    # ('**So serial** <dot> FAC01 (Cloud/Test) <dot> <day>') separated
    # from the first run text by a blank line; it is the answer's title,
    # not a run part, so it is dropped. Scan answers have no title line.
    _ps = str(text or "").split("\n\n")
    if _ps and _ps[0].startswith("**") and "(Cloud/Test)" in _ps[0]:
        _ps = _ps[1:]
    return _ps


_THANG = "th\u00e1ng"
_NAM = "n\u0103m"
_A = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
_D2 = [("2026-10-05", "2026-10-05"), ("2026-10-12", "2026-10-12")]

# --- frame chain: to_legacy_obj -> kiem_khung -> reconcile --------------
_FRAME_CASES = (
    ("frame scan vi", "scan_count", ["so_luot_quet"],
     "tr\u1ea1m Final " + _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM + " 2026",
     {"kieu": "khoang", "nguyen_van": _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM + " 2026",
      "tu_nguyen_van": _THANG + " 6 " + _NAM + " 2026", "den_nguyen_van": _THANG + " 9"}, _A),
    ("frame scan en", "scan_count", ["so_luot_quet"], "Final station September versus June 2026",
     {"kieu": "khoang", "nguyen_van": "September versus June 2026",
      "tu_nguyen_van": "June 2026", "den_nguyen_van": "September"}, _A),
    # No ko frame case: the adapter builds no hai_ky for Korean month
    # pairs (probed: '2026\ub144 6\uc6d4\uacfc 9\uc6d4' and '2026\ub144
    # 9\uc6d4\uacfc 6\uc6d4' both give null), so the ko frame chain is out
    # of this round's scope; ko is still covered e2e below on a hand-built
    # plan through the real /analyze path. The dem days question states
    # both days in full: with the shorthand 'ng\u00e0y 12 so v\u1edbi
    # ng\u00e0y 5 ...' the second element's full form is not a substring
    # of the question, so kiem_khung_thoi_gian answers khong_ro for it
    # and the pair is dropped (base behaviour of hieu_cau, not this round).
    ("frame dem days vi", "dem_serial", ["so_serial"],
     "tr\u1ea1m Final ng\u00e0y 12 " + _THANG + " 10 " + _NAM + " 2026 so v\u1edbi ng\u00e0y 5 " + _THANG + " 10 " + _NAM + " 2026",
     {"kieu": "khoang", "nguyen_van": "ng\u00e0y 12 " + _THANG + " 10 " + _NAM + " 2026 so v\u1edbi ng\u00e0y 5 " + _THANG + " 10 " + _NAM + " 2026",
      "tu_nguyen_van": "ng\u00e0y 5 " + _THANG + " 10 " + _NAM + " 2026",
      "den_nguyen_van": "ng\u00e0y 12 " + _THANG + " 10 " + _NAM + " 2026"}, _D2),
)
for _name, _tool, _chi, _cau, _tg, _want in _FRAME_CASES:
    _leg = ta.to_legacy_obj(copy.deepcopy(_ticket(_tool, _chi, _tg)), question=_cau)
    _kh = _leg.get("khung") or {}
    check(_name + ": adapter builds hai_ky (premise)",
          isinstance(_kh.get("hai_ky"), list) and len(_kh["hai_ky"]) == 2, True, _kh.get("hai_ky"))
    _kk = _kiem(_tool, _cau, _kh)
    check(_name + ": kiem_khung carries hai_ky",
          isinstance(_kk, dict) and _kk.get("hai_ky") == _kh.get("hai_ky"), True, (_kk or {}).get("hai_ky"))
    _p = _plan(_tool, "scan_count" if _tool == "scan_count" else "serial_count", _cau, _kk)
    check(_name + ": reconcile gives plan hai_ky with the 2 hand-written ranges",
          _ranges(_p) == _want, True, _ranges(_p))


# --- scan_count e2e ------------------------------------------------------
_CAU_SC_VI = ("tr\u1ea1m Final " + _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM
              + " 2026 c\u00f3 bao nhi\u00eau serial qu\u00e9t qua?")
_CAU_SC_EN = "How many serials were scanned at the Final station in September versus June 2026?"
_CAU_SC_KO = "2026\ub144 6\uc6d4\uacfc 9\uc6d4 Final \uc5ed\uc5d0\uc11c \uc2a4\uce94\ub41c \uc2dc\ub9ac\uc5bc \uc218\ub294?"


def _scan_plan(hai_ky):
    plan = {"kind": "data", "tool": "scan_count", "entity": "scan_count",
            "args": {"factory": "FAC01", "node_code": "WS1"},
            "khung": {"chi_so": ["so_luot_quet"],
                      "thoi_gian": {"kieu": "khong_ro", "nguyen_van": _CAU_SC_VI},
                      "doi_tuong": [{"nguyen_van": "Final", "loai": "tram"}]}}
    if hai_ky is not None:
        plan["hai_ky"] = [{"from": a, "to": b} for a, b in hai_ky]
    return plan


def _scan_single(a, b):
    plan = _scan_plan(None)
    plan["args"]["from"] = a
    plan["args"]["to"] = b
    plan["khung"]["thoi_gian"] = {"kieu": "ky_lich", "from": a, "to": b}
    return plan


_scan_june_text = [None]
for _locale, _cau in (("vi", _CAU_SC_VI), ("en", _CAU_SC_EN), ("ko", _CAU_SC_KO)):
    _tag = "a-scan-" + _locale
    _code, _body = ask(_tag, _scan_plan(_A), _locale, _cau)
    _calls = list(State.scan_calls)
    _outs = list(State.scan_outs)
    _txt = _body.get("chat_text") or ""
    _pt = _parts(_txt)
    check(_tag + "-http", _code, 200)
    check(_tag + "-two-service-calls", len(_calls), 2)
    check(_tag + "-call-ranges-in-period-order", [_ranges_of(c) for c in _calls], _A)
    check(_tag + "-june-source1", ((_outs[0].get("result") or {}).get("source1") or {}).get("serials"), 111)
    check(_tag + "-sept-source1", ((_outs[1].get("result") or {}).get("source1") or {}).get("serials"), 222)
    check(_tag + "-two-parts", len(_pt), 2)
    check(_tag + "-june-part-has-111", "111" in _pt[0], True, _pt[0][:120])
    check(_tag + "-sept-part-has-222", "222" in _pt[1], True, _pt[1][:120])
    check(_tag + "-june-part-period", "01/06/2026" in _pt[0], True, _pt[0][:120])
    check(_tag + "-sept-part-period", "01/09/2026" in _pt[1], True, _pt[1][:120])
    check(_tag + "-intent", (_body.get("intent") or {}).get("intent"), "query")
    check(_tag + "-context-notes-the-pair",
          any(u.get("last_hai_ky") == [{"from": a, "to": b} for a, b in _A] for u in State.upd), True, State.upd)
    if _locale == "vi":
        _scan_june_text[0] = _pt[0]

# (d) scan: the June run fails (warehouse down on the first index call);
# its part is the sentence June asked alone gives, September still answers.
_IDX_MODE["fail"] = "first"
_IDX_FAILED[0] = False
_code, _body = ask("d-scan", _scan_plan(_A), "vi", _CAU_SC_VI)
_d_calls = list(State.scan_calls)
_d_pt = _parts(_body.get("chat_text") or "")
_IDX_MODE["fail"] = "first"
_IDX_FAILED[0] = False
_code_c, _body_c = ask("d-scan-ctrl", _scan_single("2026-06-01", "2026-06-30"), "vi", _CAU_SC_VI)
_IDX_MODE["fail"] = "never"
check("d-scan-http", _code, 200)
check("d-scan-two-service-calls", len(_d_calls), 2)
check("d-scan-two-parts", len(_d_pt), 2)
check("d-scan-failed-part-is-june-alone", _d_pt[0], _body_c.get("chat_text"))
check("d-scan-other-run-answers", "222" in _d_pt[1], True, _d_pt[1][:120])

# (e) scan: both runs fail (warehouse down); answer is June asked alone.
_IDX_MODE["fail"] = "always"
_code, _body = ask("e-scan", _scan_plan(_A), "vi", _CAU_SC_VI)
_e_calls = list(State.scan_calls)
_e_txt = _body.get("chat_text") or ""
_code_c, _body_c = ask("e-scan-ctrl", _scan_single("2026-06-01", "2026-06-30"), "vi", _CAU_SC_VI)
_IDX_MODE["fail"] = "never"
check("e-scan-http", _code, 200)
check("e-scan-two-service-calls", len(_e_calls), 2)
check("e-scan-answer-is-first-period-alone", _e_txt, _body_c.get("chat_text"))
check("e-scan-one-part", len(_parts(_e_txt)), 1)

# (f) scan: a single-period question is byte as base (1 call, June text).
_code, _body = ask("f-scan", _scan_single("2026-06-01", "2026-06-30"), "vi", _CAU_SC_VI)
_f_txt = _body.get("chat_text") or ""
check("f-scan-http", _code, 200)
check("f-scan-one-service-call", len(State.scan_calls), 1)
check("f-scan-text-is-june-part", _f_txt, _scan_june_text[0])
check("f-scan-no-september", "222" in _f_txt, False)


# --- dem_serial e2e ------------------------------------------------------
_CAU_DS_VI = "tram Final ngay 12 thang 10 nam 2026 so voi ngay 5 thang 10 nam 2026 dem bao nhieu serial?"
_CAU_DS_EN = "How many serials did the Final station count on 12 October versus 5 October 2026?"
_CAU_DS_KO = "Final \uc5ed 2026\ub144 10\uc6d4 5\uc77c\uacfc 12\uc77c \uc2dc\ub9ac\uc5bc \uc218\ub294?"


def _day_frame(a):
    # The ticket's own ngay_ten element frame for one day, as the adapter
    # builds it (probe: doi_moc resolves it to the day, khung_tu_phieu
    # gives the whole day 00:00-23:59). A bare ky_lich {from, to} frame
    # does NOT resolve in _dss (doi_moc answers ky_lich_la).
    _y, _m, _d = (int(x) for x in str(a).split("-"))
    _s = "ngay %d thang %d nam %d" % (_d, _m, _y)
    return {"kieu": "ngay_ten", "nguyen_van": _s, "ngay_nguyen_van": _s}


def _ds_plan(hai_ky, cau=None):
    plan = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": {"factory": "FAC01"},
            "khung": {"chi_so": ["so_serial"],
                      "thoi_gian": {"kieu": "khong_ro", "nguyen_van": cau or _CAU_DS_VI},
                      "doi_tuong": [{"nguyen_van": "Final", "loai": "tram"}]}}
    if hai_ky is not None:
        plan["hai_ky"] = [{"from": a, "to": b} for a, b in hai_ky]
        if all(a == b for a, b in hai_ky):
            plan["khung"]["hai_ky"] = [_day_frame(a) for a, b in hai_ky]
    return plan


def _ds_single(a, b, cau=None):
    # A single day asked alone: the ticket's ngay_ten frame, no from/to.
    plan = _ds_plan(None, cau)
    plan["khung"]["thoi_gian"] = _day_frame(a)
    return plan


_dem_d1_text = [None]
for _locale, _cau in (("vi", _CAU_DS_VI), ("en", _CAU_DS_EN), ("ko", _CAU_DS_KO)):
    _tag = "b-dem-" + _locale
    _code, _body = ask(_tag, _ds_plan(_D2, _cau), _locale, _cau)
    _calls = list(State.ds_calls)
    _rows = ((_body.get("planner_result") or {}).get("data") or [])
    _txt = _body.get("chat_text") or ""
    _pt = _parts(_txt)
    check(_tag + "-http", _code, 200)
    check(_tag + "-two-service-calls", len(_calls), 2)
    check(_tag + "-call-ranges-in-period-order", [_ranges_of(c) for c in _calls], _D2)
    check(_tag + "-mes-fetches-in-day-order", list(State.mes_calls),
          [("2026-10-04", "2026-10-05"), ("2026-10-11", "2026-10-12")])
    check(_tag + "-two-rows", len(_rows), 2)
    check(_tag + "-row1-day-count", (_rows[0].get("ngay"), _rows[0].get("so_serial")), ("2026-10-05", 3))
    check(_tag + "-row2-day-count", (_rows[1].get("ngay"), _rows[1].get("so_serial")), ("2026-10-12", 5))
    check(_tag + "-two-parts", len(_pt), 2)
    check(_tag + "-intent", (_body.get("intent") or {}).get("intent"), "query")
    check(_tag + "-context-notes-the-pair",
          any(u.get("last_hai_ky") == [{"from": a, "to": b} for a, b in _D2] for u in State.upd), True, State.upd)
    if _locale == "vi":
        _dem_d1_text[0] = _pt[0]

# (c) dem: a multi-day pair is byte as base (one call, ask-back, no MES).
_code, _body = ask("c-dem", _ds_plan(_A, _CAU_DS_VI), "vi", _CAU_DS_VI)
_c_calls = list(State.ds_calls)
_c_mes = list(State.mes_calls)
_c_txt = _body.get("chat_text") or ""
_code_c, _body_c = ask("c-dem-ctrl", _ds_plan(None, _CAU_DS_VI), "vi", _CAU_DS_VI)
check("c-dem-http", _code, 200)
check("c-dem-one-service-call", len(_c_calls), 1)
check("c-dem-no-single-day-split", _ranges_of(_c_calls[0]) if _c_calls else None, (None, None))
check("c-dem-no-mes-fetch", _c_mes, [])
check("c-dem-answer-is-base-askback", _c_txt, _body_c.get("chat_text"))
check("c-dem-intent-clarify", (_body.get("intent") or {}).get("intent"), "clarify")

# (d) dem: the second day is in the future (2027-01-05, today is 2026-12-31);
# its part is the sentence that day asked alone gives, the first day answers.
_DF = [("2026-10-05", "2026-10-05"), ("2027-01-05", "2027-01-05")]
_code, _body = ask("d-dem", _ds_plan(_DF, _CAU_DS_VI), "vi", _CAU_DS_VI)
_d_calls = list(State.ds_calls)
_d_mes = list(State.mes_calls)
_d_rows = ((_body.get("planner_result") or {}).get("data") or [])
_d_pt = _parts(_body.get("chat_text") or "")
_code_c, _body_c = ask("d-dem-ctrl", _ds_single("2027-01-05", "2027-01-05", _CAU_DS_VI), "vi", _CAU_DS_VI)
check("d-dem-http", _code, 200)
check("d-dem-two-service-calls", len(_d_calls), 2)
check("d-dem-two-parts", len(_d_pt), 2)
check("d-dem-failed-part-is-future-day-alone", _d_pt[1], _body_c.get("chat_text"))
check("d-dem-first-day-row", len(_d_rows), 1)
check("d-dem-first-day-count", (_d_rows[0].get("ngay"), _d_rows[0].get("so_serial")) if _d_rows else None, ("2026-10-05", 3))
check("d-dem-mes-only-for-first-day", _d_mes, [("2026-10-04", "2026-10-05")])

# (e) dem: both days are in the future; answer is the first day asked alone.
_DE = [("2027-01-05", "2027-01-05"), ("2027-01-12", "2027-01-12")]
_code, _body = ask("e-dem", _ds_plan(_DE, _CAU_DS_VI), "vi", _CAU_DS_VI)
_e_calls = list(State.ds_calls)
_e_txt = _body.get("chat_text") or ""
_e_rows = ((_body.get("planner_result") or {}).get("data") or [])
_code_c, _body_c = ask("e-dem-ctrl", _ds_single("2027-01-05", "2027-01-05", _CAU_DS_VI), "vi", _CAU_DS_VI)
check("e-dem-http", _code, 200)
check("e-dem-two-service-calls", len(_e_calls), 2)
check("e-dem-answer-is-first-day-alone", _e_txt, _body_c.get("chat_text"))
check("e-dem-one-part", len(_parts(_e_txt)), 1)
check("e-dem-no-rows", len(_e_rows), 0)

# (f) dem: a single-period question is byte as base (1 call, day-1 text).
_code, _body = ask("f-dem", _ds_single("2026-10-05", "2026-10-05", _CAU_DS_VI), "vi", _CAU_DS_VI)
_f_txt = _body.get("chat_text") or ""
_f_rows = ((_body.get("planner_result") or {}).get("data") or [])
check("f-dem-http", _code, 200)
check("f-dem-one-service-call", len(State.ds_calls), 1)
check("f-dem-text-is-day1-part", _parts(_f_txt), [_dem_d1_text[0]])
check("f-dem-row-count", (_f_rows[0].get("ngay"), _f_rows[0].get("so_serial")) if _f_rows else None, ("2026-10-05", 3))

for _f in FAILS:
    print("FAIL: " + _f)
print("Passed: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(1 if FAILS else 0)
