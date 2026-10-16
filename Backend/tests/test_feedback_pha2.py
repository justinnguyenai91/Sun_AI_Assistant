# -*- coding: utf-8 -*-
"""B56a vong 2 — tester: pha cac cho vua sua (nginx /feedback, kep ngay/offset, cau hoi theo dung nguoi).

N. Docker: container nginx tam sun_test_nginx_<hex> tu image sun-frontend, mount nginx.conf cua worktree CHI DOC,
   `--add-host backend:127.0.0.1` -> moi request lot qua nginx ra 502 (khong ai nghe 9000), KHONG cham backend that,
   khong publish cong, khong vao network sun_default. nginx -t; 16384 byte -> 502 (qua nginx), 16385 -> 413;
   body hop le lon nhat (ensure_ascii) khong bi 413; /admin/api/feedback di qua khoi /admin/.
P. Docker: Postgres tam sun_test_<hex> (khong cong): kep ngay bien, offset bien, limit bien, cau hoi theo dung user
   (request_log NULL user, chi user khac, nhieu dong cung user, email co dau).
finally `docker rm -f -v` dung ten container da tao.
"""
import io
import json
import os
import secrets
import sys
from datetime import datetime, timezone

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _fact_base import IMAGE, sh, wait_pg_ready  # noqa: E402

FE_IMAGE = "dthausdockerhub/aichatbox:sun-frontend"
API_KEY = "khoa-pha2-b56a"
ADMIN_KEY = "admin-pha2-b56a-" + secrets.token_hex(4)
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "true"}
POP = ("ADMIN_API_KEY", "DATABASE_URL")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def restore_env():
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def has_image(img):
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        r = sh(["docker", "image", "ls", "-q", img], timeout=20)
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:  # noqa: BLE001
        return False


def _ask(cname):
    st = sh(["docker", "ps", "-q", "--filter", "name=^/%s$" % cname, "--filter", "status=running"])
    if st.returncode != 0 or not st.stdout.strip():
        return ("dead", st.stderr.strip())
    if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode != 0:
        return ("err", "pg_isready")
    r = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc", "SELECT 1"])
    return ("ok", "") if r.returncode == 0 and r.stdout.strip() == "1" else ("err", r.stderr.strip())


def legit_max_body():
    # Body hop le lon nhat backend chap nhan: user_id 100, request_id 40, ly_do 500 ky tu emoji, Python ensure_ascii
    # (moi emoji -> \\ud83d\\ude00 = 12 byte). FE dung JSON.stringify (UTF-8 tho, 4 byte/emoji) -> nho hon.
    return json.dumps({"user_id": "😀" * 100, "request_id": "r" * 40, "vote": "down", "ly_do": "😀" * 500}).encode()


# ============================================================================ N. nginx
def part_n():
    conf = os.path.join(REPO, "Frontend", "nginx.conf")
    name = "sun_test_nginx_" + secrets.token_hex(4)
    try:
        r = sh(["docker", "run", "-d", "--name", name, "--add-host", "backend:127.0.0.1",
                "-v", conf + ":/etc/nginx/conf.d/default.conf:ro", FE_IMAGE], timeout=60)
        check("docker run nginx tam (%s)" % r.stderr.strip()[:120], r.returncode == 0)
        if r.returncode != 0:
            return
        t = sh(["docker", "exec", name, "nginx", "-t"], timeout=30)
        check("nginx -t thanh cong (%s)" % t.stderr.strip()[-160:], t.returncode == 0)
        big = legit_max_body()
        check("body hop le lon nhat < 16 KiB (%d byte)" % len(big), len(big) < 16384)

        def post(path, nbytes=None, extra=""):
            gen = "head -c %d /dev/zero | tr '\\0' x > /tmp/b && " % nbytes if nbytes is not None else ": > /tmp/b && "
            cmd = (gen + "curl -s -o /dev/null -w '%%{http_code}' -X POST %s -H 'Content-Type: application/json' "
                   "--data-binary @/tmp/b http://127.0.0.1%s" % (extra, path))
            return sh(["docker", "exec", name, "sh", "-c", cmd], timeout=30).stdout.strip()

        check("POST /feedback 10 byte -> qua nginx toi backend (502 vi khong ai nghe)", post("/feedback", 10) == "502")
        check("POST /feedback 16384 byte -> van qua (502)", post("/feedback", 16384) == "502")
        check("POST /feedback 16385 byte -> 413 tai nginx", post("/feedback", 16385) == "413")
        check("POST /feedback 1 MB chunked -> 413",
              post("/feedback", 1 << 20, "-H 'Transfer-Encoding: chunked'") == "413")
        # body hop le lon nhat: ghi bang printf base64 tranh escape shell
        import base64
        b64 = base64.b64encode(big).decode()
        cmd = ("echo %s | base64 -d > /tmp/l && curl -s -o /dev/null -w '%%{http_code}' -X POST "
               "-H 'Content-Type: application/json' --data-binary @/tmp/l http://127.0.0.1/feedback" % b64)
        check("body hop le lon nhat KHONG bi 413", sh(["docker", "exec", name, "sh", "-c", cmd],
                                                      timeout=30).stdout.strip() == "502")
        g = sh(["docker", "exec", name, "sh", "-c",
                "curl -s -o /dev/null -w '%{http_code}' 'http://127.0.0.1/admin/api/feedback?limit=1'"]).stdout.strip()
        check("GET /admin/api/feedback qua khoi /admin/ (502) (%s)" % g, g == "502")
        o = sh(["docker", "exec", name, "sh", "-c",
                "curl -s -o /dev/null -w '%{http_code}' -X OPTIONS -H 'Origin: http://x' "
                "-H 'Access-Control-Request-Method: POST' http://127.0.0.1/feedback"]).stdout.strip()
        check("OPTIONS /feedback (preflight) cung chuyen ve backend (502) (%s)" % o, o == "502")
        a = post("/analyze", 10)
        check("/analyze khong bi anh huong (502) (%s)" % a, a == "502")
        logs = sh(["docker", "logs", name], timeout=30)
        check("log nginx: 413 do client_max_body_size",
              "too large body" in (logs.stdout + logs.stderr))
    finally:
        sh(["docker", "rm", "-f", "-v", name], timeout=60)


