# -*- coding: utf-8 -*-
"""B10b2 — chi doc kho khi MES xac nhan token nguoi hoi hop le cho DUNG nha may (supply_service._token_ok).

Chay `_stock_from_dw` / `execute` THAT (khong stub _token_ok, khong stub _fetch); chi thay mes_gateway.request va
asyncpg.connect bang ban gia dem so lan goi:
  (a) 401 / 403 / 601 -> MesAuthError, khong tra so kho, khong nho vao cache
  (b) 500 / 404 / qua gio / loi mang -> bo so kho, roi ve duong API (_fetch that)
  (c) 200 -> doc kho; lan 2 trong 10 phut 0 luot MES (kho khong cho MES); qua 10 phut kiem lai
  (d) token khac / nha may khac -> kiem lai
  (e) tham so gui di: dung path, factoryCode = api_code(factory), page 0, size 1, Bearer dung token, tran 15 s
  (f) log, loi, cache khong co token tho
  (g) hai cache (token, ky) khong vuot tran
  (h) tat kho / khong token -> khong them luot MES nao
  (i) song song (B10b2 vong 2, MES that do 7 s): MES gia cham 7 s + kho cham -> tong ~ max, so tu kho; kiem 601
      SAU khi kho doc xong -> khong tra so kho; kiem cham hon tran -> duong API, dem so lan qua gio
Kiem token va doc kho chay song song nen token bi tu choi VAN co the da noi kho (so doc ra bi bo, khong tra) —
bo nay kiem "khong tra so kho", khong kiem "0 lan noi kho".
Chay:  python tests/test_dw_reader_token.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import io
import json
import logging
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.planner.factory_registry import api_code  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


DSN_ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S",
           "MES_FACTORY_BASE_URLS")
# B10d vong 2: _token_ok chi kiem khi routing key prod co base rieng (khong lui ve EXTERNAL_API_BASE_URL)
PROD_BASES = json.dumps({k: "http://mes-prod.gia" for k in ("TMS", "FAC01_PROD", "DJVN", "DJVN1_PROD")})
SAVED = {k: os.environ.get(k) for k in DSN_ENV}
TOKEN = "tokB10b2-Nguoi-Hoi-9f3a"


class LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


CAP = LogCap()
ROOT = logging.getLogger()
ROOT.addHandler(CAP)
ROOT.setLevel(logging.DEBUG)

# ------------------------------------------------------------------ kho gia
PERIOD = [{"start_utc": datetime(2026, 6, 30, 9, 11, 1), "end_utc": datetime(2026, 7, 31, 9, 3, 54),
           "start_vn": datetime(2026, 6, 30, 16, 11, 1), "end_vn": datetime(2026, 7, 31, 16, 3, 54)}]
STOCK = [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS", "closing_qty": 10}]


class Conn:
    async def fetch(self, sql, *args):
        if "core.dim_period" in sql:
            return list(PERIOD)
        if "core.fact_stock_month" in sql:
            Kho.done += 1
            return list(STOCK)
        return [("raw_tms_20260918",)]

    async def close(self):
        pass


class Kho:
    connects = 0
    delay = 0.0
    done = 0  # so lan doc ton (stock_month) xong

    async def connect(self, dsn, **kw):
        Kho.connects += 1
        if Kho.delay:
            await asyncio.sleep(Kho.delay)
        return Conn()


dw_reader.asyncpg.connect = Kho().connect


# ------------------------------------------------------------------ MES gia
# B10b3: 200 chi la hop le khi body co it nhat mot dong ton
ROW_OK = {"material": {"code": "M1", "name": "m"}, "currentQty": 1}


class Mes:
    """Lan kiem token = size 1; con lai la _fetch cua duong API (luon 200)."""

    def __init__(self):
        self.reset()

    def reset(self, mode=200, delay=0.0):
        self.mode, self.delay = mode, delay
        self.checks = []   # (url, params, headers, kw)
        self.fetches = []
        self.kho_done_at_reply = None  # luc MES tra loi kiem token, kho da doc xong chua

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if (params or {}).get("size") == 1:
            self.checks.append((url, dict(params or {}), dict(headers or {}),
                                {"timeout": timeout, "retries": retries, "cacheable": cacheable, "method": method}))
            if self.mode == "sleep":
                await asyncio.sleep(5)
            if self.delay:
                await asyncio.sleep(self.delay)
            self.kho_done_at_reply = Kho.done
            if self.mode == "net":
                raise httpx.ConnectError("khong noi duoc")
            code = int(self.mode)
            body = json.dumps({"statusCode": "unauthorized_invalid_token"} if code in (401, 403, 601)
                              else {"data": {"content": [ROW_OK], "totalPages": 1}})
            return mes_gateway.CachedResponse(code, body)
        self.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


MES = Mes()
REAL_REQUEST = mes_gateway.request
mes_gateway.request = MES.request


def env(enabled="true"):
    os.environ["DW_READ_ENABLED"] = enabled
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["MES_FACTORY_BASE_URLS"] = PROD_BASES
    os.environ["DW_READER_PASSWORD"] = "Pw!b10b2#x"
    os.environ.pop("DW_READ_TIMEOUT_S", None)


def plan(factory="TMS", token=TOKEN):
    p = {"filters": {"factoryCode": factory, "from": "2026-07-01", "to": "2026-07-31"},
         "fixed_params": {"view": "stock"}, "raw_query": "tồn kho tháng 7"}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return p


def from_kho(out):
    """Ket qua co so tu kho (vat tu A chi co trong kho gia, API gia tra API1)."""
    return isinstance(out, list) and any(r.get("Mã vật tư") == "A" for r in out)


# BAI 54 v3 — ly do khai o file nay: goi thang SupplyService().execute, ca khong token = che do dich vu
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


def run(p, mode=200, clear_token=True, delay=0.0, kho_delay=0.0):
    """Tra (rows | MesAuthError, so lan kiem token, so lan _fetch, so lan noi kho)."""
    if clear_token:
        ss._token_cache.clear()
    dw_reader._period_cache.clear()
    MES.reset(mode, delay)
    Kho.connects, Kho.done, Kho.delay = 0, 0, kho_delay
    data_notes.begin()
    try:
        out = _chay_dich_vu(ss.SupplyService().execute(p))
    except MesAuthError as e:
        out = e
    return out, len(MES.checks), len(MES.fetches), Kho.connects


def main_cases():
    env()
    # (a) bi tu choi
    for code in (401, 403, 601):
        out, nchk, nfetch, conn = run(plan(), code)
        check("(a) %d -> MesAuthError (%r)" % (code, type(out).__name__), isinstance(out, MesAuthError))
        check("(a) %d -> khong tra so kho" % code, not from_kho(out))
        check("(a) %d -> 1 lan kiem, 0 lan _fetch (%d, %d)" % (code, nchk, nfetch), nchk == 1 and nfetch == 0)
        check("(a) %d -> khong nho vao cache token" % code, not ss._token_cache)
        check("(a) %d -> thong bao loi khong co token" % code, TOKEN not in str(out))
    # bi tu choi hai lan lien -> hai lan kiem (khong nho tu choi)
    run(plan(), 401)
    out, nchk, _, conn = run(plan(), 401, clear_token=False)
    check("(a) tu choi lan 2 van kiem lai (%d)" % nchk, nchk == 1 and isinstance(out, MesAuthError))

    # (b) khong chung minh duoc quyen -> duong API
    ss_timeout = ss.TOKEN_CHECK_TIMEOUT_S
    for mode in (500, 502, 404, "net", "sleep"):
        if mode == "sleep":
            ss.TOKEN_CHECK_TIMEOUT_S = 0.2  # ca that doi 15 s; o day rut ngan de bo test nhanh
        out, nchk, nfetch, conn = run(plan(), mode)
        ss.TOKEN_CHECK_TIMEOUT_S = ss_timeout
        check("(b) %s -> khong tra so kho" % mode, not from_kho(out))
        check("(b) %s -> ve duong API: 3 bao cao ton (%d)" % (mode, nfetch), nfetch == 3)
        check("(b) %s -> bang tu API" % mode, isinstance(out, list) and any(
            r.get("Mã vật tư") == "API1" for r in out))
        check("(b) %s -> khong nho vao cache token" % mode, not ss._token_cache)

    # (c) hop le -> doc kho; lan 2 0 luot MES
    out, nchk, nfetch, conn = run(plan(), 200)
    check("(c) 200 -> doc kho (noi %d lan)" % conn, conn == 2 and nfetch == 0 and nchk == 1)
    check("(c) 200 -> bang tu kho", isinstance(out, list) and any(r.get("Mã vật tư") == "A" for r in out))
    out, nchk, nfetch, conn = run(plan(), 500, clear_token=False)
    check("(c) lan 2 trong 10 phut: 0 luot MES (kiem %d, fetch %d)" % (nchk, nfetch), nchk == 0 and nfetch == 0)
    check("(c) lan 2 van doc kho (%d)" % conn, conn == 2)
    # qua 10 phut -> kiem lai; lan kiem nay bi tu choi -> MesAuthError du truoc do da hop le
    for k in list(ss._token_cache):
        ss._token_cache[k] -= ss.TOKEN_CHECK_S + 1
    out, nchk, _, conn = run(plan(), 401, clear_token=False)
    check("(c) qua 10 phut kiem lai (%d)" % nchk, nchk == 1)
    check("(c) qua 10 phut, token da bi thu -> MesAuthError, khong tra so kho", isinstance(out, MesAuthError))

    # (d) token khac / nha may khac -> kiem lai
    run(plan(), 200)
    _, nchk, _, _ = run(plan(token="token-khac-B10b2"), 200, clear_token=False)
    check("(d) token khac -> kiem lai (%d)" % nchk, nchk == 1)
    _, nchk, _, _ = run(plan(factory="DJVN"), 200, clear_token=False)
    check("(d) nha may khac -> kiem lai (%d)" % nchk, nchk == 1)
    out, nchk, _, conn = run(plan(factory="DJVN", token="token-chi-TMS"), 403, clear_token=False)
    check("(d) token hop le TMS khong mo kho DJVN", isinstance(out, MesAuthError))

    # (e) tham so gui di
    for fac in ("TMS", "DJVN"):
        run(plan(factory=fac), 200)
        url, params, headers, kw = MES.checks[0]
        check("(e) %s path /stock-closing-report/search (%s)" % (fac, url), url.endswith("/stock-closing-report/search"))
        check("(e) %s factoryCode = api_code (%s)" % (fac, params.get("factoryCode")),
              params.get("factoryCode") == api_code(fac))
        check("(e) %s page 0, size 1, month (%s)" % (fac, params),
              params.get("page") == 0 and params.get("size") == 1 and params.get("month") == "2026-07")
        check("(e) %s cung factoryPks voi duong API" % fac, params.get("factoryPks") == ss.SupplyService._common(fac)["factoryPks"])
        check("(e) %s Bearer dung token" % fac, headers.get("Authorization") == "Bearer " + TOKEN)
        check("(e) %s ScreenId cua bao cao ton" % fac, headers.get("ScreenId") == ss.SCREEN_IDS["/stock-closing-report/search"][0])
        check("(e) %s GET, timeout = tran, 1 lan thu, khong cache gateway (%s)" % (fac, kw),
              kw["method"] == "GET" and kw["timeout"] == ss.TOKEN_CHECK_TIMEOUT_S and kw["retries"] == 1
              and kw["cacheable"] is False)
    # MES that do 01/10: ~7 s -> tran phai hon han 7 s (tran cu 5 s lam moi lan kiem qua gio), va khong qua 15 s
    check("(e) tran kiem token trong (7, 15] s (%s)" % ss.TOKEN_CHECK_TIMEOUT_S, 7 < ss.TOKEN_CHECK_TIMEOUT_S <= 15)

    # (f) token tho khong nam trong log / cache
    check("(f) log khong co token tho", not any(TOKEN in m for m in CAP.msgs))
    check("(f) cache token khong co token tho", TOKEN not in repr(ss._token_cache))
    check("(f) khoa cache la sha256 (64 hex)", all(len(k[0]) == 64 for k in ss._token_cache))
    check("(f) cache ky khong co token tho", TOKEN not in repr(dw_reader._period_cache))

    # (h) tat kho / khong token -> khong them luot MES
    env("false")
    _, nchk, nfetch, conn = run(plan(), 200)
    check("(h) DW_READ_ENABLED=false -> 0 lan kiem, 0 noi kho", nchk == 0 and conn == 0 and nfetch == 3)
    env()
    _, nchk, nfetch, conn = run(plan(token=None), 200)
    check("(h) khong token -> 0 lan kiem, 0 noi kho", nchk == 0 and conn == 0 and nfetch == 3)
    _, nchk, _, conn = run(plan(factory="FAC01_CLOUD"), 200)
    check("(h) nha may ngoai kho -> 0 lan kiem", nchk == 0 and conn == 0)


def parallel_cases():
    """(i) Kiem token chay song song voi doc kho (MES that ~7 s, khong phan trang)."""
    env()
    # MES cham 7 s (dung so do that) + kho cham 2 x 1 s: noi tiep la 9 s, song song ~7 s
    t0 = time.monotonic()
    out, nchk, nfetch, conn = run(plan(), 200, delay=7.0, kho_delay=1.0)
    dt = time.monotonic() - t0
    check("(i) MES 7 s + kho 2 s -> tong ~ max = 7 s, khong cong don (%.2f s)" % dt, 7.0 <= dt < 8.0)
    check("(i) MES 7 s -> so tu kho, 0 lan _fetch (%d)" % nfetch, from_kho(out) and nfetch == 0 and nchk == 1)
    check("(i) kho da doc xong truoc khi MES tra loi (%r)" % MES.kho_done_at_reply, MES.kho_done_at_reply == 1)
    # cache am: MES van cham 7 s nhung khong bi goi -> chi con thoi gian doc kho
    t0 = time.monotonic()
    out, nchk, _, _ = run(plan(), 200, clear_token=False, delay=7.0)
    dt = time.monotonic() - t0
    check("(i) cache am -> 0 luot MES, khong cho MES (%.2f s)" % dt, nchk == 0 and dt < 1.0 and from_kho(out))
    # kho cham hon MES: van cho kho, so tu kho
    out, nchk, nfetch, _ = run(plan(), 200, delay=0.05, kho_delay=0.3)
    check("(i) kho cham hon MES -> van cho kho, so tu kho", from_kho(out) and nfetch == 0)

    # 601 den SAU khi kho da doc xong -> khong tra so kho
    for code in (601, 401, 403):
        out, nchk, nfetch, _ = run(plan(), code, delay=0.3)
        check("(i) %d sau khi kho doc xong (kho xong=%r) -> MesAuthError, khong tra so kho"
              % (code, MES.kho_done_at_reply),
              MES.kho_done_at_reply == 1 and isinstance(out, MesAuthError) and not from_kho(out) and nfetch == 0)
        check("(i) %d sau khi kho doc xong -> khong ghi chu nguon kho" % code,
              not any("Nguồn: kho" in w for w in data_notes.warnings(True, False)))
    # 500 sau khi kho doc xong -> bo so kho, ve API
    out, _, nfetch, _ = run(plan(), 500, delay=0.3)
    check("(i) 500 sau khi kho doc xong -> so tu API (fetch %d)" % nfetch,
          MES.kho_done_at_reply == 1 and not from_kho(out) and nfetch == 3)

    # cham hon tran (ca that: > 15 s; o day rut tran xuong 0.3 s de bo test nhanh, giu y) -> ve API, dem qua gio
    saved = ss.TOKEN_CHECK_TIMEOUT_S
    before = ss.token_check_timeouts
    ss.TOKEN_CHECK_TIMEOUT_S = 0.3
    try:
        t0 = time.monotonic()
        out, nchk, nfetch, _ = run(plan(), 200, delay=1.0)
        dt = time.monotonic() - t0
    finally:
        ss.TOKEN_CHECK_TIMEOUT_S = saved
    check("(i) cham hon tran -> so tu API, khong tu kho (fetch %d)" % nfetch, not from_kho(out) and nfetch == 3)
    check("(i) cham hon tran -> cat o tran, khong cho MES (%.2f s)" % dt, dt < 0.9)
    check("(i) cham hon tran -> dem qua gio tang 1 (%d -> %d)" % (before, ss.token_check_timeouts),
          ss.token_check_timeouts == before + 1)
    check("(i) cham hon tran -> log ghi qua gio", any("qua gio" in m for m in CAP.msgs))
    check("(i) cham hon tran -> khong nho vao cache", not ss._token_cache)


def caps():
    env()
    # (g) cache token co tran; khoa cu nhat bi bo truoc
    ss._token_cache.clear()
    MES.reset(200)
    svc = ss.SupplyService()
    n = ss.TOKEN_CACHE_MAX + 50
    for i in range(n):
        _chay_dich_vu(svc._token_ok("TMS", "tok-%d" % i, "2026-07"))
    check("(g) cache token <= %d (%d)" % (ss.TOKEN_CACHE_MAX, len(ss._token_cache)),
          len(ss._token_cache) <= ss.TOKEN_CACHE_MAX)
    MES.reset(200)
    _chay_dich_vu(svc._token_ok("TMS", "tok-%d" % (n - 1), "2026-07"))
    _chay_dich_vu(svc._token_ok("TMS", "tok-0", "2026-07"))
    check("(g) token moi nhat con trong cache, token cu nhat da bi bo (%d)" % len(MES.checks), len(MES.checks) == 1)

    # (g) cache ky co tran
    dw_reader._period_cache.clear()
    m = dw_reader.PERIOD_CACHE_MAX + 50
    for i in range(m):
        asyncio.run(dw_reader.closed_period("FAC01", "k%04d" % i))
    check("(g) cache ky <= %d (%d)" % (dw_reader.PERIOD_CACHE_MAX, len(dw_reader._period_cache)),
          len(dw_reader._period_cache) <= dw_reader.PERIOD_CACHE_MAX)
    check("(g) cache ky giu khoa moi nhat, bo khoa cu nhat",
          ("FAC01", "k%04d" % (m - 1)) in dw_reader._period_cache and ("FAC01", "k0000") not in dw_reader._period_cache)
    ss._token_cache.clear()
    dw_reader._period_cache.clear()


def main():
    try:
        main_cases()
        parallel_cases()
        caps()
    finally:
        mes_gateway.request = REAL_REQUEST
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
