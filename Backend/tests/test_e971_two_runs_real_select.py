# -*- coding: utf-8 -*-
"""KHOAN-E971 (GS E971): two-period questions must run BOTH periods
before the multi-metric branch can swallow the turn.

Root cause (E966 probe): on /analyze with the REAL frame, che_do_khung()
always returns 'bat', so the multi-metric block runs first and executes
only the first period; the hai_ky branch below it is never reached.
test_e940_c2v3 passed only because its harness never set khung_luot.

This test drives the REAL select: groq_keys.chat_async answers with the
ticket JSON itself (real PHIEU-THAT-E966.json tickets for the real
questions; hand-written tickets only for the two-metric and future
cases), so select / kiem_khung / reconcile run for real and khung_luot
is set exactly as in production. Fake MES records every call's from/to;
0 real LLM / 0 real MES / 0 DB. Today is fixed at 2026-12-31.

  (a) questions 2 (vi) and 9 (en): 2 MES ranges in order, one table per
      run with that run's figure; the run group_by drop is asserted by
      the unit checks below (u-month / u-quarter / u-year), because the
      per-run parts channel is popped before the response (see NOTE);
  (b) hand-written 'output and defects Sep vs Jun 2026': each period
      runs its own multi-metric (both metric endpoints per period);
  (c) one run fails (MES down for June) / one period is in the future
      (Jan 2027): that run keeps its place as the sentence of asking
      that period alone (MES-unreachable / fixed future sentence), the
      other period still answers, and the future period never reaches
      the MES;
  (d) questions 0, 3, 7 ('and', contiguous) and a one-period question:
      byte as base (one MES range Jul 01..Aug 31 / one September run).

Run: python tests/test_e971_two_runs_real_select.py (from Backend).
Last line 'Passed: <dat>/<tong>'.
"""
import copy
import datetime as _dt
import io
import json
import os
import sys
import types as _types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(BACKEND, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e971", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e971", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
           "TRA_KHO_CHAT", "MES_FACTORY_API_CODES"):
    os.environ.pop(_k, None)

_CURRENT = {"ticket": None}
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True


async def _stub_chat_async(payload, timeout=None):
    if _CURRENT["ticket"] is None:
        raise RuntimeError("e971: no ticket set for this call")
    return {"choices": [{"message": {"content": json.dumps(_CURRENT["ticket"], ensure_ascii=False)}}]}


def _stub_chat_sync(payload, timeout=None):
    raise RuntimeError("e971: real Groq must not be called")


_stub.chat_async = _stub_chat_async
_stub.chat_sync = _stub_chat_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.dw import gio_vn as _gv  # noqa: E402
from app.planner import turn_record as _tr_e2e  # noqa: E402

_gv.hom_nay = lambda now=None: _dt.date(2026, 12, 31)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:400])

_PHIEU = json.load(open(os.path.join(ROOT, "docs", "phien", "PHIEU-THAT-E966.json"), encoding="utf-8"))
_TH = "th\u00e1ng"
_NM = "n\u0103m"
_A = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
_JUL_AUG = [("2026-07-01", "2026-08-31")]
_QTY = {"2026-06": 111, "2026-09": 222, "2026-07": 101, "2026-08": 202, "2027-01": 999}
_FAIL_FROM = set()
_CALLS = []


async def _fake_mes(method, url, *a, **kw):
    params = dict(kw.get("params") or {})
    _CALLS.append((str(url).split("?")[0], params))
    frm = str(params.get("from") or "")
    if any(frm.startswith(f) for f in _FAIL_FROM):
        raise httpx.TransportError("e971 fake MES down for " + frm)
    qty = _QTY.get(frm[:7], 0)
    row = {"lineCode": "L1", "lineName": "Line 1", "qty": qty, "goodQty": qty,
           "productionQty": qty, "actualQty": qty, "defectQty": qty // 10,
           "totalDefectQty": qty // 10, "defectCount": qty // 10,
           "date": frm, "productionDate": frm}
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [row], "totalPages": 1, "totalElements": 1}}), url=str(url))


