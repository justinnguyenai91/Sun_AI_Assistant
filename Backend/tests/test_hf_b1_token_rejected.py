# -*- coding: utf-8 -*-
"""HF-B1 - MES rejects the asker's token on one endpoint -> the whole turn is refused (sign in again), no numbers.

Prod 31/10 10:47: /production/search-v2, /work-calendar/search, /gi/shipping/search answered unauthorized_invalid_token
to the user's token, but /productionOrder/search (does not validate the token) still returned 38 records and Sun showed
the totals. Rule: an invalid user token stops the turn with the fixed "sign in to MES again" answer; no endpoint's data
survives, and no path falls back to the service token.

No Groq / real MES / DB. Run: python tests/test_hf_b1_token_rejected.py (from Backend).
"""
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

SVC = "TOK-OK-hfb1-service-valid"
TOK_USER = "TOK-FAKE-hfb1-user-expired"
BIG = 319227  # distinctive number: must never reach the answer once the token is rejected

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES",
                                                                              "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-fake.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "sun-api-key-hfb1-not-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://hfb1:x@127.0.0.1:1/none",
})
sys.path.insert(0, BACKEND)

fails = 0
total = 0
WRONG = []


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        WRONG.append(name)


# endpoints that validate the token (answer 601 to an expired one); everything else answers 200 with data
CHECKING = ("/production/search-v2", "/work-calendar/search", "/gi/shipping/search")
BAD_BODY = {"statusCode": "unauthorized_invalid_token", "message": "fake hfb1"}
CFG_BODY = {"statusCode": "missing_feature_code", "message": "fake hfb1"}


def _record():
    return {"id": 1, "factoryCode": "DJVN", "lineCode": "41", "productCode": "P-HFB1", "itemCode": "P-HFB1",
            "quantity": BIG, "qty": BIG, "outputQty": BIG, "goodQty": BIG, "planQty": BIG,
            "startDate": "2026-10-30 06:00:00", "endDate": "2026-10-30 14:00:00", "workDate": "2026-10-30"}


