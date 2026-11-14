# -*- coding: utf-8 -*-
"""B56b — job ra soat chay tren Postgres THAT (container tam sun_test_<hex>, KHONG publish cong — noi IP bridge lay
bang docker inspect -f IPAddress). init_db tao bang nhu app, chen dong gia (request_log, conversations, messages,
message_feedback), chay ca job ra_soat.run voi LLM gia: SQL noi dung (request_id + user_id, dong request_log moi nhat,
cau tra loi cua dung nguoi), dem tung nhom, che du lieu ca nhan trong file, ket noi READ ONLY tu choi lenh ghi, DB
khong doi sau khi chay. finally `docker rm -f -v` dung ten container da tao; file chi trong mkdtemp.
Khong co docker / image -> BO QUA (van DAT). Chay: python tests/test_ra_soat_db.py (tu thu muc Backend).
"""
import asyncio
import datetime as dt
import io
import json
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _fact_base import IMAGE, sh, wait_pg_ready  # noqa: E402

fails = 0
n = 0
SAVED = {k: os.environ.get(k) for k in ("DATABASE_URL", "DATABASE_ENABLED")}


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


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
    st = sh(["docker", "ps", "-q", "--filter", "name=^/%s$" % cname, "--filter", "status=running"])
    if st.returncode != 0 or not st.stdout.strip():
        return ("dead", st.stderr.strip())
    if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode != 0:
        return ("err", "pg_isready")
    r = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc", "SELECT 1"])
    return ("ok", "") if r.returncode == 0 and r.stdout.strip() == "1" else ("err", r.stderr.strip())


NOW = dt.datetime(2026, 10, 3, 18, 30)
A, B = "an.nguyen@dongjin.vn", "binh.tran@dongjin.vn"


def seed(conn):
    """Dong gia. Tra so dong moi bang de so sau khi chay."""
    cur = conn.cursor()
    conv = {}
    for user, sess in ((A, "sessA"), (B, "sessB"), (A, "sessA2")):
        cur.execute("INSERT INTO conversations (session_id, user_id, factory_code, locale, created_at, updated_at) "
                    "VALUES (%s, %s, 'FAC01', 'vi', %s, %s) RETURNING id", (sess, user, NOW, NOW))
        conv[(user, sess)] = cur.fetchone()[0]

    def rl(t, rid, user, sess, q, kind="data", status=200, lat=1000, name="Nguyễn Văn An"):
        cur.execute("INSERT INTO request_log (created_at, usage_date, request_id, session_id, user_id, user_name, "
                    "factory_code, channel, question, answer_kind, status_code, latency_ms, prompt_tokens, "
                    "completion_tokens, total_tokens) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 'FAC01', 'web', %s, %s, %s, %s, 0, 0, 0)",
                    (t, t.date().isoformat(), rid, sess, user, name, q, kind, status, lat))

    def msg(user, sess, rid, text, role="assistant"):
        cur.execute("INSERT INTO messages (conversation_id, role, content, request_id, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)", (conv[(user, sess)], role, text, rid, NOW))

    h = dt.timedelta(hours=1)
    m = dt.timedelta(minutes=1)
    # r1: A bi che; trung request_id voi B (r1 cua B binh thuong) -> phieu / cau tra loi khong duoc lan
    rl(NOW - 5 * h, "r1", A, "sessA", "sản lượng line 1 hôm qua, gọi 0912345678")
    msg(A, "sessA", "r1", "Sản lượng line 1 hôm qua là 3500 (A)")
    rl(NOW - 5 * h, "r1", B, "sessB", "OEE tuần này", name="Trần Bình")
    msg(B, "sessB", "r1", "OEE tuần này (B)")
    cur.execute("INSERT INTO message_feedback (request_id, user_id, vote, ly_do, factory_code, created_at, updated_at) "
                "VALUES ('r1', %s, 'down', %s, 'FAC01', %s, %s)", (A, "sai, mail %s" % A, NOW, NOW))
    # r2: A hoi lai cung y sau 1 phut (r1 cung bi hoi_lai_cung_y)
    rl(NOW - 5 * h + m, "r2", A, "sessA", "Sản lượng line 1 hôm qua?")
    # r3: hai dong request_log cung request_id: dong moi nhat (500) thang
    rl(NOW - 4 * h, "r3", B, "sessB", "tồn kho", status=200)
    rl(NOW - 4 * h, "r3", B, "sessB", "tồn kho", status=502)
    # r4: cham + rong
    rl(NOW - 3 * h, "r4", B, "sessB", "lịch bảo trì", kind="empty", lat=20000)
    # r5: du lieu cu — tu choi ghi answer_kind empty
    rl(NOW - 2 * h, "r5", A, "sessA2", "lương tháng này", kind="empty")
    msg(A, "sessA2", "r5", "Sun không có dữ liệu nhân sự.\n\nMình trả lời được: sản lượng, kế hoạch vs thực tế")
    # r6: abstain moi; r7: clarify bi bo (khong cau ke)
    rl(NOW - 90 * m, "r6", A, "sessA2", "dự báo tháng sau", kind="abstain")
    rl(NOW - 60 * m, "r7", A, "sessA2", "sản lượng", kind="clarify")
    # r9 (B65-4, H44=b): A gop y cau tra loi truoc (phien rieng sessA3); tra_loi_truoc = tin assistant NGAY TRUOC
    # tin user cua r9 (r9a), khong phai tin cu hon (r9z), tin sau (r9b) hay tin cua phien khac
    cur.execute("INSERT INTO conversations (session_id, user_id, factory_code, locale, created_at, updated_at) "
                "VALUES ('sessA3', %s, 'FAC01', 'vi', %s, %s) RETURNING id", (A, NOW, NOW))
    conv[(A, "sessA3")] = cur.fetchone()[0]
    msg(A, "sessA3", "r9z", "Bảng cũ hơn (không phải)")
    msg(A, "sessA3", "r9a", "Sản lượng hôm nay: KPI không đạt, mail %s" % A)
    msg(A, "sessA3", "r9", "Sao bạn lại phán định KPI khi đang diễn ra sản xuất ?", role="user")
    msg(A, "sessA3", "r9", "Bạn nói đúng, ca chưa kết thúc (r9)")
    msg(A, "sessA3", "r9b", "Tin sau (không phải)")
    rl(NOW - 45 * m, "r9", A, "sessA3", "Sao bạn lại phán định KPI khi đang diễn ra sản xuất ?", kind="gop_y")
    # r8: ngoai cua so (truoc 24h) — khong dem
    rl(NOW - 25 * h, "r8", A, "sessA", "cũ", status=500)
    conn.commit()
    cur.execute("SELECT (SELECT count(*) FROM request_log), (SELECT count(*) FROM messages), "
                "(SELECT count(*) FROM message_feedback), (SELECT count(*) FROM conversations)")
    return cur.fetchone()


