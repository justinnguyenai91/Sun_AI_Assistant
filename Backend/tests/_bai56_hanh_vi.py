# -*- coding: utf-8 -*-
"""BAI 56 — chay /analyze that (TestClient) voi MES gia qua httpx.MockTransport: cau chat -> /analyze -> nhanh tra loi
loi MES (mes_http_error, mes_unreachable, mes_du_lieu_hong, mes_unauthorized), khong quyen (no_permission) va chan so
(chan_so thay cau LLM co so la bang cau co dinh), moi cai o ba ngon ngu vi/en/ko, tren NHIEU loai cau hoi.
In 1 dong JSON. Doi so 1 = thu muc Backend can chay (cay hien tai hay ban 552ba3f3 giai nen tam, de chung minh DO).
0 Groq, 0 MES, 0 DB.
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

SVC = "TOK-OK-bai56-dich-vu-hop-le"
TOK = "TOK-GIA-bai56-nguoi-hoi-bi-mat"

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "HIEU_CAU_KHUNG"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai56", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai56:x@127.0.0.1:1/khong_co",
    "KIEM_SO_CHAN": "1",
})
sys.path.insert(0, BACKEND)

# nhieu loai cau hoi (cung lop "chat -> /analyze -> MES loi") — khac cac ca ten trong de bai (nhap/xuat kho)
CAU = {
    "sl": {"vi": "sản lượng TMS tháng 9/2026", "en": "show the production output at TMS for September 2026",
           "ko": "TMS 2026년 9월 생산량 보여줘"},
    "oee": {"vi": "OEE TMS tháng 9/2026", "en": "show OEE at TMS for September 2026",
            "ko": "TMS 2026년 9월 OEE 보여줘"},
    "dung": {"vi": "loss time theo máy TMS tháng 9/2026", "en": "show machine loss time at TMS for September 2026",
             "ko": "TMS 2026년 9월 설비별 loss time 보여줘"},
    "nhap": {"vi": "nhập kho mua hàng TMS tháng 9/2026",
             "en": "show the purchase goods receipt at TMS in September 2026",
             "ko": "TMS 2026년 9월 goods receipt 보여줘"},
}
HTML = "<html><head><title>502 Bad Gateway</title></head><body>proxy loi</body></html>"
# kieu MES: html (200 + HTML) -> mes_du_lieu_hong; h500 (500) -> mes_http_error; conn (ConnectTimeout) ->
# mes_unreachable; q403 / q401 / q601 -> khong quyen / token; ok (200 + du lieu that) cho nhanh chan so
KIEU = ("html", "h500", "conn", "q403", "q401", "q601")

# E158: the selector is faked with the ticket a correct selector emits for each question above (tool, the
# named month, factory TMS as typed, the split the question asks for); the legacy no-ticket path is gone.
_TOOL = {"sl": ("san_luong", ["actual_production_qty"], []), "oee": ("oee", ["oee"], []),
         "dung": ("dung_may", ["loss_minutes"], ["equipment"]), "nhap": ("nhap_kho", [], [])}
_MONTH = {"vi": ("tháng 9/2026", "tháng 9"), "en": ("September 2026", "September"), "ko": ("2026년 9월", "9월")}


def _ticket_for(q):
    import _ticket as tk
    for loai, by_loc in CAU.items():
        for loc, text in by_loc.items():
            if q == text:
                tool, metrics, group_by = _TOOL[loai]
                words, month = _MONTH[loc]
                return tk.ticket(tool, metrics=metrics, factory="TMS", group_by=group_by,
                                 tf=tk.named_day(words, month=month, year="2026"))
    return None


def tat_ca_ca():
    out = []
    for loai in CAU:
        for loc in ("vi", "en", "ko"):
            for k in KIEU:
                for tok in (True, False):
                    out.append(("%s_%s_%s_%s" % (loai, loc, k, "user" if tok else "svc"), loai, loc, k, tok))
    # locale la (fr / ja) -> luat C24L: ra tieng Anh nhu "en"; di qua ca duong MES loi lan chan so
    for loc in ("fr", "ja"):
        for k in KIEU:
            out.append(("sl_%s_%s_user" % (loc, k), "sl", loc, k, True))
    for loc in ("vi", "en", "ko", "fr", "ja"):
        out.append(("chanso_%s" % loc, "nhap", loc, "ok", True))
    return out


def main(chon):
    import httpx
    from fastapi.testclient import TestClient

    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import chan_so, groq_keys, llm_router, synthesis

    MODE = ["ok"]

    def _body_ok():
        rows = [{"grDate": "2026-09-0%d" % (i + 1), "material": {"code": "MAT-%d" % i, "name": "Vat tu %d" % i},
                 "supplier": {"code": "SUP-%d" % i, "name": "NCC %d" % i},
                 "qty": 10 * (i + 1), "quantity": 10 * (i + 1), "grQty": 10 * (i + 1)} for i in range(3)]
        return {"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}}

    def _xu_ly(req):
        k = MODE[0]
        if k == "html":
            return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})
        if k == "h500":
            return httpx.Response(500, text=HTML)
        if k == "conn":
            raise httpx.ConnectTimeout("bai56 gia lap", request=req)
        if k == "q403":
            return httpx.Response(403, json={"statusCode": "forbidden"})
        if k == "q401":
            return httpx.Response(401, json={"statusCode": "unauthorized_invalid_token"})
        if k == "q601":
            return httpx.Response(601, json={"statusCode": "unauthorized_missing_feature_code"})
        return httpx.Response(200, json=_body_ok())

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
        raise RuntimeError("bai56: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "bai56"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        # nhanh chan so: LLM "viet" mot so la (987654) -> chan_so thay bang cau co dinh (viet lai that bai: khong Groq)
        chan_so.danh_dau_llm()
        return "Tong cong co 987654 phieu nhap kho trong thang."

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    import _fake_selector as fs
    fs.install(_ticket_for)  # E158: only the selector call is answered; every other Groq call still raises
    synthesis._groq_chat = _cam
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for ten, loai, loc, k, tok in tat_ca_ca():
        if chon and ten not in chon:
            continue
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        try:
            supply_service._token_cache.clear()
        except Exception:
            pass
        try:
            from app.adapters import oee_service
            oee_service._service = None
        except Exception:
            pass
        ctxm.luu.clear()
        MODE[0] = k
        ctx = {"locale": loc, "factoryCode": "TMS"}
        if tok:
            ctx["mesToken"] = TOK
        try:
            r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": CAU[loai].get(loc) or CAU[loai]["en"], "context": ctx, "session_id": "bai56-" + ten},
                            headers={"Authorization": "Bearer " + key})
        finally:
            MODE[0] = "ok"
        try:
            b = r.json()
        except Exception:
            b = {}
        kq[ten] = {"http": r.status_code, "error": b.get("error"), "chat_text": b.get("chat_text") or "",
                   "raw": r.text, "luu": [x["content"] for x in ctxm.luu if x.get("role") == "assistant"]}
    return kq


if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        out = main(_chon)
    print("KQ=" + json.dumps({"kq": out, "log": _log.getvalue()[-100000:]}, ensure_ascii=False))
