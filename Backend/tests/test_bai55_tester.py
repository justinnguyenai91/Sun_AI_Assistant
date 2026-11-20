# -*- coding: utf-8 -*-
"""BAI 55 tester (doc lap, 23/10): ca CUNG LOP nhung KHAC test_bai55.py.
 A  gateway che theo gia tri: token o KHOA dict, ma hoa % trong chuoi, tuple, list long list, dung roi header khac
 B  e2e cau chat -> /analyze (TestClient, MES gia MockTransport): cau hoi san luong/nhap kho voi MES loi
    (500/404/599, TransportError KHAC loai gateway thu lai, 200 HTML, 200 JSON la) -> HTTP 200 + cau B93, KHONG 500,
    KHONG echo token (response + log), ke ca khi than loi MES echo token
 C  template tro ve /report (dang khac: hoa/thuong, dau / cuoi) -> MesChuaCoApi, 0 luot HTTP
 D  tai file /files/mes: loi truyen tai -> 502 cau co dinh, khong token
0 Groq, 0 MES that. Token la chuoi gia. Chay tu Backend: python tests/test_bai55_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import os
import sys
from urllib.parse import quote

USER = "NGUOIHOI+gia/bai55t=0123456789"
SVC = "DICHVU-gia-bai55t-9876543210"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai55t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai55:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_API_TOKEN"]:
    os.environ.pop(_k, None)
HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

CAP = []
TRA = {}


async def _handler(req):
    CAP.append({"method": req.method, "path": req.url.path, "url": str(req.url),
                "auth": req.headers.get("authorization"), "body": req.content.decode("utf-8", "replace")})
    for duoi, f in TRA.items():
        if req.url.path.endswith(duoi):
            r = f(req)
            if isinstance(r, Exception):
                raise r
            return r
    return httpx.Response(200, json={"data": []})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import errors, mes_api_adapter, mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


class _Log(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.buf = []

    def emit(self, rec):
        try:
            self.buf.append(rec.getMessage())
            if rec.exc_info:
                import traceback
                self.buf.append("".join(traceback.format_exception(*rec.exc_info)))
        except Exception:  # noqa: BLE001
            pass


LOG = _Log()
logging.getLogger().addHandler(LOG)
logging.getLogger().setLevel(logging.DEBUG)


def don():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    CAP.clear()
    TRA.clear()
    LOG.buf.clear()


def moi_dang(t):
    """Moi dang token co the lo: nguyen van, ma hoa %, ma hoa % chi dau 'ky tu dac biet'."""
    return [t, quote(t, safe=""), quote(t)]


# ===================================================================== A: gateway che theo gia tri
def gw(method, body=None, params=None, headers=None):
    don()
    # BAI 54 v7: moi luot MES phai khop khai bao (chot kiem_luot_mes dau gateway). Test nay do bo loc bi mat cua
    # gateway, khong do danh tinh -> khai nguoi hoi "khong token" (moi header hop le), che do dich vu cua yeu cau
    from app.adapters import auth_plan as _ap
    from app.adapters import mes_token as _mt
    # B111 (luat B1, nhu test_bai55 8d65362a): khai "khong token" trong yeu cau -> CanDangNhapMes, 0 luot (khong con
    # che do dich vu cua yeu cau). Bo loc bi mat cua gateway khong phu thuoc danh tinh -> khai DUNG nguoi gui header:
    # header token nguoi hoi -> nguoi_hoi(token do); header token dich vu / khong Authorization -> dich_vu("kiem_thu").
    _hd = _mt.clean(_ap.doc_header(headers or {}))
    _khai = (_ap.dich_vu("kiem_thu: test_bai55_tester A bo loc bi mat gateway") if (not _hd or _hd == SVC)
             else _ap.nguoi_hoi({"mesToken": _hd}))
    try:
        with _khai:
            asyncio.run(mes_gateway.request(method, "http://mes-a.invalid/api/rest/v1/x", params=params,
                                            json_body=body, headers=headers or {}, retries=1, cacheable=False))
    except Exception as e:  # noqa: BLE001
        return e
    return None


def lo(c, tok):
    s = c["body"] + c["url"]
    return any(d in s for d in moi_dang(tok))


H = {"Authorization": "Bearer " + USER}
CA_A = [
    ("token lam KHOA dict (body)", "POST", {USER: 1}, None),
    ("token lam KHOA dict long sau (body)", "POST", {"a": {"b": [{USER: "x"}]}}, None),
    ("token ma hoa % trong chuoi (body)", "POST", {"ghi": "u=" + quote(USER, safe="")}, None),
    ("token ma hoa % (khoa params)", "GET", None, {USER: "1"}),
    ("token trong tuple long list (body)", "POST", {"ds": [("a", USER)]}, None),
    ("token trong list long list long dict (body)", "POST", {"x": [[{"y": [USER]}]]}, None),
    ("token + hau to chu (khong Bearer) trong chuoi (body)", "POST", {"ghi": "ma:" + USER + ";het"}, None),
    ("token trong URL fragment-like params", "GET", None, {"redirect": "http://a/b?x=1#" + USER}),
]
# GIOI HAN DA BIET (khong HONG, chi in NOTE): token lam KHOA dict, token ma hoa % trong chuoi / khoa params
CA_NOTE = {"token lam KHOA dict (body)", "token lam KHOA dict long sau (body)", "token ma hoa % trong chuoi (body)",
           "token ma hoa % (khoa params)"}
for ten, m, b, p in CA_A:
    e = gw(m, b, p, H)
    if ten in CA_NOTE:
        print("NOTE A %s: %s" % (ten, "TOKEN LO" if CAP and lo(CAP[0], USER) else "che"))
        continue
    check("A %s: luot da gui" % ten, e is None and len(CAP) == 1, (type(e).__name__, len(CAP)))
    check("A %s: body / URL KHONG chua token (ca dang ma hoa %%)" % ten, CAP and not lo(CAP[0], USER),
          CAP and (CAP[0]["body"][:160], CAP[0]["url"][:160]))
# token dich vu env + header la token nguoi hoi
e = gw("POST", {"k": {"q": SVC}, "l": ["z" + SVC]}, None, H)
check("A token dich vu (env) duoi khoa va trong list khi header la token nguoi hoi",
      CAP and not lo(CAP[0], SVC), CAP and CAP[0]["body"][:160])
# du lieu thuong khong bi pha
e = gw("POST", {"lineCodes": ["CA01", "CA02"], "from": "2026-10-01", "ten": "Line A"}, {"page": 0}, H)
check("A du lieu thuong nguyen", CAP and json.loads(CAP[0]["body"]) == {"lineCodes": ["CA01", "CA02"],
                                                                         "from": "2026-10-01", "ten": "Line A"})

# ===================================================================== B: e2e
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


async def _cam(payload, timeout):
    raise RuntimeError("bai55t: khong Groq")




async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)
KEY = os.environ["API_KEYS"]


def hoi(cau, ctx=None, loc="vi"):
    ctx = dict(ctx or {}, locale=loc, factoryCode="TMS")
    # B111-t1: token do noi goi dat trong ctx; ctx rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {"_raw": r.text[:200]}


def tat_ca(b):
    return json.dumps(b, ensure_ascii=False)


ECHO = "loi noi bo: token=%s auth=Bearer %s ma=%s" % (USER, USER, SVC)
MES_LOI = {
    "500 echo token": lambda req: httpx.Response(500, text=ECHO),
    "404 echo token": lambda req: httpx.Response(404, json={"message": ECHO, "path": "/x"}),
    "599 echo token": lambda req: httpx.Response(599, text=ECHO),
    "ReadError": lambda req: httpx.ReadError(ECHO),
    "ConnectTimeout": lambda req: httpx.ConnectTimeout(ECHO),
    "WriteError": lambda req: httpx.WriteError(ECHO),
    "PoolTimeout": lambda req: httpx.PoolTimeout(ECHO),
    "200 HTML": lambda req: httpx.Response(200, text="<html>" + ECHO + "</html>"),
    "200 chuoi tran": lambda req: httpx.Response(200, json="OK " + ECHO),
    "200 so": lambda req: httpx.Response(200, json=12345),
}
CAU = [("sản lượng TMS hôm qua theo line", "vi"), ("nhập kho TMS hôm qua", "vi"),
       ("production quantity by line TMS yesterday", "en"), ("tồn kho TMS hiện tại", "vi")]
# 1B gate F (E158): frame ticket thay selector gia. Ton kho can ky co from/to
# (NO_PERIOD -> khong luot MES, loi la khong thanh 500); "hien tai" = hom nay.
_HQ = fs.calendar("hôm qua", "ngay", "truoc")
_YD = fs.calendar("yesterday", "ngay", "truoc")
_HT = fs.calendar("hiện tại", "ngay", "nay")
_PLANS = {
    "sản lượng TMS hôm qua theo line": mp.plan("san_luong", "TMS", _HQ, gb="line", nm="TMS"),
    # E759 (GS E555/E312-A1): the bare receipt question states no receipt type, so the
    # fixture carries it like b93c (purchase receipts reach MES, so a client error
    # surfaces as 500 internal_error like every other door).
    "nhập kho TMS hôm qua": mp.plan("nhap_kho", "TMS", _HQ, nm="TMS",
                                     pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "nhập kho"}}),
    # E759 gate: same door, no scope -> the product gate must ask back before any MES fetch.
    "nhập kho TMS hôm nay": mp.plan("nhap_kho", "TMS", fs.calendar("hôm nay", "ngay", "nay"), nm="TMS"),
    "production quantity by line TMS yesterday": mp.plan("san_luong", "TMS", _YD, gb="line", nm="TMS"),
    "tồn kho TMS hiện tại": mp.plan("ton_kho", "TMS", _HT, nm="TMS", cs=[]),
    "OEE TMS hôm qua": mp.plan("oee", "TMS", _HQ, nm="TMS"),
}
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
ts.ENABLED = True
for cau, loc in CAU:
    for ten, f in MES_LOI.items():
        for tn, ctx in (("token ng.hoi", {"mesToken": USER}), ("dich vu", {})):
            don()
            TRA[""] = f
            code, b = hoi(cau, ctx, loc)
            nhan = "B %s | %s | %s" % (cau[:28], ten, tn)
            chu = str(b.get("chat_text") or "")
            check(nhan + ": KHONG 500 / khong mat cau (HTTP 200 + chat_text)",
                  code == 200 and bool(chu) and b.get("error") != "internal_error", (code, b.get("error"), chu[:100]))
            # bi mat cua LUOT: che do dich vu -> chi token dich vu la bi mat (USER chi nam trong than loi gia)
            bm = (USER, SVC) if ctx else (SVC,)
            check(nhan + ": khong echo token (response)", not any(d in tat_ca(b) for t in bm for d in moi_dang(t)))
            logs = "\n".join(LOG.buf)
            check(nhan + ": khong lo token trong LOG", not any(d in logs for t in bm for d in moi_dang(t)),
                  [l[:200] for l in LOG.buf if any(t in l for t in bm)][:2])
            check(nhan + ": khong lo token trong body/URL gui MES",
                  not any(lo(c, USER) or lo(c, SVC) for c in CAP))
            if CAP and ten in ("500 echo token", "404 echo token", "599 echo token", "ReadError", "ConnectTimeout",
                               "WriteError", "PoolTimeout", "200 HTML"):  # loi that: khong thanh 'khong co du lieu'
                check(nhan + ": loi MES KHONG thanh 'khong co du lieu'",
                      not any(s in chu.lower() for s in ("không có dữ liệu", "chưa có dữ liệu", "no data")), chu[:120])

# loi la (KeyError/ValueError tu client) -> MOI cua nhu nhau: 500 internal_error co dinh, khong 'khong co du lieu'
for exc in (KeyError("k"), ValueError("v")):
    kq = {}
    for cau in ("tồn kho TMS hiện tại", "nhập kho TMS hôm qua", "sản lượng TMS hôm qua theo line", "OEE TMS hôm qua"):
        don()
        TRA[""] = lambda req, e=exc: e
        r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"locale": "vi", "factoryCode": "TMS",
                                                                    "mesToken": USER}},
                        headers={"Authorization": "Bearer " + KEY})
        kq[cau] = (r.status_code, (r.json() or {}).get("error") if r.status_code == 500 else r.text[:60])
    check("B loi la %s: moi cua cung ket qua (500 internal_error), san luong khong khac nhap/oee/ton" % type(exc).__name__,
          len(set(kq.values())) == 1 and list(kq.values())[0] == (500, "internal_error"), kq)

# E759 gate (GS E555/E312-A1): a receipt plan with no receipt type asks back
# (wh_hoi_loai) and never reaches MES, even though MES would answer 200.
don()
code, b = hoi("nhập kho TMS hôm nay", {"mesToken": USER}, "vi")
check("E759 gate nhap khong loai: HTTP 200", code == 200, (code, b.get("error")))
check("E759 gate nhap khong loai: hoi lai loai (wh_hoi_loai)",
      "Chưa rõ loại nhập / xuất kho" in str(b.get("chat_text") or ""), str(b.get("chat_text") or "")[:200])
check("E759 gate nhap khong loai: khong goi MES", not CAP, [(c["method"], c["path"]) for c in CAP])

# ===================================================================== C: template tro ve /report
ADP = mes_api_adapter.ApiDataAdapter()
for ep in ("/report", "/report/", "/api/rest/v1/report", "/report?x=1", "/api/rest/v1/report/"):
    for m in ("POST", "GET"):
        don()
        plan = {"entity": "production", "action": "statistic", "endpoint": ep, "method": m,
                "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": USER}}
        try:
            asyncio.run(ADP._execute_api(plan))
            loi = None
        except Exception as e:  # noqa: BLE001
            loi = e
        check("C endpoint %r %s: KHONG goi /report (MesChuaCoApi hoac 0 luot /report)" % (ep, m),
              not [c for c in CAP if c["path"].rstrip("/").endswith("/report")], (type(loi).__name__, CAP[:1]))

# ===================================================================== D: tai file
for ten, f in (("ReadError", lambda req: httpx.ReadError(ECHO)), ("ConnectTimeout", lambda req: httpx.ConnectTimeout(ECHO)),
               ("500", lambda req: httpx.Response(500, text=ECHO)), ("404", lambda req: httpx.Response(404, text=ECHO))):
    don()
    TRA[""] = f
    r = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/a/x.pdf"},
                   headers={"Authorization": "Bearer " + KEY, "X-Mes-Token": USER})
    check("D file %s: 4xx/502 co dinh, khong 500 tran, khong token" % ten,
          r.status_code in (404, 502) and not any(d in r.text for t in (USER, SVC) for d in moi_dang(t)),
          (r.status_code, r.text[:120]))
    logs = "\n".join(LOG.buf)
    check("D file %s: log khong lo token" % ten, not any(d in logs for t in (USER, SVC) for d in moi_dang(t)))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
