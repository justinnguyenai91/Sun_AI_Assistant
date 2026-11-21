# -*- coding: utf-8 -*-
"""B54s2 sua v1: thu vien tu phan tich DSN (asyncpg, SQLAlchemy, redis-py) in MANH mat khau khi DSN hong ->
loi ket noi / cau hinh chi con TEN LOAI, loi goc khong nam trong __context__/__cause__.

Nhom: thu vien {asyncpg DW_READ_DSN, SQLAlchemy DATABASE_URL, redis-py REDIS_URL} x diem goi {import, lan dung dau,
lan thu lai} x dau ra {thong diep exception, chuoi __context__/__cause__, traceback/stderr, log (supply_service,
redis, meter)}. Moi DSN la GIA, chi tro 127.0.0.1:1 (bi tu choi ngay) -> 0 luot Groq / MES / sun_dw, khong mang.
Soat ca mat khau day du lan MANH >= 4 ky tu (tach o @#?/:%).

Chay: python tests/test_dsn_parse_b54s2.py   (tu thu muc Backend).
"""
import asyncio
import io
import logging
import os
import re
import subprocess
import sys
import time
import traceback
from urllib.parse import unquote

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {"DW_READ_ENABLED": "true", "DW_READ_TIMEOUT_S": "1", "DATABASE_ENABLED": "false", "REDIS_ENABLED": "false",
       "DATABASE_URL": "postgresql://b54s2:x@127.0.0.1:1/khong_co"}
POP = ("DW_READER_PASSWORD", "DW_READ_DSN", "REDIS_URL")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

import asyncpg  # noqa: E402

from app.adapters import dw_reader  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.cache import redis_cache as rc  # noqa: E402
from app.usage import meter  # noqa: E402

total = 0
fails = 0


def check(name, ok):
    global total, fails
    total += 1
    if not ok:
        fails += 1
        print("SAI:", name)


def frags(pw):
    out = {pw, unquote(pw)}
    for p in (pw, unquote(pw)):
        for t in re.split(r"[@#?/:\s%\[\]]", p):
            if len(t) >= 4:
                out.add(t)
    return out


def leaks(pw, text):
    return sorted(v for v in frags(pw) if v in (text or ""))


def chain(e):
    """Moi thong diep trong chuoi __context__/__cause__ + traceback day du."""
    parts, seen, cur = [], set(), e
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        parts.append("%s: %s %r" % (type(cur).__name__, cur, cur.args))
        cur = cur.__cause__ or cur.__context__
    parts.append("".join(traceback.format_exception(type(e), e, e.__traceback__)))
    return "\n".join(parts)


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def capture(lg, fn):
    cap, old = _Cap(), lg.level
    lg.setLevel(logging.DEBUG)
    lg.addHandler(cap)
    try:
        res = fn()
    finally:
        lg.removeHandler(cap)
        lg.setLevel(old)
    return res, "\n".join(cap.lines)


def with_env(k, v, fn):
    old = os.environ.get(k)
    os.environ[k] = v
    try:
        return fn()
    finally:
        if old is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = old


# ------------------------------------------------------------------ asyncpg: DW_READ_DSN hong / khong toi duoc
# (nhom, DSN, mat khau tho). Moi duoi "7Q" de khong trung chu trong log.
DW_CASES = [
    ("'#'", "postgresql://sun_reader:FkDwH#Tail7Q@127.0.0.1:1/sun_core", "FkDwH#Tail7Q"),
    ("'?'", "postgresql://sun_reader:FkDwQ?Tail7Q@127.0.0.1:1/sun_core", "FkDwQ?Tail7Q"),
    ("'/'", "postgresql://sun_reader:FkDwS/Tail7Q@127.0.0.1:1/sun_core", "FkDwS/Tail7Q"),
    ("'@' va ':'", "postgresql://sun_reader:FkDwA@Cd:Tail7Q@127.0.0.1:1/sun_core", "FkDwA@Cd:Tail7Q"),
    ("user email", "postgresql://me@corp.vn:FkDwEm7Q@127.0.0.1:1/sun_core", "FkDwEm7Q"),
    ("cong la chu", "postgresql://r:FkDwPort7Q@127.0.0.1:abcd/sun_core", "FkDwPort7Q"),
    ("IPv6 thieu ']'", "postgresql://r:FkDwBr7Q@[::1/sun_core", "FkDwBr7Q"),
    ("scheme +asyncpg", "postgresql+asyncpg://r:FkDwScheme7Q@127.0.0.1:1/sun_core", "FkDwScheme7Q"),
    ("query la", "postgresql://r:FkDwQp7Q@127.0.0.1:1/sun_core?sslmode=FkDwSsl7Q", "FkDwQp7Q"),
    ("unicode + '#'", "postgresql://r:MậtKhẩu#GiảDw7Q@127.0.0.1:1/sun_core",
     "MậtKhẩu#GiảDw7Q"),
    ("DSN dung, cong dong", "postgresql://r:FkDwOk7Q@127.0.0.1:1/sun_core", "FkDwOk7Q"),
]


