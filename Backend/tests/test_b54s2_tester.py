# -*- coding: utf-8 -*-
"""B54s2 tester doc lap vong 1: che mat khau DSN theo GIA TRI (DATABASE_URL/REDIS_URL/DW_READ_DSN), loi ket noi /
cau hinh DB-Redis chi ghi ten loai loi. Moi mat khau o day la GIA. 0 luot Groq / MES / sun_dw, khong ket noi mang.

  (a) theo nhom: user email; mat khau co '@' '#' '?' '/' ':' '%40' unicode khoang trang; xuat hien tran / repr /
      trong DSN / traceback chuoi loi / bytes / DSN da ma hoa lai -> khong con mat khau day du.
  (b) loi THU VIEN THAT (khong mang): asyncpg phan tich DW_READ_DSN hong -> DwUnavailable (supply_service ghi
      nguyen thong diep) khong duoc mang MANH mat khau; SQLAlchemy create_engine DATABASE_URL hong luc import
      (traceback khoi dong) khong duoc mang manh mat khau; redis-py thong diep loi chi co host:port.
  (c) RedisCache.connect voi REDIS_URL hong -> log chi ten loai.
  (d) ReDoS / chuoi cat ngan.
  (e) dot bien tren BAN CHEP trong tempfile.mkdtemp(): tach '@' dau thay '@' cuoi, bo lui ve ca chuoi khi mat
      khau co '/' -> test phai do.

Chay: python tests/test_b54s2_tester.py   (tu thu muc Backend).
"""
import asyncio
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from urllib.parse import quote, unquote

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b54s2-zz", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "DW_READ_ENABLED": "true", "DW_READ_TIMEOUT_S": "1",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b54s2:x@127.0.0.1:1/khong_co",
}
_DSN_ENVS = ("DATABASE_URL", "REDIS_URL", "DW_READ_DSN")
POP = ("DW_READER_PASSWORD", "REDIS_URL", "DW_READ_DSN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from app import app as appmod  # noqa: E402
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


def with_env(vals, fn):
    old = {k: os.environ.get(k) for k in _DSN_ENVS}
    try:
        for k in _DSN_ENVS:
            v = vals.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return fn()
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def frags(pw):
    """Manh >= 4 ky tu cua mat khau (tach o ky tu dac biet) — manh nay lo ra cung la lo."""
    out = set()
    for p in (pw, unquote(pw)):
        for t in re.split(r"[@#?/:\s%]", p):
            if len(t) >= 4:
                out.add(t)
    return out


# Ten nhom -> (bien env, DSN, mat khau tho trong DSN). Moi duoi "7Q" de khong trung chu thuong trong log.
CASES = [
    ("user email", "DATABASE_URL", "postgresql://me@corp.vn:FkEmail7Q@h:5432/d", "FkEmail7Q"),
    ("pw co '@'", "DATABASE_URL", "postgresql://u:FkAt@Tail7Q@h/d", "FkAt@Tail7Q"),
    ("pw co '#'", "DATABASE_URL", "postgresql://u:FkHash#Tail7Q@h/d", "FkHash#Tail7Q"),
    ("pw co '?'", "DATABASE_URL", "postgresql://u:FkQm?Tail7Q@h/d", "FkQm?Tail7Q"),
    ("pw co '/'", "DATABASE_URL", "postgresql://u:FkSl/Tail7Q@h/d", "FkSl/Tail7Q"),
    ("pw co ':'", "DATABASE_URL", "postgresql://u:FkCo:Tail7Q@h/d", "FkCo:Tail7Q"),
    ("pw co '@' va ':'", "DATABASE_URL", "postgresql://u:FkAb@Cd:Tail7Q@h:5432/d", "FkAb@Cd:Tail7Q"),
    ("pw %40", "DATABASE_URL", "postgresql://u:FkPct%40Tail7Q@h/d", "FkPct%40Tail7Q"),
    ("pw unicode", "DATABASE_URL", "postgresql://u:MậtKhẩuGiả7Q@h/d", "MậtKhẩuGiả7Q"),
    ("pw khoang trang", "DATABASE_URL", "postgresql://u:Fk Sp Tail7Q@h/d", "Fk Sp Tail7Q"),
    ("email + pw '@#'", "DATABASE_URL", "postgresql://me@corp.vn:FkE@x#Tail7Q@h/d", "FkE@x#Tail7Q"),
    ("redis pw '@'", "REDIS_URL", "redis://:FkRd@Tail7Q@redis:6379/0", "FkRd@Tail7Q"),
    ("redis user+pw '#'", "REDIS_URL", "redis://sun:FkRdH#Tail7Q@redis:6379/0", "FkRdH#Tail7Q"),
    ("asyncpg DW pw '?'", "DW_READ_DSN", "postgresql://sun_reader:FkDw?Tail7Q@sun_dw:5432/sun_core", "FkDw?Tail7Q"),
]


# ------------------------------------------------------------------ (a) theo nhom, moi dang xuat hien
def case_groups():
    for name, var, dsn, pw in CASES:
        dec = unquote(pw)

        def run():
            msgs = {
                "tran": "loi xac thuc: %s" % pw,
                "tran giai ma": "loi xac thuc: %s" % dec,
                "repr": "args=(%r,)" % dec,
                "trong DSN": "Could not parse URL from string '%s'" % dsn,
                "DSN ma hoa lai": "url=%s" % dsn.replace(pw, quote(dec, safe="")),
                "cuoi chuoi": dec,
            }
            out = {k: appmod._scrub_log_text(v) for k, v in msgs.items()}
            try:
                try:
                    raise ValueError("driver: %s" % dec)
                except ValueError as e1:
                    raise RuntimeError("boc ngoai %s" % dsn) from e1
            except RuntimeError as e2:
                tb = "".join(traceback.format_exception(type(e2), e2, e2.__traceback__))
            out["traceback"] = appmod._scrub_log_text(tb)
            out["bytes"] = appmod._scrub_log_text(("b: %s" % dec).encode("utf-8"))
            out["_safe_err"] = appmod._safe_err(ConnectionError("pw=%s" % dec))
            return out

        out = with_env({var: dsn}, run)
        for form, txt in out.items():
            leak = [v for v in {pw, dec} | frags(pw) if v in txt]
            check("(a) %s / %s: khong lo %r -> %r" % (name, form, leak, txt[:140]), not leak)

    # email user + '/' trong mat khau: urlsplit va tach tay deu khong ra mat khau -> ghi nhan (hiem)
    pws = with_env({"DATABASE_URL": "postgresql://me@corp.vn:FkEmSl/Tail7Q@h/d"}, appmod._dsn_passwords)
    if not any("Tail7Q" in p for p in pws):
        ghi_nhan("user email + mat khau co '/' (me@corp:FkEmSl/Tail7Q@h): _dsn_passwords khong lay duoc -> "
                 "chuoi tran khong che (hiem, NEN SUA SAU)")


# ------------------------------------------------------------------ (b) loi thu vien that
def _dw_err(dsn):
    async def go():
        try:
            async with dw_reader._ket_noi():
                return "khong loi"
        except dw_reader.DwUnavailable as e:
            return str(e)
    return with_env({"DW_READ_DSN": dsn}, lambda: asyncio.run(go()))


def case_asyncpg_dw():
    """asyncpg tu phan tich DW_READ_DSN (urlparse) -> ValueError in MANH mat khau ('invalid literal for int()',
    'bad query field'); dw_reader._scrub chi che gia tri day du -> supply_service.py ghi '[DW] fallback %s'."""
    for name, dsn, pw in (
            ("'#'", "postgresql://sun_reader:FkDwH#Tail7Q@127.0.0.1:1/sun_core", "FkDwH#Tail7Q"),
            ("'?'", "postgresql://sun_reader:FkDwQ?Tail7Q@127.0.0.1:1/sun_core", "FkDwQ?Tail7Q"),
            ("'/'", "postgresql://sun_reader:FkDwS/Tail7Q@127.0.0.1:1/sun_core", "FkDwS/Tail7Q"),
            ("'@' va ':'", "postgresql://sun_reader:FkDwA@Cd:Tail7Q@127.0.0.1:1/sun_core", "FkDwA@Cd:Tail7Q"),
            ("user email", "postgresql://me@corp.vn:FkDwEm7Q@127.0.0.1:1/sun_core", "FkDwEm7Q")):
        t0 = time.monotonic()
        msg = _dw_err(dsn)
        leak = [v for v in {pw} | frags(pw) if v in msg]
        check("(b) asyncpg DW_READ_DSN %s: DwUnavailable khong mang manh mat khau %r -> %r (%.1fs)"
              % (name, leak, msg, time.monotonic() - t0), not leak)
        # Cung chuoi do qua _scrub_log_text cua app (env dat) cung phai sach
        out = with_env({"DW_READ_DSN": dsn}, lambda: appmod._scrub_log_text("[DW] fallback %s" % msg))
        leak2 = [v for v in {pw} | frags(pw) if v in out]
        check("(b) asyncpg %s qua _scrub_log_text: khong lo %r -> %r" % (name, leak2, out), not leak2)


def case_sqlalchemy_import():
    """DATABASE_URL hong luc import app.models.database (create_engine o muc module) -> traceback khoi dong
    (uvicorn in tho, ngoai tam che cua Sun) mang thong diep ValueError cua SQLAlchemy."""
    for name, dsn, pw, crash in (
            ("'@' va ':'", "postgresql://u:FkSaA@Cd:Tail7Q@127.0.0.1:1/d", "FkSaA@Cd:Tail7Q", True),
            ("'#'", "postgresql://u:FkSaH#Tail7Q@127.0.0.1:1/d", "FkSaH#Tail7Q", False),
            ("'/'", "postgresql://u:FkSaS/Tail7Q@127.0.0.1:1/d", "FkSaS/Tail7Q", False),
            ("'?'", "postgresql://u:FkSaQ?Tail7Q@127.0.0.1:1/d", "FkSaQ?Tail7Q", False)):
        env = dict(os.environ)
        env["DATABASE_URL"] = dsn
        r = subprocess.run([sys.executable, "-c", "import app.models.database"], cwd=BACKEND, env=env,
                           capture_output=True, text=True, timeout=120)
        err = r.stderr or ""
        leak = [v for v in {pw} | frags(pw) if v in err]
        last = err.strip().splitlines()[-1] if err.strip() else ""
        check("(b) SQLAlchemy import DATABASE_URL %s: traceback khong mang manh mat khau %r (rc=%s, %r)"
              % (name, leak, r.returncode, last[:160]), not leak)


def case_sqlalchemy_url_repr():
    from sqlalchemy.engine import make_url
    u = make_url("postgresql+asyncpg://u:FkRepr7Q@h:5432/d")
    for form, txt in (("str", str(u)), ("repr", repr(u))):
        check("(b) SQLAlchemy URL %s an mat khau: %r" % (form, txt), "FkRepr7Q" not in txt)
    full = u.render_as_string(hide_password=False)
    out = with_env({}, lambda: appmod._scrub_log_text("engine %s" % full))
    check("(b) URL render hide_password=False (env khong dat) -> mau du phong che: %r" % out, "FkRepr7Q" not in out)


def case_redis_messages():
    """redis-py: thong diep ConnectionError chi co host:port; from_url tach userinfo o '@' CUOI (host dung)."""
    import redis.asyncio as ra
    from redis.asyncio.connection import Connection
    c = Connection(host="redis", port=6379, password="FkRedisPw7Q", username="sun")
    msg = c._error_message(OSError(111, "Connection refused"))
    check("(b) redis _error_message chi host:port: %r" % msg, "FkRedisPw7Q" not in msg and "redis:6379" in msg)
    msg2 = c._error_message(OSError(-2, "Name or service not known"))
    check("(b) redis loi DNS khong mang mat khau: %r" % msg2, "FkRedisPw7Q" not in msg2)
    cli = ra.from_url("redis://:FkRd@Tail7Q@redis:6379/0")
    kw = cli.connection_pool.connection_kwargs
    check("(b) redis from_url pw '@' -> host 'redis', khong phai manh mat khau: %r" % kw.get("host"),
          kw.get("host") == "redis" and kw.get("password") == "FkRd@Tail7Q")


# ------------------------------------------------------------------ (c) RedisCache.connect voi REDIS_URL hong
class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage() + ("\n" + "".join(traceback.format_exception(*record.exc_info))
                                                 if record.exc_info else ""))


