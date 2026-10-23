# -*- coding: utf-8 -*-
"""B10a — backend doc kho sun_core: ton cuoi ky cua ky INVENTORY da dong (app/adapters/dw_reader.py + supply_service).

Phan thuan (asyncpg.connect gia, MES gia dem so lan goi):
  (a) ky dong -> doc kho, MES 0 lan; tach don vi, khong cong khac scope, khong cot "Tồn tại nhà máy"
  (b) quay ve API: ky mo, *_CLOUD, DW_READ_ENABLED=false, khong token, loi ket noi, qua gio, DSN rong, kho 0 dong
  (c) SQL chi doc core.*, chi cau hang so; tham so ket noi (timeout 3, command_timeout 5, statement_timeout, ten app)
  (d) mat khau khong lot vao log / loi; ghi chu dung khoang gio VN + ngay ban sao; cache ky 10 phut
Phan docker (container tam sun_test_*): dung mes_core that tu fixture, dat view core.* len tren, chay that 2 cau SQL
bang role sun_reader qua TCP + mat khau.

Chay:  python tests/test_dw_reader_backend.py   (tu thu muc Backend). Khong goi Groq / MES. Khong dung sun_dw.
"""
import contextlib
import asyncio
import io
import logging
import os
import re
import secrets
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: run()/ca kho goi thang SupplyService().execute va dw_reader, plan khong token = che do dich vu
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

# ------------------------------------------------------------------ gia lap
PERIOD = [{"start_utc": datetime(2026, 6, 30, 9, 11, 1), "end_utc": datetime(2026, 7, 31, 9, 3, 54),
           "start_vn": datetime(2026, 6, 30, 16, 11, 1), "end_vn": datetime(2026, 7, 31, 16, 3, 54)}]
