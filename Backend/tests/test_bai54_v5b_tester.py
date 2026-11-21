"""BAI 54 vong 5 (TESTER, 24/10): cham lai "ai hoi chi tu khai bao" sau coder v5 (40f661bf).

  E  e2e cau chat -> /analyze -> MES gia ghi header: OEE (vi/en/ko) / kho (vi/en) / cung ung (vi/en) x TMS, DJVN:
     token A -> moi luot A dung host; B ngay sau A -> chi B; hong -> 200 no_permission (KHONG 500), 0 luot.
  F  fuzz token la (list, so, "Bearer", ZWSP, NUL, surrogate le, 5000 ky tu...) qua /analyze: khong 500, khong lo token.
  X  loi khai bao lot toi handler ngoai cung cua /analyze: TokenHong phai ra no_permission nhu duong planner (khong
     500); chua khai / tron (loi cua MA) la 500 internal_error co dinh, khong lo chi tiet.
  H  4 handler duong kho (oee _load_dw / _load_dw_oee, mes_api_adapter _defect_from_dw / _po_from_dw): loi khai bao
     tu _dw_checked phai noi len (khong lui duong API im lang).
  G  cho cung loai: planner._learn_line_names_if_needed va app tra-kho lan 2 khong duoc nuot loi khai bao.
  Q  quet AST: execute(...) trong try co except rong ma khong de LOI_KHAI_BAO noi len (ngoai le co ten: _warm);
     hang "Authorization" chi o auth_plan (+ ngoai le co ten); tham so token chi lam kenh kiem.
  M  dot bien (ban chep trong mkdtemp): san pham + neo cua bo nay.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v5_tester.py     (BAI54V5BT_LOC=<chu> chi chay dot bien khop)
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import ast
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V5BT_CAY") or BACKEND
CON = bool(os.environ.get("BAI54V5BT_CAY"))

A = "NGUOIA-gia-b54v5t-q1w2e3r4t5"
B = "NGUOIB-gia-b54v5t-y6u7i8o9p0"
SVC = "DICHVU-gia-b54v5t-a9s8d7f6g5"
DECOY = "MOI-TRONG-PLAN-gia-b54v5t-zzzz"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b54v5t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b54v5t:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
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
    return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                              "totalElements": 1}})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from app.adapters import auth_plan, dw_reader, mes_gateway, mes_token, oee_service, supply_service, wh_service  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402

CK = auth_plan.ChuaKhaiNguoiHoi
TRON = auth_plan.TronNguoiHoi
HONG = mes_token.TokenHong
BA, BB, BS, BD = "Bearer " + A, "Bearer " + B, "Bearer " + SVC, "Bearer " + DECOY


def reset(giu_cache=False):
    CAP.clear()
    if not giu_cache:
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()


def auths():
    return [c["auth"] for c in CAP]


def chay(coro_fn, khai):
    """khai: ("chua",) | ("yeu_cau", ctx) | ("dich_vu",) — TUONG MINH, khong doc frame."""
    async def _g():
        if khai[0] == "chua":
            return await coro_fn()
        if khai[0] == "dich_vu":
            with auth_plan.dich_vu("kiem_thu: test_bai54_v5_tester"):
                return await coro_fn()
        with auth_plan.nguoi_hoi(khai[1]):
            return await coro_fn()
    try:
        return asyncio.run(_g()), None
    except Exception as e:  # noqa: BLE001
        return None, e


# ======================================================================= E. e2e /analyze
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
    raise RuntimeError("b54v5t: khong Groq")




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

PLANS = {"oee": [], "wh": [], "supply": []}


def _spy(mod, getter, ten):
    svc = getattr(mod, getter)()
    goc = type(svc).execute

    async def ex(self, plan):
        PLANS[ten].append(copy.deepcopy(plan))
        return await goc(self, plan)
    type(svc).execute = ex


_spy(oee_service, "get_oee_service", "oee")
_spy(wh_service, "get_wh_service", "wh")
_spy(supply_service, "get_supply_service", "supply")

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


# (dich vu, cau, locale, duong dan MES chung to dung dich vu do)
DV = {
    "OEE": [("OEE theo line {fc} hôm qua", "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko")],
    "WH": [("nhập kho hôm qua", "vi"), ("xuất kho hôm qua", "vi"), ("goods receipt yesterday {fc}", "en"),
           ("incoming goods receipt list yesterday", "en")],
    "SUPPLY": [("tồn kho hiện tại", "vi"), ("cân đối vật tư tuần này", "vi"), ("inventory by line now", "en")],
}
DAU = {"OEE": ("/production/search-v2",), "WH": ("/gr/purchase/search", "/gi/shipping/search"),
       "SUPPLY": ("/line-stock-report/search", "/demand/detail/search-v2")}


def co_dau(dv):
    return any(c["path"].endswith(DAU[dv]) for c in CAP)



# ======================================================================= E. e2e (rut gon so voi v4_tester)
DV5 = {
    "OEE": [("OEE theo line {fc} hôm qua", "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko")],
    "WH": [("nhập kho hôm qua", "vi"), ("goods receipt yesterday {fc}", "en")],
    "SUPPLY": [("tồn kho hiện tại", "vi"), ("inventory by line now", "en")],
}

# ======================================================================= E. ma tran hanh vi /analyze qua duong that
# MES gia: che do 401 (token dich vu bi MES tu choi) bat bang co.
MODE = {"401": False}


async def _handler2(req):
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    if MODE["401"] and req.headers.get("authorization") == BS:
        return httpx.Response(401, json={"statusCode": 401, "message": "unauthorized_invalid_token"})
    return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                              "totalElements": 1}})


httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler2)})

CAU = {
    "TMS": [("OEE theo line TMS hôm qua", "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko"),
            ("nhập kho hôm qua", "vi"), ("goods receipt yesterday TMS", "en"),
            ("tồn kho hiện tại", "vi"), ("inventory by line now", "en"), ("sản lượng theo line TMS hôm qua", "vi"),
            ("lỗi tháng này theo line", "vi")],
    "DJVN": [("OEE theo line DJVN hôm qua", "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko"),
             ("nhập kho hôm qua", "vi"), ("goods receipt yesterday DJVN", "en"),
             ("tồn kho hiện tại", "vi"), ("inventory by line now", "en"), ("sản lượng theo line DJVN hôm qua", "vi"),
             ("lỗi tháng này theo line", "vi")],
}
HONG3 = ["x​y", "a b", "tok\nen"]
CAU_KO = lambda s: any("가" <= ch <= "힣" for ch in s)  # noqa: E731

for fc, ds in CAU.items():
    for cau, loc in ds:
        n = "E1 %s %s | %s" % (fc, loc, cau[:24])
        for khoa in ("mesToken", "externalApiToken"):
            for h in HONG3:
                reset()
                code, b = hoi(cau, loc, fc, {khoa: h})
                txt = json.dumps(b, ensure_ascii=False)
                ok_ngon = (CAU_KO(b.get("chat_text", "")) if loc == "ko" else True)
                check(n + ": %s hong %r -> 200 no_permission, 0 luot, khong lo, khong ly do noi bo" % (khoa, h[:5]),
                      code == 200 and b.get("error") == "no_permission" and not CAP and "token_hong" not in txt
                      and "error_ly_do" not in b and h not in txt and ok_ngon,
                      (code, b.get("error"), len(CAP), b.get("chat_text", "")[:60]))
        reset()
        code, b = hoi(cau, loc, fc, {"mesToken": A})
        check(n + ": token A hop le -> 200, khong loi, MES nhan dung A (hoac khong luot nao), khong B/dich vu",
              code == 200 and not b.get("error") and all(c["auth"] == BA for c in CAP), (code, b.get("error"), set(auths())))
        # khong gui token + MES tu choi token tich hop -> mes_unauthorized
        reset()
        MODE["401"] = True
        try:
            code, b = hoi(cau, loc, fc, {})
        finally:
            MODE["401"] = False
        # B111: khong gui token -> mes_login_required, 0 luot MES (truoc B111: chay bang token tich hop/dich vu)
        check(n + ": khong gui token -> 200 mes_login_required, 0 luot MES (B111, khong token tich hop)",
              code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), len(CAP)))
        # token ""/khoang trang = khong gui -> can dang nhap MES (B111), KHONG no_permission
        reset()
        code, b = hoi(cau, loc, fc, {"mesToken": "   "})
        check(n + ": mesToken khoang trang = khong gui -> mes_login_required, 0 luot, khong no_permission",
              code == 200 and b.get("error") == "mes_login_required" and not CAP, (code, b.get("error"), len(CAP)))

# ======================================================================= I. tiem loi khai bao tai TUNG lan doc khai bao
# Moi cho doc khai bao qua auth_plan.token_nguoi_hoi. Dem so lan doc o mot cau, roi lan luot cho lan thu k nem
# loi (ChuaKhai / Tron / TokenHong): moi k, /analyze phai ra dung nhanh. Cho nao nuot loi (except rong, gather,
# thread, tao task) se lo ra: 200 co du lieu / khong loi thay vi nhanh dung.
goc_tn = auth_plan.token_nguoi_hoi
DEM = {"n": 0, "k": 0, "exc": None, "da_nem": False}


def _tn():
    DEM["n"] += 1
    if DEM["k"] and DEM["n"] == DEM["k"]:
        DEM["da_nem"] = True
        raise DEM["exc"]
    return goc_tn()


auth_plan.token_nguoi_hoi = _tn
CAU_I = [("OEE theo line TMS hôm qua", "vi", "TMS"), ("sản lượng theo line TMS hôm qua", "vi", "TMS"),
         ("nhập kho hôm qua", "vi", "TMS"), ("tồn kho hiện tại", "vi", "TMS"), ("lỗi tháng này theo line", "vi", "TMS"),
         ("máy MC-01 hôm qua chạy thế nào", "vi", "TMS"), ("cân đối vật tư tuần này", "vi", "TMS"),
         ("OEE by line yesterday", "en", "DJVN"), ("어제 OEE 라인별", "ko", "DJVN"), ("inventory by line now", "en", "DJVN")]
SO_LAN = {}
for cau, loc, fc in CAU_I:
    DEM.update(n=0, k=0, exc=None)
    reset()
    hoi(cau, loc, fc, {"mesToken": A})
    SO_LAN[cau] = DEM["n"]
    check("I dem: %r doc khai bao >= 1 lan" % cau[:20], DEM["n"] >= 1, DEM["n"])


def _mong(ten, gui_token):
    if ten == "TokenHong":
        return "no_permission" if gui_token else "mes_unauthorized"
    return "internal_error"


for cau, loc, fc in CAU_I:
    for ten, mk in (("ChuaKhai", lambda: CK()), ("Tron", lambda: TRON("x")), ("TokenHong", lambda: HONG())):
        for gui in (True, False):
            if ten != "TokenHong" and not gui:
                continue
            nho = 0
            for k in range(1, SO_LAN[cau] + 1):
                DEM.update(n=0, k=k, exc=mk(), da_nem=False)
                reset()
                code, b = hoi(cau, loc, fc, {"mesToken": A} if gui else {})
                if not DEM["da_nem"]:
                    continue  # lan doc thu k khong xay ra trong lan chay nay (duong re nhanh)
                mong = _mong(ten, gui)
                ok = (b.get("error") == mong) and ((code == 500) == (mong == "internal_error"))
                if not ok:
                    nho += 1
                check("I %s k=%d/%d %s %s: nem %s (%s) -> %s, khong nuot" % (fc, k, SO_LAN[cau], loc, cau[:18], ten,
                                                                          "co token" if gui else "dich vu", mong),
                      ok, (code, b.get("error"), (b.get("chat_text") or "")[:50]))
DEM.update(k=0, exc=None)
auth_plan.token_nguoi_hoi = goc_tn


# ======================================================================= R. luat AST co lo khong? (nap lai r1..r6 cua test_bai54_v5)
_src_v5 = open(os.path.join(BACKEND, "tests", "test_bai54_v5.py"), encoding="utf-8").read()
_a = _src_v5.index("# ======================================================================= R. ratchet AST")
_b = _src_v5.index("NGUON = doc_cay(CAY)")
exec(compile(_src_v5[_a:_b], "test_bai54_v5.py(R)", "exec"))
NG = doc_cay(CAY)


def _x(fn, rel="app/adapters/x.py"):
    return lambda s: [t for t in fn(dict(NG, **{rel: s})) if t.startswith(rel)]


r1x, r2x, r3x, r4x, r6x = _x(r1), _x(r2), _x(r3), _x(r4), _x(r6)
TRY_EX = "class P:\n    async def f(self, x):\n        %s\n        try:\n            await %s\n        except Exception:\n            pass\n"
# (ten, luat, ma, bat_buoc): bat_buoc=True -> luat PHAI bat (hinh dung trong thuc te / dung de tai hien de bai);
# False -> ghi nhan lo (SAI nhe, mot dong rieng) vi hinh hiem trong ma that nhung luat tuyen bo "khong sot".
LO = [
    # --- ratchet E (R1/R2/R3): dang lach de bai neu ten
    ("R1 dict(Authorization=...)", r1x, "def f(t):\n    return dict(Authorization='Bearer ' + t)\n"),
    ("R1 h.update(Authorization=...)", r1x, "def f(h, t):\n    h.update(Authorization=t)\n"),
    ("R1 h.update({'Authorization': ...})", r1x, "def f(h, t):\n    h.update({'Authorization': t})\n"),
    ("R1 h.setdefault('Authorization', ...)", r1x, "def f(h, t):\n    h.setdefault('Authorization', t)\n"),
    ("R1 khoa viet hoa AUTHORIZATION", r1x, "def f(t):\n    return {'AUTHORIZATION': t}\n"),
    ("R1 f-string Bearer", r1x, "def f(t):\n    return f'Bearer {t}'\n"),
    ("R1 'Bearer %s' % t", r1x, "def f(t):\n    return 'Bearer %s' % t\n"),
    ("R2 bearer as b", r2x, "from app.adapters.mes_token import bearer as b\n"),
    ("R2 from mes_token import *", r2x, "from app.adapters.mes_token import *\n"),
    ("R2 from auth_plan import *", r2x, "from app.adapters.auth_plan import *\n"),
    ("R2 import mes_token as mt roi mt.bearer(...)", r2x, "import app.adapters.mes_token as mt\ndef f(a, b):\n    return mt.bearer(a, b)\n"),
    ("R2 from app.adapters import mes_token roi mes_token.bearer(...)", r2x,
     "from app.adapters import mes_token\ndef f(a, b):\n    return mes_token.bearer(a, b)\n"),
    ("R2 getattr(mes_token, 'bear'+'er')", r2x,
     "from app.adapters import mes_token\ndef f(a, b):\n    return getattr(mes_token, 'bear' + 'er')(a, b)\n"),
    ("R1 khoa ghep 'Auth'+'orization'", r1x, "def f(t):\n    return {'Auth' + 'orization': t}\n"),
    ("R1 'Bearer' + ' ' + t", r1x, "def f(t):\n    return 'Bearer' + ' ' + t\n"),
    ("R3 pick_user_token qua mes_token.pick_user_token", r3x,
     "from app.adapters import mes_token\ndef f(c):\n    return mes_token.pick_user_token(c)\n"),
    ("R3 getattr(mes_token, 'pick_user_token')", r3x,
     "from app.adapters import mes_token\ndef f(c):\n    return getattr(mes_token, 'pick_user_token')(c)\n"),
    # --- R6
    ("R6 alias import TokenHong as _T", r6x, "def f(e):\n    from app.adapters.mes_token import TokenHong as _T\n    return isinstance(e, _T)\n"),
    ("R6 from mes_token import * roi dung TokenHong", r6x, "from app.adapters.mes_token import *\ndef f(e):\n    return isinstance(e, TokenHong)\n"),
    ("R6 getattr(m, 'Token'+'Hong')", r6x, "def f(e, m):\n    return isinstance(e, getattr(m, 'Token' + 'Hong'))\n"),
    ("R6 type(e).__name__ == 'TokenHong'", r6x, "def f(e):\n    return type(e).__name__ == 'TokenHong'\n"),
    ("R6 lop con cua TokenHong qua mro", r6x, "def f(e):\n    return any(c.__name__.startswith('Token') for c in type(e).__mro__)\n"),
    ("R6 bat LOI_KHAI_BAO roi return", r6x,
     "def f():\n    try:\n        g()\n    except auth_plan.LOI_KHAI_BAO:\n        return 1\n"),
    ("R6 bat ChuaKhaiNguoiHoi roi pass", r6x,
     "def f():\n    try:\n        g()\n    except auth_plan.ChuaKhaiNguoiHoi:\n        pass\n"),
    ("R6 except Exception + isinstance(e, ChuaKhai...) tra loi (chu thu hai ngoai ham chung)", r6x,
     "def f():\n    try:\n        g()\n    except Exception as e:\n        if isinstance(e, auth_plan.ChuaKhaiNguoiHoi):\n            return {'error': 'x'}\n        raise\n"),
    ("R6 goi ham chung qua getattr", r6x, "async def f(m, e):\n    return await getattr(m, '_tra_loi_loi_khai_bao')(e)\n"),
    # --- R4: hinh chuan (phai bat)
    ("R4 except Exception quanh token_nguoi_hoi", r4x,
     "from app.adapters import auth_plan\ndef f():\n    try:\n        auth_plan.token_nguoi_hoi()\n    except Exception:\n        pass\n"),
    ("R4 except Exception quanh obj.execute", r4x, TRY_EX % ("pass", "x.execute({})")),
    ("R4 except MesAuthError quanh obj.execute", r4x,
     "class P:\n    async def f(self, x):\n        try:\n            await x.execute({})\n        except MesAuthError:\n            return None\n"),
    # --- R4: goi gian tiep (luat tuyen bo xap xi TREN)
    ("R4 fn = x.execute; await fn()", r4x, TRY_EX % ("fn = x.execute", "fn({})")),
    ("R4 getattr(x, 'execute')()", r4x, TRY_EX % ("pass", "getattr(x, 'execute')({})")),
    ("R4 functools.partial(self.a.execute)()", r4x, "import functools\n" + TRY_EX % ("pass", "functools.partial(self.a.execute, {})()")),
    ("R4 lambda dat ngoai try", r4x, TRY_EX % ("g = lambda: x.execute({})", "g()")),
    ("R4 dict dispatch T[k]()", r4x, TRY_EX % ("T = {'a': self.a.execute}", "T['a']({})")),
    ("R4 asyncio.to_thread(self.svc.execute)", r4x, "import asyncio\n" + TRY_EX % ("pass", "asyncio.to_thread(self.svc.execute, {})")),
    ("R4 getattr(auth_plan, 'token_nguoi_hoi')()", r4x,
     "from app.adapters import auth_plan\ndef f():\n    try:\n        getattr(auth_plan, 'token_nguoi_hoi')()\n    except Exception:\n        pass\n"),
    ("R4 bien cap module lay = auth_plan.token_nguoi_hoi", r4x,
     "from app.adapters import auth_plan\nlay = auth_plan.token_nguoi_hoi\ndef f():\n    try:\n        lay()\n    except Exception:\n        pass\n"),
    # --- R4: hinh nuot khac (khong phai except)
    ("R4 handler: if isinstance(e, LOI_KHAI_BAO): return None", r4x,
     "from app.adapters import auth_plan\ndef f():\n    try:\n        auth_plan.token_nguoi_hoi()\n    except Exception as e:\n"
     "        if isinstance(e, auth_plan.LOI_KHAI_BAO):\n            return None\n        raise\n"),
    ("R4 contextlib.suppress(Exception)", r4x,
     "import contextlib\nfrom app.adapters import auth_plan\ndef f():\n    with contextlib.suppress(Exception):\n        auth_plan.token_nguoi_hoi()\n"),
    ("R4 asyncio.gather(..., return_exceptions=True)", r4x,
     "import asyncio\nfrom app.adapters import auth_plan\nasync def f(x):\n    return await asyncio.gather(x.execute({}), return_exceptions=True)\n"),
    ("R4 finally: return", r4x,
     "from app.adapters import auth_plan\ndef f():\n    try:\n        auth_plan.token_nguoi_hoi()\n    finally:\n        return None\n"),
]
# Hinh thuc te / ghi nhan: phai bat. Hinh gian tiep + nuot khac: ghi nhan "lo" (cung la SAI, nhung gom thanh nhom).
# LO_GHI_NHAN: lo da do duoc o cay 037e8fd4 (24 hinh gian tiep / ghep chuoi / nuot khong qua except). KHONG CHAN (khong co
# cho nao trong app/ dung cac hinh nay - xem RQ ben duoi + quet dong I/D), nhung PHAI duoc ghi lai: neu coder vá lo thi hinh
# do chuyen sang bat buoc (xoa khoi tap nay) va bo nay giu no dung tu do.
# BAI 54 v5c (coder): 14/24 hinh nay luat tinh (danh tu: import * / bearer / pick_user_token / TokenHong / ham chung /
# suppress / return_exceptions / chuoi ghep / nhanh isinstance) da bat -> xoa khoi tap, thanh bat buoc. 10 hinh con lai la
# goi GIAN TIEP: luat chu khong hua bat nua (luat tinh = bao dong som). Bao dam cho chung la QUET DONG
# tests/test_bai54_quet_dong.py (boc tai chinh ham doc khai bao -> moi tham chieu deu qua moc); moi hinh tro toi MOT dot bien
# cung hinh trong bo do (BAI54QD_DOT=1, moi dot bien phai DO). Kiem o day: ten dot bien phai co that trong bo quet dong.
QUET_DONG = {
    "R6 lop con cua TokenHong qua mro": "D8",
    "R4 fn = x.execute; await fn()": "D2", "R4 getattr(x, 'execute')()": "M3",
    "R4 functools.partial(self.a.execute)()": "D1", "R4 lambda dat ngoai try": "D2", "R4 dict dispatch T[k]()": "D9",
    "R4 asyncio.to_thread(self.svc.execute)": "D5", "R4 getattr(auth_plan, 'token_nguoi_hoi')()": "M3",
    "R4 bien cap module lay = auth_plan.token_nguoi_hoi": "D10", "R4 finally: return": "D4",
}
LO_GHI_NHAN = set(QUET_DONG)
_src_qd = open(os.path.join(BACKEND, "tests", "test_bai54_quet_dong.py"), encoding="utf-8").read()
LO_THUC = []
for ten, fn, ma in ([] if os.environ.get('BAI54V5BT_SKIP_LO') else LO):
    bat = bool(fn(ma))
    if ten in LO_GHI_NHAN:
        if not bat:
            LO_THUC.append(ten)
            check("QD %s: luat tinh khong bat -> bat boi quet dong (dot bien %s co trong test_bai54_quet_dong)" % (
                ten, QUET_DONG[ten]), ('    ("%s ' % QUET_DONG[ten]) in _src_qd)
        else:
            check("RLO %s: DA duoc bat (xoa khoi LO_GHI_NHAN de giu bat buoc)" % ten, False)
    else:
        check("RLO %s -> luat bat" % ten, bat, ma[:120].replace("\n", "\\n"))
if LO_THUC:
    print("GHI NHAN: %d hinh goi gian tiep luat tinh khong bat; bao dam boi quet dong" % len(LO_THUC))

# Cung loai trong ma that: khong co hinh nuot ma luat khong thay (suppress / return_exceptions / isinstance->return)
_hinh = []
for rel, s in NG.items():
    for n in ast.walk(ast.parse(s)):
        if isinstance(n, ast.keyword) and n.arg == "return_exceptions":
            _hinh.append("%s:%d return_exceptions" % (rel, n.value.lineno))
        if isinstance(n, ast.Call) and _ten(n.func) == "suppress":
            _hinh.append("%s:%d suppress" % (rel, n.lineno))
        if isinstance(n, ast.If) and any(_ten(x) in ("LOI_KHAI_BAO", "TokenHong", "ChuaKhaiNguoiHoi", "TronNguoiHoi")
                                         for x in ast.walk(n.test)) and rel != "app/app.py" \
                and any(isinstance(x, ast.Return) for x in n.body):
            _hinh.append("%s:%d if isinstance(.., loi khai bao): return" % (rel, n.lineno))
check("RQ ma that khong co suppress / return_exceptions / rẽ nhánh loi khai bao roi return ngoai app.py", not _hinh, _hinh)


# ======================================================================= D. cung sweep khi doc kho BAT (token_ok + doc kho chay song song)
# dw_reader.enabled() doc env luc goi; _read_dw thay bang ham tra None (khong cham kho that / DB nao).
os.environ["DW_READ_ENABLED"] = "1"


async def _rd_none(*a, **k):
    return None


supply_service.SupplyService._read_dw = staticmethod(_rd_none)
auth_plan.token_nguoi_hoi = _tn
CAU_D = [("tồn kho hiện tại", "vi", "TMS"), ("tồn kho tháng 9/2026", "vi", "TMS"), ("inventory by line September 2026", "en", "DJVN"),
         ("cân đối vật tư tháng 9/2026", "vi", "TMS")]
for cau, loc, fc in CAU_D:
    DEM.update(n=0, k=0, exc=None)
    reset()
    hoi(cau, loc, fc, {"mesToken": A})
    SO_LAN[cau + "#dw"] = DEM["n"]
    for ten, mk in (("ChuaKhai", lambda: CK()), ("Tron", lambda: TRON("x")), ("TokenHong", lambda: HONG())):
        for k in range(1, SO_LAN[cau + "#dw"] + 1):
            DEM.update(n=0, k=k, exc=mk(), da_nem=False)
            reset()
            code, b = hoi(cau, loc, fc, {"mesToken": A})
            if not DEM["da_nem"]:
                continue
            mong = _mong(ten, True)
            check("D %s k=%d/%d %s %s (kho bat): nem %s -> %s" % (fc, k, SO_LAN[cau + "#dw"], loc, cau[:16], ten, mong),
                  b.get("error") == mong and ((code == 500) == (mong == "internal_error")), (code, b.get("error")))
DEM.update(k=0, exc=None)
auth_plan.token_nguoi_hoi = goc_tn
os.environ["DW_READ_ENABLED"] = "0"

# ======================================================================= T. helper test (muc 5): khong con ban chep / doc frame
TD = os.path.join(BACKEND, "tests")
_bi_cam = ("cr_frame", "f_locals", "f_back", "_getframe", "currentframe", "inspect.stack", "gi_frame", "ag_frame")
# Named exception (E932, one file only): test_e910_day_start_is_set.py:231 reads frame.f_locals inside a
# sys.settrace tracer for giai_khung, because the E910 except-branch day_start tuple is invisible in the
# return value (see that file's place-3b note; E910 was GS-approved). It does not infer a declaration
# from a caller frame, so only its Attribute reads are exempt; the _khai_theo_loi_goi ban still applies.
_NGOAI_LE_DOC_FRAME = {"test_e910_day_start_is_set.py"}
_vp = []
for f in sorted(os.listdir(TD)):
    if f.endswith(".py") and f not in ("test_bai54_v5.py", "test_bai54_v5b_tester.py"):
        t = open(os.path.join(TD, f), encoding="utf-8").read()
        try:
            tree = ast.parse(t)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and n.attr in _bi_cam and f != "test_bai54_v4_tester.py" and f not in _NGOAI_LE_DOC_FRAME:
                _vp.append("%s:%d %s" % (f, n.lineno, n.attr))
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "_khai_theo_loi_goi":
                _vp.append("%s:%d def _khai_theo_loi_goi" % (f, n.lineno))
check("T khong test nao doc frame (cr_frame / f_locals / f_back / _getframe...) hay dinh nghia _khai_theo_loi_goi", not _vp, _vp[:10])
_ka = ast.parse(open(os.path.join(TD, "_khai_auth.py"), encoding="utf-8").read())
check("T tests/_khai_auth.py chi co MOT chay_khai, khong doc frame",
      sum(1 for n in ast.walk(_ka) if isinstance(n, ast.FunctionDef) and n.name == "chay_khai") == 1
      and not any(isinstance(n, ast.Attribute) and n.attr in _bi_cam for n in ast.walk(_ka)))
# helper khai tuong minh: token=None khong lay token tu dau khac
import importlib  # noqa: E402
sys.path.insert(0, TD)
_kh = importlib.import_module("_khai_auth")


async def _doc():
    return auth_plan.token_nguoi_hoi()


check("T chay_khai(token=A) -> doc ra A", _kh.chay_khai(_doc, token=A) == A)
check("T chay_khai(token=None) -> dich vu (None), khong suy tu noi khac", _kh.chay_khai(_doc, token=None) is None)
try:
    _kh.chay_khai(_doc, token="a b")
    check("T chay_khai(token hong) -> TokenHong", False)
except HONG:
    check("T chay_khai(token hong) -> TokenHong", True)
try:
    asyncio.run(_doc())
    check("T goi khong khai -> ChuaKhai", False)
except CK:
    check("T goi khong khai -> ChuaKhai", True)

# ======================================================================= P. tham so token KHONG thang khai bao (de M10 do)
def _kha(ctx, fn):
    with auth_plan.nguoi_hoi(ctx):
        return fn()


def _ket(fn):
    try:
        return fn(), None
    except Exception as e:  # noqa: BLE001
        return None, e


r_, e_ = _ket(lambda: _kha({"mesToken": A}, lambda: auth_plan.authorization(SVC, B)))
check("P khai A, authorization(svc, token=B) -> TronNguoiHoi (tham so khac khai bao)", isinstance(e_, TRON), (r_, e_))
r_, e_ = _ket(lambda: _kha({"mesToken": A}, lambda: auth_plan.authorization(SVC, "Bearer " + A)))
check("P khai A, authorization(svc, token=A) -> Bearer A", r_ == BA and e_ is None, (r_, e_))
r_, e_ = _ket(lambda: _kha({"mesToken": A}, lambda: auth_plan.authorization(SVC, None)))
check("P khai A, authorization(svc, token=None) -> Bearer A (khong lui ve dich vu)", r_ == BA and e_ is None, (r_, e_))
r_, e_ = _ket(lambda: _kha({"mesToken": "a b"}, lambda: auth_plan.authorization(SVC, A)))
check("P khai hong, authorization(svc, token=A) -> TokenHong (khong dung A)", isinstance(e_, HONG), (r_, e_))
r_, e_ = _ket(lambda: _kha({}, lambda: auth_plan.authorization(SVC, B)))
# B111: khai khong token -> CanDangNhapMes (khong con che do dich vu tren luot hoi)
check("P khai khong token, token=B -> CanDangNhapMes (B111)", type(e_).__name__ == "CanDangNhapMes", (r_, e_))
for ten_, svc_ in (("oee", oee_service.get_oee_service()), ("wh", wh_service.get_wh_service()),
                   ("supply", supply_service.get_supply_service())):
    r_, e_ = _ket(lambda: _kha({"mesToken": A}, lambda: svc_._headers("/p", B)))
    check("P %s._headers(path, token=B) duoi khai A -> TronNguoiHoi" % ten_, isinstance(e_, TRON), (r_, e_))
    r_, e_ = _ket(lambda: _kha({"mesToken": A}, lambda: svc_._headers("/p")["Authorization"]))
    check("P %s._headers(path) duoi khai A -> Bearer A" % ten_, r_ == BA and e_ is None, (r_, e_))
    r_, e_ = _ket(lambda: _kha({}, lambda: svc_._headers("/p")["Authorization"]))
    check("P %s._headers(path) duoi khai khong token -> CanDangNhapMes (B111)" % ten_,
          r_ is None and type(e_).__name__ == "CanDangNhapMes", (r_, e_))

# ======================================================================= M. dot bien san pham (chay SAU commit; BAI54V5BT_DOT=1)
APP = "app/app.py"
OEE_H = '            "Authorization": auth_plan.authorization(self._token, token),  # BAI 54 v4: MOT ham dung header\n'
DOT = [
    ("M1 TokenHong co token nguoi hoi -> mes_unauthorized (sai nhanh)", "e2e",
     [(APP, "    if isinstance(e, _mt.TokenHong) and not _auth_plan.nguoi_hoi_gui_token():\n",
       "    if isinstance(e, _mt.TokenHong):\n")]),
    ("M2 ChuaKhai/Tron di vao nhanh no_permission", "e2e",
     [(APP, "    if not isinstance(e, _mt.TokenHong):\n        _log_scrubbed_exception(\"ERROR in /analyze (loi khai bao)\"",
       "    if False:\n        _log_scrubbed_exception(\"ERROR in /analyze (loi khai bao)\"")]),
    ("M3 nuot GIAN TIEP (getattr + except Exception) o oee._headers: R4 co lo, duoi dong phai bat", "e2e",
     [("app/adapters/oee_service.py", OEE_H,
       '            "Authorization": _ghop_b54(self._token, token),\n'),
      ("app/adapters/oee_service.py", "class OeeService",
       "def _ghop_b54(a, b):\n    try:\n        return getattr(auth_plan, 'authorization')(a, b)\n    except Exception:\n        return 'Bearer '\n\n\nclass OeeService")]),
    ("M4 planner._attach_real_oee nuot loi khai bao (return response)", "e2e",
     [("app/planner/planner.py", "        except _auth_plan.LOI_KHAI_BAO:\n            raise  # BAI 54 v4: chua khai / tron quyen",
       "        except _auth_plan.LOI_KHAI_BAO:\n            return response  # BAI 54 v4: chua khai / tron quyen")]),
    ("M5 bo re-raise tang DB (history.record_exchange): R4 phai do", "v5",
     [("app/history.py", "    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot\n        raise\n    except Exception as e:  # lich su hong KHONG",
       "    except Exception as e:  # lich su hong KHONG")]),
    ("M6 import bearer as _b o supply_service: R2 phai do", "v5",
     [("app/adapters/supply_service.py", "\nlogger = logging.getLogger(__name__)\n",
       "\nfrom app.adapters.mes_token import bearer as _b_b54\nlogger = logging.getLogger(__name__)\n")]),
    ("M7 **dict(Authorization=...) o oee._headers: R1 phai do", "v5",
     [("app/adapters/oee_service.py", OEE_H,
       '            **dict(Authorization=auth_plan.authorization(self._token, token)),\n')]),
    ("M8 import TokenHong as _TH o supply_service: R6 phai do", "v5",
     [("app/adapters/supply_service.py", "\nlogger = logging.getLogger(__name__)\n",
       "\nfrom app.adapters.mes_token import TokenHong as _TH_b54\nlogger = logging.getLogger(__name__)\n")]),
    ("M9 handler ngoai cung: ChuaKhai tra 200 rong", "e2e",
     [(APP, "            _da = _l.get(\"_da_luu_cau\")\n            return await _tra_loi_loi_khai_bao(",
       "            _da = _l.get(\"_da_luu_cau\")\n            if isinstance(e, _auth_plan.ChuaKhaiNguoiHoi):\n                return JSONResponse(content={\"chat_text\": \"\", \"planner_result\": {\"data\": [], \"count\": 0}})\n            return await _tra_loi_loi_khai_bao(")]),
    ("M10 tham so token thang khai bao (auth_plan.authorization)", "e2e",
     [("app/adapters/auth_plan.py",
       "    tok = token_nguoi_hoi()\n    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n        raise TronNguoiHoi(\"token tham so khac nguoi hoi da khai\")\n",
       "    tok = token_nguoi_hoi() if mes_token.rong(token) else mes_token.clean(token)\n")]),
    ("M11 gate: nguoi_hoi_gui_token luon True (che do dich vu cung ra no_permission)", "e2e",
     [("app/adapters/auth_plan.py", "    return bool(k is not None and k.nguon == \"yeu_cau\" and (k.hong or k.token))",
       "    return True")]),
]
if os.environ.get("BAI54V5BT_DOT") and not CON:
    goc = set(SAI_TEN)
    loc = os.environ.get("BAI54V5BT_LOC")
    for ten, loai, sua in DOT:
        if loc and loc not in ten:
            continue
        d = tempfile.mkdtemp(prefix="sun_b54v5bt_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            neo = True
            for f, cu, moi in sua:
                pf = os.path.join(dst, f)
                s_ = open(pf, encoding="utf-8").read()
                if s_.count(cu) != 1:
                    neo = False
                    check("%s: neo con trong ma (%s, %d lan)" % (ten, f, s_.count(cu)), False)
                    break
                open(pf, "w", encoding="utf-8").write(s_.replace(cu, moi, 1))
            if not neo:
                continue
            lenh = ([sys.executable, os.path.join(dst, "tests", "test_bai54_v5b_tester.py")] if loai == "e2e"
                    else [sys.executable, os.path.join(dst, "tests", "test_bai54_v5.py")])
            env = {**os.environ, "BAI54V5BT_CAY": dst, "BAI54V5BT_SKIP_LO": "1", "BAI54V5_CAY": dst}
            try:
                r = subprocess.run(lenh, cwd=dst, env=env, capture_output=True, timeout=1200)
            except subprocess.TimeoutExpired:
                check("%s: khong treo (>1200 s)" % ten, False)
                continue
            out = r.stdout.decode("utf-8", "replace")
            sai = [l for l in out.splitlines() if l.startswith("SAI ")]
            check("%s -> DO (%d ca SAI, phai >= 1)" % (ten, len(sai)), len(sai) >= 1 and r.returncode != 0,
                  out[-300:])
            print("   dot bien %s: %d SAI; vi du: %s" % (ten[:3], len(sai), (sai[0][:140] if sai else "-")))
        finally:
            shutil.rmtree(d)

print("\nTONG: %d ca, %d SAI" % (total, fails))
for s in SAI_TEN:
    print("  SAI:", s)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)