class _CtxE2E:
    async def get_or_create_conversation(self, **kw): return None
    async def save_message(self, **kw): return None
    async def get_context(self, session_id): return {}
    async def update_context(self, *a, **kw): return None
    async def merge_context_with_request(self, session_id, request): return request
    async def extract_and_save_context(self, *a, **kw): return None
    async def recent_turns(self, *a, **kw): return []


async def _rong_e2e(**kw): return None
async def _pt_e2e(**kw): return "nhan xet gia"
async def _prior_e2e(session_id, token): return False


def _ranges_seen(calls):
    out = []
    for _u, p in calls:
        r = (p.get("from"), p.get("to"))
        if r[0] and r[1] and r not in out:
            out.append(r)
    return out


def _tables(body):
    return [b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


def _row_fig(r, key):
    return r.get(key) if isinstance(r, dict) else None


def _tab_qty(body):
    # The figure column of a table row: production rows carry
    # totalActualQty, defect rows totalDefectQty.
    out = []
    for t in _tables(body):
        for r in (t.get("rows") or []):
            v = _row_fig(r, "totalActualQty")
            if v is None:
                v = _row_fig(r, "totalDefectQty")
            if v is not None:
                out.append(v)
    return out


def _tab_defect(body):
    out = []
    for t in _tables(body):
        for r in (t.get("rows") or []):
            v = _row_fig(r, "totalDefectQty")
            if v is not None:
                out.append(v)
    return out


def _text_blocks(body):
    out = []
    for b in (body.get("blocks") or []):
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("content"), str):
            out.append(b["content"])
    return out


def _period_endpoints(calls):
    # (endpoint, from) pairs: one per metric run per period.
    out = set()
    for u, p in calls:
        if "/productionOrder/search" in u or "/process-defect/search-v2" in u:
            out.add((u.rsplit("/", 1)[-1], str(p.get("from"))))
    return out


def _ticket(cong, chi, chia, tg, y_dinh="so_sanh"):
    return {"loai_cau": "du_lieu", "cong_cu": cong, "chi_so": chi, "y_dinh": y_dinh,
            "nha_may": "TMS", "nha_may_nguyen_van": "TMS", "thoi_gian": tg,
            "doi_tuong": [], "pham_vi": [], "chia_theo": chia, "dims_mode": "",
            "detail": False, "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "chenh_ky", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [], "nguong": {"che_do": "", "nguyen_van": []},
            "chua_hieu": []}


def _tg_khoang(nguyen_van, tu, den):
    return {"kieu": "khoang", "nguyen_van": nguyen_van, "don_vi": "", "vi_tri": "",
            "ngay_tuan": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
            "thang_nguyen_van": "", "nam_nguyen_van": "", "chot": "", "bat_dau": "",
            "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": tu, "den_nguyen_van": den}


_TWO_METRIC = _ticket("san_luong", ["actual_production_qty", "defect_count"], ["month"],
                      _tg_khoang(_TH + " 9 so v\u1edbi " + _TH + " 6 " + _NM + " 2026",
                                 _TH + " 6 " + _NM + " 2026", _TH + " 9"))
_TWO_METRIC_Q = "s\u1ea3n l\u01b0\u1ee3ng v\u00e0 l\u1ed7i " + _TH + " 9 so v\u1edbi " + _TH + " 6 " + _NM + " 2026"
_FUTURE = _ticket("san_luong", ["actual_production_qty"], ["month"],
                   _tg_khoang(_TH + " 9 so v\u1edbi " + _TH + " 1 " + _NM + " 2027",
                              _TH + " 1 " + _NM + " 2027", _TH + " 9"))
