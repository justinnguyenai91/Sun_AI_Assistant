# -*- coding: utf-8 -*-
"""B45 — ca PHA cua tester cho API khao sat (Khaosat/api.py, Khaosat/db.py).

A. Khong Docker: che() khong che nham so luong / ma lenh; che du SDT dang hay go; CSV mo lai dung so ban ghi.
B. Docker: container tam sun_test_<hex> (image sun-postgres, KHONG -p, noi IP bridge), tao schema khaosat:
   SQL injection qua job_title / question_id / text / k / token / name; unicode la trong name (emoji, RTL,
   zero-width, surrogate le); NUL trong k / token / question_id; body thieu truong / sai kieu / khong phai JSON;
   request ~1 MB; vong dong giua chung; hai nguoi trung ten; thoi gian 404 token dung dang vs rac; CSV so ban ghi
   khi text co dau phay / ngoac kep / xuong dong; doi top3 sau khi da tra loi K1-CACH-LAY.
   finally `docker rm -f -v` dung ten container da tao.

Chay: python tests/test_khaosat_api_pha.py (tu thu muc Backend).
"""
import copy
import csv
import io
import json
import os
import secrets
import statistics
import sys
import time
import uuid

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from fastapi.testclient import TestClient  # noqa: E402

from _fact_base import IMAGE, sh, wait_container  # noqa: E402
from Khaosat import cau_hoi as ch  # noqa: E402

_ENVS = ("KHAOSAT_DATABASE_URL", "KHAOSAT_ADMIN_TOKEN", "KHAOSAT_RATE_LIMIT")
_SAVED = {k: os.environ.get(k) for k in _ENVS}
for _k in _ENVS:
    os.environ.pop(_k, None)

from Khaosat import api  # noqa: E402
from Khaosat import db  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def restore_env():
    for k, v in _SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


DATA = ch.load()
PRODUCT = "chatbox_ai"

# ============================================================================ A. khong Docker
# che() KHONG duoc che so luong / ma lenh / tien
for _raw in ["1000 con", "PO00001234", "lenh PO00000248 duoc 1000 con", "SL 1.200.000 cai",
             "ngay 31/12/2026 - 01/01/2027", "2026-12-31", "ca 06:00-14:00", "12 PO, 3 lot",
             "84.000.000.000 dong", "doanh thu 820.000.000", "0 con loi, 100%"]:
    _o = db.che(_raw)
    check("che khong che nham %r (ra %r)" % (_raw, _o), _o == _raw)
