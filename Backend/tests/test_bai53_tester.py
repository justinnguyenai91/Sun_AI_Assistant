# -*- coding: utf-8 -*-
"""BAI 53 — tester doc lap S1 (cham sun/BAI53-s3 8e6c3a79): token MES chi di trong header Authorization.

  A  Dau-cuoi: cau chat -> /analyze (TestClient) -> planner + adapter THAT -> MES gia (httpx.MockTransport bat MOI
     luot ra ngoai, ke ca duong httpx thang). 7 cau phu: POST /report (vi + en), endpoint template POST
     (/process-defect/search-v2), template GET + ghep line PO (GET /productionOrder/search co poCodes), OEE, kho, nhap
     kho; x 3 ngu canh (mesToken, mes_token "Bearer x", che do dich vu). Moi luot: URL / body / header khac / log moi
     muc / response KHONG chua token; Authorization == dung token. Body /report == dung plan ma adapter nhan, chi bo
     khoa auth; plan khong bi sua.
     So nen: cung cac cau tren ban e470fff (mkdtemp) -> moi luot KHONG phai /report giong het (method, path, query,
     body); body /report cu bo "auth" == body moi; ban cu lo token trong body (tai hien loi).
  B  mes_gateway.request: body / tham so hop le (sinh tu MOI template trong templates.yaml + khoa giong ten bi mat,
     long sau, list / tuple, hoa thuong, unicode, 0 / False) gui DUNG tung byte nhu httpx tho; khoa bi mat bi bo o moi
     do sau; khong sua doi tuong cua ben goi; POST khong cache, GET van cache; thu lai; semaphore.
  C  ApiDataAdapter: nhanh /report (body, featureCode, thu lai qua gateway, MES loi lap lai token -> log sach),
     production_order_search, tai file /files/mes.
  D  ApiDataAdapter.bearer qua mes_token.dich_vu_token: bang env x (EXTERNAL_API_TOKEN, MES_API_TOKEN) == cung luat
     oee; token dich vu hong -> "" + [CAU HINH] 1 lan, khong ghi gia tri; hong + co token nguoi hoi -> header nguoi
     hoi; hong + khong co -> mes_missing_access_token, 0 luot MES (khong phai TokenHong).
  F  Dot bien (ban chep app/ trong mkdtemp, chay lai file nay o tien trinh con) — moi cai phai HONG.
Token trong test la chuoi GIA. Chay: cd Backend && ../.venv/bin/python tests/test_bai53_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import collections
import contextvars
import copy
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI53T_CAY") or BACKEND
CON = bool(os.environ.get("BAI53T_CAY"))
GHI = os.environ.get("BAI53T_GHI")  # tien trinh con: ghi cac luot MES cua phan A ra file (so nen)
GOC = "e470fffd"  # sun/job truoc BAI 53

USER = "NGUOIHOI-gia-bai53t-a1b2c3d4e5"
SVC = "DICHVU-gia-bai53t-f6e7d8c9b0"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai53t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai53t:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE", "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

CAP = []
# Luot MES phat ra trong Planner._attach_real_oee (ghep cot OEE vao bang san luong) — xem BIET o phan A
TU_GHEP_OEE = contextvars.ContextVar("bai53t_ghep_oee", default=False)
KICH = {"loi_ket_noi": 0, "status": 200, "than": None}
ROW = {"modelId": "M1", "poNo": "PO1", "poCode": "PO1", "lineCode": "FC01", "totalActualQty": 7, "defectQty": 1}


async def _handler(req):
    CAP.append({"method": req.method, "path": req.url.path, "url": str(req.url),
                "query": sorted(urllib.parse.parse_qsl(req.url.query.decode("utf-8") if isinstance(
                    req.url.query, bytes) else str(req.url.query), keep_blank_values=True)),
                "auth": req.headers.get("authorization"),
                "headers": {k: v for k, v in req.headers.items() if k.lower() != "authorization"},
                "body": req.content.decode("utf-8", "replace"), "ghep_oee": TU_GHEP_OEE.get()})
    if KICH["loi_ket_noi"] > 0:
        KICH["loi_ket_noi"] -= 1
        raise httpx.ConnectError("gia: dut ket noi", request=req)
    if KICH["than"] is not None:
        return httpx.Response(KICH["status"], text=KICH["than"])
    if req.url.path.endswith("/file-storage/static/download"):
        return httpx.Response(200, content=b"%PDF-gia", headers={"content-type": "application/pdf"})
    if req.url.path == "/process-defect/search-v2":
        # mang tran (khong boc data) -> adapter di toi buoc ghep line tu PO (_enrich_defect_with_line_info)
        return httpx.Response(200, json=[{k: v for k, v in ROW.items() if k != "lineCode"}])
    return httpx.Response(KICH["status"], json={"data": [dict(ROW)]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_api_adapter, mes_gateway, mes_token  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0
biet_ds = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


def biet(name, cond, info=None):
    """Loi CO SAN ngoai pham vi BAI 53 (co tren e470fff, khong do diff 8e6c3a79): in ra, KHONG tinh vao ket qua bai
    nay. Het loi -> in 'BIET-HET' de doi thanh check()."""
    biet_ds.append(name)
    print(("BIET-HET" if cond else "BIET    "), name, "" if cond or info is None else "| %s" % (str(info)[:300],))


# ---------------------------------------------------------------- log: bat MOI muc, MOI logger
LOG = []


class _Bat(logging.Handler):
    def emit(self, rec):
        try:
            LOG.append(self.format(rec))
        except Exception:  # noqa: BLE001
            LOG.append("%s %s" % (rec.msg, rec.args))


_BAT = _Bat()
_BAT.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))


def bat_log():
    """Gan lai bo bat (app co the cau hinh lai logging luc khoi dong)."""
    root = logging.getLogger()
    for h in list(root.handlers):
        if h is not _BAT:
            root.removeHandler(h)
    if _BAT not in root.handlers:
        root.addHandler(_BAT)
    root.setLevel(logging.DEBUG)
    for lg in list(logging.root.manager.loggerDict.values()):
        if isinstance(lg, logging.Logger):
            lg.setLevel(logging.NOTSET)
            lg.disabled = False
            lg.propagate = True
            for h in list(lg.handlers):
                lg.removeHandler(h)


def co_token(s):
    s = str(s)
    d = urllib.parse.unquote_plus(s)
    return [t for t in (USER, SVC) if t in s or t in d]


def bo_auth(o):
    """Ban sao bo khoa "auth" co gia tri dict o moi do sau (dung luat B54s ma S3 mo ta)."""
    if isinstance(o, dict):
        return {k: bo_auth(v) for k, v in o.items() if not (k == "auth" and isinstance(v, dict))}
    if isinstance(o, list):
        return [bo_auth(v) for v in o]
    return o


def reset_gw():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    from app.adapters import oee_service as _oee
    if _oee._service is not None:
        _oee._service._cache.clear()  # cache theo token cua OeeService: moi cau phai thuc su goi MES


# ================================================================ A. dau-cuoi /analyze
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
    raise RuntimeError("bai53t: khong Groq")




async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


PLAN = []
_goc_api = mes_api_adapter.ApiDataAdapter._execute_api


async def _spy_api(self, plan):
    rec = {"truoc": copy.deepcopy(plan), "obj": plan}
    PLAN.append(rec)
    try:
        return await _goc_api(self, plan)
    finally:
        rec["sau"] = copy.deepcopy(plan)


mes_api_adapter.ApiDataAdapter._execute_api = _spy_api
from app.planner import planner as _planner_mod  # noqa: E402

_goc_ghep = _planner_mod.Planner._attach_real_oee


async def _spy_ghep(self, response, execution_plan):
    t = TU_GHEP_OEE.set(True)
    try:
        return await _goc_ghep(self, response, execution_plan)
    finally:
        TU_GHEP_OEE.reset(t)


_planner_mod.Planner._attach_real_oee = _spy_ghep
groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)
API_KEY = os.environ["API_KEYS"]

CAU = [
    # BAI 55 (co chu y, B105): MES khong co /report -> hai cau nay het duong POST /report, tra mes_chua_co_api
    ("hàng phế theo line TMS hôm qua", "vi", "chua_co_api"),
    ("total loss quantity by line TMS yesterday", "en", "chua_co_api"),
    ("lỗi công đoạn theo ngày TMS tuần trước", "vi", [("POST", "/process-defect/search-v2")]),
    ("lỗi theo line TMS hôm qua", "vi", [("GET", "/process-defect/search-v2"), ("GET", "/productionOrder/search")]),
    ("OEE theo line TMS hôm qua", "vi", [("GET", "/api/rest/v1/production/search-v2")]),
    ("tồn kho TMS hôm nay", "vi", [("GET", "/api/rest/v1/line-stock-report/search")]),
    ("nhập kho TMS hôm qua", "vi", [("GET", "/api/rest/v1/gr/purchase/search")]),
    # bang san luong theo line + ghep cot OEE that (Planner._attach_real_oee -> OeeService)
    ("sản lượng theo line TMS hôm qua", "vi", [("GET", "/productionOrder/search"),
                                               ("GET", "/api/rest/v1/production/search-v2")]),
]
# 1B gate F (E158): frame ticket thay selector gia; chi so khong template nao
# `provides` (scrap_qty, total_loss_qty, takt_time) -> nhanh mes_chua_co_api.
# "loi theo line": duong legacy dung join defect_percent (mac dinh decide)
# nen frame dat cs=[defect_percent]; frame defect_count chi ra luot defect don.
_HQ = fs.calendar("hôm qua", "ngay", "truoc")
_TUAN_TRUOC = {"kieu": "ky_lich", "nguyen_van": "tuần trước", "don_vi": "tuan", "vi_tri": "truoc"}
_PLANS = {
    "hàng phế theo line TMS hôm qua": mp.plan("loi", "TMS", _HQ, gb="line", nm="TMS", cs=["scrap_qty"]),
    "total loss quantity by line TMS yesterday": mp.plan("loi", "TMS", fs.calendar("yesterday", "ngay", "truoc"), gb="line", nm="TMS", cs=["total_loss_qty"]),
    "lỗi công đoạn theo ngày TMS tuần trước": mp.plan("loi", "TMS", _TUAN_TRUOC, gb="date", nm="TMS"),
    "lỗi theo line TMS hôm qua": mp.plan("loi", "TMS", _HQ, gb="line", nm="TMS", cs=["defect_percent"]),
    "OEE theo line TMS hôm qua": mp.plan("oee", "TMS", _HQ, gb="line", nm="TMS"),
    "tồn kho TMS hôm nay": mp.plan("ton_kho", "TMS", fs.calendar("hôm nay", "ngay", "nay"), nm="TMS", cs=[]),
    # E759 (GS E555/E312-A1): the bare receipt question states no receipt type, so the
    # fixture carries it like b93c (purchase rows are what this suite expects at /gr/purchase/search).
    "nhập kho TMS hôm qua": mp.plan("nhap_kho", "TMS", _HQ, nm="TMS",
                                     pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "nhập kho"}}),
    # E759 gate: same door, no scope -> the product gate must ask back before any MES fetch.
    "nhập kho TMS hôm nay": mp.plan("nhap_kho", "TMS", fs.calendar("hôm nay", "ngay", "nay"), nm="TMS"),
    "sản lượng theo line TMS hôm qua": mp.plan("san_luong", "TMS", _HQ, gb="line", nm="TMS"),
}
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
ts.ENABLED = True
CAU_CHUA_CO = {c for c, _, can in CAU if can == "chua_co_api"}
NGU_CANH = [("mesToken", {"mesToken": USER}, USER),
            ("mes_token 'Bearer x'", {"mes_token": "Bearer " + USER}, USER),
            ("dich vu", {}, SVC)]


def hoi(cau, locale, ctx_them):
    reset_gw()
    CAP.clear()
    PLAN.clear()
    bat_log()
    LOG.clear()
    ctx = {"locale": locale, "factoryCode": "TMS"}
    ctx.update(ctx_them)
    # B111-t1: token do noi goi dat trong ctx_them; ctx_them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


def la_report(c):
    return c["method"] == "POST" and c["path"].endswith("/report")


GHI_A = {}
t0 = time.time()
for cau, loc, can in CAU:
    for ten, ctx, mong in NGU_CANH:
        nhan = "A %s | %s" % (cau[:28], ten)
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        GHI_A["%s|%s" % (cau, ten)] = [{"method": c["method"], "path": c["path"], "query": c["query"],
                                        "body": c["body"]} for c in cap]
        di = [(c["method"], c["path"]) for c in cap]
        chua_co = can == "chua_co_api"
        if mong == SVC:
            # B111 (luat B1, chu SP 25/10): "dich vu" = context khong token -> khong con che do dich vu tren /analyze:
            # 200 + mes_login_required, 0 luot MES (khong luot nao mang token dich vu). Ca ro ri token van giu.
            check(nhan + ": B111 /analyze 200 + mes_login_required, 0 luot MES", code == 200
                  and b.get("error") == "mes_login_required" and not cap, (code, b.get("error"), sorted(set(di))))
            check(nhan + ": log (moi muc, moi logger) KHONG chua token", not any(co_token(x) for x in LOG),
                  [x[:200] for x in LOG if co_token(x)][:3])
            check(nhan + ": response /analyze KHONG echo token", not co_token(json.dumps(b, ensure_ascii=False)))
            continue
        if chua_co:
            check(nhan + ": /analyze 200 + mes_chua_co_api, 0 luot POST /report", code == 200 and b.get("error")
                  == "mes_chua_co_api" and not any(la_report(c) for c in cap), (code, b.get("error"), sorted(set(di))))
        else:
            check(nhan + ": /analyze 200 + di qua %s" % can, code == 200 and all(
                any(m == cm and p.endswith(cp) for m, p in di) for cm, cp in can),
                (code, b.get("error"), sorted(set(di))))
        if cau.startswith("lỗi theo line"):
            check(nhan + ": toi duong ghep line PO (GET /productionOrder/search co poCodes, httpx thang)",
                  any(c["path"] == "/productionOrder/search" and any(k == "poCodes" for k, _ in c["query"])
                      for c in cap), sorted(set(di)))
        check(nhan + ": URL + body gui MES KHONG chua token", (cap or chua_co) and not any(
            co_token(c["url"]) or co_token(c["body"]) for c in cap),
              [(c["path"], c["url"][-80:], c["body"][:160]) for c in cap if co_token(c["url"]) or co_token(c["body"])])
        check(nhan + ": header khac Authorization KHONG chua token", not any(
            co_token(json.dumps(c["headers"])) for c in cap))
        # BAI 54: ghep cot OEE da di theo token nguoi hoi (ngu canh auth_plan) -> BIET cu thanh check thuong:
        # MOI luot MES, ke ca ghep OEE, mang Authorization == Bearer <dung token> (gop BAI 55: cau chua co API
        # duoc phep 0 luot)
        chinh = list(cap)
        check(nhan + ": MOI luot MES (ke ca ghep OEE) mang Authorization == Bearer <dung token>", (chinh or chua_co) and all(
            c["auth"] == "Bearer " + mong for c in chinh),
              sorted(set((c["path"], (c["auth"] or "")[:14]) for c in chinh if c["auth"] != "Bearer " + mong)))
        check(nhan + ": log (moi muc, moi logger) KHONG chua token", not any(co_token(x) for x in LOG),
              [x[:200] for x in LOG if co_token(x)][:3])
        check(nhan + ": response /analyze KHONG echo token", not co_token(json.dumps(b, ensure_ascii=False)))
        rep = [c for c in cap if la_report(c)]
        if rep:
            pr = [p for p in PLAN if not p["truoc"].get("endpoint") and p["truoc"].get("action")
                  != "production_order_search"]
            try:
                mong_body = sorted(json.dumps(bo_auth(p["truoc"]), sort_keys=True) for p in pr)
                gui_body = sorted(json.dumps(json.loads(c["body"]), sort_keys=True) for c in rep)
            except Exception as e:  # noqa: BLE001
                mong_body, gui_body = ["loi %r" % e], []
            check(nhan + ": body /report == plan adapter nhan, CHI bo khoa auth (khong mat / doi khoa nao khac)",
                  mong_body == gui_body, (mong_body[:1], gui_body[:1]))
            if mong == USER:
                # BAI 54 vong 2: token di theo CONTEXT cua yeu cau (auth_plan.token_nguoi_hoi), khong chep vao plan con;
                # plan khong bi sua sau luot MES va MOI luot /report mang dung Bearer <token nguoi hoi>.
                check(nhan + ": plan toi nhanh /report KHONG bi sua sau luot MES va moi luot /report mang token nguoi hoi",
                      pr and all(p["truoc"] == p["sau"] for p in pr)
                      and all(c["auth"] == "Bearer " + USER for c in rep),
                      [(p["truoc"] == p.get("sau")) for p in pr])
print("   (phan A: %.0f s)" % (time.time() - t0))
if GHI:
    with open(GHI, "w", encoding="utf-8") as f:
        json.dump(GHI_A, f, ensure_ascii=False)


# ================================================================ B. mes_gateway.request
def goi(method, url, **kw):
    reset_gw()
    # BAI 54 v7: mes_gateway.request dong dau goi auth_plan.kiem_luot_mes -> luot chua khai = ChuaKhai. Phan B kiem
    # byte gui MES (khong kiem quyen) nen khai "yeu cau khong token" (header tuy y duoc, nhu luat san pham).
    from app.adapters import auth_plan as _ap
    from app.adapters import mes_token as _mt
    # B111 (luat B1): yeu cau khong token -> CanDangNhapMes, 0 luot. Phan B do byte (khong do quyen) -> khai DUNG
    # nguoi gui header: Authorization token nguoi hoi -> nguoi_hoi(token do); khong header / token dich vu ->
    # dich_vu("kiem_thu") (job ngoai yeu cau, noi duy nhat con dung token dich vu).
    _hd = _mt.clean(_ap.doc_header(kw.get("headers") or {}))
    _khai = (_ap.dich_vu("kiem_thu: test_bai53_tester B byte gateway") if (not _hd or _hd == SVC)
             else _ap.nguoi_hoi({"mesToken": _hd}))
    with _khai:
        return asyncio.run(mes_gateway.request(method, url, **kw))


def tho(method, url, params=None, json_body=None):
    """Request httpx dung tu doi tuong GOC (khong loc) — chuan de so tung byte."""
    if method == "POST":
        return httpx.Request(method, url, params=params, json=json_body)
    return httpx.Request(method, url, params=params)


import yaml  # noqa: E402

with open(os.path.join(CAY, "app", "config", "templates.yaml"), encoding="utf-8") as f:
    _TPL = yaml.safe_load(f)
MAU = ["FC01", 0, 12, 1.5, True, False, "2026-10-21", ["L1", "L2"], ("P1", "P2"), "Dây chuyền 1 / 라인 / ライン", None,
       "SK-ABCDEFGHIJKLMNOP", "bearer-plate", "Bearer", "a=b&c=d", "eyJabc"]


def _tpls(o):
    if isinstance(o, dict):
        if o.get("endpoint") and o.get("method"):
            yield o
        for v in o.values():
            yield from _tpls(v)
    elif isinstance(o, list):
        for v in o:
            yield from _tpls(v)


so_tpl = 0
for i, t in enumerate(_tpls(_TPL)):
    ten = []
    ten += [str(x) for x in (t.get("params") or []) if not isinstance(x, dict)]
    ten += [str(v) for v in (t.get("query_params") or {}).values() if v]
    ten += [str(k) for k in (t.get("fixed_params") or {})]
    if not ten:
        continue
    so_tpl += 1
    p = {n: MAU[(i + j) % len(MAU)] for j, n in enumerate(dict.fromkeys(ten))}
    m = str(t["method"]).upper()
    url = "http://mes-a.invalid/api/rest/v1" + str(t["endpoint"])
    goc_p = copy.deepcopy(p)
    CAP.clear()
    goi(m, url, params=p, json_body=(copy.deepcopy(p) if m == "POST" else None), headers={"Authorization": "Bearer x"})
    chuan = tho(m, url, params=goc_p, json_body=(goc_p if m == "POST" else None))
    check("B1 template %s (%s): tham so + body hop le gui DUNG tung byte nhu httpx tho" % (t.get("id"), m),
          len(CAP) == 1 and CAP[0]["url"] == str(chuan.url) and CAP[0]["body"] == chuan.content.decode(),
          (CAP and CAP[0]["url"], str(chuan.url), CAP and CAP[0]["body"][:120]))
check("B1 co >= 20 template co tham so trong templates.yaml", so_tpl >= 20, so_tpl)

GIONG = {"tokenCount": 3, "maxTokens": 0, "tokenType": "lot", "authMode": "bearer", "auth": "bearer",
         "keyword": "FC01", "key": "k1", "secretary": "Lan", "passport": "P1", "bearerPlate": "BP-12345678",
         "Token_Type": "x", "AUTHOR": "Kim", "cookieTray": 2, "pageNumber": 0, "flag": False, "rong": None,
         "ds": [{"tokenCount": 1, "con": [{"maxTokens": 2, "auth": "bearer", "s": "Bearer"}]}, 0, "", [1, 2]],
         "tuple": ("a", 1), "ghi_chu": "SK-ABCDEFGHIJKLMNOP bearer-plate eyJabc a=b&c=d", "한글": "라인 1",
         "sau": {"a": {"b": {"c": {"d": {"e": {"tokenType": "z", "v": [0, False, None]}}}}}}}
for m in ("POST", "GET"):
    goc = copy.deepcopy(GIONG)
    vao = copy.deepcopy(GIONG)
    p_vao = {k: v for k, v in vao.items() if not isinstance(v, dict) and not (isinstance(v, list) and v and
                                                                                isinstance(v[0], dict))}
    p_goc = copy.deepcopy(p_vao)
    CAP.clear()
    goi(m, "http://mes-a.invalid/x", params=p_vao, json_body=(vao if m == "POST" else None))
    chuan = tho(m, "http://mes-a.invalid/x", params=p_goc, json_body=(goc if m == "POST" else None))
    check("B2 %s: khoa / gia tri GIONG ten bi mat nhung la du lieu (tokenCount, maxTokens, auth:'bearer', key, "
          "bearer-plate, SK- hoa, long sau, list / tuple, 0 / False / None, unicode) gui DUNG tung byte" % m,
          len(CAP) == 1 and CAP[0]["url"] == str(chuan.url) and CAP[0]["body"] == chuan.content.decode(),
          (CAP and CAP[0]["body"][:200], chuan.content[:200]))
    check("B4 %s: KHONG sua doi tuong cua ben goi (body + tham so)" % m,
          vao == GIONG and p_vao == p_goc)

BI_MAT = {"ok": "giu", "auth": {"mes_token": USER, "token": USER},
          "filters": {"MesToken": USER, "MES_TOKEN": USER, "x": [{"X-Mes-Token": USER, "ok": 1},
                                                                 {"sau": {"sau2": {"Authorization": "Bearer " + USER,
                                                                                   "giu": 0}}}]},
          "externalApiToken": USER, "accessToken": USER, "ghi_chu": "Bearer " + USER,
          "link": "http://h/x?token=" + USER + "&a=1"}
vao = copy.deepcopy(BI_MAT)
CAP.clear()
goi("POST", "http://mes-a.invalid/x", params={"token": USER, "from": "2026-10-01", "mesToken": USER},
    json_body=vao, headers={"Authorization": "Bearer " + USER})
try:
    gui = json.loads(CAP[0]["body"])
except Exception:  # noqa: BLE001
    gui = None
check("B3 khoa bi mat bo o MOI do sau / hoa thuong; khoa du lieu canh do giu nguyen",
      isinstance(gui, dict) and gui.get("ok") == "giu" and "auth" not in gui and gui.get("filters") == {
          "x": [{"ok": 1}, {"sau": {"sau2": {"giu": 0}}}]} and not co_token(CAP[0]["body"]),
      CAP and CAP[0]["body"][:300])
check("B3 tham so URL: bo token / mesToken, giu from", CAP and CAP[0]["query"] == [("from", "2026-10-01")],
      CAP and CAP[0]["query"])
check("B3 header Authorization van mang token (bo loc chi body / tham so)", CAP and CAP[0]["auth"] == "Bearer " + USER)
check("B4 body co bi mat: doi tuong ben goi KHONG bi sua (plan van con auth)", vao == BI_MAT)

# B5 cache
CAP.clear()
reset_gw()


async def _hai(method, **kw):
    # BAI 54 v7: khai "yeu cau khong token" nhu goi() (B5 kiem cache, khong kiem quyen)
    from app.adapters import auth_plan as _ap
    # B111: "yeu cau khong token" -> CanDangNhapMes; header "Bearer x" = token nguoi hoi "x" -> khai dung token do
    # (B5 kiem cache, khong kiem quyen)
    with _ap.nguoi_hoi({"mesToken": "x"}):
        a = await mes_gateway.request(method, "http://mes-a.invalid/c", **kw)
        b = await mes_gateway.request(method, "http://mes-a.invalid/c", **kw)
    return a, b


asyncio.run(_hai("POST", json_body={"a": 1, "auth": {"mes_token": USER}}, headers={"Authorization": "Bearer x"}))
check("B5 POST giong het 2 lan -> 2 luot MES (POST khong cache, nhu truoc)", len(CAP) == 2, len(CAP))
CAP.clear()
reset_gw()
asyncio.run(_hai("GET", params={"a": 1}, headers={"Authorization": "Bearer x"}))
check("B5 GET giong het 2 lan -> 1 luot MES (cache GET giu nguyen)", len(CAP) == 1, len(CAP))

# B6 thu lai
_sleep_goc = asyncio.sleep
NGU = []


async def _ngu(s, *a, **k):
    NGU.append(s)
    await _sleep_goc(0)


asyncio.sleep = _ngu
try:
    CAP.clear()
    KICH["loi_ket_noi"] = 2
    r = goi("POST", "http://mes-a.invalid/r", json_body={"a": 1}, retries=3)
    check("B6 POST: dut 2 lan, retries=3 -> 3 luot, 200, cho 1 s + 2 s", len(CAP) == 3 and r.status_code == 200
          and NGU == [1, 2], (len(CAP), getattr(r, "status_code", None), NGU))
    CAP.clear()
    NGU.clear()
    KICH["loi_ket_noi"] = 2
    try:
        goi("POST", "http://mes-a.invalid/r", json_body={"a": 1}, retries=2)
        loi = None
    except Exception as e:  # noqa: BLE001
        loi = e
    check("B6 POST: dut 2 lan, retries=2 -> nem ConnectError sau 2 luot", isinstance(loi, httpx.ConnectError)
          and len(CAP) == 2, (type(loi).__name__, len(CAP)))
finally:
    asyncio.sleep = _sleep_goc
    KICH["loi_ket_noi"] = 0


# ================================================================ C. ApiDataAdapter
# BAI 55 (co chu y, B105): nhanh POST /report da bo. C0 ghim ke hoach khong endpoint -> MesChuaCoApi, 0 luot MES;
# C1..C4 (body / featureCode / thu lai / MES loi lap lai token) giu muc dich tren cua body con lai: template POST.
def plan_tpl(**them):
    p = {"entity": "production", "template_id": "bai53t", "endpoint": "/bao-cao/bai53t", "method": "POST",
         "query_params": {"lineCode": "lineCode", "token": "token", "ghiChu": "ghiChu"},
         "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21", "lineCode": "L1",
                     "token": USER, "ghiChu": "Bearer " + USER},
         "auth": {"mes_token": USER}}
    p.update(them)
    return p


def la_tpl(c):
    return c["method"] == "POST" and c["path"].endswith("/bao-cao/bai53t")


def plan_rep(**them):
    p = {"entity": "production", "action": "statistic", "metrics": ["scrap_qty"], "group_by": ["line"],
         "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21", "linePks": [1, 2]},
         "auth": {"mes_token": USER}}
    p.update(them)
    return p


from _khai_auth import chay_khai, ctx_tu_auth, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def chay_ad(plan, ad=None):
    reset_gw()
    ad = ad or mes_api_adapter.ApiDataAdapter()
    return chay_khai(mes_api_adapter.ApiDataAdapter._execute_api(ad, plan), ctx=ctx_tu_auth(plan.get("auth")))


class _DemSem:
    def __init__(self):
        self.n = 0

    async def __aenter__(self):
        self.n += 1

    async def __aexit__(self, *a):
        return False


_sem_goc = mes_gateway._sem
dem = _DemSem()
mes_gateway._sem = lambda: dem
try:
    CAP.clear()
    PLAN.clear()
    bat_log()
    LOG.clear()
    for ten, p in (("auth", plan_rep()), ("dich vu", plan_rep(auth=None))):
        CAP.clear()
        p0 = copy.deepcopy(p)
        try:
            chay_ad(p)
            loi = None
        except Exception as e:  # noqa: BLE001
            loi = e
        check("C0 khong endpoint (%s): MesChuaCoApi, 0 luot MES, plan khong bi sua, loi khong chua token" % ten,
              type(loi).__name__ == "MesChuaCoApi" and not CAP and p == p0 and not co_token(str(loi)),
              (type(loi).__name__, [(c["method"], c["path"]) for c in CAP]))
    dem.n = 0
    CAP.clear()
    LOG.clear()
    p = plan_tpl()
    p0 = copy.deepcopy(p)
    rows = chay_ad(p)
    rep = [c for c in CAP if la_tpl(c)]
    try:
        than = json.loads(rep[0]["body"]) if rep else None
    except ValueError:
        than = None
    check("C1 template POST: 1 luot POST, tra dong du lieu", len(rep) == 1 and len(CAP) == 1 and rows,
          ([(c["method"], c["path"]) for c in CAP], rows))
    check("C1 template POST: URL + body KHONG chua token (ke ca filters token / ghiChu 'Bearer x')",
          rep and not co_token(rep[0]["body"]) and not co_token(rep[0]["url"]), rep and rep[0]["body"][:300])
    check("C1 template POST: body giu phan khong bi mat (lineCode, from, to), khong khoa auth",
          isinstance(than, dict) and than.get("lineCode") == "L1" and than.get("from") == "2026-10-21"
          and than.get("to") == "2026-10-21" and "auth" not in than, than)
    check("C1 template POST: Authorization == Bearer token nguoi hoi", rep and rep[0]["auth"] == "Bearer " + USER)
    check("C1 template POST: plan cua ben goi KHONG bi sua", p == p0)
    check("C1 template POST: di qua semaphore cua gateway (gioi han dong thoi)", dem.n == 1, dem.n)
    check("C1 template POST: log KHONG chua token", not any(co_token(x) for x in LOG),
          [x for x in LOG if co_token(x)][:2])
finally:
    mes_gateway._sem = _sem_goc

CAP.clear()
ad = mes_api_adapter.ApiDataAdapter()
ad.feature_code = "user.get"
chay_ad(plan_tpl(), ad)
try:
    b = json.loads(CAP[0]["body"])
except Exception:  # noqa: BLE001
    b = {}
check("C2 template POST co feature code: body them featureCode, van khong auth / token",
      b.get("featureCode") == "user.get" and "auth" not in b and not co_token(CAP[0]["body"]), CAP and CAP[0]["body"])

asyncio.sleep = _ngu
os.environ["EXTERNAL_API_RETRIES"] = "3"
try:
    CAP.clear()
    NGU.clear()
    KICH["loi_ket_noi"] = 1
    try:
        rows = chay_ad(plan_tpl())
    except Exception as e:  # noqa: BLE001
        rows = "loi %s" % type(e).__name__
    check("C3 template POST: dut 1 lan, EXTERNAL_API_RETRIES=3 -> gateway thu lai, 2 luot, co du lieu",
          len(CAP) == 2 and isinstance(rows, list) and rows and NGU == [1], (len(CAP), rows, NGU))
    CAP.clear()
    KICH["loi_ket_noi"] = 3
    try:
        chay_ad(plan_tpl())
        loi = None
    except Exception as e:  # noqa: BLE001
        loi = e
    check("C3 template POST: dut het 3 lan -> NOI loi ket noi (khong nuot thanh rong)", isinstance(loi, httpx.ConnectError)
          and len(CAP) == 3, (type(loi).__name__, len(CAP)))
finally:
    asyncio.sleep = _sleep_goc
    os.environ["EXTERNAL_API_RETRIES"] = "1"
    KICH["loi_ket_noi"] = 0

KICH.update(status=500, than='{"message": "loi gia", "echo": "Bearer %s", "q": "?token=%s"}' % (USER, USER))
try:
    CAP.clear()
    bat_log()
    LOG.clear()
    try:
        chay_ad(plan_tpl())
        loi = None
    except Exception as e:  # noqa: BLE001
        loi = e
    check("C4 template POST MES 500 lap lai token: nem loi HTTP (B93), log + thong diep loi KHONG chua token",
          loi is not None and not co_token(str(loi)) and not any(co_token(x) for x in LOG),
          (type(loi).__name__, [x[:160] for x in LOG if co_token(x)][:2]))
finally:
    KICH.update(status=200, than=None)

CAP.clear()
bat_log()
LOG.clear()
chay_ad({"action": "production_order_search", "filters": {"factoryCode": "TMS", "from": "2026-10-21",
                                                          "to": "2026-10-21", "poType": "N"},
         "auth": {"mes_token": USER}})
check("C5 production_order_search: GET /productionOrder/search, URL khong token, header token nguoi hoi, log sach",
      len(CAP) == 1 and CAP[0]["method"] == "GET" and CAP[0]["path"].endswith("/productionOrder/search")
      and not co_token(CAP[0]["url"]) and CAP[0]["auth"] == "Bearer " + USER and not any(co_token(x) for x in LOG),
      CAP and (CAP[0]["url"], CAP[0]["auth"]))

for ten, hdr, mong in (("X-Mes-Token nguoi hoi", {"X-Mes-Token": USER}, USER), ("dich vu", {}, SVC)):
    CAP.clear()
    bat_log()
    LOG.clear()
    r = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/bb/kiem tra.pdf"},
                   headers={"Authorization": "Bearer " + API_KEY, **hdr})
    if mong == SVC:
        # B111 (luat B1): /files/mes khong X-Mes-Token -> 401 "can dang nhap MES", 0 luot MES, khong ghep token dich
        # vu (truoc: tai bang token env). Kiem luat moi; ro ri token (response / log) van kiem.
        check("C6 /files/mes (%s): B111 401 can dang nhap, 0 luot MES, khong lo token, log sach" % ten,
              r.status_code == 401 and not CAP and not co_token(r.text) and not any(co_token(x) for x in LOG),
              (r.status_code, len(CAP)))
        continue
    check("C6 /files/mes (%s): 200, URL MES chi co filePath, header == Bearer token, log sach" % ten,
          r.status_code == 200 and len(CAP) == 1 and CAP[0]["query"] == [("filePath", "uploads/bb/kiem tra.pdf")]
          and CAP[0]["auth"] == "Bearer " + mong and not co_token(CAP[0]["url"])
          and not any(co_token(x) for x in LOG), (r.status_code, CAP and (CAP[0]["url"], CAP[0]["auth"])))


# ================================================================ D. ApiDataAdapter.bearer
from app.adapters import oee_service  # noqa: E402

HONG = "tôken-hỏng-0123456789"


def ad_env(ext, mes):
    for k, v in (("EXTERNAL_API_TOKEN", ext), ("MES_API_TOKEN", mes)):
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        return mes_api_adapter.ApiDataAdapter()
    finally:
        os.environ["EXTERNAL_API_TOKEN"] = SVC
        os.environ.pop("MES_API_TOKEN", None)


def oee_env(oee, ext):
    for k, v in (("OEE_API_TOKEN", oee), ("EXTERNAL_API_TOKEN", ext)):
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        return oee_service.OeeService()._token
    finally:
        os.environ["EXTERNAL_API_TOKEN"] = SVC
        os.environ["OEE_API_TOKEN"] = SVC


BANG = [  # (EXTERNAL_API_TOKEN, MES_API_TOKEN, bearer mong doi)
    (SVC, None, SVC), ("Bearer " + SVC, None, "Bearer " + SVC), (None, SVC, SVC), ("", SVC, SVC),
    (SVC, "khac-0123456789", SVC), (HONG, None, ""), (HONG, SVC, ""), ("​" + SVC, None, "​" + SVC),
    (None, None, ""), ("   ", SVC, "   "),
]
for ext, mes, mong in BANG:
    mes_token._DV_DA_LOG.clear()
    got = ad_env(ext, mes).bearer
    mes_token._DV_DA_LOG.clear()
    oee = oee_env(ext, mes)  # cung vi tri trong chuoi `or`: OEE_API_TOKEN <-> EXTERNAL_API_TOKEN
    check("D1 env EXTERNAL=%r MES=%r -> bearer %r, == luat oee cung vi tri" % (
        (ext or "")[:12], (mes or "")[:12], mong[:12]), got == mong and got == oee, (got, oee))

mes_token._DV_DA_LOG.clear()
bat_log()
LOG.clear()
ad_env(HONG, None)
ad_env(HONG, None)
cau_hinh = [x for x in LOG if "[CAU HINH]" in x]
check("D2 token dich vu hong: 1 dong [CAU HINH] (2 adapter -> van 1), ghi ten 'api', KHONG ghi gia tri",
      len(cau_hinh) == 1 and " api " in cau_hinh[0] and HONG not in cau_hinh[0] and "0123456789" not in cau_hinh[0],
      cau_hinh)

# BAI 55 (co chu y): ke hoach khong endpoint nay nem MesChuaCoApi truoc khi goi MES -> kiem header tren template POST
ad_h = ad_env(HONG, None)
CAP.clear()
chay_ad(plan_tpl(), ad_h)
check("D3 dich vu hong + token nguoi hoi -> MES nhan Bearer token nguoi hoi", len(CAP) == 1 and CAP[0]["auth"]
      == "Bearer " + USER, CAP and CAP[0]["auth"])
CAP.clear()
try:
    chay_ad(plan_tpl(auth=None), ad_h)
    loi = None
except Exception as e:  # noqa: BLE001
    loi = e
check("D3 dich vu hong + khong token nguoi hoi -> mes_missing_access_token, 0 luot MES, KHONG TokenHong",
      loi is not None and "mes_missing_access_token" in str(loi) and not isinstance(loi, mes_token.TokenHong)
      and not CAP, (type(loi).__name__, str(loi)[:80], len(CAP)))
CAP.clear()
chay_ad(plan_tpl(auth=None), ad_env("Bearer " + SVC, None))
check("D4 dich vu 'Bearer x' -> header 'Bearer x' (khong 'Bearer Bearer')", CAP and CAP[0]["auth"] == "Bearer " + SVC,
      CAP and CAP[0]["auth"])

mes_api_adapter.ApiDataAdapter._execute_api = _goc_api


# E759 gate (GS E555/E312-A1): a receipt plan with no receipt type asks back
# (wh_hoi_loai) and never reaches MES, even though MES would answer 200. It sits
# before D0/F: that section reads the e470fff baseline commit, which this tree does
# not have, so anything after it never runs here.
code, b = hoi("nhập kho TMS hôm nay", "vi", {"mesToken": USER})
check("E759 gate nhap khong loai: HTTP 200", code == 200, (code, b.get("error")))
check("E759 gate nhap khong loai: hoi lai loai (wh_hoi_loai)",
      "Chưa rõ loại nhập / xuất kho" in str(b.get("chat_text") or ""), str(b.get("chat_text") or "")[:200])
check("E759 gate nhap khong loai: khong goi MES", not CAP,
      sorted(set((c["method"], c["path"]) for c in CAP)))

# ================================================================ D0 so nen + F dot bien (chi tien trinh me)
def git_show(rev, path):
    return subprocess.run(["git", "-C", BACKEND, "show", "%s:Backend/%s" % (rev, path)], capture_output=True,
                          text=True, check=True).stdout


AD = "app/adapters/"
try:  # BAI 54 v5: cay nay token_nguoi_hoi con nhan plan khong (cay truoc v5 nhan, v5 bo)
    import inspect as _insp
    from app.adapters import auth_plan as _ap53
    _ap_co_tham_so = bool(_insp.signature(_ap53.token_nguoi_hoi).parameters)
except (ImportError, AttributeError):
    _ap_co_tham_so = True
DOT_BIEN = [
    ("D0 = mes_api_adapter.py + mes_gateway.py cua e470fff", None),
    ("M1 gateway khong loc body", [(AD + "mes_gateway.py", "        json_body = mes_token.scrub_secrets(json_body, bi_mat)",
                                    "        json_body = json_body")]),  # BAI 55: scrub them bi_mat theo gia tri
    ("M2 gateway khong loc tham so", [(AD + "mes_gateway.py", "        params = mes_token.scrub_secrets(params, bi_mat)",
                                       "        params = params")]),  # BAI 55: scrub them bi_mat theo gia tri
    ("M3 /report quay lai httpx thang (chi mes_api_adapter.py cua e470fff)", "adapter_cu"),
    ("M4 scrub_secrets bo luat 'auth' la dict", [(AD + "mes_token.py",
                                                  'if nk in _SECRET_KEYS or (nk == "auth" and isinstance(v, dict)):',
                                                  "if nk in _SECRET_KEYS:")]),
    ("M5 gateway bo auth TAI CHO tren doi tuong ben goi", [(AD + "mes_gateway.py",
                                                            "        json_body = mes_token.scrub_secrets(json_body, bi_mat)",
                                                            "        json_body.pop('auth', None) if isinstance("
                                                            "json_body, dict) else None")]),
    ("M6 scrub_secrets bo moi khoa CHUA 'token'", [(AD + "mes_token.py", "if nk in _SECRET_KEYS or (nk ==",
                                                    'if nk in _SECRET_KEYS or "token" in nk or (nk ==')]),
    ("M7 gateway cache ca POST", [(AD + "mes_gateway.py", 'use_cache = cacheable and method == "GET"',
                                   "use_cache = cacheable")]),
    # BAI 55 (co chu y): nhanh POST /report da bo -> M8 / M13 dot bien cung loi tren dong goi gateway cua template
    ("M8 template GET/POST bo thu lai (retries=1)", [(AD + "mes_api_adapter.py", '                    retries=retries,\n                )\n            except Exception as e:\n                logger.warning("MES %s loi:',
                                                      '                    retries=1,\n                )\n            except Exception as e:\n                logger.warning("MES %s loi:')]),
    ("M9 bearer doc env thang (khong dich_vu_token)", [(AD + "mes_api_adapter.py",
                                                        'self.bearer = mes_token.dich_vu_token("api", os.getenv('
                                                        '"EXTERNAL_API_TOKEN") or os.getenv("MES_API_TOKEN") or "")',
                                                        'self.bearer = os.getenv("EXTERNAL_API_TOKEN") or os.getenv('
                                                        '"MES_API_TOKEN")')]),
    ("M10 bearer dao thu tu env (MES_API_TOKEN truoc)", [(AD + "mes_api_adapter.py",
                                                          'os.getenv("EXTERNAL_API_TOKEN") or os.getenv('
                                                          '"MES_API_TOKEN") or "")',
                                                          'os.getenv("MES_API_TOKEN") or os.getenv('
                                                          '"EXTERNAL_API_TOKEN") or "")')]),
    ("M11 gateway bo tham so gia tri rong / 0 / False", [(AD + "mes_gateway.py",
                                                          "        params = mes_token.scrub_secrets(params, bi_mat)",
                                                          "        params = {k: v for k, v in mes_token.scrub_secrets("
                                                          "params, bi_mat).items() if v}")]),
    ("M12 gateway khong qua semaphore", [(AD + "mes_gateway.py", "                async with _sem():",
                                          "                async with asyncio.Lock():")]),
    ("M13 template GET/POST gui header rong", [(AD + "mes_api_adapter.py", '                    json_body=(payload if method == "POST" else None),\n                    headers=headers,\n',
                                                '                    json_body=(payload if method == "POST" else None),\n                    headers={},\n')]),
]


def chay_con(cay, ghi=None):
    env = dict(os.environ, BAI53T_CAY=cay)
    env.pop("BAI53T_GHI", None)
    if ghi:
        env["BAI53T_GHI"] = ghi
    try:
        p = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=cay, env=env, capture_output=True,
                           text=True, timeout=900)
        out = p.stdout
        # BAI 54 v7: chot kiem_luot_mes nem TronNguoiHoi ngay o luot MES sai header (vd M13 header rong) -> con chet
        # giua chung (rc != 0, da in SAI) truoc dong tong. Chet sau khi da co SAI = dot bien BI BAT, ghi ro de khong
        # lan voi "con chay xong ma DAT".
        _cu = (out.strip().splitlines() or [""])[-1]
        if p.returncode != 0 and not _cu.startswith(("DAT", "HONG")) and any(
                x.startswith("SAI ") for x in out.splitlines()):
            out += "\nHONG (con chet giua chung sau khi da co SAI, rc=%d)" % p.returncode
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        out += "\nQUA GIO"
    dong = [x for x in out.splitlines() if x.startswith("SAI ")]
    cuoi = (out.strip().splitlines() or [""])[-1]
    return dong, cuoi


def ap(tmp, ds):
    for f, cu, moi in ds:
        fp = os.path.join(tmp, f)
        with open(fp, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) != 1:
            return "moc %r xuat hien %d lan trong %s" % (cu[:60], s.count(cu), f)
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi))
    return None


if not CON:
    for ten, ds in DOT_BIEN:
        tmp = tempfile.mkdtemp(prefix="bai53t_")
        try:
            for thu_muc in ("app", "models", "semantic"):  # app.py import models.chat
                if os.path.isdir(os.path.join(CAY, thu_muc)):
                    shutil.copytree(os.path.join(CAY, thu_muc), os.path.join(tmp, thu_muc),
                                    ignore=shutil.ignore_patterns("__pycache__"))
            loi = None
            if ds is None or ds == "adapter_cu":
                files = [AD + "mes_api_adapter.py"] + ([AD + "mes_gateway.py"] if ds is None else [])
                for f in files:
                    nd = git_show(GOC, f)
                    # BAI 54 v5: token_nguoi_hoi bo tham so plan (gia tri da bi bo qua tu v4) -> adapter e470fff goi
                    # token_nguoi_hoi(execution_plan) nem TypeError truoc luot MES dau, D0/M3 chet vi sai chu ky chu
                    # khong vi loi /report can tai hien. Doi DUNG loi goi do theo chu ky moi; phan /report giu nguyen.
                    if f.endswith("mes_api_adapter.py") and not _ap_co_tham_so:
                        nd = nd.replace("auth_plan.token_nguoi_hoi(execution_plan)", "auth_plan.token_nguoi_hoi()")
                    with open(os.path.join(tmp, f), "w", encoding="utf-8") as fh:
                        fh.write(nd)
            else:
                loi = ap(tmp, ds)
            check("F dot bien '%s' ap duoc" % ten, loi is None, loi)
            if loi:
                continue
            ghi = os.path.join(tmp, "ghi_a.json") if ds is None else None
            dong, cuoi = chay_con(tmp, ghi)
            check("F dot bien '%s' -> HONG (bi bat)" % ten, cuoi.startswith("HONG"), cuoi)
            print("   %s: %s | %s" % (ten, cuoi, "; ".join(x[4:90] for x in dong[:3])))
            if ds is None:
                try:
                    with open(ghi, encoding="utf-8") as fh:
                        cu = json.load(fh)
                except Exception as e:  # noqa: BLE001
                    cu = {}
                    print("   khong doc duoc ghi D0: %r" % e)
                lo = 0
                for k, moi in GHI_A.items():
                    c = cu.get(k)
                    if c is None:
                        check("D0 so nen %s: co ban ghi e470fff" % k[:50], False)
                        continue

                    def khoa(x):
                        return json.dumps([x["method"], x["path"], x["query"], x["body"]], ensure_ascii=False)
                    kr_moi = collections.Counter(khoa(x) for x in moi if not la_report(x))
                    kr_cu = collections.Counter(khoa(x) for x in c if not la_report(x))
                    if k.split("|", 1)[0] in CAU_CHUA_CO:
                        # BAI 55 (co chu y, B105): e470fff nhan dong tu POST /report roi goi tiep cac luot phu thuoc
                        # dong do; nay /report khong con -> chuoi luot sau doi theo. Ghim: 0 luot /report (duoi) +
                        # moi luot con lai sach token (phan A); in khac biet de doc, khong so 1-1.
                        print("   GHI CHU D0 %s: chi ban moi %s | chi e470fff %s" % (
                            k[:40], sorted(set(kr_moi) - set(kr_cu))[:2], sorted(set(kr_cu) - set(kr_moi))[:2]))
                    else:
                        check("D0 so nen %s: moi luot MES KHONG phai /report giong het e470fff (method/path/query/body)"
                              % k[:50], kr_moi == kr_cu, (set(kr_moi) ^ set(kr_cu)))
                    # BAI 55 (co chu y, B105): ban moi KHONG con luot POST /report nao (truoc: body = plan bo auth)
                    r_moi = [x["path"] for x in moi if la_report(x)]
                    check("D0 so nen %s: 0 luot POST /report (e470fff: %d)" % (k[:50], sum(map(la_report, c))),
                          r_moi == [], r_moi)
                    lo += sum(1 for x in c if la_report(x) and USER in x["body"])
                with open(os.path.join(CAY, AD + "auth_plan.py"), encoding="utf-8") as fh:
                    _v4 = "def authorization(" in fh.read()
                if _v4:
                    # BAI 54 v4 (doi ky vong, can S2 duyet): ban chep token trong plan["auth"] (tool_selector /
                    # semantic_resolver / decision_engine) da bo tan noi sinh -> adapter e470fff (doc plan["auth"], dua
                    # plan vao body POST /report) cay ghep vao cay nay KHONG con token nguoi hoi nao de lo. Loi cu chi
                    # tai hien duoc khi plan con mang token; F 'D0 -> HONG' van phai bat (luot /report).
                    check("D0 v4: adapter e470fff tren cay v4 khong con token nguoi hoi de lo vao body (plan khong "
                          "mang auth)", lo == 0, lo)
                else:
                    check("D0 tai hien loi: e470fff gui token nguoi hoi trong body POST /report (>= 1 luot)", lo > 0, lo)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

if biet_ds:
    print("   BIET: %d dong loi co san ngoai BAI 53 (khong tinh) — ghep OEE dung token dich vu" % len(biet_ds))
# BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
for _t, _ok, _info in hai_ca_v5('api', 'oee'):
    check(_t, _ok)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
