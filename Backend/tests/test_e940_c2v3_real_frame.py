# -*- coding: utf-8 -*-
"""KHOAN-E940-C2-V2-HAI-LUOT-V3 (GS E940 C2 V3): wire hai_ky to the REAL
frame path. S2 measured with a real LLM (3 questions below):
ticket_adapter.to_legacy_obj builds khung.hai_ky with 2 correct
elements, but hieu_cau._kiem_khung rebuilt the cleaned frame from known
keys only (the y_dinh / dims_mode pattern) and dropped hai_ky, so
plan['hai_ky'] was None and the real questions never reached the C2
gate. V3: _kiem_khung carries khung.hai_ky onto the cleaned frame only
when it is a list of exactly 2 elements and every element passes
kiem_khung_thoi_gian (the same substring / invented-field check as a
lone frame) without coming back 'khong_ro'; any failure leaves the key
absent, byte as base.

This test drives the real chain with the 3 flat tickets S2 recorded
(hand-written from the brief, diacritics in the vi tickets):
to_legacy_obj -> kiem_khung -> reconcile_with_text -> plan['hai_ky'],
plus one /analyze case (pattern of the V2 e2e) whose plan frame comes
from kiem_khung (the frame part of ts.select is NOT stubbed past the
checker) and a fake MES that records the from/to of every call.
Expected ranges are written by hand from the law (H34/H61). Today is
fixed at 2026-12-31 through the gio_vn.hom_nay hook. Hangul is not
needed here; vi text uses unicode escapes for the diacritics.

Run: python tests/test_e940_c2v3_real_frame.py (from Backend).
"""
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
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e940c2v3", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e940c2v3", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("e940c2v3: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("e940c2v3: Groq must not be called")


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
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 12, 31)
_gv.hom_nay = lambda now=None: _HN

_THANG = "th\u00e1ng"
_NAM = "n\u0103m"


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _kiem(cau, khung):
    return kiem_khung({"loai_cau": "du_lieu", "tool": "san_luong", "args": None,
                       "missing": [], "khung": copy.deepcopy(khung)}, cau, {})


def _plan(cau, khung):
    plan = {"kind": "data", "tool": "san_luong", "args": {},
            "khung": copy.deepcopy(khung)}
    plan = ts.reconcile_with_text(plan, cau, {})
    plan["args"]["factory"] = "TMS"
    return plan


def _ranges(plan):
    hk = plan.get("hai_ky") if isinstance(plan, dict) else None
    return [(r.get("from"), r.get("to")) for r in hk] if isinstance(hk, list) else None


# --- (V3-2) the real chain on the 3 tickets S2 recorded ----------------
_A = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
_B = [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]
_CASES = (
    ("v3 p1 vi khoang", "s\u1ea3n l\u01b0\u1ee3ng " + _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM + " 2026, nh\u00e0 m\u00e1y TMS",
     {"kieu": "khoang", "nguyen_van": _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM + " 2026",
      "tu_nguyen_van": _THANG + " 6 " + _NAM + " 2026", "den_nguyen_van": _THANG + " 9"}, _A),
    ("v3 p2 vi ngay_ten", "s\u1ea3n l\u01b0\u1ee3ng Q1 v\u00e0 Q3 " + _NAM + " 2026 nh\u00e0 m\u00e1y TMS",
     {"kieu": "ngay_ten", "nguyen_van": "Q1 v\u00e0 Q3 " + _NAM + " 2026",
      "nam_nguyen_van": _NAM + " 2026"}, _B),
    ("v3 p3 en khoang", "output of September versus June 2026, TMS",
     {"kieu": "khoang", "nguyen_van": "September versus June 2026",
      "tu_nguyen_van": "June 2026", "den_nguyen_van": "September"}, _A),
)
_KIEM_BY_NAME = {}
for _name, _cau, _tg, _want in _CASES:
    _leg = ta.to_legacy_obj(copy.deepcopy(_ticket(_tg)), question=_cau)
    _kh = _leg.get("khung") or {}
    check(_name + ": adapter builds hai_ky (premise)",
          isinstance(_kh.get("hai_ky"), list) and len(_kh["hai_ky"]) == 2, _kh.get("hai_ky"))
    _kk = _kiem(_cau, _kh)
    _KIEM_BY_NAME[_name] = _kk
    check(_name + ": kiem_khung carries hai_ky, cleaned elements equal the adapter's",
          isinstance(_kk, dict) and _kk.get("hai_ky") == _kh.get("hai_ky"), (_kk or {}).get("hai_ky"))
    check(_name + ": base thoi_gian stays the ask-back frame",
          isinstance(_kk, dict) and (_kk.get("thoi_gian") or {}).get("kieu") == "khong_ro",
          (_kk or {}).get("thoi_gian"))
    _p = _plan(_cau, _kk)
    check(_name + ": reconcile gives plan hai_ky with the 2 hand-written ranges",
          _ranges(_p) == _want, _ranges(_p))

