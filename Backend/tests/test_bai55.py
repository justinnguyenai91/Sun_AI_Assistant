# -*- coding: utf-8 -*-
"""BAI 55 (goc BAI 53) — moi luot Sun goi MES di qua MOT cua mes_gateway, body chi tu danh sach khai bao, loi noi ra.

  R  tai hien (DO tren 04530792):
     R1 plan khong endpoint -> truoc: POST .../report voi body = nguyen plan; nay: 0 luot HTTP, MesChuaCoApi
     R2 gateway: token nguoi hoi / token dich vu duoi khoa LA (khong co trong _SECRET_KEYS) hoac lap trong chuoi
        -> truoc di nguyen trong body / URL; nay che theo gia tri
     R3 production_order_search + lam giau PO + tai file /files/mes -> truoc httpx thang (khong qua gateway)
     R4 loi o 3 duong do -> truoc nuot thanh [] / bang thieu line; nay noi ra (MesAuthError / HTTPStatusError /
        TransportError / MesKhongDocDuoc)
  G  tong quat (dau vao khac ca cua coder BAI 53): endpoint template = "/report", khoa long sau, list, token co
     "Bearer " / khoang trang, token dich vu ngan (< 8 ky tu khong che theo gia tri), POST template
  F  tai file qua gateway: bytes PDF nguyen, content-type, 401/601 -> 403, 404 / rong -> 404, 500 -> 502,
     dut mang -> 502, khong cache, token khong vao URL
  C  cau "chua co API" vi/en/ko trong CAU_THEO_MA, khac cau "MES loi", khong so HTTP
  E  dau-cuoi: cau chat -> /analyze (TestClient, planner + adapter THAT, MES gia) -> error mes_chua_co_api, cau
     dung ngon ngu, 0 luot /report, khong "404"
  X  app/data/mes_source.py da xoa, khong ai import

0 Groq (chat_async nem loi), MES gia = httpx.MockTransport (host .invalid), khong DB, khong Redis.
Token trong test la chuoi GIA. Chay tu Backend: python tests/test_bai55.py.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import io
import json
import os
import sys

USER = "NGUOIHOI-gia-bai55-0123456789"
SVC = "DICHVU-gia-bai55-9876543210"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai55", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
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
# path -> ham(req) -> httpx.Response | Exception (nem). Mac dinh: 200 JSON rong.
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

import logging  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import errors, mes_api_adapter, mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F)
import _mig_plan as mp  # noqa: E402  (1B gate F)
from app import response_blocks  # noqa: E402

# Truoc BAI 55 lop chua co -> lop gia khong ai nem (test van chay het va bao DO, khong vo o import)
ChuaCoApi = getattr(errors, "MesChuaCoApi", None) or type("ChuaCoApiChuaCo", (Exception,), {})

logging.getLogger("app").setLevel(logging.CRITICAL)
logging.getLogger("app.adapters.mes_api_adapter").setLevel(logging.CRITICAL)
logging.getLogger("app.adapters.mes_gateway").setLevel(logging.CRITICAL)

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


# Dem luot qua gateway (spy tren ham module: adapter / app.py deu goi mes_gateway.request)
GW = []
_goc_req = mes_gateway.request


async def _spy_req(method, url, **kw):
    GW.append((method, mes_gateway._bo_query(url)))
    return await _goc_req(method, url, **kw)


mes_gateway.request = _spy_req


def don():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    CAP.clear()
    GW.clear()
    TRA.clear()


from _khai_auth import chay_khai, ctx_tu_auth, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def chay(plan):
    """(ket qua | None, loi | None) cua ApiDataAdapter()._execute_api(plan)."""
    try:
        return chay_khai(mes_api_adapter.ApiDataAdapter()._execute_api(dict(plan)), ctx=ctx_tu_auth(plan.get("auth"))), None
    except Exception as e:  # noqa: BLE001
        return None, e


def co_token(c):
    return any(t in c["body"] + c["url"] for t in (USER, SVC))


# ============================================================ R1: nhanh khong endpoint -> khong goi MES
for ten, plan in (
        ("plan khong endpoint, action statistic, token nguoi hoi",
         {"entity": "production", "action": "statistic", "metrics": ["scrap_qty"], "factoryCode": "TMS",
          "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"},
          "auth": {"mes_token": USER}}),
        ("plan khong endpoint, che do dich vu", {"entity": "defect", "action": "statistic", "factoryCode": "TMS",
                                                  "filters": {"factoryCode": "TMS"}}),
        ("plan co endpoint nhung khong method (cau hinh thieu) -> cung khong goi /report",
         {"entity": "defect", "action": "statistic", "endpoint": "/process-defect/search-v2",
          "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": USER}}),
        ("plan action la (khong phai production_order_search)",
         {"action": "bao_cao_la", "factoryCode": "TMS", "filters": {"factoryCode": "TMS"}}),
):
    don()
    kq, loi = chay(plan)
    check("R1 %s: nem MesChuaCoApi" % ten, isinstance(loi, ChuaCoApi), (kq, type(loi).__name__))
    check("R1 %s: 0 luot HTTP toi MES (khong /report)" % ten, not CAP, [(c["method"], c["path"]) for c in CAP])

# G: template tro ve dia chi mac dinh /report (endpoint khai "/report") -> cung luat
don()
kq, loi = chay({"entity": "x", "action": "statistic", "endpoint": "/report", "method": "POST",
                "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": USER}})
check("G endpoint template '/report' (POST): MesChuaCoApi, 0 luot HTTP",
      isinstance(loi, ChuaCoApi) and not CAP, (type(loi).__name__, [(c["method"], c["path"]) for c in CAP]))
don()
kq, loi = chay({"entity": "x", "action": "statistic", "endpoint": "/report/", "method": "GET",
                "filters": {"factoryCode": "TMS"}})
check("G endpoint template '/report/' (GET, dau / cuoi): MesChuaCoApi, 0 luot HTTP",
      isinstance(loi, ChuaCoApi) and not CAP, (type(loi).__name__, len(CAP)))
check("G MesChuaCoApi KHONG phai HTTPStatusError (khong ra cau 'MES loi N')",
      not issubclass(ChuaCoApi, httpx.HTTPStatusError) and not issubclass(ChuaCoApi,
                                                                                    httpx.TransportError))


# ============================================================ R2: gateway che theo gia tri bi mat cua luot
def gw(method, body=None, params=None, headers=None):
    don()
    # BAI 54 v7: moi luot MES phai khop khai bao (chot kiem_luot_mes dau gateway). Test nay do bo loc bi mat cua
    # gateway, khong do danh tinh -> khai nguoi hoi "khong token" (moi header hop le), che do dich vu cua yeu cau
    from app.adapters import auth_plan as _ap
    from app.adapters import mes_token as _mt
    # B111 (luat B1): khai "khong token" trong yeu cau -> CanDangNhapMes, 0 luot (khong con che do dich vu cua yeu
    # cau). Bo loc bi mat cua gateway khong phu thuoc danh tinh -> khai DUNG nguoi gui header: header token nguoi hoi ->
    # nguoi_hoi(token do); header token dich vu / khong Authorization -> dich_vu("kiem_thu") (job ngoai yeu cau, luot
    # duy nhat con duoc dung token dich vu).
    _hd = _mt.clean(_ap.doc_header(headers or {}))
    _khai = (_ap.dich_vu("kiem_thu: test_bai55 R2 bo loc bi mat gateway") if (not _hd or _hd == SVC)
             else _ap.nguoi_hoi({"mesToken": _hd}))
    try:
        with _khai:
            asyncio.run(mes_gateway.request(method, "http://mes-a.invalid/api/rest/v1/x", params=params,
                                            json_body=body, headers=headers or {}, retries=1, cacheable=False))
    except Exception as e:  # noqa: BLE001
        return e
    return None


H_USER = {"Authorization": "Bearer " + USER}
H_SVC = {"Authorization": "Bearer " + SVC}
for ten, method, body, params, hd in (
        ("token nguoi hoi duoi khoa la 'x' (body)", "POST", {"x": USER}, None, H_USER),
        ("token nguoi hoi long sau filters.maBaoMat (body)", "POST", {"filters": {"maBaoMat": USER}}, None, H_USER),
        ("token nguoi hoi trong list (body)", "POST", {"ds": ["a", USER]}, None, H_USER),
        ("token nguoi hoi lap trong chuoi (body)", "POST", {"ghi": "abc %s def" % USER}, None, H_USER),
        ("token nguoi hoi trong tham so URL khoa la", "GET", None, {"q": USER}, H_USER),
        ("token dich vu duoi khoa la (body, header = token nguoi hoi)", "POST", {"y": SVC}, None, H_USER),
        ("token dich vu trong tham so URL (header dich vu)", "GET", None, {"z": "x" + SVC}, H_SVC),
        ("header 'Bearer   tok' khoang trang + chu thuong 'bearer'", "POST", {"x": USER}, None,
         {"authorization": "bearer   " + USER + "  "}),
        ("header X-Mes-Token (khong phai Authorization)", "GET", None, {"q": USER}, {"X-Mes-Token": USER}),
):
    e = gw(method, body, params, hd)
    check("R2 %s: luot da gui" % ten, e is None and len(CAP) == 1, (e, len(CAP)))
    check("R2 %s: body / URL KHONG chua token" % ten, CAP and not co_token(CAP[0]),
          CAP and (CAP[0]["body"][:200], CAP[0]["url"][:200]))
# Gia tri ngan (< 8) khong che theo gia tri (luat _MIN_SECRET_LEN): khong pha du lieu that
e = gw("GET", None, {"line": "CA01"}, {"Authorization": "Bearer CA01"})
check("G token ngan 'CA01' (< 8 ky tu) KHONG thay gia tri cung ten trong tham so (khong pha du lieu)",
      CAP and "line=CA01" in CAP[0]["url"], CAP and CAP[0]["url"])
# Du lieu thuong van di nguyen
e = gw("POST", {"pageSize": 1000, "from": "2026-10-01", "lineCodes": ["L1", "L2"]}, {"factoryPk": "FAC01-6"}, H_USER)
check("G du lieu thuong (khong bi mat) di nguyen trong body + URL",
      CAP and json.loads(CAP[0]["body"]) == {"pageSize": 1000, "from": "2026-10-01", "lineCodes": ["L1", "L2"]}
      and "factoryPk=FAC01-6" in CAP[0]["url"], CAP and (CAP[0]["body"], CAP[0]["url"]))
check("G header Authorization van mang token (che o body/URL, khong o header)",
      CAP and CAP[0]["auth"] == "Bearer " + USER, CAP and CAP[0]["auth"] and CAP[0]["auth"][:12])

# ============================================================ R3 + R4: production_order_search
PO_PLAN = {"action": "production_order_search", "filters": {"factoryCode": "TMS", "from": "2026-10-21",
                                                            "to": "2026-10-21"}, "auth": {"mes_token": USER}}
don()
TRA["/productionOrder/search"] = lambda req: httpx.Response(200, json={"data": [{"poCode": "PO1"}]})
kq, loi = chay(PO_PLAN)
check("R3 production_order_search: tra dong MES", kq == [{"poCode": "PO1"}], (kq, loi))
check("R3 production_order_search: qua mes_gateway.request", ("GET", "http://mes-a.invalid/api/rest/v1/productionOrder/search") in GW, GW)
check("R3 production_order_search: header token nguoi hoi, URL khong token",
      CAP and CAP[0]["auth"] == "Bearer " + USER and not co_token(CAP[0]), CAP and CAP[0]["url"])


def _no(e):
    return lambda req: e


for ten, f, lop in (
        ("401", lambda req: httpx.Response(401, json={"statusCode": "unauthorized"}), errors.MesAuthError),
        ("601", lambda req: httpx.Response(601, json={"statusCode": "unauthorized_invalid_token"}), errors.MesAuthError),
        ("500", lambda req: httpx.Response(500, text="loi"), httpx.HTTPStatusError),
        ("200 than HTML", lambda req: httpx.Response(200, text="<html>proxy</html>"), mes_gateway.MesKhongDocDuoc),
        ("ReadError (dut tunnel, khong nam trong 3 loi thu lai)", _no(httpx.ReadError("dut")), httpx.TransportError),
        ("ConnectError", _no(httpx.ConnectError("khong toi")), httpx.TransportError),
        ("loi la ValueError trong client", _no(ValueError("la")), ValueError),
):
    don()
    TRA["/productionOrder/search"] = f
    kq, loi = chay(PO_PLAN)
    check("R4 production_order_search %s: nem %s (khong nuot thanh [])" % (ten, lop.__name__),
          isinstance(loi, lop) and kq is None, (kq, type(loi).__name__))

# ============================================================ R3 + R4: lam giau PO cho loi theo line
DEF_PLAN = {"entity": "defect", "action": "statistic", "endpoint": "/process-defect/search-v2", "method": "GET",
            "group_by": ["line"], "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"},
            "auth": {"mes_token": USER}}
# Lam giau PO chi chay khi MES tra MANG o goc (nhanh `isinstance(data, list)` cua _execute_api)
_DEF_ROWS = lambda req: httpx.Response(200, json=[{"poCode": "PO1", "qty": 3}, {"poCode": "PO2", "qty": 1}])
don()
TRA["/process-defect/search-v2"] = _DEF_ROWS
TRA["/productionOrder/search"] = lambda req: httpx.Response(200, json={"data": [
    {"poCode": "PO1", "line": {"code": "L1", "name": "Line 1"}}, {"poCode": "PO2", "lineCode": "L2"}]})
kq, loi = chay(DEF_PLAN)
check("R3 lam giau PO: dong loi duoc gan line (doi chung duong dung)",
      isinstance(kq, list) and [r.get("lineCode") for r in kq] == ["L1", "L2"], (kq, loi))
check("R3 lam giau PO: luot PO qua mes_gateway.request",
      any(u.endswith("/productionOrder/search") for _, u in GW), GW)
check("R3 lam giau PO: moi luot header token nguoi hoi, URL khong token",
      len(CAP) == 2 and all(c["auth"] == "Bearer " + USER and not co_token(c) for c in CAP),
      [(c["path"], c["auth"] and c["auth"][:12]) for c in CAP])
for ten, f, lop in (
        ("401", lambda req: httpx.Response(401, json={"statusCode": "unauthorized"}), errors.MesAuthError),
        ("403", lambda req: httpx.Response(403, json={"statusCode": "FORBIDDEN"}), errors.MesAuthError),
        ("404", lambda req: httpx.Response(404, json={"error": "Not Found"}), httpx.HTTPStatusError),
        ("503", lambda req: httpx.Response(503, text="bao tri"), httpx.HTTPStatusError),
        ("200 than cat ngang", lambda req: httpx.Response(200, text='{"data": [{"poCo'), mes_gateway.MesKhongDocDuoc),
        ("ReadTimeout", _no(httpx.ReadTimeout("cham")), httpx.TransportError),
        ("RemoteProtocolError", _no(httpx.RemoteProtocolError("dut")), httpx.TransportError),
):
    don()
    TRA["/process-defect/search-v2"] = _DEF_ROWS
    TRA["/productionOrder/search"] = f
    kq, loi = chay(DEF_PLAN)
    check("R4 lam giau PO %s: nem %s (khong tra bang loi thieu line)" % (ten, lop.__name__),
          isinstance(loi, lop) and kq is None, (kq, type(loi).__name__))

# ============================================================ R4: nhanh template — loi la khong con thanh []
for ten, f, lop in (
        ("ValueError trong client", _no(ValueError("la")), ValueError),
        ("ReadError", _no(httpx.ReadError("dut")), httpx.TransportError),
        ("200 than rong", lambda req: httpx.Response(200, text=""), mes_gateway.MesKhongDocDuoc),
):
    don()
    TRA["/process-defect/search-v2"] = f
    kq, loi = chay(dict(DEF_PLAN, group_by=["symptom"]))
    check("R4 template GET %s: nem %s (khong nuot thanh [])" % (ten, lop.__name__),
          isinstance(loi, lop) and kq is None, (kq, type(loi).__name__))
don()
TRA["/process-defect/search-v2"] = lambda req: httpx.Response(200, json={"data": []})
kq, loi = chay(dict(DEF_PLAN, group_by=["symptom"]))
check("G template GET 200 rong -> [] (khong co du lieu that, khong phai loi)", kq == [] and loi is None, (kq, loi))
don()
TRA["/x/search"] = lambda req: httpx.Response(200, json={"data": [{"a": 1}]})
kq, loi = chay({"entity": "x", "action": "statistic", "endpoint": "/x/search", "method": "POST",
                "filters": {"factoryCode": "TMS", "maBaoMat": USER}, "query_params": {"maBaoMat": "secretParam"},
                "auth": {"mes_token": USER}})
check("G template POST: query_params map token sang khoa la 'secretParam' -> body / URL van khong token",
      kq == [{"a": 1}] and CAP and not co_token(CAP[0]), (kq, loi, CAP and (CAP[0]["body"][:200], CAP[0]["url"][:200])))

# ============================================================ S: dang than 200 — MOT luat (_hang_tu_than)
# Truoc: _execute_api 4 cho `return []` + lam giau PO bo qua dang la -> du lieu khong doc duoc thanh "khong co du lieu".
# Nay: dong / null / vo trang (phan_trang.la_vo_trang, luat B72) -> dung nhu MES noi; dang khac -> MesKhongDocDuoc.
TPL = dict(DEF_PLAN, group_by=["symptom"])
for ten, than, mong in (
        ("{data: [..]}", {"data": [{"a": 1}]}, [{"a": 1}]),
        ("{data: {content: [..]}}", {"data": {"content": [{"a": 2}], "totalPages": 1}}, [{"a": 2}]),
        ("{data: {rows: [..]}}", {"data": {"rows": [{"a": 3}]}}, [{"a": 3}]),
        ("{content: [..]} o goc", {"content": [{"a": 4}], "totalPages": 1}, [{"a": 4}]),
        ("{rows: [..]} o goc", {"rows": [{"a": 5}]}, [{"a": 5}]),
        ("{data: null}", {"data": None}, []),
        ("{data: {}} (vo trang)", {"data": {}}, []),
        ("{data: {content: null, totalPages: 0}} (vo trang)", {"data": {"content": None, "totalPages": 0}}, []),
        ("null o goc", None, []),
        ("{content: 'x'} o goc (chi khoa trang -> vo trang, luat B72 la_vo_trang)", {"content": "x"}, []),
):
    don()
    # json=None cua httpx = than RONG (khong phai "null") -> gui chuoi JSON that
    TRA["/process-defect/search-v2"] = (lambda b: lambda req: httpx.Response(200, content=json.dumps(b).encode()))(than)
    kq, loi = chay(TPL)
    check("S template 200 %s -> %s" % (ten, mong), loi is None and kq == mong, (kq, loi and type(loi).__name__))
for ten, than in (
        ("{data: 'chuoi'}", {"data": "x"}),
        ("{data: 5}", {"data": 5}),
        ("{data: {la: 1}} (dict khong phai trang)", {"data": {"la": 1}}),
        ("{rows: {}} o goc", {"rows": {"a": 1}}),
        ("so o goc", 7),
        ("chuoi o goc", "ok"),
        ("dict la o goc", {"ketQua": [{"a": 1}]}),
):
    don()
    TRA["/process-defect/search-v2"] = (lambda b: lambda req: httpx.Response(200, json=b))(than)
    kq, loi = chay(TPL)
    check("S template 200 %s -> MesKhongDocDuoc (khong thanh 'khong co du lieu')" % ten,
          isinstance(loi, mes_gateway.MesKhongDocDuoc) and kq is None, (kq, type(loi).__name__))
# production_order_search cung luat
don()
TRA["/productionOrder/search"] = lambda req: httpx.Response(200, json={"data": "x"})
kq, loi = chay(PO_PLAN)
check("S production_order_search 200 {data: 'x'} -> MesKhongDocDuoc", isinstance(loi, mes_gateway.MesKhongDocDuoc),
      (kq, type(loi).__name__))
# lam giau PO cung luat (truoc: dang la -> bo qua im lang, bang loi khong co line)
for ten, than, lop in (
        ("{data: 'x'}", {"data": "x"}, mes_gateway.MesKhongDocDuoc),
        ("dict la o goc", {"ketQua": []}, mes_gateway.MesKhongDocDuoc),
        ("{rows: [..]} o goc (truoc: bo qua)", {"rows": [{"poCode": "PO1", "lineCode": "L9"}]}, None),
):
    don()
    TRA["/process-defect/search-v2"] = _DEF_ROWS
    TRA["/productionOrder/search"] = (lambda b: lambda req: httpx.Response(200, json=b))(than)
    kq, loi = chay(DEF_PLAN)
    if lop is None:
        check("S lam giau PO %s -> gan line" % ten, loi is None and isinstance(kq, list) and kq[0].get("lineCode") == "L9",
              (kq, loi and type(loi).__name__))
    else:
        check("S lam giau PO %s -> %s" % (ten, lop.__name__), isinstance(loi, lop) and kq is None,
              (kq, type(loi).__name__))
# AST: mes_api_adapter khong con `return []` ngoai _hang_tu_than (moi duong rong / sai dang di qua MOT luat)
import ast  # noqa: E402
_cay = ast.parse(open(os.path.join(HERE, "app", "adapters", "mes_api_adapter.py"), encoding="utf-8").read())
_rong = []
for _f in ast.walk(_cay):
    if isinstance(_f, (ast.FunctionDef, ast.AsyncFunctionDef)) and _f.name != "_hang_tu_than":
        for _n in ast.walk(_f):
            if isinstance(_n, ast.Return) and isinstance(_n.value, ast.List) and not _n.value.elts:
                _rong.append("%s:%d" % (_f.name, _n.lineno))
check("S AST: mes_api_adapter khong con `return []` ngoai _hang_tu_than", not _rong, _rong)

# ============================================================ F: tai file qua gateway
client = TestClient(appmod.app, raise_server_exceptions=False)
API_KEY = os.environ["API_KEYS"]
PDF = b"%PDF-1.4\n\x00\x01\x02\xffnhi phan"


def tai(f, ten_file="uploads/bb/a b.pdf", tok=USER):
    don()
    TRA["/file-storage/static/download"] = f
    hd = {"Authorization": "Bearer " + API_KEY}
    if tok:
        hd["X-Mes-Token"] = tok
    return client.get("/files/mes", params={"factory": "TMS", "path": ten_file}, headers=hd)


r = tai(lambda req: httpx.Response(200, content=PDF, headers={"content-type": "application/octet-stream"}))
check("F 200 PDF: bytes nguyen ven + content-type pdf", r.status_code == 200 and r.content == PDF
      and r.headers.get("content-type", "").startswith("application/pdf"), (r.status_code, r.content[:20]))
check("F 200: qua mes_gateway.request", any(u.endswith("/file-storage/static/download") for _, u in GW), GW)
check("F 200: header token nguoi hoi, URL khong token",
      CAP and CAP[0]["auth"] == "Bearer " + USER and not co_token(CAP[0]) and "filePath=uploads" in CAP[0]["url"],
      CAP and CAP[0]["url"])
r2 = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/bb/a b.pdf"},
                headers={"Authorization": "Bearer " + API_KEY, "X-Mes-Token": USER})
check("F tai lai cung file: goi MES lan nua (bytes khong cache)", len(CAP) == 2 and r2.content == PDF, len(CAP))
r = tai(lambda req: httpx.Response(200, content=b"\x89PNG\r\n", headers={"content-type": "image/png"}),
        "uploads/anh.png", tok=None)
# B111 (luat B1): /files/mes khong X-Mes-Token -> 401 "can dang nhap MES", 0 luot MES, KHONG ghep token dich vu
# (truoc: che do dich vu tai bang token env). Kiem luat moi thay cho ca cu.
check("F khong X-Mes-Token (truoc: che do dich vu PNG): 401 can dang nhap, 0 luot MES, khong token dich vu",
      r.status_code == 401 and not CAP and SVC not in r.text and "đăng nhập MES" in r.text,
      (r.status_code, len(CAP), r.text[:120]))
for ten, f, ma in (("401", lambda req: httpx.Response(401), 403), ("601", lambda req: httpx.Response(601), 403),
                   ("404", lambda req: httpx.Response(404), 404), ("200 rong", lambda req: httpx.Response(200), 404),
                   ("500", lambda req: httpx.Response(500, text="x"), 502),
                   ("ConnectError", _no(httpx.ConnectError("x")), 502), ("ReadError", _no(httpx.ReadError("x")), 502)):
    r = tai(f)
    check("F MES %s -> HTTP %d" % (ten, ma), r.status_code == ma and USER not in r.text and SVC not in r.text,
          (r.status_code, r.text[:120]))

# ============================================================ C: cau theo ma
for loc in ("vi", "en", "ko"):
    c = response_blocks.cau_theo_ma("mes_chua_co_api", loc)
    check("C mes_chua_co_api %s: co cau rieng, khac mes_http_error, khong so HTTP" % loc,
          c and c != response_blocks.cau_theo_ma("mes_http_error", loc) and "404" not in c
          and "mes_chua_co_api" not in c, c)
check("C vi / en / ko la ba cau khac nhau",
      len({response_blocks.cau_theo_ma("mes_chua_co_api", l) for l in ("vi", "en", "ko")}) == 3)


# ============================================================ E: dau-cuoi cau chat -> /analyze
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
    raise RuntimeError("bai55 e2e: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "bai55e2e"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

# Cau that roi vao nhanh khong endpoint (do 22/10, BAI 53 e2e): chi so ontology khong template nao `provides`.
# Ngon ngu tra loi theo CAU HOI (locale_detect): cau co chu Hangul -> ko.
CAU_KO = "total loss quantity by line TMS yesterday 알려 주세요"

# 1B gate F (E158): chi so ontology khong template nao `provides` -> nhanh mes_chua_co_api.
_HQ = fs.calendar("hôm qua", "ngay", "truoc")
_YD = fs.calendar("yesterday", "ngay", "truoc")
_PLANS = {
    "total loss quantity by line TMS yesterday": mp.plan("loi", "TMS", _YD, gb="line", nm="TMS", cs=["total_loss_qty"]),
    "tổng lượng mất TMS hôm qua": mp.plan("loi", "TMS", _HQ, nm="TMS", cs=["total_loss_qty"]),
    "hàng phế theo line TMS hôm qua": mp.plan("loi", "TMS", _HQ, gb="line", nm="TMS", cs=["scrap_qty"]),
    "takt time theo line TMS hôm qua": mp.plan("san_luong", "TMS", _HQ, gb="line", nm="TMS", cs=["takt_time"]),
    CAU_KO: mp.plan("loi", "TMS", _YD, gb="line", nm="TMS", cs=["total_loss_qty"]),
}
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
ts.ENABLED = True
for cau, loc in (("total loss quantity by line TMS yesterday", "en"), ("tổng lượng mất TMS hôm qua", "vi"),
                 ("hàng phế theo line TMS hôm qua", "vi"), ("takt time theo line TMS hôm qua", "vi"),
                 (CAU_KO, "ko")):
    for ten, ctx in (("token nguoi hoi", {"mesToken": USER}), ("che do dich vu", {})):
        don()
        TRA[""] = lambda req: httpx.Response(200, json={"data": [{"modelId": "M1", "totalActualQty": 7}]})
        ctx = dict(ctx, locale=loc, factoryCode="TMS")
        # B111-t1: token do noi goi dat trong ctx; 'che do dich vu' {} = co y khong token
        r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
        try:
            b = r.json()
        except Exception:  # noqa: BLE001
            b = {"_http": r.status_code}
        nhan = "E %s [%s] | %s" % (cau[:32], loc, ten)
        rep = [c for c in CAP if c["path"].rstrip("/").endswith("/report")]
        # B111 (luat B1): "che do dich vu" (context khong token) -> cau "can dang nhap MES" (mes_login_required) dung
        # ngon ngu, 0 luot MES; nhanh mes_chua_co_api chi con kiem duoc khi CO token (ca "token nguoi hoi").
        _ma = "mes_chua_co_api" if ctx.get("mesToken") else "mes_login_required"
        check(nhan + ": /analyze 200, error " + _ma, r.status_code == 200 and b.get("error") == _ma,
              (r.status_code, b.get("error"), [(c["method"], c["path"]) for c in CAP]))
        if _ma == "mes_chua_co_api":
            # MUSE-B105: the sentence is no longer the generic CAU_THEO_MA one but the
            # single-builder sentence (planner/unsupported_reason.py) following the mismatch
            # recorded by the layer that knows the reason; the 5 questions here all mismatch
            # on the metric (no template provides the metric), so the sentence must name that
            # mismatch kind and never leak a technical key. Other guarantees (error,
            # 0 /report, token, no 404) stay unchanged.
            _marker_b105 = {"vi": "chỉ tiêu bạn hỏi", "en": "requested figure", "ko": "요청하신 지표"}[loc]
            check(nhan + ": chat_text = B105 sentence (metric mismatch, not the old generic sentence)",
                  bool(b.get("chat_text")) and _marker_b105 in b.get("chat_text")
                  and b.get("chat_text") != response_blocks.cau_theo_ma(_ma, loc)
                  and not any(k in b.get("chat_text") for k in ("takt_time", "scrap_qty", "warehouse_query")),
                  b.get("chat_text"))
        else:
            check(nhan + ": chat_text = cau CAU_THEO_MA dung ngon ngu",
                  b.get("chat_text") == response_blocks.cau_theo_ma(_ma, loc), b.get("chat_text"))
        if not ctx.get("mesToken"):
            check(nhan + ": khong token -> 0 luot MES", not CAP and not GW, (len(CAP), GW))
        check(nhan + ": 0 luot /report toi MES", not rep, [(c["method"], c["path"]) for c in rep])
        check(nhan + ": moi luot MES da gui (neu co) qua gateway, khong token trong body/URL",
              len(CAP) <= len(GW) and not any(co_token(c) for c in CAP), (len(CAP), len(GW)))
        check(nhan + ": response khong '404', khong echo token",
              "404" not in str(b.get("chat_text")) and USER not in json.dumps(b, ensure_ascii=False)
              and SVC not in json.dumps(b, ensure_ascii=False))

# ============================================================ X: mes_source.py da xoa
check("X app/data/mes_source.py da xoa", not os.path.exists(os.path.join(HERE, "app", "data", "mes_source.py")))
_imp = []
for d, _, fs in os.walk(os.path.join(HERE, "app")):
    for f in fs:
        if f.endswith(".py"):
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                if "mes_source" in fh.read():
                    _imp.append(f)
check("X khong file nao trong app/ nhac mes_source", not _imp, _imp)

mes_gateway.request = _goc_req
# BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
for _t, _ok, _info in hai_ca_v5('api'):
    check(_t, _ok)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
