# -*- coding: utf-8 -*-
"""BAI 53 — token MES khong bao gio di trong BODY / URL gui MES; token dich vu doc tu env o MOT cho.

Loi (tester B62y 8afa3d8, BAN-GIAO-2210 muc E/F):
  1. ApiDataAdapter._execute_api, plan khong co endpoint / action (duong POST /report cu): `payload = dict(plan)` ->
     plan["auth"]["mes_token"] (token nguoi hoi) di nguyen trong body gui MES; duong nay con goi httpx thang, khong
     qua mes_gateway.
  2. ApiDataAdapter.bearer doc thang env (EXTERNAL_API_TOKEN / MES_API_TOKEN), khong qua mes_token.dich_vu_token
     nhu oee / wh / supply -> token dich vu hong khong bi ghi loi cau hinh, luat khac ba cua kia.

Bat bien (sau BAI 53):
  - Moi luot HTTP toi MES di qua mes_gateway.request; body / tham so URL qua mes_token.scrub_secrets (cung bo loc
    response B54s) -> token chi o header Authorization.
  - Moi lan doc env token dich vu trong app/adapters nam trong doi so cua mes_token.dich_vu_token (AST).

A0. (BAI 55) plan khong endpoint: MES khong co /report -> MesChuaCoApi, 0 luot HTTP, plan goc khong bi sua.
A. template POST: token nguoi hoi (auth.mes_token / auth.token / "Bearer x" / khoa la trong plan / gia tri duoi khoa
   la) khong vao body / URL, van o header; body giu phan khong bi mat; che do dich vu; log khong chua token.
B. mes_gateway.request: body + params long nhau bi loc, gia tri thuong giu, dict goc khong bi sua; duong endpoint
   POST / GET cua template.
C. Token dich vu: env hong -> "" + log [CAU HINH] (khong ghi gia tri); "Bearer  x" / MES_API_TOKEN dung duoc;
   bon adapter cung qua dich_vu_token; AST.
D. Dot bien (ban sao Backend trong mkdtemp); D0 = cac file cua e470fff (TAI HIEN loi: phai DO). D0 + 3 dot bien
   duong body con chay test_bai53_e2e.py (cau chat -> /analyze -> POST /report, luat kiem S2 13:50): phai DO.
Token trong test la chuoi GIA. Khong goi MES / Groq / DB that. Chay tu Backend: python tests/test_bai53.py.
BAI53_CON=1 -> chi A-C (dung cho dot bien).
"""
import contextlib
import ast
import asyncio
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
LA_CON = os.environ.get("BAI53_CON") == "1"

USER = "NGUOIHOI-gia-bai53-0123456789"
USER2 = "NGUOIHOI2-gia-bai53-5555555555"
SVC = "DICHVU-gia-bai53-9876543210"
FEAT = "FEAT-gia-bai53"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_BASE_URLS", "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "OEE_API_TOKEN",
        "EXTERNAL_API_PREFIX"]:
    os.environ.pop(_k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": SVC,
                   "EXTERNAL_API_FEATURE_CODE": FEAT, "EXTERNAL_API_RETRIES": "1", "REDIS_URL": "redis://khong.invalid:1"})

import httpx  # noqa: E402

CAP = []


async def _handler(req: httpx.Request) -> httpx.Response:
    CAP.append({"method": req.method, "url": str(req.url), "path": req.url.path,
                "auth": req.headers.get("authorization"), "body": req.content.decode("utf-8", "replace")})
    return httpx.Response(200, json={"data": [{"lineCode": "L1", "qty": 5}]})


_AsyncClientGoc = httpx.AsyncClient


def _client_gia(*a, **kw):
    kw.pop("transport", None)
    return _AsyncClientGoc(*a, transport=httpx.MockTransport(_handler), **kw)


httpx.AsyncClient = _client_gia

from app.adapters import mes_gateway, mes_token  # noqa: E402
from app.adapters import mes_api_adapter  # noqa: E402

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


# log: bat moi dong (DEBUG) de kiem khong co token
_LOG = io.StringIO()
_h = logging.StreamHandler(_LOG)
_h.setLevel(logging.DEBUG)
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.DEBUG)
for _n in ("httpx", "httpcore", "asyncio"):
    logging.getLogger(_n).setLevel(logging.WARNING)


# BAI 54 v3 — ly do khai o file nay: chay() chay thang AD._execute_api / mes_gateway.request ngoai /analyze; plan khong token = che do dich vu
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f(ly_do) if f else contextlib.nullcontext()


