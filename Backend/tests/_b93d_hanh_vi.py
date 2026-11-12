# -*- coding: utf-8 -*-
"""B93d — probe cua test_b93d.py. MES gia o tang httpx (MockTransport gan vao moi httpx.AsyncClient): mes_gateway,
adapter, dich vu va /analyze (TestClient) chay that. 0 Groq / MES / DB.

MES / proxy gia LAP LAI bi mat trong than tra loi: token Authorization cua request (nguoi hoi hoac dich vu), mot
"phien proxy" ma Sun khong biet (khong may che theo gia tri nao bat duoc) va nguyen URL (co query).

Doi so 1 = thu muc Backend can chay (cay hien tai, ban e032142 giai nen, hay ban sao dot bien trong mkdtemp).
In 1 dong "KQ=<json>": ket qua /analyze tung ca (payload, tin luu, meter, lich su), ket qua goi thang tung adapter
(thong diep loi), va toan bo log (muc DEBUG).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import os
import sys

BACKEND = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SVC = "TOK-SVC-b93d-dich-vu-bi-mat"
TOK = "TOK-USER-b93d-nguoi-hoi-bi-mat"
PROXY = "PROXYSESS-b93d-khong-ai-biet"
URLTOK = "URLTOK-b93d-trong-query"
QTOK = "QTOK-b93d-base-url-access-token"

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "HIEU_CAU_KHUNG"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    # base URL nha may mang ?access_token= (kieu gateway / proxy) -> moi log / loi phai bo query
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid/gw?access_token=%s&x=" % QTOK,
                                         "FAC01": "http://mes-a.invalid/gw?access_token=%s&x=" % QTOK}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b93d", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b93d:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402

CAU = {
    "sl": {"vi": "sản lượng TMS tháng 9/2026", "en": "show the production output at TMS for September 2026"},
    "oee": {"vi": "OEE TMS tháng 9/2026", "en": "show OEE at TMS for September 2026"},
}

# 1B gate F (E158): frame ticket thay selector gia; thang 9/2026 dat ten.
# Cau hoi co hau to " " + "b"*n (cache-buster) nen khop theo tien to.
# E158 V2: vi month/year split (see _b93_mes_loi_http_hanh_vi.py): the whole "tháng 9/2026"
# string in thang_nguyen_van is misread by the pre-04/11 _parse_truong on e032142.
_T9 = {"vi": fs.named("tháng 9/2026", month="tháng 9", year="2026"), "en": mp.named("September 2026")}
_PLANS = {}
for _loai, _tool in (("sl", "san_luong"), ("oee", "oee")):
    for _loc in ("vi", "en"):
        _PLANS[CAU[_loai][_loc]] = mp.plan(_tool, "TMS", _T9[_loc], nm="TMS")


def _reply(q):
    for _stem, _plan in _PLANS.items():
        if q == _stem or q.startswith(_stem + " "):
            return _plan
    return None


def _vang(auth, url):
    """Chuoi proxy lap lai: token cua request + phien proxy + URL day du."""
    return "Invalid credential %s session=%s url=%s" % (auth, PROXY, url)


# Than tra loi quyen (401/403/601). Moi kieu deu lap lai bi mat; mot so mang ma co cau truc that.
#   txt      : van ban tho lap token
#   html     : trang loi proxy
#   jmsg     : JSON khong co statusCode, message lap token
#   jsc      : JSON statusCode chuan + message lap token
#   jsctudo  : JSON statusCode la CAU TU DO lap token (khong phai ma)
#   fctxt    : van ban tho co chu feature_code (phan loai cau hinh tu than) + lap token
#   fcsc     : JSON statusCode unauthorized_missing_feature_code
#   fcsctudo : JSON statusCode tu do co chu featureCode + lap token
THAN_QUYEN = ("txt", "html", "jmsg", "jsc", "jsctudo", "fctxt", "fcsc", "fcsctudo")


def than_quyen(kieu, auth, url):
    v = _vang(auth, url)
    if kieu == "txt":
        return {"text": v}
    if kieu == "html":
        return {"text": "<html><body><h1>401</h1>%s</body></html>" % v}
    if kieu == "jmsg":
        return {"json": {"message": v}}
    if kieu == "jsc":
        return {"json": {"statusCode": "unauthorized_invalid_token", "message": v}}
    if kieu == "jsctudo":
        return {"json": {"statusCode": v}}
    if kieu == "fctxt":
        return {"text": "missing feature_code; " + v}
    if kieu == "fcsc":
        return {"json": {"statusCode": "unauthorized_missing_feature_code", "message": v}}
    if kieu == "fcsctudo":
        return {"json": {"statusCode": "featureCode denied " + v}}
    raise ValueError(kieu)


def ca_analyze():
    out = []
    for st in (401, 403, 601):
        for kieu in THAN_QUYEN:
            for co_tok in (True, False):
                for loai in CAU:
                    for loc in ("vi", "en"):
                        out.append(("q%d_%s_%s_%s_%s" % (st, kieu, "user" if co_tok else "svc", loai, loc),
                                    st, kieu, co_tok, loai, loc))
    for st in (404, 500, 200):
        for co_tok in (True, False):
            for loai in CAU:
                out.append(("h%d_txt_%s_%s_vi" % (st, "user" if co_tok else "svc", loai), st, "txt", co_tok, loai, "vi"))
    return out


def main():
    import httpx
    from fastapi.testclient import TestClient

    from app.adapters import mes_gateway
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts
    from app.usage import meter

    MODE = [None]  # (status, kieu) hoac None = 200 JSON rong

    def _xu_ly(req):
        m = MODE[0]
        if m is None:
            return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})
        st, kieu = m
        b = than_quyen(kieu, req.headers.get("authorization", ""), str(req.url))
        if st == 200:  # 200 nhung than hong (khong phai JSON) va lap token
            return httpx.Response(200, text="<html>%s</html>" % b.get("text", ""))
        if "json" in b:
            return httpx.Response(st, json=b["json"])
        return httpx.Response(st, text=b["text"])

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
        raise RuntimeError("b93d: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b93d"}

    LS = []

    async def _ls(**kw):
        LS.append(json.dumps(kw, ensure_ascii=False, default=str))
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    MET = []
    _fin_goc, _rec_goc = meter.finish_request, meter.record

    def _fin(**f):
        MET.append(json.dumps(f, ensure_ascii=False, default=str))
        return _fin_goc(**f)

    def _rec(*a, **k):
        MET.append(json.dumps([a, k], ensure_ascii=False, default=str))
        return _rec_goc(*a, **k)

    meter.finish_request = _fin
    meter.record = _rec
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    fs.install(_reply)  # after the Groq stub: it wraps chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    history.record_exchange = _ls
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    def _xoa():
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        from app.adapters import oee_service, supply_service
        oee_service._service = None
        supply_service._token_cache.clear()

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for i, (ten, st, kieu, co_tok, loai, loc) in enumerate(ca_analyze()):
        _xoa()
        ctxm.luu.clear()
        MET.clear()
        LS.clear()
        MODE[0] = (st, kieu)
        ctx = {"locale": loc, "factoryCode": "TMS"}
        if co_tok:
            ctx["mesToken"] = TOK
        try:
            r = goi_analyze(client, "/analyze", khong_token=not co_tok, json={"input": CAU[loai][loc] + " " + "b" * (i % 7 + 1), "context": ctx,
                                              "session_id": "b93d-" + ten},
                            headers={"Authorization": "Bearer " + key})
        finally:
            MODE[0] = None
        try:
            b = r.json()
        except Exception:
            b = {}
        kq[ten] = {"http": r.status_code, "error": b.get("error"), "chat_text": b.get("chat_text") or "",
                   "raw": r.text, "luu": [x["content"] for x in ctxm.luu if x.get("role") == "assistant"],
                   "meter": list(MET), "lich_su": list(LS)}

    # ---- goi thang tung adapter dung loi quyen / loi HTTP (URL co query lap token, tham so mang token)
    from app.adapters import errors, mes_api_adapter, oee_service, supply_service, wh_service

    def _mo_ta(e):
        d = {"lop": type(e).__name__, "str": str(e), "repr": repr(e), "args": repr(getattr(e, "args", ())),
             "detail": str(getattr(e, "detail", "")), "endpoint": str(getattr(e, "endpoint", "")),
             "status": getattr(e, "status", None), "cau_hinh": None, "req_url": ""}
        if isinstance(e, errors.MesAuthError):
            d["cau_hinh"] = errors.la_loi_cau_hinh(e)
        try:
            d["req_url"] = str(e.request.url)
        except Exception:
            pass
        return d

    dv = {}
    url_q = "http://mes-a.invalid/api/rest/v1/report/production?token=%s&from=2026-09-01" % URLTOK
    for st in (401, 403, 601, 404, 500, 200):
        for kieu in THAN_QUYEN:
            b = than_quyen(kieu, "Bearer " + SVC, url_q)
            if st == 200:
                resp = mes_gateway.CachedResponse(200, "<html>%s</html>" % b.get("text", json.dumps(b.get("json"))),
                                                  url=url_q)
            else:
                resp = mes_gateway.CachedResponse(st, b["text"] if "text" in b else json.dumps(b["json"]), url=url_q)
            ten = "ad_%d_%s" % (st, kieu)
            try:
                if st == 200:
                    resp.json()
                else:
                    mes_api_adapter._raise_if_auth(resp, url_q)
                    mes_api_adapter._raise_http(resp, url_q)
                dv[ten] = {"lop": "khong nem"}
            except Exception as e:  # noqa: BLE001
                dv[ten] = _mo_ta(e)

    async def _dich_vu(goi):
        try:
            await goi()
            return {"lop": "khong nem"}
        except Exception as e:  # noqa: BLE001
            return _mo_ta(e)

    for st in (401, 403, 601):
        for kieu in THAN_QUYEN:
            MODE[0] = (st, kieu)
            for ten_dv, goi in (
                    ("wh", lambda: wh_service.WhService()._fetch("TMS", "/wh/stock", {"token": URLTOK})),
                    ("oee", lambda: oee_service.OeeService()._fetch_all("TMS", "/oee/line", {"token": URLTOK})),
                    ("supply", lambda: supply_service.SupplyService()._fetch("TMS", "/iqc/list", {"token": URLTOK}))):
                _xoa()
                # BAI 54 v4: goi thang cua phu (_fetch / _fetch_all) ngoai yeu cau phai KHAI (header MES dung qua
                # auth_plan.authorization, chi doc khai bao) -> khai dich vu tuong minh; cay truoc v4 khong khai.
                try:
                    from app.adapters import auth_plan as _ap
                except ImportError:
                    _ap = None
                with (_ap.dich_vu("kiem_thu: _b93d_hanh_vi: goi thang cua phu") if hasattr(_ap, "authorization")
                      else contextlib.nullcontext()):
                    dv["%s_%d_%s" % (ten_dv, st, kieu)] = asyncio.run(_dich_vu(goi))
            MODE[0] = None
    # Gateway: tham so mang token, MES 404/500/200 hong -> loi HTTP / khong doc duoc
    for st in (404, 500, 200):
        MODE[0] = (st, "txt")
        _xoa()

        async def _gw():
            r = await mes_gateway.request("GET", url_q, params={"token": URLTOK}, headers={"Authorization": "Bearer " + SVC},
                                          retries=1)
            if st == 200:
                r.json()
            r.raise_for_status()
        dv["gw_%d" % st] = asyncio.run(_dich_vu(_gw))
        MODE[0] = None
    return kq, dv


if __name__ == "__main__":
    import logging
    _log = io.StringIO()
    with contextlib.redirect_stdout(_log), contextlib.redirect_stderr(_log):
        logging.basicConfig(stream=_log, level=logging.DEBUG, force=True)
        # httpx KHONG tat o day: muc log cua httpx do app.py dat (B93d), probe kiem dung cau hinh that
        for _n in ("httpcore", "asyncio", "multipart"):
            logging.getLogger(_n).setLevel(logging.WARNING)
        kq, dv = main()
    print("KQ=" + json.dumps({"kq": kq, "dv": dv, "log": _log.getvalue()}, ensure_ascii=False))