def _run_unit():
    """Gateway level: one 601 to the asker's token -> later calls of the same turn answer a local 401 without reaching
    MES (adapters raise MesAuthError as for a real rejection); FeatureCode 601 / 403 / service runs do not mark."""
    import httpx
    from app.adapters import auth_plan, mes_gateway, mes_token

    STATUS = {}
    HITS = []

    async def handler(req):
        HITS.append(req.url.path)
        st, body = STATUS.get(req.url.path, (200, {"data": {"content": [_record()]}}))
        return httpx.Response(st, json=body)

    goc = httpx.AsyncClient

    def fake_client(*a, **kw):
        kw.pop("transport", None)
        return goc(*a, transport=httpx.MockTransport(handler), **kw)

    httpx.AsyncClient = fake_client
    try:
        hdr = {"Authorization": "Bearer " + TOK_USER}

        async def turn(first_status, first_body):
            mes_gateway._mem_cache.clear()
            mes_gateway._flight_locks.clear()
            mes_gateway._semaphore = None
            STATUS.clear()
            STATUS["/production/search-v2"] = (first_status, first_body)
            out = {}
            HITS.clear()
            with auth_plan.nguoi_hoi({"mesToken": TOK_USER}):
                r1 = await mes_gateway.request("POST", "http://mes-b.invalid/production/search-v2", json_body={},
                                               headers=dict(hdr), cacheable=False)
                out["first"] = r1.status_code
                r2 = await mes_gateway.request("POST", "http://mes-b.invalid/productionOrder/search",
                                               json_body={}, headers=dict(hdr), cacheable=False)
                out["second"] = r2.status_code
                out["rejected"] = auth_plan.token_rejected()
                out["swallowed"] = auth_plan.loi_khai_bao_bi_nuot()
            out["hits"] = list(HITS)
            return out

        o = asyncio.run(turn(601, BAD_BODY))
        check("u1 601 invalid_token: first response returned to the adapter (%s)" % o, o["first"] == 601)
        check("u1 601 invalid_token: next call of the turn answers 401 locally (%s)" % o, o["second"] == 401
              and o["rejected"] is True)
        check("u1 601 invalid_token: next call never reaches MES (%s)" % o, o["hits"] == ["/production/search-v2"])
        check("u1 not a declaration error: no 500 path (%s)" % o, o["swallowed"] is None)
        o = asyncio.run(turn(401, BAD_BODY))
        check("u2 401: next call answers 401 locally (%s)" % o, o["second"] == 401 and len(o["hits"]) == 1)
        o = asyncio.run(turn(601, CFG_BODY))
        check("u3 601 FeatureCode config error: turn not marked (%s)" % o, o["second"] == 200
              and not o["rejected"] and len(o["hits"]) == 2)
        o = asyncio.run(turn(403, {"statusCode": "FORBIDDEN"}))
        check("u4 403 missing permission: turn not marked (%s)" % o, o["second"] == 200 and not o["rejected"])
        o = asyncio.run(turn(200, {"data": {"content": []}}))
        check("u5 200: turn not marked (%s)" % o, o["second"] == 200 and not o["rejected"])

        # service run (job process, not serving requests): a 601 never marks anything
        async def service_turn():
            mes_gateway._mem_cache.clear()
            mes_gateway._semaphore = None
            STATUS.clear()
            STATUS["/production/search-v2"] = (601, BAD_BODY)
            with auth_plan.dich_vu("kiem_thu: hfb1"):
                h = {"Authorization": auth_plan.authorization(SVC)}
                await mes_gateway.request("POST", "http://mes-b.invalid/production/search-v2", json_body={},
                                          headers=h, cacheable=False)
                r2 = await mes_gateway.request("POST", "http://mes-b.invalid/productionOrder/search",
                                               json_body={}, headers=h, cacheable=False)
                return r2.status_code, auth_plan.loi_khai_bao_bi_nuot()
        if not auth_plan.dang_phuc_vu():
            st, sw = asyncio.run(service_turn())
            check("u6 service run: 601 does not mark the run (%s, %s)" % (st, sw), st == 200 and sw is None)

        # rows of a rejected turn are not kept for follow-ups / CSV; a clean turn still keeps them
        from app.cache import redis_cache
        rc = redis_cache.cache
        KEPT = []

        async def _set(key, value, ttl=None):
            KEPT.append(key)

        async def _delete(key):
            return None
        old_set, old_delete = rc.set, rc.delete
        rc.set, rc.delete = _set, _delete
        try:
            async def keep(reject):
                STATUS.clear()
                if reject:
                    STATUS["/production/search-v2"] = (601, BAD_BODY)
                with auth_plan.nguoi_hoi({"mesToken": TOK_USER}):
                    await mes_gateway.request("POST", "http://mes-b.invalid/production/search-v2", json_body={},
                                              headers=dict(hdr), cacheable=False)
                    await rc.set_last_result("hfb1", [{"qty": BIG}])
            KEPT.clear()
            asyncio.run(keep(True))
            check("u8 rejected turn: last_result not kept (%s)" % KEPT, not any("last_result" in k for k in KEPT))
            KEPT.clear()
            asyncio.run(keep(False))
            check("u9 clean turn: last_result kept (%s)" % KEPT, any(k.endswith(":last_result") for k in KEPT))
        finally:
            rc.set, rc.delete = old_set, old_delete

        # the mark is per turn: a new turn with the same token starts clean
        async def next_turn():
            STATUS.clear()
            with auth_plan.nguoi_hoi({"mesToken": TOK_USER}):
                r = await mes_gateway.request("POST", "http://mes-b.invalid/productionOrder/search", json_body={},
                                              headers=dict(hdr), cacheable=False)
                return r.status_code, auth_plan.loi_khai_bao_bi_nuot()
        st, sw = asyncio.run(next_turn())
        check("u7 next turn is not affected by the previous turn's mark (%s, %s)" % (st, sw), st == 200 and sw is None)
    finally:
        httpx.AsyncClient = goc


