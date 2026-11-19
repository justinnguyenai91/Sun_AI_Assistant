# -*- coding: utf-8 -*-
"""KHOAN-DA-NHA-MAY-TOI V1 (M2): the profile factory must win over the session
factory when the question says "my factory" and names no factory itself.

Reproduction of test_ca_nhan B6 on the ticket path, without Docker: the profile
is faked (ca_nhan.doc), the selector answers with a ticket whose factory is
empty (no factory named in the question), MES is faked (DJVN + a TMS-only token
-> 403, everything else -> 200). Cases, all via POST /analyze:
  1. profile DJVN + session TMS + "nha may toi" + TMS-only token -> blocked,
     MES called at DJVN only, same error as asking DJVN directly.
  2. same question, token with DJVN access -> MES called at DJVN, no error.
  3. control: question names TMS explicitly, profile DJVN -> TMS, not DJVN.
  4. no profile + "nha may toi" -> needs_profile, 0 MES calls (recorded
     pre-existing behaviour, not changed by this round).
  5. English "my factory" (already recognised by ca_nhan) -> same as case 1.

Run: python tests/test_m2_my_factory_ticket.py (from Backend).
"""
import io
import json
import os
import secrets
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.setdefault("BACKEND", "groq")
os.environ.setdefault("API_KEYS", "khoa-thu-m2-myfac")
os.environ.setdefault("RATE_LIMIT", "100000")
os.environ.setdefault("ALLOW_ORIGINS", "http://localhost")
os.environ.setdefault("PORT", "8000")
os.environ.setdefault("REDIS_ENABLED", "false")
os.environ.setdefault("TOOL_SCHEMA_ENABLED", "true")
os.environ.setdefault("DW_READ_ENABLED", "false")
os.environ.setdefault("DATABASE_ENABLED", "false")
os.environ.setdefault("MES_FACTORY_BASE_URLS", json.dumps(
    {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}))
os.environ.setdefault("EXTERNAL_API_BASE_URL", "http://khong-duoc-dung:1")
os.environ.setdefault("EXTERNAL_API_PREFIX", "/api/rest/v1")
os.environ.setdefault("EXTERNAL_API_TOKEN", "tok-dich-vu-m2-myfac")
for _k in ("DATABASE_URL", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
           "MES_FACTORY_API_CODES", "ADMIN_API_KEY"):
    os.environ.pop(_k, None)

from _goi_analyze import goi_analyze  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _ticket as tk  # noqa: E402

API_KEY = "khoa-thu-m2-myfac"
PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TOK_ONLY_TMS = "tok-chi-tms-m2-myfac"
TOK_DJVN = "tok-co-djvn-m2-myfac"
PROFILES = {"d@x": {"factory_code": "DJVN", "line_code": None, "model_code": None}}

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Mes:
    def __init__(self):
        self.calls = []

    async def request(self, method, url, *a, **kw):
        from app.adapters import mes_gateway

        h = dict(kw.get("headers") or {})
        self.calls.append((url, h.get("Authorization")))
        if url.startswith(PROD_DJVN) and h.get("Authorization") == "Bearer " + TOK_ONLY_TMS:
            return mes_gateway.CachedResponse(403, json.dumps({"statusCode": "forbidden"}))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
PLANS = []


def _ticket_for(q):
    """Ticket a correct selector emits: tool + named month; factory only when
    the question names one (" DJVN" / " TMS"). "nha may toi" names none."""
    if not isinstance(q, str):
        return None
    if "sản lượng" not in q and "production quantity" not in q:
        return None
    # E674 (a): the month frame must be in the question's own language, or
    # kiem_khung drops it (nguyen_van is not a substring of the question)
    # and the app asks back for the period -- that was the English case.
    if "production quantity" in q:
        tf = tk.named_day("September 2026", month="September", year="2026")
    else:
        tf = tk.named_day("tháng 9/2026", month="tháng 9", year="2026")
    factory = "DJVN" if " DJVN" in q else ("TMS" if " TMS" in q else "")
    return tk.ticket("san_luong", factory=factory, tf=tf)


