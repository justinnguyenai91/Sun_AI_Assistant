# -*- coding: utf-8 -*-
"""BAI 54 vong 4 (coder): MOT nguon "ai dang hoi" (khai bao) + MOT ham dung header Authorization MES.

  A  token_nguoi_hoi chi doc khai bao: plan mang token (sach / hong / khac) KHONG doi ket qua (>= 3 ca moi trang thai).
  B  auth_plan.authorization: 5 trang thai khai bao + token tham so trung / khac khai bao.
  C  Moi service OEE / kho (wh) / cung ung (supply): cua phu (_fetch_all, lich_hom_nay, _fetch, _token_ok) x trang thai
     -> chua khai = ChuaKhai 0 luot MES; khai USER goi token=None = USER; khai hong = TokenHong 0 luot; dich_vu = SVC;
     token tham so khac khai bao = TronNguoiHoi 0 luot. >= 3 ca cung loai moi service.
  D  Luong phu khong nuot loi khai bao: lich_hom_nay / _token_ok / _attach_real_oee / nha_may_co_quyen.
  E  Ratchet AST tren app/: header Authorization MES chi dung qua auth_plan.authorization; khong ContextVar token rieng
     (_REQ_TOKEN); plan builder khong chep "auth"; mes_token.bearer chi goi trong auth_plan (+ ngoai le co ten).
  F  e2e cau chat -> /analyze vi / en / ko: token USER -> moi luot USER va plan toi adapter khong mang "auth";
     khong token -> SVC; token hong -> no_permission 0 luot.
  G  Dot bien (ban chep app/ trong mkdtemp): service tu dung header / plan thang khai bao / nuot ChuaKhai o ghep OEE /
     _token_ok dung header trong try -> phai co ca SAI moi.
Token GIA, MES gia (httpx.MockTransport, host .invalid), khong Groq / DB.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v4.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V4_CAY") or BACKEND
CON = bool(os.environ.get("BAI54V4_CAY"))

USER = "NGUOIHOI-gia-b54v4-q1w2e3r4t5"
USER2 = "NGUOIHAI-gia-b54v4-y6u7i8o9p0"
SVC = "DICHVU-gia-b54v4-a9s8d7f6g5"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b54v4", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b54v4:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
    "PROD_TABLE_REAL_OEE": "true",
})
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

fails = 0
total = 0
SAI_TEN = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        SAI_TEN.append(name)
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


CAP = []


async def _handler(req):
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    # mot dong ton de _token_ok tin duoc (B10b3: 200 + co dong)
    return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                              "totalElements": 1}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from app.adapters import auth_plan, mes_gateway, mes_token, oee_service, supply_service, wh_service  # noqa: E402

CK = auth_plan.ChuaKhaiNguoiHoi
TRON = getattr(auth_plan, "TronNguoiHoi", ValueError)
B_USER, B_USER2, B_SVC = "Bearer " + USER, "Bearer " + USER2, "Bearer " + SVC


def reset():
    CAP.clear()
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    supply_service._token_cache.clear()
    if oee_service._service is not None:
        oee_service._service._cache.clear()


def chay(coro_fn, khai):
    """khai: ("chua",) | ("yeu_cau", ctx) | ("dich_vu",). Tra (ket qua, loi)."""
    async def _g():
        if khai[0] == "chua":
            return await coro_fn()
        if khai[0] == "dich_vu":
            with auth_plan.dich_vu("kiem_thu: test_bai54_v4: cua phu goi thang"):
                return await coro_fn()
        with auth_plan.nguoi_hoi(khai[1]):
            return await coro_fn()
    try:
        return asyncio.run(_g()), None
    except Exception as e:  # noqa: BLE001
        return None, e


def auths():
    return [c["auth"] for c in CAP]


# ================================================================ A. mot nguon: plan khong doi ket qua
PLANS = [None, {}, {"auth": {"mes_token": USER}}, {"auth": {"mes_token": "ab cd"}}, {"auth": {"token": USER2}},
         {"auth": "chuoi"}]


def kq_token(khai, plan):
    async def _f():
        return auth_plan.token_nguoi_hoi()
    r, e = chay(_f, khai)
    return ("LOI:" + type(e).__name__) if e else r


for ten, khai, mong in (("khai USER2", ("yeu_cau", {"mesToken": USER2}), USER2),
                        # B111: luot hoi khong token -> CanDangNhapMes (truoc B111: None = token dich vu)
                        ("khai khong token", ("yeu_cau", {}), "LOI:CanDangNhapMes"),
                        ("khai hong", ("yeu_cau", {"mesToken": "ab​cd"}), "LOI:TokenHong"),
                        ("dich_vu", ("dich_vu",), None),
                        ("chua khai", ("chua",), "LOI:ChuaKhaiNguoiHoi")):
    for p in PLANS:
        kq = kq_token(khai, p)
        check("A %s | plan=%s -> %s (plan khong la nguon)" % (ten, json.dumps(p, ensure_ascii=True)[:40], mong),
              kq == mong, kq)

# ================================================================ B. authorization
for ten, khai, tok, mong in (
        ("chua khai", ("chua",), None, "LOI:ChuaKhaiNguoiHoi"),
        ("khai hong", ("yeu_cau", {"mesToken": "﻿"}), None, "LOI:TokenHong"),
        ("khai USER", ("yeu_cau", {"mesToken": USER}), None, B_USER),
        ("khai USER, tham so trung", ("yeu_cau", {"mesToken": USER}), USER, B_USER),
        ("khai USER, tham so 'Bearer USER' (lam sach trung)", ("yeu_cau", {"mesToken": USER}), "Bearer " + USER, B_USER),
        ("khai USER, tham so USER2", ("yeu_cau", {"mesToken": USER}), USER2, "LOI:TronNguoiHoi"),
        # B111: khong token -> CanDangNhapMes truoc so khop tham so (khong dung USER, khong dich vu)
        ("khai khong token, tham so USER", ("yeu_cau", {}), USER, "LOI:CanDangNhapMes"),
        ("dich_vu, tham so USER", ("dich_vu",), USER, "LOI:TronNguoiHoi"),
        ("khai khong token", ("yeu_cau", {}), None, "LOI:CanDangNhapMes"),  # B111 (truoc: B_SVC)
        ("dich_vu", ("dich_vu",), None, B_SVC),
        ("khai USER, tham so rong", ("yeu_cau", {"mesToken": USER}), "  ", B_USER)):
    async def _f(tok=tok):
        return auth_plan.authorization(SVC, tok)
    r, e = chay(_f, khai)
    kq = ("LOI:" + type(e).__name__) if e else r
    check("B authorization %s -> %s" % (ten, mong if not mong.startswith("Bearer") else mong[:14]), kq == mong,
          kq if not str(kq).startswith("Bearer") else kq[:14])
check("B TronNguoiHoi ke thua ValueError (chu ky cu)", issubclass(TRON, ValueError))

# ================================================================ C. moi service, cua phu x trang thai
NGAY = date(2026, 10, 6)
TU, DEN = "2026-10-01", "2026-10-05"


def cua_oee():
    o = oee_service.get_oee_service()
    return [
        ("OEE _fetch_all work-calendar", lambda tok=None: o._fetch_all("TMS", "/work-calendar/search",
                                                                       {"from": TU, "to": DEN}, tok)),
        ("OEE _fetch_all loss-time", lambda tok=None: o._fetch_all("TMS", "/loss-time/search", {"from": TU, "to": DEN}, tok)),
        ("OEE lich_hom_nay", lambda tok=None: o.lich_hom_nay("TMS", NGAY, token=tok, bao_loi=True)),
    ]


def cua_wh():
    w = wh_service.get_wh_service()
    return [
        ("WH _fetch stock-closing", lambda tok=None: w._fetch("TMS", "/stock-closing-report/search", {"month": "2026-10"}, tok)),
        ("WH _fetch goods-receipt", lambda tok=None: w._fetch("DJVN", "/goods-receipt/search", {"from": TU, "to": DEN}, tok)),
        ("WH _fetch goods-issue", lambda tok=None: w._fetch("TMS", "/goods-issue/search", {"from": TU, "to": DEN}, tok)),
    ]


def cua_supply():
    s = supply_service.get_supply_service()
    return [
        ("SUPPLY _fetch stock-closing", lambda tok=None: s._fetch("TMS", "/stock-closing-report/search", {"month": "2026-10"}, tok)),
        ("SUPPLY _fetch purchase", lambda tok=None: s._fetch("DJVN", "/purchase-order/search", {"from": TU, "to": DEN}, tok)),
        ("SUPPLY _token_ok", "token_ok"),
    ]


def goi(ten, fn, khai, tok):
    reset()
    if fn == "token_ok":
        s = supply_service.get_supply_service()
        t = tok
        if t is None:  # _token_ok can token: dung token da khai (cach goi that cua tra_kho / hoi_sau / truy_vet)
            t = (khai[1].get("mesToken") if khai[0] == "yeu_cau" else None) or USER
        return chay(lambda: s._token_ok("TMS", t, "2026-10"), khai)
    return chay(lambda: fn(tok), khai)


for nhom, cuas in (("OEE", cua_oee()), ("WH", cua_wh()), ("SUPPLY", cua_supply())):
    for ten, fn in cuas:
        _, e = goi(ten, fn, ("chua",), None)
        check("C %s | chua khai -> ChuaKhai, 0 luot MES" % ten, isinstance(e, CK) and not CAP, (repr(e), auths()))
        if fn != "token_ok":
            _, e = goi(ten, fn, ("yeu_cau", {"mesToken": USER}), None)
            check("C %s | khai USER, token=None -> moi luot USER" % ten,
                  e is None and CAP and all(a == B_USER for a in auths()), (repr(e), auths()))
            _, e = goi(ten, fn, ("dich_vu",), None)
            check("C %s | dich_vu -> moi luot SVC" % ten, e is None and CAP and all(a == B_SVC for a in auths()),
                  (repr(e), auths()))
            _, e = goi(ten, fn, ("yeu_cau", {}), None)
            # B111: khai khong token -> CanDangNhapMes, 0 luot MES (truoc B111: moi luot SVC)
            check("C %s | khai khong token -> CanDangNhapMes, 0 luot MES (B111)" % ten,
                  type(e).__name__ == "CanDangNhapMes" and not CAP, (repr(e), auths()))
        else:
            _, e = goi(ten, fn, ("yeu_cau", {"mesToken": USER}), USER)
            check("C %s | khai USER, token USER -> 1 luot USER" % ten, e is None and auths() == [B_USER],
                  (repr(e), auths()))
            _, e = goi(ten, fn, ("dich_vu",), USER)
            check("C %s | dich_vu ma kiem token USER -> TronNguoiHoi, 0 luot" % ten, isinstance(e, TRON) and not CAP,
                  (repr(e), auths()))
        _, e = goi(ten, fn, ("yeu_cau", {"mesToken": "ab cd"}), None if fn != "token_ok" else USER)
        # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi sinh tu khai bao -> lich_hom_nay khong con doi no
        # thanh {'_loi': 'token'} (LOI_KHAI_BAO co TokenHong, dung truoc MesAuthError): moi cua deu noi TokenHong.
        check("C %s | khai hong -> TokenHong, 0 luot MES" % ten, isinstance(e, mes_token.TokenHong) and not CAP,
              (repr(e), auths()))
        _, e = goi(ten, fn, ("yeu_cau", {"mesToken": USER}), USER2)
        check("C %s | khai USER, tham so USER2 -> TronNguoiHoi, 0 luot MES" % ten, isinstance(e, TRON) and not CAP,
              (repr(e), auths()))

# _token_ok: cache "hop le" cua USER khong duoc tra cho luot chua khai
reset()
s = supply_service.get_supply_service()
chay(lambda: s._token_ok("TMS", USER, "2026-10"), ("yeu_cau", {"mesToken": USER}))
co_cache = bool(supply_service._token_cache)
_, e = chay(lambda: s._token_ok("TMS", USER, "2026-10"), ("chua",))
check("C SUPPLY _token_ok | cache hop le cua USER + luot chua khai -> ChuaKhai (khong True tu cache)",
      co_cache and isinstance(e, CK), (co_cache, repr(e)))

# ================================================================ D. luong phu khong nuot loi khai bao
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402
from app.planner import thuc_the  # noqa: E402

P = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
for d in (date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7)):
    reset()
    _, e = chay(lambda d=d: oee_service.get_oee_service().lich_hom_nay("TMS", d), ("chua",))
    check("D lich_hom_nay %s chua khai -> ChuaKhai noi len (khong thanh None / _loi mes)" % d, isinstance(e, CK) and not CAP,
          repr(e))
for fc in ("TMS", "DJVN", "TMS"):
    reset()
    resp = {"data": [{"line": "L01", "actual": 5}]}
    plan = {"entity": "production", "filters": {"factoryCode": fc, "from": TU, "to": DEN}, "raw_query": "san luong"}
    _, e = chay(lambda: P._attach_real_oee(resp, plan), ("chua",))
    check("D _attach_real_oee %s chua khai -> ChuaKhai noi len (khong ghi chu 'MES loi'), 0 luot" % fc,
          isinstance(e, CK) and not CAP, (repr(e), auths()))
# BAI 54 v5 (doi ky vong, S2 duyet muc 2): nha_may_co_quyen BO tham so token (ai hoi = khai bao) -> khong con kenh
# nao de dua token khac vao (ca "token khac khai bao -> Tron" het duong di). Ghim: khong tham so token + kiem bang
# dung token da khai.
import inspect as _insp  # noqa: E402
check("D nha_may_co_quyen khong con tham so token (khong the tron token khac khai bao)",
      "token" not in _insp.signature(thuc_the.nha_may_co_quyen).parameters)
reset()
_, e = chay(lambda: thuc_the.nha_may_co_quyen("FAC01"), ("yeu_cau", {"mesToken": USER}))
check("D nha_may_co_quyen khai USER -> moi luot kiem bang USER", e is None and CAP and auths() == [B_USER] * len(CAP),
      (repr(e), auths()))

# ================================================================ E. ratchet AST
APPD = os.path.join(CAY, "app")
# Ngoai le CO TEN (khong phai luot MES cua yeu cau): Groq (khoa LLM); chup_api (CLI chup kho, token dich vu env, khong
# chay trong backend); app.py::mes_file (/files/mes, luat rieng B62 H72=b: X-Mes-Token hong -> 403, khong token -> env).
NGOAI_LE_HDR = {("app/ai/groq_keys.py", "_headers"), ("app/dw/chup_api.py", "config"), ("app/app.py", "mes_file")}
hdr_sai, bearer_sai, req_tok, auth_chep, pick_ngoai = [], [], [], [], []


def _ten(f):
    return f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")


def _la_authorization(v):
    return (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "authorization"
            and isinstance(v.func.value, ast.Name) and v.func.value.id in ("auth_plan", "_ap", "_auth_plan"))


for dp, _, fs in os.walk(APPD):
    for f in fs:
        if not f.endswith(".py"):
            continue
        p = os.path.join(dp, f)
        rel = os.path.relpath(p, CAY).replace(os.sep, "/")
        tree = ast.parse(open(p, encoding="utf-8").read())
        fn_of = {}
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    fn_of[id(n)] = fn.name  # ham trong cung (ast.walk di ngoai truoc)
        for n in ast.walk(tree):
            fname = fn_of.get(id(n), "<module>")
            vt = "%s:%d %s" % (rel, getattr(n, "lineno", 0), fname)
            if (rel, fname) in NGOAI_LE_HDR:
                continue
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and str(k.value).lower() == "authorization" and not _la_authorization(v):
                        hdr_sai.append(vt)
                    if (isinstance(k, ast.Constant) and k.value == "auth" and isinstance(v, (ast.Dict, ast.IfExp))
                            and "mes_token" in ast.dump(v)):
                        auth_chep.append(vt)
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant):
                        if str(t.slice.value).lower() == "authorization" and not _la_authorization(n.value):
                            hdr_sai.append(vt)
                        if t.slice.value == "auth" and rel.startswith(("app/planner/", "app/app.py")):
                            auth_chep.append(vt)
            if isinstance(n, ast.Call) and _ten(n.func) == "bearer" and rel != "app/adapters/auth_plan.py":
                bearer_sai.append(vt)
            if isinstance(n, ast.Call) and _ten(n.func) in ("pick_user_token", "_pick_user_token") and rel.startswith(
                    ("app/planner/", "app/adapters/")) and rel not in ("app/adapters/auth_plan.py", "app/adapters/mes_token.py"):
                pick_ngoai.append(vt)
            if isinstance(n, ast.Name) and n.id == "_REQ_TOKEN":
                req_tok.append(vt)
check("E header Authorization trong app/ chi bang auth_plan.authorization (ngoai le co ten: Groq, chup_api, mes_file)",
      not hdr_sai, hdr_sai)
check("E mes_token.bearer chi goi trong auth_plan.py (ngoai le co ten)", not bearer_sai, bearer_sai)
check("E khong ContextVar token rieng cua service (_REQ_TOKEN)", not req_tok, req_tok)
check("E plan builder (app/planner, app.py) khong chep 'auth' / mes_token vao plan", not auth_chep, auth_chep)
check("E planner / adapter khong tu doc token tu context (pick_user_token chi o auth_plan / mes_token)", not pick_ngoai,
      pick_ngoai)

# ================================================================ F. e2e /analyze
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402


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
    raise RuntimeError("b54v4: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "b54v4"}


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
PLAN_THAY = []
_exec_goc = ApiDataAdapter.execute


async def _exec_spy(self, plan):
    PLAN_THAY.append("auth" in plan if isinstance(plan, dict) else None)
    return await _exec_goc(self, plan)


ApiDataAdapter.execute = _exec_spy
client = TestClient(appmod.app, raise_server_exceptions=False)
HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}
HOST = {"TMS": "mes-a.invalid", "DJVN": "mes-b.invalid"}


def hoi(cau, locale, fc, them):
    ctx = {"locale": locale, "factoryCode": fc}
    ctx.update(them)
    # B111-t1: token do noi goi dat trong them; them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=HDR)
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


for fc in ("TMS", "DJVN"):
    for cau, loc in (("sản lượng theo line %s hôm qua" % fc, "vi"), ("output by line %s yesterday" % fc, "en"),
                     ("%s 어제 라인별 생산량" % fc, "ko")):
        n = "F %s %s | %s" % (loc, fc, cau[:28])
        reset()
        PLAN_THAY.clear()
        code, b = hoi(cau, loc, fc, {"mesToken": USER})
        check(n + ": token USER -> moi luot USER (ke ca OEE ghep), dung host; plan toi adapter khong mang 'auth'",
              code == 200 and CAP and all(c["auth"] == B_USER and c["host"] == HOST[fc] for c in CAP)
              and PLAN_THAY and not any(PLAN_THAY), (code, sorted(set(auths())), PLAN_THAY))
        reset()
        code, b = hoi(cau, loc, fc, {})
        # B111: khong token -> mes_login_required, 0 luot MES (truoc B111: moi luot SVC)
        check(n + ": khong token -> mes_login_required, 0 luot MES (B111)",
              code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), sorted(set(auths()))))
        reset()
        code, b = hoi(cau, loc, fc, {"mesToken": "x​y"})
        check(n + ": token hong -> no_permission, 0 luot", b.get("error") == "no_permission" and not CAP,
              (code, b.get("error"), auths()))

# ================================================================ G. dot bien
AP = "app/adapters/auth_plan.py"
DOT = [
    ("OEE _headers tu dung header (bo qua khai bao)",
     [("app/adapters/oee_service.py", '"Authorization": auth_plan.authorization(self._token, token),',
       '"Authorization": mes_token.bearer(token, self._token),')]),
    ("WH _headers tu dung header",
     [("app/adapters/wh_service.py", '"Authorization": auth_plan.authorization(self._token, token),',
       '"Authorization": mes_token.bearer(token, self._token),')]),
    ("plan thang khai bao trong token_nguoi_hoi",
     [(AP, "    k = _NGUOI_HOI.get()\n    if k is None:\n",
       "    k = _NGUOI_HOI.get()\n    _p = (plan or {}).get('auth') if isinstance(plan, dict) else None\n"
       "    if isinstance(_p, dict) and mes_token.clean(_p.get('mes_token')):\n        return mes_token.clean(_p.get('mes_token'))\n"
       "    if k is None:\n")]),
    ("authorization bo kiem token tham so",
     [(AP, "    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n", "    if False:\n")]),
    ("ghep OEE nuot ChuaKhai",
     [("app/planner/planner.py", "        except _auth_plan.LOI_KHAI_BAO:\n            raise  # BAI 54 v4: chua khai / tron",
       "        except ZeroDivisionError:\n            raise  # BAI 54 v4: chua khai / tron")]),
    ("_token_ok dung header trong try / sau cache",
     [("app/adapters/supply_service.py", "        hdr = self._headers(TOKEN_CHECK_PATH, token)\n", ""),
      ("app/adapters/supply_service.py", "                                    headers=hdr, timeout=TOKEN_CHECK_TIMEOUT_S,",
       "                                    headers=self._headers(TOKEN_CHECK_PATH, token), timeout=TOKEN_CHECK_TIMEOUT_S,")]),
    ("plan builder chep lai auth (tool_selector)",
     [("app/planner/tool_selector.py", '    return out\n\n\n# ------------------------------------------- B53e3',
       '    out["auth"] = {"mes_token": "x"}\n    return out\n\n\n# ------------------------------------------- B53e3')]),
]
if not CON:
    goc = set(SAI_TEN)
    for ten, sua in DOT:
        d = tempfile.mkdtemp(prefix="sun_b54v4_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            neo = True
            for f, cu, moi in sua:
                p = os.path.join(dst, f)
                s_ = open(p, encoding="utf-8").read()
                if s_.count(cu) != 1:
                    neo = False
                    break
                open(p, "w", encoding="utf-8").write(s_.replace(cu, moi))
            if not neo:
                check("G neo dot bien '%s' con trong ma" % ten, False)
                continue
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v4.py")], cwd=dst,
                               env={**os.environ, "BAI54V4_CAY": dst}, capture_output=True, timeout=1200)
            moi_sai = {l[4:].split(" | ")[0].strip() for l in r.stdout.decode("utf-8", "replace").splitlines()
                       if l.startswith("SAI ")}
            them = moi_sai - goc
            check("G dot bien '%s' -> %d ca SAI moi (phai >= 1)" % (ten, len(them)), len(them) >= 1 or r.returncode not in (0, 1),
                  r.stdout.decode("utf-8", "replace")[-300:])
        finally:
            shutil.rmtree(d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