# --- (V3-3) a bad pair is dropped whole, ask-back exactly as base ------
_name, _cau, _tg, _want = _CASES[0]
_leg = ta.to_legacy_obj(copy.deepcopy(_ticket(_tg)), question=_cau)
_kh0 = _leg.get("khung") or {}
_BIA = {"kieu": "ngay_ten", "nguyen_van": _THANG + " 5 " + _NAM + " 2026",
        "thang_nguyen_van": _THANG + " 5 " + _NAM + " 2026"}
for _label, _mut in (
    ("invented element (string not in the question)",
     lambda h: h["hai_ky"].__setitem__(1, copy.deepcopy(_BIA))),
    ("one element only", lambda h: h.__setitem__("hai_ky", h["hai_ky"][:1])),
    ("three elements", lambda h: h["hai_ky"].append(dict(h["hai_ky"][0]))),
    ("non-dict element", lambda h: h["hai_ky"].__setitem__(0, _THANG + " 6")),
):
    _kh = copy.deepcopy(_kh0)
    _mut(_kh)
    _kk = _kiem(_cau, _kh)
    check("v3-3 " + _label + ": kiem_khung carries no hai_ky",
          isinstance(_kk, dict) and "hai_ky" not in _kk, (_kk or {}).get("hai_ky"))
    check("v3-3 " + _label + ": thoi_gian still asks back as base",
          isinstance(_kk, dict) and (_kk.get("thoi_gian") or {}).get("kieu") == "khong_ro",
          (_kk or {}).get("thoi_gian"))
    _p = _plan(_cau, _kk)
    check("v3-3 " + _label + ": plan hai_ky is None and the period question stays",
          _p.get("hai_ky") is None and appmod._needs_period_question(_p, {}, time_result=_p.get("time_result")),
          (_p.get("hai_ky"), _p.get("time_result")))

# --- (V3-2) /analyze on the real frame: plan built through kiem_khung -
sys.path.insert(0, HERE)
from fastapi.testclient import TestClient  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.planner import turn_record as _tr_e2e  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

_CAU_E2E = _CASES[0][1]
_plan_e2e = _plan(_CAU_E2E, _KIEM_BY_NAME["v3 p1 vi khoang"])
_plan_e2e["entity"] = (ts.tool_by_name("san_luong") or {}).get("entity")
_PLAN_E2E = [_plan_e2e]
_CALLS_E2E = []


async def _fake_select_e2e(user_input, ctx, locale):
    return copy.deepcopy(_PLAN_E2E[0])


async def _fake_mes_e2e(method, url, *a, **kw):
    params = kw.get("params") or {}
    _CALLS_E2E.append((str(url).split("?")[0], dict(params)))
    frm = str(params.get("from") or "")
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


def _ranges_seen(calls):
    out = []
    for _u, p in calls:
        r = (p.get("from"), p.get("to"))
        if r[0] and r[1] and r not in out:
            out.append(r)
    return out


def _tables(body):
    return [b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


_REAL_E2E = {"select": ts.select, "req": mes_gateway.request, "ctx": appmod.context_manager,
             "record": history.record_exchange, "route": llm_router.route_llm,
             "analysis": synthesis.generate_analysis, "prior": _tr_e2e.has_prior_table}
try:
    ts.select = _fake_select_e2e
    mes_gateway.request = _fake_mes_e2e
    appmod.context_manager = _CtxE2E()
    history.record_exchange = _rong_e2e
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    synthesis.generate_analysis = _pt_e2e
    _tr_e2e.has_prior_table = _prior_e2e
    _CLIENT_E2E = TestClient(appmod.app, raise_server_exceptions=False)
    _r = goi_analyze(_CLIENT_E2E, "/analyze", json={"input": _CAU_E2E, "context": {"locale": "vi", "factoryCode": "TMS", "mesToken": "TOK-USER-e940v3"}, "session_id": "e940v3-real"}, headers={"Authorization": "Bearer khoa-thu-e940c2v3"})
    _st = _r.status_code
    try:
        _body = _r.json()
    except Exception:
        _body = {}
    check("e2e v3: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"),
          (_st, str(_body.get("chat_text"))[:120]))
    check("e2e v3: fake MES called with the 2 periods in order", _ranges_seen(_CALLS_E2E) == _A,
          _ranges_seen(_CALLS_E2E))
    check("e2e v3: both runs' rows in the answer", (_body.get("planner_result") or {}).get("count") == 2,
          (_body.get("planner_result") or {}).get("count"))
    _tabs = _tables(_body)
    check("e2e v3: one table per run, June qty then September qty",
          len(_tabs) == 2 and [((t.get("rows") or [{}])[0].get("totalActualQty")) for t in _tabs] == [111.0, 222.0],
          [((t.get("rows") or [{}])[0].get("totalActualQty")) for t in _tabs] if _tabs else _tabs)
finally:
    ts.select = _REAL_E2E["select"]; mes_gateway.request = _REAL_E2E["req"]
    appmod.context_manager = _REAL_E2E["ctx"]; history.record_exchange = _REAL_E2E["record"]
    llm_router.route_llm = _REAL_E2E["route"]; synthesis.generate_analysis = _REAL_E2E["analysis"]
    _tr_e2e.has_prior_table = _REAL_E2E["prior"]

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
