# -*- coding: utf-8 -*-
"""B10b2 — kiem thu pha doc lap cho supply_service._token_ok / _url / _common.

Khong goi Groq / MES that / sun_dw. MES gia (thay mes_gateway.request) hoac gateway THAT tro vao 127.0.0.1:9
(cong dong -> ConnectError ngay, khong ra mang).
Chay:  python tests/test_dw_reader_token_pha.py   (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: goi thang SupplyService().execute/_token_ok, plan khong token = che do dich vu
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
        print("SAI ", name)


ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S",
            "MES_FACTORY_DEFAULT_PARAMS", "MES_FACTORY_BASE_URLS", "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
REAL_REQUEST = mes_gateway.request


class Mes:
    def __init__(self):
        self.reset()

    def reset(self, code=200, body=None, delay=0.0):
        self.code, self.body, self.delay = code, body, delay
        self.checks = []
        self.fetches = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if (params or {}).get("size") == 1:
            self.checks.append((dict(params or {}), dict(headers or {})))
            if self.delay:
                await asyncio.sleep(self.delay)
            body = self.body if self.body is not None else json.dumps({"statusCode": "success", "data": [{"material": {"code": "M1"}, "currentQty": 1}]})
            return mes_gateway.CachedResponse(self.code, body)
        self.fetches.append((url, dict(params or {}), dict(headers or {})))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()


def fresh():
    ss._token_cache.clear()
    dw_reader._period_cache.clear()


def tok_ok(fac, tok, month="2026-08", code=200, body=None, delay=0.0, clear=True):
    if clear:
        ss._token_cache.clear()
    MES.reset(code, body, delay)
    try:
        return _chay_dich_vu(ss.SupplyService()._token_ok(fac, tok, month)), len(MES.checks)
    except MesAuthError as e:
        return e, len(MES.checks)


# ------------------------------------------------------------ refactor _common / _url: so voi ma cu
def old_common(factory):
    """Ban sao nguyen van khoi inline truoc B10b2 (execute, 6397ffb)."""
    try:
        fdef = (json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}") or {}).get(factory.upper()) or {}
    except Exception:
        fdef = {}
    from app.planner.factory_registry import api_code

    mes_code = api_code(factory)
    fpk = fdef.get("factoryPks") or f"{mes_code}-6"
    return {"factoryCode": mes_code, "factoryPks": fpk}


def old_url(svc, factory, path):
    base = (svc._base_urls.get(factory.upper()) or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
    return f"{base}{svc._prefix}{path}"


def refactor_cases():
    envs = [None, "", "{bad json", "null", "[]",
            json.dumps({"FAC01": {"factoryPks": "FAC01-9"}, "DJVN1": {"factoryPks": ""}}),
            json.dumps({"FAC01": None})]
    for ev in envs:
        if ev is None:
            os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
        else:
            os.environ["MES_FACTORY_DEFAULT_PARAMS"] = ev
        for fac in ("FAC01", "DJVN1", "fac01", "djvn1", "FAC01_CLOUD", "XYZ9", ""):
            try:
                o = old_common(fac)
            except Exception as e:  # noqa: BLE001
                o = type(e).__name__
            try:
                n = ss.SupplyService._common(fac)
            except Exception as e:  # noqa: BLE001
                n = type(e).__name__
            check("_common(%r) env=%r giong ma cu (%r vs %r)" % (fac, ev, n, o), n == o)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)

    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps({"FAC01": "http://tms.example/", "DJVN1": "http://djvn.example"})
    os.environ["EXTERNAL_API_BASE_URL"] = "http://fallback.example//"
    svc = ss.SupplyService()
    for fac in ("FAC01", "fac01", "DJVN1", "XYZ9"):
        for path in ("/stock-closing-report/search", "/bom/flatting-bom/search"):
            check("_url(%r,%r) giong ma cu" % (fac, path), svc._url(fac, path) == old_url(svc, fac, path))
    check("_url token check cung URL voi _fetch ton", svc._url("DJVN1", ss.TOKEN_CHECK_PATH)
          == old_url(svc, "DJVN1", "/stock-closing-report/search"))


# ------------------------------------------------------------ tham so duong API cu khong doi
def api_params_cases():
    """execute() duong API (khong token / kho tat): tham so gui MES y nhu 6397ffb."""
    os.environ["DW_READ_ENABLED"] = "false"
    os.environ["MES_FACTORY_DEFAULT_PARAMS"] = json.dumps({"FAC01": {"factoryPks": "FAC01-9"}})
    for fac in ("FAC01", "DJVN1"):
        fresh()
        MES.reset()
        data_notes.begin()
        plan = {"filters": {"factoryCode": fac, "from": "2025-12-31", "to": "2026-01-01"},
                "fixed_params": {"view": "stock"}, "raw_query": "tồn kho"}
        _chay_dich_vu(ss.SupplyService().execute(plan))
        want = {**old_common(fac), "month": "2025-12"}
        got = {u.rsplit("/", 2)[-2]: p for u, p, _ in MES.fetches}
        check("%s duong API 3 bao cao ton (%d)" % (fac, len(MES.fetches)), len(MES.fetches) == 3)
        sc = got.get("stock-closing-report", {})
        check("%s stock-closing tham so giong cu (%r)" % (fac, sc),
              {k: sc.get(k) for k in want} == want and sc.get("size") == ss.PAGE_SIZE)
        check("%s duong API 0 lan kiem token khi kho tat" % fac, not MES.checks)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)


# ------------------------------------------------------------ token la
def token_cases():
    # B10d vong 2: _token_ok chi kiem khi routing key prod co base rieng; thieu base -> False, 0 luot MES
    os.environ.pop("MES_FACTORY_BASE_URLS", None)
    out, n = tok_ok("TMS", "abc")
    check("thieu MES_FACTORY_BASE_URLS -> False, 0 luot MES, khong lui ve EXTERNAL_API_BASE_URL",
          out is False and n == 0 and not ss._token_cache)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps({"TMS": "http://mes-prod.gia", "DJVN": "http://mes-prod.gia"})
    # 1. "Bearer xxx" -> B10f vong 2: _headers lam sach qua mes_token.bearer -> header "Bearer xxx" (truoc la
    #    "Bearer Bearer xxx", giong duong API cu). MES tu choi -> MesAuthError
    MES.reset()
    out, n = tok_ok("TMS", "Bearer abc", code=601)
    check("'Bearer abc' + MES 601 -> MesAuthError", isinstance(out, MesAuthError) and n == 1)
    check("'Bearer abc' header gui di (%r)" % MES.checks[0][1].get("Authorization"),
          MES.checks[0][1].get("Authorization") == "Bearer abc")
    # 2. token khoang trang: _stock_from_dw da strip, token rong -> khong kiem
    os.environ.update({"DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@x:5432/sun_core",
                       "DW_READER_PASSWORD": "p"})
    for t in ("   ", "\t\n"):
        fresh()
        MES.reset()
        data_notes.begin()
        plan = {"filters": {"factoryCode": "TMS", "from": "2026-08-01"}, "fixed_params": {"view": "stock"},
                "raw_query": "tồn kho", "auth": {"mes_token": t}}
        try:
            _chay_dich_vu(ss.SupplyService().execute(plan))
        except Exception:  # noqa: BLE001 — duong API _fetch gia khong nem
            pass
        check("token toan khoang trang %r -> 0 lan kiem" % t, not MES.checks and len(MES.fetches) == 3)
    # 3. token co khoang trang dau/cuoi: kiem bang token da strip, cache chung voi token sach
    fresh()
    MES.reset()

    async def two(token="abc"):  # BAI 54 v4: tham so token -> _chay_dich_vu khai nguoi hoi cung token
        svc = ss.SupplyService()
        a = await svc._token_ok("TMS", token, "2026-08")
        b = await svc._token_ok("TMS", token, "2026-08")
        return a, b
    check("token sach 2 lan -> 1 lan kiem", _chay_dich_vu(two()) == (True, True) and len(MES.checks) == 1)
    # 4. token tieng Han / Viet: sha256 utf-8 khong vo
    out, n = tok_ok("TMS", "토큰-tồn-kho")
    # B62 H72=b (chu SP 19/10): token ngoai ASCII la token hong -> KHONG kiem bang token dich vu (truoc day header
    # roi ve token dich vu nen "co kiem" = xac nhan quyen bang quyen cua Sun). Khong vo, 0 lan kiem, khong doc kho.
    check("token Unicode -> khong vo, 0 lan kiem, khong doc kho (%r, %d)" % (out, n), out is not True and n == 0)
    # 5. token rat dai (1 MB) -> cache van la sha256 64 hex
    out, n = tok_ok("TMS", "x" * (1 << 20))
    check("token 1 MB -> khoa cache 64 hex", out is True and all(len(k[0]) == 64 for k in ss._token_cache))


# ------------------------------------------------------------ cache
def cache_cases():
    # thang khac, cung token + nha may -> dung cache (quyen theo nha may, khong theo thang)
    out, n = tok_ok("TMS", "t1", month="2025-12")
    out2, n2 = tok_ok("TMS", "t1", month="2026-01", clear=False)
    check("doi thang (31/12 -> 01/01) cung token: 0 lan kiem them", out and out2 is True and n2 == 0)
    # ranh gioi 600 s: dung 600 -> het han
    ss._token_cache.clear()
    tok_ok("TMS", "t2")
    for k in list(ss._token_cache):
        ss._token_cache[k] = time.monotonic() - ss.TOKEN_CHECK_S
    _, n = tok_ok("TMS", "t2", clear=False)
    check("dung 600 s -> kiem lai (%d)" % n, n == 1)
    # tu choi khong ghi de cache hop le cua token KHAC
    ss._token_cache.clear()
    tok_ok("TMS", "good")
    out, _ = tok_ok("TMS", "bad", code=401, clear=False)
    _, n = tok_ok("TMS", "good", clear=False)
    check("token xau bi tu choi khong xoa cache token tot", isinstance(out, MesAuthError) and n == 0)
    # hai request dong thoi cung token: khong vo, ca hai True, cache 1 khoa
    ss._token_cache.clear()
    MES.reset(delay=0.05)

    async def conc(token="same"):  # BAI 54 v4: tham so token -> _chay_dich_vu khai nguoi hoi cung token
        svc = ss.SupplyService()
        return await asyncio.gather(*[svc._token_ok("TMS", token, "2026-08") for _ in range(5)])
    res = _chay_dich_vu(conc())
    check("5 request dong thoi -> tat ca True, cache 1 khoa (%d lan kiem)" % len(MES.checks),
          all(r is True for r in res) and len(ss._token_cache) == 1)
    # dong thoi: mot token bi tu choi, token kia hop le
    ss._token_cache.clear()

    async def mixed(token="ok"):  # BAI 54 v4: tham so token -> _chay_dich_vu khai nguoi hoi cung token
        svc = ss.SupplyService()
        MES.reset(code=200)
        a = await svc._token_ok("TMS", token, "2026-08")
        MES.reset(code=403)
        try:
            await svc._token_ok("DJVN", token, "2026-08")
            b = None
        except MesAuthError as e:
            b = e
        return a, b
    a, b = _chay_dich_vu(mixed())
    check("token hop le TMS bi 403 o DJVN -> MesAuthError, cache chi TMS",
          a is True and isinstance(b, MesAuthError) and {k[1] for k in ss._token_cache} == {"TMS"})


# ------------------------------------------------------------ ma / body la
def code_cases():
    for code in (201, 204, 302, 400, 429, 599, 600, 602, 0, -1):
        out, n = tok_ok("TMS", "t", code=code)
        check("HTTP %d -> False, khong cache" % code, out is False and not ss._token_cache)
    # MES that tra 601 bang MA HTTP (do 30/09). B10b3: body 200 khong co dong ton -> khong chung minh duoc quyen
    out, _ = tok_ok("TMS", "t", code=200, body=json.dumps({"statusCode": "unauthorized_invalid_token"}))
    check("B10b3: HTTP 200 + body loi -> False, khong cache", out is False and not ss._token_cache)
    out, _ = tok_ok("TMS", "t", code=200, body="<html>login</html>")
    check("B10b3: HTTP 200 + HTML -> False, khong cache", out is False and not ss._token_cache)


# ------------------------------------------------------------ gateway THAT, khong ra mang
def real_gateway_cases():
    mes_gateway.request = REAL_REQUEST
    # Cong dong cho base prod cua TMS: gateway that phai thu ket noi va that bai nhanh
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps({"TMS": "http://127.0.0.1:9"})
    os.environ["EXTERNAL_API_BASE_URL"] = "http://127.0.0.1:9"
    ss._token_cache.clear()
    t0 = time.monotonic()
    out = _chay_dich_vu(ss.SupplyService()._token_ok("TMS", "abc", "2026-08"))
    dt = time.monotonic() - t0
    check("gateway that, cong dong -> False nhanh (%.2fs), 1 lan thu" % dt, out is False and dt < 1.5)
    # BAI 54 v4 (doi ky vong): token hong la khai bao HONG cua nguoi hoi -> TokenHong (MesAuthError) o header, dung
    # TRUOC cache / MES (nhu execute; luat B62 H72=b). Truoc v4 header dung trong try nen thanh False.
    from app.adapters.mes_token import TokenHong
    for t in ("토큰", "a\nb"):
        n0 = len(MES.checks)
        try:
            out = _chay_dich_vu(ss.SupplyService()._token_ok("TMS", t, "2026-08"))
        except TokenHong as e:
            out = e
        check("gateway that, token hong %r -> TokenHong, 0 lan kiem, khong cache" % t,
              isinstance(out, TokenHong) and len(MES.checks) == n0 and not ss._token_cache)
    mes_gateway.request = MES.request


# ------------------------------------------------------------ MES cham hon tran 15 s (do that 30/09: 7.0 s)
def slow_cases():
    saved = ss.TOKEN_CHECK_TIMEOUT_S
    # Do that 7.0 s phai lot tran (tran 5 s cu lam moi lan kiem qua gio, kho khong bao gio duoc doc)
    check("tran kiem token (%s s) > 7 s do that, <= 15 s" % saved, 7.0 < saved <= 15)
    # Thu nho thang do (tran 15 s -> 0.15 s) de bo test nhanh, giu ti le: 7 s lot, > tran thi qua gio
    ss.TOKEN_CHECK_TIMEOUT_S = 0.15
    try:
        out, n = tok_ok("TMS", "slow", delay=0.07)
        check("MES cham ~7/15 tran -> True, co cache", out is True and len(ss._token_cache) == 1 and n == 1)
        out, n = tok_ok("TMS", "slow", delay=0.3)
        check("MES cham hon tran -> False, khong cache", out is False and not ss._token_cache and n == 1)
        out, n = tok_ok("TMS", "slow", delay=0.3, clear=False)
        check("MES cham: lan 2 van kiem lai (khong nho 'cham')", out is False and n == 1)
    finally:
        ss.TOKEN_CHECK_TIMEOUT_S = saved


def main():
    mes_gateway.request = MES.request
    try:
        refactor_cases()
        api_params_cases()
        token_cases()
        cache_cases()
        code_cases()
        real_gateway_cases()
        slow_cases()
    finally:
        mes_gateway.request = REAL_REQUEST
        fresh()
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