def _run_analyze():
    """/analyze end to end: checking endpoints answer 601, /productionOrder/search answers data -> fixed sign-in
    answer, no number, no service token on the wire."""
    import httpx
    from fastapi.testclient import TestClient

    CAP = []

    async def handler(req):
        CAP.append({"path": req.url.path, "auth": req.headers.get("authorization")})
        if any(req.url.path.endswith(p) for p in CHECKING):
            return httpx.Response(601, json=BAD_BODY)
        return httpx.Response(200, json={"data": {"content": [_record()], "totalPages": 1, "totalElements": 1}})

    goc = httpx.AsyncClient

    def fake_client(*a, **kw):
        kw.pop("transport", None)
        return goc(*a, transport=httpx.MockTransport(handler), **kw)

    httpx.AsyncClient = fake_client
    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, khung_tra_loi, llm_router, synthesis

    SAVED = []

    class _Ctx:
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            SAVED.append((kw.get("role"), kw.get("content")))

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _no_groq(*a, **k):
        raise RuntimeError("hfb1: Groq must not be called")

    async def _intent(query):
        return {"intent": "statistic", "source": "hfb1"}

    async def _none(**kw):
        return None

    async def _analysis(**kw):
        return "fake comment"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _no_groq
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _analysis
    appmod.context_manager = _Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **k: "FAKE ANSWER"
    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    expected = {loc: khung_tra_loi.cau("token_het_han", loc) for loc in ("vi", "en", "ko")}
    questions = [
        ("vi", "sản lượng theo line DJVN từ 01/10/2026 đến 05/10/2026", "DJVN"),
        ("vi", "OEE theo line DJVN ngày 30/10/2026", "DJVN"),
        ("en", "output by line for DJVN from 01/10/2026 to 05/10/2026", "DJVN"),
        ("ko", "DJVN 라인별 생산량 2026/10/01 ~ 2026/10/05", "DJVN"),
        ("vi", "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026", "TMS"),
    ]
    for i, (loc, q, fac) in enumerate(questions):
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        CAP.clear()
        SAVED.clear()
        r = goi_analyze(client, "/analyze?session_id=hfb1-%d" % i,
                        json={"input": q, "context": {"locale": loc, "factoryCode": fac, "mesToken": TOK_USER}},
                        headers={"Authorization": "Bearer " + key})
        txt = r.text
        try:
            b = r.json()
        except ValueError:
            b = {}
        hit_checking = any(any(c["path"].endswith(p) for p in CHECKING) for c in CAP)
        tag = "a%d %s %r" % (i + 1, loc, q[:40])
        if not hit_checking:
            # the route never touched a token-checking endpoint: nothing to refuse, only check no service token
            check(tag + ": no service token on the wire", all(c["auth"] == "Bearer " + TOK_USER for c in CAP))
            continue
        check(tag + ": error no_permission (got %s)" % b.get("error"), b.get("error") == "no_permission"
              and "error_ly_do" not in b)
        check(tag + ": fixed sign-in sentence (got %r)" % (b.get("chat_text") or "")[:120],
              b.get("chat_text") == expected[loc])
        check(tag + ": no number from MES in the answer", str(BIG) not in txt and "319.227" not in txt
              and "319,227" not in txt)
        check(tag + ": empty data", (b.get("planner_result") or {}).get("count", 0) == 0)
        check(tag + ": no service token on the wire (%s)" % [c["auth"] for c in CAP][:4],
              all(c["auth"] == "Bearer " + TOK_USER for c in CAP))
        check(tag + ": nothing with the number persisted (%s)" % [s[0] for s in SAVED],
              not any(str(BIG) in str(s[1]) or "319.227" in str(s[1]) for s in SAVED))
    httpx.AsyncClient = goc


def main():
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        _run_unit()
        _run_analyze()
    for w in WRONG:
        print("SAI ", w)
    # run_all reads the last "DAT/CO LOI — n loi / m ca" line as the suite result
    print("%s — %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
