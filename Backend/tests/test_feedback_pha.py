# -*- coding: utf-8 -*-
"""B56a — tester: ca pha POST /feedback, GET /admin/api/feedback, create_all tren schema cu.

S. Kiem tinh: nginx cua frontend (cong 18081 ma tai lieu FE dung lam SUN_BASE) phai chuyen /feedback ve backend.
P. Docker: container Postgres tam sun_test_<hex> (KHONG publish cong, IP lay bang docker inspect -f IPAddress).
   1. Schema cu (moi bang tru message_feedback) + du lieu -> init_db -> chi them message_feedback, bang cu y nguyen.
   2. So huu: hoa/thuong, khoang trang, NFD, ky tu LIKE, SQLi trong request_id/user_id -> 404 mot cau, khop /history.
   3. Do request_id qua thoi gian tra loi (404 khong co vs cua nguoi khac).
   4. Body lon, JSON long sau trong object, Content-Type sai, vote " up"/"UP"/True.
   5. Admin: limit am/qua lon, offset am/qua lon, ngay bien 0001-01-01 / 9999-12-31, SQLi qua tham so.
   6. Admin: request_id trung giua 2 user -> cau hoi phai cua dung nguoi bo phieu.
finally `docker rm -f -v` dung ten container da tao.
"""
import io
import os
import re
import secrets
import statistics
import sys
import time
import unicodedata
from datetime import datetime, timezone

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _fact_base import IMAGE, sh, wait_pg_ready  # noqa: E402

API_KEY = "khoa-pha-b56a"
ADMIN_KEY = "admin-pha-b56a-" + secrets.token_hex(4)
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


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        r = sh(["docker", "image", "ls", "-q", IMAGE], timeout=20)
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


def H():
    return {"Authorization": "Bearer " + API_KEY}


def AH():
    return {"X-Admin-Key": ADMIN_KEY}


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ============================================================================ S. kiem tinh nginx
def part_s():
    conf = open(os.path.join(REPO, "Frontend", "nginx.conf"), encoding="utf-8").read()
    # Tai lieu FE: SUN_BASE = cong 18081 = nginx frontend. Khong co location -> POST roi vao SPA tinh (405).
    has = re.search(r"location\s+(=\s*)?/feedback\b[^{]*\{[^}]*proxy_pass\s+http://backend:9000/feedback", conf)
    check("nginx.conf co location /feedback proxy ve backend (FE goi SUN_BASE:18081/feedback)", bool(has))
    doc = open(os.path.join(REPO, "docs", "huong-dan-FE-tich-hop-Sun.md"), encoding="utf-8").read()
    check("docs FE 6c co POST /feedback", "POST /feedback" in doc)
    for f in ('"user_id"', '"request_id"', '"vote"', '"ly_do"', "`404`", "`422`", "`503`", "`401` / `403`"):
        check("docs FE 6c nhac %s" % f, f in doc.split("## 6c.", 1)[-1].split("## 7.", 1)[0])
    check("docs FE 6b.2 co truong feedback", '"feedback": "up" | "down" | null' in doc)


