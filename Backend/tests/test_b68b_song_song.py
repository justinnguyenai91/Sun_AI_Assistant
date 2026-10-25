# -*- coding: utf-8 -*-
"""B68b: hai request song song cung sid — giành chủ phiên nguyên tử (Redis NX), chống gửi dúp, lịch sử theo request_id.

Redis + Postgres THAT trong container tạm sun_test_*; _analyze_impl được thay bằng bản giả (trễ có kiểm soát, đếm số lần
gọi) nhưng vẫn dùng history.phien_hop_le / context_manager.save_message / record_exchange THẬT. 0 Groq, 0 MES.
Đột biến (chạy tay): B68B_MUT=M1 (giành chủ luôn True) | M2 (bỏ chống dúp) | M3 (chọn tin theo giờ) -> phải ĐỎ.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PG_IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
RD_IMAGE = "redis:7-alpine"
API_KEY = "khoa-thu-b68b"
MUT = os.environ.get("B68B_MUT", "")
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "true", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-b68b", "DATABASE_ENABLED": "true"}
SAVED = {k: os.environ.get(k) for k in list(ENV) + ["DATABASE_URL", "REDIS_URL"]}

fails = 0
n = 0


def check(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "| %r" % (got,))


def sh(args, **kw):
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return all(sh(["docker", "image", "ls", "-q", im], timeout=20).stdout.strip() for im in (PG_IMAGE, RD_IMAGE))
    except Exception:  # noqa: BLE001
        return False


def cho(lenh, tries=90):
    ok = 0
    for _ in range(tries):
        if sh(lenh).returncode == 0:
            ok += 1
            if ok >= 3:
                return True
        else:
            ok = 0
        time.sleep(1)
    return False


def ip_cua(cname):
    r = sh(["docker", "exec", cname, "hostname", "-i"]).stdout.split()
    return r[0] if r else ""


def chay(pg, rd):
    os.environ.update(ENV)
    os.environ["DATABASE_URL"] = "postgresql://sun_dw:%s@%s:5432/sun_dw" % (pg[1], pg[2])
    os.environ["REDIS_URL"] = "redis://%s:6379/0" % rd[2]
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient

    from app import app as appmod
    from app import chong_gui_dup, history
    from app.cache.redis_cache import cache as RC
    from app.models import database
    from app.models.conversation import Conversation, Message
    from sqlalchemy import select

    CALLS = []
    DELAY = {}  # input -> (truoc khi luu tra loi, sau khi luu tra loi)

    async def fake_impl(request, authorization=None):
        body = await request.json()
        ctx = body["context"]
        sid, user, text = ctx["session_id"], ctx.get("userId"), body["input"]
        if not await history.phien_hop_le(sid, user):
            sid = str(uuid.uuid4())
        CALLS.append((text, user))
        lan = sum(1 for c in CALLS if c == (text, user))
        cm = appmod.context_manager
        await cm.get_or_create_conversation(session_id=sid, user_id=user, locale="vi")
        await cm.save_message(session_id=sid, role="user", content=text)
        pre, post = DELAY.get(text, (0, 0))
        await asyncio.sleep(pre)
        if text.startswith("LOI") and lan == 1:
            return JSONResponse(status_code=500, content={"error": "gia"})
        await cm.save_message(session_id=sid, role="assistant", content="tra loi " + text)
        await asyncio.sleep(post)
        return {"session_id": sid, "chat_text": "tra loi " + text}

    real_impl = appmod._analyze_impl
    real_loc = history._loc_luot
    real_gianh = RC.gianh_chu_phien
    appmod._analyze_impl = fake_impl
    if MUT == "M1":
        async def luon_thang(*a, **k):
            return True
        RC.gianh_chu_phien = luon_thang
    if MUT == "M2":
        async def bo_dup(sid, user, cau, loc, chay, **k):
            return await chay()
        chong_gui_dup.chay_chong_dup = bo_dup
    if MUT == "M3":
        def theo_gio(request_id, started_at):
            return Message.created_at >= started_at
        history._loc_luot = theo_gio
    H = {"Authorization": "Bearer " + API_KEY}

    def post(c, text, user, sid):
        r = goi_analyze(c, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "session_id": sid, "userId": user, "locale": "vi"}},
                   headers=H)
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, {}

    try:
        with TestClient(appmod.app, raise_server_exceptions=False) as c:
            call = c.portal.call

            async def _tin(sid):
                async with database.get_db_session() as db:
                    cv = (await db.execute(select(Conversation).where(Conversation.session_id == sid))).scalars().first()
                    if cv is None:
                        return None, []
                    ms = (await db.execute(select(Message).where(Message.conversation_id == cv.id)
                                           .order_by(Message.id.asc()))).scalars().all()
                    return cv.user_id, [(m.role, m.content, m.request_id,
                                         (m.response_json or {}).get("request_id")) for m in ms]

            def tin(sid):
                return call(_tin, sid)

            U1, U2 = "nguoi.1@dongjin.vn", "nguoi.2@dongjin.vn"
            check("redis that san sang", RC.redis_client is not None)

            # ---- 1. hai nguoi khac nhau, cung sid moi, dong thoi
            async def hai(sid, a, b):
                return await asyncio.gather(history.phien_hop_le(sid, a), history.phien_hop_le(sid, b))

            for i in range(20):
                sid = "b68b-1-%d-%s" % (i, secrets.token_hex(3))
                ra, rb = call(hai, sid, U1, U2)
                check("1 vong %d: dung 1 nguoi giu sid" % i, [ra, rb].count(True) == 1, (ra, rb))
            sid = "b68b-1t-" + secrets.token_hex(3)
            with ThreadPoolExecutor(2) as ex:
                f1 = ex.submit(post, c, "cau cua nguoi 1", U1, sid)
                f2 = ex.submit(post, c, "cau cua nguoi 2", U2, sid)
                (s1, b1), (s2, b2) = f1.result(), f2.result()
            giu = [b.get("session_id") == sid for b in (b1, b2)]
            check("1 qua /analyze: dung 1 nguoi giu sid, nguoi kia sid khac", giu.count(True) == 1, (giu, b1.get("session_id"), b2.get("session_id")))
            chu, ms = tin(sid)
            nguoi_thang = U1 if giu[0] else U2
            check("1 DB: chu cuoc = nguoi giu sid", chu == nguoi_thang, chu)
            check("1 DB: chi co tin cua nguoi giu sid",
                  ms and all(("nguoi 1" in m[1]) == (nguoi_thang == U1) for m in ms), ms)

            # ---- 2. cung user cung sid moi dong thoi: ca hai hop le
            for i in range(10):
                sid = "b68b-2-%d-%s" % (i, secrets.token_hex(3))
                ra, rb = call(hai, sid, U1, U1)
                check("2 vong %d: cung user ca hai hop le" % i, ra is True and rb is True, (ra, rb))

            # ---- 3. gui dup cung input: cach 0 s va 1 s, MES gia tre 1,5 s
            sid = "b68b-3-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["hoi dup"] = (1.5, 0)
            del CALLS[:]
            with ThreadPoolExecutor(2) as ex:
                f1 = ex.submit(post, c, "hoi dup", U1, sid)

                def tre():
                    time.sleep(1.0)
                    return post(c, "  Hoi   DUP ", U1, sid)
                f2 = ex.submit(tre)
                (s1, b1), (s2, b2) = f1.result(), f2.result()
            check("3 chi chay 1 lan (MES/LLM gia)", len(CALLS) == 1, CALLS)
            check("3 hai phan hoi 200 cung request_id", s1 == s2 == 200 and b1.get("request_id")
                  and b1.get("request_id") == b2.get("request_id"), (s1, s2, b1.get("request_id"), b2.get("request_id")))
            check("3 hai phan hoi cung blocks", b1.get("blocks") == b2.get("blocks") and bool(b1.get("blocks")))
            _, ms = tin(sid)
            hd = [m for m in ms if m[1] == "hoi dup" or m[1] == "tra loi hoi dup"]
            check("3 DB: dung 1 tin user + 1 tin assistant cho cau dup",
                  [m[0] for m in hd] == ["user", "assistant"], hd)
            s3, b3 = post(c, "hoi dup", U1, sid)  # sau khi xong, con trong cua so 6 s
            check("3 gui lai ngay sau khi xong: nhan lai cung phan hoi, khong chay", len(CALLS) == 1
                  and b3.get("request_id") == b1.get("request_id"), (len(CALLS), b3.get("request_id")))

            # ---- 4. khong dedupe khi loi / het cua so / khac input / khac user
            sid = "b68b-4-" + secrets.token_hex(3)
            del CALLS[:]
            s, _b = post(c, "LOI mot", U1, sid)
            check("4 luot 1 loi 500", s == 500, s)
            s, _b = post(c, "LOI mot", U1, sid)
            check("4 luot 2 chay lai (khong bi dedupe cua luot loi)", s == 200 and len(CALLS) == 2, (s, len(CALLS)))
            post(c, "ok mot", U1, sid)
            n0 = len(CALLS)
            time.sleep(6.6)
            post(c, "ok mot", U1, sid)
            check("4 sau 6,6 s gui lai: chay lai", len(CALLS) == n0 + 1, (n0, len(CALLS)))
            n0 = len(CALLS)
            post(c, "ok hai", U1, sid)
            post(c, "ok mot khac nguoi", U2, sid)
            post(c, "ok mot", U2, sid)
            check("4 khac input / khac user: khong dedupe", len(CALLS) == n0 + 3, (n0, len(CALLS)))

            # ---- 5. hai luot KHAC input song song cung sid/user: khong ghi de nhau
            sid = "b68b-5-" + secrets.token_hex(3)
            post(c, "gieo", U1, sid)
            DELAY["CAU A"] = (0.3, 1.2)
            DELAY["CAU B"] = (0.65, 0)
            with ThreadPoolExecutor(2) as ex:
                fa = ex.submit(post, c, "CAU A", U1, sid)

                def lenb():
                    time.sleep(0.15)
                    return post(c, "CAU B", U1, sid)
                fb = ex.submit(lenb)
                (sa, ba), (sb, bb) = fa.result(), fb.result()
            _, ms = tin(sid)
            ra_, rb_ = ba.get("request_id"), bb.get("request_id")
            check("5 hai luot co request_id khac nhau", ra_ and rb_ and ra_ != rb_, (ra_, rb_))
            as_ = [m for m in ms if m[0] == "assistant"]
            check("5 co 3 tin assistant (gieo, A, B)", len(as_) == 3, as_)
            for ten, rid in (("A", ra_), ("B", rb_)):
                mine = [m for m in ms if m[2] == rid]
                check("5 luot %s: 1 user + 1 assistant theo request_id" % ten,
                      sorted(m[0] for m in mine) == ["assistant", "user"], mine)
                a = [m for m in mine if m[0] == "assistant"]
                check("5 luot %s: assistant giu cau cua chinh luot %s + response_json cua minh" % (ten, ten),
                      a and a[0][1] == "tra loi CAU " + ten and a[0][3] == rid, a)
            # B65-2c: chan so doi dung tin cua luot minh
            call(history._thay_cau_da_chan, sid, U1, datetime(2000, 1, 1), "DA CHAN", ra_)
            _, ms2 = tin(sid)
            doi = [m[1] for m in ms2 if m[0] == "assistant" and m[1] == "DA CHAN"]
            check("5 _thay_cau_da_chan chi doi tin cua luot A", len(doi) == 1 and
                  [m for m in ms2 if m[2] == rb_ and m[0] == "assistant"][0][1] == "tra loi CAU B", ms2)

            # ---- 6. Redis chet
            async def _giet():
                import redis.asyncio as rd_

                old = RC.redis_client
                RC.redis_client = rd_.from_url("redis://127.0.0.1:1/0", decode_responses=True,
                                               socket_connect_timeout=1, socket_timeout=1)
                return old

            async def _hoi(old):
                RC.redis_client = old

            old = call(_giet)
            try:
                sid = "b68b-6-" + secrets.token_hex(3)
                ok = call(history.phien_hop_le, sid, U1)
                check("6 Redis chet: phien_hop_le False (fail-closed)", ok is False, ok)
                del CALLS[:]
                s, b = post(c, "cau khi redis chet", U1, sid)
                s_, b_ = post(c, "cau khi redis chet", U1, sid)
                check("6 Redis chet: dedupe bo qua, khong van loi, chay du hai lan",
                      s == 200 and s_ == 200 and len(CALLS) == 2, (s, s_, len(CALLS)))
                check("6 Redis chet: nhan sid moi", b.get("session_id") != sid, b.get("session_id"))
            finally:
                call(_hoi, old)
    finally:
        appmod._analyze_impl = real_impl
        history._loc_luot = real_loc
        RC.gianh_chu_phien = real_gianh


def main():
    pg = rd = None
    try:
        if docker_ok():
            tag = secrets.token_hex(4)
            pw = secrets.token_hex(12)
            r = sh(["docker", "run", "-d", "--name", "sun_test_pg_" + tag, "-e", "POSTGRES_USER=sun_dw",
                    "-e", "POSTGRES_PASSWORD=" + pw, "-e", "POSTGRES_DB=sun_dw", PG_IMAGE])
            pg = ("sun_test_pg_" + tag, pw, "")
            if r.returncode != 0:
                check("docker run pg: " + r.stderr.strip(), False)
                return
            r = sh(["docker", "run", "-d", "--name", "sun_test_rd_" + tag, RD_IMAGE])
            rd = ("sun_test_rd_" + tag, "", "")
            if r.returncode != 0:
                check("docker run redis: " + r.stderr.strip(), False)
                return
            if not cho(["docker", "exec", pg[0], "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc", "SELECT 1"]):
                check("postgres tam khong san sang", False)
                return
            if not cho(["docker", "exec", rd[0], "redis-cli", "ping"], tries=30):
                check("redis tam khong san sang", False)
                return
            pg = (pg[0], pw, ip_cua(pg[0]))
            rd = (rd[0], "", ip_cua(rd[0]))
            check("co IP bridge cua 2 container tam", bool(pg[2]) and bool(rd[2]))
            chay(pg, rd)
        else:
            print("BO QUA — khong co docker / image %s, %s" % (PG_IMAGE, RD_IMAGE))
    finally:
        for x in (pg, rd):
            if x:
                sh(["docker", "rm", "-f", "-v", x[0]])
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
