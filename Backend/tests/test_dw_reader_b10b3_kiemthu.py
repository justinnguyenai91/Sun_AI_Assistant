# -*- coding: utf-8 -*-
"""B10b3 — kiem thu doc lap (sun-tester). Khong goi MES / Groq / sun_dw: asyncpg.connect va mes_gateway.request la gia.

  (K1) _has_rows: dang body MES that (data list 8 dong, do 01/10), content, list tran -> True; cac dang rong / la ->
       False; dong toan null -> GHI NHAN (True: dong la dict khac rong).
  (K2) huy dung luc vua acquire xong -> khong mat luot, khong vuot tran
  (K3) het gio dung luc dang cho luot / timeout am / timeout 0 -> DwUnavailable, luot nguyen ven
  (K4) close va terminate cung nem loi (Exception / CancelledError) -> ket qua van tra / huy van ne, luot tra lai
  (K5) _read_dw khong nuot KeyboardInterrupt / SystemExit / CancelledError
  (K6) token dat nhung data 1 dong toan null -> GHI NHAN (mo kho)
  (K7) nhieu event loop trong nhieu thread -> GHI NHAN dinh ket noi (backend chi co 1 vong lap)
Chay: python tests/test_dw_reader_b10b3_kiemthu.py (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import json
import os
import sys
import threading
import time
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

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
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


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
PERIOD = {"start_utc": datetime(2026, 6, 30, 9, 11), "end_utc": datetime(2026, 7, 31, 9, 3),
          "start_vn": datetime(2026, 6, 30, 16, 11), "end_vn": datetime(2026, 7, 31, 16, 3)}
STOCK = {"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS", "closing_qty": 10}


class Kho:
    def __init__(self):
        self.reset()

    def reset(self, fetch_delay=0.0, close_exc=None, term_exc=None):
        self.fetch_delay, self.close_exc, self.term_exc = fetch_delay, close_exc, term_exc
        self.lock = threading.Lock()
        self.active = self.peak = self.connects = self.closed = self.terminated = 0

    async def connect(self, dsn, **kw):
        with self.lock:
            self.connects += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
        return Conn(self)


class Conn:
    def __init__(self, kho):
        self.kho, self.gone = kho, False

    def _end(self):
        with self.kho.lock:
            if not self.gone:
                self.gone = True
                self.kho.active -= 1

    async def fetch(self, sql, *args):
        if self.kho.fetch_delay:
            await asyncio.sleep(self.kho.fetch_delay)
        if "core.dim_period" in sql:
            return [dict(PERIOD)]
        if "core.fact_stock_month" in sql:
            return [dict(STOCK)]
        return [("raw_tms_20260918",)]

    async def close(self):
        if self.kho.close_exc is not None:
            raise self.kho.close_exc
        self.kho.closed += 1
        self._end()

    def terminate(self):
        self.kho.terminated += 1
        if self.kho.term_exc is not None:
            raise self.kho.term_exc
        self._end()


KHO = Kho()
REAL_CONNECT = dw_reader.asyncpg.connect
REAL_REQUEST = mes_gateway.request
TOKEN = "tokKiemThu-B10b3-91af"


class Mes:
    def reset(self, body):
        self.body, self.checks, self.fetches = body, 0, 0

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if (params or {}).get("size") == 1:
            self.checks += 1
            return mes_gateway.CachedResponse(200, self.body)
        self.fetches += 1
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


MES = Mes()
MES.reset("{}")


def env(timeout=None):
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["MES_FACTORY_BASE_URLS"] = PROD_BASES
    os.environ["DW_READER_PASSWORD"] = "x"
    if timeout is None:
        os.environ.pop("DW_READ_TIMEOUT_S", None)
    else:
        os.environ["DW_READ_TIMEOUT_S"] = str(timeout)


def resp(body):
    return mes_gateway.CachedResponse(200, body if isinstance(body, str) else json.dumps(body))


def sem_value():
    return None if dw_reader._sem is None else dw_reader._sem[1]._value


# ------------------------------------------------------------------ K1
REAL_ROW = {"material": {"code": "1100-0001", "name": "Ốc vít M3"}, "currentQty": 120.5, "factoryCode": "TMS",
            "month": "2026-09", "warehouse": {"code": "WH01"}}


def k1():
    real8 = {"statusCode": "success", "data": [dict(REAL_ROW, currentQty=i) for i in range(8)]}
    check("K1 body that (data list 8 dong) -> True", ss._has_rows(resp(real8)))
    check("K1 data list 1 dong, khong statusCode -> True", ss._has_rows(resp({"data": [REAL_ROW]})))
    check("K1 content [dong] + totalPages -> True",
          ss._has_rows(resp({"data": {"content": [REAL_ROW], "totalPages": 3}})))
    check("K1 content o goc (khong co data) -> True (giong _fetch)", ss._has_rows(resp({"content": [REAL_ROW]})))
    check("K1 list tran -> True", ss._has_rows(resp([REAL_ROW])))
    check("K1 [null, dong] -> True", ss._has_rows(resp({"data": [None, REAL_ROW]})))
    check("K1 tieng Han / Unicode trong dong -> True",
          ss._has_rows(resp({"data": [{"material": {"name": "재고 부품"}, "currentQty": 0}]})))
    check("K1 qty am / 0 van la dong -> True", ss._has_rows(resp({"data": [{"currentQty": -3}]})))
    for name, body in (("so", "5"), ("null", "null"), ("chuoi JSON", '"ok"'), ("true", "true"),
                       ("data list so", {"data": [1, 2, 3]}), ("data list chuoi", {"data": ["a"]}),
                       ("data list list", {"data": [[REAL_ROW]]}), ("content null", {"data": {"content": None}}),
                       ("content dict", {"data": {"content": REAL_ROW}}), ("content [{}]", {"data": {"content": [{}]}}),
                       ("data = so 0", {"data": 0}), ("data false", {"data": False}),
                       ("JSON hong", '{"data": [ {"a":1}'), ("BOM + JSON", "﻿{}"),
                       ("dict mot ban ghi (khong content)", {"data": REAL_ROW})):
        try:
            got = ss._has_rows(resp(body))
        except Exception as e:  # noqa: BLE001
            got = "NEM %s" % type(e).__name__
        check("K1 %s -> False (got %r)" % (name, got), got is False)
    nullrow = {"data": [{"material": None, "currentQty": None, "factoryCode": None}]}
    print("GHI NHAN K1 dong toan null -> _has_rows = %r" % ss._has_rows(resp(nullrow)))


# ------------------------------------------------------------------ K2
def k2():
    """5 tac vu: 4 giu luot, tac vu 5 cho. Tha 1 luot va huy tac vu 5 CUNG nhip vong lap (ngay sau khi duoc danh
    thuc, truoc khi no chay lai) -> luot phai quay ve semaphore, tac vu 6 phai lay duoc."""
    env(timeout=5)
    KHO.reset()
    dw_reader._sem = None

    async def main():
        sem = dw_reader._semaphore()
        held = []
        for _ in range(4):
            await sem.acquire()
            held.append(1)
        # tac vu 5 chay _run that, se cho luot
        t5 = asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07"))
        await asyncio.sleep(0.05)
        sem.release()      # danh thuc t5 (future cua t5 da set_result)
        t5.cancel()        # huy truoc khi t5 kip chay lai
        try:
            await t5
            r5 = "xong"
        except asyncio.CancelledError:
            r5 = "huy"
        v_after = sem._value
        t6 = await asyncio.wait_for(dw_reader.stock_month("FAC01", "2026-07"), 3)
        for _ in range(3):
            sem.release()
        return r5, v_after, t6, sem._value

    r5, v_after, t6, v_end = _chay_dich_vu(main())
    check("K2 huy ngay khi vua duoc danh thuc -> t5 bi huy (%s)" % r5, r5 == "huy")
    check("K2 luot cua t5 quay ve semaphore (value %s = 1)" % v_after, v_after == 1)
    check("K2 t6 sau do lay duoc luot va doc xong", isinstance(t6, dict) and t6.get("rows"))
    check("K2 cuoi cung semaphore = 4 (%s)" % v_end, v_end == 4)
    check("K2 khong ro ket noi (con %d)" % KHO.active, KHO.active == 0)

    # Huy SAU khi acquire xong, dang connect/fetch: luot tra lai
    KHO.reset(fetch_delay=1.0)
    dw_reader._sem = None

    async def mid():
        ts = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(6)]
        await asyncio.sleep(0.1)
        for t in ts:
            t.cancel()
        await asyncio.gather(*ts, return_exceptions=True)
        return dw_reader._sem[1]._value

    v = _chay_dich_vu(mid())
    check("K2 huy 6 tac vu (4 dang fetch, 2 dang cho) -> semaphore = 4 (%s)" % v, v == 4)
    check("K2 huy giua fetch -> moi ket noi da dong (con %d)" % KHO.active, KHO.active == 0)


# ------------------------------------------------------------------ K3
def k3():
    # Tha luot dung sat moc het gio cua tac vu cho, quet nhieu do lech
    lost = []
    for off in (-0.02, -0.005, 0.0, 0.002, 0.005, 0.02):
        env(timeout=0.1)  # tran cho luot = 1.1 s
        KHO.reset()
        dw_reader._sem = None

        async def edge():
            sem = dw_reader._semaphore()
            for _ in range(4):
                await sem.acquire()
            t5 = asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07"))
            await asyncio.sleep(1.1 + off)
            sem.release()
            try:
                await t5
                r = "kho"
            except dw_reader.DwUnavailable:
                r = "het gio"
            for _ in range(3):
                sem.release()
            return r, sem._value

        r, v = _chay_dich_vu(edge())
        if v != 4:
            lost.append((off, r, v))
    check("K3 tha luot sat moc het gio (6 do lech) -> semaphore luon = 4 %r" % lost, not lost)

    for tv in ("-5", "0", "-1"):
        env(timeout=tv)
        KHO.reset()
        dw_reader._sem = None

        async def neg():
            try:
                await dw_reader.stock_month("FAC01", "2026-07")
                r = "kho"
            except dw_reader.DwUnavailable:
                r = "DwUnavailable"
            except Exception as e:  # noqa: BLE001
                r = "NEM %s" % type(e).__name__
            return r, dw_reader._sem[1]._value if dw_reader._sem else None

        r, v = _chay_dich_vu(neg())
        check("K3 DW_READ_TIMEOUT_S=%s -> khong vo, luot nguyen (%s, sem %s)" % (tv, r, v),
              r in ("kho", "DwUnavailable") and v == 4 and KHO.active == 0)

    # timeout trong luc cho: 4 giu luot 3 s, 3 tac vu cho voi tran 0.2+1 -> ca 3 het gio, sem cuoi = 4
    env(timeout=0.2)
    KHO.reset(fetch_delay=3.0)
    dw_reader._sem = None

    async def many():
        hold = [asyncio.ensure_future(dw_reader.stock_month("FAC01", "2026-07")) for _ in range(4)]
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        res = await asyncio.gather(*(dw_reader.stock_month("FAC01", "2026-07") for _ in range(3)),
                                   return_exceptions=True)
        dt = time.monotonic() - t0
        for h in hold:
            h.cancel()
        await asyncio.gather(*hold, return_exceptions=True)
        return res, dt, dw_reader._sem[1]._value

    res, dt, v = _chay_dich_vu(many())
    check("K3 3 tac vu cho -> ca 3 DwUnavailable trong ~1.2 s (%.2f s)" % dt,
          all(isinstance(r, dw_reader.DwUnavailable) for r in res) and dt < 2.0)
    check("K3 sau het gio + huy -> semaphore = 4 (%s), khong ro ket noi (%d)" % (v, KHO.active),
          v == 4 and KHO.active == 0)


# ------------------------------------------------------------------ K4
def k4():
    env()
    dw_reader._sem = None
    KHO.reset(close_exc=RuntimeError("close hong"), term_exc=RuntimeError("terminate hong"))
    try:
        got = _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
        r = "kho" if got.get("rows") else "rong"
    except Exception as e:  # noqa: BLE001
        r = "NEM %s" % type(e).__name__
    check("K4 close + terminate cung nem Exception -> van tra so (%s)" % r, r == "kho")
    check("K4 terminate da duoc goi (%d)" % KHO.terminated, KHO.terminated == 1)
    check("K4 luot tra lai (sem %s)" % sem_value(), sem_value() == 4)

    KHO.reset(close_exc=asyncio.CancelledError(), term_exc=RuntimeError("terminate hong"))
    dw_reader._sem = None

    async def c():
        try:
            await dw_reader.stock_month("FAC01", "2026-07")
            return "kho"
        except asyncio.CancelledError:
            return "huy"

    r = _chay_dich_vu(c())
    check("K4 close nem CancelledError + terminate nem -> CancelledError ne tiep (%s)" % r, r == "huy")
    check("K4 ... terminate da goi (%d), luot tra (sem %s)" % (KHO.terminated, sem_value()),
          KHO.terminated == 1 and sem_value() == 4)

    # close nem TimeoutError (vd driver) -> terminate
    KHO.reset(close_exc=TimeoutError("x"))
    dw_reader._sem = None
    got = _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
    check("K4 close nem TimeoutError -> terminate, ket noi khong ro",
          got.get("rows") and KHO.terminated == 1 and KHO.active == 0 and sem_value() == 4)

    # close nem KeyboardInterrupt: phai ne tiep (khong nuot), luot van tra
    KHO.reset(close_exc=KeyboardInterrupt())
    dw_reader._sem = None
    try:
        _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
        r = "nuot"
    except KeyboardInterrupt:
        r = "ne"
    check("K4 close nem KeyboardInterrupt -> ne tiep (%s)" % r, r == "ne")


# ------------------------------------------------------------------ K5
def k5():
    orig = dw_reader.closed_period
    for exc in (KeyboardInterrupt, SystemExit, asyncio.CancelledError, GeneratorExit):
        async def boom(f, m, exc=exc):
            raise exc()

        dw_reader.closed_period = boom
        try:
            out = _chay_dich_vu(ss.SupplyService._read_dw("FAC01", "2026-07"))
            r = "nuot -> %r" % (out,)
        except BaseException as e:  # noqa: BLE001
            r = "ne %s" % type(e).__name__
        finally:
            dw_reader.closed_period = orig
        check("K5 _read_dw khong nuot %s (%s)" % (exc.__name__, r), r.startswith("ne"))
    # Exception thuong (ke ca ValueError trong stock_month) -> None
    orig_s = dw_reader.stock_month

    async def per(f, m):
        return dict(PERIOD)

    async def bad(f, m):
        raise ValueError("so hong")

    dw_reader.closed_period, dw_reader.stock_month = per, bad
    try:
        out = _chay_dich_vu(ss.SupplyService._read_dw("FAC01", "2026-07"))
    finally:
        dw_reader.closed_period, dw_reader.stock_month = orig, orig_s
    check("K5 ValueError trong stock_month -> None (ve API)", out is None)


# ------------------------------------------------------------------ K6
def k6():
    env()
    dw_reader._sem = None
    rows = []
    for name, body in (("dong toan null", {"data": [{"material": None, "currentQty": None}]}),
                       ("dong {'x': null}", {"data": [{"x": None}]})):
        ss._token_cache.clear()
        dw_reader._period_cache.clear()
        MES.reset(json.dumps(body))
        KHO.reset()
        data_notes.begin()
        out = _chay_dich_vu(ss.SupplyService().execute(
            {"filters": {"factoryCode": "FAC01", "from": "2026-07-01", "to": "2026-07-31"},
             "fixed_params": {"view": "stock"}, "raw_query": "tồn kho tháng 7", "auth": {"mes_token": TOKEN}}))
        src = "kho" if any(r.get("material_code") == "A" for r in out) else (
            "API" if any(r.get("material_code") == "API1" for r in out) else "?")
        rows.append((name, src))
    print("GHI NHAN K6 token 200 + 1 dong toan null -> %r" % rows)


# ------------------------------------------------------------------ K7
def k7():
    env()
    KHO.reset(fetch_delay=0.4)
    dw_reader._sem = None
    errs = []

    def worker():
        async def go():
            return await asyncio.gather(*(dw_reader.stock_month("FAC01", "2026-07") for _ in range(6)),
                                        return_exceptions=True)
        try:
            res = _chay_dich_vu(go())
            errs.extend(r for r in res if isinstance(r, BaseException))
        except BaseException as e:  # noqa: BLE001
            errs.append(e)

    th = [threading.Thread(target=worker) for _ in range(3)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    check("K7 3 vong lap song song -> khong loi 'bound to a different event loop' (%r)" % errs[:2], not errs)
    print("GHI NHAN K7 3 vong lap x 6 tac vu -> dinh ket noi %d (tran 4 chi dung trong 1 vong lap)" % KHO.peak)
    # tuan tu nhieu asyncio.run: moi vong lap moi semaphore moi, khong loi
    KHO.reset()
    ok = True
    for _ in range(3):
        try:
            _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
        except BaseException:  # noqa: BLE001
            ok = False
    check("K7 3 asyncio.run tuan tu -> khong loi, sem = 4", ok and sem_value() == 4)


def main():
    dw_reader.asyncpg.connect = KHO.connect
    mes_gateway.request = MES.request
    try:
        k1()
        k2()
        k3()
        k4()
        k5()
        k6()
        k7()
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
