# -*- coding: utf-8 -*-
"""B10b3 — va truoc deploy B10a: 200-rong khong mo kho, tran 4 ket noi kho, close treo -> terminate, loi la -> API.

Chay `execute` / `_run` THAT; chi thay mes_gateway.request va asyncpg.connect bang ban gia:
  (a) kiem token 200 nhung body khong co dong ton (data [], {}, khong JSON, content [], data null, [null], dict
      khong content) -> duong API, khong ghi cache token, khong tra so kho; 200 co dong -> so kho
  (b) 10 request dong thoi -> toi da DW_MAX_CONCURRENT = 4 ket noi kho cung luc, du 10 deu xong
  (c) cho luot tinh vao timeout: 4 luot bi giu lau -> request thu 5 ve API o tran, khong cho het luot
  (d) bi huy khi dang cho luot / dang chay -> khong ro luot, khong ro ket noi
  (e) close treo -> terminate duoc goi, luot duoc tra
  (f) loi la trong kho (KeyError, RuntimeError) -> API, khong vo cau hoi, log khong co token
  (g) CancelledError tu kho van ne tiep qua _read_dw
  (h) dot bien: bo kiem dong rong (_has_rows luon True) / bo tran (DW_MAX_CONCURRENT 100) -> bo nay phai bat
Chay:  python tests/test_dw_reader_b10b3.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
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

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0
QUIET = False  # chay dot bien: dem loi nhung khong in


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


DSN_ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S",
           "MES_FACTORY_BASE_URLS")
# B10d vong 2: _token_ok chi kiem khi routing key prod co base rieng (khong lui ve EXTERNAL_API_BASE_URL)
PROD_BASES = json.dumps({k: "http://mes-prod.gia" for k in ("TMS", "FAC01_PROD", "DJVN", "DJVN1_PROD")})
SAVED = {k: os.environ.get(k) for k in DSN_ENV}
TOKEN = "tokB10b3-Nguoi-Hoi-7c1e"


class LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


CAP = LogCap()
logging.getLogger().addHandler(CAP)
logging.getLogger().setLevel(logging.DEBUG)

PERIOD = {"start_utc": datetime(2026, 6, 30, 9, 11), "end_utc": datetime(2026, 7, 31, 9, 3),
          "start_vn": datetime(2026, 6, 30, 16, 11), "end_vn": datetime(2026, 7, 31, 16, 3)}
STOCK = {"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS", "closing_qty": 10}


# ------------------------------------------------------------------ kho gia
class Kho:
    """Dem ket noi dang mo cung luc. fetch_delay: giu ket noi; close_hang: close treo; stock_row: dong ton tra ve."""

    def reset(self, fetch_delay=0.0, close_hang=False, stock_row=None, fetch_exc=None):
        self.fetch_delay, self.close_hang = fetch_delay, close_hang
        self.stock_row = dict(STOCK) if stock_row is None else stock_row
        self.fetch_exc = fetch_exc
        self.active = 0
        self.peak = 0
        self.connects = 0
        self.closed = 0
        self.terminated = 0

    async def connect(self, dsn, **kw):
        self.connects += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        return Conn(self)


class Conn:
    def __init__(self, kho):
        self.kho = kho
        self.gone = False

    def _end(self):
        if not self.gone:
            self.gone = True
            self.kho.active -= 1

    async def fetch(self, sql, *args):
        if self.kho.fetch_delay:
            await asyncio.sleep(self.kho.fetch_delay)
        if self.kho.fetch_exc is not None:
            raise self.kho.fetch_exc
        if "core.dim_period" in sql:
            return [dict(PERIOD)]
        if "core.fact_stock_month" in sql:
            return [self.kho.stock_row]
        return [("raw_tms_20260918",)]

    async def close(self):
        if self.kho.close_hang:
            await asyncio.sleep(3600)
        self.kho.closed += 1
        self._end()

    def terminate(self):
        self.kho.terminated += 1
        self._end()


KHO = Kho()
KHO.reset()
REAL_CONNECT = dw_reader.asyncpg.connect
dw_reader.asyncpg.connect = KHO.connect


# ------------------------------------------------------------------ MES gia
ROW_OK = {"material": {"code": "M1", "name": "m"}, "currentQty": 1}


class Mes:
    def reset(self, body):
        self.body = body
        self.checks = 0
        self.fetches = 0

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if (params or {}).get("size") == 1:
            self.checks += 1
            return mes_gateway.CachedResponse(200, self.body)
        self.fetches += 1
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


MES = Mes()
MES.reset(json.dumps({"data": [ROW_OK]}))
REAL_REQUEST = mes_gateway.request
mes_gateway.request = MES.request


def env(timeout=None):
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["MES_FACTORY_BASE_URLS"] = PROD_BASES
    os.environ["DW_READER_PASSWORD"] = "Pw!b10b3#x"
    if timeout is None:
        os.environ.pop("DW_READ_TIMEOUT_S", None)
    else:
        os.environ["DW_READ_TIMEOUT_S"] = str(timeout)


def plan(factory="TMS"):
    return {"filters": {"factoryCode": factory, "from": "2026-07-01", "to": "2026-07-31"},
            "fixed_params": {"view": "stock"}, "raw_query": "tồn kho tháng 7", "auth": {"mes_token": TOKEN}}


def from_kho(out):
    return isinstance(out, list) and any(r.get("Mã vật tư") == "A" for r in out)


def from_api(out):
    return isinstance(out, list) and any(r.get("Mã vật tư") == "API1" for r in out)


def ask(body=None, **kho):
    ss._token_cache.clear()
    dw_reader._period_cache.clear()
    MES.reset(body if body is not None else json.dumps({"data": [ROW_OK]}))
    KHO.reset(**kho)
    data_notes.begin()
    return _chay_dich_vu(ss.SupplyService().execute(plan()))


# ------------------------------------------------------------------ (a)
EMPTY_BODIES = {
    "data []": json.dumps({"statusCode": "success", "data": []}),
    "{}": json.dumps({}),
    "khong phai JSON": "<html>login</html>",
    "rong tuyet doi": "",
    "content []": json.dumps({"data": {"content": [], "totalPages": 0}}),
    "data null": json.dumps({"data": None}),
    "data [null]": json.dumps({"data": [None]}),
    "data [{}]": json.dumps({"data": [{}]}),
    "dict khong content": json.dumps({"statusCode": "forbidden_factory", "message": "no"}),
    "list rong tran": json.dumps([]),
    "data la chuoi": json.dumps({"data": "ok"}),
}


def empty_cases():
    for name, body in EMPTY_BODIES.items():
        out = ask(body)
        check("(a) 200 + %s -> khong tra so kho" % name, not from_kho(out))
        check("(a) 200 + %s -> duong API (fetch %d)" % (name, MES.fetches), from_api(out) and MES.fetches == 3)
        check("(a) 200 + %s -> khong ghi cache token" % name, not ss._token_cache)
        check("(a) 200 + %s -> khong ghi chu nguon kho" % name,
              not any("Nguồn: kho" in w for w in data_notes.warnings(True, False)))
    # co dong -> kho, ca ba dang body MES
    for name, body in (("data [dong]", json.dumps({"data": [ROW_OK]})),
                       ("content [dong]", json.dumps({"data": {"content": [ROW_OK], "totalPages": 1}})),
                       ("list [dong] tran", json.dumps([ROW_OK]))):
        out = ask(body)
        check("(a) 200 + %s -> so kho, 0 lan _fetch (%d)" % (name, MES.fetches), from_kho(out) and MES.fetches == 0)
        check("(a) 200 + %s -> ghi cache token" % name, len(ss._token_cache) == 1)
    check("(a) log khong co token tho", not any(TOKEN in m for m in CAP.msgs))


# ------------------------------------------------------------------ (b) (c) (d) (e)
def sem_value():
    s = dw_reader._sem
    return None if s is None else s[1]._value


def concurrency_cases():
    env()
    # (b) 10 request dong thoi, moi request giu ket noi 0.15 s
    KHO.reset(fetch_delay=0.15)

    async def ten():
        return await asyncio.gather(*(dw_reader.stock_month("FAC01", "2026-07") for _ in range(10)),
                                    return_exceptions=True)

    res = _chay_dich_vu(ten())
    ok = [r for r in res if isinstance(r, dict) and r.get("rows")]
    check("(b) 10 dong thoi -> toi da %d ket noi cung luc (dinh %d)" % (dw_reader.DW_MAX_CONCURRENT, KHO.peak),
          KHO.peak <= 4)
    check("(b) 10 dong thoi -> tran thuc su duoc dung het (dinh %d = 4)" % KHO.peak, KHO.peak == 4)
    check("(b) 10 dong thoi -> ca 10 deu xong (%d)" % len(ok), len(ok) == 10)
    check("(b) 10 dong thoi -> moi ket noi da dong (con %d)" % KHO.active, KHO.active == 0 and KHO.closed == 10)
    check("(b) hang DW_MAX_CONCURRENT = 4", dw_reader.DW_MAX_CONCURRENT == 4)

    # (b') 10 request that qua execute (kiem token + kho song song)
    ss._token_cache.clear()
    dw_reader._period_cache.clear()
    MES.reset(json.dumps({"data": [ROW_OK]}))
    KHO.reset(fetch_delay=0.05)

    async def ten_exec(token=TOKEN):  # BAI 54 v4: token cua nguoi hoi -> khai qua _chay_dich_vu
        return await asyncio.gather(*(ss.SupplyService().execute(plan()) for _ in range(10)))

    outs = _chay_dich_vu(ten_exec())
    check("(b) 10 execute dong thoi -> dinh %d <= 4, ca 10 tu kho" % KHO.peak,
          KHO.peak <= 4 and all(from_kho(o) for o in outs))

    # (c) 4 luot bi giu 5 s, request thu 5 voi tran 0.2 + 1 s -> DwUnavailable o ~1.2 s
    env(timeout=0.2)
    KHO.reset(fetch_delay=5.0)

    async def blocked():
        holders = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(4)]
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        err = None
        try:
            await dw_reader.stock_month("FAC01", "2026-07")
        except dw_reader.DwUnavailable as e:
            err = e
        dt = time.monotonic() - t0
        for h in holders:
            h.cancel()
        await asyncio.gather(*holders, return_exceptions=True)
        return err, dt

    err, dt = _chay_dich_vu(blocked())
    check("(c) het luot -> DwUnavailable (%r)" % err, err is not None and "luot" in str(err))
    check("(c) cho luot tinh vao tran (%.2f s, tran 1.2 s)" % dt, 1.1 <= dt < 1.6)
    check("(c) huy 4 luot giu -> ket noi da dong (con %d)" % KHO.active, KHO.active == 0)
    check("(c) luot tra du (%r)" % sem_value(), sem_value() == 4)

    # (c') cho luot gan het tran -> phan con lai cho connect, khong cong them tran moi
    env(timeout=0.5)
    KHO.reset(fetch_delay=0.6)

    async def late():
        holders = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(4)]
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        try:
            r = await dw_reader.stock_month("FAC01", "2026-07")
        except dw_reader.DwUnavailable as e:
            r = e
        dt = time.monotonic() - t0
        await asyncio.gather(*holders, return_exceptions=True)
        return r, dt

    r, dt = _chay_dich_vu(late())
    # moi luot giu 2 cau x 0.6 s -> luot nhan duoc o ~1.2 s (< tran 1.5 s); sau do fetch chay binh thuong
    # (command timeout rieng)
    check("(c) nhan luot truoc tran -> van doc duoc (%r, %.2f s)" % (type(r).__name__, dt), isinstance(r, dict))

    # (d) huy khi dang cho luot
    env()
    KHO.reset(fetch_delay=0.4)

    async def cancel_waiters():
        holders = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(4)]
        await asyncio.sleep(0.05)
        waiters = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(6)]
        await asyncio.sleep(0.05)
        connects_while_waiting = KHO.connects
        for w in waiters:
            w.cancel()
        wr = await asyncio.gather(*waiters, return_exceptions=True)
        hr = await asyncio.gather(*holders, return_exceptions=True)
        val_after = sem_value()
        # sau khi huy: 4 request moi van chay song song duoc (khong mat luot)
        KHO.peak = 0
        again = await asyncio.gather(*(dw_reader.stock_month("FAC01", "2026-07") for _ in range(4)))
        return connects_while_waiting, wr, hr, val_after, again

    cw, wr, hr, val_after, again = _chay_dich_vu(cancel_waiters())
    check("(d) dang cho luot -> chua noi kho (%d ket noi)" % cw, cw == 4)
    check("(d) huy khi cho luot -> CancelledError", all(isinstance(x, asyncio.CancelledError) for x in wr))
    check("(d) 4 luot giu van xong", all(isinstance(x, dict) for x in hr))
    check("(d) huy khi cho luot -> luot tra du (%r)" % val_after, val_after == 4)
    check("(d) sau huy -> 4 request moi chay song song (dinh %d)" % KHO.peak, KHO.peak == 4 and len(again) == 4)
    check("(d) khong ro ket noi (con %d)" % KHO.active, KHO.active == 0)

    # (d') huy khi dang chay SQL -> ket noi dong, luot tra
    KHO.reset(fetch_delay=5.0)

    async def cancel_running():
        ts = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(4)]
        await asyncio.sleep(0.05)
        for t in ts:
            t.cancel()
        await asyncio.gather(*ts, return_exceptions=True)
        return sem_value()

    v = _chay_dich_vu(cancel_running())
    check("(d) huy khi dang chay -> luot tra du (%r), ket noi dong (con %d)" % (v, KHO.active),
          v == 4 and KHO.active == 0)

    # (e) close treo -> terminate; rut CLOSE_TIMEOUT_S de bo test nhanh, hang that phai la 2 s
    check("(e) CLOSE_TIMEOUT_S = 2", dw_reader.CLOSE_TIMEOUT_S == 2)
    saved = dw_reader.CLOSE_TIMEOUT_S
    dw_reader.CLOSE_TIMEOUT_S = 0.2
    try:
        KHO.reset(close_hang=True)
        t0 = time.monotonic()
        r = _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
        dt = time.monotonic() - t0
        check("(e) close treo -> terminate duoc goi (%d)" % KHO.terminated, KHO.terminated == 1)
        check("(e) close treo -> van tra ket qua, cat o tran (%.2f s)" % dt, isinstance(r, dict) and dt < 1.0)
        check("(e) close treo -> luot tra du (%r), khong ro ket noi" % sem_value(),
              sem_value() == 4 and KHO.active == 0)
        # close treo, bi huy dung luc dang dong -> van terminate, CancelledError ne tiep
        KHO.reset(close_hang=True)
        dw_reader.CLOSE_TIMEOUT_S = 30

        async def cancel_in_close():
            t = asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07"))
            await asyncio.sleep(0.1)
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                return "huy"
            return "khong huy"

        r = _chay_dich_vu(cancel_in_close())
        check("(e) huy khi dang close -> CancelledError (%s), terminate (%d), luot tra (%r)"
              % (r, KHO.terminated, sem_value()), r == "huy" and KHO.terminated == 1 and sem_value() == 4)
        # close binh thuong -> khong terminate
        dw_reader.CLOSE_TIMEOUT_S = saved
        KHO.reset()
        _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
        check("(e) close binh thuong -> khong terminate", KHO.terminated == 0 and KHO.closed == 1)
    finally:
        dw_reader.CLOSE_TIMEOUT_S = saved


# ------------------------------------------------------------------ (f) (g)
def odd_error_cases():
    env()
    # dong ton thieu cot closing_qty -> KeyError trong stock_month (ngoai _run, khong phai DwUnavailable)
    bad = {k: v for k, v in STOCK.items() if k != "closing_qty"}
    n0 = len(CAP.msgs)
    try:
        out = ask(stock_row=bad)
    except Exception as e:  # noqa: BLE001
        out = e
    check("(f) KeyError trong kho -> khong vo cau hoi (%r)" % type(out).__name__, isinstance(out, list))
    check("(f) KeyError trong kho -> duong API", from_api(out) and not from_kho(out))
    check("(f) KeyError -> log WARNING co ten loi",
          any("KeyError" in m and "[DW]" in m for m in CAP.msgs[n0:]))
    check("(f) log khong co token", not any(TOKEN in m for m in CAP.msgs))

    # loi la ngay trong _read_dw (vd bug o closed_period)
    real = dw_reader.closed_period

    async def boom(factory, month):
        raise RuntimeError("bug " + TOKEN)

    dw_reader.closed_period = boom
    try:
        try:
            out = ask()
        except Exception as e:  # noqa: BLE001
            out = e
        check("(f) RuntimeError trong kho -> API (%r)" % type(out).__name__, from_api(out))
        check("(f) RuntimeError -> log khong co noi dung loi (token)", not any(TOKEN in m for m in CAP.msgs))

        # (g) CancelledError tu kho van ne tiep
        async def cancelled(factory, month):
            raise asyncio.CancelledError()

        dw_reader.closed_period = cancelled

        async def call():
            try:
                await ss.SupplyService._read_dw("FAC01", "2026-07")
            except asyncio.CancelledError:
                return "ne tiep"
            return "bi nuot"

        check("(g) CancelledError -> ne tiep qua _read_dw", _chay_dich_vu(call()) == "ne tiep")
    finally:
        dw_reader.closed_period = real

    # (g) huy task _read_dw dang doc kho -> CancelledError, khong bi doi thanh None
    KHO.reset(fetch_delay=5.0)

    async def cancel_read():
        t = asyncio.ensure_future(ss.SupplyService._read_dw("FAC01", "2026-07"))
        await asyncio.sleep(0.05)
        t.cancel()
        try:
            r = await t
        except asyncio.CancelledError:
            return "huy"
        return "tra %r" % (r,)

    dw_reader._period_cache.clear()
    check("(g) huy _read_dw dang chay -> CancelledError", _chay_dich_vu(cancel_read()) == "huy")


# ------------------------------------------------------------------ (h)
def mutation_cases():
    global fails, total, QUIET
    real_has_rows = ss._has_rows
    real_max = dw_reader.DW_MAX_CONCURRENT
    for name, apply, run in (
            ("bo kiem dong rong (_has_rows luon True)",
             lambda: setattr(ss, "_has_rows", lambda resp: True), empty_cases),
            ("bo tran ket noi (DW_MAX_CONCURRENT = 100)",
             lambda: setattr(dw_reader, "DW_MAX_CONCURRENT", 100), concurrency_cases)):
        f0, t0 = fails, total
        QUIET = True
        dw_reader._sem = None
        apply()
        try:
            run()
        except Exception:  # noqa: BLE001
            fails += 1
        finally:
            ss._has_rows = real_has_rows
            dw_reader.DW_MAX_CONCURRENT = real_max
            dw_reader._sem = None
            QUIET = False
        caught = fails - f0
        fails, total = f0, t0
        check("(h) dot bien '%s' -> bo test bat (%d ca hong)" % (name, caught), caught > 0)


def main():
    try:
        env()
        empty_cases()
        concurrency_cases()
        odd_error_cases()
        mutation_cases()
    finally:
        mes_gateway.request = REAL_REQUEST
        dw_reader.asyncpg.connect = REAL_CONNECT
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
