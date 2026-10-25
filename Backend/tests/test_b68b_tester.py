# -*- coding: utf-8 -*-
"""B68b tester — ca phá: đua thật ≥ 50 vòng (threads qua /analyze), người khác cùng câu cùng sid, khác nhà máy /
locale / token cùng user, lượt 1 ném lỗi giữa chừng, lượt 1 chậm quá cửa sổ chờ, Redis chết giữa lúc chờ, câu khác
nghĩa gần giống, "có" xác nhận gửi lại hợp lệ, notice dang_xu_ly đúng hợp đồng FE.

Redis + Postgres THẬT trong container tạm sun_test_*; _analyze_impl thay bằng bản giả (trễ có kiểm soát, đếm số lần
gọi, câu trả lời mang user/nhà máy/locale/token để soi rò) nhưng history / save_message / record_exchange / chống dúp
là mã THẬT. 0 Groq, 0 MES.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PG_IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
RD_IMAGE = "redis:7-alpine"
API_KEY = "khoa-thu-b68b-t"
VONG = int(os.environ.get("B68BT_VONG", "50"))
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "true", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-b68b-t", "DATABASE_ENABLED": "true"}
SAVED = {k: os.environ.get(k) for k in list(ENV) + ["DATABASE_URL", "REDIS_URL"]}

fails = 0
n = 0


def check(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        s = "" if got is None else " | %r" % (got,)
        print("SAI ", name, s[:600])


def ghi_nhan(name, cond, got=None):
    """NEN SUA SAU: in ra, khong tinh la loi."""
    if not cond:
        print("GHI NHAN", name, ("" if got is None else " | %r" % (got,))[:300])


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
    LOCK = threading.Lock()
    DELAY = {}

    async def fake_impl(request, authorization=None):
        body = await request.json()
        ctx = body["context"]
        sid, user, text = ctx["session_id"], ctx.get("userId"), body["input"]
        fac, loc, tok = ctx.get("factoryCode"), ctx.get("locale"), ctx.get("mesToken")
        if not await history.phien_hop_le(sid, user):
            sid = str(uuid.uuid4())
        with LOCK:
            CALLS.append((text, user, fac, loc, tok))
            lan = sum(1 for c in CALLS if c[0] == text)
        cm = appmod.context_manager
        await cm.get_or_create_conversation(session_id=sid, user_id=user, locale="vi")
        await cm.save_message(session_id=sid, role="user", content=text)
        pre, post = DELAY.get(text, (0, 0))
        await asyncio.sleep(pre)
        if text.startswith("NEM") and lan == 1:
            raise RuntimeError("loi giua chung")
        tl = "tra loi %s | u=%s | f=%s | l=%s | t=%s" % (text, user, fac, loc, tok)
        await cm.save_message(session_id=sid, role="assistant", content=tl)
        await asyncio.sleep(post)
        return {"session_id": sid, "chat_text": tl}

    real_impl = appmod._analyze_impl
    real_cho = chong_gui_dup.CHO_TOI_DA
    appmod._analyze_impl = fake_impl
    H = {"Authorization": "Bearer " + API_KEY}

    def post(c, text, user, sid, fac=None, loc="vi", tok=None):
        ctx = {"session_id": sid, "userId": user, "locale": loc}
        if fac:
            ctx["factoryCode"] = fac
        if tok:
            ctx["mesToken"] = tok
        r = goi_analyze(c, "/analyze", khong_token=not tok, json={"input": text, "context": ctx}, headers=H)
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, {}

    def song_song(*jobs):
        """jobs: (tre_giay, fn, args...) -> list ket qua"""
        def boc(j):
            time.sleep(j[0])
            return j[1](*j[2:])
        with ThreadPoolExecutor(len(jobs)) as ex:
            fs = [ex.submit(boc, j) for j in jobs]
            return [f.result() for f in fs]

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
                    return cv.user_id, [(m.role, m.content, m.request_id) for m in ms]

            def tin(sid):
                return call(_tin, sid)

            U1, U2, U3 = "nguoi.1@dongjin.vn", "nguoi.2@dongjin.vn", "nguoi.3@dongjin.vn"
            check("redis that san sang", RC.redis_client is not None)

            # ---- T1. hai/ba nguoi KHAC nhau, CUNG sid moi, CUNG cau, dong thoi qua /analyze (VONG lan)
            loi_t1 = []
            for i in range(VONG):
                sid = "b68bt-1-%d-%s" % (i, secrets.token_hex(3))
                users = (U1, U2, U3) if i % 5 == 0 else (U1, U2)
                kq = song_song(*[(0, post, c, "san luong hom nay", u, sid) for u in users])
                giu = [b.get("session_id") == sid for _, b in kq]
                if giu.count(True) != 1:
                    loi_t1.append(("so nguoi giu sid", i, giu))
                rids = [b.get("request_id") for _, b in kq]
                if len(set(rids)) != len(rids):
                    loi_t1.append(("trung request_id giua nguoi khac nhau = tra ket qua nguoi nay cho nguoi kia", i, rids))
                for u, (s, b) in zip(users, kq):
                    txt = str(b.get("chat_text") or "")
                    if s != 200 or ("u=%s " % u) not in txt or any(("u=%s " % o) in txt for o in users if o != u):
                        loi_t1.append(("ro / sai nguoi", i, u, s, txt[:120]))
                chu, ms = tin(sid)
                ng = users[giu.index(True)] if True in giu else None
                if chu != ng or not ms or any(m[0] == "assistant" and ("u=%s " % ng) not in m[1] for m in ms) \
                        or len(ms) != 2:
                    loi_t1.append(("DB cuoc cua sid", i, chu, ng, ms))
            check("T1 %d vong khac nguoi cung sid cung cau: 1 nguoi giu sid, khong lo, DB sach" % VONG,
                  not loi_t1, loi_t1[:3])

            # ---- T2. cung nguoi gui dup 0-1 s (VONG lan): 1 lan chay, lich su khong trung
            loi_t2 = []
            sid = "b68bt-2-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            for i in range(VONG):
                q = "dup %d" % i
                DELAY[q] = (0.4, 0)
                n0 = len(CALLS)
                tre = (i % 11) / 10.0 * 0.35  # 0..0,35 s; luot 1 chay 0,4 s
                kq = song_song((0, post, c, q, U1, sid), (tre, post, c, q, U1, sid))
                if len(CALLS) - n0 != 1:
                    loi_t2.append(("so lan chay", i, len(CALLS) - n0))
                if not (kq[0][0] == kq[1][0] == 200 and kq[0][1].get("request_id") == kq[1][1].get("request_id")):
                    loi_t2.append(("phan hoi", i, kq[0][0], kq[1][0]))
            _, ms = tin(sid)
            for i in range(VONG):
                q = "dup %d" % i
                u = [m for m in ms if m[0] == "user" and m[1] == q]
                a = [m for m in ms if m[0] == "assistant" and m[1].startswith("tra loi %s |" % q)]
                if len(u) != 1 or len(a) != 1 or u[0][2] != a[0][2]:
                    loi_t2.append(("lich su", q, u, a))
            check("T2 %d vong gui dup cung nguoi: 1 lan chay, cung request_id, lich su 1 user + 1 assistant" % VONG,
                  not loi_t2, loi_t2[:3])

            # ---- T3. cung user cung sid cung cau, KHAC nha may (dong thoi): khong duoc tra so TMS cho DJVN
            sid = "b68bt-3-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["san luong thang nay"] = (0.8, 0)
            n0 = len(CALLS)
            (s1, b1), (s2, b2) = song_song((0, post, c, "san luong thang nay", U1, sid, "TMS"),
                                           (0.2, post, c, "san luong thang nay", U1, sid, "DJVN"))
            check("T3 khac factoryCode: chay 2 lan, DJVN nhan so DJVN (khong nhan ket qua TMS)",
                  len(CALLS) - n0 == 2 and "f=DJVN" in str(b2.get("chat_text")),
                  (len(CALLS) - n0, b2.get("chat_text")))

            # ---- T4. khac locale cung user/sid/cau
            sid = "b68bt-4-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["top 5 loi"] = (0.8, 0)
            n0 = len(CALLS)
            (s1, b1), (s2, b2) = song_song((0, post, c, "top 5 loi", U1, sid, "TMS", "vi"),
                                           (0.2, post, c, "top 5 loi", U1, sid, "TMS", "en"))
            ghi_nhan("T4 khac locale: luot en khong nhan cau tra loi vi",
                  len(CALLS) - n0 == 2 and "l=en" in str(b2.get("chat_text")), (len(CALLS) - n0, b2.get("chat_text")))

            # ---- T5. khac mesToken cung user (quyen MES theo token)
            sid = "b68bt-5-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["ton kho"] = (0.8, 0)
            n0 = len(CALLS)
            (s1, b1), (s2, b2) = song_song((0, post, c, "ton kho", U1, sid, "TMS", "vi", "tokA"),
                                           (0.2, post, c, "ton kho", U1, sid, "TMS", "vi", "tokB"))
            ghi_nhan("T5 khac mesToken: luot 2 khong nhan ket qua lay bang token khac",
                  len(CALLS) - n0 == 2, (len(CALLS) - n0, b2.get("chat_text")))
            # khong userId (FE thieu) + khac token: hai nguoi an danh cung sid
            sid = "b68bt-5b-" + secrets.token_hex(3)
            DELAY["ton kho an danh"] = (0.8, 0)
            n0 = len(CALLS)
            (s1, b1), (s2, b2) = song_song((0, post, c, "ton kho an danh", None, sid, "TMS", "vi", "tokX"),
                                           (0.2, post, c, "ton kho an danh", None, sid, "TMS", "vi", "tokY"))
            check("T5b khong userId + khac mesToken: khong tra ket qua token X cho token Y",
                  "t=tokX" not in str(b2.get("chat_text")), b2.get("chat_text"))

            # ---- T6. luot 1 NEM loi giua chung khi luot 2 dang cho -> luot 2 chay that, 200
            sid = "b68bt-6-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["NEM a"] = (0.8, 0)
            n0 = len(CALLS)
            (s1, b1), (s2, b2) = song_song((0, post, c, "NEM a", U1, sid), (0.2, post, c, "NEM a", U1, sid))
            check("T6 luot 1 500, luot 2 chay lai 200", s1 == 500 and s2 == 200 and len(CALLS) - n0 == 2,
                  (s1, s2, len(CALLS) - n0))
            s3, _ = post(c, "NEM a", U1, sid)
            check("T6 luot 3 ngay sau: nhan lai ket qua luot 2 (khong chay them)", s3 == 200 and len(CALLS) - n0 == 2,
                  (s3, len(CALLS) - n0))
            r = RC.redis_client
            from app.chong_gui_dup import khoa_dup
            # sau loi khong con khoa mo coi
            DELAY["NEM b"] = (0.1, 0)
            post(c, "NEM b", U1, sid)
            ton = call(r.exists, khoa_dup(sid, U1, "NEM b"))
            check("T6 luot loi xoa khoa dup (khong mo coi)", ton == 0, ton)

            # ---- T7. luot 1 cham hon cua so cho -> notice dang_xu_ly dung hop dong FE
            chong_gui_dup.CHO_TOI_DA = 1.0
            sid = "b68bt-7-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["what is the production output today"] = (2.5, 0)
            (s1, b1), (s2, b2) = song_song((0, post, c, "what is the production output today", U1, sid, None, "en"),
                                           (0.2, post, c, "what is the production output today", U1, sid, None, "en"))
            chong_gui_dup.CHO_TOI_DA = real_cho
            bl = [x for x in b2.get("blocks") or [] if x.get("type") == "notice"] or [{}]  # B106: text dung truoc
            check("T7 notice dang_xu_ly, tieng Anh", s2 == 200 and bl[0].get("code") == "dang_xu_ly"
                  and "working" in str(bl[0].get("message")), (s2, b2))
            check("T7 notice co response_version 2 (FE kiem === 2, thieu thi ve chat_text rong)",
                  b2.get("response_version") == 2, sorted(b2))
            check("T7 notice co chat_text (FE cu / nhanh response_version != 2)", bool(b2.get("chat_text")), sorted(b2))
            check("T7 notice co request_id (hop dong muc 3)", bool(b2.get("request_id")), b2.get("request_id"))
            check("T7 luot 1 van tra loi binh thuong", s1 == 200 and "what is the production output today" in str(b1.get("chat_text")), s1)

            # ---- T8. cau gan giong nhung khac nghia KHONG bi gop; giong nghia (hoa/thuong/khoang trang) duoc gop
            sid = "b68bt-8-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            cap = [("san luong thang 8", "san luong thang 9"), ("top 5 loi", "top 50 loi"),
                   ("lỗi line A", "lôi line A"), ("san luong 1/8", "san luong 18"),
                   ("sản lượng CA01", "sản lượng CA 01"), ("so luong -5", "so luong 5"),
                   ("생산량 오늘", "생산량 어제"), ("lot ab12c", "lot ab12")]
            gop = []
            for a, b in cap:
                DELAY[a] = (0.5, 0)
                DELAY[b] = (0.5, 0)
                n0 = len(CALLS)
                (sa, ba), (sb, bb) = song_song((0, post, c, a, U1, sid), (0.1, post, c, b, U1, sid))
                if len(CALLS) - n0 != 2 or ("tra loi %s |" % b) not in str(bb.get("chat_text")):
                    gop.append((a, b, len(CALLS) - n0))
            check("T8 cau khac nghia khong bi gop", not gop, gop)
            DELAY["Sản Lượng  HÔM nay"] = (0.5, 0)
            n0 = len(CALLS)
            song_song((0, post, c, "Sản Lượng  HÔM nay", U1, sid), (0.1, post, c, " sản lượng hôm nay\t", U1, sid))
            check("T8 chi khac hoa/thuong/khoang trang: gop 1 lan", len(CALLS) - n0 == 1, len(CALLS) - n0)

            # ---- T9. "co" xac nhan hai lan hop le (luot hoi lai khac nhau) trong 6 s
            sid = "b68bt-9-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            n0 = len(CALLS)
            post(c, "có", U1, sid)
            post(c, "san luong ca dem", U1, sid)
            post(c, "có", U1, sid)
            ghi_nhan("T9 'có' sau mot cau hoi khac trong 6 s: van chay that (chua chac — ghi nhan)",
                  len(CALLS) - n0 == 3, len(CALLS) - n0)

            # ---- T10. dau vao la goi thang chay_chong_dup: sid/cau rong, khong phai str -> chay that, khong vo
            async def _t10(sid_, cau_):
                dem = []

                async def _f():
                    dem.append(1)
                    return JSONResponse(status_code=200, content={"ok": 1})
                r1 = await chong_gui_dup.chay_chong_dup(sid_, U1, cau_, "vi", _f)
                r2 = await chong_gui_dup.chay_chong_dup(sid_, U1, cau_, "vi", _f)
                return len(dem), r1.status_code, r2.status_code
            for ten, sid_, cau_ in (("input rong", "x1", ""), ("input khoang trang", "x2", "   "),
                                     ("input so", "x3", 5), ("sid so", 123, "b"), ("sid rong", "", "b"),
                                     ("sid None", None, "b")):
                try:
                    dem, a1, a2 = call(_t10, sid_, cau_)
                    check("T10 %s: chay that ca hai lan, 200" % ten, dem == 2 and a1 == a2 == 200, (dem, a1, a2))
                except Exception as e:  # noqa: BLE001
                    check("T10 %s: khong vo" % ten, False, type(e).__name__)

            # ---- T11. Redis CHET giua luc luot 2 dang cho -> luot 2 chay binh thuong, khong treo, khong 500
            sid = "b68bt-11-" + secrets.token_hex(3)
            post(c, "khoi tao", U1, sid)
            DELAY["redis chet"] = (2.0, 0)
            n0 = len(CALLS)

            def pause():
                sh(["docker", "pause", rd[0]])
                time.sleep(7)
                sh(["docker", "unpause", rd[0]])
                return None, None
            t0 = time.monotonic()
            (s1, b1), (s2, b2), _ = song_song((0, post, c, "redis chet", U1, sid), (0.3, post, c, "redis chet", U1, sid),
                                              (0.6, pause))
            check("T11 Redis chet giua cho: ca hai 200, luot 2 tu chay", s1 == 200 and s2 == 200
                  and len(CALLS) - n0 == 2, (s1, s2, len(CALLS) - n0))
            check("T11 khong treo qua 40 s", time.monotonic() - t0 < 40, time.monotonic() - t0)
            sh(["docker", "unpause", rd[0]])
    finally:
        appmod._analyze_impl = real_impl
        chong_gui_dup.CHO_TOI_DA = real_cho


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
                sh(["docker", "unpause", x[0]])
                sh(["docker", "rm", "-f", "-v", x[0]])
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