# ============================================================================ P. postgres
def part_p(c, dsn):
    import psycopg2
    from app.models import database

    c.portal.call(database.init_db)
    conn = psycopg2.connect(dsn)
    conn.autocommit = True

    def q(sql, args=()):
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if cur.description else None

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    H = {"Authorization": "Bearer " + API_KEY}
    AH = {"X-Admin-Key": ADMIN_KEY}
    nguyen = "nguyễn.văn@x"

    def setup(session, uid, rids):
        cid = q("INSERT INTO conversations (session_id, user_id, factory_code, locale, created_at, updated_at) "
                "VALUES (%s,%s,'TMS','vi',%s,%s) RETURNING id", (session, uid, now, now))[0][0]
        for rid in rids:
            q("INSERT INTO messages (conversation_id, role, content, request_id, created_at) "
              "VALUES (%s,'assistant','nd',%s,%s)", (cid, rid, now))

    def log(rid, uid, ques):
        q("INSERT INTO request_log (created_at, usage_date, request_id, user_id, question, prompt_tokens, "
          "completion_tokens, total_tokens) VALUES (%s,'2026-10-03',%s,%s,%s,0,0,0)", (now, rid, uid, ques))

    setup("sA", "a@x", ["Q1", "Q2", "Q3", "QD"])
    setup("sB", "b@x", ["QD"])
    setup("sN", nguyen, ["QN"])
    log("Q1", None, "khong user")        # dong cu khong user_id
    log("Q2", "b@x", "rieng-B-Q2")            # chi nguoi khac co dong log cung rid
    log("Q3", "a@x", "Q3 cu")
    log("Q3", "a@x", "Q3 moi")
    log("QD", "a@x", "QD cua A 1")
    log("QD", "a@x", "QD cua A 2")
    log("QD", "b@x", "QD cua B 1")
    log("QD", "b@x", "QD cua B 2")
    log("QN", nguyen, "cau co dau")
    for uid, rid, v in (("a@x", "Q1", "up"), ("a@x", "Q2", "down"), ("a@x", "Q3", "up"), ("a@x", "QD", "up"),
                        ("b@x", "QD", "down"), (nguyen, "QN", "down")):
        r = c.post("/feedback", json={"user_id": uid, "request_id": rid, "vote": v}, headers=H)
        check("bo phieu %s/%s -> 200 (%s)" % (uid, rid, r.status_code), r.status_code == 200)

    base = "/admin/api/feedback"
    rng = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
    r = c.get(base, params=rng, headers=AH)
    j = r.json()
    items = j["items"]
    check("6 phieu, khong nhan doi do nhieu dong request_log (%d)" % len(items), len(items) == 6 and j["total"] == 6)
    qs = {(it["request_id"], it["vote"]): it["question"] for it in items}
    check("Q1: request_log khong user_id -> question null (%r)" % qs.get(("Q1", "up")), qs.get(("Q1", "up")) is None)
    check("Q2: chi nguoi khac co log -> null, khong lo cau cua B (%r)" % qs.get(("Q2", "down")),
          qs.get(("Q2", "down")) is None and "rieng-B-Q2" not in r.text)
    check("Q3: lay dong moi nhat cua dung nguoi", qs.get(("Q3", "up")) == "Q3 moi")
    check("QD: A -> cau moi nhat cua A, B -> cua B (%s)" % [qs.get(("QD", "up")), qs.get(("QD", "down"))],
          qs.get(("QD", "up")) == "QD cua A 2" and qs.get(("QD", "down")) == "QD cua B 2")
    check("QN: email co dau khop", qs.get(("QN", "down")) == "cau co dau")
    check("van khong lo user_id", "a@x" not in r.text and "b@x" not in r.text and nguyen not in r.text)

    full = j["total"]
    for ten, params, exp in (
        ("0001-01-01 ca hai", {"date_from": "0001-01-01", "date_to": "0001-01-01"}, ("0001-01-02", "0001-01-02", 0)),
        ("9999-12-31 ca hai", {"date_from": "9999-12-31", "date_to": "9999-12-31"}, ("9999-12-30", "9999-12-30", 0)),
        ("dao nguoc 9999 -> 0001", {"date_from": "9999-12-31", "date_to": "0001-01-01"},
         ("0001-01-02", "9999-12-30", full)),
        ("0001-01-02 chinh xac", {"date_from": "0001-01-02", "date_to": "2026-12-31"}, ("0001-01-02", "2026-12-31", full)),
        ("9999-12-30 chinh xac", {"date_from": "2026-01-01", "date_to": "9999-12-30"}, ("2026-01-01", "9999-12-30", full)),
    ):
        r = c.get(base, params=params, headers=AH)
        jj = r.json() if r.status_code == 200 else {}
        got = (jj.get("date_from"), jj.get("date_to"), jj.get("total"))
        check("ngay bien %s -> 200 %s (%s %s)" % (ten, exp, r.status_code, got), r.status_code == 200 and got == exp)
    for ten, params, exp_off, exp_lim, n_items in (
        ("offset 10^9", {"offset": 10 ** 9}, 10 ** 9, 200, 0),
        ("offset 10^9+1", {"offset": 10 ** 9 + 1}, 10 ** 9, 200, 0),
        ("offset 2^63-1", {"offset": 2 ** 63 - 1}, 10 ** 9, 200, 0),
        ("offset -1", {"offset": -1}, 0, 200, full),
        ("offset 5", {"offset": 5}, 5, 200, full - 5),
        ("limit 1001", {"limit": 1001}, 0, 1000, full),
        ("limit -1", {"limit": -1}, 0, 1, 1),
    ):
        r = c.get(base, params=dict(rng, **params), headers=AH)
        jj = r.json() if r.status_code == 200 else {}
        check("%s -> 200, offset=%s limit=%s, %d dong (%s %s/%s/%s)"
              % (ten, exp_off, exp_lim, n_items, r.status_code, jj.get("offset"), jj.get("limit"),
                 len(jj.get("items") or [])),
              r.status_code == 200 and jj.get("offset") == exp_off and jj.get("limit") == exp_lim
              and len(jj["items"]) == n_items and jj["total"] == full)
    conn.close()