_FUTURE_Q = "s\u1ea3n l\u01b0\u1ee3ng " + _TH + " 9 so v\u1edbi " + _TH + " 1 " + _NM + " 2027"
_ONE = _ticket("san_luong", ["actual_production_qty"], [],
               {"kieu": "ngay_ten", "nguyen_van": _TH + " 9 " + _NM + " 2026", "don_vi": "",
                "vi_tri": "", "ngay_tuan": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                "thang_nguyen_van": _TH + " 9 " + _NM + " 2026", "nam_nguyen_van": "",
                "chot": "", "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "", "tu_nguyen_van": "",
                "den_nguyen_van": ""}, y_dinh="")
_ONE_Q = "s\u1ea3n l\u01b0\u1ee3ng " + _TH + " 9 " + _NM + " 2026 nh\u00e0 m\u00e1y TMS"

_n = [0]


def _ask(client, question, ticket, locale, fail_from=()):
    _CURRENT["ticket"] = copy.deepcopy(ticket)
    _CALLS.clear()
    _FAIL_FROM.clear()
    _FAIL_FROM.update(fail_from)
    _n[0] += 1
    r = goi_analyze(client, "/analyze", json={"input": question, "context": {"locale": locale, "factoryCode": "TMS", "mesToken": "TOK-USER-e971"}, "session_id": "e971-%d" % _n[0]}, headers={"Authorization": "Bearer khoa-thu-e971"})
    try:
        body = r.json()
    except Exception:
        body = {}
    if os.environ.get("E971_DUMP_CALLS"):
        print("CALLS", question[:40], [(u, p) for u, p in _CALLS])
    if os.environ.get("E971_DUMP_BODY"):
        print("BODY", question[:40], json.dumps({"chat": body.get("chat_text"), "count": (body.get("planner_result") or {}).get("count"), "blocks": [(b.get("type"), (b.get("content") or b.get("rows") or "") if isinstance(b, dict) else "") for b in (body.get("blocks") or [])]}, ensure_ascii=False)[:3000])
    return r.status_code, body, list(_CALLS)


