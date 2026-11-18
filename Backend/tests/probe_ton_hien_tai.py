# -*- coding: utf-8 -*-
"""KHOAN-TON-HIEN-TAI-KHOANH-V1 — probe 0$ (chay tay, KHONG vao run_all).

Question: a stock question with NO period — does Sun ask the period back,
what time params go to MES, and does the answer carry "tinh den HH:MM"?

Method (same harness as tests/_b102b_tester_probe.py): real POST /analyze,
the ONE selector LLM call answered by hand-written tickets (as a correct LLM
would return them), MES faked at mes_gateway.request (records URL + params,
returns canned stock rows), DW off, in-memory Redis/context, 0 Groq/MES/DB.
Hangul is written as \\u escapes (BAI 59).

Run: cd Backend && python3 tests/probe_ton_hien_tai.py
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid", "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": "TOK-OK-ton-gia", "OEE_API_TOKEN": "TOK-OK-ton-gia",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-ton-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://ton:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)
# Cut package has no app/ai/groq_keys.py (same gap as earlier rounds): stub it
# in memory so _fake_selector and tool_selector can import it. The stub only
# raises; _fake_selector.install wraps chat_async before any call happens.
import types as _types
import app.ai as _ai_pkg
_groq_stub = _types.ModuleType("app.ai.groq_keys")
async def _chat_stub(*a, **k):
    raise RuntimeError("probe ton: stub groq_keys, no real LLM")
_groq_stub.chat_async = _chat_stub
_groq_stub.has_keys = lambda: True
_groq_stub.soonest_wait = lambda: 0.0
_groq_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_groq_stub.chat_sync = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("probe ton: stub groq_keys, no real LLM"))
_groq_stub.status = lambda: {}
_groq_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _groq_stub
_ai_pkg.groq_keys = _groq_stub
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402
import _ticket_plan as _tp  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

PLANS = {
    "T\u1ed3n kho TMS": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS"),
    "T\u1ed3n kho tr\u00ean line CA01 TMS": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS", pham_vi={"nguon_ton": {"gia_tri": "tren_line", "nguyen_van": "tr\u00ean line"}}),
    "T\u1ed3n kho \u1edf nh\u00e0 cung c\u1ea5p TMS": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS", pham_vi={"nguon_ton": {"gia_tri": "ncc", "nguyen_van": "nh\u00e0 cung c\u1ea5p"}}),
    "T\u1ed3n kho m\u00e3 MAT001 \u1edf TMS": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS", doi_tuong=[{"loai": "vat_tu", "nguyen_van": "MAT001"}]),
    "T\u1ed3n kho cu\u1ed1i th\u00e1ng 10 TMS": mp.plan("ton_kho", "TMS", per=fs.named("cu\u1ed1i th\u00e1ng 10", month="th\u00e1ng 10", year="2026"), cs=["ton_kho"], nm="TMS"),
    "T\u1ed3n kho h\u00f4m qua TMS": mp.plan("ton_kho", "TMS", per=fs.calendar("h\u00f4m qua", "ngay", "truoc"), cs=["ton_kho"], nm="TMS"),
    "T\u1ed3n kho th\u00e1ng 10 TMS": mp.plan("ton_kho", "TMS", per=fs.named("th\u00e1ng 10", month="th\u00e1ng 10"), cs=["ton_kho"], nm="TMS"),
    "Stock in October 2026 at TMS": mp.plan("ton_kho", "TMS", per=fs.named("October 2026", month="October", year="2026"), cs=["ton_kho"], nm="TMS"),
    "TMS 10\uc6d4 \uc7ac\uace0": mp.plan("ton_kho", "TMS", per=fs.named("10\uc6d4", month="10\uc6d4", year="2026"), cs=["ton_kho"], nm="TMS"),
    "T\u1ed3n kho hi\u1ec7n t\u1ea1i TMS": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS"),
    "T\u1ed3n kho b\u00e2y gi\u1edd \u1edf TMS": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS"),
    "What is the stock at TMS?": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS"),
    "Stock at the end of October at TMS": mp.plan("ton_kho", "TMS", per=fs.named("end of October", month="October", year="2026"), cs=["ton_kho"], nm="TMS"),
    "How much stock do we have right now at TMS?": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS"),
    "TMS \uc7ac\uace0\uac00 \uc5bc\ub9c8\ub098 \uc788\ub098\uc694?": mp.plan("ton_kho", "TMS", cs=["ton_kho"], nm="TMS"),
    "10\uc6d4 \ub9d0 TMS \uc7ac\uace0": mp.plan("ton_kho", "TMS", per=fs.named("10\uc6d4 \ub9d0", month="10\uc6d4", year="2026"), cs=["ton_kho"], nm="TMS"),
    "S\u1ea3n l\u01b0\u1ee3ng TMS": mp.plan("san_luong", "TMS", nm="TMS"),
}
CHAIN_PLANS = {("t_theo_sau", "c\u00f2n line CA01 th\u00ec sao?"): mp.plan("ton_kho", "TMS", follow=True, cs=["ton_kho"], nm="TMS", pham_vi={"nguon_ton": {"gia_tri": "tren_line", "nguyen_van": "line CA01"}}), ("t_theo_sau_hien_tai", "c\u00f2n line CA01 th\u00ec sao?"): mp.plan("ton_kho", "TMS", follow=True, cs=["ton_kho"], nm="TMS", pham_vi={"nguon_ton": {"gia_tri": "tren_line", "nguyen_van": "line CA01"}})}
CHAINS = [
    ("t_kho_chung", "vi", ["T\u1ed3n kho TMS"]),
    ("t_kho_line", "vi", ["T\u1ed3n kho tr\u00ean line CA01 TMS"]),
    ("t_kho_ncc", "vi", ["T\u1ed3n kho \u1edf nh\u00e0 cung c\u1ea5p TMS"]),
    ("t_kho_ma", "vi", ["T\u1ed3n kho m\u00e3 MAT001 \u1edf TMS"]),
    ("t_kho_cuoi_t10", "vi", ["T\u1ed3n kho cu\u1ed1i th\u00e1ng 10 TMS"]),
    ("t_kho_hom_qua", "vi", ["T\u1ed3n kho h\u00f4m qua TMS"]),
    ("t_kho_hien_tai", "vi", ["T\u1ed3n kho hi\u1ec7n t\u1ea1i TMS"]),
    ("t_kho_bay_gio", "vi", ["T\u1ed3n kho b\u00e2y gi\u1edd \u1edf TMS"]),
    ("t_stock_en", "en", ["What is the stock at TMS?"]),
    ("t_stock_oct_en", "en", ["Stock at the end of October at TMS"]),
    ("t_stock_now_en", "en", ["How much stock do we have right now at TMS?"]),
    ("t_stock_ko", "ko", ["TMS \uc7ac\uace0\uac00 \uc5bc\ub9c8\ub098 \uc788\ub098\uc694?"]),
    ("t_stock_oct_ko", "ko", ["10\uc6d4 \ub9d0 TMS \uc7ac\uace0"]),
    ("t_theo_sau", "vi", ["T\u1ed3n kho TMS", "c\u00f2n line CA01 th\u00ec sao?"]),
    ("t_kho_t10", "vi", ["T\u1ed3n kho th\u00e1ng 10 TMS"]),
    ("t_stock_oct_en2", "en", ["Stock in October 2026 at TMS"]),
    ("t_stock_oct_ko2", "ko", ["TMS 10\uc6d4 \uc7ac\uace0"]),
    ("t_theo_sau_hien_tai", "vi", ["T\u1ed3n kho hi\u1ec7n t\u1ea1i TMS", "c\u00f2n line CA01 th\u00ec sao?"]),
    ("t_doi_chung_san_luong", "vi", ["S\u1ea3n l\u01b0\u1ee3ng TMS"]),
]
def main():
    import httpx  # noqa: F401
    from fastapi.testclient import TestClient
    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.dw import gio_vn
    from app.planner import context_manager as cm_mod
    print("SERVER_VN_NOW=" + gio_vn.bay_gio().isoformat() + " CURRENT_MONTH=" + gio_vn.bay_gio().strftime("%Y-%m"), flush=True)
    GOI = []
    ROWS = [{"material": {"code": "MAT001", "name": "Vat tu 1"}, "currentQty": 10, "closingQty": 12}, {"material": {"code": "MAT002", "name": "Vat tu 2"}, "currentQty": 5, "closingQty": 6}]

    def _resp(code, body, url):
        try:
            return mes_gateway.CachedResponse(code, body, url=url)
        except TypeError:
            return mes_gateway.CachedResponse(code, body)

    async def _req_gia(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True):
        import asyncio as _aio
        await _aio.sleep(0.01)
        u = str(url)
        p = dict(params or {})
        GOI.append([u.split("?", 1)[0].split(".invalid", 1)[-1], {k: v for k, v in p.items() if k not in ("page", "size")}])
        rows = ROWS if "stock-report" in u else []
        return _resp(200, json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}}), url)
    mes_gateway.request = _req_gia

    class _RedisGia:
        def __init__(self):
            self.d = {}
        async def get(self, k):
            return self.d.get(k)
        async def setex(self, k, ttl, v):
            self.d[k] = v
        async def set(self, k, v, nx=False, ex=None):
            if nx and k in self.d:
                return False
            self.d[k] = v
            return True
        async def delete(self, k):
            self.d.pop(k, None)
        async def exists(self, k):
            return int(k in self.d)
        async def expire(self, k, t):
            return True
    from app.cache import redis_cache as rc_mod
    RG = _RedisGia()
    rc_mod.cache.enabled = True
    rc_mod.cache.redis_client = RG
    KHO = {}
    class _CtxBoNho(cm_mod.ContextManager):
        def __init__(self):
            super().__init__()
            self.luu = []
        async def get_or_create_conversation(self, **kw):
            return None
        async def save_message(self, **kw):
            self.luu.append({"session_id": kw.get("session_id"), "role": kw.get("role"), "content": kw.get("content")})
            return None
        async def recent_messages(self, *a, **kw):
            return []
        async def recent_turns(self, session_id, user_id=None, limit=3, exclude_request_id=None):
            turns = []
            for m in self.luu:
                if m.get("session_id") != session_id:
                    continue
                if m.get("role") == "user":
                    turns.append({"question": m.get("content"), "answer": None})
                elif m.get("role") == "assistant" and turns and turns[-1]["answer"] is None:
                    turns[-1]["answer"] = {"query_type": None, "entity": None, "execution_plan": None, "result_rows": None}
            return turns[-int(limit):] if int(limit) > 0 else []
        async def get_context(self, session_id):
            return dict(KHO.get(session_id) or {})
        async def update_context(self, session_id, updates):
            KHO.setdefault(session_id, {}).update(dict(updates or {}))
            return True

    async def _cam(*a, **k):
        raise RuntimeError("probe ton: khong duoc goi Groq")
    async def _intent(query):
        return {"intent": "statistic", "source": "probe-ton"}
    async def _rong(**kw):
        return None
    async def _pt(**kw):
        return "nhan xet gia"
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    CUR = [""]
    fs.install(lambda q: _tp.to_ticket(CHAIN_PLANS.get((CUR[0], q)) or PLANS.get(q)))
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _CtxBoNho()
    appmod.context_manager = ctxm
    cm_mod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    n_ask = 0
    for ten, loc, luot in CHAINS:
        sid = "ton-" + ten
        CUR[0] = ten
        KHO.pop(sid, None)
        for cau in luot:
            GOI.clear()
            mes_gateway._mem_cache.clear()
            mes_gateway._flight_locks.clear()
            mes_gateway._semaphore = None
            try:
                supply_service._token_cache.clear()
            except Exception:
                pass
            r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": loc, "factoryCode": "TMS", "session_id": sid}}, headers={"Authorization": "Bearer " + key})
            try:
                b = r.json()
            except Exception:
                b = {}
            chat = str(b.get("chat_text") or "")
            dec = b.get("decision") if isinstance(b.get("decision"), dict) else {}
            ask = bool(dec.get("mode") == "clarify" or b.get("needs_period"))
            n_ask += 1 if ask else 0
            rows = (b.get("planner_result") or {}).get("data") if isinstance(b.get("planner_result"), dict) else None
            rec = {"case": ten, "locale": loc, "q": cau, "http": r.status_code, "mode": dec.get("mode"), "ask_back_period": ask, "missing": b.get("missing"), "mes_calls": [json.loads(s) for s in dict.fromkeys(json.dumps(g, ensure_ascii=False, sort_keys=True) for g in GOI)], "has_tinh_den": ("t\u00ednh \u0111\u1ebfn" in chat or "as of" in chat or "\uae30\uc900" in chat), "has_hien_tai_luc": ("hi\u1ec7n t\u1ea1i l\u00fac" in chat or "current, as of" in chat), "has_hhmm": bool(re.search(r"\d{2}:\d{2}", chat)), "row_keys": sorted((rows[0] or {}).keys()) if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None, "chat_text": chat[:600]}
            print(json.dumps(rec, ensure_ascii=False), flush=True)
    print("PROBE_DONE chains=%d ask_back=%d" % (len(CHAINS), n_ask), flush=True)


if __name__ == "__main__":
    main()