def case_redis_connect():
    from app.cache import redis_cache as rc
    for name, url, pw in (("'#' (urlparse cat, cong = manh mat khau)", "redis://:FkRcH#Tail7Q@127.0.0.1:1/0",
                           "FkRcH#Tail7Q"),
                          ("cong chu", "redis://:FkRcPort7Q@127.0.0.1:khongso/0", "FkRcPort7Q"),
                          ("scheme la", "rediz://:FkRcSch7Q@127.0.0.1:1/0", "FkRcSch7Q")):
        cap = _Cap()
        rc.logger.addHandler(cap)
        old_url, old_lv = rc.REDIS_URL, rc.logger.level
        rc.logger.setLevel(logging.DEBUG)
        try:
            rc.REDIS_URL = url
            c = rc.RedisCache()
            c.enabled = True
            asyncio.run(c.connect())
        finally:
            rc.REDIS_URL = old_url
            rc.logger.removeHandler(cap)
            rc.logger.setLevel(old_lv)
        txt = "\n".join(cap.lines)
        leak = [v for v in {pw} | frags(pw) if v in txt]
        check("(c) RedisCache.connect %s: log chi ten loai, khong lo %r -> %r" % (name, leak, txt[:160]),
              not leak and "Redis connection failed" in txt and not c.enabled)