_REAL = {"select": None, "req": None, "ctx": None, "record": None, "route": None, "analysis": None, "prior": None}
try:
    from app.planner import tool_selector as _ts_real  # noqa: E402
    _REAL["select"] = _ts_real.select
    _REAL["req"] = mes_gateway.request
    _REAL["ctx"] = appmod.context_manager
    _REAL["record"] = history.record_exchange
    _REAL["route"] = llm_router.route_llm
    _REAL["analysis"] = synthesis.generate_analysis
    _REAL["prior"] = _tr_e2e.has_prior_table
    mes_gateway.request = _fake_mes
    appmod.context_manager = _CtxE2E()
    history.record_exchange = _rong_e2e
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    synthesis.generate_analysis = _pt_e2e
    _tr_e2e.has_prior_table = _prior_e2e
    _CLIENT = TestClient(appmod.app, raise_server_exceptions=False)

    # (a) real questions 2 (vi) and 9 (en): two runs, right ranges, both figures.
    for _idx, _loc in ((2, "vi"), (9, "en")):
        _e = _PHIEU[_idx]
        _st, _body, _calls = _ask(_CLIENT, _e["question"], _e["ticket"], _loc)
        _nm = "a-%d" % _idx
        check(_nm + ": HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
        check(_nm + ": fake MES called with the 2 periods in order", _ranges_seen(_calls) == _A, _ranges_seen(_calls))
        check(_nm + ": both runs rows in the answer", (_body.get("planner_result") or {}).get("count") == 2, (_body.get("planner_result") or {}).get("count"))
        _tabs = _tables(_body)
        _figs = [111.0, 222.0] if _idx == 2 else [11.0, 22.0]
        check(_nm + ": one table per run, June figure then September figure",
              len(_tabs) == 2 and [(_row_fig((t.get("rows") or [{}])[0], "totalActualQty") if _row_fig((t.get("rows") or [{}])[0], "totalActualQty") is not None else _row_fig((t.get("rows") or [{}])[0], "totalDefectQty")) for t in _tabs] == _figs,
              [(_row_fig((t.get("rows") or [{}])[0], "totalActualQty") if _row_fig((t.get("rows") or [{}])[0], "totalActualQty") is not None else _row_fig((t.get("rows") or [{}])[0], "totalDefectQty")) for t in _tabs] if _tabs else _tabs)
        check(_nm + ": tables carry both periods figures", _tab_qty(_body) == _figs, _tab_qty(_body))
        # NOTE: the per-run group_by drop is asserted by the unit checks
        # below (u-month / u-quarter / u-year): the per-run parts channel
        # (_multi_parts) is popped in _analyze_chinh before the response,
        # so the final body carries the effect (one table per run), not
        # the run plans themselves.

    # (b) two metrics: each period runs its own multi-metric.
    _st, _body, _calls = _ask(_CLIENT, _TWO_METRIC_Q, _TWO_METRIC, "vi")
    check("b: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
    check("b: both periods reached", _ranges_seen(_calls) == _A, _ranges_seen(_calls))
    check("b: 4 rows counted (2 metrics x 2 periods)", (_body.get("planner_result") or {}).get("count") == 4, (_body.get("planner_result") or {}).get("count"))
    check("b: tables carry both periods figures", _tab_qty(_body) == [111.0, 11.0, 222.0, 22.0], _tab_qty(_body))
    check("b: tables carry both periods defect figures", _tab_defect(_body) == [11.0, 11.0, 22.0, 22.0], _tab_defect(_body))
    check("b: each period ran both metric endpoints", _period_endpoints(_calls) == {("search", "2026-06-01"), ("search-v2", "2026-06-01"), ("search", "2026-09-01"), ("search-v2", "2026-09-01")}, _period_endpoints(_calls))

    # (c1) MES down for June: the June run keeps its place as the
    # MES-unreachable text block, September still answers fully.
    _st, _body, _calls = _ask(_CLIENT, _PHIEU[2]["question"], _PHIEU[2]["ticket"], "vi", fail_from=("2026-06",))
    check("c1: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
    check("c1: June MES attempt recorded", any(str(p.get("from", "")).startswith("2026-06") for _u, p in _calls), _ranges_seen(_calls))
    check("c1: June failure is the MES-unreachable text block", any("Kh\u00f4ng k\u1ebft n\u1ed1i \u0111\u01b0\u1ee3c t\u1edbi h\u1ec7 th\u1ed1ng MES" in t for t in _text_blocks(_body)), _text_blocks(_body))
    check("c1: only September rows counted", (_body.get("planner_result") or {}).get("count") == 1, (_body.get("planner_result") or {}).get("count"))
    check("c1: September table carries 222", _tab_qty(_body) == [222.0], _tab_qty(_body))

    # (c2) future period: September answers, January 2027 keeps its place
    # as the fixed future sentence, MES never sees 2027.
    _st, _body, _calls = _ask(_CLIENT, _FUTURE_Q, _FUTURE, "vi")
    check("c2: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
    check("c2: MES never called for 2027", not any(str(p.get("from", "")).startswith("2027") for _u, p in _calls), _ranges_seen(_calls))
    check("c2: future run is the fixed future sentence naming 2027",
          any("2027" in t and "ch\u01b0a t\u1edbi" in t for t in _text_blocks(_body)), _text_blocks(_body))
    check("c2: only September rows counted", (_body.get("planner_result") or {}).get("count") == 1, (_body.get("planner_result") or {}).get("count"))
    check("c2: September table carries 222", _tab_qty(_body) == [222.0], _tab_qty(_body))

    # (d) contiguous 'and' questions 0, 3, 7 and a one-period question: byte as base.
    for _idx, _loc in ((0, "vi"), (3, "vi"), (7, "en")):
        _e = _PHIEU[_idx]
        _st, _body, _calls = _ask(_CLIENT, _e["question"], _e["ticket"], _loc)
        _nm = "d-%d" % _idx
        check(_nm + ": HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
        check(_nm + ": one MES range Jul 01..Aug 31", _ranges_seen(_calls) == _JUL_AUG, _ranges_seen(_calls))
        # ung19 merge (S2): E970 (M3, H34) splits a listed contiguous
        # month pair by month on the same tree -> one row per month.
        check(_nm + ": one row per month (E970 H34)", (_body.get("planner_result") or {}).get("count") == 2, (_body.get("planner_result") or {}).get("count"))
        if os.environ.get("E971_RECORD_BASELINE"):
            print("BASELINE", _idx, json.dumps({"chat": _body.get("chat_text"), "count": (_body.get("planner_result") or {}).get("count"), "blocks": _body.get("blocks")}, ensure_ascii=False))
    _st, _body, _calls = _ask(_CLIENT, _ONE_Q, _ONE, "vi")
    check("d-1ky: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
    check("d-1ky: one MES range September", _ranges_seen(_calls) == [("2026-09-01", "2026-09-30")], _ranges_seen(_calls))
    check("d-1ky: September table carries 222", _tab_qty(_body) == [222.0], _tab_qty(_body))
    if os.environ.get("E971_RECORD_BASELINE"):
        print("BASELINE", "1ky", json.dumps({"chat": _body.get("chat_text"), "count": (_body.get("planner_result") or {}).get("count"), "blocks": _body.get("blocks")}, ensure_ascii=False))

    # (2) unit checks on hai_ky_single_plan: the redundant dimension drops, others stay.
    _base_plan = {"kind": "data", "tool": "san_luong", "entity": "production",
                  "args": {"factory": "TMS", "group_by": ["month", "line"]},
                  "khung": {"chi_so": ["actual_production_qty"], "chieu": ["month", "line"]},
                  "hai_ky": [{"from": "2026-06-01", "to": "2026-06-30"}, {"from": "2026-09-01", "to": "2026-09-30"}]}
    _s0 = appmod.hai_ky_single_plan(_base_plan, {"from": "2026-06-01", "to": "2026-06-30"})
    check("u-month: month drops, line stays", _s0["args"].get("group_by") == ["line"] and _s0["khung"].get("chieu") == ["line"], (_s0["args"], _s0["khung"]))
    _q = dict(_base_plan, args={"factory": "TMS", "group_by": ["quarter", "line"]}, khung={"chi_so": ["oee"], "chieu": ["quarter", "line"]})
    _sq = appmod.hai_ky_single_plan(_q, {"from": "2026-07-01", "to": "2026-09-30"})
    check("u-quarter: quarter drops, line stays", _sq["args"].get("group_by") == ["line"] and _sq["khung"].get("chieu") == ["line"], (_sq["args"], _sq["khung"]))
    _y = dict(_base_plan, args={"factory": "TMS", "group_by": ["year", "line"]}, khung={"chi_so": ["oee"], "chieu": ["year", "line"]})
    _sy = appmod.hai_ky_single_plan(_y, {"from": "2026-01-01", "to": "2026-12-31"})
    check("u-year: year drops, line stays", _sy["args"].get("group_by") == ["line"] and _sy["khung"].get("chieu") == ["line"], (_sy["args"], _sy["khung"]))
    _w = dict(_base_plan, args={"factory": "TMS", "group_by": ["month", "line"]}, khung={"chi_so": ["actual_production_qty"], "chieu": ["month", "line"]})
    _sw = appmod.hai_ky_single_plan(_w, {"from": "2026-06-01", "to": "2026-06-07"})
    check("u-week: non-unit range keeps group_by", _sw["args"].get("group_by") == ["month", "line"], _sw["args"])
finally:
    mes_gateway.request = _REAL["req"]
    appmod.context_manager = _REAL["ctx"]
    history.record_exchange = _REAL["record"]
    llm_router.route_llm = _REAL["route"]
    synthesis.generate_analysis = _REAL["analysis"]
    _tr_e2e.has_prior_table = _REAL["prior"]

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