def _dw_try(dsn):
    async def go():
        try:
            async with dw_reader._ket_noi():
                return None
        except dw_reader.DwUnavailable as e:
            return e
    return with_env("DW_READ_DSN", dsn, lambda: asyncio.run(go()))


def case_asyncpg():
    for name, dsn, pw in DW_CASES:
        t0 = time.monotonic()
        for lan in ("lan 1", "lan thu lai"):
            e = _dw_try(dsn)
            check("asyncpg %s %s: ra DwUnavailable (%r)" % (name, lan, e), isinstance(e, dw_reader.DwUnavailable))
            if not isinstance(e, dw_reader.DwUnavailable):
                continue
            txt = chain(e)
            check("asyncpg %s %s: thong diep/chuoi loi khong lo %r -> %r" % (name, lan, leaks(pw, txt), str(e)),
                  not leaks(pw, txt))
            check("asyncpg %s %s: khong con loi goc trong __context__/__cause__" % (name, lan),
                  e.__context__ is None and e.__cause__ is None)
            check("asyncpg %s %s: chi ten loai %r" % (name, lan, str(e)),
                  re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*|qua thoi gian", str(e)) is not None)
        check("asyncpg %s: nhanh (%.1fs)" % (name, time.monotonic() - t0), time.monotonic() - t0 < 10)


def case_supply_log():
    """Duong that: _read_dw -> closed_period -> _run -> _ket_noi; log '[DW] fallback' chi ten loai."""
    for name, dsn, pw in DW_CASES[:5]:
        dw_reader._period_cache.clear()
        res, log = capture(ss.logger, lambda: with_env(
            "DW_READ_DSN", dsn, lambda: asyncio.run(ss.SupplyService._read_dw("FAC01", "2026-08"))))
        check("supply %s: ve API (None)" % name, res is None)
        check("supply %s: co dong log fallback %r" % (name, log), "[DW] fallback" in log)
        check("supply %s: log khong lo %r -> %r" % (name, leaks(pw, log), log), not leaks(pw, log))


class _FakeConn:
    async def close(self):
        return None

    def terminate(self):
        return None


def case_body_errors():
    """Sau khi noi duoc: loi SQL cua may chu giu thong diep (da che) de dieu tra; loi khac chi ten loai."""
    real = dw_reader.asyncpg.connect

    async def fake_connect(*a, **k):
        return _FakeConn()

    async def go(exc):
        try:
            async with dw_reader._ket_noi():
                raise exc
        except dw_reader.DwUnavailable as e:
            return str(e)
    dw_reader.asyncpg.connect = fake_connect
    try:
        dsn = "postgresql://r:FkBody7Q@127.0.0.1:1/sun_core"
        m1 = with_env("DW_READ_DSN", dsn, lambda: asyncio.run(go(
            asyncpg.exceptions.UndefinedColumnError('column "qty_x" does not exist (FkBody7Q)'))))
        check("than: loi SQL may chu giu thong diep: %r" % m1, "UndefinedColumnError" in m1 and "qty_x" in m1)
        check("than: loi SQL van che mat khau: %r" % m1, "FkBody7Q" not in m1)
        m2 = with_env("DW_READ_DSN", dsn, lambda: asyncio.run(go(ValueError("FkBodyVal7Q la"))))
        check("than: loi khong phai Postgres chi ten loai: %r" % m2, m2 == "ValueError")
    finally:
        dw_reader.asyncpg.connect = real
    check("than: tra lai asyncpg.connect that", dw_reader.asyncpg.connect is real)


# ------------------------------------------------------------------ SQLAlchemy: DATABASE_URL hong luc import
SA_CASES = [
    ("'@' va ':'", "postgresql://u:FkSaA@Cd:Tail7Q@127.0.0.1:1/d", "FkSaA@Cd:Tail7Q", True),
    ("cong la chu", "postgresql://u:FkSaPort7Q@127.0.0.1:abcd/d", "FkSaPort7Q", None),
    ("scheme la", "foodb://u:FkSaScheme7Q@127.0.0.1:1/d", "FkSaScheme7Q", None),
    ("IPv6 thieu ']'", "postgresql://u:FkSaBr7Q@[::1/d", "FkSaBr7Q", None),
    ("'#' (SQLAlchemy nhan)", "postgresql://u:FkSaH#Tail7Q@127.0.0.1:1/d", "FkSaH#Tail7Q", False),
    ("user email", "postgresql://me@corp.vn:FkSaEm7Q@127.0.0.1:1/d", "FkSaEm7Q", False),
]

_PROBE = r"""
import sys
try:
    import app.models.database as _db
    # E881A: engines are created lazily; the DSN is parsed at the getters.
    _db._get_sync_engine()
    _db._get_async_engine()
    print("IMPORT_OK")
except Exception as e:
    print("LOAI=%s" % type(e).__name__)
    print("MSG=%s" % e)
    print("CTX=%r" % (e.__context__,))
    print("CAUSE=%r" % (e.__cause__,))
    raise
"""


def case_sqlalchemy_import():
    for name, dsn, pw, crash in SA_CASES:
        env = dict(os.environ)
        env["DATABASE_URL"] = dsn
        r = subprocess.run([sys.executable, "-c", _PROBE], cwd=BACKEND, env=env, capture_output=True, text=True,
                           timeout=120)
        out = (r.stdout or "") + (r.stderr or "")
        check("SQLAlchemy %s: stdout/stderr/traceback khong lo %r" % (name, leaks(pw, out)), not leaks(pw, out))
        if crash is True:
            check("SQLAlchemy %s: import nem RuntimeError ten loai (rc=%s) %r" % (name, r.returncode, r.stdout),
                  r.returncode != 0 and "LOAI=RuntimeError" in r.stdout
                  and "MSG=DATABASE_URL is invalid (ValueError)" in r.stdout)
        if crash is False:
            check("SQLAlchemy %s: import van chay (rc=%s)" % (name, r.returncode),
                  r.returncode == 0 and "IMPORT_OK" in r.stdout)
        if r.returncode != 0:
            check("SQLAlchemy %s: loi khoi dong chi RuntimeError, khong loi goc %r" % (name, r.stdout),
                  "LOAI=RuntimeError" in r.stdout and "CTX=None" in r.stdout and "CAUSE=None" in r.stdout
                  and "During handling" not in r.stderr and "direct cause" not in r.stderr)


# ------------------------------------------------------------------ redis-py: REDIS_URL hong / khong toi duoc
RD_CASES = [
    ("'#'", "redis://:FkRdH#Tail7Q@127.0.0.1:1/0", "FkRdH#Tail7Q"),
    ("'@' va ':'", "redis://:FkRdA@Cd:Tail7Q@127.0.0.1:1/0", "FkRdA@Cd:Tail7Q"),
    ("cong la chu", "redis://:FkRdPort7Q@127.0.0.1:abcd/0", "FkRdPort7Q"),
    ("scheme la", "rediz://:FkRdScheme7Q@127.0.0.1:1/0", "FkRdScheme7Q"),
    ("user + '/'", "redis://sun:FkRdS/Tail7Q@127.0.0.1:1/0", "FkRdS/Tail7Q"),
]


def case_redis():
    old_url = rc.REDIS_URL
    try:
        for name, url, pw in RD_CASES:
            rc.REDIS_URL = url
            c = rc.RedisCache()
            c.enabled = True
            _, log = capture(rc.logger, lambda: asyncio.run(c.connect()))
            check("redis %s: tat cache khi hong (%s)" % (name, c.enabled), c.enabled is False)
            check("redis %s: log khong lo %r -> %r" % (name, leaks(pw, log), log), not leaks(pw, log))
            check("redis %s: log chi ten loai %r" % (name, log),
                  re.search(r"cache disabled: [A-Za-z_][A-Za-z0-9_]*$", log) is not None)
    finally:
        rc.REDIS_URL = old_url


# ------------------------------------------------------------------ meter: ghi usage xuong DB hong
def case_meter():
    pw = "FkMeterA@Cd:Tail7Q"
    from contextlib import asynccontextmanager
    from app.models import database as dbm
    real = dbm.get_db_session

    @asynccontextmanager
    async def bad():
        raise ValueError("invalid literal for int() with base 10: 'Tail7Q@127.0.0.1:1' %s" % pw)
        yield None  # noqa

    dbm.get_db_session = bad
    try:
        meter._QUEUE.put(("request", {"request_id": "b54s2"}))
        n, log = capture(meter.logger, lambda: asyncio.run(meter.flush_now()))
    finally:
        dbm.get_db_session = real
        while not meter._QUEUE.empty():
            meter._QUEUE.get_nowait()
    check("meter: flush hong tra 0", n == 0)
    check("meter: log chi ten loai, khong lo %r -> %r" % (leaks(pw, log), log),
          not leaks(pw, log) and log.rstrip().endswith("ValueError"))


try:
    case_asyncpg()
    case_supply_log()
    case_body_errors()
    case_sqlalchemy_import()
    case_redis()
    case_meter()
finally:
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
