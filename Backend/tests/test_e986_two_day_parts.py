# -*- coding: utf-8 -*-
"""KHOAN-E986-M3-HAI-BUOI-V1 (GS E986 (ii) + E987 (a) + E991): a trong_ngay
frame whose TICKET nguyen_van names two DIFFERENT day-parts must ask back,
never silently answer one merged period. Day-part words live in ontology
khung.buoi_trong_ngay only. Real chain, 0 real LLM / 0 real MES (fake MES
records every call), today fixed at 2026-11-22 07:00 VN via gio_vn hooks:
(a) PHIEU-THAT-E984 row 0 (en, one trong_ngay frame, two day-parts) ->
    ask-back, 0 MES runs; row 1 (ko, already khong_ro on the root) ->
    frame and plan byte as root. Self vi/en two-part frames also ask back.
(b) PHIEU-THAT-E977 row 6 (vi, duplicate hai_ky, E984) -> still ask-back.
(c) one day-part alone (vi/en) -> byte as root; an explicit hour range
    (ticket carries gio start/end spans) -> byte as root, 08:00-14:00.
    The hour distinction is read from the ticket gio_*_nguyen_van fields.
(d) shift comparison (E977 last row, ky_lich frame) -> byte as root.
(e) GS E991: a khoang frame whose tu/den endpoints name day-parts is ONE
    range -> frame and plan byte as root (kieu/tu/den fields decide).
(f) the guard reads the TICKET nguyen_van, not the user sentence.
Run: python tests/test_e986_two_day_parts.py (from Backend).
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
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e986", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e986", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope(*a, **k):
    raise RuntimeError("e986: Groq must not be called")
def _nope_sync(*a, **k):
    raise RuntimeError("e986: Groq must not be called")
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
def _tg_of(kk):
    return (kk or {}).get("thoi_gian") or {}
def _leg_tg(leg):
    return (leg.get("khung") or {}).get("thoi_gian") or {}
_TG_BASE = {"kieu": "trong_ngay", "nguyen_van": "", "don_vi": "", "vi_tri": "nay", "ngay_tuan": "", "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "chot": "", "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
def _tk(tg, **kw):
    d = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"], "nha_may": "TMS", "nha_may_nguyen_van": "TMS", "thoi_gian": tg}
    d.update(kw)
    return d
def _tg(**kw):
    d = dict(_TG_BASE)
    d.update(kw)
    return d
# --- (a) real en ticket: two day-parts in one trong_ngay frame -> ask back
_E984 = json.load(open(os.path.join(BACKEND, "..", "docs", "phien", "PHIEU-THAT-E984.json"), encoding="utf-8"))
_R0 = _E984[0]
_leg_a, _kk_a, _plan_a = _chain(_R0["ticket"], _R0["question"])
check("a premise: adapter keeps one trong_ngay frame (no hai_ky)", _leg_tg(_leg_a).get("kieu") == "trong_ngay" and (_leg_a.get("khung") or {}).get("hai_ky") is None, _leg_tg(_leg_a))
check("a: kiem_khung thoi_gian is the khong_ro ask-back, phrase kept", _tg_of(_kk_a) == {"kieu": "khong_ro", "nguyen_van": "this morning vs this afternoon"}, _tg_of(_kk_a))
check("a: plan keeps the period ask-back gate", appmod._needs_period_question(_plan_a, {}, time_result=_plan_a.get("time_result")), _plan_a.get("time_result"))
_TR_A = _plan_a.get("time_result") or {}
check("a: ask-back sentence is the existing hoi_ky_khong_ro key", appmod._hoi_ky("en", _TR_A) == ktl.cau("hoi_ky_khong_ro", "en", phrase=_TR_A.get("phrase") or ""), appmod._hoi_ky("en", _TR_A))
_R1 = _E984[1]
_leg_a1, _kk_a1, _plan_a1 = _chain(_R1["ticket"], _R1["question"])
check("a ko: kiem frame byte as root (already khong_ro)", _tg_of(_kk_a1) == _leg_tg(_leg_a1), _tg_of(_kk_a1))
check("a ko: plan time_result byte as root", (_plan_a1.get("time_result") or {}).get("hoi_lai") == "khong_ro", _plan_a1.get("time_result"))
for _tag, _nv, _cau in (("vi", "sang nay so voi chieu nay", "san luong sang nay so voi chieu nay"), ("en-toi", "this morning vs this evening", "TMS output this morning vs this evening")):
    _leg_x, _kk_x, _plan_x = _chain(_tk(_tg(nguyen_van=_nv)), _cau)
    check("a %s: two day-parts ask back" % _tag, _tg_of(_kk_x).get("kieu") == "khong_ro" and (_plan_x.get("time_result") or {}).get("hoi_lai") == "khong_ro", _tg_of(_kk_x))
# --- (b) E977 row 6: duplicate hai_ky still asks back (E984)
_E977 = json.load(open(os.path.join(BACKEND, "..", "docs", "phien", "PHIEU-THAT-E977.json"), encoding="utf-8"))
_R6 = _E977["rows"][6]
_leg_b, _kk_b, _plan_b = _chain(_R6["ticket"], _R6["question"])
check("b: kiem_khung carries no hai_ky and thoi_gian asks back", isinstance(_kk_b, dict) and "hai_ky" not in _kk_b and _tg_of(_kk_b).get("kieu") == "khong_ro", _tg_of(_kk_b))
check("b: plan hai_ky is None and ask-back gate on", _plan_b.get("hai_ky") is None and appmod._needs_period_question(_plan_b, {}, time_result=_plan_b.get("time_result")), _plan_b.get("time_result"))
# --- (c) single day-part: byte as root
for _tag, _nv, _cau in (("vi", "sang nay", "san luong sang nay"), ("en", "this morning", "TMS output this morning")):
    _leg_c, _kk_c, _plan_c = _chain(_tk(_tg(nguyen_van=_nv)), _cau)
    check("c %s: single day-part frame byte as root" % _tag, _tg_of(_kk_c) == _leg_tg(_leg_c) and _tg_of(_kk_c).get("kieu") == "trong_ngay", _tg_of(_kk_c))
    _TR_C = _plan_c.get("time_result") or {}
    check("c %s: resolves today 06:00-07:00 as root" % _tag, (_TR_C.get("from"), _TR_C.get("to"), _TR_C.get("gio_tu"), _TR_C.get("gio_den")) == ("2026-11-22", "2026-11-22", "06:00", "07:00"), _TR_C)
# --- (c) explicit hour range: two day-part words but ticket hour spans -> byte as root
_leg_h, _kk_h, _plan_h = _chain(_tk(_tg(nguyen_van="tu 8h sang den 2h chieu", bat_dau="gio", ket_thuc="gio", gio_bat_dau_nguyen_van="8h sang", gio_ket_thuc_nguyen_van="2h chieu")), "san luong tu 8h sang den 2h chieu")
check("c hours: frame byte as root", _tg_of(_kk_h) == _leg_tg(_leg_h) and _tg_of(_kk_h).get("kieu") == "trong_ngay", _tg_of(_kk_h))
_TR_H = _plan_h.get("time_result") or {}
check("c hours: resolves 08:00-14:00 as root", (_TR_H.get("gio_tu"), _TR_H.get("gio_den"), _TR_H.get("do_chi_tiet")) == ("08:00", "14:00", "trong_ngay:gio"), _TR_H)
# --- (d) shift comparison, ky_lich frame: byte as root
_RD = _E977["rows"][-1]
_leg_d, _kk_d, _plan_d = _chain(_RD["ticket"], _RD["question"])
check("d: shift frame byte as root", _tg_of(_kk_d) == _leg_tg(_leg_d) and _tg_of(_kk_d).get("kieu") == "ky_lich", _tg_of(_kk_d))
_TR_D = _plan_d.get("time_result") or {}
check("d: resolves yesterday 2026-11-21 as root", (_TR_D.get("from"), _TR_D.get("to")) == ("2026-11-21", "2026-11-21"), _TR_D)
# --- (e) khoang with day-part endpoints: ONE range, byte as root
for _tag, _nv, _tu, _den, _cau in (("vi", "tu toi qua den sang nay", "toi qua", "sang nay", "san luong tu toi qua den sang nay"), ("en", "from last night to this morning", "last night", "this morning", "TMS output from last night to this morning")):
    _leg_e, _kk_e, _plan_e = _chain(_tk(_tg(kieu="khoang", nguyen_van=_nv, tu_nguyen_van=_tu, den_nguyen_van=_den, vi_tri="")), _cau)
    check("e %s: khoang frame byte as root" % _tag, _tg_of(_kk_e) == _leg_tg(_leg_e) and _tg_of(_kk_e).get("kieu") == "khoang", _tg_of(_kk_e))
    check("e %s: plan byte as root (khoang_la ask-back of the root)" % _tag, (_plan_e.get("time_result") or {}).get("hoi_lai") == "khoang_la", _plan_e.get("time_result"))
# --- (f) sentence names two parts, ticket frame names one: byte as root
_leg_f, _kk_f, _plan_f = _chain(_tk(_tg(nguyen_van="sang nay")), "san luong sang nay so voi chieu nay")
check("f: guard reads the ticket phrase only, frame byte as root", _tg_of(_kk_f) == _leg_tg(_leg_f) and _tg_of(_kk_f).get("kieu") == "trong_ngay", _tg_of(_kk_f))
# --- /analyze e2e: (a) asks back with 0 MES runs
sys.path.insert(0, HERE)
from fastapi.testclient import TestClient
from app import history
from app.adapters import mes_gateway
from app.ai import llm_router, synthesis
from app.planner import turn_record as _tr_e2e
from _goi_analyze import goi_analyze
ts._khung_luot.set(None)
ts._thoi_gian_luot.set(None)
_plan_a["entity"] = (ts.tool_by_name("san_luong") or {}).get("entity")
_PLAN_E2E = [_plan_a]
_CALLS_E2E = []
async def _fake_select_e2e(user_input, ctx, locale):
    return copy.deepcopy(_PLAN_E2E[0])
async def _fake_mes_e2e(method, url, *a, **kw):
    params = kw.get("params") or {}
    _CALLS_E2E.append((str(url).split("?")[0], dict(params)))
    frm = str(params.get("from") or "")
    row = {"lineCode": "L1", "lineName": "Line 1", "qty": 111, "goodQty": 111, "productionQty": 111, "actualQty": 111, "date": frm, "productionDate": frm}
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
def _tables(body):
    return [b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]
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
    _CALLS_E2E.clear()
    _r = goi_analyze(_CLIENT_E2E, "/analyze", json={"input": _R0["question"], "context": {"locale": "en", "factoryCode": "TMS", "mesToken": "TOK-USER-e986"}, "session_id": "e986-a"}, headers={"Authorization": "Bearer khoa-thu-e986"})
    try:
        _st, _body = _r.status_code, _r.json()
    except Exception:
        _st, _body = _r.status_code, {}
    check("e2e a: HTTP 200 and the answer is the period ask-back", _st == 200 and ktl.cau("hoi_ky_khong_ro", "en", phrase=_TR_A.get("phrase") or "") in str(_body.get("chat_text") or ""), (_st, str(_body.get("chat_text"))[:200]))
    check("e2e a: 0 MES calls", _CALLS_E2E == [], _CALLS_E2E)
    check("e2e a: no result table", _tables(_body) == [], _tables(_body))
finally:
    ts.select = _REAL_E2E["select"]; mes_gateway.request = _REAL_E2E["req"]
    appmod.context_manager = _REAL_E2E["ctx"]; history.record_exchange = _REAL_E2E["record"]
    llm_router.route_llm = _REAL_E2E["route"]; synthesis.generate_analysis = _REAL_E2E["analysis"]
    _tr_e2e.has_prior_table = _REAL_E2E["prior"]
print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