STOCK = [
    {"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS", "closing_qty": 10},
    {"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "KG", "closing_qty": 2.5},
    {"material_code": "A", "material_name": "Vat tu A", "scope": "line", "unit": "PCS", "closing_qty": 3},
    {"material_code": "B", "material_name": "Vat tu B", "scope": "supplier", "unit": "EA", "closing_qty": 7},
]


class Fake:
    """asyncpg.connect gia: ghi lai tham so ket noi va moi cau SQL."""

    def __init__(self):
        self.reset()

    def reset(self, period=PERIOD, stock=STOCK, snap="raw_tms_20260918", exc=None, sleep=0.0):
        self.period, self.stock, self.snap, self.exc, self.sleep = period, stock, snap, exc, sleep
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
        if "core.dim_period" in sql:
            return list(self.f.period)
        if "core.fact_stock_month" in sql:
            return list(self.f.stock)
        return [(self.f.snap,)]

    async def close(self):
        self.f.closed += 1


FAKE = Fake()
# dw_reader.asyncpg LA module asyncpg -> giu ham that truoc khi thay, phan docker tra lai
REAL_CONNECT = dw_reader.asyncpg.connect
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


def plan(factory="TMS", token="tok-user", raw="tồn kho tháng 7", month_from="2026-07-01"):
    p = {"filters": {"factoryCode": factory, "from": month_from, "to": "2026-07-31"},
         "fixed_params": {"view": "stock"}, "raw_query": raw}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return p


def run(p, **fake):
    """Mot cau hoi: xoa cache ky, dat kho gia, chay supply_service. Tra (rows, so lan goi MES, canh bao vi)."""
    dw_reader._period_cache.clear()
    FAKE.reset(**fake)
    MES_CALLS.clear()
    data_notes.begin()
    rows = _chay_dich_vu(ss.SupplyService().execute(p))
    return rows, len(MES_CALLS), data_notes.warnings(True, False)


def pure():
    # (a) ky dong -> kho
    env()
    rows, mes, warn = run(plan())
    check("(a) ky dong: MES goi 0 lan (%d)" % mes, mes == 0)
    check("(a) mot ket noi cho ky, mot cho ton (%d)" % FAKE.connects, FAKE.connects == 2 and FAKE.closed == 2)
    by = {(r["Mã vật tư"], r["Đơn vị"]): r for r in rows}
    check("(a) tach don vi: A/PCS, A/KG, B/EA %s" % sorted(by), sorted(by) == [("A", "KG"), ("A", "PCS"), ("B", "EA")])
    check("(a) A/PCS kho 10, line 3 — khong cong", by.get(("A", "PCS"), {}).get("Tồn kho") == 10
          and by[("A", "PCS")]["Tồn trên line"] == 3)
    check("(a) A/KG kho 2.5, khong cong vao PCS", by.get(("A", "KG"), {}).get("Tồn kho") == 2.5
          and by[("A", "KG")]["Tồn trên line"] == 0)
    check("(a) B/EA NCC 7", by.get(("B", "EA"), {}).get("Tồn ở NCC") == 7)
    check("(a) khong cot tong khac scope", all("Tồn tại nhà máy" not in r and "Khả dụng" not in r for r in rows))
    check("(a) factoryCode giu routing key nhu duong API (TMS)", all(r.get("factoryCode") == "TMS" for r in rows))
    check("(a) ten vat tu tu kho", by[("A", "PCS")]["Tên vật tư"] == "Vat tu A")
    check("(a) khong dong API lot vao", not any(r["Mã vật tư"] == "API1" for r in rows))
    note = [w for w in warn if "closing_qty" in w]
    check("(d) ghi chu hien len canh bao: %s" % warn, len(note) == 1)
    n = note[0] if note else ""
    check("(d) ghi chu khoang gio VN 30/06/2026 16:11 -> 31/07/2026 16:03: %s" % n,
          "từ 30/06/2026 16:11 đến 31/07/2026 16:03 (giờ VN)" in n)
    check("(d) ghi chu so chot ky + nguon kho ban sao 18/09", "số chốt kỳ (closing_qty)" in n and "kho FAC01 (MES production), bản sao 18/09" in n)
    check("(d) ghi chu tieng Anh", any("closing_qty" in w for w in data_notes.warnings(False, False)))
    check("(a) tham so cau ky: FAC01, 2026-07", FAKE.sqls and FAKE.sqls[0][1] == ("FAC01", "2026-07"))

    # (c) tham so ket noi
    dsn, kw = FAKE.kwargs[0]
    check("(c) timeout 3, command_timeout 5: %s" % {k: v for k, v in kw.items() if k != "password"},
          kw.get("timeout") == 3 and kw.get("command_timeout") == 5)
    check("(c) statement_timeout 5000 + application_name sun_backend",
          kw.get("server_settings") == {"statement_timeout": "5000", "application_name": "sun_backend"})
    check("(c) mat khau qua tham so rieng, khong ghep vao DSN", kw.get("password") == PW and PW not in dsn)
    src = open(dw_reader.__file__, encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
    check("(c) khong dung pool", "create_pool" not in code and "Pool" not in code)
    check("(c) moi cau chay deu la hang so", all(s in dw_reader.ALL_SQL for s, _ in FAKE.sqls))

    # (c) SQL chi doc core.*
    for s in dw_reader.ALL_SQL:
        rels = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I)
        check("(c) quan he chi core.*: %r" % rels, all(r.startswith("core.") for r in rels))
        check("(c) chi SELECT: %s" % s[:40], s.lstrip().upper().startswith("SELECT") and ";" not in s)
    check("(c) SQL ky loc INVENTORY", "closing_type = 'INVENTORY'" in dw_reader.SQL_CLOSED_PERIOD)
    check("(c) SQL ton gom theo vat tu, scope, don vi; bo maintenance",
          "GROUP BY material_code, scope, unit" in dw_reader.SQL_STOCK_MONTH
          and "maintenance" not in dw_reader.SQL_STOCK_MONTH and "closing_qty" in dw_reader.SQL_STOCK_MONTH)
    check("(c) cau la bi tu choi", _raises(dw_reader._run(("SELECT 1 FROM public.t_hr_employee", ()))))

    # (a2) chi hoi ton tren line
    rows, mes, _ = run(plan(raw="tồn trên line tháng 7"))
    check("(a2) chi line: 1 dong A/PCS 3, khong cot NCC %s" % rows,
          mes == 0 and len(rows) == 1 and rows[0]["Tồn trên line"] == 3 and "Tồn ở NCC" not in rows[0])

    # (b) quay ve API
    rows, mes, warn = run(plan(), period=[])
    check("(b) ky mo -> API 3 lan (%d), khong ghi chu kho" % mes, mes == 3 and not any("closing_qty" in w for w in warn))
    check("(b) ky mo -> khong doc ton trong kho", not any("fact_stock_month" in s for s, _ in FAKE.sqls))
    rows, mes, _ = run(plan(factory="FAC01_CLOUD"))
    check("(b) FAC01_CLOUD -> API, khong noi kho (%d, %d)" % (mes, FAKE.connects), mes == 3 and FAKE.connects == 0)
    rows, mes, _ = run(plan(factory="FAC01"))
    check("(b) FAC01 (MES test, B10d) -> API", mes == 3 and FAKE.connects == 0)
    env(enabled="false")
    rows, mes, _ = run(plan())
    check("(b) DW_READ_ENABLED=false -> API, khong noi kho", mes == 3 and FAKE.connects == 0)
    env(enabled=None)
    rows, mes, _ = run(plan())
    check("(b) DW_READ_ENABLED thieu -> mac dinh tat", mes == 3 and FAKE.connects == 0)
    env()
    rows, mes, _ = run(plan(token=None))
    check("(b) khong token -> API, khong noi kho", mes == 3 and FAKE.connects == 0)
    rows, mes, _ = run(plan(token="  "))
    check("(b) token rong -> API", mes == 3 and FAKE.connects == 0)
    env(dsn="")
    CAP.msgs.clear()
    rows, mes, _ = run(plan())
    check("(b) DSN rong -> API, khong noi kho", mes == 3 and FAKE.connects == 0)
    check("(b) DSN rong -> log [DW] fallback", any(m.startswith("[DW] fallback") and "DSN" in m for m in CAP.msgs))
    env()
    CAP.msgs.clear()
    err = OSError("could not connect postgresql://sun_reader:%s@sun_dw:5432/sun_core password=%s" % (PW, PW))
    rows, mes, warn = run(plan(), exc=err)
    check("(b) loi ket noi -> API", mes == 3 and rows and rows[0]["Mã vật tư"] == "API1")
    check("(b) loi ket noi -> log [DW] fallback OSError", any(m.startswith("[DW] fallback OSError") for m in CAP.msgs))
    check("(d) mat khau khong vao log: %s" % CAP.msgs, not any(PW in m for m in CAP.msgs))
    check("(b) loi ket noi -> khong ghi chu kho", not any("closing_qty" in w for w in warn))
    env(dsn="postgresql://sun_reader:%s@sun_dw:5432/sun_core" % "dsnPw9x", pw="")
    CAP.msgs.clear()
    run(plan(), exc=OSError("auth failed for postgresql://sun_reader:dsnPw9x@sun_dw:5432/sun_core dsnPw9x"))
    check("(d) mat khau trong DSN cung bi che: %s" % CAP.msgs, CAP.msgs and not any("dsnPw9x" in m for m in CAP.msgs))
    env()
    CAP.msgs.clear()
    rows, mes, _ = run(plan(), exc=asyncio.TimeoutError())
    check("(b) qua gio (driver) -> API + log", mes == 3 and any("[DW] fallback qua thoi gian" in m for m in CAP.msgs))
    env(timeout="0.1")
    CAP.msgs.clear()
    rows, mes, _ = run(plan(), sleep=5)
    check("(b) connect treo -> wait_for cat, API", mes == 3 and any("qua thoi gian" in m for m in CAP.msgs))
    env()
    rows, mes, _ = run(plan(), stock=[])
    check("(b) kho 0 dong ton cho ky dong -> API", mes == 3)
    rows, mes, _ = run(plan(), stock=[dict(STOCK[0], closing_qty="abc")])
    check("(b) closing_qty hong -> API", mes == 3)

    # (d) ngay ban sao khong doc duoc -> van dung kho, ghi "khong ro ngay"
    rows, mes, warn = run(plan(), snap=None)
    check("(d) khong co comment ban sao -> 'không rõ ngày'", mes == 0 and any("bản sao không rõ ngày" in w for w in warn))
    rows, mes, warn = run(plan(factory="DJVN"), snap="raw_djvn_20260929")
    check("(d) DJVN doc schema core_djvn, ban sao 29/09",
          mes == 0 and ("core_djvn",) in [a for _, a in FAKE.sqls] and any("bản sao 29/09" in w for w in warn))

    # (d) cache ky 10 phut: lan hai khong hoi lai dim_period
    dw_reader._period_cache.clear()
    FAKE.reset()
    _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    check("(d) cache ky: 1 ket noi cho 2 lan hoi (%d)" % FAKE.connects, FAKE.connects == 1)
    dw_reader._period_cache[("FAC01", "2026-07")] = (dw_reader._period_cache[("FAC01", "2026-07")][0] - 601,
                                                     None)
    _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
    check("(d) cache het han sau 10 phut -> hoi lai", FAKE.connects == 2)


def _raises(coro):
    try:
        _chay_dich_vu(coro)
    except dw_reader.DwUnavailable:
        return True
    return False


# ------------------------------------------------------------------ docker
def docker_part():
    from app.dw import build_core as bc
    from app.dw import load_raw as lr
    from _fact_base import DB, ENV_KEYS, docker_ok, insert, restore_env, sh, start_db

    if not docker_ok():
        check("docker / image sun-postgres khong co — ca docker khong chay duoc", False)
        return
    dw_reader.asyncpg.connect = REAL_CONNECT
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS + (bc.READER_PW_ENV,)}
    pw = "R" + secrets.token_hex(10)
    try:
        if not start_db(cname, check):
            return
        for i, ty in enumerate(("INVENTORY", "PRODUCTION")):
            insert(DB, "t_md_period_closing", "FAC01", i_period_closing_item_id=1 + i, i_item=ty, i_rank=i + 1,
                   i_type=ty, i_state="RUNNING")
        insert(DB, "t_period_closing", "FAC01", period_closing_id=101, i_period_closing_item_id=1, month="2026-07",
               start_time="2026-06-30 09:11:01", process_time="2026-07-31 09:03:54", status="DONE",
               i_state="RUNNING", number_of_run=1, i_type="x", item="x", process="x")
        wh, ln, sp = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier"))

        def stk(tbl, sid, **kw):
            base = {tbl[2:] + "_id": sid, "month": "2026-07", "material_id": "40", "material_code": "M1",
                    "material_desc": "m1", "unit_id": "EA", "closing_qty": 1, "current_qty": 777,
                    "i_state": "RUNNING"}
            base.update(kw)
            insert(DB, tbl, "FAC01", **base)

        # B09c2b2: ton kho lay ma danh muc qua material_id -> danh muc phai co vat tu '40' = M1
        insert(DB, "t_md_material_master", "FAC01", i_material_master_id=40, i_code="M1", i_name="m1",
               i_state="RUNNING", i_material_id="40")
        stk(wh, 1, closing_qty=10, stock="K1")
        stk(wh, 2, closing_qty=5, stock="K2")            # hai kho -> gom thanh 15
        stk(wh, 3, closing_qty=2.5, unit_id="kg ")       # don vi khac -> dong rieng
        stk(ln, 4, closing_qty=3, line="L1")
        stk(sp, 5, closing_qty=7, material_code="M2", supplier="S1")
        os.environ[bc.READER_PW_ENV] = pw
        bc.build_db(DB, "FAC01")
        # sun_core that: core.<bang> la view UNION hai nha may. Day chi dung lop view mong tren mes_core cua DB tam
        # de chay DUNG hai cau hang so tren cot/kieu that do build_core sinh ra.
        lr.psql("CREATE SCHEMA core; CREATE SCHEMA core_tms; "
                "COMMENT ON SCHEMA core_tms IS 'raw_tms_20260918'; "
                "CREATE VIEW core.dim_period AS SELECT * FROM mes_core.dim_period; "
                "CREATE VIEW core.fact_stock_month AS SELECT * FROM mes_core.fact_stock_month; "
                "GRANT USAGE ON SCHEMA core TO sun_reader; "
                "GRANT SELECT ON ALL TABLES IN SCHEMA core TO sun_reader", DB)
        ip = sh(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                 cname]).stdout.strip()
        env(dsn="postgresql://sun_reader@%s:5432/%s" % (ip, DB), pw=pw, timeout="10")
        dw_reader._period_cache.clear()
        try:
            per = _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
        except dw_reader.DwUnavailable as e:
            check("[docker] sun_reader doc core.dim_period qua TCP: %s" % e, False)
            return
        check("[docker] ky 2026-07: gio VN = UTC + 7 %s" % per,
              per and per["start_vn"] == datetime(2026, 6, 30, 16, 11, 1)
              and per["end_vn"] == datetime(2026, 7, 31, 16, 3, 54))
        check("[docker] ky mo 2026-08 -> None", _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-08")) is None)
        got = _chay_dich_vu(dw_reader.stock_month("FAC01", "2026-07"))
        rs = sorted((r["material_code"], r["scope"], r["unit"], r["closing_qty"]) for r in got["rows"])
        check("[docker] ton gom theo (vat tu, scope, don vi): %s" % rs,
              rs == [("M1", "line", "EA", 3.0), ("M1", "warehouse", "EA", 15.0), ("M1", "warehouse", "KG", 2.5),
                     ("M2", "supplier", "EA", 7.0)])
        check("[docker] ban sao 18/09: %r" % got["snapshot"], got["snapshot"] == "18/09")
        env(dsn="postgresql://sun_reader@%s:5432/%s" % (ip, DB), pw=pw + "sai", timeout="10")
        CAP.msgs.clear()
        dw_reader._period_cache.clear()
        try:
            _chay_dich_vu(dw_reader.closed_period("FAC01", "2026-07"))
            check("[docker] sai mat khau phai loi", False)
        except dw_reader.DwUnavailable as e:
            check("[docker] sai mat khau -> DwUnavailable khong chua mat khau: %s" % e, pw not in str(e))
        # role chi doc: cau la ngoai core bi tu choi ngay o Python, khong toi DB
        check("[docker] cau ngoai hang so bi chan", _raises(dw_reader._run(("SELECT 1 FROM public.t_hr_employee", ()))))
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        restore_env(saved)
        dw_reader.asyncpg.connect = FAKE.connect


def main():
    try:
        pure()
        docker_part()
    finally:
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
