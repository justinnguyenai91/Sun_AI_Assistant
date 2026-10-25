# -*- coding: utf-8 -*-
"""BAI 54 vong 3 — nguoi hoi phai duoc KHAI; thieu khai bao khong bao gio lui im lang ve token dich vu.

Goc (tester vong 2, 5 bo hoi quy): ngu canh nguoi hoi chi gan o app._analyze_chinh; trang thai mac dinh None trung voi
"nguoi hoi khong gui token" -> duong goi thang Planner.execute chay bang token DICH VU, token hong khong con TokenHong.
  A  Don vi auth_plan: ba trang thai (chua khai / yeu cau / dich vu), helper vao-ra nguoi_hoi idempotent khi long,
     ha ca khi loi, dich_vu phai khai va khong duoc long trong yeu cau, yeu cau song song khong lan.
  B  Goi thang Planner.execute (cua thu hai, khong qua /analyze), 4 duong (san_luong / oee / wh / supply) x TMS / DJVN:
     khong context -> ChuaKhaiNguoiHoi + 0 luot MES; context co token -> moi luot token do; token hong (NBSP giua,
     zero-width, BOM, so) -> TokenHong + 0 luot MES; khai dich_vu -> token dich vu; ra khoi Planner -> het khai.
  C  Dau-cuoi /analyze vi / en / ko x TMS / DJVN: token dung -> moi luot token nguoi hoi; token hong -> no_permission,
     0 luot MES; khong token -> token dich vu; xong yeu cau -> het khai.
  D  Rang buoc ma nguon: chi auth_plan dat _NGUOI_HOI va goi gan/ha; cua vao (app.py, planner.py) dung nguoi_hoi.
  E  Dot bien (ban chep app/ trong mkdtemp, chay lai A-D o tien trinh con) — moi cai phai HONG.
Token la chuoi GIA, MES gia (httpx.MockTransport, host .invalid), khong Groq / DB.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v3.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V3_CAY") or BACKEND
CON = bool(os.environ.get("BAI54V3_CAY"))

USER = "NGUOIHOI-gia-bai54v3-a1b2c3d4e5"
SVC = "DICHVU-gia-bai54v3-f6e7d8c9b0"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai54v3", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai54v3:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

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


CAP = []


async def _handler(req):
    await asyncio.sleep(0.001)
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from app.adapters import auth_plan, mes_gateway, mes_token, oee_service, supply_service  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402


def reset_gw():
    CAP.clear()
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    supply_service._token_cache.clear()
    if oee_service._service is not None:
        oee_service._service._cache.clear()


def tom(cap):
    return sorted(set((c["host"], c["path"].rsplit("/api/rest/v1", 1)[-1], (c["auth"] or "")[:14]) for c in cap))


def loi(f, *a):
    try:
        return f(*a), None
    except Exception as e:  # noqa: BLE001
        return None, e


def chua_khai():
    """True khi KHONG con khai nguoi hoi (token_nguoi_hoi nem ChuaKhaiNguoiHoi)."""
    return isinstance(loi(auth_plan.token_nguoi_hoi)[1], getattr(auth_plan, "ChuaKhaiNguoiHoi", ()))


# ================================================================ A. don vi auth_plan
CK = getattr(auth_plan, "ChuaKhaiNguoiHoi", None)
check("A0 co loi ChuaKhaiNguoiHoi, KHONG ke thua MesAuthError (khong bi doi thanh no_permission)",
      isinstance(CK, type) and issubclass(CK, Exception) and not issubclass(CK, MesAuthError))
_, e = loi(auth_plan.token_nguoi_hoi)
check("A1 chua khai + plan khong token -> ChuaKhaiNguoiHoi (khong lui ve token dich vu)",
      CK is not None and isinstance(e, CK), repr(e))
_, e = loi(auth_plan.token_va_hong)
check("A1b token_va_hong cung KHONG nuot loi chua khai", CK is not None and isinstance(e, CK), repr(e))
# A2: plan mang token (plan builder chep tu context) KHONG thay duoc cua vao da khai: cua vao quen khai van chay
# "dung" nho ban chep, loi giau toi luot khong token (test_dw_reader_b10f (e)) -> chua khai la loi, bat ke plan.
_, e = loi(auth_plan.token_nguoi_hoi)
check("A2 chua khai + plan CO token -> ChuaKhaiNguoiHoi (ban chep trong plan khong thay cua vao)",
      CK is not None and isinstance(e, CK), repr(e))
_, e = loi(auth_plan.token_nguoi_hoi)
check("A2b chua khai + plan token hong -> ChuaKhaiNguoiHoi (loi cua ma truoc loi du lieu)",
      CK is not None and isinstance(e, CK), repr(e))
if getattr(auth_plan, "dich_vu", None):
    with auth_plan.dich_vu("kiem_thu: test A2c"):
        # BAI 54 v4 (S2 16:20 23/10, F-T4 cua test_bai54_v3_tester): khai bao la nguon DUY NHAT, plan khong thang ->
        # doi ky vong A2c/A2d: khai dich vu thi token nguoi hoi = None (token dich vu) bat ke plan mang gi.
        check("A2c da khai (dich vu) + plan CO token -> van dich vu (None), plan khong thang (v4)",
              loi(auth_plan.token_nguoi_hoi) == (None, None))
        _, e = loi(auth_plan.token_nguoi_hoi)
        check("A2d da khai (dich vu) + plan token hong -> van dich vu, khong TokenHong (v4)", e is None, repr(e))
else:
    check("A2c/A2d can auth_plan.dich_vu", False)

NH = getattr(auth_plan, "nguoi_hoi", None)
DV = getattr(auth_plan, "dich_vu", None)
if NH is None or DV is None:
    check("A3 co helper vao/ra auth_plan.nguoi_hoi va auth_plan.dich_vu", False)
else:
    with NH({"mesToken": USER}):
        check("A3 nguoi_hoi(context co token) -> token nguoi hoi", auth_plan.token_nguoi_hoi() == USER)
        with NH({}):
            check("A3b long nguoi_hoi({}) KHONG ha token cua cua ngoai (idempotent)",
                  auth_plan.token_nguoi_hoi() == USER)
        with NH({"mesToken": "KHAC-gia-1234567"}):
            check("A3c long nguoi_hoi(token khac) -> cua ngoai (yeu cau) thang", auth_plan.token_nguoi_hoi() == USER)
        check("A3d ra khoi cua trong: van token ngoai", auth_plan.token_nguoi_hoi() == USER)
        check("A3e plan co token rieng KHONG thang khai bao (v4: khai bao la nguon duy nhat)",
              auth_plan.token_nguoi_hoi() == USER)
        try:
            with DV("kiem_thu: job lan"):
                lot = True
        except ValueError:
            lot = False
        check("A3f dich_vu long trong yeu cau nguoi hoi -> ValueError (khong doi quyen sang Sun)", lot is False)
    check("A3g ra khoi nguoi_hoi -> het khai", chua_khai())
    # BAI 54 v7: ngu canh cua yeu cau SONG LAU HON yeu cau (create_task / executor tao trong yeu cau, chay tiep sau khi
    # cua ra da ha khai -> bo dem tien trinh = 0, chua lifespan). Khai "yeu_cau" van con trong ngu canh do -> dich_vu
    # phai Tron (chi kiem "cur.nguon == yeu_cau" cua dich_vu bat duoc, khoa tien trinh khong thay).
    import contextvars as _cv
    with NH({"mesToken": USER}):
        _ctx_song = _cv.copy_context()
    _dang_goc = getattr(auth_plan, "dang_phuc_vu", lambda: False)()

    def _dv_song():
        try:
            with DV("kiem_thu: job song lau hon yeu cau"):
                return True
        except ValueError:
            return False
    check("A3h ngu canh yeu cau song sau cua ra (tien trinh khong con phuc vu) -> dich_vu van bi chan",
          _dang_goc is False and _ctx_song.run(_dv_song) is False, _dang_goc)
    for ten, ctx in (("rong", {}), ("None", None), ("khong phai dict", "la"), ("token khoang trang", {"mesToken": "  "}),
                     ("NBSP tron", {"mesToken": " "})):
        with NH(ctx):
            # B111: luot hoi khong token KHONG con la "token dich vu cua yeu cau" -> CanDangNhapMes (0 luot MES);
            # buoc khong goi MES (token_neu_co) van thay None de cau chao tra loi binh thuong
            _, e = loi(auth_plan.token_nguoi_hoi)
            check("A4 nguoi_hoi(%s) -> khai 'khong token' -> CanDangNhapMes (B111, khong token dich vu)" % ten,
                  type(e).__name__ == "CanDangNhapMes" and loi(auth_plan.token_neu_co) == (None, None),
                  (repr(e), loi(auth_plan.token_neu_co)))
    for ten, v in (("zero-width", "ab​cd"), ("BOM tron", "﻿"), ("NBSP giua", "ab cd"), ("so", 12345),
                   ("dict", {"a": 1})):
        with NH({"mesToken": v}):
            _, e = loi(auth_plan.token_nguoi_hoi)
            check("A5 nguoi_hoi(token hong %s) -> moi luot TokenHong" % ten, isinstance(e, mes_token.TokenHong), repr(e))
            check("A5b token hong %s: token_va_hong -> (None, True)" % ten, auth_plan.token_va_hong() == (None, True))
            # BAI 54 v4 (F-T4 bien the 2 cua test_bai54_v3_tester): khai hong + plan sach -> van TokenHong
            _, e = loi(auth_plan.token_nguoi_hoi)
            check("A5c token hong %s: plan co token dung KHONG cuu khai hong -> TokenHong (v4)" % ten,
                  isinstance(e, mes_token.TokenHong), repr(e))
    try:
        with NH({"mesToken": USER}):
            raise KeyError("loi giua chung")
    except KeyError:
        pass
    check("A6 loi giua yeu cau -> van ha khai (finally)", chua_khai())
    with DV("kiem_thu: eval dem"):
        check("A7 dich_vu(ly do) -> None (token dich vu, KHAI tuong minh)", auth_plan.token_nguoi_hoi() is None)
    check("A7b ra khoi dich_vu -> het khai", chua_khai())
    for bad in ("", "   ", None):
        try:
            with DV(bad):
                ok_bad = True
        except ValueError:
            ok_bad = False
        check("A7c dich_vu(ly do %r) -> ValueError" % (bad,), ok_bad is False)

    async def _song_song():
        ra = {}

        async def mot(ten, ctx):
            with NH(ctx):
                await asyncio.sleep(0.01 * (3 if ten == "a" else 1))
                ra[ten] = loi(auth_plan.token_nguoi_hoi)[0]
        await asyncio.gather(mot("a", {"mesToken": "TOKEN-A-giaaaaaaaaa"}), mot("b", {"mes_token": "TOKEN-B-giaaaaaaaaa"}),
                             mot("dv", {}))
        return ra, chua_khai()
    ra, sach = asyncio.run(_song_song())
    check("A8 yeu cau song song khong lan, xong het khai",
          ra == {"a": "TOKEN-A-giaaaaaaaaa", "b": "TOKEN-B-giaaaaaaaaa", "dv": None} and sach, (ra, sach))

    # A9: nguoi_hoi long trong dich_vu (job nen goi Planner.execute): khong token -> giu dich vu; CO token -> ValueError
    with DV("kiem_thu: job bai54v3"):
        with NH({"factoryCode": "TMS"}):
            check("A9 dich_vu > nguoi_hoi(khong token) -> giu dich vu (None)", loi(auth_plan.token_nguoi_hoi) == (None, None))
        for ten, ctx in (("token", {"mesToken": USER}), ("token hong", {"mesToken": 12345})):
            try:
                with NH(ctx):
                    lot = True
            except ValueError:
                lot = False
            check("A9b dich_vu > nguoi_hoi(%s) -> ValueError (khong bo im lang token nguoi hoi)" % ten, lot is False)
        check("A9c sau loi long: van dich vu", loi(auth_plan.token_nguoi_hoi) == (None, None))
    check("A9d ra khoi dich_vu -> het khai", chua_khai())

# ================================================================ A10. buoc computed: loi QueryBuilder / ontology KHONG nuot
# Cung luat "thieu thi im lang": truoc day loi QueryBuilder bi nuot -> subplan khong endpoint (POST /report, nay
# MesChuaCoApi) giau loi ma; loi ontology bi nuot -> buoc DEM DONG thay vi cong truong.
from app.planner import planner as _pl_mod  # noqa: E402
from app.planner import query_builder as _qb_mod  # noqa: E402


class _LoiMa(RuntimeError):
    pass


def _no(*a, **k):
    raise _LoiMa("bai54v3 loi ma gia")


_P10 = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
_KH = {"filters": {"factoryCode": "TMS", "from": "2026-10-01", "to": "2026-10-05"}, "entity": "production",
       "action": "statistic", "group_by": ["line"], "type": "computed"}
for ten, buoc, cho in (("template_id", {"template_id": "prod.stat.line", "as": "x"}, "qb"),
                       ("template_metric", {"template_metric": "total_actual_qty", "as": "x"}, "qb"),
                       ("template_metric (ontology)", {"template_metric": "total_actual_qty", "as": "x"}, "onto")):
    reset_gw()
    goc_qb, goc_on = _qb_mod.QueryBuilder.build, _pl_mod._load_ontology_metrics
    if cho == "qb":
        _qb_mod.QueryBuilder.build = _no
    else:
        _pl_mod._load_ontology_metrics = _no
    try:
        async def _c10():
            with auth_plan.dich_vu("kiem_thu: test A10"):
                return await _P10._data_phase(dict(_KH, steps=[dict(buoc)]))
        _, e = loi(asyncio.run, _c10())
    finally:
        _qb_mod.QueryBuilder.build, _pl_mod._load_ontology_metrics = goc_qb, goc_on
    check("A10 computed %s: loi %s noi ra nguyen loai, 0 luot MES (khong thanh MesChuaCoApi / dem dong)" % (ten, cho),
          isinstance(e, _LoiMa) and not CAP, (repr(e), tom(CAP)))

# ================================================================ B. goi thang Planner.execute (cua thu hai)
P = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
DUONG = [("san_luong", "production"), ("oee", "oee"), ("nhap_kho", "goods_receipt"), ("ton_kho", "inventory")]
HOST = {"TMS": "mes-a.invalid", "DJVN": "mes-b.invalid"}


def _req(tool, ent, fc, ctx):
    r = {"_tool_plan": {"entity": ent, "tool": tool, "kind": "data",
                        "args": {"from": "2026-10-01", "to": "2026-10-05", "factoryCode": fc}},
         "user_input": "bai54v3 " + tool, "original_input": "bai54v3 " + tool}
    if ctx is not None:
        r["context"] = ctx
    return r


def qua_planner(tool, ent, fc, ctx, dv=None):
    reset_gw()

    async def chay():
        if dv is not None and DV is not None:
            with DV(dv):
                return await P.execute(_req(tool, ent, fc, ctx))
        return await P.execute(_req(tool, ent, fc, ctx))
    try:
        asyncio.run(chay())
        return None
    except Exception as e:  # noqa: BLE001
        return e


for fc in ("TMS", "DJVN"):
    for tool, ent in DUONG:
        n = "B %s %s" % (fc, tool)
        e = qua_planner(tool, ent, fc, None)
        check(n + ": request KHONG context (chua khai) -> ChuaKhaiNguoiHoi, 0 luot MES",
              CK is not None and isinstance(e, CK) and not CAP, (repr(e), tom(CAP)))
        e = qua_planner(tool, ent, fc, {"factoryCode": fc, "mesToken": USER})
        check(n + ": context mesToken -> co luot MES, MOI luot Bearer USER, dung host",
              CAP and all(c["auth"] == "Bearer " + USER and c["host"] == HOST[fc] for c in CAP), (repr(e), tom(CAP)))
        e = qua_planner(tool, ent, fc, {"factoryCode": fc})
        # B111: khong token -> CanDangNhapMes, 0 luot MES (truoc B111: moi luot token dich vu)
        check(n + ": context khong token -> CanDangNhapMes, 0 luot MES (B111)",
              type(e).__name__ == "CanDangNhapMes" and not CAP, (repr(e), tom(CAP)))
        for ten, v in (("NBSP giua", "ab cd"), ("zero-width", "​"), ("BOM tron", "﻿"), ("so", 7)):
            e = qua_planner(tool, ent, fc, {"factoryCode": fc, "mesToken": v})
            check(n + ": token hong (%s) -> TokenHong, 0 luot MES" % ten,
                  isinstance(e, mes_token.TokenHong) and not CAP, (repr(e), tom(CAP)))
        e = qua_planner(tool, ent, fc, {"factoryCode": fc}, dv="kiem_thu: eval bai54v3")
        check(n + ": khai dich_vu (Planner long trong: khong doi khai) -> MOI luot token dich vu",
              CAP and all(c["auth"] == "Bearer " + SVC for c in CAP), (repr(e), tom(CAP)))
        check(n + ": ra khoi Planner.execute -> het khai", chua_khai())

# ================================================================ C. dau-cuoi /analyze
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
    raise RuntimeError("bai54v3: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "bai54v3"}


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
API_KEY = os.environ["API_KEYS"]


def hoi(cau, locale, fc, ctx_them):
    reset_gw()
    ctx = {"locale": locale, "factoryCode": fc}
    ctx.update(ctx_them)
    # B111-t1: token do noi goi dat trong ctx_them; ctx_them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


CAU = [("sản lượng theo line %s hôm qua", "vi"), ("total loss quantity by line %s yesterday", "en"),
       ("%s 어제 라인별 생산량", "ko")]
for fc in ("TMS", "DJVN"):
    for mau, loc in CAU:
        cau = mau % fc
        n = "C %s | %s" % (loc, cau[:30])
        code, b = hoi(cau, loc, fc, {"mesToken": USER})
        # BAI 55: khong con POST /report (base URL chung) -> moi luot MES di dung host nha may
        check(n + ": token dung -> 200, co luot MES, MOI luot Bearer USER, dung host",
              code == 200 and CAP and all(c["auth"] == "Bearer " + USER and c["host"] == HOST[fc] for c in CAP),
              (code, tom(CAP)))
        for ten, v in (("NBSP giua", "ab cd"), ("zero-width", "hong​token"), ("BOM", "﻿")):
            code, b = hoi(cau, loc, fc, {"mesToken": v})
            check(n + ": token hong (%s) -> no_permission, 0 luot MES" % ten,
                  b.get("error") == "no_permission" and not CAP, (code, b.get("error"), tom(CAP)))
        code, b = hoi(cau, loc, fc, {})
        # B111: khong token -> 200 mes_login_required, 0 luot MES (truoc B111: moi luot token dich vu)
        check(n + ": khong token -> 200 mes_login_required, 0 luot MES (B111)",
              code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), tom(CAP)))
check("C xong cac yeu cau /analyze -> het khai (khong ro ri sang ngoai yeu cau)", chua_khai())

# ================================================================ D. rang buoc ma nguon
APP = os.path.join(CAY, "app")
dat, goi_gan, goi_nh = [], [], []
for dp, _, fs in os.walk(APP):
    for f in fs:
        if not f.endswith(".py"):
            continue
        p = os.path.join(dp, f)
        rel = os.path.relpath(p, CAY)
        s = open(p, encoding="utf-8").read()
        if rel != os.path.join("app", "adapters", "auth_plan.py"):
            if "_NGUOI_HOI" in s:
                dat.append(rel)
            if re.search(r"\b(gan|ha)_nguoi_hoi\(", s):
                goi_gan.append(rel)
        if re.search(r"\bnguoi_hoi\(", re.sub(r"\b(gan|ha)_nguoi_hoi\(", "", s)) and rel.endswith(("app.py", "planner.py")):
            goi_nh.append(rel)
check("D1 chi auth_plan cham _NGUOI_HOI", not dat, dat)
check("D2 chi auth_plan goi gan_/ha_nguoi_hoi (cua vao dung helper vao/ra)", not goi_gan, goi_gan)
check("D3 hai cua vao (app.py, planner.py) deu khai qua auth_plan.nguoi_hoi",
      sorted(goi_nh) == sorted([os.path.join("app", "app.py"), os.path.join("app", "planner", "planner.py")]), goi_nh)

# ================================================================ E. dot bien
AD = os.path.join("app", "adapters", "auth_plan.py")
PL = os.path.join("app", "planner", "planner.py")
DOT = [
    ("bo loi chua khai (lui im lang ve token dich vu)",
     [(AD, "        raise ChuaKhaiNguoiHoi()\n", "        return None\n")]),
    ("token cua plan xet TRUOC khai bao (ban chep thay cua vao)",
     [(AD, "    k = _NGUOI_HOI.get()\n    if k is None:\n", "    k = _NGUOI_HOI.get()\n"
           "    if k is None and mes_token.chon_token(_ung_vien(plan)) is None:\n")]),
    ("Planner.execute khong khai", [(PL, "with auth_plan.nguoi_hoi(ctx) if isinstance(ctx, dict) else contextlib.nullcontext():",
                                     "with contextlib.nullcontext():")]),
    ("long khong idempotent (cua trong ghi de)",
     [(AD, "    cur = _NGUOI_HOI.get()\n    if cur is not None:\n", "    cur = None\n    if cur is not None:\n")]),
    ("nguoi_hoi co token long trong dich_vu bi bo im lang",
     [(AD, '        if cur.nguon != "yeu_cau" and (tok is not None or hong):\n', "        if False:\n")]),
    ("QueryBuilder buoc computed nuot loi",
     [(PL, "                subplan = QueryBuilder().build(subplan)\n\n                rows = await",
       "                try:\n                    subplan = QueryBuilder().build(subplan)\n"
       "                except Exception:\n                    pass\n\n                rows = await")]),
    ("ontology buoc metric nuot loi",
     [(PL, "                    mdef = _load_ontology_metrics().get(str(step_metric)) or {}\n",
       "                    try:\n                        mdef = _load_ontology_metrics().get(str(step_metric)) or {}\n"
       "                    except Exception:\n                        mdef = {}\n")]),
    # BAI 54 v7: TokenHong ghi tren khai bao (_ghi) -> neo theo dong moi
    ("bo qua token hong cua ngu canh", [(AD, "    if k.hong:\n        raise _ghi(k, mes_token.TokenHong())\n", "")]),
    ("dich_vu duoc long trong yeu cau", [(AD, '    if cur is not None and cur.nguon == "yeu_cau":\n', "    if False:\n")]),
    ("nguoi_hoi khong ha khi loi", [(AD, "    t = gan_nguoi_hoi(context)\n    try:\n        yield\n    finally:\n        ha_nguoi_hoi(t)\n",
                                     "    t = gan_nguoi_hoi(context)\n    yield\n    ha_nguoi_hoi(t)\n")]),
    ("cua vao /analyze khong khai", [(os.path.join("app", "app.py"), "with _auth_plan_nh.nguoi_hoi(_ctx_nh):",
                                      "with _auth_plan_nh.dich_vu('dot bien'):")]),
]
if not CON:
    for ten, sua in DOT:
        d = tempfile.mkdtemp(prefix="sun_bai54v3_")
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
                check("E neo dot bien '%s' con trong ma" % ten, False)
                continue
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v3.py")], cwd=dst,
                               env={**os.environ, "BAI54V3_CAY": dst}, capture_output=True, timeout=900)
            check("E dot bien '%s' -> HONG (ma thoat %d)" % (ten, r.returncode), r.returncode != 0)
        finally:
            shutil.rmtree(d)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
