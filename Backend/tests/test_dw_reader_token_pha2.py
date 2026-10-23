# -*- coding: utf-8 -*-
"""B10b2 vong 2 — sun-tester co tinh lam hong phan "kiem token song song voi doc kho" (supply_service._stock_from_dw).

  (e) task kho nem loi / treo trong luc token dang kiem; kho treo lau hon token
  (r) token hop le nhung kho rong / ky mo / loi -> duong API
  (c) huy request tu phia client (CancelledError) o moi buoc -> khong ro task, ket noi kho deu dong
  (n) nhieu request dong thoi, token dung va token bi tu choi tron lan -> khong so kho nao lot sang token bi tu choi
  (l) log / loi khong lo token
  (p) asyncpg THAT (container tam sun_test_*): huy giua luc kho dang chay cau -> khong con ket noi sun_backend
Khong goi Groq / MES / sun_dw. Chay: python tests/test_dw_reader_token_pha2.py (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import json
import logging
import os
import secrets
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import asyncpg  # noqa: E402

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

REAL_CONNECT = asyncpg.connect
fails = 0
total = 0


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


def _v4():
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return False
    return hasattr(_ap, "authorization")


def _khai_plan(p):
    """BAI 54 v4: plan["auth"] khong con la nguon token -> moi request gia lap (_one / _cancel_after) KHAI nguoi hoi tu
    token cua chinh no, TRONG task cua no (gather / ensure_future chep ngu canh luc tao -> request song song khong lan).
    Cay truoc v4: khong khai o day (khai dich vu ngoai o _chay)."""
    if not _v4():
        return contextlib.nullcontext()
    from app.adapters import auth_plan as _ap
    a = p.get("auth") if isinstance(p, dict) else None
    return _ap.nguoi_hoi({"mes_token": a.get("mes_token")} if isinstance(a, dict) else {})


def _chay(coro):
    """v4: khai bao nam trong tung request (_khai_plan) -> ngoai KHONG khai. Truoc v4: khai dich vu nhu v3."""
    if _v4():
        return asyncio.run(coro)
    return _chay_dich_vu(coro)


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
GOOD = "tokGood-7b1e-Pha2-XyZ"
BAD = "tokBad-601-Pha2-QwE"


class LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        try:
            self.msgs.append(record.getMessage() + (" " + str(record.exc_info[1]) if record.exc_info else ""))
        except Exception:  # noqa: BLE001
            self.msgs.append(str(record.msg))


CAP = LogCap()
ROOT = logging.getLogger()
ROOT.addHandler(CAP)
ROOT.setLevel(logging.DEBUG)

PERIOD = [{"start_utc": datetime(2026, 6, 30, 9, 11, 1), "end_utc": datetime(2026, 7, 31, 9, 3, 54),
           "start_vn": datetime(2026, 6, 30, 16, 11, 1), "end_vn": datetime(2026, 7, 31, 16, 3, 54)}]
STOCK = [{"material_code": "KHO1", "material_name": "Vat tu kho", "scope": "warehouse", "unit": "PCS",
          "closing_qty": 777}]


# ------------------------------------------------------------------ kho gia
class Kho:
    connects = 0
    open = 0
    closes = 0
    connect_delay = 0.0
    fetch_delay = 0.0
    fetch_exc = None
    period = PERIOD
    stock = STOCK

    @classmethod
    def reset(cls):
        cls.connects = cls.open = cls.closes = 0
        cls.connect_delay = cls.fetch_delay = 0.0
        cls.fetch_exc = None
        cls.period, cls.stock = PERIOD, STOCK


class Conn:
    async def fetch(self, sql, *args):
        if Kho.fetch_delay:
            await asyncio.sleep(Kho.fetch_delay)
        if Kho.fetch_exc is not None:
            raise Kho.fetch_exc
        if "core.dim_period" in sql:
            return list(Kho.period)
        if "core.fact_stock_month" in sql:
            return list(Kho.stock)
        return [("raw_tms_20260918",)]

    async def close(self):
        Kho.open -= 1
        Kho.closes += 1


async def fake_connect(dsn, **kw):
    Kho.connects += 1
    if Kho.connect_delay:
        await asyncio.sleep(Kho.connect_delay)
    Kho.open += 1
    return Conn()


# ------------------------------------------------------------------ MES gia: ma tra ve theo token
class Mes:
    def __init__(self):
        self.reset()

    def reset(self, delay=0.0, codes=None, exc=None):
        self.delay = delay
        self.codes = codes or {GOOD: 200, BAD: 601}
        self.exc = exc
        self.checks = 0
        self.fetches = 0

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        tok = str((headers or {}).get("Authorization") or "").replace("Bearer ", "")
        if (params or {}).get("size") == 1:
            self.checks += 1
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.exc is not None:
                raise self.exc
            code = self.codes.get(tok, 601)
            body = json.dumps({"statusCode": "unauthorized_invalid_token"} if code in (401, 403, 601)
                              else {"data": {"content": [{"material": {"code": "M1"}, "currentQty": 1}],
                                                  "totalPages": 1}})  # B10b3: 200 rong khong con hop le
            return mes_gateway.CachedResponse(code, body)
        self.fetches += 1
        if self.codes.get(tok, 601) in (401, 403, 601):
            return mes_gateway.CachedResponse(601, json.dumps({"statusCode": "unauthorized_invalid_token"}))
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


MES = Mes()


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["MES_FACTORY_BASE_URLS"] = PROD_BASES
    os.environ["DW_READER_PASSWORD"] = "Pw!pha2#x"
    os.environ["DW_READ_TIMEOUT_S"] = "1"


def plan(token=GOOD, factory="TMS"):
    return {"filters": {"factoryCode": factory, "from": "2026-07-01", "to": "2026-07-31"},
            "fixed_params": {"view": "stock"}, "raw_query": "tồn kho tháng 7", "auth": {"mes_token": token}}


def from_kho(out):
    return isinstance(out, list) and any(r.get("Mã vật tư") == "KHO1" or r.get("Tồn kho") == 777 for r in out)


def from_api(out):
    return isinstance(out, list) and any(r.get("Mã vật tư") == "API1" for r in out)


def fresh(delay=0.0, codes=None, exc=None, clear_token=True):
    if clear_token:
        ss._token_cache.clear()
    dw_reader._period_cache.clear()
    MES.reset(delay, codes, exc)
    Kho.reset()
    data_notes.begin()


async def _one(p):
    try:
        with _khai_plan(p):
            return await ss.SupplyService().execute(p)
    except MesAuthError as e:
        return e
    except Exception as e:  # noqa: BLE001
        return e


async def _with_leak(coro_fn):
    """Chay coro_fn(), roi cho 0.3 s; tra (ket qua, so task con song ngoai task hien tai, loi asyncio bi bo quen)."""
    lost = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda _l, ctx: lost.append(ctx.get("message")))
    out = await coro_fn()
    await asyncio.sleep(0.3)
    alive = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    return out, alive, lost


def run(p):
    return _chay(_with_leak(lambda: _one(p)))


# ------------------------------------------------------------------ (e) kho loi / treo trong luc kiem token
def err_cases():
    env()
    # kho nem DwUnavailable (fetch loi) ngay, token con dang kiem 0.5 s, sau do dat -> ve API
    fresh(delay=0.5)
    Kho.fetch_exc = OSError("connection reset")
    (out, alive, lost) = run(plan())
    check("(e) kho loi luc token dang kiem, token dat -> so tu API (%r)" % (out,), from_api(out) and not from_kho(out))
    check("(e) kho loi -> ket noi kho da dong (open=%d)" % Kho.open, Kho.open == 0)
    check("(e) kho loi -> khong ro task / loi bi bo quen (%s, %s)" % (alive, lost), not alive and not lost)

    # kho loi + token bi tu choi -> MesAuthError, khong co loi 'never retrieved'
    fresh(delay=0.5)
    Kho.fetch_exc = OSError("boom")
    (out, alive, lost) = run(plan(BAD))
    check("(e) kho loi + 601 -> MesAuthError (%r)" % (out,), isinstance(out, MesAuthError))
    check("(e) kho loi + 601 -> khong 'exception was never retrieved' (%s)" % lost, not lost and not alive)

    # kho nem loi LA (khong phai DwUnavailable) tu chinh _read_dw, token dat -> phai ve API, khong vo cau hoi
    fresh(delay=0.2)
    orig = dw_reader.closed_period

    async def weird(f, m):
        raise RuntimeError("loi la trong kho")

    dw_reader.closed_period = weird
    try:
        (out, alive, lost) = run(plan())
    finally:
        dw_reader.closed_period = orig
    # Ghi nhan, khong tinh la loi: _read_dw chi bat DwUnavailable (nhu B10a); dw_reader._run da doi moi loi driver
    # thanh DwUnavailable nen loi la chi xay ra khi chinh code xu ly dong hong. Hanh vi giu nguyen tu vong 1.
    print("GHI NHAN (e) loi la trong _read_dw, token dat -> %s" % ("ve API" if from_api(out) else "lan ra: %r" % (out,)))

    # kho treo lau hon token (connect 0.8 s, token 0.1 s dat) -> cho kho, so tu kho
    fresh(delay=0.1)
    Kho.connect_delay = 0.8
    t0 = time.monotonic()
    (out, alive, lost) = run(plan())
    dt = time.monotonic() - t0
    check("(e) kho cham hon token -> so tu kho (%.2f s)" % dt, from_kho(out) and Kho.open == 0)

    # kho treo qua tran ket noi (DW_READ_TIMEOUT_S=1 -> wait_for 2 s), token dat nhanh -> ve API, co tran
    fresh(delay=0.1)
    Kho.connect_delay = 30
    t0 = time.monotonic()
    (out, alive, lost) = run(plan())
    dt = time.monotonic() - t0
    check("(e) kho treo, token dat -> ve API trong ~2 s (%.2f s)" % dt, from_api(out) and dt < 3.5)
    check("(e) kho treo -> khong ro task (%s)" % alive, not alive)

    # kho treo (fetch 30 s) + token bi tu choi nhanh -> MesAuthError ngay, khong cho kho
    fresh(delay=0.1)
    Kho.fetch_delay = 30
    t0 = time.monotonic()
    (out, alive, lost) = run(plan(BAD))
    dt = time.monotonic() - t0
    check("(e) kho treo + 601 -> MesAuthError ngay (%.2f s)" % dt, isinstance(out, MesAuthError) and dt < 1.0)
    check("(e) kho treo + 601 -> ket noi kho dong sau khi huy (open=%d)" % Kho.open, Kho.open == 0)
    check("(e) kho treo + 601 -> khong ro task (%s, %s)" % (alive, lost), not alive and not lost)

    # MES loi mang khi kho da doc xong -> API
    fresh(delay=0.2, exc=OSError("reset"))
    (out, alive, lost) = run(plan())
    check("(e) MES loi mang -> so tu API, khong tu kho", from_api(out) and not from_kho(out))


# ------------------------------------------------------------------ (r) token dat nhung kho rong / ky mo
def empty_cases():
    env()
    fresh(delay=0.1)
    Kho.stock = []
    (out, _, _) = run(plan())
    check("(r) token dat, kho 0 dong -> API (%r)" % (out,), from_api(out))
    fresh(delay=0.1)
    Kho.period = []
    (out, _, _) = run(plan())
    check("(r) token dat, ky mo (khong co dim_period) -> API", from_api(out) and Kho.open == 0)
    fresh(delay=0.1)
    Kho.period = [{"start_utc": None, "end_utc": None, "start_vn": None, "end_vn": None}]
    (out, _, _) = run(plan())
    check("(r) token dat, ky thieu gio -> API", from_api(out))
    fresh(delay=0.1)
    Kho.stock = [{"material_code": "", "material_name": "", "scope": "maintenance", "unit": "", "closing_qty": 1}]
    (out, _, _) = run(plan())
    check("(r) token dat, kho chi dong la -> API (%r)" % (out,), from_api(out) and not from_kho(out))
    fresh(delay=0.1)
    Kho.stock = [{"material_code": "N", "material_name": "n", "scope": "warehouse", "unit": "EA", "closing_qty": "x"}]
    (out, _, _) = run(plan())
    check("(r) token dat, closing_qty hong -> API", from_api(out))


# ------------------------------------------------------------------ (c) client huy request
async def _cancel_after(p, secs):
    with _khai_plan(p):
        t = asyncio.ensure_future(ss.SupplyService().execute(p))
    await asyncio.sleep(secs)
    t.cancel()
    try:
        await t
        return "xong"
    except asyncio.CancelledError:
        return "huy"
    except MesAuthError:
        return "auth"


def cancel_cases():
    env()
    for label, mes_delay, conn_d, fetch_d, at in (
            ("luc dang noi kho", 1.0, 0.5, 0.0, 0.2),
            ("luc kho dang chay cau", 1.0, 0.0, 0.8, 0.2),
            ("sau khi kho xong, MES con kiem", 1.0, 0.0, 0.0, 0.3),
            ("token da dat (cache), kho dang chay cau", 0.0, 0.0, 0.8, 0.2)):
        fresh(delay=mes_delay)
        if label.startswith("token da dat"):
            ss._token_cache[(ss.hashlib.sha256(GOOD.encode()).hexdigest(), "TMS")] = time.monotonic()
        Kho.connect_delay, Kho.fetch_delay = conn_d, fetch_d
        st, alive, lost = _chay(_with_leak(lambda: _cancel_after(plan(), at)))
        check("(c) huy %s -> CancelledError lan ra (%s)" % (label, st), st == "huy")
        check("(c) huy %s -> khong con task song (%s)" % (label, alive), not alive)
        check("(c) huy %s -> ket noi kho da dong (connects=%d open=%d)" % (label, Kho.connects, Kho.open),
              Kho.open == 0)
        check("(c) huy %s -> khong loi asyncio bi bo quen (%s)" % (label, lost), not lost)
        check("(c) huy %s -> khong nho token vao cache khi chua kiem xong" % label,
              label.startswith("token da dat") or not ss._token_cache)


# ------------------------------------------------------------------ (n) dong thoi
def concurrent_cases():
    env()
    fresh(delay=0.3)
    Kho.fetch_delay = 0.05
    toks = [GOOD if i % 2 == 0 else BAD for i in range(30)]

    async def many():
        return await asyncio.gather(*[_one(plan(t)) for t in toks])

    outs, alive, lost = _chay(_with_leak(many))
    leak = [i for i, (t, o) in enumerate(zip(toks, outs)) if t == BAD and not isinstance(o, MesAuthError)]
    good = [i for i, (t, o) in enumerate(zip(toks, outs)) if t == GOOD and from_kho(o)]
    check("(n) 15 token bi tu choi -> deu MesAuthError, khong so kho (lot: %s)" % leak, not leak)
    check("(n) 15 token dat -> deu so tu kho (%d/15)" % len(good), len(good) == 15)
    check("(n) 30 request -> moi ket noi kho deu dong (connects=%d open=%d)" % (Kho.connects, Kho.open),
          Kho.open == 0)
    check("(n) khong ro task / loi bo quen (%d, %s)" % (len(alive), lost[:2]), not alive and not lost)
    check("(n) cache chi co token dat", list(ss._token_cache) ==
          [(ss.hashlib.sha256(GOOD.encode()).hexdigest(), "TMS")])

    # cung token BAD, nha may khac nhau, dong thoi voi GOOD trong cache am
    fresh(delay=0.2, codes={GOOD: 200, BAD: 601})
    ss._token_cache[(ss.hashlib.sha256(GOOD.encode()).hexdigest(), "TMS")] = time.monotonic()

    async def mixed():
        return await asyncio.gather(_one(plan(GOOD, "DJVN")), _one(plan(BAD, "TMS")), _one(plan(GOOD, "TMS")))

    outs, alive, lost = _chay(_with_leak(mixed))
    check("(n) GOOD cache TMS khong mo cua DJVN: DJVN phai kiem lai (checks=%d)" % MES.checks, MES.checks == 2)
    check("(n) BAD giua hai GOOD -> MesAuthError", isinstance(outs[1], MesAuthError))


# ------------------------------------------------------------------ (l) log khong lo token
def log_cases():
    env()
    CAP.msgs.clear()
    for delay, codes, exc in ((0.0, None, None), (0.0, {GOOD: 500}, None), (0.0, None, OSError("x " + GOOD))):
        fresh(delay=delay, codes=codes, exc=exc)
        run(plan())
        run(plan(BAD))
    saved = ss.TOKEN_CHECK_TIMEOUT_S
    ss.TOKEN_CHECK_TIMEOUT_S = 0.1
    try:
        fresh(delay=0.5)
        run(plan())
    finally:
        ss.TOKEN_CHECK_TIMEOUT_S = saved
    leaked = [m for m in CAP.msgs if GOOD in m or BAD in m]
    check("(l) khong dong log nao chua token (%s)" % leaked[:2], not leaked)
    fresh()
    (out, _, _) = run(plan(BAD))
    check("(l) MesAuthError khong chua token (%s)" % out, BAD not in str(out) and BAD not in repr(out))
    check("(l) cache khoa bang sha256, khong token tho", all(BAD not in str(k) and GOOD not in str(k)
                                                            for k in ss._token_cache))


# ------------------------------------------------------------------ (s) bi tu choi: so kho TUYET DOI khong lot
def reject_cases():
    env()
    for code in (401, 403, 601):
        for kho_first in (True, False):
            fresh(delay=0.3 if kho_first else 0.0, codes={GOOD: code})
            if not kho_first:
                Kho.fetch_delay = 0.3
            data_notes.begin()
            (out, alive, lost) = run(plan())
            notes = data_notes.warnings(True, False)
            check("(s) %d (kho %s) -> MesAuthError, khong so kho" % (code, "xong truoc" if kho_first else "sau"),
                  isinstance(out, MesAuthError) and not from_kho(out) and "777" not in str(out))
            check("(s) %d -> khong ghi chu nguon kho (%s)" % (code, notes), not any("kho" in n.lower() for n in notes))
            check("(s) %d -> khong vao cache, ket noi dong" % code, not ss._token_cache and Kho.open == 0)
    # ma la (302 / 204 / 200 voi body loi) -> chi 200 duoc tin; 302 / 204 -> API
    for code in (204, 302, 429):
        fresh(codes={GOOD: code})
        (out, _, _) = run(plan())
        check("(s) ma %d -> khong so kho (%r)" % (code, out), not from_kho(out))


# ------------------------------------------------------------------ (p) asyncpg that, container tam
def real_pg_cases():
    from _fact_base import IMAGE, docker_ok, sh, wait_container

    if not docker_ok():
        check("(p) docker / image sun-postgres khong co — khong chay duoc ca asyncpg that", False)
        return
    cname = "sun_test_" + secrets.token_hex(5)
    pw = secrets.token_hex(12)
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw", "-e", "POSTGRES_PASSWORD=" + pw,
                "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0 or not wait_container(cname):
            check("(p) container tam khong len: %s" % r.stderr.strip()[-200:], False)
            return
        ddl = (
            "CREATE SCHEMA core;"
            "CREATE TABLE core.dim_period(factory text, closing_type text, month text, start_utc timestamp,"
            " end_utc timestamp, start_vn timestamp, end_vn timestamp, src_id int);"
            "INSERT INTO core.dim_period VALUES ('FAC01','INVENTORY','2026-07','2026-06-30 09:00','2026-07-31 09:00',"
            " '2026-06-30 16:00','2026-07-31 16:00',1);"
            "CREATE TABLE core.stock_raw(factory text, month text, material_code text, material_name text,"
            " scope text, unit text, closing_qty numeric);"
            "INSERT INTO core.stock_raw VALUES ('FAC01','2026-07','KHO1','x','warehouse','PCS',777);"
            "CREATE VIEW core.fact_stock_month AS SELECT s.* FROM core.stock_raw s, pg_sleep(3) z;"
        )
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtq", "-v",
                "ON_ERROR_STOP=1", "-c", ddl])
        check("(p) tao bang gia: %s" % r.stderr.strip()[-200:], r.returncode == 0)
        ip = sh(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                 cname]).stdout.strip()
        os.environ["DW_READ_DSN"] = "postgresql://sun_dw@%s:5432/sun_dw" % ip
        os.environ["DW_READER_PASSWORD"] = pw
        os.environ["DW_READ_TIMEOUT_S"] = "3"
        os.environ["DW_READ_ENABLED"] = "true"

        def n_conn():
            q = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc",
                    "SELECT count(*) FROM pg_stat_activity WHERE application_name='sun_backend'"])
            return int(q.stdout.strip() or -1)

        dw_reader.asyncpg.connect = REAL_CONNECT
        try:
            # 601 trong luc kho dang chay cau 3 s -> huy task kho; ket noi phai dong
            fresh(delay=0.5)

            async def go_bad():
                out = await _one(plan(BAD))
                await asyncio.sleep(0.5)
                return out, n_conn()

            (out, n_after), alive, lost = _chay(_with_leak(go_bad))
            check("(p) 601 giua luc kho dang chay cau -> MesAuthError", isinstance(out, MesAuthError))
            check("(p) 601 -> ket noi sun_backend da dong ngay (%d)" % n_after, n_after == 0)
            check("(p) 601 -> khong ro task (%s, %s)" % (alive, lost), not alive and not lost)

            # client huy giua luc kho dang chay cau (token cache am)
            fresh()
            ss._token_cache[(ss.hashlib.sha256(GOOD.encode()).hexdigest(), "TMS")] = time.monotonic()
            dw_reader._period_cache.clear()

            async def go_cancel():
                st = await _cancel_after(plan(), 1.0)
                await asyncio.sleep(0.5)
                return st, n_conn()

            (st, n_after), alive, _ = _chay(_with_leak(go_cancel))
            check("(p) client huy giua cau -> CancelledError (%s)" % st, st == "huy")
            check("(p) client huy giua cau -> ket noi sun_backend da dong (%d)" % n_after, n_after == 0)

            # token dat -> doc that, so tu kho
            fresh(delay=0.2)
            (out, _, _) = run(plan())
            check("(p) token dat -> so tu kho that (%r)" % (out,), from_kho(out))
            time.sleep(0.3)
            check("(p) sau khi doc xong -> 0 ket noi con mo (%d)" % n_conn(), n_conn() == 0)
        finally:
            dw_reader.asyncpg.connect = fake_connect
    finally:
        sh(["docker", "rm", "-f", "-v", cname])


def main():
    real_request = mes_gateway.request
    mes_gateway.request = MES.request
    dw_reader.asyncpg.connect = fake_connect
    try:
        err_cases()
        empty_cases()
        cancel_cases()
        concurrent_cases()
        log_cases()
        reject_cases()
        real_pg_cases()
    finally:
        mes_gateway.request = real_request
        dw_reader.asyncpg.connect = REAL_CONNECT


if __name__ == "__main__":
    try:
        main()
    finally:
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)