def main():
    os.environ.update(ENV)
    for k in POP:
        os.environ.pop(k, None)
    if has_image(FE_IMAGE):
        part_n()
    else:
        print("BO QUA phan N — khong co docker/image %s" % FE_IMAGE)
    cname = None
    try:
        if not has_image(IMAGE):
            print("BO QUA phan P — khong co docker/image %s" % IMAGE)
            return
        cname = "sun_test_" + secrets.token_hex(5)
        pw = secrets.token_hex(12)
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + pw, "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        if not wait_pg_ready(lambda: _ask(cname)):
            check("postgres trong %s khong san sang" % cname, False)
            return
        ip = sh(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                 cname]).stdout.strip()
        check("co IP bridge cua container tam", bool(ip))
        dsn = "postgresql://sun_dw:%s@%s:5432/sun_dw" % (pw, ip)
        os.environ["DATABASE_URL"] = dsn
        os.environ["ADMIN_API_KEY"] = ADMIN_KEY

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from app import admin_api, history
        from app.models import database

        check("engine tro dung DSN dat cho test", database.DATABASE_URL == dsn)
        app = FastAPI()
        app.include_router(history.router)
        app.include_router(admin_api.router)
        with TestClient(app, raise_server_exceptions=False) as c:
            part_p(c, dsn)
            c.portal.call(database.async_engine.dispose)
    finally:
        if cname:
            sh(["docker", "rm", "-f", "-v", cname])
        restore_env()


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
