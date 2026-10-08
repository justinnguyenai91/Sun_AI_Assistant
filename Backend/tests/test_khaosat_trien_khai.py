# -*- coding: utf-8 -*-
"""B47 — trien khai container khao sat sun_khaosat (+ vun B45d, B46b phia server).

A. Kiem tinh: service `khaosat` trong docker-compose.yml (ten, cong 18082, env_file .env.khaosat, khong depends_on,
   khong cong DB, healthcheck /health, logging chung), Khaosat/Dockerfile (node:18 build:khaosat + python:3.11-slim,
   user khong root), Khaosat/requirements.txt trung phien ban Backend/requirements.txt, .dockerignore goc la danh
   sach trang, Backend/.env.khaosat bi .gitignore va khong duoc git track.
B. tao_app voi dist tam: "/" ra HTML, /health va /cau-hoi ra JSON (route API khong bi mount "/" nuot), /khong-co 404;
   khong co dist -> chi API. KHAOSAT_DIST doc tu env.
C. Loc log uvicorn.access bo query (token / link_key): ca LogRecord gia va uvicorn that tren 127.0.0.1 (cong tam
   loopback, tat ngay) de chac dictConfig cua uvicorn khong go filter.
D. db.che: 'FAC01-2025-0012' khong bi che (B45d-1); _GACH viet san trung ket qua quet category Pd (B45d-2).
E. Docker (co image sun-postgres): Khaosat/quan_tri tren container Postgres tam KHONG publish cong — B50: tao-schema
   tren DB v1 co du lieu them cot respondent.product ('chat_ai'), giu bai cu; tao-schema chay lai duoc, mo-vong cung
   ten in lai key cu, ds-vong, dong-vong. Khong dung sun_postgres that.
   B50b: tao-schema tren DB trang thai B50 (co product, chua co submitted_at) co bai + cau tra loi -> them cot
   submitted_at NULL, giu du lieu, chay lai duoc; db.nop tren bai cu giu thoi diem nop dau.

Chay: python tests/test_khaosat_trien_khai.py (tu thu muc Backend).
"""
import contextlib
import io
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.request

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from _fact_base import IMAGE, sh, wait_container  # noqa: E402

_ENVS = ("KHAOSAT_DATABASE_URL", "KHAOSAT_ADMIN_TOKEN", "KHAOSAT_RATE_LIMIT", "KHAOSAT_DIST")
_SAVED = {k: os.environ.get(k) for k in _ENVS}
for _k in _ENVS:
    os.environ.pop(_k, None)

