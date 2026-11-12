# -*- coding: utf-8 -*-
"""B62e — chay /analyze that (TestClient, MES gia qua httpx.MockTransport) voi MES tra 401/403/601 + statusCode,
in JSON ket qua tung ca. Dung chung cho test_b10f_pha2 / test_b10f_pha3 (goi bang subprocess de khong lan cac ban va
gia cua hai file do). Thay cho cach cu cat ma nguon app.py theo moc chuoi "except MesAuthError as e:".
Khong Groq / MES / DB that. Chay: python tests/_b10f_mes_auth_hanh_vi.py (tu Backend) -> 1 dong JSON.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

SVC = "TOK-OK-b62e-dich-vu-hop-le"
TOK = "TOK-GIA-b62e-nguoi-hoi"

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES",
                                                                              "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b62e-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62e:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402


def _range(tu, den):
    return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
            "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}


# 1B gate F (E158): frame ticket thay selector gia; cau hoi co hau to " " + "b"*n nen khop theo tien to.
_PLANS = {
    "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026": mp.plan(
        "san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS"),
    "What is the production output by line at TMS yesterday please": mp.plan(
        "san_luong", "TMS", fs.calendar("yesterday", "ngay", "truoc"), gb="line", nm="TMS"),
}


def _reply(q):
    for _stem, _plan in _PLANS.items():
        if q == _stem or q.startswith(_stem + " "):
            return _plan
    return None

# (ten ca, http status MES, statusCode MES, co token nguoi hoi, locale)
CA = [
    ("cfg_user_vi", 601, "unauthorized_missing_feature_code", True, "vi"),
    ("cfg_user_en", 601, "unauthorized_missing_feature_code", True, "en"),
    ("cfg_hoa_user_vi", 601, "UNAUTHORIZED_MISSING_FEATURE_CODE", True, "vi"),
    ("cfg_svc_vi", 601, "unauthorized_missing_feature_code", False, "vi"),
    ("tok601_user_vi", 601, "unauthorized_invalid_token", True, "vi"),
    ("tok601_svc_vi", 601, "unauthorized_invalid_token", False, "vi"),
    ("rong601_user_vi", 601, "", True, "vi"),
    ("tok401_user_vi", 401, "unauthorized_invalid_token", True, "vi"),
    ("q403_user_vi", 403, "forbidden", True, "vi"),
    ("q403_svc_vi", 403, "forbidden", False, "vi"),
    # ma gia dinh co chu feature_code nhung la loi QUYEN (MES chua cong bo) -> so khop chuoi con coi la cau hinh
    ("quyen_fc_user_vi", 403, "forbidden_feature_code_not_granted", True, "vi"),
    ("quyen_fc2_user_vi", 403, "user has no permission for featureCode user.get", True, "vi"),
    ("quyen_fc3_user_vi", 403, "<html>403 feature_code denied</html>", True, "vi"),
    ("so601_user_vi", 601, "601", True, "vi"),
]


def main():
    import httpx
    from fastapi.testclient import TestClient

    STATUS = [200]
    CODE = [""]

    async def _handler(req):
        if STATUS[0] != 200:
            return httpx.Response(STATUS[0], json={"statusCode": CODE[0]} if CODE[0] else {})
        return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})

    _goc = httpx.AsyncClient

    def _client_gia(*a, **kw):
        kw.pop("transport", None)
        return _goc(*a, transport=httpx.MockTransport(_handler), **kw)

    httpx.AsyncClient = _client_gia

    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts
    from app.usage import meter

    class _Ctx:
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            return None

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _cam(*a, **k):
        raise RuntimeError("b62e: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b62e"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    fs.install(_reply)  # after the Groq stub: it wraps chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    FINISH = []
    _fin_goc = meter.finish_request

    def _fin(**fields):
        FINISH.append(dict(fields))
        return _fin_goc(**fields)

    meter.finish_request = _fin
    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    cau = {"vi": "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026",
           "en": "What is the production output by line at TMS yesterday please"}
    kq = {}
    for i, (ten, st, code, co_tok, loc) in enumerate(CA):
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        FINISH.clear()
        STATUS[0], CODE[0] = st, code
        ctx = {"locale": loc, "factoryCode": "TMS"}
        if co_tok:
            ctx["mesToken"] = TOK
        try:
            r = goi_analyze(client, "/analyze", khong_token=not co_tok, json={"input": cau[loc] + " " + "b" * (i + 1), "context": ctx},
                            headers={"Authorization": "Bearer " + key})
        finally:
            STATUS[0] = 200
        try:
            b = r.json()
        except Exception:
            b = {}
        kq[ten] = {"http": r.status_code, "error": b.get("error"), "chat_text": b.get("chat_text") or "",
                   "error_code": [f.get("error_code") for f in FINISH]}
    return kq


if __name__ == "__main__":
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        out = main()
    print(json.dumps(out, ensure_ascii=False))
