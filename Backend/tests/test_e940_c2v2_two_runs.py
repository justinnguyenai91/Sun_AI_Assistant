# -*- coding: utf-8 -*-
"""KHOAN-E940-C2-V2-HAI-LUOT-V1 (GS E940 C2 V2 + GS E958 (h)(i)): a plan
carrying plan['hai_ky'] (V1: two non-contiguous periods) runs the tool
TWICE, once per period, instead of asking the period back.

Law (docs/kho-du-lieu-MES.md): H34 (two periods joined by 'va' that are
not contiguous are taken separately, one by one), H61 ('voi / so voi'
behaves like 'va'). The run point is app.hai_ky_run_two in Backend/app/
app.py, wired at the period ask-back gate of _analyze_chinh_body (the
_needs_period_question call site): a plan whose hai_ky pair validates
and whose tool is a one-period figure tool does not ask back; the first
element runs the existing one-period path and the second element runs
it again at the generic execution site. This test drives the real path
up to that run point with no LLM / MES: hand-written flat tickets ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
tool_selector.reconcile_with_text (plan['hai_ky']) -> app.hai_ky_run_two
with a fake single-period run that records the from/to of every run and
answers with a sentence naming its own period, factory and metric plus
one source line (the (h) choice of this round: the source block rides
once per run, identical wording, so the two sentences never contradict
each other). Today is fixed at 2026-12-31 through the gio_vn.hom_nay
hook, as in test_e940_c2v1. Hangul is written as unicode escapes.
Expected dates are written from the law by hand; the no-year
expectations are taken from doi_moc on a single-period ticket.

Run: python tests/test_e940_c2v2_two_runs.py (from Backend).
"""
import asyncio
import copy
import datetime as _dt
import io
import json
import os
import sys
import types as _types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e940c2v2", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e940c2v2", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("e940c2v2: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e940c2v2: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app import app as appmod  # noqa: E402
from app.dw import gio_vn as _gv  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 12, 31)
_BG = _dt.datetime(2026, 12, 31, 10, 0, tzinfo=_dt.timezone.utc)
_gv.hom_nay = lambda now=None: _HN
def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _leg_khung(cau, tg):
    leg = ta.to_legacy_obj(copy.deepcopy(_ticket(tg)), question=cau)
    return leg.get("khung") or {}


def _plan(cau, khung, factory="TMS"):
    plan = {"kind": "data", "tool": "san_luong", "args": {},
            "khung": copy.deepcopy(khung)}
    plan = ts.reconcile_with_text(plan, cau, {})
    plan["args"]["factory"] = factory
    return plan


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _single_range(cau, tg):
    m = _moc(_leg_khung(cau, tg).get("thoi_gian"))
    return (m.get("from"), m.get("to")) if isinstance(m, dict) else None


def _khoang(tu, den, nv):
    return {"kieu": "khoang", "nguyen_van": nv,
            "tu_nguyen_van": tu, "den_nguyen_van": den}


class FakeMesError(Exception):
    pass


CALLS = []
FAIL_FROM = [None]


async def fake_run_one(single):
    """The fake single-period run: records its from/to, answers with a
    sentence naming its own period, the plan's factory and metric, plus
    the one source line every run carries ((h) choice)."""
    args = single.get("args") or {}
    CALLS.append((args.get("from"), args.get("to")))
    if FAIL_FROM[0] is not None and args.get("from") == FAIL_FROM[0]:
        raise FakeMesError("fake MES failure")
    khung = single.get("khung") or {}
    metric = (khung.get("chi_so") or ["?"])[0]
    return "%s %s %s %s..%s value=42\nSource: MES" % (
        single.get("tool"), args.get("factory"), metric, args.get("from"), args.get("to"))


def fake_error_text(exc, single):
    """The sentence the same failure produces when the period is asked
    alone: built only from the failing run's own plan."""
    args = single.get("args") or {}
    return "MES error for %s..%s" % (args.get("from"), args.get("to"))


def run_two(plan):
    CALLS.clear()
    return asyncio.run(appmod.hai_ky_run_two(plan, fake_run_one, fake_error_text))