from Khaosat import api  # noqa: E402
from Khaosat import db  # noqa: E402
from Khaosat import quan_tri  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def doc(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


# ============================================================================ A. kiem tinh
COMPOSE = yaml.safe_load(doc("docker-compose.yml"))
SV = COMPOSE["services"]
ks = SV.get("khaosat") or {}
check("compose co service khaosat", bool(ks))
check("build context goc repo + Khaosat/Dockerfile (%s)" % ks.get("build"),
      ks.get("build") == {"context": ".", "dockerfile": "Khaosat/Dockerfile"})
check("image sun-khaosat", ks.get("image") == "dthausdockerhub/aichatbox:sun-khaosat")
check("container_name sun_khaosat", ks.get("container_name") == "sun_khaosat")
# B50c (chu SP 08/10): dong cong 18082 ra ngoai — chi nginx-reverse-proxy (172.18.0.1) vao
check("cong 172.18.0.1:18082:18082 (%s)" % ks.get("ports"), ks.get("ports") == ["172.18.0.1:18082:18082"])
check("env_file ./Backend/.env.khaosat required: false (thieu file khong lam hong lenh compose khac) (%s)"
      % ks.get("env_file"), ks.get("env_file") == [{"path": "./Backend/.env.khaosat", "required": False}])
check("restart unless-stopped", ks.get("restart") == "unless-stopped")
# compose that: file compose tam chi co service khaosat (file goc con doi .env.docker/.env.dw co the thieu o may test),
# .env.khaosat khong ton tai -> `config` van phai chay
if shutil.which("docker") and not os.path.exists(os.path.join(BACKEND, ".env.khaosat")):
    _t = tempfile.mkdtemp(prefix="ks_compose_")
    try:
        _p = os.path.join(_t, "compose.yml")
        with open(_p, "w", encoding="utf-8") as _f:
            yaml.safe_dump({"services": {"khaosat": ks}}, _f)
        _r = subprocess.run(["docker", "compose", "-p", "sun", "--project-directory", ROOT, "-f", _p, "config"],
                            capture_output=True, text=True, timeout=60)
        check("docker compose config khong loi khi thieu .env.khaosat (%s)" % _r.stderr.strip()[:200],
              _r.returncode == 0)
    finally:
        shutil.rmtree(_t)
check("logging chung *sun-logging (%s)" % ks.get("logging"),
      ks.get("logging") == SV["backend"]["logging"] and ks.get("logging", {}).get("driver") == "json-file")
check("khaosat KHONG depends_on (up khaosat khong keo theo postgres/redis)", "depends_on" not in ks)
check("khong service nao depends_on khaosat",
      not [s for s, v in SV.items() if "khaosat" in (v.get("depends_on") or [])])
check("khaosat khong mo cong DB / cong nao khac", all(not p.split(":")[0] in ("5432", "15432") for p in ks["ports"]))
check("khaosat khong command/volumes rieng (CMD cua Dockerfile, khong mount ma nguon)",
      "command" not in ks and "volumes" not in ks)
_hc = " ".join(map(str, (ks.get("healthcheck") or {}).get("test") or []))
check("healthcheck goi /health cong 18082 bang python (%s)" % _hc,
      "/health" in _hc and "18082" in _hc and "python" in _hc and "curl" not in _hc)
check("backend/frontend van context rieng (.dockerignore goc khong dung toi)",
      SV["backend"]["build"] == {"context": "./Backend"} and SV["frontend"]["build"] == {"context": "./Frontend"})
check("khong co <Dockerfile>.dockerignore de ghi de .dockerignore goc",
      not os.path.exists(os.path.join(ROOT, "Khaosat", "Dockerfile.dockerignore")))

DF = doc("Khaosat", "Dockerfile")
_lenh = [x.strip() for x in DF.splitlines() if x.strip() and not x.strip().startswith("#")]
_from = [x for x in _lenh if x.upper().startswith("FROM ")]
check("Dockerfile: 2 stage node:18 roi python:3.11-slim (%s)" % _from,
      len(_from) == 2 and _from[0].split()[1] == "node:18" and _from[1].split()[1] == "python:3.11-slim")
check("Dockerfile: npm ci + npm run build:khaosat", "RUN npm ci" in _lenh and "RUN npm run build:khaosat" in _lenh)
check("Dockerfile: khong COPY ca goc repo (COPY . .)", not [x for x in _lenh if re.match(r"COPY\s+\.\s", x)])
check("Dockerfile: cai Khaosat/requirements.txt", any("Khaosat/requirements.txt" in x for x in _lenh)
      and any("pip install" in x and "-r" in x for x in _lenh))
check("Dockerfile: COPY dist-khaosat tu stage build",
      any(x.startswith("COPY --from=") and "dist-khaosat" in x for x in _lenh))
_user = [x.split()[1] for x in _lenh if x.upper().startswith("USER ")]
check("Dockerfile: USER khong root (%s)" % _user, _user and _user[-1] not in ("root", "0"))
check("Dockerfile: CMD uvicorn Khaosat.api:app 0.0.0.0:18082",
      _lenh[-1] == 'CMD ["uvicorn", "Khaosat.api:app", "--host", "0.0.0.0", "--port", "18082"]')
check("Dockerfile: khong --proxy-headers/--forwarded-allow-ips='*' cung trong image",
      "forwarded-allow-ips" not in DF and "FORWARDED_ALLOW_IPS" not in DF)


def _req(txt):
    return {re.split(r"[=<>\[ ]", x, 1)[0].lower(): x.strip() for x in txt.splitlines()
            if x.strip() and not x.strip().startswith("#")}


_rk, _rb = _req(doc("Khaosat", "requirements.txt")), _req(doc("Backend", "requirements.txt"))
check("Khaosat/requirements.txt dung 6 goi (%s)" % sorted(_rk),
      set(_rk) == {"fastapi", "uvicorn", "pydantic", "slowapi", "pyyaml", "psycopg2-binary"})
check("Khaosat/requirements.txt trung phien ban Backend (%s)" % {k: (v, _rb.get(k)) for k, v in _rk.items()
                                                                  if _rb.get(k) != v},
      all(_rb.get(k) == v for k, v in _rk.items()))

DI = [x.strip() for x in doc(".dockerignore").splitlines() if x.strip() and not x.strip().startswith("#")]
check(".dockerignore: dong dau la '*' (danh sach trang)", DI[:1] == ["*"])
_mo = {x[1:] for x in DI if x.startswith("!")}
check(".dockerignore: chi mo Khaosat + phan Frontend can cho build:khaosat (%s)" % sorted(_mo),
      _mo == {"Khaosat", "Frontend/package.json", "Frontend/package-lock.json", "Frontend/vite.khaosat.config.js",
              "Frontend/src/khaosat"})
check(".dockerignore: khong mo Backend / _data / .env", not [x for x in _mo if re.search(r"Backend|_data|\.env", x)])


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)


