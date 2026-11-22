# -*- coding: utf-8 -*-
"""KHOAN-E994-M3-CAU-RO-V1 (GS E994 / GS E995): two user-facing sentences
become clear instead of generic / hard to read.
(i) A duplicate hai_ky pair (E984) asks back with its own reason
    hai_ky_trung -> ontology -> khung_tra_loi hoi_ky_hai_ky_trung, the
    ticket phrase inside the sentence; every other ask-back reason keeps
    its root sentence byte for byte (the whole ontology table is swept).
(ii) A multi-day dem_serial count (E977) opens with the new key
    ds_tl_dau_nhieu_ngay: production-day range, per-day hours taken from
    the result (never hard-coded); the exact window line
    (dong_khoang_het_ca) and the single-day sentence stay byte as root.
0 real LLM / 0 real MES (fake MES records every call), today fixed at
2026-11-22 10:00 VN through the gio_vn hooks.
Run: python tests/test_e994_clear_sentences.py (from Backend).
Last line 'Passed: <dat>/<tong>'.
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
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e994", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e994", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope(*a, **k):
    raise RuntimeError("e994: Groq must not be called")
def _nope_sync(*a, **k):
    raise RuntimeError("e994: Groq must not be called")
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
from app.adapters import dem_serial_service as dss
from app.dw import gio_vn as _gv
from app.planner import ticket_adapter as ta
from app.planner import tool_selector as ts
from app.planner.hieu_cau import kiem_khung
_HN = _dt.date(2026, 11, 22)
_BG = _dt.datetime(2026, 11, 22, 10, 0, tzinfo=_dt.timezone(_dt.timedelta(hours=7)))
_gv.hom_nay = lambda now=None: _HN
_gv.bay_gio = lambda now=None: _BG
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
# --- (a) real vi ticket row 6: duplicate pair -> the new clear sentence
_E977 = json.load(open(os.path.join(BACKEND, "..", "docs", "phien", "PHIEU-THAT-E977.json"), encoding="utf-8"))
_R6 = _E977["rows"][6]
_CAU_A = _R6["question"]
_leg_a, _kk_a, _plan_a = _chain(_R6["ticket"], _CAU_A)
_TG_A = (_kk_a or {}).get("thoi_gian") or {}
_TR_A = _plan_a.get("time_result") or {}
_PHRASE_A = _TR_A.get("phrase") or _TR_A.get("nguyen_van") or ""
check("a premise: adapter builds a hai_ky pair", isinstance((_leg_a.get("khung") or {}).get("hai_ky"), list) and len((_leg_a.get("khung") or {}).get("hai_ky")) == 2, (_leg_a.get("khung") or {}).get("hai_ky"))
check("a: kiem_khung carries no hai_ky for the duplicate pair", isinstance(_kk_a, dict) and "hai_ky" not in _kk_a, (_kk_a or {}).get("hai_ky"))
check("a: frame stays khong_ro but carries the hai_ky_trung reason (GS E994)", _TG_A.get("kieu") == "khong_ro" and _TG_A.get("hoi_lai") == "hai_ky_trung", _TG_A)
check("a: plan time_result carries hai_ky_trung", _TR_A.get("hoi_lai") == "hai_ky_trung", _TR_A)
check("a: plan keeps the period ask-back gate", appmod._needs_period_question(_plan_a, {}, time_result=_plan_a.get("time_result")), _plan_a.get("time_result"))
_MOI_A = ktl.cau("hoi_ky_hai_ky_trung", "vi", phrase=_PHRASE_A)
check("a: ask-back sentence is the new key (vi), phrase inside", appmod._hoi_ky("vi", _TR_A) == _MOI_A and _PHRASE_A in _MOI_A and _PHRASE_A != "", appmod._hoi_ky("vi", _TR_A))
check("a: new sentence differs from the generic khong_ro one", _MOI_A != ktl.cau("hoi_ky_khong_ro", "vi", phrase=_PHRASE_A), _MOI_A)
for _loc in ("en", "ko"):
    _tr_loc = {"hoi_lai": "hai_ky_trung", "phrase": "this morning vs this afternoon"}
    check("a %s: _hoi_ky with the new reason gives the new key" % _loc, appmod._hoi_ky(_loc, _tr_loc) == ktl.cau("hoi_ky_hai_ky_trung", _loc, phrase="this morning vs this afternoon"), appmod._hoi_ky(_loc, _tr_loc))
# --- (b) every other reason: byte as root, swept over the ontology table
_BANG = appmod._bang_hoi_lai_thoi_gian()
check("b: ontology maps hai_ky_trung to the new key", _BANG.get("hai_ky_trung") == "hoi_ky_hai_ky_trung", _BANG.get("hai_ky_trung"))
_P_B = "moc thu e994"
for _ly_do, _ma in sorted(_BANG.items()):
    _want = ktl.cau(_ma, "vi", phrase=_P_B) if _ma in ("hoi_ky_khong_ro", "hoi_ky_hai_ky_trung") else ktl.cau(_ma, "vi")
    check("b reason %s -> %s byte as root" % (_ly_do, _ma), appmod._hoi_ky("vi", {"hoi_lai": _ly_do, "phrase": _P_B}) == _want, appmod._hoi_ky("vi", {"hoi_lai": _ly_do, "phrase": _P_B}))
check("b: unmapped reason falls back to hoi_ky_khong_ro with phrase", appmod._hoi_ky("vi", {"hoi_lai": "ly_do_khong_co_trong_bang_e994", "phrase": _P_B}) == ktl.cau("hoi_ky_khong_ro", "vi", phrase=_P_B), appmod._hoi_ky("vi", {"hoi_lai": "ly_do_khong_co_trong_bang_e994", "phrase": _P_B}))
check("b: khong_ro itself is unchanged", appmod._hoi_ky("ko", {"hoi_lai": "khong_ro", "phrase": _P_B}) == ktl.cau("hoi_ky_khong_ro", "ko", phrase=_P_B), appmod._hoi_ky("ko", {"hoi_lai": "khong_ro", "phrase": _P_B}))
# --- (c)(d)(e) dem_serial first sentence: soan_tra_loi directly
_D = _dt.date
def _kq(ngay, ngay_den, gio="06:00"):
    return {"so_serial": 7, "ngay": ngay, "ngay_den": ngay_den, "gio_tu": gio, "gio_den": gio, "may_ma": "AIRLEAK TEST 1", "may_ten": "Airleak Test 1", "co_nhan": True, "trung": 0, "manual_dong": 0, "manual_qty": 0, "lay_luc": "10:00"}
_MAY_S = "Airleak Test 1 (AIRLEAK TEST 1)"
def _dau(txt):
    return (txt or "").split("\n")[0]
for _loc in ("vi", "en", "ko"):
    _txt = dss.soan_tra_loi(_kq(_D(2026, 10, 17), _D(2026, 10, 19)), _loc)
    _want = ktl.cau("ds_tl_dau_nhieu_ngay", _loc, ap=ktl.cau("ds_ap_co", _loc), n=7, may=_MAY_S, tu="06:00", den="06:00", ngay="17/10-19/10/2026")
    check("c %s: 3-day first sentence is the new key" % _loc, _dau(_txt) == _want, _dau(_txt))
    _win = ktl.dong_khoang_het_ca(_D(2026, 10, 17), "06:00", _D(2026, 10, 20), "06:00", _loc)
    check("c %s: exact window line byte as root" % _loc, _win != "" and _win in _txt, _txt)
    check("c %s: old single-day wording is gone" % _loc, ktl.cau("ds_tl_dau", _loc, ap=ktl.cau("ds_ap_co", _loc), n=7, may=_MAY_S, tu="06:00", den="06:00", ngay="17/10/2026-19/10/2026") not in _txt, _dau(_txt))
_txt7 = dss.soan_tra_loi(_kq(_D(2026, 10, 17), _D(2026, 10, 19), gio="07:00"), "vi")
check("c: hours come from the result (07:00, not hard-coded 06:00)", _dau(_txt7) == ktl.cau("ds_tl_dau_nhieu_ngay", "vi", ap=ktl.cau("ds_ap_co", "vi"), n=7, may=_MAY_S, tu="07:00", den="07:00", ngay="17/10-19/10/2026") and "07:00" in _dau(_txt7), _dau(_txt7))
for _loc in ("vi", "en", "ko"):
    _txt1 = dss.soan_tra_loi(_kq(_D(2026, 10, 19), _D(2026, 10, 19)), _loc)
    check("d %s: single day byte as root" % _loc, _dau(_txt1) == ktl.cau("ds_tl_dau", _loc, ap=ktl.cau("ds_ap_co", _loc), n=7, may=_MAY_S, tu="06:00", den="06:00", ngay="19/10/2026"), _dau(_txt1))
_kq_e = _kq(_D(2026, 12, 30), _D(2027, 1, 2))
_txt_e = dss.soan_tra_loi(_kq_e, "vi")
check("e: cross-year range states both years", _dau(_txt_e) == ktl.cau("ds_tl_dau_nhieu_ngay", "vi", ap=ktl.cau("ds_ap_co", "vi"), n=7, may=_MAY_S, tu="06:00", den="06:00", ngay="30/12/2026-02/01/2027"), _dau(_txt_e))
# --- (a) /analyze e2e: new sentence, 0 MES runs, no table
sys.path.insert(0, HERE)
from fastapi.testclient import TestClient
from app import history
from app.adapters import mes_gateway
from app.ai import llm_router, synthesis
from app.planner import turn_record as _tr_e2e
from _goi_analyze import goi_analyze
_plan_a["entity"] = (ts.tool_by_name("san_luong") or {}).get("entity")
_PLAN_E2E = [_plan_a]
_CALLS_E2E = []
async def _fake_select_e2e(user_input, ctx, locale):
    return copy.deepcopy(_PLAN_E2E[0])
async def _fake_mes_e2e(method, url, *a, **kw):
    params = kw.get("params") or {}
    _CALLS_E2E.append((str(url).split("?")[0], dict(params)))
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}), url=str(url))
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
    _r = goi_analyze(_CLIENT_E2E, "/analyze", json={"input": _CAU_A, "context": {"locale": "vi", "factoryCode": "TMS", "mesToken": "TOK-USER-e994"}, "session_id": "e994-a"}, headers={"Authorization": "Bearer khoa-thu-e994"})
    try:
        _body = _r.json()
    except Exception:
        _body = {}
    _prod = [c for c in _CALLS_E2E if c[0].endswith("/production/search-v2")]
    check("e2e a: HTTP 200 and the answer is the new clear sentence", _r.status_code == 200 and _MOI_A in str(_body.get("chat_text") or ""), (_r.status_code, str(_body.get("chat_text"))[:200]))
    check("e2e a: 0 production MES runs for the duplicate pair", _prod == [], _prod)
    check("e2e a: no result table", [b for b in (_body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"] == [], _body.get("blocks"))
finally:
    ts.select = _REAL_E2E["select"]; mes_gateway.request = _REAL_E2E["req"]
    appmod.context_manager = _REAL_E2E["ctx"]; history.record_exchange = _REAL_E2E["record"]
    llm_router.route_llm = _REAL_E2E["route"]; synthesis.generate_analysis = _REAL_E2E["analysis"]
    _tr_e2e.has_prior_table = _REAL_E2E["prior"]
print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