# che() PHAI che SDT dang hay go
for _raw in ["0912345678", "84912345678", "+84912345678", "(+84) 912 345 678", "091 234 5678", "010 1234 5678",
             "010.1234.5678", "+82-10-1234-5678", "(028) 3823 4567", "0912 345 678",
             "A.B@DONGJIN.VN", "sdt:0912345678,cam on"]:
    _o = db.che(_raw)
    check("che phai che %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o or "[email]" in _o)
check("che(None) -> None", db.che(None) is None)
check("che('') -> ''", db.che("") == "")

# CSV mo lai dung so ban ghi voi dau phay / ngoac kep / CRLF / CR le / BOM trong o
_nasty = ['a,b,c', 'noi "ro" nhe', 'dong1\r\ndong2', 'dong1\rdong2', '"', ',', '\n', '﻿bom', '""",,,"""',
          '-5', '+84 x', '=1+1', '@SUM(A1)', '\tx', '김철수, "좋아요"\n2']
_rows = [{"a": s, "b": i} for i, s in enumerate(_nasty)]
_b = api.tao_csv(_rows, ["a", "b"])
_rec = list(csv.reader(io.StringIO(_b.decode("utf-8-sig"), newline="")))
check("CSV la: %d ban ghi = 1 + %d (%d)" % (len(_rec), len(_nasty), len(_rec)), len(_rec) == 1 + len(_nasty))
check("CSV la: cot b dung thu tu 0..n", [r[1] for r in _rec[1:]] == [str(i) for i in range(len(_nasty))])
_back = [r[0] for r in _rec[1:]]
check("CSV la: o khong cong thuc giu nguyen",
      all(_back[i] == _nasty[i] for i in range(len(_nasty)) if not _nasty[i].startswith(api._CONG_THUC)))
check("CSV la: o cong thuc co ' dau", all(_back[i] == "'" + _nasty[i] for i in range(len(_nasty))
                                           if _nasty[i].startswith(api._CONG_THUC)))
# gia tri la trong kiem_gia_tri khong nem TypeError (-> 500)
_qn = dict(next(q for q in DATA["questions"] if q["id"] == "K4-AI-LAM"))
_qn["_opts"] = {o["id"] for o in _qn.get("options") or []}
for _v in ([{"a": 1}], [["x"]], {"a": 1}, [None], 1e308, [1, 1.0]):
    try:
        api.kiem_gia_tri(_qn, _v, set())
        _ok = False
    except ValueError:
        _ok = True
    except Exception as e:  # noqa: BLE001
        _ok = False
        print("   kiem_gia_tri(%r) nem %s" % (_v, type(e).__name__))
    check("multi gia tri la %r -> ValueError" % (_v,), _ok)


# ============================================================================ B. Docker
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
        conn = psycopg2.connect(dsn)
        conn.autocommit = True
        _cases(conn, dsn)
        conn.close()
    finally:
        sh(["docker", "rm", "-f", "-v", cname])


def _cases(conn, dsn):
    def q1(sql, args=()):
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall()

    db.tao_schema(conn)
    ra, ka = db.mo_vong("vong-A", conn)
    rz, kz = db.mo_vong("vong-dong", conn)
    data = copy.deepcopy(DATA)
    app = api.tao_app(data=data, dsn=dsn, rate_limit=100000)
    c = TestClient(app, raise_server_exceptions=False)
    base = {"k": ka, "name": "Nguyễn Văn A", "job_title": "Line Leader", "level": "Staff", "factory": "TMS",
            "lang": "vi"}

    def moi(**kw):
        return c.post("/nguoi-tra-loi", json=dict(base, **kw))

    def tl(token, qid, value, item="", k=ka):
        return c.post("/tra-loi", json={"k": k, "token": token, "question_id": qid, "item": item, "value": value})

    def raw_post(path, text):
        return c.post(path, content=text.encode("utf-8"), headers={"Content-Type": "application/json"})

    def n_ans():
        return q1("SELECT count(*) FROM khaosat.answer")[0][0]

    tok = moi().json()["token"]

    # ---- SQL injection
    inj = "Line Leader'; DROP TABLE khaosat.answer; --"
    check("SQLi job_title (nguoi) -> 422", moi(job_title=inj).status_code == 422)
    check("SQLi job_title (cau-hoi) -> 422", c.get("/cau-hoi", params={"k": ka, "job_title": inj, "level": "Staff"})
          .status_code == 422)
    check("SQLi question_id -> 422", tl(tok, "K2-SX-01' OR '1'='1", "rat_can").status_code == 422)
    check("SQLi k -> 403", tl(tok, "K2-SX-01", "rat_can", k="' OR '1'='1").status_code == 403)
    check("SQLi k (cau-hoi) -> 403", c.get("/cau-hoi", params={"k": "' OR 1=1 --", "job_title": "Line Leader",
                                                               "level": "Staff"}).status_code == 403)
    check("SQLi token -> 404", tl("' OR 1=1 --", "K2-SX-01", "rat_can").status_code == 404)
    na = n_ans()
    txt = "'); DELETE FROM khaosat.answer; --"
    r = tl(tok, "K4-GOP-Y", txt)
    check("SQLi text -> 200 luu nguyen van", r.status_code == 200 and q1(
        "SELECT value_text FROM khaosat.answer WHERE question_id = 'K4-GOP-Y'")[0][0] == txt)
    check("SQLi text khong xoa gi", n_ans() == na + 1)
    rn = moi(name="Robert'); DROP TABLE khaosat.respondent;--")
    check("SQLi name -> 200, bang con", rn.status_code == 200 and q1("SELECT count(*) FROM khaosat.respondent")[0][0] >= 2)
    check("SQLi round_id xuat -> 422", c.get("/xuat.json", params={"round_id": "1 OR 1=1"},
                                             headers={"Authorization": "Bearer x"}).status_code in (422, 503))

    # ---- unicode la trong name
    for nm in ["Nguyễn 😀👍🏽", "‮EVIL‬", "علي", "Kim‍Min", "김철수 🇰🇷", "Nguyễn"]:
        r = moi(name=nm)
        ok = r.status_code == 200
        if ok:
            got = q1("SELECT name FROM khaosat.respondent WHERE token = %s", (r.json()["token"],))[0][0]
            # vong 2 (dieu phoi): U+202D/U+202E (dao chieu) bi bo khi luu, con lai giu nguyen
            ok = got == nm.replace("‭", "").replace("‮", "")
        check("name unicode %r -> 200, luu nguyen van (tru ky tu dao chieu)" % nm, ok)
    r = moi(name="‮‭")
    check("name chi co ky tu dao chieu -> 422", r.status_code == 422)
    r = tl(tok, "K4-GOP-Y", "a‮b‭c")
    check("text bo ky tu dao chieu khi luu", r.status_code == 200 and q1(
        "SELECT a.value_text FROM khaosat.answer a JOIN khaosat.respondent p ON p.id = a.respondent_id "
        "WHERE p.token = %s AND a.question_id = 'K4-GOP-Y'", (tok,))[0][0] == "abc")
    for nm in ["​​", "​", "﻿", "　", "  "]:
        check("name chi co ky tu vo hinh %r -> 422 (nhu name rong)" % nm, moi(name=nm).status_code == 422)
    # surrogate le: JSON hop le nhung Postgres UTF-8 khong nhan
    body = json.dumps(dict(base, name="\\ud800X")).replace("\\\\ud800", "\\ud800")
    r = raw_post("/nguoi-tra-loi", body)
    check("name surrogate le -> 422 (khong 500) (%s)" % r.status_code, r.status_code == 422)
    body = json.dumps({"k": ka, "token": tok, "question_id": "K4-GOP-Y", "item": "", "value": "a\\udfffb"}) \
        .replace("\\\\udfff", "\\udfff")
    r = raw_post("/tra-loi", body)
    check("text surrogate le -> 422 (khong 500) (%s)" % r.status_code, r.status_code == 422)

    # ---- NUL o cac truong chuoi
    check("k co NUL (tra-loi) -> 403 khong 500 (%s)" % tl(tok, "K2-SX-01", "rat_can", k=ka + "\x00").status_code,
          tl(tok, "K2-SX-01", "rat_can", k=ka + "\x00").status_code == 403)
    rr = c.get("/cau-hoi", params={"k": "a\x00b", "job_title": "Line Leader", "level": "Staff"})
    check("k co NUL (cau-hoi) -> 403 khong 500 (%s)" % rr.status_code, rr.status_code == 403)
    rr = moi(k="\x00")
    check("k co NUL (nguoi) -> 403 khong 500 (%s)" % rr.status_code, rr.status_code == 403)
    check("token co NUL -> 404", tl(tok[:-1] + "\x00", "K2-SX-01", "rat_can").status_code == 404)
    check("question_id co NUL -> 422", tl(tok, "K2-SX-01\x00", "rat_can").status_code == 422)
    check("item co NUL -> 422", tl(tok, "K2-SX-01", "rat_can", item="\x00").status_code == 422)
    check("name co NUL giua -> 422", moi(name="a\x00b").status_code == 422)

    # ---- body thieu truong / sai kieu / khong phai JSON
    check("body {} nguoi -> 403", c.post("/nguoi-tra-loi", json={}).status_code == 403)
    check("body {} tra-loi -> 403", c.post("/tra-loi", json={}).status_code == 403)
    check("body khong phai JSON -> 422", raw_post("/tra-loi", "abc").status_code == 422)
    check("body JSON la mang -> 422", raw_post("/tra-loi", "[]").status_code == 422)
    check("body rong -> 422", raw_post("/nguoi-tra-loi", "").status_code == 422)
    check("name la so -> 422", moi(name=123).status_code == 422)
    check("k la list -> 422", moi(k=[ka]).status_code == 422)
    check("job_title null -> 422", moi(job_title=None).status_code == 422)
    check("question_id la so -> 422", tl(tok, 5, "rat_can").status_code == 422)
    check("token la dict -> 422", tl({"a": 1}, "K2-SX-01", "rat_can").status_code == 422)
    check("value dict o need3 -> 422", tl(tok, "K2-SX-01", {"x": 1}).status_code == 422)
    check("value list chua dict o pick3 -> 422", tl(tok, "K2-TOP3", [{"a": 1}]).status_code == 422)
    check("value float o scale5 cau khong co -> 422", tl(tok, "K4-KHONG-CO", 3.5).status_code == 422)
    check("truong thua trong body -> van xu ly", c.post("/tra-loi", json={
        "k": ka, "token": tok, "question_id": "K2-SX-01", "item": "", "value": "rat_can", "admin": True})
        .status_code == 200)

    # ---- request ~1 MB: vong 2 (dieu phoi) gioi han body 64 KB -> 413 truoc khi parse
    big = "x" * (1 << 20)
    check("text 1 MB -> 413", tl(tok, "K4-GOP-Y", big).status_code == 413)
    check("name 1 MB -> 413", moi(name=big).status_code == 413)
    check("k 1 MB -> 413", tl(tok, "K2-SX-01", "rat_can", k=big).status_code == 413)
    check("question_id 1 MB -> 413", tl(tok, big, "rat_can").status_code == 413)
    check("multi list 100k phan tu -> 413", tl(tok, "K4-AI-LAM", ["tra_so"] * 100000).status_code == 413)
    check("pick3 list 100k -> 413", tl(tok, "K2-TOP3", ["K2-SX-01"] * 100000).status_code == 413)
    check("text 2001 ky tu (duoi 64 KB) -> 422", tl(tok, "K4-GOP-Y", "x" * 2001).status_code == 422)
    check("multi list 200 phan tu (duoi 64 KB) -> 422", tl(tok, "K4-AI-LAM", ["tra_so"] * 200).status_code == 422)

    # body chunked khong Content-Length -> dem byte, van 413
    def _chunks():
        yield b'{"k": "' + ka.encode() + b'", "name": "'
        for _ in range(80):
            yield b"x" * 1024
        yield b'"}'
    r = c.post("/nguoi-tra-loi", content=_chunks(), headers={"Content-Type": "application/json"})
    check("body chunked > 64 KB -> 413 (%s)" % r.status_code, r.status_code == 413)
    check("text 2000 ky tu 4 byte (emoji) -> 200", tl(tok, "K4-GOP-Y", "😀" * 2000).status_code == 200)

    # ---- vong dong giua chung
    tz = moi(k=kz).json()["token"]
    check("vong-dong: tra loi truoc khi dong -> 200", tl(tz, "K2-SX-01", "rat_can", k=kz).status_code == 200)
    db.dong_vong(rz, conn)
    check("vong-dong: tra loi sau khi dong -> 403", tl(tz, "K2-SX-02", "rat_can", k=kz).status_code == 403)
    check("vong-dong: sua cau cu sau khi dong -> 403, gia tri cu giu",
          tl(tz, "K2-SX-01", "khong_can", k=kz).status_code == 403 and q1(
              "SELECT a.value_text FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = a.respondent_id "
              "WHERE r.token = %s", (tz,)) == [("rat_can",)])
    check("vong-dong: dung k vong mo + token vong dong -> 403", tl(tz, "K2-SX-02", "rat_can", k=ka).status_code == 403)
    check("vong-dong: dong lan 2 -> 0 dong", db.dong_vong(rz, conn) == 0)
    os.environ["KHAOSAT_ADMIN_TOKEN"] = adm = secrets.token_urlsafe(16)
    h = {"Authorization": "Bearer " + adm}
    jz = c.get("/xuat.json", params={"round_id": rz}, headers=h).json()
    check("vong-dong: van xuat duoc bai da lam", jz.get("so_dong") == 1)
    check("xuat round_id am -> 200 rong", c.get("/xuat.json", params={"round_id": -1}, headers=h).json()
          .get("so_dong") == 0)
    check("xuat round_id la -> 422", c.get("/xuat.json", params={"round_id": "abc"}, headers=h).status_code == 422)
    check("Bearer chu thuong + khoang trang thua -> 200",
          c.get("/xuat.json", headers={"Authorization": "bearer   %s  " % adm}).status_code == 200)
    check("Basic thay Bearer -> 401", c.get("/xuat.json", headers={"Authorization": "Basic " + adm}).status_code == 401)

    # ---- hai nguoi trung ten
    t1 = moi(name="Trần Thị B").json()["token"]
    t2 = moi(name="Trần Thị B").json()["token"]
    check("trung ten: 2 token khac nhau", t1 != t2)
    tl(t1, "K2-SX-01", "rat_can")
    tl(t2, "K2-SX-01", "khong_can")
    g1 = c.get("/tra-loi", params={"k": ka, "token": t1}).json()["answers"]
    g2 = c.get("/tra-loi", params={"k": ka, "token": t2}).json()["answers"]
    check("trung ten: bai tach rieng", [a["value"] for a in g1] == ["rat_can"] and
          [a["value"] for a in g2] == ["khong_can"])
    ex = c.get("/xuat.json", params={"round_id": ra}, headers=h).json()["rows"]
    ids = {r["respondent_id"] for r in ex if r["name"] == "Trần Thị B"}
    check("trung ten: xuat co 2 respondent_id khac nhau", len(ids) == 2)

    # ---- thoi gian GET /tra-loi: token khong ton tai (dung dang uuid) vs rac; ca hai 404
    def do(tk, lan=25):
        ts = []
        for _ in range(lan):
            t0 = time.perf_counter()
            st = c.get("/tra-loi", params={"k": ka, "token": tk}).status_code
            ts.append(time.perf_counter() - t0)
        return st, statistics.median(ts)

    s_ok, m_ok = do(tok)
    s_uuid, m_uuid = do(str(uuid.uuid4()))
    s_rac, m_rac = do("khong-phai-uuid")
    s_gan, m_gan = do(tok[:-1] + ("0" if tok[-1] != "0" else "1"))
    print("   thoi gian median: dung %.1f ms, uuid la %.1f ms, rac %.1f ms, sai 1 ky tu %.1f ms"
          % (m_ok * 1e3, m_uuid * 1e3, m_rac * 1e3, m_gan * 1e3))
    check("token: dung 200, la/rac/sai 1 ky tu 404", (s_ok, s_uuid, s_rac, s_gan) == (200, 404, 404, 404))
    check("token: sai 1 ky tu va uuid la cung thoi gian (lech < 5 ms)", abs(m_gan - m_uuid) < 0.005)

    # ---- CSV qua API: text co dau phay / ngoac kep / xuong dong -> so ban ghi dung
    tt = moi(name='Lê, "Văn"\nC').json()["token"]
    check("CSV API: text la -> 200", tl(tt, "K4-GOP-Y", 'a, "b"\r\nc,\rd""').status_code == 200)
    rc_ = c.get("/xuat.csv", headers=h)
    rec = list(csv.DictReader(io.StringIO(rc_.content.decode("utf-8-sig"), newline="")))
    n_db = q1("SELECT (SELECT count(*) FROM khaosat.answer) + (SELECT count(*) FROM khaosat.respondent r WHERE NOT "
              "EXISTS (SELECT 1 FROM khaosat.answer a WHERE a.respondent_id = r.id))")[0][0]
    check("CSV API: so ban ghi = DB (%d / %d)" % (len(rec), n_db), len(rec) == n_db)
    check("CSV API: ten va text doc lai nguyen van", any(r["name"] == 'Lê, "Văn"\nC' and
                                                         r["value_text"] == 'a, "b"\r\nc,\rd""' for r in rec))
    check("CSV API: moi ban ghi du cot", all(None not in r and len(r) == len(db.XUAT_COT) + 2 for r in rec))

    # ---- doi top3 sau khi da tra loi K1-CACH-LAY: muc cu khong con trong top3 thi khong duoc o lai
    tk = moi(name="Top3").json()["token"]
    tl(tk, "K2-TOP3", ["K2-SX-01", "K2-SX-02", "K2-SX-03"])
    check("top3: CACH-LAY item SX-01 -> 200", tl(tk, "K1-CACH-LAY", ["excel"], item="K2-SX-01").status_code == 200)
    tl(tk, "K2-TOP3", ["K2-SX-02", "K2-SX-03", "K2-SX-04"])
    items = [a["item"] for a in c.get("/tra-loi", params={"k": ka, "token": tk}).json()["answers"]
             if a["question_id"] == "K1-CACH-LAY"]
    check("top3 doi: K1-CACH-LAY item K2-SX-01 (da bo khoi top3) khong con trong bai (con %s)" % items,
          "K2-SX-01" not in items)
    os.environ.pop("KHAOSAT_ADMIN_TOKEN", None)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan B — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env()

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