check("Backend/.env.khaosat khong duoc git track", git("ls-files", "--error-unmatch", "Backend/.env.khaosat").returncode != 0)
check("Backend/.env.khaosat bi .gitignore", git("check-ignore", "-q", "Backend/.env.khaosat").returncode == 0)
check("Frontend/dist-khaosat bi .gitignore", git("check-ignore", "-q", "Frontend/dist-khaosat/index.html").returncode == 0)

# ============================================================================ B. tao_app + giao dien
HTML = "<!doctype html><html><body>KHAOSAT-THU-%s</body></html>" % secrets.token_hex(4)
t = tempfile.mkdtemp(prefix="ks_dist_")
try:
    os.makedirs(os.path.join(t, "assets"))
    with open(os.path.join(t, "index.html"), "w", encoding="utf-8") as f:
        f.write(HTML)
    with open(os.path.join(t, "assets", "a.js"), "w", encoding="utf-8") as f:
        f.write("console.log(1)")

    c = TestClient(api.tao_app(dist=t, rate_limit=100000))
    r = c.get("/")
    check("/ -> 200 HTML (%s %s)" % (r.status_code, r.headers.get("content-type")),
          r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html") and HTML in r.text)
    r = c.get("/?k=abc")
    check("/?k=... -> HTML", r.status_code == 200 and HTML in r.text)
    r = c.get("/index.html")
    check("/index.html -> HTML", r.status_code == 200 and HTML in r.text)
    r = c.get("/assets/a.js")
    check("/assets/a.js -> 200", r.status_code == 200 and "console.log" in r.text)
    r = c.get("/health")
    check("/health -> JSON ok (%s)" % r.text[:80],
          r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json")
          and r.json().get("ok") is True)
    r = c.get("/cau-hoi?k=x&job_title=Line%20Leader&level=Staff")
    check("/cau-hoi van la API (JSON 503 khi chua cau hinh DB), khong bi mount '/' nuot (%s %s)"
          % (r.status_code, r.text[:80]),
          r.status_code == 503 and r.headers.get("content-type", "").startswith("application/json"))
    r = c.post("/tra-loi", json={"k": "x"})
    check("POST /tra-loi van la API (503), khong 405 cua StaticFiles (%s)" % r.status_code, r.status_code == 503)
    r = c.get("/danh-muc?k=x")
    check("/danh-muc van la API (%s)" % r.status_code, r.status_code == 503)
    r = c.get("/khong-co")
    check("/khong-co -> 404 (%s)" % r.status_code, r.status_code == 404)
    r = c.get("/assets/khong-co.js")
    check("/assets/khong-co.js -> 404", r.status_code == 404)
    r = c.get("/../../etc/passwd")
    check("/../../etc/passwd khong lot ra ngoai dist", r.status_code == 404 or "root:" not in r.text)
    r = c.get("/xuat.csv")
    check("/xuat.csv van la API quan tri (503 chua dat token), khong phai file tinh", r.status_code == 503)

    os.environ["KHAOSAT_DIST"] = t
    r = TestClient(api.tao_app(rate_limit=100000)).get("/")
    check("KHAOSAT_DIST doc tu env", r.status_code == 200 and HTML in r.text)
    os.environ.pop("KHAOSAT_DIST")

    c2 = TestClient(api.tao_app(dist=os.path.join(t, "khong-ton-tai"), rate_limit=100000))
    check("dist khong ton tai -> khong mount, / 404", c2.get("/").status_code == 404)
    check("dist khong ton tai -> /health van chay", c2.get("/health").status_code == 200)
finally:
    shutil.rmtree(t)
check("DIST_MAC_DINH = <goc repo>/Frontend/dist-khaosat",
      api.DIST_MAC_DINH == os.path.join(ROOT, "Frontend", "dist-khaosat"))

# ============================================================================ C. loc log
lg = api.gan_loc_log()
api.gan_loc_log()
check("gan_loc_log chi gan mot lan", sum(isinstance(f, api.BoQueryLog) for f in lg.filters) == 1)
TOK = "3f1c0000-aaaa-bbbb-cccc-%s" % secrets.token_hex(6)
_rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                         ("1.2.3.4:5", "GET", "/tra-loi?k=KEY123&token=" + TOK, "1.1", 200), None)
check("filter khong chan ban ghi", api.BoQueryLog().filter(_rec) is True)
_m = _rec.getMessage()
check("log bo query: khong con token / k (%s)" % _m, TOK not in _m and "KEY123" not in _m and "?" not in _m)
check("log giu duong dan + ma (%s)" % _m, _m == '1.2.3.4:5 - "GET /tra-loi HTTP/1.1" 200')
_rec2 = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "khong co args", None, None)
check("ban ghi khong args van qua", api.BoQueryLog().filter(_rec2) and _rec2.getMessage() == "khong co args")
_rec3 = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                          ("1.2.3.4:5", "GET", "/health", "1.1", 200), None)
api.BoQueryLog().filter(_rec3)
check("duong khong query giu nguyen", _rec3.getMessage() == '1.2.3.4:5 - "GET /health HTTP/1.1" 200')


