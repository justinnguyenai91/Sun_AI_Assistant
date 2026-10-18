# -*- coding: utf-8 -*-
"""B56a — phieu danh gia cau tra loi: POST /feedback, GET /admin/api/feedback, truong feedback trong lich su.

A. Khong can DB: 401/403 truoc khi kiem body, 422 cho vote la / ly_do 501 ky tu / NUL, admin 503/403/422/400.
B. Docker: container Postgres tam sun_test_<hex> (KHONG publish cong — IP bridge lay bang docker inspect -f IPAddress),
   init_db hai lan, upsert (up roi down, 2 luong song song), cheo user A/B -> 404 cung mot cau, tin role=user -> 404,
   Unicode/emoji, trung request_id giua 2 user, admin khong lo user_id + loc vote/ngay (ngay gio VN),
   xoa cuoc tro chuyen van con phieu. finally `docker rm -f -v` dung ten container da tao.

Chay: python tests/test_feedback.py (tu thu muc Backend).
"""
import io
import logging
import os
import secrets
import sys
import threading
from datetime import datetime, timedelta, timezone

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _fact_base import IMAGE, sh, wait_pg_ready  # noqa: E402

API_KEY = "khoa-thu-b56a"
ADMIN_KEY = "admin-thu-b56a-" + secrets.token_hex(4)
# app.settings doi cac bien nay luc import; DATABASE_URL doc luc import app.models.database -> dat truoc moi import app.*
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "true"}
POP = ("ADMIN_API_KEY", "DATABASE_URL")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}

fails = 0
n = 0


def _utcnow():
    # DB luu UTC khong mui gio (nhu app); utcnow() bi danh dau bo tren 3.12
    return datetime.now(timezone.utc).replace(tzinfo=None)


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
    # Khong dung `docker image inspect` (dump ca cau hinh image): chi can biet image co san
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        r = sh(["docker", "image", "ls", "-q", IMAGE], timeout=20)
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:  # noqa: BLE001
        return False


def _ask(cname):
    # Trang thai container bang docker ps (khong docker inspect): chi lenh -f IPAddress duoc phep
    st = sh(["docker", "ps", "-q", "--filter", "name=^/%s$" % cname, "--filter", "status=running"])
    if st.returncode != 0 or not st.stdout.strip():
        return ("dead", st.stderr.strip())
    if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode != 0:
        return ("err", "pg_isready")
    r = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc", "SELECT 1"])
    return ("ok", "") if r.returncode == 0 and r.stdout.strip() == "1" else ("err", r.stderr.strip())


def H(key=API_KEY):
    return {"Authorization": "Bearer " + key}


def AH(key=None):
    return {"X-Admin-Key": key or ADMIN_KEY}


def fb(c, user_id, request_id, vote="up", ly_do=None, key=API_KEY):
    body = {"user_id": user_id, "request_id": request_id, "vote": vote}
    if ly_do is not None:
        body["ly_do"] = ly_do
    return c.post("/feedback", json=body, headers=H(key))


