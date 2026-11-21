# -*- coding: utf-8 -*-
"""B54s2 tester doc lap vong 2: loi noi/cau hinh kho (asyncpg) chi ten loai, loi SQL may chu sau khi noi giu
thong diep (da che); SQLAlchemy import boc loi; khong hong luong B09d4 (thieu cot -> API) va B58 (do moi) khi gop.
Moi mat khau o day la GIA. 0 luot Groq / MES / sun_dw; mang chi 127.0.0.1:1 (bi tu choi ngay).

  (a) asyncpg THAT, DSN hong kieu moi ('[' ']' IPv6 thieu ']', '%zz', '\\', mat khau trong query, sslmode la,
      email + '/') -> DwUnavailable: str / args / __context__ / __cause__ / traceback sach; log '[DW] fallback' cua
      SupplyService._read_dw sach; goi lai (thu lai) van sach, luot semaphore tra du.
  (b) asyncpg.connect GIA (khong mang): loi luc noi (InvalidPassword, OSError, treo, huy) chi ten loai / dung loai;
      loi SQL may chu sau khi noi (UndefinedColumnError) giu thong diep (B09d4 can 'UndefinedColumn'), mat khau day du
      trong thong diep may chu bi che; loi khong phai may chu (InterfaceError, ValueError) chi ten loai; dong ket noi.
  (c) app.models.database luc import (subprocess): URL dung van import; '@:' (+asyncpg), cong chu -> RuntimeError
      co ten loai, khong manh, khong 'During handling'; import ca app.app cung sach.
  (d) Gop thu tren BAN CHEP mkdtemp (git merge-tree, khong doi nhanh): B54s+B09d4 -> oee_range thieu cot van ghi
      log 'kho chua dung lai B08b' + test_dw_month_b09d4 DAT; B54s+B58 -> data_freshness._read_factory DSN hong ->
      {"error": True}, log sach + test_b58_* DAT.
  (e) Dot bien tren ban chep mkdtemp: giu thong diep loi noi / bo dieu kien conn / bo boc create_engine -> phai do.

Chay: python tests/test_b54s2_tester2.py   (tu thu muc Backend).
"""
import asyncio
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
from datetime import date
from urllib.parse import unquote

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO = os.path.abspath(os.path.join(BACKEND, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b54s2t2-zz", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "DW_READ_ENABLED": "true", "DW_READ_TIMEOUT_S": "1",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b54s2t2:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READER_PASSWORD", "REDIS_URL", "DW_READ_DSN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

import asyncpg  # noqa: E402
from app.adapters import dw_reader  # noqa: E402

total = 0
fails = 0
GHI_NHAN = []


def check(name, ok):
    global total, fails
    total += 1
    if not ok:
        fails += 1
        print("SAI:", name)


def ghi_nhan(s):
    GHI_NHAN.append(s)
    print("GHI NHAN:", s)


def restore():
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def frags(pw):
    out = set()
    for p in (pw, unquote(pw)):
        for t in re.split(r"[@#?/:\s%\[\]\\&=]", p):
            if len(t) >= 4:
                out.add(t)
    return out


def chain_text(e):
    """str, args, repr, traceback day du (gom chuoi __context__/__cause__)."""
    parts = [str(e), repr(e.args), repr(e)]
    parts.append("".join(traceback.format_exception(type(e), e, e.__traceback__)))
    return "\n".join(parts)


class Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def capture(names):
    cap = Cap()
    for n in names:
        lg = logging.getLogger(n)
        lg.addHandler(cap)
        lg.setLevel(logging.DEBUG)
    return cap


def uncapture(cap, names):
    for n in names:
        logging.getLogger(n).removeHandler(cap)


def sem_value():
    s = dw_reader._sem
    return None if s is None else s[1]._value


# ------------------------------------------------------------------ (a) asyncpg that, DSN hong kieu moi
NEW_DSN = [
    ("'[' trong mat khau", "postgresql://sun_reader:FkDwBr[Tail7Q@127.0.0.1:1/sun_core", "FkDwBr[Tail7Q"),
    ("']' trong mat khau", "postgresql://sun_reader:FkDwSq]Tail7Q@127.0.0.1:1/sun_core", "FkDwSq]Tail7Q"),
    ("'@' roi IPv6 thieu ']'", "postgresql://sun_reader:FkDwV6@[::1:1/sun_core", "FkDwV6@[::1"),
    ("email + '/'", "postgresql://me@corp.vn:FkDwEmSl/Tail7Q@127.0.0.1:1/sun_core", "FkDwEmSl/Tail7Q"),
    ("mat khau trong query + sslmode la", "postgresql://sun_reader@127.0.0.1:1/sun_core?password=FkDwQp7Q&sslmode=FkSsl7Q",
     "FkDwQp7Q"),
    ("'%zz' khong giai ma duoc", "postgresql://sun_reader:FkDwPc%zzTail7Q@127.0.0.1:1/sun_core", "FkDwPc%zzTail7Q"),
    ("'\\' trong mat khau", "postgresql://sun_reader:FkDwBs\\Tail7Q@127.0.0.1:1/sun_core", "FkDwBs\\Tail7Q"),
    ("'#' + '?' cung luc", "postgresql://sun_reader:FkDwHq#a?Tail7Q@127.0.0.1:1/sun_core", "FkDwHq#a?Tail7Q"),
]


def case_asyncpg_real():
    async def one():
        try:
            async with dw_reader._ket_noi():
                return None
        except dw_reader.DwUnavailable as e:
            return e

    from app.adapters.supply_service import get_supply_service
    svc = get_supply_service()
    for name, dsn, pw in NEW_DSN:
        os.environ["DW_READ_DSN"] = dsn
        bad = {pw} | frags(pw)
        try:
            for lan in ("lan 1", "thu lai"):
                t0 = time.monotonic()
                e = asyncio.run(one())
                if e is None:
                    check("(a) %s %s: phai loi (127.0.0.1:1)" % (name, lan), False)
                    continue
                txt = chain_text(e)
                leak = sorted(v for v in bad if v in txt)
                check("(a) %s %s: DwUnavailable sach %r -> %r" % (name, lan, leak, str(e)), not leak)
                check("(a) %s %s: chi ten loai (khong ':' thong diep) %r" % (name, lan, str(e)),
                      re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*|qua thoi gian", str(e)) is not None)
                check("(a) %s %s: __context__/__cause__ = None" % (name, lan),
                      e.__context__ is None and e.__cause__ is None)
                check("(a) %s %s: nhanh (< 4 s, %.1f)" % (name, lan, time.monotonic() - t0),
                      time.monotonic() - t0 < 4)
            # Duong that: SupplyService._read_dw -> closed_period -> _run -> _ket_noi -> log '[DW] fallback'
            names = ("app.adapters.supply_service", "app.adapters.dw_reader")
            cap = capture(names)
            try:
                async def rd():
                    r = await svc._read_dw("FAC01", "2025-11")
                    return r, sem_value()
                res, sv = asyncio.run(rd())
            finally:
                uncapture(cap, names)
            logs = "\n".join(cap.lines)
            leak = sorted(v for v in bad if v in logs)
            check("(a) %s _read_dw -> None (ve API)" % name, res is None)
            check("(a) %s log _read_dw sach %r: %r" % (name, leak, logs[-200:]), not leak)
            check("(a) %s co dong '[DW] fallback' (van chan doan duoc)" % name, "[DW] fallback" in logs)
            check("(a) %s luot semaphore tra du (%r)" % (name, sv), sv == dw_reader.DW_MAX_CONCURRENT)
        finally:
            os.environ.pop("DW_READ_DSN", None)


# ------------------------------------------------------------------ (b) asyncpg.connect gia
class FakeConn:
    closed = 0

    def __init__(self, exc=None, rows=None):
        self.exc, self.rows = exc, rows if rows is not None else [[1]]

    async def fetch(self, sql, *a):
        if self.exc is not None:
            raise self.exc
        return self.rows

    async def close(self):
        FakeConn.closed += 1

    def terminate(self):
        FakeConn.closed += 1


def with_connect(fake_connect, coro_fn):
    orig = asyncpg.connect
    asyncpg.connect = fake_connect
    try:
        return asyncio.run(coro_fn())
    finally:
        asyncpg.connect = orig


async def _run_one():
    try:
        out = await dw_reader._run((dw_reader.ALL_SQL_FIRST, ()))
        return ("ok", out, sem_value())
    except dw_reader.DwUnavailable as e:
        return ("dw", e, sem_value())


def case_fake():
    pw = "FkFakePw7Q"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader:%s@sun_dw:5432/sun_core" % pw
    dw_reader.ALL_SQL_FIRST = next(iter(dw_reader.ALL_SQL))
    try:
        def conn_raises(exc):
            async def f(*a, **k):
                raise exc
            return f

        def conn_ok(exc=None, rows=None):
            async def f(*a, **k):
                return FakeConn(exc, rows)
            return f

        # Loi luc noi: chi ten loai, du thong diep may chu co mat khau
        for exc, want in (
                (asyncpg.exceptions.InvalidPasswordError('password authentication failed for user "sun_reader" %s' % pw),
                 "InvalidPasswordError"),
                (asyncpg.exceptions.InvalidCatalogNameError('database "FkCat7Qdb" does not exist'), "InvalidCatalogNameError"),
                (OSError("Multiple exceptions: [Errno 111] Connect call failed ('FkHost7Q', 5432)"), "OSError"),
                (asyncpg.exceptions.ClientConfigurationError("bad option FkOpt7Q"), "ClientConfigurationError")):
            kind, e, sv = with_connect(conn_raises(exc), _run_one)
            txt = chain_text(e) if kind == "dw" else ""
            check("(b) noi loi %s -> DwUnavailable(%r) dung ten loai: %r" % (type(exc).__name__, want, str(e)),
                  kind == "dw" and str(e) == want)
            check("(b) noi loi %s: khong mang thong diep goc (%s)" % (want, "FkCat7Qdb/FkHost7Q/FkOpt7Q/pw"),
                  kind == "dw" and not any(s in txt for s in (pw, "FkCat7Qdb", "FkHost7Q", "FkOpt7Q")))
            check("(b) noi loi %s: luot tra du (%r)" % (want, sv), sv == dw_reader.DW_MAX_CONCURRENT)

        # Treo luc noi -> qua thoi gian
        async def hang(*a, **k):
            await asyncio.sleep(30)
        t0 = time.monotonic()
        kind, e, sv = with_connect(hang, _run_one)
        check("(b) noi treo -> 'qua thoi gian' (%r, %.1fs)" % (str(e), time.monotonic() - t0),
              kind == "dw" and str(e) == "qua thoi gian" and time.monotonic() - t0 < 4)
        check("(b) noi treo: luot tra du", sv == dw_reader.DW_MAX_CONCURRENT)

        # Huy giua luc noi: CancelledError di tiep, luot tra
        async def cancel_case():
            async def slow(*a, **k):
                await asyncio.sleep(30)
            orig = asyncpg.connect
            asyncpg.connect = slow
            try:
                t = asyncio.ensure_future(_run_one())
                await asyncio.sleep(0.1)
                t.cancel()
                try:
                    await t
                    return "khong huy", sem_value()
                except asyncio.CancelledError:
                    return "huy", sem_value()
            finally:
                asyncpg.connect = orig
        r, sv = asyncio.run(cancel_case())
        check("(b) huy luc noi: CancelledError di tiep (%s), luot tra du (%r)" % (r, sv),
              r == "huy" and sv == dw_reader.DW_MAX_CONCURRENT)

        # Loi SQL may chu SAU khi noi: giu thong diep (B09d4 do 'UndefinedColumn' / 'ideal_minutes'), mat khau che
        FakeConn.closed = 0
        kind, e, sv = with_connect(conn_ok(asyncpg.exceptions.UndefinedColumnError(
            'column f.ideal_minutes does not exist')), _run_one)
        msg = str(e)
        check("(b) sau noi UndefinedColumnError giu thong diep: %r" % msg,
              kind == "dw" and "UndefinedColumn" in msg and "ideal_minutes" in msg)
        check("(b) sau noi: da dong ket noi (%d)" % FakeConn.closed, FakeConn.closed == 1)
        kind, e, sv = with_connect(conn_ok(asyncpg.exceptions.UndefinedTableError(
            'relation "x" does not exist; dsn postgresql://sun_reader:%s@sun_dw/sun_core' % pw)), _run_one)
        check("(b) sau noi PostgresError co mat khau day du -> bi che: %r" % str(e),
              kind == "dw" and pw not in chain_text(e).split("Traceback")[0] and "UndefinedTableError" in str(e))
        check("(b) sau noi PostgresError co mat khau: str(DwUnavailable) khong co mat khau", pw not in str(e))
        # Loi khong phai may chu sau khi noi: chi ten loai
        for exc in (asyncpg.exceptions.InterfaceError("the server expects 2 arguments, FkIf7Q"),
                    ValueError("FkVal7Q khong doc duoc")):
            kind, e, sv = with_connect(conn_ok(exc), _run_one)
            check("(b) sau noi %s -> chi ten loai %r" % (type(exc).__name__, str(e)),
                  kind == "dw" and str(e) == type(exc).__name__)
            ctx = chain_text(e)
            if "FkIf7Q" in ctx or "FkVal7Q" in ctx:
                ghi_nhan("loi trong THAN khoi `async with _ket_noi()` (sau khi noi) nam trong __context__ cua "
                         "DwUnavailable (co che __aexit__ cua with); khong mang DSN, chi la thong diep cua loi than (%s)"
                         % type(exc).__name__)
        # Than tu nem qua gio / DwUnavailable
        async def body_timeout():
            try:
                async with dw_reader._ket_noi():
                    raise asyncio.TimeoutError()
            except dw_reader.DwUnavailable as e:
                return str(e)
        r = with_connect(conn_ok(), body_timeout)
        check("(b) than qua gio -> 'qua thoi gian' (%r)" % r, r == "qua thoi gian")

        async def body_dw():
            try:
                async with dw_reader._ket_noi():
                    raise dw_reader.DwUnavailable("giu nguyen x")
            except dw_reader.DwUnavailable as e:
                return str(e)
        r = with_connect(conn_ok(), body_dw)
        check("(b) than nem DwUnavailable -> giu nguyen (%r)" % r, r == "giu nguyen x")
        # Thanh cong van tra hang (khong hoi quy)
        kind, out, sv = with_connect(conn_ok(rows=[[7]]), _run_one)
        check("(b) thanh cong tra hang %r, luot du %r" % (out if kind == "ok" else str(out), sv),
              kind == "ok" and out == [[[7]]] and sv == dw_reader.DW_MAX_CONCURRENT)

        # 3 x DW_MAX_CONCURRENT loi xen ke trong mot vong lap -> luot khong ro
        async def many():
            res = []
            for i in range(3 * dw_reader.DW_MAX_CONCURRENT):
                f = conn_raises(ValueError("FkLoop7Q")) if i % 2 else conn_ok(ValueError("x"))
                orig = asyncpg.connect
                asyncpg.connect = f
                try:
                    res.append(await _run_one())
                finally:
                    asyncpg.connect = orig
            return res, sem_value()
        res, sv = asyncio.run(many())
        check("(b) %d loi lien tiep: deu DwUnavailable('ValueError'), luot du %r" % (len(res), sv),
              all(k == "dw" and str(e) == "ValueError" for k, e, _ in res) and sv == dw_reader.DW_MAX_CONCURRENT)
    finally:
        os.environ.pop("DW_READ_DSN", None)


# ------------------------------------------------------------------ (c) SQLAlchemy luc import
def _import(dsn, mod="app.models.database", cwd=BACKEND):
    env = dict(os.environ)
    env["DATABASE_URL"] = dsn
    # E881A: engines are created lazily, so the DSN is parsed at the getters;
    # call them after the import to reach the same parse as the startup path.
    code = ("import %s\nimport app.models.database as _db\n"
            "_db._get_sync_engine()\n_db._get_async_engine()\n" % mod)
    r = subprocess.run([sys.executable, "-c", code], cwd=cwd, env=env,
                       capture_output=True, text=True, timeout=180)
    return r.returncode, (r.stderr or "") + (r.stdout or "")


def case_sqlalchemy():
    rc, out = _import("postgresql://u:FkOk7Q@127.0.0.1:1/d")
    check("(c) URL dung: import duoc (rc=%s) %r" % (rc, out[-200:]), rc == 0)
    for name, dsn, pw in (
            ("+asyncpg '@:'", "postgresql+asyncpg://u:FkSaX@Cd:Tail7Q@127.0.0.1:1/d", "FkSaX@Cd:Tail7Q"),
            ("cong chu", "postgresql://u:FkPort7Qx@127.0.0.1:abcd/d", "FkPort7Qx"),
            ("email + '@:'", "postgresql://me@corp.vn:FkEmX@Cd:Tail7Q@127.0.0.1:1/d", "FkEmX@Cd:Tail7Q")):
        rc, out = _import(dsn)
        leak = sorted(v for v in {pw} | frags(pw) if v in out)
        last = out.strip().splitlines()[-1] if out.strip() else ""
        check("(c) %s: import loi (rc=%s) khong manh %r: %r" % (name, rc, leak, last[:150]), not leak)
        if rc != 0:
            check("(c) %s: RuntimeError co ten loai (chan doan): %r" % (name, last[:150]),
                  "RuntimeError" in last and re.search(r"\([A-Za-z]+\)", last) is not None)
            check("(c) %s: khong 'During handling' / 'direct cause'" % name,
                  "During handling" not in out and "direct cause" not in out)
    # Duong khoi dong that: import app.app (uvicorn import cai nay)
    pw = "FkApp@Cd:Tail7Q"
    rc, out = _import("postgresql://u:%s@127.0.0.1:1/d" % pw, mod="app.app")
    leak = sorted(v for v in {pw} | frags(pw) if v in out)
    check("(c) import app.app DATABASE_URL '@:' khong manh %r (rc=%s)" % (leak, rc), not leak and rc != 0)


# ------------------------------------------------------------------ (d) gop thu tren ban chep mkdtemp
def _merged_copy(branch, tmp):
    r = subprocess.run(["git", "-C", REPO, "merge-tree", "--write-tree", "HEAD", branch],
                       capture_output=True, text=True, timeout=120)
    tree = (r.stdout or "").split("\n")[0].strip()
    if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", tree):
        return None, "merge-tree rc=%s %r" % (r.returncode, (r.stdout + r.stderr)[-300:])
    tar = os.path.join(tmp, "src.tar")
    a = subprocess.run(["git", "-C", REPO, "archive", "-o", tar, tree, "Backend", "docs"],
                       capture_output=True, text=True, timeout=120)
    if a.returncode != 0:
        return None, a.stderr[-300:]
    with tarfile.open(tar) as tf:
        tf.extractall(os.path.join(tmp, "src"), filter="data")
    return os.path.join(tmp, "src", "Backend"), ""


def _plain_copy(ref, tmp):
    tar = os.path.join(tmp, "src.tar")
    a = subprocess.run(["git", "-C", REPO, "archive", "-o", tar, ref, "Backend", "docs"],
                       capture_output=True, text=True, timeout=120)
    if a.returncode != 0:
        return None, a.stderr[-300:]
    with tarfile.open(tar) as tf:
        tf.extractall(os.path.join(tmp, "src"), filter="data")
    return os.path.join(tmp, "src", "Backend"), ""


_PROBE_B09D4 = r"""
import asyncio, logging, os, sys
sys.path.insert(0, os.getcwd())
os.environ["DW_READ_DSN"] = "postgresql://sun_reader:FkMg7Qpw@sun_dw:5432/sun_core"
os.environ["DW_READ_TIMEOUT_S"] = "1"
import asyncpg
from datetime import date
from app.adapters import dw_reader
lines = []
class H(logging.Handler):
    def emit(self, r): lines.append(r.getMessage())
lg = logging.getLogger("app.adapters.dw_reader"); lg.addHandler(H()); lg.setLevel(logging.DEBUG)
class C:
    async def fetch(self, *a): raise asyncpg.exceptions.UndefinedColumnError("column f.ideal_minutes does not exist")
    async def close(self): pass
    def terminate(self): pass
async def ok(*a, **k): return C()
asyncpg.connect = ok
async def go():
    try:
        await dw_reader.oee_range("FAC01", date(2025, 11, 1), date(2025, 11, 30))
        return "khong loi"
    except dw_reader.DwUnavailable as e:
        return str(e)
print("KQ1=" + asyncio.run(go()))
print("LOG1=" + str(any("B08b" in l for l in lines)))
lines.clear()
async def bad(*a, **k): raise ValueError("invalid literal for int() with base 10: 'FkMg7Qpw'")
asyncpg.connect = bad
print("KQ2=" + asyncio.run(go()))
print("LOG2=" + str(any("B08b" in l for l in lines)))
"""

_PROBE_B58 = r"""
import asyncio, logging, os, sys
sys.path.insert(0, os.getcwd())
os.environ["DW_READ_DSN"] = "postgresql://sun_reader:FkB58H#Tail7Q@127.0.0.1:1/sun_core"
os.environ["DW_READ_TIMEOUT_S"] = "1"
from app.services import data_freshness as df
lines = []
class H(logging.Handler):
    def emit(self, r): lines.append(r.getMessage())
for n in ("app.services.data_freshness", "app.adapters.dw_reader"):
    lg = logging.getLogger(n); lg.addHandler(H()); lg.setLevel(logging.DEBUG)
r = asyncio.run(df._read_factory("FAC01"))
print("KQ=" + repr(r))
print("LOG=" + repr(lines))
"""


def _run_in(src, args, timeout=900):
    env = dict(os.environ)
    env.pop("DW_READ_DSN", None)
    return subprocess.run([sys.executable] + args, cwd=src, env=env, capture_output=True, text=True,
                          timeout=timeout)


def _verdict(out):
    for ln in reversed(out.splitlines()):
        if ln.startswith("DAT") or ln.startswith("HONG"):
            return ln
    return ""


def case_merge():
    tmp = tempfile.mkdtemp(prefix="b54s2t2_")
    try:
        # B54s + B09d4
        os.makedirs(os.path.join(tmp, "a"))
        src, err = _merged_copy("sun/B09d4", os.path.join(tmp, "a"))
        check("(d) gop B54s+B09d4 sach xung dot: %s" % err, src is not None)
        if src:
            r = _run_in(src, ["-c", _PROBE_B09D4], 180)
            kq = dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln[:5])
            check("(d) B09d4 gop: thieu cot -> DwUnavailable con 'UndefinedColumn' (%r)" % kq.get("KQ1"),
                  "UndefinedColumn" in kq.get("KQ1", ""))
            check("(d) B09d4 gop: log 'kho chua dung lai B08b' van ghi (%r)" % kq.get("LOG1"), kq.get("LOG1") == "True")
            check("(d) B09d4 gop: loi noi -> chi ten loai, khong manh (%r)" % kq.get("KQ2"),
                  kq.get("KQ2") == "ValueError" and "FkMg7Qpw" not in r.stdout)
            check("(d) B09d4 gop: loi noi KHONG bi nham la thieu cot (%r)" % kq.get("LOG2"), kq.get("LOG2") == "False")
            if not kq:
                print("   stderr:", r.stderr[-400:])
            r = _run_in(src, ["tests/test_dw_month_b09d4.py"])
            check("(d) B09d4 gop: test_dw_month_b09d4 %r" % _verdict(r.stdout), _verdict(r.stdout).startswith("DAT"))
        # B54s + B58
        os.makedirs(os.path.join(tmp, "b"))
        src, err = _merged_copy("sun/B58", os.path.join(tmp, "b"))
        check("(d) gop B54s+B58 sach xung dot: %s" % err, src is not None)
        if src:
            r = _run_in(src, ["-c", _PROBE_B58], 180)
            kq = [ln for ln in r.stdout.splitlines() if ln.startswith("KQ=")]
            lg = [ln for ln in r.stdout.splitlines() if ln.startswith("LOG=")]
            check("(d) B58 gop: DSN '#' -> {'error': True} (%r)" % kq, kq == ["KQ={'error': True}"])
            bad = {"FkB58H#Tail7Q"} | frags("FkB58H#Tail7Q")
            check("(d) B58 gop: log sach, co ten loai (%r)" % lg,
                  bool(lg) and not any(v in r.stdout + r.stderr for v in bad) and "ValueError" in lg[0])
            # Moc so sanh: chinh nhanh sun/B58 (B58 tester v1 dang HONG rieng) -> ban gop khong duoc them dong SAI
            base = os.path.join(tmp, "c")
            os.makedirs(base)
            bsrc, berr = _plain_copy("sun/B58", base)
            for t in ("tests/test_b58_do_moi.py", "tests/test_b58_tester.py"):
                r = _run_in(src, [t])
                rb = _run_in(bsrc, [t]) if bsrc else None
                sai = {ln.strip() for ln in r.stdout.splitlines() if ln.startswith("SAI")}
                sai_b = {ln.strip() for ln in rb.stdout.splitlines() if ln.startswith("SAI")} if rb else set()
                them = sorted(sai - sai_b)
                check("(d) B58 gop: %s %r (sun/B58 rieng %r) — khong them dong SAI: %r"
                      % (t, _verdict(r.stdout), _verdict(rb.stdout) if rb else berr, them[:3]),
                      bool(_verdict(r.stdout)) and rb is not None and not them)
    finally:
        shutil.rmtree(tmp)


# ------------------------------------------------------------------ (e) dot bien tren ban chep
_MUT_PROBE = r"""
import asyncio, os, sys
sys.path.insert(0, os.getcwd())
os.environ["DW_READ_TIMEOUT_S"] = "1"
import asyncpg
from app.adapters import dw_reader
out = []
async def one():
    try:
        async with dw_reader._ket_noi():
            return "khong loi"
    except dw_reader.DwUnavailable as e:
        import traceback
        return str(e) + "".join(traceback.format_exception(type(e), e, e.__traceback__))
os.environ["DW_READ_DSN"] = "postgresql://sun_reader:FkMuH#Tail7Q@127.0.0.1:1/sun_core"
out.append(asyncio.run(one()))
os.environ["DW_READ_DSN"] = "postgresql://sun_reader:FkMuPw7Q@sun_dw:5432/sun_core"
async def ip(*a, **k): raise asyncpg.exceptions.InvalidPasswordError("auth failed Tail7Q")
asyncpg.connect = ip
out.append(asyncio.run(one()))
class C:
    async def fetch(self, *a): raise asyncpg.exceptions.InterfaceError("iface Tail7Q")
    async def close(self): pass
    def terminate(self): pass
async def ok(*a, **k): return C()
asyncpg.connect = ok
async def two():
    try:
        await dw_reader._run((next(iter(dw_reader.ALL_SQL)), ()))
        return "khong loi"
    except dw_reader.DwUnavailable as e:
        return str(e)
out.append(asyncio.run(two()))
print("KQ=" + str(any("Tail7Q" in o or "FkMuH" in o for o in out)))
"""


def case_mutants():
    dw = "app/adapters/dw_reader.py"
    db = "app/models/database.py"
    muts = [
        ("goc", None, None, None),
        ("giu thong diep loi noi", dw, "                fail = type(e).__name__",
         "                fail = \"%s: %s\" % (type(e).__name__, _scrub(str(e)))"),
        ("bo dieu kien conn", dw, "if conn is not None and isinstance(e, asyncpg.PostgresError):",
         "if isinstance(e, asyncpg.PostgresError):"),
        ("moi loi sau noi giu thong diep", dw, "if conn is not None and isinstance(e, asyncpg.PostgresError):",
         "if conn is not None:"),
        ("bo boc create_engine", db, "        err_type = type(e).__name__", "        raise"),
        ("giu thong diep DSN", db, "        err_type = type(e).__name__", "        err_type = str(e)"),
    ]
    tmp = tempfile.mkdtemp(prefix="b54s2t2m_")
    try:
        for label, f, old, new in muts:
            src = os.path.join(tmp, label.replace(" ", "_"))
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(src, "app"))
            if f:
                p = os.path.join(src, f)
                with open(p, encoding="utf-8") as fh:
                    text = fh.read()
                if old not in text:
                    check("(e) %s: tim thay cho dot bien" % label, False)
                    continue
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(text.replace(old, new, 1))
            if f == db:
                rc, out = _import("postgresql://u:FkMuDb@Cd:Tail7Q@127.0.0.1:1/d", cwd=src)
                leaked = "Tail7Q" in out
            else:
                r = _run_in(src, ["-c", _MUT_PROBE], 180)
                kq = [ln for ln in r.stdout.splitlines() if ln.startswith("KQ=")]
                leaked = kq == ["KQ=True"]
                if not kq:
                    print("   stderr:", r.stderr[-300:])
                if label == "goc":
                    rc, out = _import("postgresql://u:FkMuDb@Cd:Tail7Q@127.0.0.1:1/d", cwd=src)
                    leaked = leaked or "Tail7Q" in out or not kq
            if label == "goc":
                check("(e) ban chep goc khong lo", not leaked)
            else:
                check("(e) dot bien '%s' bi bat (lo)" % label, leaked)
    finally:
        shutil.rmtree(tmp)


try:
    case_asyncpg_real()
    case_fake()
    case_sqlalchemy()
    case_merge()
    case_mutants()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
if GHI_NHAN:
    print("GHI NHAN (NEN SUA SAU, khong tinh do): %d" % len(GHI_NHAN))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