def _uvicorn_that():
    """Chay uvicorn that (log_config mac dinh -> dictConfig) tren 127.0.0.1 cong tam, bat log access."""
    import uvicorn

    app = api.tao_app(rate_limit=100000, dist=os.path.join(ROOT, "khong-co-dist-%s" % secrets.token_hex(3)))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=True, log_level="info")
    srv = uvicorn.Server(cfg)
    th = threading.Thread(target=srv.run, daemon=True)
    msgs = []

    class Cap(logging.Handler):
        def emit(self, record):
            msgs.append(record.getMessage())
    cap = Cap(logging.INFO)
    th.start()
    try:
        for _ in range(100):
            if srv.started:
                break
            time.sleep(0.05)
        logging.getLogger("uvicorn.access").addHandler(cap)
        for path in ("/health?token=" + TOK, "/tra-loi?k=KEY123&token=" + TOK):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=5).read()
            except Exception:  # noqa: BLE001 — /tra-loi tra 503, chi can dong log
                pass
        time.sleep(0.2)
    finally:
        srv.should_exit = True
        th.join(10)
        logging.getLogger("uvicorn.access").removeHandler(cap)
    return srv.started, msgs


_ok, _msgs = _uvicorn_that()
check("uvicorn that khoi dong duoc", _ok)
check("uvicorn that: co 2 dong log access (%s)" % _msgs, len(_msgs) >= 2)
check("uvicorn that: log khong chua token / k (%s)" % _msgs, _msgs and not [x for x in _msgs if TOK in x or "KEY123" in x])
check("uvicorn that: log giu duong dan (%s)" % _msgs,
      any('"GET /health HTTP' in x for x in _msgs) and any('"GET /tra-loi HTTP' in x for x in _msgs))

