# -*- coding: utf-8 -*-
"""B93 — chay /analyze that (TestClient) voi MES gia qua monkeypatch mes_gateway.request: MES tra 404/5xx/599,
ConnectTimeout/ReadTimeout, 401/403/601 hay 200, cho cau nhap kho / xuat kho, 3 locale. In 1 dong JSON ket qua.

Dung cho test_b93_mes_loi_http.py: goi bang subprocess, doi so 1 = thu muc Backend can chay (cay hien tai hoac ban
02cfdfa giai nen tam de so chuoi nhanh cu). Doi so 2 (tuy chon) = danh sach ten ca, cach nhau dau phay.
Khong Groq / MES / DB that.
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

SVC = "TOK-OK-b93-dich-vu-hop-le"
TOK = "TOK-GIA-b93-nguoi-hoi-bi-mat"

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
    "API_KEYS": "khoa-api-sun-b93-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b93:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402
import _ticket_plan as _tp93  # noqa: E402  (E158: fake selector answers tickets, like prod)

CAU = {
    "nhap": {"vi": "nhập kho mua hàng TMS tháng 9/2026",
             "en": "show the purchase goods receipt at TMS in September 2026",
             "ko": "TMS 2026년 9월 goods receipt 보여줘"},
    "xuat": {"vi": "xuất kho TMS tháng 10/2026",
             "en": "show the goods issue at TMS for October 2026",
             "ko": "TMS 2026년 10월 goods issue 보여줘"},
}

# 1B gate F (E158): frame ticket thay selector gia; nhap/xuat kho chi so plan_qty.
# E158 V2: vi month/year are split pieces (month="tháng 9", year="2026"), the faithful LLM frame
# (see _fake_selector.named docstring). mp.named puts the whole "tháng 9/2026" string into
# thang_nguyen_van, which the pre-04/11 _parse_truong on 02cfdfa reads as day 9 + month 20
# instead of the whole month, so the ok-case body differed from the snapshot (vi only).
# E158-D-V2: en/ko get the same split month/year pieces as vi (mp.named put
# the whole string into thang_nguyen_van, which the snapshot tree's parser
# misreads the same way it misread the vi whole string in V1).
_T = {"vi9": fs.named("tháng 9/2026", month="tháng 9", year="2026"), "en9": fs.named("September 2026", month="September", year="2026"), "ko9": fs.named("2026년 9월", month="9월", year="2026년"),
      "vi10": fs.named("tháng 10/2026", month="tháng 10", year="2026"), "en10": fs.named("October 2026", month="October", year="2026"), "ko10": fs.named("2026년 10월", month="10월", year="2026년")}
# E759: every receipt / issue plan also carries its scope type (GS E555/E312-A1:
# wh_service asks back before any MES fetch when a gr/gi plan has no scope type):
# purchase for receipts, vendor for issues, matching the fake rows' supplier
# (type VENDOR in _body_ok); each scope entry's verbatim is the question's own
# wording for that door (same fix as test_b93c_tester).
_PLANS = {}
for _loai, _tool, _th in (("nhap", "nhap_kho", "9"), ("xuat", "xuat_kho", "10")):
    for _loc, _k in (("vi", "vi"), ("en", "en"), ("ko", "ko")):
        _kw = {"cs": ["plan_qty"]}
        if _loai == "nhap" and _loc == "vi":
            _kw["pham_vi"] = {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}}
        if _loai == "nhap" and _loc == "en":
            _kw["pham_vi"] = {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "purchase"}}
        if _loai == "nhap" and _loc == "ko":
            _kw["pham_vi"] = {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "goods receipt"}}
        if _loai == "xuat":
            _kw["pham_vi"] = {"loai_doi_tac": {"gia_tri": "nha_cung_cap",
                                                "nguyen_van": "xuất kho" if _loc == "vi" else "goods issue"}}
        _PLANS[CAU[_loai][_loc]] = mp.plan(_tool, "TMS", _T[_k + _th], nm="TMS", **_kw)

# (ten, kieu MES, gia tri) — kieu: http (ma), loi (ten lop httpx), quyen (ma, statusCode)
KIEU = [("h404", "http", 404), ("h500", "http", 500), ("h502", "http", 502), ("h503", "http", 503),
        ("h504", "http", 504), ("h599", "http", 599),
        ("ct", "loi", "ConnectTimeout"), ("rt", "loi", "ReadTimeout"),
        ("q401", "quyen", (401, "unauthorized_invalid_token")), ("q403", "quyen", (403, "forbidden")),
        ("q601", "quyen", (601, "unauthorized_missing_feature_code")),
        ("ok", "ok", None)]


def tat_ca_ca():
    out = []
    for loai in ("nhap", "xuat"):
        for loc in ("vi", "en", "ko"):
            for ten, kieu, gt in KIEU:
                for tok in (True, False):
                    out.append(("%s_%s_%s_%s" % (loai, loc, ten, "user" if tok else "svc"), loai, loc, kieu, gt, tok))
    return out


def main(chon):
    import httpx
    from fastapi.testclient import TestClient

    from app.adapters import mes_gateway, supply_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts

    MODE = [("ok", None)]
    GOI = []

    def _body_ok(url):
        rows = [{"grDate": "2026-09-0%d" % (i + 1), "giDate": "2026-10-0%d" % (i + 1),
                 "material": {"code": "MAT-%d" % i, "name": "Vat tu %d" % i},
                 "supplier": {"code": "SUP-%d" % i, "name": "NCC %d" % i, "type": {"name": "VENDOR"}},
                 "qty": 10 * (i + 1), "quantity": 10 * (i + 1), "grQty": 10 * (i + 1), "giQty": 5 * (i + 1)}
                for i in range(3)]
        return json.dumps({"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}})

    def _resp(code, body, url):
        try:
            return mes_gateway.CachedResponse(code, body, url=url)
        except TypeError:  # ban 02cfdfa: chua co tham so url
            return mes_gateway.CachedResponse(code, body)

    async def _req_gia(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True,
                       retries=3, cacheable=True):
        GOI.append(str(url).split("?", 1)[0])
        kieu, gt = MODE[0]
        if kieu == "http":
            return _resp(gt, json.dumps({"statusCode": "loi_gia_%d" % gt}), url)
        if kieu == "loi":
            raise getattr(httpx, gt)("b93 gia lap %s" % gt)
        if kieu == "quyen":
            return _resp(gt[0], json.dumps({"statusCode": gt[1]}), url)
        return _resp(200, _body_ok(url), url)

    mes_gateway.request = _req_gia

    class _Ctx:
        def __init__(self):
            self.luu = []

        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            self.luu.append({"role": kw.get("role"), "content": kw.get("content")})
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
        raise RuntimeError("b93: khong duoc goi Groq")


    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    fs.install(lambda q: _tp93.to_ticket(_PLANS.get(q)))  # after the Groq stub: it wraps chat_async
    ts.ENABLED = True
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for ten, loai, loc, kieu, gt, tok in tat_ca_ca():
        if chon and ten not in chon:
            continue
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        try:
            supply_service._token_cache.clear()
        except Exception:
            pass
        GOI.clear()
        ctxm.luu.clear()
        MODE[0] = (kieu, gt)
        ctx = {"locale": loc, "factoryCode": "TMS"}
        if tok:
            ctx["mesToken"] = TOK
        try:
            r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": CAU[loai][loc], "context": ctx, "session_id": "b93-" + ten},
                            headers={"Authorization": "Bearer " + key})
        finally:
            MODE[0] = ("ok", None)
        try:
            b = r.json()
        except Exception:
            b = {}
        kq[ten] = {"http": r.status_code, "raw": r.text, "error": b.get("error"),
                   "chat_text": b.get("chat_text") or "", "goi": sorted(set(GOI)),
                   "luu": [x for x in ctxm.luu if x.get("role") == "assistant"]}
    return kq


if __name__ == "__main__":
    _chon = set(x for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if x)
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        out = main(_chon)
    print(json.dumps({"kq": out, "log": _log.getvalue()[-200000:]}, ensure_ascii=False))