# ============================================================================ A. khong DB
def part_a(c):
    r = c.post("/feedback", json={"user_id": "a@x", "request_id": "r", "vote": "up"})
    check("khong Bearer -> 401 (%s)" % r.status_code, r.status_code == 401)
    r = fb(c, "a@x", "r", key="sai-khoa")
    check("sai key -> 403 (%s)" % r.status_code, r.status_code == 403)
    r = c.post("/feedback", json={"vote": "la"})
    check("khong key + body hong -> 401, khong lo luat kiem body (%s)" % r.status_code, r.status_code == 401)
    for ten, body in (
        ("vote la", {"user_id": "a@x", "request_id": "r", "vote": "maybe"}),
        ("vote viet hoa", {"user_id": "a@x", "request_id": "r", "vote": "UP"}),
        ("vote thieu", {"user_id": "a@x", "request_id": "r"}),
        ("ly_do 501 ky tu", {"user_id": "a@x", "request_id": "r", "vote": "up", "ly_do": "x" * 501}),
        ("ly_do 501 emoji", {"user_id": "a@x", "request_id": "r", "vote": "up", "ly_do": "😀" * 501}),
        ("ly_do co NUL", {"user_id": "a@x", "request_id": "r", "vote": "up", "ly_do": "sai\x00so"}),
        ("ly_do surrogate le", {"user_id": "a@x", "request_id": "r", "vote": "up", "ly_do": "a\ud800b"}),
        ("request_id co NUL", {"user_id": "a@x", "request_id": "r\x00", "vote": "up"}),
        ("user_id co NUL", {"user_id": "a\x00@x", "request_id": "r", "vote": "up"}),
        ("thieu user_id", {"request_id": "r", "vote": "up"}),
        ("request_id rong", {"user_id": "a@x", "request_id": "", "vote": "up"}),
        ("ly_do khong phai chuoi", {"user_id": "a@x", "request_id": "r", "vote": "up", "ly_do": 5}),
        ("vote surrogate le", {"user_id": "a@x", "request_id": "r", "vote": "\ud800"}),
        ("user_id surrogate le", {"user_id": "\udfff", "request_id": "r", "vote": "up"}),
        ("request_id 41 ky tu", {"user_id": "a@x", "request_id": "r" * 41, "vote": "up"}),
        ("vote la list", {"user_id": "a@x", "request_id": "r", "vote": ["up"]}),
        ("body la list", ["up"]),
        ("body la chuoi", "up"),
    ):
        r = c.post("/feedback", json=body, headers=H())
        check("%s -> 422 (%s)" % (ten, r.status_code), r.status_code == 422)
    for ten, raw in (("JSON hong", b"{khong phai json"), ("byte khong UTF-8", b'{"vote": "\xff"}'),
                     ("long qua sau", b"[" * 100000 + b"]" * 100000), ("body rong", b"")):
        r = c.post("/feedback", content=raw, headers=dict(H(), **{"Content-Type": "application/json"}))
        check("%s -> 422 (%s)" % (ten, r.status_code), r.status_code == 422)
    r = c.post("/feedback", content=b"{khong phai json")
    check("khong key + JSON hong -> 401 (%s)" % r.status_code, r.status_code == 401)

    os.environ.pop("ADMIN_API_KEY", None)
    r = c.get("/admin/api/feedback", headers=AH())
    check("admin chua cau hinh -> 503 (%s)" % r.status_code, r.status_code == 503)
    os.environ["ADMIN_API_KEY"] = ADMIN_KEY
    r = c.get("/admin/api/feedback")
    check("admin thieu key -> 403 (%s)" % r.status_code, r.status_code == 403)
    r = c.get("/admin/api/feedback", headers=AH("sai"))
    check("admin sai key -> 403 (%s)" % r.status_code, r.status_code == 403)
    r = c.get("/admin/api/feedback", headers=H(API_KEY))
    check("key chat KHONG mo duoc admin -> 403 (%s)" % r.status_code, r.status_code == 403)
    r = c.get("/admin/api/feedback", params={"vote": "meh"}, headers=AH())
    check("admin vote la -> 422 (%s)" % r.status_code, r.status_code == 422)
    r = c.get("/admin/api/feedback", params={"date_from": "2026-13-01"}, headers=AH())
    check("admin ngay hong -> 400 (%s)" % r.status_code, r.status_code == 400)