# ============================================================================ D. db.che (B45d)
check("che: 'FAC01-2025-0012' khong bi che (%s)" % db.che("FAC01-2025-0012"),
      db.che("FAC01-2025-0012") == "FAC01-2025-0012")
_s = "Lo FAC01-2025-0012 loi, goi 0912 345 678"
check("che: ma lo giu, SDT sau van che (%s)" % db.che(_s), db.che(_s) == "Lo FAC01-2025-0012 loi, goi [so-dien-thoai]")
check("che: 'DJVN1-2026-00123' (ma DJVN) khong bi che", db.che("DJVN1-2026-00123") == "DJVN1-2026-00123")
check("che: 'sdt: 0912345678' van che", db.che("sdt: 0912345678") == "sdt: [so-dien-thoai]")
check("che: dinh chu so lien 'SDT0912345678' van che", db.che("SDT0912345678") == "SDT[so-dien-thoai]")
check("che: dinh chu 'sdt+84912345678' van che", db.che("sdt+84912345678") == "sdt[so-dien-thoai]")
for _nhan, _so in (("Zalo", "0912 345 678"), ("sdt", "0912.345.678"), ("Hotline", "0912-345-678"),
                   ("Kakao", "010 1234 5678"), ("tel.", "0912.345.678")):
    check("che: SDT dinh nhan co dau tach '%s%s' van che" % (_nhan, _so),
          db.che(_nhan + _so) == _nhan + "[so-dien-thoai]")
for _ma in ("DJVN1-2025-0012", "WO-20251231-0001", "lot20251231123", "OT840000", "PO0001-0001", "No.0001.0001",
            "Ver.2025.12.31"):
    check("che: ma '%s' khong bi che (%s)" % (_ma, db.che(_ma)), db.che(_ma) == _ma)
check("che: '(+84) 912 345 678' van che", db.che("(+84) 912 345 678") == "[so-dien-thoai]")
check("che: '(028) 3823 4567' van che", db.che("(028) 3823 4567") == "[so-dien-thoai]")
_pd = {c for c in range(sys.maxunicode + 1) if unicodedata.category(chr(c)) == "Pd"}
check("_PD viet san chua moi Pd cua Python dang chay (unicode %s, thieu %s)"
      % (unicodedata.unidata_version, sorted(map(hex, _pd - set(db._PD)))), _pd <= set(db._PD))
_la = [hex(c) for c in db._PD if unicodedata.category(chr(c)) not in ("Pd", "Cn")]
check("_PD chi gom Pd (hoac chua gan o Unicode cu) (%s)" % _la, not _la)
check("_GACH map du Pd + U+2212/U+30FB/U+00B7 -> '-'",
      all(db._GACH.get(c) == ord("-") for c in _pd | {0x2212, 0x30FB, 0x00B7}))
check("db.py khong quet ca bang Unicode luc import", "maxunicode" not in doc("Khaosat", "db.py"))
check("che: gach U+2011 '0912‑345‑678' van che", db.che("0912‑345‑678") == "[so-dien-thoai]")


# ============================================================================ E. quan_tri (Docker)
def chay(argv, conn):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = quan_tri.main(argv, conn=conn)
    return rc, buf.getvalue()


