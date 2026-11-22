# -*- coding: utf-8 -*-
"""KHOAN-E984-M3-HAI-KY-TRUNG-HOI-LAI-V1 (GS E984 / GS E985): two periods
that resolve to the very same window must ask back, never run twice.
Law (kho-du-lieu-MES.md, GS E984 (c)): hai_ky elements whose resolved
windows are identical -> HOI LAI, no duplicate runs. The day-part hour
law does not exist yet, so this round does NOT split a day-part into
hours; it only stops the silent duplicate. Real chain, 0 real LLM / 0
real MES (fake MES records every call), today fixed at 2026-11-22
07:00 VN through the gio_vn hooks:
(a) real ticket PHIEU-THAT-E977.json row 6 (vi) through to_legacy_obj
    -> kiem_khung -> reconcile -> /analyze: ask-back, 0 MES runs.
    en/ko tickets of PHIEU-THAT-E984.json carry no hai_ky (en: one
    dau_ca->bay_gio period; ko: from/to None): OUT OF SCOPE, their
    state is PRINTED, not pinned; no self-written en/ko ticket.
(b) distinct hai_ky (C2 ticket of test_e940_c2v2_two_runs, June vs
    September 2026): plan, MES calls and answer byte as root. The
    disjoint-days ticket of test_e917a (1/9 and 15/9 2026) carries no
    hai_ky on the root: its plan / ask-back state is pinned as root.
(c) one single period (this morning alone, no hai_ky): byte as root.
GS E985: the ask-back sentence is the existing khung_tra_loi key the
ontology maps the khong_ro reason to (hoi_ky_khong_ro); no new string
is added here (a duplicate-specific key is CAN-S2).
Run: python tests/test_e984_two_period_same_hoi_lai.py (from Backend).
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
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e984", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e984", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope(*a, **k):
    raise RuntimeError("e984: Groq must not be called")
def _nope_sync(*a, **k):
    raise RuntimeError("e984: Groq must not be called")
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
from app import app as appmod
from app.ai import khung_tra_loi as ktl
from app.dw import gio_vn as _gv
from app.planner import ticket_adapter as ta
from app.planner import tool_selector as ts
from app.planner.hieu_cau import kiem_khung
_HN = _dt.date(2026, 11, 22)
_BG = _dt.datetime(2026, 11, 22, 7, 0, tzinfo=_dt.timezone(_dt.timedelta(hours=7)))
_gv.hom_nay = lambda now=None: _HN
_gv.bay_gio = lambda now=None: _BG
_THANG = "th\u00e1ng"
_NAM = "n\u0103m"
def _chain(ticket, cau):
    leg = ta.to_legacy_obj(copy.deepcopy(ticket), question=cau)
    kk = kiem_khung({"loai_cau": leg.get("loai_cau"), "tool": leg.get("tool"), "args": leg.get("args"), "missing": leg.get("missing"), "khung": copy.deepcopy(leg.get("khung") or {})}, cau, {})
    ts._khung_luot.set(kk)
    ts._thoi_gian_luot.set((kk or {}).get("thoi_gian"))
    plan = {"kind": "data", "tool": leg.get("tool") or "san_luong", "args": copy.deepcopy(leg.get("args") or {}), "khung": copy.deepcopy(kk)}
    plan = ts.reconcile_with_text(plan, cau, {})
    if isinstance(plan.get("args"), dict):
        plan["args"]["factory"] = "TMS"
    return leg, kk, plan
def _ranges(plan):
    hk = plan.get("hai_ky") if isinstance(plan, dict) else None
    return [(r.get("from"), r.get("to")) for r in hk] if isinstance(hk, list) else None
# --- (a) real vi ticket: duplicate resolved periods -> ask back
_E977 = json.load(open(os.path.join(BACKEND, "..", "docs", "phien", "PHIEU-THAT-E977.json"), encoding="utf-8"))
_R6 = _E977["rows"][6]
_CAU_A = _R6["question"]
_leg_a, _kk_a, _plan_a = _chain(_R6["ticket"], _CAU_A)
check("a premise: adapter builds a hai_ky pair", isinstance((_leg_a.get("khung") or {}).get("hai_ky"), list) and len((_leg_a.get("khung") or {}).get("hai_ky")) == 2, (_leg_a.get("khung") or {}).get("hai_ky"))
check("a: kiem_khung carries no hai_ky for the duplicate pair", isinstance(_kk_a, dict) and "hai_ky" not in _kk_a, (_kk_a or {}).get("hai_ky"))
check("a: kiem_khung thoi_gian stays the khong_ro ask-back frame", isinstance(_kk_a, dict) and (_kk_a.get("thoi_gian") or {}).get("kieu") == "khong_ro", (_kk_a or {}).get("thoi_gian"))
check("a: plan hai_ky is None", _plan_a.get("hai_ky") is None, _plan_a.get("hai_ky"))
check("a: plan keeps the period ask-back gate", appmod._needs_period_question(_plan_a, {}, time_result=_plan_a.get("time_result")), _plan_a.get("time_result"))
_TR_A = _plan_a.get("time_result") or {}
check("a/E985->GS E994: ask-back sentence is the new hoi_ky_hai_ky_trung key", appmod._hoi_ky("vi", _TR_A) == ktl.cau("hoi_ky_hai_ky_trung", "vi", phrase=_TR_A.get("phrase") or _TR_A.get("nguyen_van") or ""), appmod._hoi_ky("vi", _TR_A))
# --- (a) en/ko real tickets: state printed, NOT pinned
_E984 = json.load(open(os.path.join(BACKEND, "..", "docs", "phien", "PHIEU-THAT-E984.json"), encoding="utf-8"))
for _r in _E984:
    _leg_x, _kk_x, _plan_x = _chain(_r["ticket"], _r["question"])
    print("TRANG THAI e984 %s (not pinned): adapter_hai_ky=%s kiem_hai_ky=%s kiem_thoi_gian=%s plan_hai_ky=%s time_result=%s" % (_r.get("locale"), (_leg_x.get("khung") or {}).get("hai_ky"), (_kk_x or {}).get("hai_ky"), (_kk_x or {}).get("thoi_gian"), _plan_x.get("hai_ky"), _plan_x.get("time_result")))
    check("a en/ko %s: chain returns a checked frame (state only)" % _r.get("locale"), isinstance(_kk_x, dict), _kk_x)
# --- (b) distinct hai_ky: byte as root
_CAU_B = "s\u1ea3n l\u01b0\u1ee3ng " + _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM + " 2026, nh\u00e0 m\u00e1y TMS"
_TG_B = {"kieu": "khoang", "nguyen_van": _THANG + " 9 so v\u1edbi " + _THANG + " 6 " + _NAM + " 2026", "tu_nguyen_van": _THANG + " 6 " + _NAM + " 2026", "den_nguyen_van": _THANG + " 9"}
_TK_B = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"], "thoi_gian": _TG_B}
_A_B = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
_leg_b, _kk_b, _plan_b = _chain(_TK_B, _CAU_B)
check("b months: kiem_khung carries the distinct pair, elements equal the adapter's", isinstance(_kk_b, dict) and _kk_b.get("hai_ky") == (_leg_b.get("khung") or {}).get("hai_ky"), (_kk_b or {}).get("hai_ky"))
check("b months: plan hai_ky is June then September 2026", _ranges(_plan_b) == _A_B, _ranges(_plan_b))
_CAU_D = "san luong ngay 1/9 va 15/9 nam 2026"
_TK_D = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"], "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "ngay 1/9 va 15/9 nam 2026", "nam_nguyen_van": "nam 2026"}}
_leg_d, _kk_d, _plan_d = _chain(_TK_D, _CAU_D)
print("TRANG THAI b days: adapter_hai_ky=%s kiem_hai_ky=%s plan_hai_ky=%s" % ((_leg_d.get("khung") or {}).get("hai_ky"), (_kk_d or {}).get("hai_ky"), _plan_d.get("hai_ky")))
check("b days: root state kept (no hai_ky, period ask-back gate on)", _plan_d.get("hai_ky") is None and appmod._needs_period_question(_plan_d, {}, time_result=_plan_d.get("time_result")), (_plan_d.get("hai_ky"), _plan_d.get("time_result")))
# --- (c) single period, no hai_ky: byte as root
_CAU_C = "san luong sang nay"
_TK_C = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"], "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "s\u00e1ng nay", "vi_tri": "nay"}}
_leg_c, _kk_c, _plan_c = _chain(_TK_C, _CAU_C)
_TG_C = (_kk_c or {}).get("thoi_gian") or {}
check("c: single period carries no hai_ky at any stage", "hai_ky" not in (_leg_c.get("khung") or {}) and "hai_ky" not in (_kk_c or {}) and _plan_c.get("hai_ky") is None, (_kk_c or {}).get("hai_ky"))
check("c: single period frame is byte as root (trong_ngay dau_ca->bay_gio)", _TG_C.get("kieu") == "trong_ngay" and _TG_C.get("bat_dau") == "dau_ca" and _TG_C.get("ket_thuc") == "bay_gio", _TG_C)
_TR_C = _plan_c.get("time_result") or {}
check("c: single period resolves to today 2026-11-22, hours 06:00-07:00", (_TR_C.get("from"), _TR_C.get("to"), _TR_C.get("gio_tu"), _TR_C.get("gio_den")) == ("2026-11-22", "2026-11-22", "06:00", "07:00"), _TR_C)
# --- /analyze e2e: (a) asks back with 0 MES, (b) runs both periods
sys.path.insert(0, HERE)
from fastapi.testclient import TestClient
from app import history
from app.adapters import mes_gateway
from app.ai import llm_router, synthesis
from app.planner import turn_record as _tr_e2e
from _goi_analyze import goi_analyze
# The (b) e2e plan is built exactly as the C2 real-frame test builds it
# (test_e940_c2v3_real_frame: args={} over the kiem_khung frame, no turn
# ContextVar feeding reconcile); the plan-level checks above used the
# ContextVar chain of the khoanh probe.
ts._khung_luot.set(None)
ts._thoi_gian_luot.set(None)
_plan_b = {"kind": "data", "tool": "san_luong", "args": {}, "khung": copy.deepcopy(_kk_b)}
_plan_b = ts.reconcile_with_text(_plan_b, _CAU_B, {})
_plan_b["args"]["factory"] = "TMS"
check("e2e b plan: hai_ky ranges unchanged after the C2-style rebuild", _ranges(_plan_b) == _A_B, _ranges(_plan_b))
for _p in (_plan_a, _plan_b):
    _p["entity"] = (ts.tool_by_name("san_luong") or {}).get("entity")
_PLAN_E2E = [_plan_a]
_CALLS_E2E = []
async def _fake_select_e2e(user_input, ctx, locale):
    return copy.deepcopy(_PLAN_E2E[0])
async def _fake_mes_e2e(method, url, *a, **kw):
    params = kw.get("params") or {}
    _CALLS_E2E.append((str(url).split("?")[0], dict(params)))
    frm = str(params.get("from") or "")
    qty = 111 if frm.startswith("2026-06") else 222
    row = {"lineCode": "L1", "lineName": "Line 1", "qty": qty, "goodQty": qty, "productionQty": qty, "actualQty": qty, "date": frm, "productionDate": frm}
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
def _prod_ranges(calls):
    out = []
    for _u, p in calls:
        if not _u.endswith("/production/search-v2"):
            continue
        r = (p.get("from"), p.get("to"))
        if r[0] and r[1] and r not in out:
            out.append(r)
    return out
def _tables(body):
    return [b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]
def _hoi_e2e(cau, sid):
    _CALLS_E2E.clear()
    r = goi_analyze(_CLIENT_E2E, "/analyze", json={"input": cau, "context": {"locale": "vi", "factoryCode": "TMS", "mesToken": "TOK-USER-e984"}, "session_id": sid}, headers={"Authorization": "Bearer khoa-thu-e984"})
    try:
        return r.status_code, r.json(), list(_CALLS_E2E)
    except Exception:
        return r.status_code, {}, list(_CALLS_E2E)
_REAL_E2E = {"select": ts.select, "req": mes_gateway.request, "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm, "analysis": synthesis.generate_analysis, "prior": _tr_e2e.has_prior_table}
try:
    ts.select = _fake_select_e2e
    mes_gateway.request = _fake_mes_e2e
    appmod.context_manager = _CtxE2E()
    history.record_exchange = _rong_e2e
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    synthesis.generate_analysis = _pt_e2e
    _tr_e2e.has_prior_table = _prior_e2e
    _CLIENT_E2E = TestClient(appmod.app, raise_server_exceptions=False)
    _PLAN_E2E[0] = _plan_a
    _st, _body, _calls = _hoi_e2e(_CAU_A, "e984-a")
    check("e2e a: HTTP 200 and the answer is the period ask-back (GS E994: new key)", _st == 200 and ktl.cau("hoi_ky_hai_ky_trung", "vi", phrase=_TR_A.get("phrase") or _TR_A.get("nguyen_van") or "") in str(_body.get("chat_text") or ""), (_st, str(_body.get("chat_text"))[:200]))
    check("e2e a: 0 production MES runs for the duplicate pair", _prod_ranges(_calls) == [], _prod_ranges(_calls))
    check("e2e a: no result table", _tables(_body) == [], _tables(_body))
    _PLAN_E2E[0] = _plan_b
    _st, _body, _calls = _hoi_e2e(_CAU_B, "e984-b")
    check("e2e b: HTTP 200, no period ask-back", _st == 200 and not _body.get("needs_period"), (_st, str(_body.get("chat_text"))[:120]))
    check("e2e b: MES runs carry the two distinct periods in order", _prod_ranges(_calls) == _A_B, _prod_ranges(_calls))
    check("e2e b: both runs' rows in the answer", (_body.get("planner_result") or {}).get("count") == 2, (_body.get("planner_result") or {}).get("count"))
    _tabs = _tables(_body)
    check("e2e b: one table per run, June qty then September qty", len(_tabs) == 2 and [((t.get("rows") or [{}])[0].get("totalActualQty")) for t in _tabs] == [111.0, 222.0], [((t.get("rows") or [{}])[0].get("totalActualQty")) for t in _tabs] if _tabs else _tabs)
finally:
    ts.select = _REAL_E2E["select"]; mes_gateway.request = _REAL_E2E["req"]
    appmod.context_manager = _REAL_E2E["ctx"]; history.record_exchange = _REAL_E2E["record"]
    llm_router.route_llm = _REAL_E2E["route"]; synthesis.generate_analysis = _REAL_E2E["analysis"]
    _tr_e2e.has_prior_table = _REAL_E2E["prior"]
print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