# ============================================================================ B. Docker
class _LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def part_b(c, dsn):
    import psycopg2
    from app.models import database

    cap = _LogCap()
    logging.getLogger("app.models.database").addHandler(cap)
    c.portal.call(database.init_db)
    c.portal.call(database.init_db)
    check("init_db 2 lan khong canh bao (%s)" % cap.msgs, cap.msgs == [])

    conn = psycopg2.connect(dsn)
    conn.autocommit = True

    def q(sql, args=()):
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if cur.description else None

    check("co bang message_feedback", q("SELECT to_regclass('public.message_feedback') IS NOT NULL")[0][0])
    check("co rang buoc duy nhat (request_id, user_id)",
          q("SELECT count(*) FROM pg_constraint WHERE conname = 'uq_message_feedback_request_user'")[0][0] == 1)
    check("khong FK tu message_feedback",
          q("SELECT count(*) FROM pg_constraint WHERE conrelid = 'message_feedback'::regclass AND contype = 'f'")[0][0]
          == 0)

    now = _utcnow()

    def conv(session, user, fac):
        return q("INSERT INTO conversations (session_id, user_id, factory_code, locale, created_at, updated_at) "
                 "VALUES (%s, %s, %s, 'vi', %s, %s) RETURNING id", (session, user, fac, now, now))[0][0]

    def msg(cid, role, rid):
        q("INSERT INTO messages (conversation_id, role, content, request_id, created_at) VALUES (%s, %s, %s, %s, %s)",
          (cid, role, "noi dung " + role, rid, now))

    ca = conv("sA", "a@x", "TMS")
    msg(ca, "user", "R1")
    msg(ca, "assistant", "R1")
    msg(ca, "user", "R2")
    msg(ca, "assistant", "R2")
    msg(ca, "user", "R3")  # R3: chi co tin nguoi dung (vd loi giua chung)
    msg(ca, "assistant", "RDUP")
    msg(ca, "assistant", None)
    cb = conv("sB", "b@x", "DJVN")
    msg(cb, "assistant", "R9")
    msg(cb, "assistant", "RDUP")
    for rid, ques in (("R1", "cau cu"), ("R1", "san luong thang 8"), ("R2", "ton kho thang 9")):
        q("INSERT INTO request_log (created_at, usage_date, request_id, user_id, question, prompt_tokens, "
          "completion_tokens, total_tokens) VALUES (%s, '2026-10-03', %s, 'a@x', %s, 0, 0, 0)", (now, rid, ques))

    def rows(rid=None):
        sql = "SELECT request_id, user_id, vote, ly_do, factory_code, created_at, updated_at FROM message_feedback"
        if rid:
            return q(sql + " WHERE request_id = %s ORDER BY user_id", (rid,))
        return q(sql + " ORDER BY id")

    r = fb(c, "a@x", "R1", "up")
    check("A up R1 -> 200 (%s %s)" % (r.status_code, r.text[:200]), r.status_code == 200)
    check("tra ve {ok, request_id, vote}", r.json() == {"ok": True, "request_id": "R1", "vote": "up"})
    rr = rows("R1")
    check("1 dong R1, factory chep tu cuoc tro chuyen (%s)" % rr,
          len(rr) == 1 and rr[0][2] == "up" and rr[0][3] is None and rr[0][4] == "TMS")

    r404 = fb(c, "a@x", "KHONGCO", "up")
    check("request_id khong co -> 404 (%s)" % r404.status_code, r404.status_code == 404)
    r = fb(c, "a@x", "R9", "down")
    check("A bo phieu cau cua B -> 404 (%s)" % r.status_code, r.status_code == 404)
    check("404 cheo user giong het 404 khong co (%r / %r)" % (r.text, r404.text), r.text == r404.text)
    r = fb(c, "b@x", "R1", "down")
    check("B bo phieu cau cua A -> 404, cung cau", r.status_code == 404 and r.text == r404.text)
    r = fb(c, "a@x", "R3", "up")
    check("tin role=user -> 404 cung cau (%s)" % r.status_code, r.status_code == 404 and r.text == r404.text)
    r = fb(c, "khach@x", "R1", "up")
    check("user khong co cuoc nao -> 404", r.status_code == 404 and r.text == r404.text)
    check("cac lan 404 khong ghi dong nao", len(rows()) == 1)

    # Unicode / emoji / strip / rong -> NULL
    ld = "  Sai số liệu 😡 — 수량이 틀림 Ủy ban  "
    r = fb(c, "a@x", "R2", "down", ld)
    check("ly_do Unicode -> 200 (%s)" % r.status_code, r.status_code == 200)
    check("ly_do luu dung sau strip (%r)" % rows("R2")[0][3], rows("R2")[0][3] == ld.strip())
    r = fb(c, "a@x", "R2", "down", "   \n\t ")
    check("ly_do toan khoang trang -> NULL", r.status_code == 200 and rows("R2")[0][3] is None)
    r = fb(c, "a@x", "R2", "down", "   " + "ệ" * 500 + "  ")
    check("ly_do dung 500 ky tu sau strip -> 200 (%s)" % r.status_code,
          r.status_code == 200 and rows("R2")[0][3] == "ệ" * 500)
    r = fb(c, "a@x", "R2", "down", "🙂" * 500)
    check("500 emoji -> 200, luu dung", r.status_code == 200 and rows("R2")[0][3] == "🙂" * 500)

    # up roi down -> ghi de, van 1 dong, created_at giu
    c0 = rows("R1")[0][5]
    r = fb(c, "a@x", "R1", "down", "chua dung")
    rr = rows("R1")
    check("up roi down -> 1 dong, vote down, ly_do moi (%s)" % rr,
          r.status_code == 200 and len(rr) == 1 and rr[0][2] == "down" and rr[0][3] == "chua dung")
    check("created_at giu, updated_at tien", rr[0][5] == c0 and rr[0][6] >= c0)
    r = fb(c, "a@x", "R1", "down")
    check("bo phieu lai khong ly_do -> ly_do ve NULL", r.status_code == 200 and rows("R1")[0][3] is None)

    # 2 luong song song -> 1 dong
    for vong in range(3):
        rao = threading.Barrier(2)
        st = []

        def luong(v):
            rao.wait()
            st.append(fb(c, "a@x", "R2", v).status_code)

        ths = [threading.Thread(target=luong, args=(v,)) for v in ("up", "down")]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        rr = rows("R2")
        check("song song vong %d: ca 2 -> 200 (%s), 1 dong (%d)" % (vong, st, len(rr)),
              st == [200, 200] and len(rr) == 1 and rr[0][2] in ("up", "down"))

    # trung request_id giua 2 user
    ra = fb(c, "a@x", "RDUP", "up", "A thich")
    rb = fb(c, "b@x", "RDUP", "down", "B khong")
    rr = rows("RDUP")
    check("RDUP: 2 user -> 2 dong rieng (%s)" % rr,
          ra.status_code == 200 and rb.status_code == 200 and len(rr) == 2
          and [(x[1], x[2], x[4]) for x in rr] == [("a@x", "up", "TMS"), ("b@x", "down", "DJVN")])

    # lich su: truong feedback
    r = c.get("/history/conversations/sA", params={"user_id": "a@x"}, headers=H())
    ms = r.json().get("messages") or []
    fbm = {m["request_id"]: m.get("feedback") for m in ms if m["role"] == "assistant"}
    check("history A: feedback theo request_id (%s)" % fbm,
          r.status_code == 200 and fbm.get("R1") == "down" and fbm.get("R2") in ("up", "down")
          and fbm.get("RDUP") == "up" and fbm.get(None, "x") is None)
    check("history: tin user khong co truong feedback", all("feedback" not in m for m in ms if m["role"] == "user"))
    check("history: moi tin assistant co truong feedback", all("feedback" in m for m in ms if m["role"] == "assistant"))
    r = c.get("/history/conversations/sB", params={"user_id": "b@x"}, headers=H())
    fbm = {m["request_id"]: m.get("feedback") for m in r.json().get("messages") or []}
    check("history B: RDUP la phieu cua B, R9 chua bo -> null (%s)" % fbm,
          fbm.get("RDUP") == "down" and "R9" in fbm and fbm["R9"] is None)

    # admin
    vn = (_utcnow() + timedelta(hours=7)).date()
    rng = {"date_from": (vn - timedelta(days=1)).isoformat(), "date_to": (vn + timedelta(days=1)).isoformat()}
    r = c.get("/admin/api/feedback", params=rng, headers=AH())
    j = r.json()
    items = j.get("items") or []
    check("admin 200, 4 phieu (%s %s)" % (r.status_code, j.get("total")), r.status_code == 200 and j["total"] == 4
          and len(items) == 4)
    check("admin KHONG co user_id", all("user_id" not in it for it in items) and "user_id" not in j)
    check("admin khong lo email nguoi dung", "a@x" not in r.text and "b@x" not in r.text)
    check("admin du truong", all(set(it) == {"request_id", "vote", "ly_do", "created_at", "updated_at",
                                             "factory_code", "question"} for it in items))
    by = {}
    for it in items:
        by.setdefault(it["request_id"], []).append(it)
    check("admin: R1 mot dong, cau hoi la dong request_log moi nhat (%s)" % by.get("R1"),
          len(by.get("R1", [])) == 1 and by["R1"][0]["question"] == "san luong thang 8")
    check("admin: RDUP 2 dong, khong cau hoi -> null", len(by.get("RDUP", [])) == 2
          and all(x["question"] is None for x in by["RDUP"]))
    nup = sum(1 for it in items if it["vote"] == "up")
    check("admin dem up/down (%s/%s)" % (j.get("up"), j.get("down")),
          j.get("up") == nup and j.get("down") == 4 - nup)
    r = c.get("/admin/api/feedback", params=dict(rng, vote="down"), headers=AH())
    jd = r.json()
    check("admin loc vote=down", r.status_code == 200 and jd["total"] == 4 - nup
          and all(it["vote"] == "down" for it in jd["items"]) and jd["up"] == nup)
    r = c.get("/admin/api/feedback", params=dict(rng, limit=1, offset=1), headers=AH())
    check("admin phan trang limit/offset", r.status_code == 200 and len(r.json()["items"]) == 1
          and r.json()["total"] == 4)
    r = c.get("/admin/api/feedback", headers=AH())
    check("admin mac dinh (thang nay, gio VN) thay phieu vua bo", r.status_code == 200 and r.json()["total"] == 4)

    # Loc ngay theo gio VN: 18:00 UTC ngay 10/01 = 01:00 VN ngay 11/01
    q("INSERT INTO message_feedback (request_id, user_id, vote, created_at, updated_at) VALUES "
      "('OLD1', 'c@x', 'up', '2026-01-10 10:00', '2026-01-10 10:00'), "
      "('OLD2', 'c@x', 'down', '2026-01-10 18:00', '2026-01-10 18:00')")
    r = c.get("/admin/api/feedback", params={"date_from": "2026-01-10", "date_to": "2026-01-10"}, headers=AH())
    check("loc ngay 10/01 (VN) chi OLD1 (%s)" % r.text[:200],
          [it["request_id"] for it in r.json()["items"]] == ["OLD1"])
    r = c.get("/admin/api/feedback", params={"date_from": "2026-01-11", "date_to": "2026-01-11"}, headers=AH())
    check("loc ngay 11/01 (VN) chi OLD2", [it["request_id"] for it in r.json()["items"]] == ["OLD2"])
    r = c.get("/admin/api/feedback", params={"date_from": "2026-01-11", "date_to": "2026-01-10"}, headers=AH())
    check("date_from > date_to -> doi cho, ca 2", r.json()["total"] == 2 and r.json()["up"] == 1)
    r = c.get("/admin/api/feedback", params=rng, headers=AH())
    check("khoang hien tai khong lan phieu cu", r.json()["total"] == 4)

    # xoa cuoc tro chuyen -> phieu con
    truoc = len(rows())
    r = c.delete("/history/conversations/sA", params={"user_id": "a@x"}, headers=H())
    check("xoa cuoc A -> 200", r.status_code == 200)
    check("cuoc A da mat", q("SELECT count(*) FROM conversations WHERE session_id = 'sA'")[0][0] == 0)
    check("xoa cuoc tro chuyen van con phieu (%d -> %d)" % (truoc, len(rows())), len(rows()) == truoc)
    r = c.get("/admin/api/feedback", params=rng, headers=AH())
    check("admin van thay phieu cua cuoc da xoa, factory giu (%s)" % r.text[:200],
          r.json()["total"] == 4 and any(it["request_id"] == "R1" and it["factory_code"] == "TMS"
                                         for it in r.json()["items"]))
    r = fb(c, "a@x", "R1", "up")
    check("cuoc da xoa -> bo phieu moi 404", r.status_code == 404 and r.text == r404.text)

    c.portal.call(database.init_db)
    check("init_db lan 3 sau khi co du lieu: khong canh bao, khong mat phieu",
          cap.msgs == [] and len(rows()) == truoc)

    # B59: duong that cua FE — /analyze goi record_exchange(user_id = context.userId). FE cu khong gui userId
    # -> Conversation.user_id NULL -> /feedback luon 404; FE moi gui "chu-sp" -> 200. Dat cuoi: khong lam lech
    # cac so dem admin o tren.
    from functools import partial
    from app.history import record_exchange

    def rec(session, user, rid):
        c.portal.call(partial(record_exchange, session_id=session, user_id=user, factory_code="FAC01", locale="vi",
                              question="san luong hom qua", payload={"chat_text": "tra loi " + rid},
                              started_at=_utcnow(), request_id=rid))

    rec("sFE1", "chu-sp", "RFE1")
    r = fb(c, "chu-sp", "RFE1", "up")
    check("B59 record_exchange(user_id=chu-sp) -> /feedback 200 (%s %s)" % (r.status_code, r.text[:200]),
          r.status_code == 200)
    r = fb(c, "chu-sp", "RFE1", "down", "  sai số 😡\nđòng 2 ")
    check("B59 doi 👍 -> 👎 kem ly do -> 200, 1 dong, ly do strip (%s)" % rows("RFE1"),
          r.status_code == 200 and len(rows("RFE1")) == 1 and rows("RFE1")[0][3] == "sai số 😡\nđòng 2")
    r = fb(c, "chu-sp", "RFE1", "up")
    check("B59 doi lai 👍 khong ly_do -> ly do cu xoa", r.status_code == 200 and rows("RFE1")[0][3] is None)
    r = fb(c, "nguoi-khac", "RFE1", "up")
    check("B59 userId khac -> 404 cung cau", r.status_code == 404 and r.text == r404.text)
    rec("sFE2", None, "RFE2")
    r = fb(c, "chu-sp", "RFE2", "up")
    check("B59 record_exchange(user_id=None) (FE cu) -> /feedback 404 (%s)" % r.status_code,
          r.status_code == 404 and r.text == r404.text)
    # B68: phien cu (user_id NULL) KHONG con bi nguoi co userId chiem (truoc day B59 gan chu luon -> doc duoc lich su
    # cua nguoi truoc). /analyze cap session_id moi cho ca nay; goi thang record_exchange thi khong ghi gi.
    rec("sFE2", "chu-sp", "RFE3")
    r = fb(c, "chu-sp", "RFE3", "up")
    check("B68 phien chua co chu, hoi tiep co userId -> khong ghi, /feedback 404 (%s)" % r.status_code,
          r.status_code == 404 and r.text == r404.text)
    check("B68 phien chua co chu van khong co chu",
          q("SELECT user_id FROM conversations WHERE session_id = 'sFE2'") == [(None,)])
    logging.getLogger("app.models.database").removeHandler(cap)
    conn.close()