def main():
    from app import app as appmod
    from app import ca_nhan as cn
    from app import history
    from app.adapters import mes_gateway
    from app.ai import groq_keys, llm_router, synthesis
    from fastapi.testclient import TestClient

    real = {"req": mes_gateway.request, "has_keys": groq_keys.has_keys,
            "chat_async": groq_keys.chat_async,             "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager,
            "record": history.record_exchange, "route": llm_router.route_llm,
            "data_phase": appmod.planner._data_phase, "doc": cn.doc}
    real_dp = real["data_phase"]

    async def spy(execution_plan):
        PLANS.append(json.loads(json.dumps(execution_plan, default=str)))
        return await real_dp(execution_plan)

    async def chat_async(payload, timeout):
        raise RuntimeError("m2-myfac: Groq must not be called")


    async def analysis(**kw):
        return "nhan xet gia"

    async def record(**kw):
        return None

    async def fake_doc(uid):
        return True, dict(PROFILES.get(uid) or {})

    def H(key=API_KEY):
        return {"Authorization": "Bearer " + key}

    def ask(c, text, user=None, fac=None, token=None):
        MES.calls = []
        PLANS.clear()
        Ctx.saved = {}
        ctx = {"locale": "vi", "session_id": "m2-myfac-" + secrets.token_hex(3)}
        if user is not None:
            ctx["userId"] = user
        if fac:
            ctx["factoryCode"] = fac
        if token:
            ctx["mesToken"] = token
        r = goi_analyze(c, "/analyze", json={"input": text, "context": ctx}, headers=H())
        try:
            body = r.json()
        except Exception:  # noqa: BLE001
            body = {}
        return r.status_code, body

    def plan_factory():
        return [((p.get("filters") or {}).get("factoryCode")) for p in PLANS]

    try:
        mes_gateway.request = MES.request
        groq_keys.has_keys = lambda: True
        groq_keys.chat_async = chat_async
        fs.install(_ticket_for)
        synthesis.generate_analysis = analysis
        appmod.context_manager = Ctx()
        history.record_exchange = record
        llm_router.route_llm = lambda messages, *a, **kw: "TRA LOI GIA"
        appmod.planner._data_phase = spy
        cn.doc = fake_doc
        with TestClient(appmod.app, raise_server_exceptions=False) as c:
            code, b_ref = ask(c, "sản lượng theo line DJVN tháng 9/2026",
                              user="khong-ho-so@x", token=TOK_ONLY_TMS)
            check("ref DJVN truc tiep + token chi TMS -> bi chan, goi DJVN",
                  bool(b_ref.get("error")) and bool(MES.calls)
                  and all(u.startswith(PROD_DJVN + "/") for u, _ in MES.calls))
            ref_err = b_ref.get("error")
            code, b = ask(c, "sản lượng nhà máy tôi tháng 9/2026",
                          user="d@x", fac="TMS", token=TOK_ONLY_TMS)
            check("1 'nha may toi' ho so DJVN + phien TMS -> chi goi DJVN, khong TMS (%s)"
                  % [u for u, _ in MES.calls][:2],
                  bool(MES.calls) and all(u.startswith(PROD_DJVN + "/") for u, _ in MES.calls))
            check("1 ke hoach nha may DJVN (%s)" % plan_factory(),
                  bool(PLANS) and all(str(x or "").upper() == "DJVN" for x in plan_factory()))
            check("1 bi chan nhu hoi thang DJVN (%s)" % b.get("error"),
                  bool(b.get("error")) and b.get("error") == ref_err
                  and not (b.get("planner_result") or {}).get("data"))
            code, b = ask(c, "sản lượng nhà máy tôi tháng 9/2026",
                          user="d@x", fac="TMS", token=TOK_DJVN)
            check("2 token co DJVN -> goi DJVN, khong bi chan (%s)" % b.get("error"),
                  bool(MES.calls) and all(u.startswith(PROD_DJVN + "/") for u, _ in MES.calls)
                  and not b.get("error"))
            check("2 ke hoach nha may DJVN (%s)" % plan_factory(),
                  bool(PLANS) and all(str(x or "").upper() == "DJVN" for x in plan_factory()))
            code, b = ask(c, "sản lượng nhà máy TMS tháng 9/2026",
                          user="d@x", fac="TMS", token=TOK_ONLY_TMS)
            check("3 cau neu TMS ro, ho so DJVN -> TMS (%s)" % [u for u, _ in MES.calls][:2],
                  bool(MES.calls) and all(u.startswith(PROD_TMS + "/") for u, _ in MES.calls))
            check("3 ke hoach nha may TMS (%s)" % plan_factory(),
                  bool(PLANS) and all(str(x or "").upper() == "TMS" for x in plan_factory()))
            code, b = ask(c, "sản lượng nhà máy tôi tháng 9/2026",
                          user="khong-ho-so@x", fac="TMS", token=TOK_ONLY_TMS)
            check("4 khong ho so + 'nha may toi' -> needs_profile, 0 MES (%s)"
                  % b.get("chat_text"),
                  b.get("needs_profile") is True and not MES.calls)
            code, b = ask(c, "production quantity of my factory in September 2026",
                          user="d@x", fac="TMS", token=TOK_ONLY_TMS)
            check("5 'my factory' ho so DJVN + phien TMS -> chi goi DJVN (%s)"
                  % [u for u, _ in MES.calls][:2],
                  bool(MES.calls) and all(u.startswith(PROD_DJVN + "/") for u, _ in MES.calls)
                  and b.get("error") == ref_err)
    finally:
        mes_gateway.request = real["req"]
        groq_keys.has_keys = real["has_keys"]
        groq_keys.chat_async = real["chat_async"]
        synthesis.generate_analysis = real["analysis"]
        appmod.context_manager = real["ctx"]
        history.record_exchange = real["record"]
        llm_router.route_llm = real["route"]
        try:
            del appmod.planner._data_phase
        except AttributeError:
            pass
        cn.doc = real["doc"]

    print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, n))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