_err = io.StringIO()
with contextlib.redirect_stderr(_err):
    _rc = quan_tri.main(["ds-vong"])
check("quan_tri khong co KHAOSAT_DATABASE_URL -> ma 2 (%s, %s)" % (_rc, _err.getvalue().strip()),
      _rc == 2 and "KHAOSAT_DATABASE_URL" in _err.getvalue())
for _ten in ("", "   "):
    _err = io.StringIO()
    with contextlib.redirect_stderr(_err):
        _rc = quan_tri.main(["mo-vong", _ten])
    check("mo-vong ten %r -> ma 2 (%s)" % (_ten, _err.getvalue().strip()), _rc == 2 and "LOI" in _err.getvalue())
# Noi DB hong: cong dong tren loopback; mat khau trong DSN khong duoc lo ra, khong traceback
_mk = "MK-" + secrets.token_hex(6)
_s = socket.socket()
_s.bind(("127.0.0.1", 0))
_cong = _s.getsockname()[1]
_s.close()
os.environ["KHAOSAT_DATABASE_URL"] = "postgresql://u:%s@127.0.0.1:%d/x?connect_timeout=3" % (_mk, _cong)
_err, _out = io.StringIO(), io.StringIO()
try:
    with contextlib.redirect_stderr(_err), contextlib.redirect_stdout(_out):
        _rc = quan_tri.main(["ds-vong"])
    _tb = None
except Exception as e:  # noqa: BLE001
    _rc, _tb = None, e
os.environ.pop("KHAOSAT_DATABASE_URL")
_all = _err.getvalue() + _out.getvalue()
check("quan_tri noi DB hong -> 'LOI:' ma 1, khong nem (%s, %s, %s)" % (_rc, _tb, _all.strip()),
      _rc == 1 and _tb is None and _all.startswith("LOI:"))
check("quan_tri noi DB hong khong lo mat khau / DSN", _mk not in _all and "postgresql://" not in _all)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return sh(["docker", "image", "inspect", IMAGE], timeout=20).returncode == 0
    except Exception:  # noqa: BLE001
        return False


def docker_part():
    import psycopg2

    cname = "sun_test_" + secrets.token_hex(5)
    pw = secrets.token_hex(12)
    try:
        # Khong -p: khong mo cong nao tren may chu; noi IP bridge cua container
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw", "-e", "POSTGRES_PASSWORD=" + pw,
                "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return
        ip = sh(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                 cname]).stdout.strip()
        dsn = "postgresql://sun_dw:%s@%s:5432/sun_dw?connect_timeout=5" % (pw, ip)
        try:
            conn = psycopg2.connect(dsn)
        except psycopg2.OperationalError as e:
            check("KHONG noi duoc IP bridge %s cua container tam (%s)" % (ip, e), False)
            return
        conn.autocommit = True
        try:
            _cases(conn, dsn)
        finally:
            conn.close()
    finally:
        sh(["docker", "rm", "-f", "-v", cname])


def _schema_v1(conn):
    """DB nhu tren 113 truoc B50: bang v1 (respondent chua co cot product) co san bai va cau tra loi vong 1."""
    with conn.cursor() as cur:
        cur.execute(
            "CREATE SCHEMA khaosat;"
            "CREATE TABLE khaosat.round (id serial PRIMARY KEY, name text NOT NULL, opened_at timestamptz NOT NULL "
            "DEFAULT now(), closed_at timestamptz, link_key text NOT NULL UNIQUE);"
            "CREATE TABLE khaosat.respondent (id bigserial PRIMARY KEY, token uuid NOT NULL UNIQUE, round_id integer "
            "NOT NULL REFERENCES khaosat.round(id), name text NOT NULL, job_title text NOT NULL, level text NOT NULL, "
            "factory text NOT NULL, lang text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());"
            "CREATE TABLE khaosat.answer (respondent_id bigint NOT NULL REFERENCES khaosat.respondent(id), "
            "question_id text NOT NULL, item text NOT NULL DEFAULT '', value_num numeric, value_text text, "
            "answered_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (respondent_id, question_id, item));"
            "INSERT INTO khaosat.round (name, link_key, closed_at) VALUES ('vong-1', 'k-v1', now());"
            "INSERT INTO khaosat.respondent (token, round_id, name, job_title, level, factory, lang) VALUES "
            "('11111111-1111-1111-1111-111111111111', 1, 'Nguoi v1', 'IT/MES Admin', 'Manager', 'TMS', 'vi');"
            "INSERT INTO khaosat.answer (respondent_id, question_id, item, value_text) VALUES "
            "(1, 'K2-GD-01', '', 'khong_can'), (1, 'K2-TOP3', '', 'K2-GD-01,K2-GD-02');")


