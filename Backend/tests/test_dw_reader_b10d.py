# -*- coding: utf-8 -*-
"""B10d — kho sun_core la ban sao MES PRODUCTION: chi routing key production duoc doc kho.

Loi prod (01/10): `_stock_from_dw` chi doc kho khi `factory in (FAC01, DJVN1)` — nhung `factory` la ROUTING KEY,
va FAC01/DJVN1 la MES TEST tren 113 (9082/9083); production la TMS/FAC01_PROD/DJVN/DJVN1_PROD (tunnel
19083/19084). Ket qua nguoc: nguoi dung prod khong bao gio duoc doc kho, nguoi dung test nhan so cua prod.

Chay `execute` THAT (khong stub _token_ok / _stock_from_dw); chi thay mes_gateway.request (ghi URL + tham so)
va dw_reader.closed_period / stock_month (ghi ma nha may duoc hoi):
  (a) ma TEST/CLOUD/la -> 0 lan kiem token, 0 lan doc kho, 3 bao cao ton qua API
  (b) ma PRODUCTION -> kiem token qua base PROD, factoryCode/factoryPks = ma goc; doc kho bang FAC01/DJVN1;
      ghi chu nguon co ma goc; cot factoryCode giu routing key nhu duong API
  (c) _token_ok goi thang voi ma test -> False, 0 luot MES, khong ghi cache
  (d) cache: token dat o khoa test khong mo prod; dat o TMS khong mo DJVN
  (e) dot bien ma nguon supply_service: dieu kien cu (FAC01/DJVN1) va doc kho bang routing key -> bo phai bat
Chay:  python tests/test_dw_reader_b10d.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import hashlib
import io
import json
import os
import sys
import time
import types
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

fails = 0
total = 0
# Khi chay ban dot bien: ca sai la ky vong -> khong in "SAI " (run_all doc dong do la bo hong)
QUIET = False


# BAI 54 v3 — ly do khai o file nay: goi thang adapter / dw_reader / service (khong qua /analyze, file khong co ca /analyze), plan khong token = che do dich vu, token trong plan van thang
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


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not QUIET:
            print("SAI ", name)


ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S",
            "MES_FACTORY_BASE_URLS", "MES_FACTORY_DEFAULT_PARAMS", "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
TOKEN = "tokB10d-Nguoi-Hoi-7c21"

# Base theo cau hinh that (chu SP xac nhan 01/10): tunnel 19083/19084 = production, 9082/9083 = test tren 113
PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}

TEST_KEYS = ("FAC01", "FAC01_TEST", "FAC01_CLOUD", "DJVN1", "DJVN1_TEST", "DJVN1_CLOUD", "fac01", "XYZ9")
PROD_KEYS = {"TMS": ("FAC01", PROD_TMS), "FAC01_PROD": ("FAC01", PROD_TMS),
             "DJVN": ("DJVN1", PROD_DJVN), "DJVN1_PROD": ("DJVN1", PROD_DJVN)}

ROW_OK = {"material": {"code": "M1", "name": "m1"}, "currentQty": 1}


class Mes:
    def __init__(self):
        self.reset()

    def reset(self, code=200):
        self.code = code
        self.checks = []   # (url, params) cua lan kiem token
        self.fetches = []  # url cua duong API

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, dict(params or {})))
            body = json.dumps({"data": [ROW_OK]} if self.code == 200 else {"statusCode": "x"})
            return mes_gateway.CachedResponse(self.code, body)
        self.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


class Kho:
    """dw_reader gia: ghi ma nha may duoc hoi, tra mot ky dong + mot dong ton."""
    asked = []

    @staticmethod
    async def closed_period(factory, month):
        Kho.asked.append(("ky", factory, month))
        return {"start_vn": datetime(2026, 6, 30, 16, 11), "end_vn": datetime(2026, 7, 31, 16, 3)}

    @staticmethod
    async def stock_month(factory, month):
        Kho.asked.append(("ton", factory, month))
        return {"rows": [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS",
                          "closing_qty": 10.0}], "snapshot": "18/09"}


MES = Mes()
REAL = {"request": mes_gateway.request, "closed_period": dw_reader.closed_period,
        "stock_month": dw_reader.stock_month}


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!b10d#x"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ["EXTERNAL_API_BASE_URL"] = "http://khong-duoc-dung:1"
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


def plan(factory, token=TOKEN):
    return {"filters": {"factoryCode": factory, "from": "2026-07-01", "to": "2026-07-31"},
            "fixed_params": {"view": "stock"}, "raw_query": "tồn kho tháng 7", "auth": {"mes_token": token}}


def run(mod, p, code=200, clear=True):
    """Tra (rows, so lan kiem token, so lan _fetch, cac lan hoi kho, ghi chu canh bao)."""
    if clear:
        mod._token_cache.clear()
    MES.reset(code)
    Kho.asked = []
    data_notes.begin()
    rows = _chay_dich_vu(mod.SupplyService().execute(p))
    return rows, MES.checks, MES.fetches, Kho.asked, data_notes.warnings(True, False)


def matrix(mod, tag=""):
    """Cac ca (a)(b) tren module `mod`; tra so ca sai (de dung lai cho dot bien)."""
    global fails
    before = fails
    for key in TEST_KEYS:
        rows, chk, fet, asked, _ = run(mod, plan(key))
        check("%s(a) %s -> 0 lan kiem token (%d)" % (tag, key, len(chk)), not chk)
        check("%s(a) %s -> 0 lan doc kho (%s)" % (tag, key, asked), not asked)
        check("%s(a) %s -> 3 bao cao ton qua API (%d)" % (tag, key, len(fet)), len(fet) == 3)
        check("%s(a) %s -> bang tu API" % (tag, key), any(r.get("Mã vật tư") == "API1" for r in rows))
        check("%s(a) %s -> khong ghi cache token" % (tag, key), not mod._token_cache)
    for key, (code, base) in PROD_KEYS.items():
        rows, chk, fet, asked, warn = run(mod, plan(key))
        check("%s(b) %s -> 1 lan kiem token (%d)" % (tag, key, len(chk)), len(chk) == 1)
        url, params = chk[0] if chk else ("", {})
        check("%s(b) %s kiem token qua base PROD %s (%s)" % (tag, key, base, url),
              url == base + "/api/rest/v1" + ss.TOKEN_CHECK_PATH)
        check("%s(b) %s factoryCode gui MES = %s (%s)" % (tag, key, code, params.get("factoryCode")),
              params.get("factoryCode") == code)
        check("%s(b) %s factoryPks = %s-6 (%s)" % (tag, key, code, params.get("factoryPks")),
              params.get("factoryPks") == code + "-6")
        check("%s(b) %s doc kho bang ma goc %s (%s)" % (tag, key, code, asked),
              asked and all(f == code for _, f, _ in asked) and {k for k, _, _ in asked} == {"ky", "ton"})
        check("%s(b) %s -> 0 lan _fetch, bang tu kho" % (tag, key),
              not fet and any(r.get("Mã vật tư") == "A" for r in rows))
        check("%s(b) %s cot factoryCode giu routing key nhu duong API" % (tag, key),
              rows and all(r.get("factoryCode") == key for r in rows))
        note = [w for w in warn if "closing_qty" in w]
        check("%s(b) %s ghi chu nguon co ma goc %s (%s)" % (tag, key, code, note),
              len(note) == 1 and ("Nguồn: kho %s (MES production)" % code) in note[0])
    # chu thuong: is_production viet hoa truoc khi so -> 'tms' van la production, khoa cache viet hoa
    rows, chk, fet, asked, _ = run(mod, plan("tms"))
    check("%s(b) 'tms' -> production, kiem qua %s, doc FAC01" % (tag, PROD_TMS),
          len(chk) == 1 and chk[0][0].startswith(PROD_TMS) and asked and asked[0][1] == "FAC01" and not fet)
    return fails - before


def token_cases():
    env()
    sha = hashlib.sha256(TOKEN.encode("utf-8")).hexdigest()
    svc = ss.SupplyService()
    # (c) _token_ok thang voi ma test / la -> False, khong goi MES, khong ghi cache
    for key in TEST_KEYS + ("",):
        ss._token_cache.clear()
        MES.reset(200)
        out = _chay_dich_vu(svc._token_ok(key, TOKEN, "2026-07"))
        check("(c) _token_ok(%r) -> False, 0 luot MES, khong cache" % key,
              out is False and not MES.checks and not ss._token_cache)

    # (d) token da "dat" o khoa test (gia lap cache cu / tuong lai) khong mo kho prod
    ss._token_cache.clear()
    for key in ("FAC01", "FAC01_TEST", "FAC01_CLOUD", "DJVN1"):
        ss._token_cache[(sha, key)] = time.monotonic()
    # Doc kho chay song song voi lan kiem -> kho co the da bi hoi; dieu can la so kho KHONG duoc tra
    try:
        run(ss, plan("TMS"), code=403, clear=False)
        denied = False
    except MesAuthError:
        denied = True
    check("(d) cache khoa test khong mo TMS: van kiem MES prod (%d)" % len(MES.checks),
          len(MES.checks) == 1 and MES.checks[0][0].startswith(PROD_TMS))
    check("(d) cache khoa test khong mo TMS: prod tu choi -> MesAuthError, khong tra so kho", denied)
    # token dat o TMS -> khong mo DJVN; nguoc lai khoa TMS / FAC01_PROD tach rieng (moi routing key mot base)
    ss._token_cache.clear()
    run(ss, plan("TMS"), clear=False)
    check("(d) dat o TMS -> khoa cache (sha, 'TMS')", list(ss._token_cache) == [(sha, "TMS")])
    _, chk, _, _, _ = run(ss, plan("DJVN"), clear=False)
    check("(d) dat o TMS khong mo DJVN: DJVN phai kiem lai (%d)" % len(chk), len(chk) == 1)
    _, chk, _, asked, _ = run(ss, plan("TMS"), code=500, clear=False)
    check("(d) TMS lan 2 trong 10 phut: 0 luot MES, doc kho", not chk and asked)
    # khoa cache viet hoa: 'tms' dung chung cache voi 'TMS'
    _, chk, _, asked, _ = run(ss, plan("tms"), code=500, clear=False)
    check("(d) 'tms' dung cache cua 'TMS' (%d lan kiem)" % len(chk), not chk and asked)
    ss._token_cache.clear()


def mutant(src, old, new, name):
    """Nap ban sao supply_service da sua mot dong; ma goc phai chua dung mot lan `old`."""
    if src.count(old) != 1:
        return None
    mod = types.ModuleType(name)
    mod.__file__ = ss.__file__
    exec(compile(src.replace(old, new), name, "exec"), mod.__dict__)
    return mod


def mutation_cases():
    """(e) Dot bien phai lam bo nay hong: neu khong, bo nay khong bao ve gi."""
    global fails, total, QUIET
    env()
    src = open(ss.__file__, encoding="utf-8").read()
    for label, old, new in (
            ("dieu kien cu FAC01/DJVN1",
             "or not is_production(factory):", 'or factory not in ("FAC01", "DJVN1"):'),
            ("doc kho bang routing key",
             "self._read_dw(code, month, read, period)", "self._read_dw(factory, month, read, period)"),
            ("bo chan production trong _token_ok",
             "        if not is_production(factory):\n            return False\n", ""),
    ):
        mod = mutant(src, old, new, "supply_service_dot_bien")
        check("(e) ma nguon con dung mot cho de dot bien: %s" % label, mod is not None)
        if mod is None:
            continue
        f0, t0 = fails, total
        QUIET = True
        if label.startswith("bo chan"):
            # _token_ok goi thang voi ma test phai van tra False, khong goi MES
            mod._token_cache.clear()
            MES.reset(200)
            _chay_dich_vu(mod.SupplyService()._token_ok("FAC01", TOKEN, "2026-07"))
            caught = bool(MES.checks)
        else:
            caught = matrix(mod, tag="[dot bien] ") > 0
        # ca sai cua ban dot bien la ky vong, khong tinh vao ket qua bo
        fails, total, QUIET = f0, t0, False
        check("(e) dot bien '%s' bi bat" % label, caught)


def main():
    mes_gateway.request = MES.request
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    try:
        env()
        matrix(ss)
        token_cases()
        mutation_cases()
    finally:
        mes_gateway.request = REAL["request"]
        dw_reader.closed_period = REAL["closed_period"]
        dw_reader.stock_month = REAL["stock_month"]
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