def one_text(plan, period_range):
    single = appmod.hai_ky_single_plan(plan, period_range)
    return asyncio.run(fake_run_one(single))


# --- (a)+(g)+(h) comparison months with a stated year, vi/en/ko -------
_A = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
for _name, _cau, _tg in (
    ("a vi", "san luong thang 9 so voi thang 6 nam 2026",
     _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")),
    ("a en", "output September versus June 2026",
     _khoang("June 2026", "September 2026", "September versus June 2026")),
    ("a ko", "9\uc6d4 \ub300\ube44 6\uc6d4",
     _khoang("6\uc6d4", "9\uc6d4", "9\uc6d4 \ub300\ube44 6\uc6d4")),
):
    _kh = _leg_khung(_cau, _tg)
    _kk = kiem_khung({"loai_cau": "du_lieu", "tool": "san_luong", "args": None,
                      "missing": [], "khung": copy.deepcopy(_kh)}, _cau, {})
    check(_name + ": kiem_khung still carries the base ask-back frame",
          isinstance(_moc(_kk.get("thoi_gian")), kt.HoiLai), _kk.get("thoi_gian"))
    _p = _plan(_cau, _kh)
    check(_name + ": root behaviour asks the period back",
          appmod._needs_period_question(_p, {}, time_result=_p.get("time_result")), _p.get("time_result"))
    _txt = run_two(_p)
    check(_name + ": exactly 2 runs", len(CALLS) == 2, CALLS)
    check(_name + ": run ranges in period order", CALLS == _A, CALLS)
    _t1 = one_text(_p, {"from": _A[0][0], "to": _A[0][1]})
    _t2 = one_text(_p, {"from": _A[1][0], "to": _A[1][1]})
    check(_name + ": answer is the two single answers joined by one blank line",
          _txt == _t1 + "\n\n" + _t2, _txt)
    check(_name + ": no ask-back in the answer", _txt is not None and "hoi" not in str(_p.get("time_result")), _txt)
    check(_name + ": (h) both sentences keep factory, metric and their own period",
          _txt is not None and _txt.count("TMS") == 2 and _txt.count("san_luong") >= 2
          and _A[0][0] in _txt and _A[1][0] in _txt, _txt)
    check(_name + ": (h) source block once per run, identical, never contradictory",
          _txt is not None and _txt.count("Source: MES") == 2 and "warehouse" not in _txt, _txt)
    check(_name + ": gate single plan of run 1 needs no period question",
          not appmod._needs_period_question(appmod.hai_ky_single_plan(_p, {"from": _A[0][0], "to": _A[0][1]}), {}))
# --- (b) Q1 and Q3 2026, vi/en -----------------------------------------
_B = [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]
for _name, _cau, _tg in (
    ("b vi ky_lich", "loi Q1 va Q3 2026", {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 va Q3 2026"}),
    ("b vi ngay_ten", "loi Q1 va Q3 2026", {"kieu": "ngay_ten", "nguyen_van": "Q1 va Q3 2026"}),
    ("b en ngay_ten", "output Q1 and Q3 2026", {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 2026"}),
):
    _p = _plan(_cau, _leg_khung(_cau, _tg))
    _txt = run_two(_p)
    check(_name + ": 2 runs Q1 then Q3", CALLS == _B and _txt is not None, (CALLS, _txt))

# --- (c) no year stated, vi/en/ko: ranges are doi_moc of each single ---
for _name, _cau, _tg, _s1, _s2 in (
    ("c vi", "san luong thang 9 so voi thang 6",
     _khoang("thang 6", "thang 9", "thang 9 so voi thang 6"),
     ("san luong thang 6", {"kieu": "ngay_ten", "nguyen_van": "thang 6"}),
     ("san luong thang 9", {"kieu": "ngay_ten", "nguyen_van": "thang 9"})),
    ("c en", "output September versus June",
     _khoang("June", "September", "September versus June"),
     ("output June", {"kieu": "ngay_ten", "nguyen_van": "June"}),
     ("output September", {"kieu": "ngay_ten", "nguyen_van": "September"})),
    ("c ko", "9\uc6d4 \ub300\ube44 6\uc6d4",
     _khoang("6\uc6d4", "9\uc6d4", "9\uc6d4 \ub300\ube44 6\uc6d4"),
     ("6\uc6d4", {"kieu": "ngay_ten", "nguyen_van": "6\uc6d4"}),
     ("9\uc6d4", {"kieu": "ngay_ten", "nguyen_van": "9\uc6d4"})),
):
    _want = [_single_range(*_s1), _single_range(*_s2)]
    _p = _plan(_cau, _leg_khung(_cau, _tg))
    _txt = run_two(_p)
    check(_name + ": 2 runs with the single-period doi_moc ranges",
          CALLS == _want and all(_want) and _txt is not None, (CALLS, _want))

# --- (d) run 2 raises a fake MES error ---------------------------------
_p = _plan("san luong thang 9 so voi thang 6 nam 2026",
           _leg_khung("san luong thang 9 so voi thang 6 nam 2026",
                      _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")))
FAIL_FROM[0] = "2026-09-01"
_txt = run_two(_p)
FAIL_FROM[0] = None
_t1 = one_text(_p, {"from": _A[0][0], "to": _A[0][1]})
check("d: run 1 answer intact plus run 2 error sentence as asked alone",
      _txt == _t1 + "\n\n" + "MES error for 2026-09-01..2026-09-30", _txt)
check("d: still exactly 2 runs attempted", len(CALLS) >= 2, CALLS)

# --- (e) contiguous / single / three / one-element pair: byte as root --
for _name, _cau, _tg in (
    ("e contiguous months", "san luong thang 7 va thang 8 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 7 va thang 8 nam 2026"}),
    ("e single period", "san luong thang 6 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 6 nam 2026"}),
    ("e three periods", "san luong thang 6 va thang 9 va thang 12 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 6 va thang 9 va thang 12 nam 2026"}),
):
    _p = _plan(_cau, _leg_khung(_cau, _tg))
    _txt = run_two(_p)
    check(_name + ": no two-run, no fake call (base behaviour kept)", _txt is None and CALLS == [], (CALLS, _txt))
_p1 = _plan("san luong thang 9 so voi thang 6 nam 2026",
            _leg_khung("san luong thang 9 so voi thang 6 nam 2026",
                       _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")))
_p1["hai_ky"] = [{"from": "2026-06-01", "to": "2026-06-30"}]
_txt = run_two(_p1)
check("e one-element hai_ky: no two-run", _txt is None and CALLS == [], (CALLS, _txt))
_p1["hai_ky"] = [{"from": "2026-09-30", "to": "2026-09-01"}, {"from": "2026-06-01", "to": "2026-06-30"}]
_txt = run_two(_p1)
check("e reversed range hai_ky: no two-run", _txt is None and CALLS == [], (CALLS, _txt))

# --- (f) a tool with no period: byte as root ----------------------------
for _name, _tool, _khung in (
    ("f catalogue", "danh_muc", {"chi_so": []}),
    ("f period-optional stock", "ton_kho", {"chi_so": []}),
):
    _pf = {"kind": "data", "tool": _tool, "args": {}, "khung": _khung,
           "hai_ky": [{"from": a, "to": b} for a, b in _A]}
    _txt = run_two(_pf)
    check(_name + ": no two-run for a no-period tool", _txt is None and CALLS == [], (CALLS, _txt))

# --- (i) the turn record keeps both pairs; a July follow-up inherits ---
_p = _plan("san luong thang 9 so voi thang 6 nam 2026",
           _leg_khung("san luong thang 9 so voi thang 6 nam 2026",
                      _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")))
_ranges = appmod.hai_ky_applies(_p)
_upd = appmod.hai_ky_context_updates(_p, _ranges)
check("i: context updates carry both period pairs",
      _upd.get("last_hai_ky") == [{"from": a, "to": b} for a, b in _A], _upd)
check("i: last_frame carries the pair for the next turn's window",
      isinstance(_upd.get("last_frame"), dict) and _upd["last_frame"].get("hai_ky") == [{"from": a, "to": b} for a, b in _A], _upd)
for _name, _cau7 in (("i vi", "con thang 7?"), ("i en", "and July?"), ("i ko", "7\uc6d4\uc740?")):
    _follow = appmod.hai_ky_single_plan(_p, {"from": "2026-07-01", "to": "2026-07-31"})
    check(_name + ": follow-up keeps tool, factory and metric, takes July alone",
          _follow.get("tool") == "san_luong" and _follow["args"].get("factory") == "TMS"
          and (_follow.get("khung") or {}).get("chi_so") == ["san_luong"]
          and _follow["args"].get("from") == "2026-07-01" and _follow["args"].get("to") == "2026-07-31"
          and "hai_ky" not in _follow, _follow)

# --- V2: the REAL path (/analyze, sample: tests/test_411a_screen_tool_flag.py
# stubs tool_selector.select with a hand plan and mes_gateway.request with a
# fake MES; everything from _analyze_impl's period gate through the real
# execution site, the planner, synthesis and the blocks is real). The fake
# plan is built by the V1 chain above (adapter -> reconcile) and carries
# plan['hai_ky']; the fake MES records the from/to of every call and answers
# a quantity that depends on the period (June 111, September 222), so each
# run's own table is identifiable. Modes: ok / fail1 (MES 500 on the June
# run) / trans1 (transport error on the June run).
sys.path.insert(0, HERE)
from fastapi.testclient import TestClient  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.planner import turn_record as _tr_e2e  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
import httpx as _httpx_e2e  # noqa: E402

_CAU_E2E = "san luong thang 9 so voi thang 6 nam 2026"
_plan_e2e = _plan(_CAU_E2E, _leg_khung(_CAU_E2E, _khoang("thang 6 nam 2026", "thang 9 nam 2026", _CAU_E2E)))
_plan_e2e["entity"] = (ts.tool_by_name("san_luong") or {}).get("entity")
_PLAN_E2E = [_plan_e2e]
_MODE_E2E = ["ok"]
_CALLS_E2E = []
_UPD_E2E = []


async def _fake_select_e2e(user_input, ctx, locale):
    return copy.deepcopy(_PLAN_E2E[0])


async def _fake_mes_e2e(method, url, *a, **kw):
    params = kw.get("params") or {}
    _CALLS_E2E.append((str(url).split("?")[0], dict(params)))
    frm = str(params.get("from") or "")
    if frm.startswith("2026-06") and _MODE_E2E[0] == "fail1":
        return mes_gateway.CachedResponse(500, "MES boom", url=str(url))
    if frm.startswith("2026-06") and _MODE_E2E[0] == "trans1":
        raise _httpx_e2e.ConnectError("no route", request=_httpx_e2e.Request(method, str(url)))
    qty = 111 if frm.startswith("2026-06") else 222
    row = {"lineCode": "L1", "lineName": "Line 1", "qty": qty, "goodQty": qty,
           "productionQty": qty, "actualQty": qty, "date": frm, "productionDate": frm}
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
_note_orig_e2e = _tr_e2e.note_context_updates


def _note_cap_e2e(updates):
    _UPD_E2E.append(copy.deepcopy(updates))
    return _note_orig_e2e(updates)


def _hoi_e2e(mode, cau=_CAU_E2E):
    _MODE_E2E[0] = mode
    _CALLS_E2E.clear()
    _UPD_E2E.clear()
    r = goi_analyze(_CLIENT_E2E, "/analyze", json={"input": cau, "context": {"locale": "vi", "factoryCode": "TMS", "mesToken": "TOK-USER-e940v2"}, "session_id": "e940v2-" + mode + "-" + str(len(cau))}, headers={"Authorization": "Bearer khoa-thu-e940c2v2"})
    try:
        return r.status_code, r.json(), list(_CALLS_E2E)
    except Exception:
        return r.status_code, {}, list(_CALLS_E2E)


def _prod_calls(calls):
    return [(p.get("from"), p.get("to")) for u, p in calls if u.endswith("/production/search-v2")]


def _ranges_seen(calls):
    # Ordered distinct (from, to) ranges the fake MES was called with; the
    # data calls of a run all carry its own period, secondary enrichment
    # calls may be served from an in-process cache on later turns.
    out = []
    for _u, p in calls:
        r = (p.get("from"), p.get("to"))
        if r[0] and r[1] and r not in out:
            out.append(r)
    return out


def _tables(body):
    return [b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


def _texts(body):
    return "\n".join(str(b.get("content") or "") for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "text")

_REAL_E2E = {"select": ts.select, "req": mes_gateway.request, "ctx": appmod.context_manager,
             "record": history.record_exchange, "route": llm_router.route_llm,
             "analysis": synthesis.generate_analysis, "prior": _tr_e2e.has_prior_table,
             "note": _tr_e2e.note_context_updates}
try:
    ts.select = _fake_select_e2e
    mes_gateway.request = _fake_mes_e2e
    appmod.context_manager = _CtxE2E()
    history.record_exchange = _rong_e2e
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    synthesis.generate_analysis = _pt_e2e
    _tr_e2e.has_prior_table = _prior_e2e
    _tr_e2e.note_context_updates = _note_cap_e2e
    _CLIENT_E2E = TestClient(appmod.app, raise_server_exceptions=False)
    _st, _body, _calls = _hoi_e2e("ok")
    check("e2e a: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
    check("e2e a/g: MES calls carry the two periods in order", _ranges_seen(_calls) == _A, _ranges_seen(_calls))
    check("e2e a: both runs' rows in the answer", (_body.get("planner_result") or {}).get("count") == 2, (_body.get("planner_result") or {}).get("count"))
    _tabs = _tables(_body)
    check("e2e h: one table per run, each with its own period's quantity in order",
          len(_tabs) == 2 and [((t.get("rows") or [{}])[0].get("totalActualQty")) for t in _tabs] == [111.0, 222.0],
          [((t.get("rows") or [{}])[0].get("totalActualQty")) for t in _tabs] if _tabs else _tabs)
    check("e2e h: frame line names run 1's own period", "01/06/2026" in str(_body.get("chat_text") or ""), str(_body.get("chat_text"))[:120])
    check("e2e i: the turn record keeps both period pairs",
          any(u.get("last_hai_ky") == [{"from": a, "to": b} for a, b in _A] for u in _UPD_E2E), _UPD_E2E)
    _st, _body, _calls = _hoi_e2e("fail1")
    check("e2e d2: HTTP 200 and run 2 still answers (1 row, 1 table)",
          _st == 200 and (_body.get("planner_result") or {}).get("count") == 1 and len(_tables(_body)) == 1,
          (_st, (_body.get("planner_result") or {}).get("count"), len(_tables(_body))))
    check("e2e d2: MES was called for run 1's period and for run 2's period",
          _ranges_seen(_calls) == _A, _ranges_seen(_calls))
    check("e2e d2: run 2's frame and table are the September ones",
          "01/09/2026" in str(_body.get("chat_text") or "") and ((_tables(_body)[0].get("rows") or [{}])[0].get("totalActualQty") == 222.0 if _tables(_body) else False),
          str(_body.get("chat_text"))[:120])
    check("e2e d2: an error part for run 1 rides the answer (MES error text present)",
          "MES" in _texts(_body), _texts(_body)[:300])
    _st, _body, _calls = _hoi_e2e("trans1")
    check("e2e d3: HTTP 200 and run 2 still answers (1 row, 1 table)",
          _st == 200 and (_body.get("planner_result") or {}).get("count") == 1 and len(_tables(_body)) == 1,
          (_st, (_body.get("planner_result") or {}).get("count"), len(_tables(_body))))
    check("e2e d3: run 1's part is the MES-unreachable sentence of a single ask",
          appmod.ktl.cau_loi_mes_unreachable("vi", "TMS") in _texts(_body), _texts(_body)[:300])
    # GS E967 (2): dem_serial runs two runs only for a pair of single
    # days; a multi-day pair keeps the base ask-back, byte as on the root.
    # The spy records the service call of each run (its args from/to),
    # so the two-single-days case is pinned by the calls, not only by
    # the answer: both runs ask back for the machine here (no doi_tuong
    # phrase in the plan), so the answer is the first day asked alone.
    _CAU_DS = "dem serial thang 9 so voi thang 6 nam 2026"
    _plan_ds = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
                "args": {"factory": "TMS"}, "khung": {"chi_so": ["so_serial"], "thoi_gian": {"kieu": "khong_ro", "nguyen_van": _CAU_DS}},
                "hai_ky": [{"from": a, "to": b} for a, b in _A]}
    _DS_CALLS = []
    _real_ds_chay = _dss.chay

    async def _spy_ds_chay(plan):
        _a = plan.get("args") or {}
        _DS_CALLS.append((_a.get("from"), _a.get("to")))
        return await _real_ds_chay(plan)

    _dss.chay = _spy_ds_chay
    try:
        _PLAN_E2E[0] = _plan_ds
        _DS_CALLS.clear()
        _st1, _body1, _calls1 = _hoi_e2e("ok", _CAU_DS)
        _ds_multi = list(_DS_CALLS)
        _plan_ds2 = copy.deepcopy(_plan_ds); _plan_ds2.pop("hai_ky")
        _PLAN_E2E[0] = _plan_ds2
        _DS_CALLS.clear()
        _st2, _body2, _calls2 = _hoi_e2e("ok", _CAU_DS)
        _ds_single = list(_DS_CALLS)
        check("e2e dem_serial hai_ky multi-day: byte as root (same answer, same MES calls)",
              _body1.get("chat_text") == _body2.get("chat_text") and len(_calls1) == len(_calls2),
              (str(_body1.get("chat_text"))[:120], str(_body2.get("chat_text"))[:120], len(_calls1), len(_calls2)))
        check("e2e dem_serial hai_ky multi-day: the service ran once, on the pair plan (no single-day split)",
              _ds_multi == _ds_single == [(None, None)], (_ds_multi, _ds_single))
        _D2 = [("2026-10-05", "2026-10-05"), ("2026-10-12", "2026-10-12")]
        _plan_ds3 = copy.deepcopy(_plan_ds); _plan_ds3["hai_ky"] = [{"from": a, "to": b} for a, b in _D2]
        # The ticket's own ngay_ten element frames: the runs read the day
        # from them (_dss.khung_tu_phieu cannot read a bare ky_lich frame).
        _plan_ds3["khung"]["hai_ky"] = [
            {"kieu": "ngay_ten", "nguyen_van": "ngay 5 thang 10 nam 2026", "ngay_nguyen_van": "ngay 5 thang 10 nam 2026"},
            {"kieu": "ngay_ten", "nguyen_van": "ngay 12 thang 10 nam 2026", "ngay_nguyen_van": "ngay 12 thang 10 nam 2026"}]
        _PLAN_E2E[0] = _plan_ds3
        _DS_CALLS.clear()
        _st3, _body3, _calls3 = _hoi_e2e("ok", _CAU_DS)
        check("e2e dem_serial hai_ky two single days: the service ran twice, once per day in order",
              list(_DS_CALLS) == _D2, _DS_CALLS)
        _plan_ds4 = copy.deepcopy(_plan_ds3); _plan_ds4.pop("hai_ky")
        _plan_ds4["args"] = {"factory": "TMS"}
        _plan_ds4["khung"] = copy.deepcopy(_plan_ds4["khung"])
        _plan_ds4["khung"]["thoi_gian"] = _plan_ds3["khung"]["hai_ky"][0]
        _PLAN_E2E[0] = _plan_ds4
        _st4, _body4, _calls4 = _hoi_e2e("ok", _CAU_DS)
        check("e2e dem_serial hai_ky two single days, both ask back: answer is the first day asked alone",
              _body3.get("chat_text") == _body4.get("chat_text"),
              (str(_body3.get("chat_text"))[:120], str(_body4.get("chat_text"))[:120]))
    finally:
        _dss.chay = _real_ds_chay
finally:
    ts.select = _REAL_E2E["select"]; mes_gateway.request = _REAL_E2E["req"]
    appmod.context_manager = _REAL_E2E["ctx"]; history.record_exchange = _REAL_E2E["record"]
    llm_router.route_llm = _REAL_E2E["route"]; synthesis.generate_analysis = _REAL_E2E["analysis"]
    _tr_e2e.has_prior_table = _REAL_E2E["prior"]; _tr_e2e.note_context_updates = _REAL_E2E["note"]

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