def main():
    os.environ.update(ENV)
    for k in POP:
        os.environ.pop(k, None)
    cname = None
    dsn = None
    try:
        if docker_ok():
            cname = "sun_test_" + secrets.token_hex(5)
            pw = secrets.token_hex(12)
            # Khong -p: khong mo cong nao tren may chu; test noi IP bridge cua container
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
        else:
            print("BO QUA phan B — khong co docker (hoac khong co image %s)" % IMAGE)
            # Phan A khong cham DB; cong 1 khong ai nghe neu lo goi toi
            os.environ["DATABASE_URL"] = "postgresql://b56a:x@127.0.0.1:1/khong_co"

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from app import admin_api, history
        from app.models import database

        check("engine tro dung DSN dat cho test", database.DATABASE_URL == os.environ["DATABASE_URL"])
        app = FastAPI()
        app.include_router(history.router)
        app.include_router(admin_api.router)
        # Mot TestClient trong `with`: mot event loop cho ca phien, pool asyncpg khong bi dung cheo loop
        with TestClient(app) as c:
            part_a(c)
            if dsn:
                part_b(c, dsn)
            c.portal.call(database.async_engine.dispose)
    finally:
        if cname:
            sh(["docker", "rm", "-f", "-v", cname])
        restore_env()


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
