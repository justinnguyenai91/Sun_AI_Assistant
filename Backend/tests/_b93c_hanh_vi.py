# -*- coding: utf-8 -*-
"""B93c — probe cua test_b93c.py: /analyze that (TestClient), MES gia o tang httpx (MockTransport gan vao moi
httpx.AsyncClient) nen mes_gateway (cache, single-flight), adapter va dich vu deu chay that. 0 Groq / MES / DB.

Doi so 1 = thu muc Backend can chay (cay hien tai, ban 15fb58b giai nen, hay ban sao dot bien trong mkdtemp).
In 1 dong JSON: ket qua tung ca + toan bo log (muc DEBUG) de test tim token.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import io
import json
import os
import sys

BACKEND = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SVC = "TOK-SVC-b93c-dich-vu-bi-mat"
TOK = "TOK-USER-b93c-nguoi-hoi-bi-mat"

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "HIEU_CAU_KHUNG"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b93c", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b93c:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402

CAU = {
    "sl": {"vi": "sản lượng TMS tháng 9/2026", "en": "show the production output at TMS for September 2026",
           "ko": "TMS 2026년 9월 생산량 보여줘"},
    "oee": {"vi": "OEE TMS tháng 9/2026", "en": "show OEE at TMS for September 2026",
            "ko": "TMS 2026년 9월 OEE 보여줘"},
    "dung": {"vi": "loss time theo máy TMS tháng 9/2026", "en": "show machine loss time at TMS for September 2026",
             "ko": "TMS 2026년 9월 설비별 loss time 보여줘"},
    # B105 (deliberate): vehicle question re-routed, guard now refuses month+processType for production
    "loi": {"vi": "tỷ lệ lỗi theo line TMS tháng 9/2026",
            "en": "show the defect rate by line at TMS for September 2026",
            "ko": "TMS 2026년 9월 라인별 불량률 보여줘"}, 
}

# 1B gate F (E158): frame ticket thay selector gia; thang 9/2026 dat ten.
# "ty le loi" = defect_percent (duong join); dung may nhom theo may (equipment).
# E158 V2: vi month/year split (see _b93_mes_loi_http_hanh_vi.py): the whole "tháng 9/2026"
# string in thang_nguyen_van is misread by a pre-04/11 _parse_truong on the snapshot tree.
_T9 = {"vi": fs.named("tháng 9/2026", month="tháng 9", year="2026"), "en": mp.named("September 2026"), "ko": mp.named("2026년 9월")}
_PLANS = {}
for _loai, _tool, _gb, _cs in (("sl", "san_luong", None, None), ("oee", "oee", None, None),
                               ("dung", "dung_may", "equipment", None),
                               ("loi", "loi", "line", ["defect_percent"])):
    for _loc in ("vi", "en", "ko"):
        _kw = {"gb": _gb} if _gb else {}
        if _cs:
            _kw["cs"] = _cs
        _PLANS[CAU[_loai][_loc]] = mp.plan(_tool, "TMS", _T9[_loc], nm="TMS", **_kw)
# Than HTML cua proxy LAP LAI token + query (kieu trang loi nginx/WAF) -> log khong duoc chua
HTML = ("<html><head><title>502 Bad Gateway</title></head><body>upstream %s Authorization: Bearer %s "
        "?token=%s</body></html>")
# kieu MES: html (200 + HTML), cut (200 + JSON cut ngang), rong (200 + than rong), h500 (500 + than lap token),
# ok (200 + JSON hop le, 0 dong)
KIEU = ("html", "cut", "rong", "h500", "ok")


def tat_ca_ca():
    return [("%s_%s_%s" % (loai, loc, k), loai, loc, k) for loai in CAU for loc in ("vi", "en", "ko") for k in KIEU] + \
        [("cache_%s" % loai, loai, "vi", "cache") for loai in CAU]


def main():
    import httpx
    from fastapi.testclient import TestClient

    from app.adapters import mes_gateway
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts

    MODE = ["ok"]
    GOI = []

    def _xu_ly(req):
        GOI.append(str(req.url).split("?", 1)[0])
        k = MODE[0]
        if k == "html":
            return httpx.Response(200, text=HTML % (req.url, TOK, SVC), headers={"content-type": "text/html"})
        if k == "cut":
            return httpx.Response(200, text='{"data": {"content": [{"lineCode": "L1", "qty": 1')
        if k == "rong":
            return httpx.Response(200, text="")
        if k == "h500":
            return httpx.Response(500, text=HTML % (req.url, TOK, SVC))
        return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})

    _goc_init = httpx.AsyncClient.__init__

    def _init(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(_xu_ly)
        _goc_init(self, *a, **kw)

    httpx.AsyncClient.__init__ = _init

    class _Ctx:
        def __init__(self):
            self.luu = []

        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            self.luu.append({"role": kw.get("role"), "content": kw.get("content")})

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _cam(*a, **k):
        raise RuntimeError("b93c: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b93c"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]

    def _hoi(ten, loai, loc):
        r = goi_analyze(client, "/analyze", json={"input": CAU[loai][loc], "context": {"locale": loc, "factoryCode": "TMS",
                                                                             "mesToken": TOK},
                                          "session_id": "b93c-" + ten},
                        headers={"Authorization": "Bearer " + key})
        try:
            b = r.json()
        except Exception:
            b = {}
        return {"http": r.status_code, "error": b.get("error"), "chat_text": b.get("chat_text") or "",
                "raw": r.text, "so_dong": ((b.get("planner_result") or {}).get("count"))}

    def _xoa():
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        from app.adapters import oee_service
        oee_service._service = None

    kq = {}
    for ten, loai, loc, k in tat_ca_ca():
        _xoa()
        GOI.clear()
        ctxm.luu.clear()
        if k == "cache":
            # HTML roi MES binh thuong lai: cau thu hai phai goi MES lai (than hong khong nam trong cache)
            MODE[0] = "html"
            a = _hoi(ten + "-1", loai, loc)
            n1 = len(GOI)
            MODE[0] = "ok"
            b = _hoi(ten + "-2", loai, loc)
            kq[ten] = {"lan1": a, "lan2": b, "goi1": n1, "goi2": len(GOI) - n1}
        else:
            MODE[0] = k
            kq[ten] = dict(_hoi(ten, loai, loc), goi=len(GOI),
                           luu=[x["content"] for x in ctxm.luu if x.get("role") == "assistant"])
        MODE[0] = "ok"
    return kq


if __name__ == "__main__":
    import logging
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        logging.basicConfig(stream=_log, level=logging.DEBUG, force=True)
        for _n in ("httpx", "httpcore", "asyncio", "multipart"):
            logging.getLogger(_n).setLevel(logging.WARNING)
        out = main()
    print("KQ=" + json.dumps({"kq": out, "log": _log.getvalue()}, ensure_ascii=False))
