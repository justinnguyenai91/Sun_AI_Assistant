# -*- coding: utf-8 -*-
"""B10a — ca co tinh lam hong dw_reader + supply_service view stock (kiem thu doc lap, sun-tester).

Chi gia lap (asyncpg.connect gia, MES gia). Khong docker, khong Groq, khong MES, khong sun_dw.
Chay:  python tests/test_dw_reader_pha.py   (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import logging
import os
import sys
import time
import traceback
from datetime import datetime
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: run()/ca token goi thang SupplyService().execute/_stock_from_dw, auth la/rong = che do dich vu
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


PW = "Pw!b10a#secret"
DSN_ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")
SAVED = {k: os.environ.get(k) for k in DSN_ENV}


class LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


CAP = LogCap()
for _name in ("app.adapters.dw_reader", "app.adapters.supply_service"):
    _lg = logging.getLogger(_name)
    _lg.addHandler(CAP)
    _lg.setLevel(logging.DEBUG)
    _lg.propagate = False

PERIOD = [{"start_utc": datetime(2026, 6, 30, 9, 11, 1), "end_utc": datetime(2026, 7, 31, 9, 3, 54),
           "start_vn": datetime(2026, 6, 30, 16, 11, 1), "end_vn": datetime(2026, 7, 31, 16, 3, 54)}]
STOCK = [
    {"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS", "closing_qty": 10},
    {"material_code": "A", "material_name": "Vat tu A", "scope": "line", "unit": "PCS", "closing_qty": 3},
    {"material_code": "B", "material_name": "Vat tu B", "scope": "supplier", "unit": "EA", "closing_qty": 7},
]


class Fake:
    def __init__(self):
        self.reset()

    def reset(self, period=PERIOD, stock=STOCK, snap="raw_tms_20260918", exc=None, sleep=0.0,
              fetch_sleep=0.0, fail_on=None):
        self.period, self.stock, self.snap, self.exc, self.sleep = period, stock, snap, exc, sleep
        self.fetch_sleep, self.fail_on = fetch_sleep, fail_on
        self.connects, self.kwargs, self.sqls, self.closed = 0, [], [], 0

    async def connect(self, dsn, **kw):
        self.connects += 1
        self.kwargs.append((dsn, kw))
        if self.sleep:
            await asyncio.sleep(self.sleep)
        if self.exc is not None:
            raise self.exc
        return Conn(self)


class Conn:
    def __init__(self, f):
        self.f = f

    async def fetch(self, sql, *args):
        self.f.sqls.append((sql, args))
        if self.f.fetch_sleep:
            await asyncio.sleep(self.f.fetch_sleep)
        if self.f.fail_on and self.f.fail_on in sql:
            raise RuntimeError("loi giua chung postgresql://sun_reader:%s@sun_dw/x" % PW)
        if "core.dim_period" in sql:
            # gia lap postgres: tham so chi la gia tri, khop dung chuoi '2026-07'
            return list(self.f.period) if args[1] == "2026-07" or args[1] == "2025-12" else []
        if "core.fact_stock_month" in sql:
            return list(self.f.stock)
        return [(self.f.snap,)]

    async def close(self):
        self.f.closed += 1


FAKE = Fake()
dw_reader.asyncpg.connect = FAKE.connect
MES_CALLS = []


async def fake_fetch(self, factory, path, params, token=None):
    MES_CALLS.append(path)
    return [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]


ss.SupplyService._fetch = fake_fetch


async def fake_token_ok(self, factory, token, month):
    return True


# B10b2: kiem token MES co bo rieng (test_dw_reader_token.py); o day giu nghia cu "co token la doc kho"
ss.SupplyService._token_ok = fake_token_ok


def env(enabled="true", dsn="postgresql://sun_reader@sun_dw:5432/sun_core", pw=PW, timeout=None):
    for k, v in (("DW_READ_ENABLED", enabled), ("DW_READ_DSN", dsn), ("DW_READER_PASSWORD", pw),
                 ("DW_READ_TIMEOUT_S", timeout)):
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def plan(factory="TMS", auth="default", raw="tồn kho tháng 7", month_from="2026-07-01"):
    p = {"filters": {"factoryCode": factory, "from": month_from, "to": "2026-07-31"},
         "fixed_params": {"view": "stock"}, "raw_query": raw}
    if auth == "default":
        p["auth"] = {"mes_token": "tok-user"}
    elif auth is not None:
        p["auth"] = auth
    return p


def run(p, **fake):
    dw_reader._period_cache.clear()
    FAKE.reset(**fake)
    MES_CALLS.clear()
    CAP.msgs.clear()
    data_notes.begin()
    # BAI 54 v4: token nguoi hoi CHI tu khai bao -> khai tu auth cua plan nhu cua vao that (plan["auth"] bi bo qua)
    from app.adapters import auth_plan as _ap
    a = p.get("auth")
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    with _ap.nguoi_hoi(ctx):
        rows = asyncio.run(ss.SupplyService().execute(p))
    return rows, len(MES_CALLS), data_notes.warnings(True, False)


def err_of(coro):
    try:
        _chay_dich_vu(coro)
    except dw_reader.DwUnavailable as e:
        return e
    return None


def main():
    env()
    # ---------------- SQL injection qua month / factory
    for bad in ("2026-08; drop table core.dim_period", "2026-08' OR '1'='1", "2026-13", "2026-7", "", "None"):
        rows, mes, _ = run(plan(month_from=bad + "-01" if bad else ""))
        sqls = [s for s, _ in FAKE.sqls]
        check("[inj] month %r: chi SQL hang so (%s)" % (bad, sqls), all(s in dw_reader.ALL_SQL for s in sqls))
        check("[inj] month %r: SQL khong chua gia tri nguoi dung" % bad,
              not any("drop" in s.lower() or "'1'='1" in s for s in sqls))
        check("[inj] month %r -> API (ky khong khop) mes=%d" % (bad, mes), mes == 3)
    rows, mes, _ = run(plan(month_from="2026-08; drop table x"))
    check("[inj] month doc tu from[:7] -> tham so '2026-08' %s" % FAKE.sqls,
          FAKE.sqls and FAKE.sqls[0][1] == ("FAC01", "2026-08"))
    rows, mes, _ = run(plan(factory="FAC01'; DROP TABLE core.dim_period; --"))
    check("[inj] factory la -> khong noi kho", FAKE.connects == 0 and mes == 3)
    e = err_of(dw_reader.closed_period("FAC01", None))
    check("[inj] closed_period(month=None) khong no ngoai DwUnavailable", e is None)
    check("[inj] month None -> tham so chuoi 'None' (khong khop ky)", FAKE.sqls and FAKE.sqls[-1][1] == ("FAC01", "None"))

    # ---------------- ranh gioi nam
    rows, mes, warn = run(plan(month_from="2025-12-01"))
    check("[nam] 2025-12 -> tham so ('FAC01','2025-12'), doc kho", FAKE.sqls[0][1] == ("FAC01", "2025-12") and mes == 0)
    check("[nam] ghi chu thang 2025-12", any("Tồn kho tháng 2025-12" in w for w in warn))

    # ---------------- token
    for label, auth in (("rong", {"mes_token": ""}), ("khoang trang", {"mes_token": " \t\n"}),
                        ("None", {"mes_token": None}), ("auth dict rong", {}), ("khong auth", None)):
        # B111 (luat B1): luot hoi khong token -> CanDangNhapMes TRUOC moi luot MES va kho (khong con "-> API bang
        # token dich vu" nhu truoc). Y do ca giu: khong token thi KHONG noi kho; them: 0 luot MES.
        from app.adapters import auth_plan as _ap
        try:
            run(plan(auth=auth))
            ok = False
            label += " KHONG nem CanDangNhapMes"
        except _ap.CanDangNhapMes:
            ok = FAKE.connects == 0 and len(MES_CALLS) == 0
        except Exception as ex:  # noqa: BLE001
            ok = False
            label += " NO %r" % ex
        check("[token] %s -> CanDangNhapMes, 0 luot MES, khong noi kho (connects %d, mes %d)"
              % (label, FAKE.connects, len(MES_CALLS)), ok)
    # auth khong phai dict: execute() (ma cu, dong _REQ_TOKEN.set) no truoc; rieng _stock_from_dw phai tra None
    for auth in ("tok", ["tok"]):
        FAKE.reset()
        r = _chay_dich_vu(ss.SupplyService()._stock_from_dw({"auth": auth}, "TMS", "2026-07", ""))
        check("[token] _stock_from_dw auth=%r -> None, khong noi kho" % (auth,), r is None and FAKE.connects == 0)
    rows, mes, _ = run(plan(auth={"token": "abc"}))
    check("[token] khoa 'token' cung duoc -> doc kho", mes == 0 and FAKE.connects == 2)

    # ---------------- factory
    for f in ("fac01", "djvn1", " FAC01", "FAC02", "DJVN1_CLOUD"):
        rows, mes, _ = run(plan(factory=f))
        check("[factory] %r -> API (an toan), khong noi kho" % f, FAKE.connects == 0 and mes == 3)

    # ---------------- ky dong nhung 0 dong / chi dong rac
    rows, mes, warn = run(plan(), stock=[])
    check("[0 dong] -> API, khong ghi chu kho", mes == 3 and not any("closing_qty" in w for w in warn))
    junk = [{"material_code": "", "material_name": "x", "scope": "warehouse", "unit": "EA", "closing_qty": 1},
            {"material_code": "Z", "material_name": "z", "scope": "maintenance", "unit": "EA", "closing_qty": 1}]
    rows, mes, warn = run(plan(), stock=junk)
    check("[rac] chi dong ma rong / scope la -> khong tra bang rong kem ghi chu kho (rows=%s mes=%d)" % (rows, mes),
          not (rows == [] and mes == 0))

    # ---------------- kho treo
    env(timeout="0.2")
    t0 = time.monotonic()
    rows, mes, _ = run(plan(), sleep=60)
    dt = time.monotonic() - t0
    check("[treo] connect treo 60s -> API sau %.1fs (<3s)" % dt, mes == 3 and dt < 3)
    env()
    t0 = time.monotonic()
    rows, mes, _ = run(plan(), fetch_sleep=60)
    dt = time.monotonic() - t0
    check("[treo] fetch treo 60s -> API sau %.1fs (<8s), dong ket noi (%d)" % (dt, FAKE.closed),
          mes == 3 and dt < 8 and FAKE.closed == 1)
    for tv in ("-1", "abc", "nan", "0"):
        env(timeout=tv)
        try:
            rows, mes, _ = run(plan())
            ok = mes in (0, 3)
        except Exception as ex:  # noqa: BLE001
            ok = False
            tv += " NO %r" % ex
        check("[timeout] DW_READ_TIMEOUT_S=%s khong lam no cau hoi" % tv, ok)
    env()

    # ---------------- loi giua chung
    rows, mes, warn = run(plan(), fail_on="obj_description")
    check("[giua chung] cau thu 2 loi -> API, khong ghi chu kho, dong ket noi (closed=%d)" % FAKE.closed,
          mes == 3 and not any("closing_qty" in w for w in warn) and FAKE.closed == 2)
    check("[giua chung] khong lot mat khau vao log %s" % CAP.msgs, not any(PW in m for m in CAP.msgs))
    rows, mes, warn = run(plan(), fail_on="fact_stock_month")
    check("[giua chung] cau ton loi sau khi ky ok -> API", mes == 3 and FAKE.connects == 2)

    # ---------------- cache
    dw_reader._period_cache.clear()
    FAKE.reset(exc=OSError("down"))
    err_of(dw_reader.closed_period("FAC01", "2026-07"))
    FAKE.reset()
    per = _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    check("[cache] loi khong bi cache: lan sau hoi lai duoc", per is not None and FAKE.connects == 1)
    dw_reader._period_cache.clear()
    FAKE.reset(period=[])
    _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    FAKE.reset()  # ky vua dong
    v = _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    check("[cache] None giu trong 10 phut (chap nhan theo thiet ke)", v is None and FAKE.connects == 0)
    k = ("FAC01", "2026-07")
    dw_reader._period_cache[k] = (dw_reader._period_cache[k][0] - dw_reader.PERIOD_CACHE_S - 1, None)
    v = _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    check("[cache] het 10 phut -> thay ky vua dong", v is not None and FAKE.connects == 1)
    dw_reader._period_cache.clear()
    FAKE.reset()
    _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    _chay_dich_vu(dw_reader.closed_period("DJVN1", "2026-07"))
    check("[cache] khoa theo nha may: DJVN1 khong dung cache FAC01", FAKE.connects == 2)

    # ---------------- mat khau o moi duong loi
    for label, exc in (("OSError", OSError("x postgresql://sun_reader:%s@h/db pw=%s" % (PW, PW))),
                       ("ValueError dai", ValueError("a" * 190 + PW)),
                       ("KeyError", KeyError(PW))):
        FAKE.reset(exc=exc)
        dw_reader._period_cache.clear()
        e = err_of(dw_reader.closed_period("FAC01", "2026-07"))
        tb = "".join(traceback.format_exception(type(e), e, e.__traceback__)) if e else ""
        check("[pw] %s: str/repr/traceback khong co mat khau" % label,
              e is not None and PW not in str(e) and PW not in repr(e) and PW not in tb)
        check("[pw] %s: khong con giu exception goc qua __cause__" % label, e is not None and e.__cause__ is None)
    # mat khau co '@' nam trong DSN (khong ma hoa URL)
    pw_at = "p@ss:W0rd"
    env(dsn="postgresql://sun_reader:%s@sun_dw:5432/sun_core" % pw_at, pw="")
    FAKE.reset(exc=OSError("cannot parse postgresql://sun_reader:%s@sun_dw:5432/sun_core" % pw_at))
    dw_reader._period_cache.clear()
    e = err_of(dw_reader.closed_period("FAC01", "2026-07"))
    check("[pw] mat khau chua '@' trong DSN bi che het: %s" % e, e is not None and "ss:W0rd" not in str(e))
    env()

    # ---------------- so lieu la
    odd = [{"material_code": "N", "material_name": "n", "scope": "warehouse", "unit": "EA", "closing_qty": -4.5},
           {"material_code": "D", "material_name": "d", "scope": "warehouse", "unit": "KG", "closing_qty": Decimal("1.005")},
           {"material_code": "U", "material_name": "u", "scope": "warehouse", "unit": None, "closing_qty": 2},
           {"material_code": "U", "material_name": "u", "scope": "line", "unit": "", "closing_qty": 1},
           {"material_code": "Q", "material_name": None, "scope": "line", "unit": "EA", "closing_qty": None}]
    rows, mes, _ = run(plan(), stock=odd)
    by = {(r["material_code"], r["unit"]): r for r in rows}
    check("[so] so am giu nguyen -4.5 (khong giau)", by.get(("N", "EA"), {}).get("stock_qty") == -4.5)
    check("[so] Decimal doc duoc", ("D", "KG") in by)
    check("[so] don vi None va '' gop cung dong (kho 2, line 1)",
          by.get(("U", ""), {}).get("stock_qty") == 2 and by[("U", "")]["line_stock_qty"] == 1)
    check("[so] closing_qty None -> 0, van co dong", ("Q", "EA") in by)

    # ---------------- vua line vua NCC
    qcols = {"stock_qty", "line_stock_qty", "supplier_stock_qty"}
    both = [{"material_code": "A", "material_name": "a", "scope": "line", "unit": "EA", "closing_qty": 1},
            {"material_code": "A", "material_name": "a", "scope": "supplier", "unit": "EA", "closing_qty": 2}]
    rows = ss.SupplyService()._view_stock_dw(both, "FAC01", "tồn trên line và nhà cung cấp tháng 7")
    check("[loc] 'tren line va NCC': moi dong con it nhat mot cot so luong (%s)" % rows,
          all(qcols & set(r) for r in rows))

    # ---------------- tieng Anh / Han
    rows, mes, _ = run(plan(raw="inventory stock for july"))
    check("[en] cau tieng Anh van doc kho, du 3 cot", mes == 0 and rows and qcols <= set(rows[0]))
    rows, mes, _ = run(plan(raw="7월 재고"))
    check("[ko] cau tieng Han van doc kho", mes == 0 and rows)

    # ---------------- ky thieu gio
    rows, mes, warn = run(plan(), period=[{"start_utc": None, "end_utc": None, "start_vn": None, "end_vn": None}])
    n = [w for w in warn if "closing_qty" in w]
    # Dieu phoi vong 2 (B10a): ky thieu gio VN coi nhu chua dong -> quay ve API, khong ghi chu kho
    check("[ghi chu] ky thieu gio -> quay ve API, khong ghi chu kho (mes=%d, %s)" % (mes, n), mes == 3 and not n)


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