def _khai_theo_loi_goi(coro):
    """BAI 54 v4: plan["auth"] / tham so token KHONG con la nguon token nguoi hoi (chi khai bao). Ca goi thang adapter
    voi plan mang token (hoac tham so token=) = nguoi hoi CO token -> KHAI nguoi hoi nhu cua vao that, tu auth cua plan
    / tham so ma ca truyen vao coroutine (doc doi so da gan: cr_frame.f_locals truoc lan chay dau). Khong token ->
    khai dich vu nhu v3. Cay truoc v4 (plan con la nguon) -> giu khai dich vu."""
    ly_do = os.path.basename(__file__) + ": goi thang adapter"
    try:
        from app.adapters import auth_plan as _ap, mes_token as _mt
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _dich_vu(ly_do)
    loc = getattr(getattr(coro, "cr_frame", None), "f_locals", None) or {}
    pl = loc.get("plan", loc.get("execution_plan"))
    a = pl.get("auth") if isinstance(pl, dict) else None
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    if not ctx and loc.get("token") is not None:
        ctx["mes_token"] = loc.get("token")
    if all(_mt.rong(v) for v in ctx.values()):
        return _dich_vu(ly_do)
    return _ap.nguoi_hoi(ctx)


def _chay_dich_vu(coro):
    """asyncio.run trong khai bao cua ca (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _khai_theo_loi_goi(coro):
        return asyncio.run(coro)


def chay(coro):
    # BAI 54 v4: plan["auth"] khong con la nguon token -> khai nguoi hoi tu auth cua plan ca truyen vao (khong token =
    # dich vu nhu v3), xem _khai_theo_loi_goi.
    with _khai_theo_loi_goi(coro):
        return asyncio.new_event_loop().run_until_complete(coro)


def khoa_bi_mat(obj, out=None, duong=""):
    """Moi duong khoa ten bi mat (theo _norm_key cua mes_token) hoac 'auth' la dict, o moi do sau."""
    out = [] if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            nk = str(k).replace("-", "").replace("_", "").replace(" ", "").lower()
            if nk in ("auth", "token", "mestoken", "bearer", "authorization", "accesstoken", "xmestoken",
                      "externalapitoken", "externalapibearer"):
                out.append(duong + "/" + str(k))
            khoa_bi_mat(v, out, duong + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            khoa_bi_mat(v, out, "%s[%d]" % (duong, i))
    return out


def plan_report(**them):
    p = {"entity": "production", "template_id": "bai53", "viz": "table",
         "filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-02"}}
    p.update(them)
    return p


def plan_tpl(**them):
    """BAI 55: plan template POST (duong body gui MES con lai sau khi bo /report); query_params anh xa ca khoa la
    mang token -> chi bo loc gateway giu token khoi body / URL."""
    p = {"entity": "production", "template_id": "bai53", "viz": "table", "endpoint": "/bao-cao/bai53",
         "method": "POST", "query_params": {"factoryCode": "factoryPk", "lineCode": "lineCode", "token": "token",
                                            "mesToken": "mesToken", "maTra": "maTra", "ghiChu": "ghiChu"},
         "filters": {"factoryCode": "FAC01", "lineCode": "L1", "from": "2026-10-01", "to": "2026-10-02"}}
    p.update(them)
    return p


# ================================================================ A0. plan khong endpoint (duong POST /report cu)
# BAI 55: MES khong co /report -> khong goi MES, nem MesChuaCoApi; 0 luot HTTP nen khong body nao mang token.
AD = mes_api_adapter.ApiDataAdapter()
ChuaCoApi = getattr(__import__("app.adapters.errors", fromlist=["x"]), "MesChuaCoApi", None) or type("_Khong", (Exception,), {})
for ten, plan in [("auth.mes_token", plan_report(auth={"mes_token": USER})),
                  ("khoa la trong plan", plan_report(auth={"mes_token": USER}, mesToken=USER2)),
                  ("che do dich vu", plan_report())]:
    CAP.clear()
    goc = json.dumps(plan, sort_keys=True)
    try:
        chay(AD._execute_api(plan))
        loi = None
    except Exception as e:  # noqa: BLE001
        loi = e
    check("A0 %s: khong endpoint -> MesChuaCoApi, 0 luot HTTP" % ten, isinstance(loi, ChuaCoApi) and not CAP,
          (type(loi).__name__, CAP))
    check("A0 %s: thong diep loi khong chua token" % ten,
          not any(t in str(loi) for t in (USER, USER2, SVC)), str(loi)[:120])
    check("A0 %s: plan goc khong bi sua" % ten, json.dumps(plan, sort_keys=True) == goc)

# ================================================================ A. template POST: body / URL gui MES
CA_A = [
    ("auth.mes_token", plan_tpl(auth={"mes_token": USER}), USER),
    ("auth.token", plan_tpl(auth={"token": USER}), USER),
    ("auth.mes_token 'Bearer x'", plan_tpl(auth={"mes_token": "Bearer " + USER}), USER),
    ("auth + khoa la mesToken / authorization / token trong plan va filters",
     plan_tpl(auth={"mes_token": USER}, mesToken=USER2, authorization="Bearer " + USER2,
              filters={"factoryCode": "FAC01", "lineCode": "L1", "from": "2026-10-01", "to": "2026-10-02",
                       "token": USER2, "mesToken": USER2, "ghiChu": "Bearer " + USER2}), USER),
    # BAI 55: token nguoi hoi duoi khoa la KHONG ten bi mat, khong dang Bearer -> chi che theo gia tri moi bat
    ("token nguoi hoi duoi khoa la (maTra)",
     plan_tpl(auth={"mes_token": USER}, filters={"factoryCode": "FAC01", "lineCode": "L1", "from": "2026-10-01",
                                                 "to": "2026-10-02", "maTra": USER}), USER),
    ("token dich vu duoi khoa la (maTra)",
     plan_tpl(filters={"factoryCode": "FAC01", "lineCode": "L1", "from": "2026-10-01", "to": "2026-10-02",
                       "maTra": SVC}), SVC),
    ("che do dich vu (khong auth)", plan_tpl(), SVC),
]
for ten, plan, mong in CA_A:
    CAP.clear()
    mes_gateway._mem_cache.clear()
    goc = json.dumps(plan, sort_keys=True)
    try:
        rows = chay(AD._execute_api(plan))
        loi = None
    except Exception as e:  # noqa: BLE001
        rows, loi = None, type(e).__name__
    r = CAP[0] if len(CAP) == 1 else {}
    try:
        than = json.loads(r.get("body") or "null")
    except ValueError:
        than = None
    check("A %s: 1 luot POST template, tra dung dong" % ten,
          loi is None and len(CAP) == 1 and r.get("method") == "POST" and r.get("path", "").endswith("/bao-cao/bai53")
          and rows == [{"lineCode": "L1", "qty": 5}], (loi, CAP, rows))
    check("A %s: token (nguoi hoi + dich vu) KHONG co trong body / URL" % ten,
          bool(r) and not any(t in (r.get("body", "") + r.get("url", "")) for t in (USER, USER2, SVC)),
          r)
    check("A %s: body khong con khoa bi mat / auth o moi do sau" % ten,
          isinstance(than, dict) and not khoa_bi_mat(than), khoa_bi_mat(than))
    check("A %s: token van o header Authorization" % ten, r.get("auth") == "Bearer " + mong, r.get("auth"))
    check("A %s: body giu phan khong bi mat (factoryPk, lineCode, from, featureCode)" % ten,
          isinstance(than, dict) and than.get("featureCode") == FEAT and than.get("factoryPk") == "FAC01"
          and than.get("lineCode") == "L1" and than.get("from") == "2026-10-01", than)
    check("A %s: plan goc khong bi sua" % ten, json.dumps(plan, sort_keys=True) == goc)

# ================================================================ B. mes_gateway.request: mot cua loc body / tham so
CAP.clear()
than_vao = {"x": 1, "ten": "Line A", "auth": {"mes_token": USER}, "lop": [{"token": USER, "giu": "L1"}],
            "ghi_chu": "Bearer " + USER}
tham_vao = {"lineCode": "L1", "token": USER, "page": 0}
goc_b = json.dumps([than_vao, tham_vao], sort_keys=True)
try:
    chay(mes_gateway.request("POST", "http://mes-gia.invalid/x/y", params=tham_vao, json_body=than_vao,
                             headers={"Authorization": "Bearer " + USER}, retries=1))
    loi_b = None
except Exception as e:  # noqa: BLE001
    loi_b = type(e).__name__
rb = CAP[0] if len(CAP) == 1 else {}
try:
    tb = json.loads(rb.get("body") or "null")
except ValueError:
    tb = None
check("B gateway POST: 1 luot, khong loi", loi_b is None and len(CAP) == 1, (loi_b, CAP))
check("B gateway POST: token khong co trong body / URL (khoa long nhau, chuoi 'Bearer x')",
      bool(rb) and USER not in rb.get("body", "") + rb.get("url", ""), rb)
check("B gateway POST: gia tri thuong giu nguyen",
      isinstance(tb, dict) and tb.get("x") == 1 and tb.get("ten") == "Line A" and tb.get("lop") == [{"giu": "L1"}]
      and "lineCode=L1" in rb.get("url", "") and "page=0" in rb.get("url", ""), (tb, rb.get("url")))
check("B gateway POST: body khong con khoa bi mat / auth o moi do sau (khong chi che gia tri)",
      isinstance(tb, dict) and not khoa_bi_mat(tb), khoa_bi_mat(tb))
check("B gateway POST: header Authorization giu nguyen", rb.get("auth") == "Bearer " + USER, rb.get("auth"))
check("B gateway: dict goc cua ben goi khong bi sua", json.dumps([than_vao, tham_vao], sort_keys=True) == goc_b)

CAP.clear()
try:
    chay(mes_gateway.request("GET", "http://mes-gia.invalid/g", params={"lineCode": "L2", "mesToken": USER},
                             headers={"Authorization": "Bearer " + USER}, retries=1, cacheable=False))
except Exception:  # noqa: BLE001
    pass
check("B gateway GET: token khong co trong URL, tham so thuong giu",
      len(CAP) == 1 and USER not in CAP[0]["url"] and "lineCode=L2" in CAP[0]["url"], CAP)

# duong template endpoint (POST / GET) cua adapter: filters mang token la -> khong vao body / URL
for mth in ("POST", "GET"):
    CAP.clear()
    p = {"entity": "production", "endpoint": "/production/search", "method": mth,
         "query_params": {"factoryCode": "factoryPk", "token": "token", "mesToken": "mesToken"},
         "filters": {"factoryCode": "FAC01", "token": USER2, "mesToken": USER2}, "auth": {"mes_token": USER}}
    try:
        chay(AD._execute_api(p))
    except Exception:  # noqa: BLE001
        pass
    r = CAP[0] if CAP else {}
    check("B adapter endpoint %s: token khong co trong body / URL, tham so thuong giu, token o header" % mth,
          bool(r) and not any(t in r.get("body", "") + r.get("url", "") for t in (USER, USER2, SVC))
          and "FAC01" in r.get("body", "") + r.get("url", "") and r.get("auth") == "Bearer " + USER, r)

check("A+B: log (DEBUG) khong chua token nao", not any(t in _LOG.getvalue() for t in (USER, USER2, SVC)),
      [ln for ln in _LOG.getvalue().splitlines() if any(t in ln for t in (USER, USER2, SVC))][:3])

# ================================================================ C. token dich vu: qua mes_token.dich_vu_token


def ad_moi(env):
    """ApiDataAdapter moi voi env token cho truoc (khoi phuc env sau)."""
    cu = {k: os.environ.get(k) for k in ("EXTERNAL_API_TOKEN", "MES_API_TOKEN", "OEE_API_TOKEN")}
    try:
        for k in cu:
            os.environ.pop(k, None)
        os.environ.update(env)
        mes_token._DV_DA_LOG.clear()
        return mes_api_adapter.ApiDataAdapter()
    finally:
        for k, v in cu.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


HONG = "DICHVU\u3000gia\u00e9bai53xxxxxx"  # ky tu ngoai ASCII in duoc o GIUA -> clean() = None
_LOG.seek(0)
_LOG.truncate()
a_hong = ad_moi({"EXTERNAL_API_TOKEN": HONG})
log_hong = _LOG.getvalue()
check("C env token hong -> ApiDataAdapter.bearer = '' (khong giu gia tri hong)", a_hong.bearer == "", repr(a_hong.bearer)[:40])
check("C env token hong -> log [CAU HINH] ten adapter, KHONG ghi gia tri",
      "[CAU HINH]" in log_hong and HONG not in log_hong and "DICHVU" not in log_hong, log_hong[-300:])
CAP.clear()
try:
    chay(a_hong._execute_api(plan_tpl()))
    loi_c = None
except Exception as e:  # noqa: BLE001
    loi_c = str(e)
check("C env token hong + khong token nguoi hoi -> mes_missing_access_token, 0 luot MES",
      loi_c is not None and "mes_missing_access_token" in loi_c and not CAP, (loi_c, CAP))
CAP.clear()
try:
    chay(a_hong._execute_api(plan_tpl(auth={"mes_token": USER})))
except Exception:  # noqa: BLE001
    pass
check("C env token hong + token nguoi hoi -> goi bang token nguoi hoi",
      len(CAP) == 1 and CAP[0]["auth"] == "Bearer " + USER, CAP)

a_b = ad_moi({"EXTERNAL_API_TOKEN": "  Bearer  " + SVC + "  "})
CAP.clear()
try:
    chay(a_b._execute_api(plan_tpl()))
except Exception:  # noqa: BLE001
    pass
check("C env 'Bearer  x' co khoang trang -> header 'Bearer x'", len(CAP) == 1 and CAP[0]["auth"] == "Bearer " + SVC, CAP)
a_m = ad_moi({"MES_API_TOKEN": SVC})
CAP.clear()
try:
    chay(a_m._execute_api(plan_tpl()))
except Exception:  # noqa: BLE001
    pass
check("C chi MES_API_TOKEN -> van dung (thu tu env cu cua ApiDataAdapter)",
      len(CAP) == 1 and CAP[0]["auth"] == "Bearer " + SVC, CAP)
a_t = ad_moi({"EXTERNAL_API_TOKEN": SVC, "MES_API_TOKEN": USER2})
check("C EXTERNAL_API_TOKEN thang MES_API_TOKEN", mes_token.clean(a_t.bearer) == SVC)
a_r = ad_moi({})
check("C khong env token -> bearer rong", not a_r.bearer, repr(a_r.bearer))

def quet_env_token():
    """Moi lan doc env (os.getenv / os.environ.get / os.environ[...]) ten chua TOKEN trong app/adapters ma KHONG nam
    trong doi so cua mes_token.dich_vu_token(...)."""
    out = []
    goc = os.path.join(BACKEND, "app", "adapters")
    for fn in sorted(os.listdir(goc)):
        if not fn.endswith(".py") or fn == "mes_token.py":
            continue
        cay = ast.parse(open(os.path.join(goc, fn), encoding="utf-8").read())
        trong_dv = {id(m) for c in ast.walk(cay) if isinstance(c, ast.Call)
                    and ast.unparse(c.func) in ("mes_token.dich_vu_token", "dich_vu_token")
                    for a in c.args for m in ast.walk(a)}
        for n in ast.walk(cay):
            if id(n) in trong_dv:
                continue
            ten = None
            if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant):
                f = n.func
                ds = ast.unparse(f) if hasattr(ast, "unparse") else ""
                if ds in ("os.getenv", "os.environ.get", "getenv", "environ.get"):
                    ten = n.args[0].value
            elif isinstance(n, ast.Subscript) and (ast.unparse(n.value) if hasattr(ast, "unparse") else "") == "os.environ":
                s = n.slice
                ten = s.value if isinstance(s, ast.Constant) else None
            if isinstance(ten, str) and "TOKEN" in ten.upper():
                out.append("%s:%d %s" % (fn, n.lineno, ten))
    return out


VP = quet_env_token()
check("C AST: app/adapters khong doc env token ngoai doi so mes_token.dich_vu_token", not VP, VP)
for ten_m in ("oee", "wh", "supply"):
    src = open(os.path.join(BACKEND, "app", "adapters", ten_m + "_service.py"), encoding="utf-8").read()
    check("C %s_service: token dich vu qua dich_vu_token" % ten_m, 'mes_token.dich_vu_token("%s", ' % ten_m in src)
src_a = open(os.path.join(BACKEND, "app", "adapters", "mes_api_adapter.py"), encoding="utf-8").read()
check("C mes_api_adapter: self.bearer qua dich_vu_token", 'self.bearer = mes_token.dich_vu_token("api", ' in src_a)
check("C mes_api_adapter: khong con goi httpx.AsyncClient().post thang (moi POST qua mes_gateway)",
      "client.post(" not in src_a, [ln.strip() for ln in src_a.splitlines() if "client.post(" in ln])

# ================================================================ D. dot bien
if not LA_CON:
    GOC = "e470fffd"
    MA, GW, MT = "app/adapters/mes_api_adapter.py", "app/adapters/mes_gateway.py", "app/adapters/mes_token.py"
    OE = "app/adapters/oee_service.py"

    def cu_cua(p):
        return subprocess.run(["git", "-C", BACKEND, "show", "%s:Backend/%s" % (GOC, p)], capture_output=True,
                              text=True, check=True).stdout

    DOT_BIEN = {
        "D0 TAI HIEN: adapters cua e470fff (truoc BAI 53)": [(f, None, cu_cua(f)) for f in (MA, GW)],
        "gateway khong loc body": [(GW, "        json_body = mes_token.scrub_secrets(json_body, bi_mat)\n",
                                    "        pass\n")],
        "gateway khong loc tham so": [(GW, "        params = mes_token.scrub_secrets(params, bi_mat)\n", "        pass\n")],
        "gateway khong che theo gia tri (BAI 55)": [(GW, "    bi_mat = mes_token.bi_mat_luot(headers)\n",
                                                     "    bi_mat = []\n")],
        "loc bo luat auth la dict": [(MT, 'if nk in _SECRET_KEYS or (nk == "auth" and isinstance(v, dict)):',
                                      "if nk in _SECRET_KEYS:")],
        # nhanh khong endpoint tro lai POST /report bang httpx thang voi dict(plan) (hanh vi truoc BAI 53/55)
        "khong endpoint POST /report httpx thang voi dict(plan)": [
            (MA, "            raise _chua_co_api(execution_plan)\n        # BAI 55: MOT luat",
             "            async with httpx.AsyncClient(timeout=self.timeout) as _c:\n"
             "                r = await _c.post(self.base_url, json=dict(execution_plan), headers=headers)\n"
             "            data = r.json()\n        # BAI 55: MOT luat")],
        "ApiDataAdapter.bearer doc env thang": [(MA, 'self.bearer = mes_token.dich_vu_token("api", os.getenv('
                                                     '"EXTERNAL_API_TOKEN") or os.getenv("MES_API_TOKEN") or "")',
                                                 'self.bearer = os.getenv("EXTERNAL_API_TOKEN") or '
                                                 'os.getenv("MES_API_TOKEN")')],
        "ApiDataAdapter bo MES_API_TOKEN": [(MA, ' or os.getenv("MES_API_TOKEN") or "")', ' or "")')],
        "oee doc env thang": [(OE, 'mes_token.dich_vu_token("oee", os.getenv("OEE_API_TOKEN") or '
                                   'os.getenv("EXTERNAL_API_TOKEN") or "")',
                               'os.getenv("OEE_API_TOKEN") or os.getenv("EXTERNAL_API_TOKEN") or ""')],
    }
    # dot bien cham duong body gui MES -> chay ca test dau-cuoi (test_bai53_e2e.py)
    # (BAI 55: dau-cuoi khong con luot HTTP nao o nhanh khong endpoint -> chi dot bien mo lai luot do moi lam do)
    DO_E2E = {k for k in DOT_BIEN if k.startswith("D0") or k == "khong endpoint POST /report httpx thang voi dict(plan)"}
    for ten, sua in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_bai53_db_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "docs"))
            ok_moc = True
            for f, a, b in sua:
                p = os.path.join(dst, f)
                src = open(p, encoding="utf-8").read()
                if a is not None and src.count(a) != 1:
                    check("D %s: moc dung 1 lan (%s)" % (ten, f), False, src.count(a))
                    ok_moc = False
                    break
                open(p, "w", encoding="utf-8").write(b if a is None else src.replace(a, b))
            if not ok_moc:
                continue
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai53.py")], cwd=dst,
                               env=dict(os.environ, BAI53_CON="1"), capture_output=True, text=True, timeout=600)
            check("D dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
            if ten in DO_E2E:
                # luat kiem S2 13:50: cau chat -> /analyze -> nhanh POST /report cung phai DO
                e = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai53_e2e.py")], cwd=dst,
                                   capture_output=True, text=True, timeout=900)
                check("D dot bien %s -> dau-cuoi /analyze do" % ten, e.returncode != 0 and "SAI " in e.stdout,
                      (e.returncode, e.stdout[-300:], e.stderr[-300:]))
                print("   dau-cuoi:", e.stdout.strip().splitlines()[-1] if e.stdout.strip() else e.stderr[-200:])
            if ten.startswith("D0"):
                print("   D0 tai hien:", r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:])
                for ln in r.stdout.splitlines():
                    if ln.startswith("SAI "):
                        print("     ", ln[:160])
        finally:
            shutil.rmtree(d, ignore_errors=True)

logging.getLogger().removeHandler(_h)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
