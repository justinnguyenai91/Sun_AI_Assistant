# -*- coding: utf-8 -*-
"""B54s — tester doc lap vong 3 (sau sua v4): co tinh pha phan che log + request_id + userId vo hinh.

0 luot Groq / MES / sun_dw / Postgres. Moi khoa/mat khau trong file nay la GIA.

  (a) Mau DSN: postgresql+asyncpg, redis://:pw@, rediss, user@domain (dang Azure), '@' tran trong mat khau,
      mat khau DSN DB chinh / Redis lay tu env (DATABASE_URL / REDIS_URL) — loi SQLAlchemy "Could not parse
      SQLAlchemy URL from string '<DSN>'" in nguyen DSN.
  (b) _scrub_log_text / _safe_err: None, bytes, so, chuoi 2 MB, __str__ nem loi, khoa Groq / token trong query.
  (c) _safe_rid: rong, 1000 ky tu, CRLF, ky tu dieu khien, RTL override, unicode.
  (d) _log_scrubbed_exception: traceback co chuoi loi ("During handling ...") mang token + DSN; 1 dong dau duy nhat.
  (e) _ctx_user_id: ky tu vo hinh (ZWSP/BOM/NBSP/WJ/khoang trang CJK), kieu khong phai str.
  (f) 422 /history: server KHONG tu lo ADMIN_API_KEY / API key; chi vong lai gia tri client tu gui (ghi nhan).
  (g) 502 /v1/chat/completions: x-request-id co khoang trang/ky tu la / dai -> detail khong lo bi mat, log co ma.
  (h) Tinh: app.py khong con logger.* ghi loi tho; module khac -> ghi nhan.
  (i) Dot bien tren ban chep trong tempfile.mkdtemp(): bo che DSN / bo loc rid -> ca tuong ung phai do.

Chay: python tests/test_b54s_tester3.py   (tu thu muc Backend).
"""
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ADMIN_KEY = "AdminT3b54sKhoaGiaQuanTri"
API_KEY = "khoa-tester3-b54s-gia"
USER_TOK = "tokT3b54s-NguoiHoi-77qq"
DB_PW_AT = "DbT3@pw#Gia42"          # mat khau DB chinh co '@' tran
REDIS_PW = "RedisT3PwGia9"
GROQ_CHAIN = "T3ChainGroq" + "KeyAbCd"   # ghep de dong nguon trong traceback khong chua nguyen chuoi
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false", "ADMIN_API_KEY": ADMIN_KEY,
    "DATABASE_URL": "postgresql://sun_user:%s@127.0.0.1:1/khong_co" % DB_PW_AT,
    "REDIS_URL": "redis://:%s@127.0.0.1:1/0" % REDIS_PW,
}
POP = ("DW_READ_DSN", "DW_READER_PASSWORD", "GROQ_API_KEY", "GROQ_API_KEYS", "EXTERNAL_API_TOKEN",
       "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402

fails = 0
total = 0
GHI_NHAN = []


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def note(name, cond):
    if not cond:
        GHI_NHAN.append(name)
        print("GHI NHAN", name)


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        try:
            self.lines.append(self.format(record))
        except Exception:
            self.lines.append(str(record.msg))


def _capture():
    cap = _Cap()
    root = logging.getLogger()
    old = root.level
    root.addHandler(cap)
    root.setLevel(logging.INFO)
    return cap, (lambda: (root.removeHandler(cap), root.setLevel(old)))


S = appmod._scrub_log_text


# ---------------------------------------------------------------- (a) mau DSN
def case_dsn():
    probes = [
        ("postgresql+asyncpg", "postgresql+asyncpg://sun:PwAsyncT3x9@h:5432/d", "PwAsyncT3x9"),
        ("redis khong user", "redis://:RedisNoUserT3@redis:6379/0", "RedisNoUserT3"),
        ("rediss co user", "rediss://default:RedissT3Pw@redis:6380/0", "RedissT3Pw"),
        ("chu hoa", "POSTGRESQL://U:PwUpperT3a@h/d", "PwUpperT3a"),
        ("trong nhay", "Could not parse SQLAlchemy URL from string 'postgresql://u:PwQuoteT3@h/d'", "PwQuoteT3"),
        ("%xx", "postgresql://u:%40PwEncT3%3A@h/d", "PwEncT3"),
        ("'@' tran trong mat khau", "Could not parse SQLAlchemy URL from string 'postgresql://u:PwHead@TailT3x7@h/d'",
         "TailT3x7"),
        ("user dang user@server (Azure)", "postgresql://me@corp:PwAzureT3q@h.postgres.database.azure.com/d",
         "PwAzureT3q"),
    ]
    for name, txt, secret in probes:
        out = S(txt)
        check("(a) DSN %s: mat khau khong con trong log (%r)" % (name, out), secret not in out)
    # khong che nham
    for txt in ("postgresql://h:5432/d", "postgresql://u@h/d", "http://172.16.1.1:8080/api/x"):
        check("(a) khong co mat khau -> giu nguyen %r" % txt, S(txt) == txt)
    # Mat khau DB chinh / Redis (khong nam trong DW_READ_DSN): loi in DSN theo gia tri env
    for name, env in (("DATABASE_URL", "DATABASE_URL"), ("REDIS_URL", "REDIS_URL")):
        e = RuntimeError("Could not parse SQLAlchemy URL from string '%s'" % os.environ[env])
        out = appmod._safe_err(e)
        pw = DB_PW_AT if env == "DATABASE_URL" else REDIS_PW
        tail = pw.split("@")[-1]
        check("(a) %s mat khau co '@' khong lo phan nao (%r)" % (name, out), pw not in out and tail not in out)


# ---------------------------------------------------------------- (b) _scrub_log_text / _safe_err ben
def case_scrub_robust():
    check("(b) None -> chuoi", isinstance(S(None), str))
    out = S(b"postgresql://u:BytesPwT3@h/d")
    check("(b) bytes -> chuoi, da che (%r)" % out, isinstance(out, str) and "BytesPwT3" not in out)
    check("(b) so -> '12345'", S(12345) == "12345")
    big = "x" * 2_000_000 + " postgresql://u:LongPwT3k@h/d"
    t = time.time()
    out = S(big)
    dt = time.time() - t
    check("(b) chuoi 2 MB < 2s (%.2fs) va che duoi" % dt, dt < 2 and "LongPwT3k" not in out)

    class Bad:
        def __str__(self):
            raise ValueError("no")
    try:
        r = S(Bad())
        check("(b) __str__ nem -> cau thay the, khong nem", isinstance(r, str) and "no" != r)
    except Exception as ex:  # noqa: BLE001
        check("(b) __str__ nem -> khong nem (%s)" % ex.__class__.__name__, False)

    class BadExc(Exception):
        def __str__(self):
            raise RuntimeError("x")
    check("(b) _safe_err voi __str__ nem -> ten loai", appmod._safe_err(BadExc()) == "BadExc")
    groq = "gsk_" + "T3GiaQwErTyUiOpAs"
    out = S("POST https://api.groq.com/x?api_key=%s&token=%s" % (groq, USER_TOK))
    check("(b) khoa Groq + token trong query bi che (%r)" % out, groq not in out and USER_TOK not in out)
    out = appmod._safe_err(RuntimeError("hdr Authorization: Bearer %s / admin %s" % (API_KEY, ADMIN_KEY)))
    check("(b) API key + ADMIN key trong thong diep bi che (%r)" % out, API_KEY not in out and ADMIN_KEY not in out)
    out = S("ctx mesToken=%s" % USER_TOK, None, None, {"mesToken": USER_TOK})
    check("(b) token nguoi hoi theo gia tri bi che", USER_TOK not in out)
    # ReDoS: mau DSN quet bac 2 tren chuoi dai khong co '@' (vd. thong diep loi kem cau hoi nguoi dung)
    t = time.time()
    S("a://b:c" * 10000)
    dt = time.time() - t
    note("(b) 70 KB 'a://b:c' lap lai che xong < 2s (%.1fs) — _DSN_PW_RE quet bac 2, chan event loop" % dt, dt < 2)


# ---------------------------------------------------------------- (c) _safe_rid
def case_rid():
    R = appmod._safe_rid
    for v in (None, "", "   ", "\u200b", "\r\n"):
        check("(c) rid rong %r -> '-'" % v, R(v) == "-")
    check("(c) 1000 ky tu -> 64", len(R("a" * 1000)) == 64)
    for v in ("x\r\nERROR gia", "a\x00\x1b[31mb", "a\u2028b\u2029c", "a\u202eb", "a\x85b"):
        out = R(v)
        check("(c) %r -> khong ky tu dieu khien/xuong dong (%r)" % (v, out),
              all(ch.isprintable() and not ch.isspace() for ch in out))
    check("(c) unicode in duoc giu", R("mã-日本-한") == "mã-日本-한")


# ---------------------------------------------------------------- (d) _log_scrubbed_exception
def case_log_exc():
    class Req:
        class state:
            request_id = "mid-T3\r\nFAKE LINE"
        headers = {}

    def inner():
        raise ConnectionError("dial postgresql+asyncpg://u:ChainPwT3z@10.0.0.1/d token=%s" % USER_TOK)

    try:
        try:
            inner()
        except ConnectionError:
            raise RuntimeError("outer Bearer %s gsk_%s" % (API_KEY, GROQ_CHAIN))
    except RuntimeError as e:
        err = e
    cap, done = _capture()
    try:
        appmod._log_scrubbed_exception("ERROR in /analyze", err, Req(), "Bearer " + API_KEY,
                                       {"mesToken": USER_TOK}, request_id="rid-body-" + "z" * 900)
    finally:
        done()
    log = "\n".join(cap.lines)
    check("(d) co dong log", bool(cap.lines))
    for s in ("ChainPwT3z", USER_TOK, API_KEY, GROQ_CHAIN):
        check("(d) traceback chuoi loi khong lo %s" % s[:6], s not in log)
    first = log.split("\n", 1)[0]
    check("(d) dong dau co request_id body (cat 64) (%r)" % first[:120],
          ("request_id=rid-body-" + "z" * 55) in first and "z" * 60 not in first)
    check("(d) rid middleware co CRLF khong tach dong", "FAKE LINE" not in log and "FAKELINE" in first)
    check("(d) traceback van co (ten ham)", "inner" in log and "During handling" in log)


# ---------------------------------------------------------------- (e) _ctx_user_id
def case_user_id():
    U = appmod._ctx_user_id
    for v in ("\u200b", "\ufeff", "\u00a0", "\u2060", "\u3000", "\u200d\u200c", " \t\u200b "):
        check("(e) userId %r -> roi ve user_id" % v, U({"userId": v, "user_id": "that@dongjin.vn"}) == "that@dongjin.vn")
    check("(e) userId so -> user_id", U({"userId": 123, "user_id": "u@x"}) == "u@x")
    check("(e) ca hai vo hinh -> None", U({"userId": "\u200b", "user_id": "\ufeff "}) is None)
    check("(e) khong phai dict -> None", U(["a"]) is None and U(None) is None)
    check("(e) userId that giu nguyen", U({"userId": "a@b", "user_id": "c@d"}) == "a@b")
    for v in ("\u3164", "\u115f", "\u2800"):  # Hangul filler (Lo), braille blank (So): vo hinh nhung khong phai Cf/Zs
        note("(e) userId %r (vo hinh, ngoai Cf/Zs) -> nen roi ve user_id" % v,
             U({"userId": v, "user_id": "that@dongjin.vn"}) == "that@dongjin.vn")


# ---------------------------------------------------------------- (f) 422 /history
def case_422(client):
    h = {"Authorization": "Bearer " + API_KEY}
    r = client.get("/history/conversations", params={"user_id": "u@x", "limit": "abc"}, headers=h)
    whole = r.text + "\n" + "\n".join("%s: %s" % kv for kv in r.headers.items())
    check("(f) 422 limit sai (client khong gui khoa): %s" % r.status_code, r.status_code == 422)
    check("(f) server khong tu lo ADMIN_API_KEY / API key", ADMIN_KEY not in whole and API_KEY not in whole)
    r = client.get("/history/conversations", params={"user_id": "u@x", "limit": "zz"},
                   headers={"Authorization": "Bearer " + ADMIN_KEY})
    check("(f) 422 khi client dung ADMIN key o header: body khong vong lai header", ADMIN_KEY not in r.text)
    r = client.get("/history/conversations", params={"user_id": "u@x", "limit": "x" + ADMIN_KEY}, headers=h)
    note("(f) 422 vong lai CHINH gia tri client tu dat vao limit (FastAPI 'input'), khong phai server lo",
         ADMIN_KEY not in r.text)


# ---------------------------------------------------------------- (g) 502 /v1/chat/completions
def case_502(client):
    from app.ai import llm_router
    old = llm_router.route_llm

    def boom(*a, **k):
        raise RuntimeError("groq https://api.groq.com?api_key=gsk_T3QwErTyUiOpZx DSN postgresql://u:Pw@T3Tail88@h/d")
    llm_router.route_llm = boom
    try:
        for rid in ('ab c"<x>%0d%0a', "r" * 1000, ""):  # TestClient khong nhan header khong ASCII
            hdr = {"Authorization": "Bearer " + API_KEY}
            if rid:
                hdr["x-request-id"] = rid
            cap, done = _capture()
            try:
                r = client.post("/v1/chat/completions", json={"model": "x", "messages": [{"role": "user", "content": "hi"}]},
                                headers=hdr)
            finally:
                done()
            log = "\n".join(cap.lines)
            whole = r.text + "\n".join("%s: %s" % kv for kv in r.headers.items())
            check("(g) 502 rid=%r: status %s" % (rid[:8], r.status_code), r.status_code == 502)
            check("(g) 502 rid=%r: body/header khong lo khoa/DSN" % rid[:8],
                  "T3QwErTyUiOpZx" not in whole and "T3Tail88" not in whole and "api.groq.com" not in whole)
            check("(g) 502 rid=%r: log khong lo khoa Groq" % rid[:8], "T3QwErTyUiOpZx" not in log)
            note("(g) 502 rid=%r: log khong lo duoi mat khau DSN co '@'" % rid[:8], "T3Tail88" not in log)
            hid = r.headers.get("x-request-id", "")
            errl = [ln for ln in log.split("\n") if "ERROR in /v1/chat/completions" in ln]
            check("(g) 502 rid=%r: dong log loi co ma (64 dau)" % rid[:8],
                  bool(errl) and appmod._safe_rid(hid) in errl[0])
            note("(g) 502 rid=%r: ma trong log == ma header (grep nguyen ma)" % rid[:8],
                 bool(errl) and ("request_id=%s " % hid) in errl[0])
    finally:
        llm_router.route_llm = old


# ---------------------------------------------------------------- (h) tinh
_RAW = re.compile(r"logger\.(?:exception|error|warning|warn|info|debug|critical)\(.*(?:\{e\}|,\s*e\)|str\(e\)|repr\(e\)"
                  r"|\{exc\}|,\s*exc\)|exc_info=True)")


def case_static():
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read().split("\n")
    bad = [i + 1 for i, ln in enumerate(src) if _RAW.search(ln) and "_safe_err" not in ln
           and "_scrub_log_text" not in ln]
    check("(h) app.py khong con logger.* ghi loi tho (dong %s)" % bad, not bad)
    other = []
    for root, _d, files in os.walk(os.path.join(BACKEND, "app")):
        for f in files:
            if f.endswith(".py") and f != "app.py":
                p = os.path.join(root, f)
                for i, ln in enumerate(open(p, encoding="utf-8").read().split("\n")):
                    if _RAW.search(ln) or "logger.exception(" in ln:
                        other.append("%s:%d" % (os.path.relpath(p, BACKEND), i + 1))
    note("(h) module khac con %d cho log loi tho/traceback (vd %s)" % (len(other), other[:4]), not other)


# ---------------------------------------------------------------- (i) dot bien
_MUT_CHECK = r'''
import os, sys
sys.path.insert(0, sys.argv[1])
os.environ.update({"BACKEND": "groq", "API_KEYS": "k-mut-gia-123", "RATE_LIMIT": "1000", "ALLOW_ORIGINS": "http://x",
                   "PORT": "8000", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})
from app import app as A
dsn_ok = "PwMutT3x" not in A._scrub_log_text("postgresql+asyncpg://u:PwMutT3x@h/d")
rid_ok = "\n" not in A._safe_rid("a\r\nb") and len(A._safe_rid("q" * 500)) <= 64
print("DSN_OK" if dsn_ok else "DSN_HONG", "RID_OK" if rid_ok else "RID_HONG")
'''


def case_mutation():
    tmp = tempfile.mkdtemp(prefix="b54s_t3_")
    try:
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(tmp, "app"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        for extra in ("models", "semantic", "config", "prompts"):
            src = os.path.join(BACKEND, extra)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(tmp, extra), ignore=shutil.ignore_patterns("__pycache__"))
        chk = os.path.join(tmp, "chk.py")
        with open(chk, "w", encoding="utf-8") as fh:
            fh.write(_MUT_CHECK)
        ap = os.path.join(tmp, "app", "app.py")
        orig = open(ap, encoding="utf-8").read()

        def run():
            p = subprocess.run([sys.executable, chk, tmp], capture_output=True, text=True, timeout=300, cwd=tmp)
            out = (p.stdout.strip().split("\n") or [""])[-1]
            if not out:
                print("   (i) loi chay ban chep:", p.stderr.strip().split("\n")[-1:])
            return out

        base = run()
        check("(i) ban chep chua dot bien: DSN_OK RID_OK (%r)" % base, base == "DSN_OK RID_OK")
        m1 = orig.replace("return _DSN_PW_RE.sub(lambda m: m.group(1) + _mt.MASK + m.group(3), s)", "return s", 1)
        check("(i) tim duoc cho dot bien che DSN", m1 != orig)
        open(ap, "w", encoding="utf-8").write(m1)
        o1 = run()
        check("(i) bo che DSN -> ca DSN do (%r)" % o1, o1.startswith("DSN_HONG"))
        m2 = re.sub(r'return "".join\(ch for ch in s if ch\.isprintable\(\) and not ch\.isspace\(\)\)\[:64\] or "-"',
                    'return s or "-"', orig, count=1)
        check("(i) tim duoc cho dot bien _safe_rid", m2 != orig)
        open(ap, "w", encoding="utf-8").write(m2)
        o2 = run()
        check("(i) bo loc rid -> ca rid do (%r)" % o2, o2.endswith("RID_HONG"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def restore():
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    case_dsn()
    case_scrub_robust()
    case_rid()
    case_log_exc()
    case_user_id()
    case_422(client)
    case_502(client)
    case_static()
    case_mutation()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
if GHI_NHAN:
    print("GHI NHAN (NEN SUA SAU, khong tinh do): %d" % len(GHI_NHAN))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