def _cases(conn, dsn):
    # B50: tao-schema tren DB v1 da co du lieu -> them cot product, giu nguyen bai / cau tra loi cu
    _schema_v1(conn)
    rc, out = chay(["tao-schema"], conn)
    check("B50 tao-schema tren DB v1 co du lieu (%s)" % out.strip(), rc == 0 and "OK" in out)
    with conn.cursor() as cur:
        cur.execute("SELECT name, product FROM khaosat.respondent")
        check("B50 bai v1 con, product = 'chat_ai'", cur.fetchall() == [("Nguoi v1", "chat_ai")])
        cur.execute("SELECT count(*) FROM khaosat.answer")
        check("B50 cau tra loi v1 con nguyen (2 dong)", cur.fetchone()[0] == 2)
        cur.execute("SELECT is_nullable, column_default FROM information_schema.columns WHERE table_schema = "
                    "'khaosat' AND table_name = 'respondent' AND column_name = 'product'")
        check("B50 cot product NOT NULL DEFAULT 'chat_ai'", cur.fetchall() == [("NO", "'chat_ai'::text")])
        cur.execute("SELECT submitted_at FROM khaosat.respondent")
        check("B50b tao-schema tren DB v1: bai cu submitted_at NULL", cur.fetchall() == [(None,)])
        # B50b: DB dang o trang thai B50 (co product, CHUA co submitted_at) + co bai dang lam do va cau tra loi v2
        # -> tao-schema bang image moi them cot, giu nguyen du lieu, bai cu chua nop (NULL)
        cur.execute("ALTER TABLE khaosat.respondent DROP COLUMN submitted_at")
        cur.execute("INSERT INTO khaosat.round (name, link_key) VALUES ('chat-v2', 'k-v2')")
        cur.execute("INSERT INTO khaosat.respondent (token, round_id, name, job_title, level, factory, lang, product) "
                    "VALUES ('22222222-2222-2222-2222-222222222222', 2, 'Nguoi v2', 'Line Leader', 'Staff', "
                    "'TMS,DJVN', 'vi', 'chat_ai')")
        cur.execute("INSERT INTO khaosat.answer (respondent_id, question_id, item, value_num) VALUES "
                    "(2, 'A1-PHUT-NGAY', '', 30)")
    rc, out = chay(["tao-schema"], conn)
    check("B50b tao-schema tren DB B50 co du lieu (%s)" % out.strip(), rc == 0 and "OK" in out)
    rc, out = chay(["tao-schema"], conn)
    check("B50b tao-schema chay lai van OK", rc == 0 and "OK" in out)
    with conn.cursor() as cur:
        cur.execute("SELECT data_type, is_nullable FROM information_schema.columns WHERE table_schema = 'khaosat' "
                    "AND table_name = 'respondent' AND column_name = 'submitted_at'")
        check("B50b cot submitted_at timestamptz NULL duoc", cur.fetchall() == [("timestamp with time zone", "YES")])
        cur.execute("SELECT name, product, submitted_at FROM khaosat.respondent ORDER BY id")
        check("B50b hai bai cu con nguyen, chua nop", cur.fetchall() == [("Nguoi v1", "chat_ai", None),
                                                                        ("Nguoi v2", "chat_ai", None)])
        cur.execute("SELECT count(*) FROM khaosat.answer")
        check("B50b cau tra loi con nguyen (3 dong)", cur.fetchone()[0] == 3)
        # bai cu nop duoc sau khi them cot (API moi tren DB cu)
        rid2 = 2
        at = db.nop(conn, rid2)
        check("B50b db.nop bai cu -> thoi diem, goi lai giu nguyen", at is not None and db.nop(conn, rid2) == at)
        # bang v1 dung lai tu dau cho cac ca ben duoi (dem vong tu 0); xoa TRONG container tam cua chinh test nay
        cur.execute("DROP SCHEMA khaosat CASCADE")
    rc, out = chay(["tao-schema"], conn)
    check("tao-schema lan 1 (%s)" % out.strip(), rc == 0 and "OK" in out)
    rc, out = chay(["tao-schema"], conn)
    check("tao-schema lan 2 van OK (idempotent)", rc == 0 and "OK" in out)

    rc, out1 = chay(["mo-vong", "vong-1"], conn)
    k1 = re.search(r"link_key=(\S+)", out1)
    check("mo-vong vong-1 in link_key (%s)" % out1.strip(), rc == 0 and k1 and len(k1.group(1)) >= 30)
    rc, out2 = chay(["mo-vong", "vong-1"], conn)
    k2 = re.search(r"link_key=(\S+)", out2)
    check("mo-vong vong-1 lan 2 in lai key cu, khong tao vong moi (%s)" % out2.strip(),
          rc == 0 and k2 and k1 and k2.group(1) == k1.group(1) and "Da co" in out2)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM khaosat.round WHERE name = 'vong-1'")
        check("chi mot vong-1", cur.fetchone()[0] == 1)
    rc, out3 = chay(["mo-vong", "vong-2"], conn)
    k3 = re.search(r"link_key=(\S+)", out3)
    check("vong ten khac -> key khac", k3 and k1 and k3.group(1) != k1.group(1))

    rc, ds = chay(["ds-vong"], conn)
    dong = [x for x in ds.splitlines() if x.strip()]
    check("ds-vong liet ke 2 vong (%s)" % ds.strip(), rc == 0 and len(dong) == 2 and "vong-1" in dong[0])
    rid = int(dong[0].split("\t")[0])

    # vong mo -> API nhan key; dong -> 403
    c = TestClient(api.tao_app(dsn=dsn, rate_limit=100000, dist=os.path.join(ROOT, "khong-co-%s" % secrets.token_hex(3))))
    check("key vong-1 dung duoc voi API (/danh-muc 200)", c.get("/danh-muc?k=" + k1.group(1)).status_code == 200)
    rc, out = chay(["dong-vong", str(rid)], conn)
    check("dong-vong -> 0 (%s)" % out.strip(), rc == 0 and "OK" in out)
    check("vong da dong -> API 403", c.get("/danh-muc?k=" + k1.group(1)).status_code == 403)
    rc, out = chay(["dong-vong", str(rid)], conn)
    check("dong-vong lai vong da dong -> ma 1", rc == 1)
    rc, out = chay(["dong-vong", "999999"], conn)
    check("dong-vong id khong co -> ma 1", rc == 1)
    rc, out4 = chay(["mo-vong", "vong-1"], conn)
    k4 = re.search(r"link_key=(\S+)", out4)
    check("vong-1 da dong -> mo-vong vong-1 tao vong MOI, key moi",
          k4 and k4.group(1) != k1.group(1) and "Mo vong" in out4)
    rc, ds = chay(["ds-vong"], conn)
    check("ds-vong hien vong da dong co ngay dong", len([x for x in ds.splitlines() if "dong=-" not in x and x]) == 1)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan E — khong co docker (hoac khong co image %s)" % IMAGE)

for k, v in _SAVED.items():
    if v is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = v
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
