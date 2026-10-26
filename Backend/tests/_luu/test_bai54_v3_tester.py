# -*- coding: utf-8 -*-
"""BAI 54 vong 3 — TESTER doc lap (ca pha, khong sua ma san pham).

Muc tieu BAI 54: moi luot MES mang DUNG quyen nguoi hoi; cua quen khai bao thi lo ngay (0 luot MES); token hong ->
TokenHong qua MOT noi. Cac ca duoi day KHONG lap lai ca cua coder (test_bai54_v3.py) ma tim cho ba trang thai bi vong qua.
Ten ca bat dau bang "F-" la ca tim LOI (muc tieu cua tester): SAI = loi that cua giai phap.

  T1  Kiem ke AST: ham nao trong app/ goi mes_gateway.request, ham nao lay token qua auth_plan (in ra de doi chieu).
  T2  Cua truc tiep (ApiDataAdapter / Oee / Wh / Supply / Views .execute) x 3 plan: chua khai -> ChuaKhai + 0 luot MES,
      ke ca plan mang token (xet khai bao TRUOC token trong plan).
  T3  Cua phu (lich_hom_nay, _fetch_all): chua khai / khai hong -> khong duoc xuong token DICH VU.
  T4  Khai bao > ban chep trong plan: yeu cau khai B ma plan mang token A / khai hong ma plan sach.
  T5  Token hong NBSP / zero-width / BOM / rac: khong luot nao mang token dich vu, 0 luot MES.
  T6  Yeu cau song song: 2 nguoi hoi khac token + 1 nguoi hong + 1 khong token cung luc, khong lan.
  T7  create_task (ham nong OEE _warm) mang dung khai bao cua luot tao ra no.
  T8  e2e cau chat -> /analyze vi / en / ko, tuan tu va 2 luong song song.
  T9  Dot bien (ban chep app/ trong mkdtemp): bo ChuaKhai / dao thu tu plan-khai bao / bo nguoi_hoi o /analyze
      -> tap ca SAI phai TANG so voi ban nguyen.
Token la chuoi GIA, MES gia (httpx.MockTransport, host .invalid), khong Groq / DB.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v3_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V3T_CAY") or BACKEND
CON = bool(os.environ.get("BAI54V3T_CAY"))

USER = "NGUOIHOI-gia-b54v3t-a1b2c3d4e5"
USER2 = "NGUOIHAI-gia-b54v3t-z9y8x7w6v5"
SVC = "DICHVU-gia-b54v3t-f6e7d8c9b0"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b54v3t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b54v3t:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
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
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


CAP = []
TRE = {"s": 0.001}


async def _handler(req):
    await asyncio.sleep(TRE["s"])
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from app.adapters import auth_plan, mes_gateway, mes_token, oee_service, supply_service, views_service, wh_service  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

CK = getattr(auth_plan, "ChuaKhaiNguoiHoi", None)
SVC_B = "Bearer " + SVC


def reset_gw():
    CAP.clear()
    TRE["s"] = 0.001
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    supply_service._token_cache.clear()
    if oee_service._service is not None:
        oee_service._service._cache.clear()


def tom(cap):
    return sorted(set((c["host"], c["path"].rsplit("/api/rest/v1", 1)[-1], (c["auth"] or "")[:14]) for c in cap))


def chay(coro):
    """(ket qua, loi) cua mot coroutine trong vong lap moi (ContextVar cua test khong ro ri vao)."""
    try:
        return asyncio.run(coro), None
    except Exception as e:  # noqa: BLE001
        return None, e


def la_ck(e):
    return CK is not None and isinstance(e, CK)


def khong_dich_vu(cap):
    return not any(c["auth"] == SVC_B for c in cap)


# ================================================================ T1. kiem ke AST (in ra, doi chieu voi bao cao)
DOOR = {}
for dp, _, fs in os.walk(os.path.join(CAY, "app")):
    for f in fs:
        if not f.endswith(".py"):
            continue
        p = os.path.join(dp, f)
        try:
            tree = ast.parse(open(p, encoding="utf-8").read())
        except SyntaxError:
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "request"
                            and isinstance(n.func.value, ast.Name) and n.func.value.id == "mes_gateway"):
                        DOOR.setdefault(os.path.relpath(p, CAY) + "::" + fn.name, 0)
                        DOOR[os.path.relpath(p, CAY) + "::" + fn.name] += 1
for k in sorted(DOOR):
    print("DOOR", k, DOOR[k])
check("T1 kiem ke: co cua goi mes_gateway.request (>= 5 ham)", len(DOOR) >= 5, len(DOOR))
# Moi cua trong app/adapters phai nam trong file dung auth_plan (cho lay token chung); app.py /files/mes la ngoai le B62.
ngoai_adapters = [k for k in DOOR if not k.startswith(os.path.join("app", "adapters") + os.sep)]
check("T1b cua ngoai app/adapters chi la /files/mes (app.py::mes_file) — ngoai le luat B62 H72=b",
      sorted(ngoai_adapters) == [os.path.join("app", "app.py") + "::mes_file"], ngoai_adapters)
thieu_auth = []
for k in DOOR:
    rel = k.split("::")[0]
    if rel.startswith(os.path.join("app", "adapters")):
        s = open(os.path.join(CAY, rel), encoding="utf-8").read()
        if "auth_plan" not in s and "mes_gateway.py" not in rel:
            thieu_auth.append(rel)
check("T1c file adapter goi mes_gateway.request deu import auth_plan", not thieu_auth, thieu_auth)

# ================================================================ T2. cua truc tiep, chua khai
P = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
TU, DEN = "2026-10-01", "2026-10-05"


def plan_sl(fc, auth=None):
    p = {"adapter": "mes", "method": "GET", "endpoint": "/productionOrder/search",
         "filters": {"factoryCode": fc, "from": TU, "to": DEN}}
    if auth is not None:
        p["auth"] = auth
    return p


def plan_dec(tool, ent, fc, auth=None):
    r = {"_tool_plan": {"entity": ent, "tool": tool, "kind": "data",
                        "args": {"from": TU, "to": DEN, "factoryCode": fc}},
         "user_input": "b54v3t " + tool, "original_input": "b54v3t " + tool}
    import copy
    sp = P._semantic_phase(r)
    p = copy.deepcopy(P._maybe_build_dynamic_computed_plan(P._decision_phase(sp)))
    p.pop("auth", None)
    if auth is not None:
        p["auth"] = auth
    return p


PLAN_OEE = {"filters": {"factoryCode": "TMS", "from": TU, "to": DEN}, "group_by": ["line"],
            "fixed_params": {"view": "oee"}}
AUTHS = [None, {"mes_token": USER}, {"mes_token": 12345}]  # khong auth / plan mang token sach / plan mang token hong
ADAPT = ApiDataAdapter()
for ten, mk in (("ApiDataAdapter san_luong", lambda a: plan_sl("TMS", a)),
                ("ApiDataAdapter oee", lambda a: plan_dec("oee", "oee", "TMS", a)),
                ("ApiDataAdapter nhap_kho", lambda a: plan_dec("nhap_kho", "goods_receipt", "DJVN", a)),
                ("ApiDataAdapter ton_kho", lambda a: plan_dec("ton_kho", "inventory", "TMS", a)),
                ("OeeService", lambda a: dict(PLAN_OEE, **({"auth": a} if a else {}))),
                ("WhService", lambda a: dict(PLAN_OEE, **({"auth": a} if a else {}))),
                ("SupplyService", lambda a: dict(PLAN_OEE, **({"auth": a} if a else {}))),
                ("ViewsService", lambda a: dict(PLAN_OEE, **({"auth": a} if a else {})))):
    for a in AUTHS:
        reset_gw()
        if ten.startswith("ApiData"):
            dich = ADAPT
        elif ten == "OeeService":
            dich = oee_service.get_oee_service()
        elif ten == "WhService":
            dich = wh_service.get_wh_service()
        elif ten == "SupplyService":
            dich = supply_service.get_supply_service()
        else:
            dich = views_service.get_views_service()
        _, e = chay(dich.execute(mk(a)))
        check("T2 %s | plan auth=%s | chua khai -> ChuaKhai, 0 luot MES (ke ca plan mang token)" % (
            ten, "none" if a is None else ("sach" if a["mes_token"] == USER else "hong")),
            la_ck(e) and not CAP, (repr(e), tom(CAP)))

# ================================================================ T3. cua phu: lich_hom_nay / _fetch_all
NGAY = [date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7)]
for d in NGAY:
    reset_gw()
    o = oee_service.get_oee_service()
    chay(o.lich_hom_nay("TMS", d))
    check("F-T3a lich_hom_nay %s chua khai: khong luot MES nao mang token DICH VU (hien: %s)" % (d, tom(CAP)),
          khong_dich_vu(CAP), tom(CAP))
for d in NGAY:
    reset_gw()
    o = oee_service.get_oee_service()

    async def _kh():
        with auth_plan.nguoi_hoi({"mesToken": "ab cd"}):
            return await o.lich_hom_nay("TMS", d, token=None, bao_loi=True)
    chay(_kh())
    check("F-T3b lich_hom_nay %s khai token HONG, token=None: khong luot nao mang token DICH VU" % d,
          khong_dich_vu(CAP), tom(CAP))
for d in NGAY:
    reset_gw()
    o = oee_service.get_oee_service()

    async def _tt():
        with auth_plan.nguoi_hoi({"mesToken": USER}):
            return await o.lich_hom_nay("TMS", d, token=None)
    chay(_tt())
    check("F-T3c lich_hom_nay %s khai token USER, goi token=None: moi luot mang USER (khong lui dich vu)" % d,
          khong_dich_vu(CAP), tom(CAP))
for p in ("/work-calendar/search", "/loss-time/search", "/production-order/search"):
    reset_gw()
    o = oee_service.get_oee_service()
    chay(o._fetch_all("TMS", p, {"from": TU, "to": DEN}))
    check("F-T3d OeeService._fetch_all %s chua khai: khong luot nao mang token DICH VU" % p, khong_dich_vu(CAP),
          tom(CAP))

# ================================================================ T4. khai bao > ban chep trong plan
for ten, ctx, plan_tok, mong in (
        ("khai B, plan mang A", {"mesToken": USER2}, USER, "USER2"),
        ("khai HONG, plan mang token sach", {"mesToken": "ab cd"}, USER, "TokenHong"),
        # B111: khai khong token (luot hoi) -> CanDangNhapMes, khong con roi ve token dich vu (truoc B111: "SVC")
        ("khai khong token, plan mang token A", {}, USER, "CanDangNhapMes")):
    with auth_plan.nguoi_hoi(ctx):
        try:
            t = auth_plan.token_nguoi_hoi()
            kq = "USER2" if t == USER2 else ("USER" if t == USER else ("SVC" if t is None else "khac"))
        except mes_token.TokenHong:
            kq = "TokenHong"
        except auth_plan.CanDangNhapMes:
            kq = "CanDangNhapMes"
    check("F-T4 %s: ket qua = %s (hien %s) — khai bao cua yeu cau la nguon DUY NHAT" % (ten, mong, kq), kq == mong, kq)

# ================================================================ T5. token hong qua Planner.execute (4 duong x 6 kieu hong)
DUONG = [("san_luong", "production"), ("oee", "oee"), ("nhap_kho", "goods_receipt"), ("ton_kho", "inventory")]
HONG = [("NBSP giua", "ab cd"), ("zero-width giua", "ab​cd"), ("BOM giua", "ab﻿cd"),
        ("zero-width tron", "​​"), ("so", 12345), ("Bearer tron", "Bearer ")]


def req(tool, ent, fc, ctx):
    r = {"_tool_plan": {"entity": ent, "tool": tool, "kind": "data",
                        "args": {"from": TU, "to": DEN, "factoryCode": fc}},
         "user_input": "b54v3t " + tool, "original_input": "b54v3t " + tool}
    if ctx is not None:
        r["context"] = ctx
    return r


def qua_planner(tool, ent, fc, ctx):
    reset_gw()
    return chay(P.execute(req(tool, ent, fc, ctx)))[1]


for tool, ent in DUONG:
    for ten, v in HONG:
        e = qua_planner(tool, ent, "TMS", {"factoryCode": "TMS", "mesToken": v})
        check("T5 %s | token hong %s: TokenHong, 0 luot MES" % (tool, ten),
              isinstance(e, mes_token.TokenHong) and not CAP, (repr(e), tom(CAP)))
    # token that nhung co NBSP / zero-width o BIEN: lam sach thanh token that HOAC TokenHong; khong bao gio dich vu
    for ten, v in (("NBSP dau", " " + USER), ("zero-width cuoi", USER + "​"), ("BOM dau", "﻿" + USER)):
        e = qua_planner(tool, ent, "TMS", {"factoryCode": "TMS", "mesToken": v})
        check("T5 %s | token that + %s: khong luot nao dich vu; hoac TokenHong 0 luot hoac moi luot = USER" % (tool, ten),
              khong_dich_vu(CAP) and (isinstance(e, mes_token.TokenHong) and not CAP
                                      or (CAP and all(c["auth"] == "Bearer " + USER for c in CAP))), (repr(e), tom(CAP)))

# ================================================================ T6. song song
HOST = {"TMS": "mes-a.invalid", "DJVN": "mes-b.invalid"}


async def _song_song():
    reset_gw()
    kq = {}

    async def mot(nhan, tool, ent, fc, ctx):
        try:
            await P.execute(req(tool, ent, fc, ctx))
            kq[nhan] = None
        except Exception as e:  # noqa: BLE001
            kq[nhan] = type(e).__name__
    TRE["s"] = 0.01
    await asyncio.gather(
        mot("A", "san_luong", "production", "TMS", {"factoryCode": "TMS", "mesToken": USER}),
        mot("B", "san_luong", "production", "DJVN", {"factoryCode": "DJVN", "mesToken": USER2}),
        mot("C", "oee", "oee", "TMS", {"factoryCode": "TMS", "mesToken": "ab cd"}),
        mot("D", "nhap_kho", "goods_receipt", "DJVN", {"factoryCode": "DJVN"}),
        mot("E", "ton_kho", "inventory", "TMS", {"factoryCode": "TMS", "mesToken": USER2}),
        mot("F", "oee", "oee", "DJVN", None))
    return kq


kq, e = chay(_song_song())
check("T6 song song 6 yeu cau chay het (khong loi ngoai y muon)", e is None, repr(e))
kq = kq or {}
# B111: D (khong token) -> CanDangNhapMes, 0 luot MES (truoc B111: chay bang token dich vu)
check("T6 C (token hong) -> TokenHong, D (khong token) -> CanDangNhapMes, F (khong context) -> ChuaKhai, A/B/E khong loi",
      kq.get("C") == "TokenHong" and kq.get("D") == "CanDangNhapMes" and kq.get("F") == "ChuaKhaiNguoiHoi"
      and all(kq.get(x) is None for x in "ABE"), kq)
tms = {c["auth"] for c in CAP if c["host"] == HOST["TMS"]}
djv = {c["auth"] for c in CAP if c["host"] == HOST["DJVN"]}
check("T6 host TMS chi co USER va USER2 (A, E), khong dich vu, khong token cua C",
      tms <= {"Bearer " + USER, "Bearer " + USER2} and "Bearer " + USER in tms, tms)
check("T6 host DJVN chi co USER2 (B); khong USER, khong dich vu (D khong token: 0 luot, B111)",
      djv == {"Bearer " + USER2}, djv)
try:
    auth_plan.token_nguoi_hoi()
    _het = False
except Exception as e:  # noqa: BLE001
    _het = la_ck(e)
check("T6 ngoai moi yeu cau -> ChuaKhai (khong ro ri khai bao giua cac yeu cau)", _het)

# ================================================================ T7. create_task / ham nong OEE
os.environ["PROD_TABLE_REAL_OEE_TIMEOUT"] = "0.05"
import app.planner.planner as _pl_mod  # noqa: E402


async def _warm(ctx, dang_khai=True):
    reset_gw()
    _pl_mod._OEE_SLOW_UNTIL.clear()
    TRE["s"] = 0.12  # cham hon ngan sach 0.05s -> nhanh timeout -> create_task(_warm())
    resp = {"data": [{"line": "L01", "actual": 5}]}
    plan = {"entity": "production", "filters": {"factoryCode": "TMS", "from": TU, "to": DEN}, "raw_query": "san luong"}
    if dang_khai:
        with auth_plan.nguoi_hoi(ctx):
            await P._attach_real_oee(resp, plan)
    else:
        await P._attach_real_oee(resp, plan)
    truoc = len(CAP)
    # ra khoi khai bao roi moi cho tac vu nen xong
    for _ in range(80):
        await asyncio.sleep(0.1)
        if len(CAP) > truoc:
            break
    await asyncio.sleep(0.6)
    return truoc


for ten, ctx in (("token USER", {"mesToken": USER}), ("token USER2", {"mesToken": USER2}),
                 ("khong token", {})):
    reset_gw()
    _, e = chay(_warm(ctx))
    if not ctx:  # B111: luot khong token -> tac vu nen cung khong goi MES (truoc B111: moi luot token dich vu)
        check("T7 _warm (create_task) khong token: 0 luot MES (B111, khong token dich vu)", not CAP, (repr(e), tom(CAP)))
        continue
    mong = "Bearer " + ctx["mesToken"]
    check("T7 _warm (create_task) %s: co luot MES nen va MOI luot = %s (%d luot)" % (ten, mong[:14], len(CAP)),
          e is None and len(CAP) > 0 and all(c["auth"] == mong for c in CAP), (repr(e), tom(CAP)))
reset_gw()
_, e = chay(_warm(None, dang_khai=False))
check("T7 _warm khi chua khai: khong luot MES nao mang token DICH VU", khong_dich_vu(CAP), (repr(e), tom(CAP)))
os.environ.pop("PROD_TABLE_REAL_OEE_TIMEOUT", None)
TRE["s"] = 0.001

# ================================================================ T8. e2e /analyze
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
    raise RuntimeError("b54v3t: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "b54v3t"}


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
client = TestClient(appmod.app, raise_server_exceptions=False)
HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}


def hoi(cau, locale, fc, them, cl=None):
    ctx = {"locale": locale, "factoryCode": fc}
    ctx.update(them)
    # B111-t1: token do noi goi dat trong them; them rong = co y khong token
    r = goi_analyze(cl or client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=HDR)
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    return r.status_code, b


CAU = [("sản lượng theo line %s hôm qua", "vi"), ("total loss quantity by line %s yesterday", "en"),
       ("%s 어제 라인별 생산량", "ko")]
for fc in ("TMS", "DJVN"):
    for mau, loc in CAU:
        cau = mau % fc
        n = "T8 %s | %s" % (loc, cau[:30])
        reset_gw()
        code, b = hoi(cau, loc, fc, {"mesToken": USER2})
        check(n + ": token USER2 -> co luot MES, MOI luot USER2, dung host",
              code == 200 and CAP and all(c["auth"] == "Bearer " + USER2 and c["host"] == HOST[fc] for c in CAP),
              (code, tom(CAP)))
        # Token that nhung sai o bien (NBSP dau) — hoac lam sach thanh USER2, hoac no_permission; khong bao gio dich vu
        reset_gw()
        code, b = hoi(cau, loc, fc, {"mesToken": " " + USER2})
        check(n + ": token NBSP dau -> khong luot dich vu", khong_dich_vu(CAP), tom(CAP))
        for ten, v in (("NBSP giua", "ab cd"), ("BOM", "﻿"), ("zero-width", "x​y")):
            reset_gw()
            code, b = hoi(cau, loc, fc, {"mesToken": v})
            check(n + ": token hong (%s) -> no_permission, 0 luot MES" % ten,
                  b.get("error") == "no_permission" and not CAP, (code, b.get("error"), tom(CAP)))
        reset_gw()
        code, b = hoi(cau, loc, fc, {})
        # B111: khong token -> mes_login_required, 0 luot MES (truoc B111: moi luot token dich vu)
        check(n + ": khong token -> mes_login_required, 0 luot MES (B111)",
              code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), tom(CAP)))
# Hai luong song song, hai nguoi hoi khac token + khac nha may: khong lan
reset_gw()
KQ2 = {}


def _luong(nhan, fc, tok):
    cl = TestClient(appmod.app, raise_server_exceptions=False)
    for _ in range(3):
        KQ2.setdefault(nhan, []).append(hoi("sản lượng theo line %s hôm qua" % fc, "vi", fc, {"mesToken": tok}, cl)[0])


ts = [threading.Thread(target=_luong, args=("a", "TMS", USER)), threading.Thread(target=_luong, args=("b", "DJVN", USER2))]
[t.start() for t in ts]
[t.join(120) for t in ts]
check("T8 song song 2 luong x 3 yeu cau: moi yeu cau 200", all(v == [200, 200, 200] for v in KQ2.values()) and len(KQ2) == 2,
      KQ2)
check("T8 song song: host TMS chi USER, host DJVN chi USER2",
      CAP and all(c["auth"] == ("Bearer " + USER if c["host"] == HOST["TMS"] else "Bearer " + USER2) for c in CAP),
      tom(CAP))

# ================================================================ T9. dot bien
AD = os.path.join("app", "adapters", "auth_plan.py")
APP = os.path.join("app", "app.py")
DOT = [
    ("bo ChuaKhai (chua khai -> lui ve dich vu)", [(AD, "        raise ChuaKhaiNguoiHoi()\n", "        return None\n")]),
    ("dao thu tu: token plan xet TRUOC khai bao",
     [(AD, "    k = _NGUOI_HOI.get()\n    if k is None:\n",
       "    k = _NGUOI_HOI.get()\n    if k is None and mes_token.chon_token(_ung_vien(plan)) is None:\n")]),
    ("bo nguoi_hoi o /analyze", [(APP, "with _auth_plan_nh.nguoi_hoi(_ctx_nh):", "with _auth_plan_nh.dich_vu('dot bien'):")]),
]
if not CON:
    cua_toi = set(SAI_TEN)
    for ten, sua in DOT:
        d = tempfile.mkdtemp(prefix="sun_b54v3t_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            neo = True
            for f, cu, moi in sua:
                p = os.path.join(dst, f)
                s = open(p, encoding="utf-8").read()
                if s.count(cu) != 1:
                    neo = False
                    break
                open(p, "w", encoding="utf-8").write(s.replace(cu, moi))
            if not neo:
                check("T9 neo dot bien '%s' con trong ma" % ten, False)
                continue
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v3_tester.py")], cwd=dst,
                               env={**os.environ, "BAI54V3T_CAY": dst}, capture_output=True, timeout=1500)
            moi_sai = {l[4:].split(" | ")[0].strip() for l in r.stdout.decode("utf-8", "replace").splitlines()
                       if l.startswith("SAI ")}
            them = moi_sai - cua_toi
            check("T9 dot bien '%s' -> %d ca SAI MOI so voi ban nguyen (phai >= 1)" % (ten, len(them)), len(them) >= 1)
        finally:
            shutil.rmtree(d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