def part_b(dsn, t):
    import psycopg2

    from app import ra_soat as rs
    from app.models import database

    async def _init():
        await database.init_db()
        await database.async_engine.dispose()

    asyncio.run(_init())
    conn = psycopg2.connect(dsn)
    truoc = seed(conn)

    out = os.path.join(t, "ra_soat")
    calls = []

    def llm(payload):
        calls.append(json.dumps(payload, ensure_ascii=False))
        return {"choices": [{"message": {"content": '{"nguyen_nhan": "y_dinh_sai", "giai_thich": "Hiểu sai ý"}'}}]}

    lines = []
    rc = rs.run(out, khong_llm=True, dsn=dsn, llm=llm, now=NOW, out=lines.append)
    check("--khong-llm tren DB that -> ma 0 (%s)" % lines, rc == 0 and not calls)
    rep = json.load(open(os.path.join(out, "2026-10-04.json"), encoding="utf-8"))
    d = rep["dem"]
    check("tong cau trong cua so = 9 (r1 A, r1 B, r2..r7, r9) (%d)" % rep["tong_cau"], rep["tong_cau"] == 9)
    check("dem tung nhom (%s)" % d, d == {"down": 1, "loi": 1, "hoi_lai_cung_y": 1, "cham": 1, "rong": 1,
                                         "clarify_bo": 1, "ngoai_pham_vi": 2, "gop_y": 1,
                                         "chua_co_tri_thuc": 0})
    by = {(c["request_id"], tuple(c["nhom"])): c for c in rep["cau"]}
    r1 = [c for c in rep["cau"] if c["request_id"] == "r1"]
    check("r1: chi cau cua A bi danh dau (phieu khong lan sang B)", len(r1) == 1
          and r1[0]["nhom"] == ["down", "hoi_lai_cung_y"])
    check("r1: cau tra loi cua dung nguoi (A)", r1 and r1[0]["tra_loi"].endswith("(A)"))
    check("r3: dong request_log moi nhat (502) thang", ("r3", ("loi",)) in by)
    check("r5 du lieu cu -> ngoai_pham_vi khong rong", ("r5", ("ngoai_pham_vi",)) in by)
    check("r4 cham + rong", ("r4", ("cham", "rong")) in by)
    check("r7 clarify_bo", ("r7", ("clarify_bo",)) in by)
    check("r8 ngoai cua so khong co", all(c["request_id"] != "r8" for c in rep["cau"]))
    r9 = [c for c in rep["cau"] if c["request_id"] == "r9"]
    check("r9 gop_y: nhom gop_y, tra_loi_truoc = tin assistant ngay truoc (da che) (%s)"
          % [(c["nhom"], c.get("tra_loi_truoc")) for c in r9],
          len(r9) == 1 and r9[0]["nhom"] == ["gop_y"] and r9[0]["tra_loi_truoc"].startswith("Sản lượng hôm nay")
          and A not in r9[0]["tra_loi_truoc"] and r9[0]["tra_loi"].endswith("(r9)"))
    check("nhom khac khong co tra_loi_truoc", all(c.get("tra_loi_truoc") is None for c in rep["cau"]
                                                   if c["request_id"] != "r9"))
    md9 = open(os.path.join(out, "2026-10-04.md"), encoding="utf-8").read()
    check("md: nhom gop_y kem cau tra loi truoc", "Góp ý / phản biện" in md9 and "Sun trả lời trước đó: Sản lượng hôm nay" in md9)
    raw = open(os.path.join(out, "2026-10-04.json"), encoding="utf-8").read() + \
        open(os.path.join(out, "2026-10-04.md"), encoding="utf-8").read()
    for bad in (A, B, "@dongjin", "sessA", "sessB", "Nguyễn Văn An", "Trần Bình", "0912345678"):
        check("file khong lo %r" % bad, bad not in raw)

    rc = rs.run(out, toi_da=3, dsn=dsn, llm=llm, now=NOW, out=lines.append)
    rep = json.load(open(os.path.join(out, "2026-10-04.json"), encoding="utf-8"))
    check("co LLM: dung 3 luot (%d)" % len(calls), rc == 0 and len(calls) == 3 and rep["llm"]["so_luot"] == 3)
    check("co LLM: cau down truoc, roi loi", [c["nhom"][0] for c in rep["cau"][:2]] == ["down", "loi"])
    check("payload gui LLM khong lo email / session / ten / sdt",
          all(all(b not in p for b in (A, B, "sessA", "Nguyễn Văn An", "0912345678")) for p in calls))
    check("pham_vi tu bang tinh (B56c)", all(c["chan_doan"]["pham_vi"] == rs.pham_vi_cua(c["chan_doan"]["nguyen_nhan"])
                                             for c in rep["cau"][:3]))

    # Ket noi cua job la READ ONLY: lenh ghi lo tay bi Postgres tu choi
    ro = rs.mo_ket_noi(dsn)
    try:
        with ro.cursor() as cur:
            cur.execute("INSERT INTO message_feedback (request_id, user_id, vote, created_at, updated_at) "
                        "VALUES ('x', 'x', 'up', now(), now())")
        check("READ ONLY: INSERT phai loi", False)
    except psycopg2.Error as e:
        check("READ ONLY: loi la ReadOnlySqlTransaction (%s)" % type(e).__name__,
              isinstance(e, psycopg2.errors.ReadOnlySqlTransaction))
    finally:
        ro.close()
    cur = conn.cursor()
    cur.execute("SELECT (SELECT count(*) FROM request_log), (SELECT count(*) FROM messages), "
                "(SELECT count(*) FROM message_feedback), (SELECT count(*) FROM conversations)")
    check("DB khong doi sau khi chay", cur.fetchone() == truoc)

    # Ban dang chay chua co B56a (khong co bang message_feedback): van ra soat, 👎 = 0, co canh bao.
    # Doi ten bang (khong xoa) tren container tam cua chinh test nay
    cur.execute("ALTER TABLE message_feedback RENAME TO message_feedback_tam")
    conn.commit()
    rc = rs.run(out, khong_llm=True, dsn=dsn, now=NOW, out=lines.append)
    rep = json.load(open(os.path.join(out, "2026-10-04.json"), encoding="utf-8"))
    md = open(os.path.join(out, "2026-10-04.md"), encoding="utf-8").read()
    check("khong co message_feedback -> ma 0, down = 0, nhom khac giu (%s)" % rep["dem"],
          rc == 0 and rep["dem"]["down"] == 0 and rep["dem"]["loi"] == 1 and rep["dem"]["ngoai_pham_vi"] == 2)
    check("khong co message_feedback -> canh bao trong json + md", rep["canh_bao"] == [rs.CANH_BAO_KHONG_PHIEU]
          and "CẢNH BÁO" in md)
    conn.close()


def main():
    cname = None
    t = tempfile.mkdtemp(prefix="sun_test_ra_soat_db_")
    try:
        if not docker_ok():
            print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
            return
        cname = "sun_test_" + secrets.token_hex(5)
        pw = secrets.token_hex(12)
        # Khong -p: khong mo cong nao tren may chu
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
        # app.models.database doc DATABASE_URL luc import -> dat truoc
        os.environ["DATABASE_URL"] = dsn
        os.environ["DATABASE_ENABLED"] = "true"
        part_b(dsn, t)
    finally:
        if cname:
            sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(t)
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