# ------------------------------------------------------------------ (d) ReDoS / cat ngan
def case_robust():
    for name, s in (("':' x200000", "a://" + ":" * 200000 + "@"),
                    ("'u:p@' x30000 khong '/'", "p://" + "u:p@" * 30000),
                    ("email lap", "postgresql://" + "me@corp:" * 20000 + "x@h")):
        t0 = time.monotonic()
        out = with_env({"DATABASE_URL": "postgresql://me@corp.vn:FkLong7Q@h/d"}, lambda: appmod._scrub_log_text(s))
        dt = time.monotonic() - t0
        check("(d) %s: %.2fs < 1s, tra chuoi" % (name, dt), dt < 1.0 and isinstance(out, str))
    # DSN bi cat giua mat khau (khong co '@'): khong co cho nao trong app cat truoc khi che (grep) -> chi ghi nhan
    out = with_env({}, lambda: appmod._scrub_log_text("x postgresql://u:FkCut#Tai"))
    if "FkCut" in out:
        ghi_nhan("DSN bi cat giua mat khau (khong con '@') va khong trong env -> khong che (chua thay noi cat "
                 "truoc khi che trong app)")


# ------------------------------------------------------------------ (e) dot bien tren ban chep mkdtemp
_MUT_PROBE = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
os.environ['DATABASE_URL'] = sys.argv[2]
from app import app as appmod
print('KQ=' + appmod._scrub_log_text('loi xac thuc: ' + sys.argv[3]))
"""


def case_mutants():
    tmp = tempfile.mkdtemp(prefix="b54s2_tester_")
    try:
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(tmp, "app"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        path = os.path.join(tmp, "app", "app.py")
        with open(path, encoding="utf-8") as f:
            orig = f.read()
        mutants = (
            ("tach '@' dau thay '@' cuoi", 'userinfo = head.rpartition("@")[0]', 'userinfo = head.partition("@")[0]',
             # '#' sau '@': urlsplit cat netloc o '#' -> chi con tach tay moi lay du mat khau
             "postgresql://u:FkMutA@Tail7Q#zz@h/d", "FkMutA@Tail7Q#zz"),
            ("bo lui ve ca chuoi khi mat khau co '/'", '        if "@" not in head:\n            head = rest\n', "",
             "postgresql://u:FkMutS/Tail7Q@h/d", "FkMutS/Tail7Q"),
        )
        for name, old, new, dsn, pw in mutants:
            if old not in orig:
                check("(e) dot bien %s: tim thay dong goc" % name, False)
                continue
            for label, text in (("goc", orig), ("dot bien", orig.replace(old, new, 1))):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                env = dict(os.environ)
                r = subprocess.run([sys.executable, "-c", _MUT_PROBE, tmp, dsn, pw], cwd=BACKEND, env=env,
                                   capture_output=True, text=True, timeout=180)
                kq = [ln for ln in r.stdout.splitlines() if ln.startswith("KQ=")]
                leaked = bool(kq) and "Tail7Q" in kq[0]
                if label == "goc":
                    check("(e) %s — ban chep goc khong lo (%r)" % (name, kq[:1] or r.stderr[-200:]), bool(kq) and not leaked)
                else:
                    check("(e) %s — dot bien bi bat (lo): %r" % (name, kq[:1] or r.stderr[-200:]), leaked)
    finally:
        shutil.rmtree(tmp)


try:
    case_groups()
    case_asyncpg_dw()
    case_sqlalchemy_import()
    case_sqlalchemy_url_repr()
    case_redis_messages()
    case_redis_connect()
    case_robust()
    case_mutants()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
if GHI_NHAN:
    print("GHI NHAN (NEN SUA SAU, khong tinh do): %d" % len(GHI_NHAN))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