# ============================================================================ P. docker
def part_p(c, dsn, cname):
    import psycopg2
    from sqlalchemy import text as _t

    from app.models import database
    from app.models.conversation import Base

    # ---- 1. schema cu: moi bang tru message_feedback, co du lieu, roi init_db
    old_tables = [t for t in Base.metadata.sorted_tables if t.name != "message_feedback"]

    async def make_old():
        async with database._get_async_engine().begin() as conn:
            await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=old_tables))
            # Schema prod truoc B56a = create_all + cac lenh bo sung tay cua init_db (chep nguyen van)
            for stmt in (
                "ALTER TABLE messages ADD COLUMN IF NOT EXISTS request_id VARCHAR(40)",
                "ALTER TABLE messages ADD COLUMN IF NOT EXISTS response_json JSON",
                "ALTER TABLE llm_usage ADD COLUMN IF NOT EXISTS key_ref VARCHAR(24)",
                "CREATE INDEX IF NOT EXISTS ix_messages_request_id ON messages (request_id)",
                "CREATE INDEX IF NOT EXISTS idx_conversations_user_updated ON conversations (user_id, updated_at)",
            ):
                await conn.execute(_t(stmt))

    c.portal.call(make_old)
    conn = psycopg2.connect(dsn)
    conn.autocommit = True

    def q(sql, args=()):
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if cur.description else None

    check("truoc init_db chua co message_feedback",
          q("SELECT to_regclass('public.message_feedback') IS NULL")[0][0])
    now = _utcnow()

    def conv(session, user, fac):
        return q("INSERT INTO conversations (session_id, user_id, factory_code, locale, created_at, updated_at) "
                 "VALUES (%s, %s, %s, 'vi', %s, %s) RETURNING id", (session, user, fac, now, now))[0][0]

    def msg(cid, role, rid):
        q("INSERT INTO messages (conversation_id, role, content, request_id, created_at) VALUES (%s,%s,%s,%s,%s)",
          (cid, role, "nd", rid, now))

    ca = conv("sA", "a@x", "TMS")
    msg(ca, "user", "R1")
    msg(ca, "assistant", "R1")
    msg(ca, "assistant", "RDUP")
    cb = conv("sB", "b@x", "DJVN")
    msg(cb, "assistant", "R9")
    msg(cb, "assistant", "RDUP")
    # nguoi dung co email dang ky voi chu hoa/khoang trang (nhu /analyze luu nguyen van)
    cu = conv("sU", "Upper@X", "TMS")
    msg(cu, "assistant", "RU")
    nfc = unicodedata.normalize("NFC", "nguyễn@x")
    cn = conv("sN", nfc, "TMS")
    msg(cn, "assistant", "RN")
    for rid, uid, ques in (("RDUP", "a@x", "cau cua A"), ("RDUP", "b@x", "cau cua B")):
        q("INSERT INTO request_log (created_at, usage_date, request_id, user_id, question, prompt_tokens, "
          "completion_tokens, total_tokens) VALUES (%s, '2026-10-03', %s, %s, %s, 0, 0, 0)", (now, rid, uid, ques))

    def dump_old():
        r = sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-d", "sun_dw", "-s",
                "-T", "message_feedback", "-T", "message_feedback_id_seq"])
        if r.returncode != 0:
            return "LOI " + r.stderr
        # pg_dump 17.6+ in khoa ngau nhien moi lan (\\restrict <key>) -> bo dong do truoc khi so
        return "\n".join(x for x in r.stdout.splitlines() if not x.startswith(("\\restrict", "\\unrestrict")))

    def counts():
        return {t.name: q("SELECT count(*) FROM %s" % t.name)[0][0] for t in old_tables}

    s0, c0 = dump_old(), counts()
    c.portal.call(database.init_db)
    s1, c1 = dump_old(), counts()
    check("create_all tren schema cu: co them message_feedback",
          q("SELECT to_regclass('public.message_feedback') IS NOT NULL")[0][0])
    if s0 != s1:
        import difflib
        print("\n".join(list(difflib.unified_diff(s0.splitlines(), s1.splitlines(), lineterm=""))[:40]))
    check("create_all tren schema cu: schema bang cu khong doi (pg_dump -s giong het)", s0 == s1 and "LOI" not in s0)
    check("create_all tren schema cu: so dong bang cu giu (%s / %s)" % (c0, c1), c0 == c1)
    cols = [r[0] for r in q("SELECT column_name FROM information_schema.columns WHERE table_name='message_feedback' "
                            "ORDER BY ordinal_position")]
    check("message_feedback co factory_code (%s)" % cols, "factory_code" in cols and "user_id" in cols)
    c.portal.call(database.init_db)
    check("init_db lan 2: schema van y nguyen", dump_old() == s0)

    def fb(user_id, request_id, vote="up", **extra):
        body = {"user_id": user_id, "request_id": request_id, "vote": vote}
        body.update(extra)
        return c.post("/feedback", json=body, headers=H())

    r404 = fb("a@x", "KHONGCO")
    check("goc: 404 khong co (%s)" % r404.status_code, r404.status_code == 404)
    check("goc: chu dung bo phieu duoc", fb("a@x", "R1").status_code == 200)

    # ---- 2. so huu
    for ten, uid, rid in (
        ("hoa/thuong A@X", "A@X", "R1"), ("khoang trang dau", " a@x", "R1"), ("khoang trang cuoi", "a@x ", "R1"),
        ("tab cuoi", "a@x\t", "R1"), ("LIKE %", "%", "R1"), ("LIKE _@x", "_@x", "R1"),
        ("SQLi user_id", "x' OR '1'='1", "R1"), ("SQLi request_id", "a@x", "R1' OR '1'='1"),
        ("upper -> lower", "upper@x", "RU"), ("NFD cua email NFC", unicodedata.normalize("NFD", nfc), "RN"),
        ("zero-width", "a@x​", "R1"), ("fullwidth @", "a＠x", "R1"),
        ("B dung request_id cua A trong cuoc RDUP? (rid cua B ok, R1 thi khong)", "b@x", "R1"),
    ):
        r = fb(uid, rid)
        check("so huu %s -> 404 cung cau (%s %s)" % (ten, r.status_code, r.text[:80]),
              r.status_code == 404 and r.text == r404.text)
    check("email co chu hoa dung nguyen van -> 200", fb("Upper@X", "RU").status_code == 200)
    check("email NFC dung nguyen van -> 200", fb(nfc, "RN").status_code == 200)
    # /history so khop giong het (chinh xac tung byte)
    for uid in ("A@X", " a@x", "a@x "):
        r = c.get("/history/conversations/sA", params={"user_id": uid}, headers=H())
        check("/history voi %r cung 404 (nhat quan voi /feedback)" % uid, r.status_code == 404)
    check("khong dong nao lot vao tu cac ca 404",
          q("SELECT count(*) FROM message_feedback")[0][0] == 3)
    r = fb("u" * 101, "R1")
    check("user_id 101 ky tu -> 422 (%s)" % r.status_code, r.status_code == 422)

    # ---- 3. do qua thoi gian
    def med(uid, rid, k=25):
        ts = []
        for _ in range(k):
            t0 = time.perf_counter()
            fb(uid, rid)
            ts.append(time.perf_counter() - t0)
        return statistics.median(ts)

    med("a@x", "KHONGCO", 5)
    t_none, t_other = med("a@x", "KHONGCO"), med("a@x", "R9")
    check("thoi gian 404 khong co vs cua nguoi khac lech < 15 ms (%.1f / %.1f ms)"
          % (t_none * 1e3, t_other * 1e3), abs(t_none - t_other) < 0.015)

    # ---- 4. body / content-type / vote
    big = b'{"user_id": "a@x", "request_id": "R1", "vote": "up", "rac": "' + b"x" * (8 * 1024 * 1024) + b'"}'
    t0 = time.perf_counter()
    r = c.post("/feedback", content=big, headers=dict(H(), **{"Content-Type": "application/json"}))
    check("body 8 MB khong 500 (%s, %.2fs)" % (r.status_code, time.perf_counter() - t0), r.status_code < 500)
    r = c.post("/feedback", json={"user_id": "a@x", "request_id": "R1", "vote": "up", "ly_do": "x" * 5_000_000},
               headers=H())
    check("ly_do 5 trieu ky tu -> 422 (%s)" % r.status_code, r.status_code == 422)
    deep = b'{"user_id": "a@x", "request_id": "R1", "vote": "up", "x": ' + b"{\"a\":" * 50000 + b"1" + \
        b"}" * 50000 + b"}"
    r = c.post("/feedback", content=deep, headers=dict(H(), **{"Content-Type": "application/json"}))
    check("JSON long sau trong object -> 422 (%s)" % r.status_code, r.status_code == 422)
    r = c.post("/feedback", content=b'{"user_id":"a@x","request_id":"R1","vote":"up"}',
               headers=dict(H(), **{"Content-Type": "text/plain"}))
    check("Content-Type text/plain + JSON dung -> khong 500 (%s)" % r.status_code, r.status_code in (200, 415, 422))
    r = c.post("/feedback", data={"user_id": "a@x", "request_id": "R1", "vote": "up"}, headers=H())
    check("form-urlencoded -> 422 (%s)" % r.status_code, r.status_code == 422)
    r = c.post("/feedback", files={"f": ("a.txt", b"up")}, headers=H())
    check("multipart -> 422 (%s)" % r.status_code, r.status_code == 422)
    for v in (" up", "up ", "UP", "Up", "up\n", "dow", "", True, 1, None, {"v": "up"}):
        r = fb("a@x", "R1", v)
        check("vote %r -> 422 (%s)" % (v, r.status_code), r.status_code == 422)
    r = fb("a@x", "R1", "down", ly_do="　  \n")
    check("ly_do toan khoang trang Unicode -> 200, NULL",
          r.status_code == 200 and q("SELECT ly_do FROM message_feedback WHERE request_id='R1' AND user_id='a@x'")
          == [(None,)])
    r = c.post("/feedback", content=b'{"user_id":"b@x","user_id":"a@x","request_id":"R1","vote":"up"}',
               headers=dict(H(), **{"Content-Type": "application/json"}))
    check("khoa trung: lay gia tri cuoi, khong 500 (%s)" % r.status_code, r.status_code == 200)

    # ---- 5. admin tham so
    base = "/admin/api/feedback"
    for ten, params in (
        ("limit am", {"limit": -5}), ("limit 0", {"limit": 0}), ("limit 10^9", {"limit": 10 ** 9}),
        ("limit 10^30", {"limit": 10 ** 30}), ("offset am", {"offset": -7}),
        ("offset 10^30", {"offset": 10 ** 30}), ("offset 2^63", {"offset": 2 ** 63}),
        ("date_from 0001-01-01", {"date_from": "0001-01-01"}), ("date_to 9999-12-31", {"date_to": "9999-12-31"}),
        ("ca hai bien", {"date_from": "0001-01-01", "date_to": "9999-12-31"}),
        ("ngay dao nguoc", {"date_from": "2026-12-31", "date_to": "2026-01-01"}),
        ("SQLi vote", {"vote": "up' OR '1'='1"}), ("SQLi date", {"date_from": "2026-01-01' OR 1=1--"}),
        ("date rong", {"date_from": "", "date_to": ""}), ("date 30/02", {"date_from": "2026-02-30"}),
        ("limit chu", {"limit": "abc"}),
    ):
        r = c.get(base, params=params, headers=AH())
        check("admin %s -> khong 500 (%s %s)" % (ten, r.status_code, r.text[:120]), r.status_code < 500)
        if r.status_code == 200:
            j = r.json()
            check("admin %s: limit trong [1,1000], offset >= 0 (%s, %s)" % (ten, j.get("limit"), j.get("offset")),
                  1 <= j["limit"] <= 1000 and j["offset"] >= 0)
            check("admin %s: khong lo user_id" % ten, "a@x" not in r.text and "b@x" not in r.text
                  and "Upper@X" not in r.text)
    r = c.get(base, params={"vote": "up' OR '1'='1"}, headers=AH())
    check("SQLi vote -> 422", r.status_code == 422)
    r = c.get(base, params={"date_from": "2026-01-01' OR 1=1--"}, headers=AH())
    check("SQLi date -> 400", r.status_code == 400)
    r = c.get(base, params={"date_from": "2026-12-31", "date_to": "2026-01-01"}, headers=AH())
    check("ngay dao nguoc -> doi cho, thay phieu hom nay (%s)" % r.text[:120],
          r.status_code == 200 and r.json()["total"] >= 1)

    # ---- 6. request_id trung giua 2 user: cau hoi phai cua dung nguoi bo phieu
    check("A bo phieu RDUP", fb("a@x", "RDUP", "up").status_code == 200)
    check("B bo phieu RDUP", fb("b@x", "RDUP", "down").status_code == 200)
    r = c.get(base, params={"date_from": "2026-01-01", "date_to": "2026-12-31"}, headers=AH())
    dup = {it["vote"]: it["question"] for it in r.json()["items"] if it["request_id"] == "RDUP"}
    check("admin RDUP: phieu cua A (up) kem cau cua A, cua B (down) kem cau cua B (%s)" % dup,
          dup.get("up") == "cau cua A" and dup.get("down") == "cau cua B")
    conn.close()


def main():
    os.environ.update(ENV)
    for k in POP:
        os.environ.pop(k, None)
    part_s()
    cname = None
    try:
        if not docker_ok():
            print("BO QUA phan P — khong co docker (hoac khong co image %s)" % IMAGE)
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
            part_p(c, dsn, cname)
            c.portal.call(database._get_async_engine().dispose)
    finally:
        if cname:
            sh(["docker", "rm", "-f", "-v", cname])
        restore_env()


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
