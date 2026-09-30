# -*- coding: utf-8 -*-
"""B45 / B50 — API khao sat Khaosat/api.py + Khaosat/db.py, bo cau v2 (hop dong §9 docs/khao-sat-v2.md).

A. Khong Docker: danh_sach theo job_title x level (muc B1 theo vai tro, GD cho Director), thu tu khoi A -> D, khoa §9,
   kiem gia tri tung type v2 (number / choice / multi / scale / pick_list / rank / text), doc lai dung dang,
   che email/SDT, CSV (BOM, cong thuc, xuong dong), YAML loi -> khong khoi dong, quyen quan tri 401/403/503,
   vuot tan suat 429 (env KHAOSAT_RATE_LIMIT=3), DB chua cau hinh -> 503.
B. Docker: container tam sun_test_<hex> (image sun-postgres, KHONG publish cong — noi thang IP bridge lay tu
   docker inspect), tao schema khaosat, chay API qua fastapi.testclient: danh-muc (products, product_default,
   intro), cau-hoi (25 man hinh / 376 s), nguoi-tra-loi (product), tra-loi tung type + value_num, XOA DAY CHUYEN
   (B1 -> B2 -> B3/B4) trong mot giao dich, autosave idempotent (ca 8 luong song song), link_key sai/thieu/vong khac/
   vong dong -> 403, token la -> 404, ca pha 422, xuat CSV/JSON co product + value_num, khong cot email/phone.
   Khong dung sun_postgres that; finally `docker rm -f -v` dung ten container da tao.
   B49b: link tron (khong k) -> vong mo sau cung; khong vong mo -> 403 "chua mo vong"; /tra-loi theo token (k bo
   qua); factories 1-2 nha may luu "TMS,DJVN" theo thu tu YAML, ban cu factory chuoi van nhan; CSV/JSON; 429.

Chay: python tests/test_khaosat_api.py (tu thu muc Backend).
"""
import copy
import csv
import io
import json
import os
import secrets
import sys
import threading
import uuid

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)
# _fact_base import app.dw (thu muc Backend) va nam canh file nay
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


def raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    return False


DATA = ch.load()
PRODUCT = "chat_ai"
IDS = [q["id"] for q in DATA["questions"]]
SRC = {q["id"]: q for q in DATA["questions"]}
DOC = ch.codes_from_doc()


def ds(t, lv, lang="vi", data=DATA):
    return ch.danh_sach(data, t, lv, PRODUCT, lang)


# ============================================================================ A. khong Docker
_ll = {q["id"]: q for q in ds("Line Leader", "Staff")}
check("Line Leader/Staff: B1 = SX-01..12, khong GD", [x["id"] for x in _ll["B1-CAU-CAN"]["items"]] == DOC["SX"])
_lld = {q["id"]: q for q in ds("Line Leader", "Director")}
check("Line Leader/Director: B1 = SX + 6 GD", [x["id"] for x in _lld["B1-CAU-CAN"]["items"]] == DOC["SX"] + DOC["GD"])
check("IT/MES Admin/Staff: B1 = IT-01..06", [x["id"] for x in {q["id"]: q for q in ds("IT/MES Admin", "Staff")}
                                             ["B1-CAU-CAN"]["items"]] == ["IT-0%d" % i for i in range(1, 7)])
for _t in [x["id"] for x in DATA["meta"]["job_titles"]]:
    for _lv in [x["id"] for x in DATA["meta"]["levels"]]:
        _l = ds(_t, _lv)
        check("%s/%s: thu tu A1..D4 (khoi A -> D, trong khoi theo YAML)" % (_t, _lv), [q["id"] for q in _l] == IDS)
        check("%s/%s: 25 man hinh, 376 s" % (_t, _lv), ch.count_for(_t, _lv, PRODUCT, DATA) == (25, 376))
_ko = {q["id"]: q for q in ds("Line Leader", "Staff", "ko")}
check("nhan tieng Han dung cau", all(q["text"] == SRC[i]["ko"] for i, q in _ko.items()))
check("nhan tieng Han lua chon", _ko["A3-THOI-GIAN-1-CAU"]["options"][0]["label"] == "1분 미만")
check("en: nhan tieng Anh", ds("Line Leader", "Staff", "en")[0]["text"] == SRC[IDS[0]]["en"])
check("khong con khoa v1 (prompt/source/multi)", not any(k in _ll["A1-PHUT-NGAY"] for k in ("prompt", "source", "multi")))


def q_(qid, **kw):
    q = dict(SRC.get(qid) or {"id": qid})
    q.update(kw)
    return api.chuan_bi(q)


def loi_gt(q, v, cho_phep=frozenset()):
    return raises(lambda: api.kiem_gia_tri(q, v, set(cho_phep)), ValueError)


_A1 = q_("A1-PHUT-NGAY")
for _v in (-1, 481, "30", True, None, float("nan"), float("inf"), [30], 10 ** 400, -(10 ** 400)):
    check("number %r -> loi" % (_v,), loi_gt(_A1, _v))
check("number 0 / 480 bien dat", api.kiem_gia_tri(_A1, 0) == (0, None) and api.kiem_gia_tri(_A1, 480) == (480, None))
check("number 12.5 dat (step khong ep)", api.kiem_gia_tri(_A1, 12.5) == (12.5, None))
_A3 = q_("A3-THOI-GIAN-1-CAU")
check("choice -> (option.value, id)", api.kiem_gia_tri(_A3, "p5_15") == (10, "p5_15"))
check("choice value null -> value_num None", api.kiem_gia_tri(_A3, "khong_lay_duoc") == (None, "khong_lay_duoc"))
check("choice la -> loi", loi_gt(_A3, "p5_16"))
check("choice gui list -> loi", loi_gt(_A3, ["p5_15"]))
_D1 = q_("D1-TIN-MES")
for _v in (0, 6, 3.5, "3", True):
    check("scale %r -> loi" % (_v,), loi_gt(_D1, _v))
check("scale 3 -> (3, None)", api.kiem_gia_tri(_D1, 3) == (3, None))
_D2 = q_("D2-DE-TIN")
check("multi rong -> loi", loi_gt(_D2, []))
check("multi trung -> loi", loi_gt(_D2, ["nguon", "nguon"]))
check("multi la -> loi", loi_gt(_D2, ["nguon", "xyz"]))
check("multi chuoi -> loi", loi_gt(_D2, "nguon"))
check("multi dat -> JSON", api.kiem_gia_tri(_D2, ["nguon", "mo_mes"]) == (None, '["nguon","mo_mes"]'))
_B1 = q_("B1-CAU-CAN")
_SX = set(DOC["SX"])
check("pick_list rong dat (duoc bo trong)", api.kiem_gia_tri(_B1, [], _SX) == (None, "[]"))
check("pick_list muc vai tro khac -> loi", loi_gt(_B1, ["SX-01", "GD-01"], _SX))
check("pick_list trung -> loi", loi_gt(_B1, ["SX-01", "SX-01"], _SX))
check("pick_list dict -> loi (khong TypeError)", loi_gt(_B1, [{"a": 1}], _SX))
check("pick_list dat", api.kiem_gia_tri(_B1, ["SX-01", "SX-05"], _SX) == (None, '["SX-01","SX-05"]'))
_B2 = q_("B2-TOP3")
_S = {"SX-01", "SX-02", "SX-03", "SX-04"}
check("rank 4 muc -> loi", loi_gt(_B2, sorted(_S), _S))
check("rank rong -> loi", loi_gt(_B2, [], _S))
check("rank muc chua chon o B1 -> loi", loi_gt(_B2, ["SX-01", "SX-09"], _S))
check("rank trung -> loi", loi_gt(_B2, ["SX-01", "SX-01"], _S))
check("rank giu thu tu", api.kiem_gia_tri(_B2, ["SX-03", "SX-01"], _S) == (None, '["SX-03","SX-01"]'))
_C1 = q_("C1-UU-TIEN")
check("rank fixed dat", api.kiem_gia_tri(_C1, ["M4", "M1", "M7"]) == (None, '["M4","M1","M7"]'))
check("rank fixed muc la -> loi", loi_gt(_C1, ["M1", "M8"]))
check("rank fixed khong dung cho_phep", loi_gt(_C1, ["SX-01"], {"SX-01"}))
_D4 = q_("D4-GOP-Y")
check("text 2001 ky tu -> loi", loi_gt(_D4, "a" * 2001))
check("text 2000 ky tu dat", api.kiem_gia_tri(_D4, "a" * 2000) == (None, "a" * 2000))
check("text co NUL -> loi", loi_gt(_D4, "a\x00b"))
check("text khong phai chuoi -> loi", loi_gt(_D4, 5))
check("text rong o cau khong bat buoc dat", api.kiem_gia_tri(_D4, "") == (None, ""))
check("text rong o cau bat buoc -> loi", loi_gt(q_("D4-GOP-Y", required=True), " "))
check("kieu la -> loi", loi_gt(q_("A1-PHUT-NGAY", type="need3"), "rat_can"))
# doc lai dung dang
from decimal import Decimal  # noqa: E402
check("doc lai number Decimal('30') -> 30 (int)", api.doc_gia_tri(_A1, Decimal("30"), None) == 30
      and isinstance(api.doc_gia_tri(_A1, Decimal("30"), None), int))
check("doc lai number 12.5", api.doc_gia_tri(_A1, Decimal("12.5"), None) == 12.5)
check("doc lai scale int", api.doc_gia_tri(_D1, Decimal("4"), None) == 4)
check("doc lai choice -> id", api.doc_gia_tri(_A3, Decimal("10"), "p5_15") == "p5_15")
check("doc lai rank -> list co thu tu", api.doc_gia_tri(_B2, None, '["SX-03","SX-01"]') == ["SX-03", "SX-01"])
check("doc lai pick_list rong", api.doc_gia_tri(_B1, None, "[]") == [])
check("doc lai list v1 'a,b' van doc", api.doc_gia_tri(_D2, None, "nguon,mo_mes") == ["nguon", "mo_mes"])
check("doc lai cau khong con (v1) -> nguyen van", api.doc_gia_tri(None, None, "rat_can") == "rat_can")

# che email / SDT (chu SP: khong luu)
for _raw, _want in [("goi 0912 345 678 nhe", "goi [so-dien-thoai] nhe"),
                    ("0912.345.678", "[so-dien-thoai]"),
                    ("+84 912 345 678", "[so-dien-thoai]"),
                    ("sdt 010-1234-5678", "sdt [so-dien-thoai]"),
                    ("+82 10-1234-5678", "[so-dien-thoai]"),
                    ("mail a.b@dongjin.vn nhe", "mail [email] nhe"),
                    ("ngay 2026-09-28 duoc 1.200.000 cai", "ngay 2026-09-28 duoc 1.200.000 cai"),
                    ("15-30 phut, 150 cai", "15-30 phut, 150 cai"),
                    ('["SX-01","IT-06"]', '["SX-01","IT-06"]')]:
    check("che(%r) = %r (ra %r)" % (_raw, _want, db.che(_raw)), db.che(_raw) == _want)
check("doc_list JSON / v1 / rac", (db.doc_list('["a","b"]'), db.doc_list("a,b"), db.doc_list(None), db.doc_list("[1]"))
      == (["a", "b"], ["a", "b"], [], []))

# CSV
_rows = [{"a": "=HYPERLINK(\"http://x\",\"bam\")", "b": "dong 1\ndong 2"},
         {"a": "Nguyễn Văn Á", "b": "김철수 -5"}, {"a": None, "b": "@x"}]
_b = api.tao_csv(_rows, ["a", "b"])
check("CSV bat dau EF BB BF", _b[:3] == b"\xef\xbb\xbf")
_rec = list(csv.reader(io.StringIO(_b.decode("utf-8-sig"), newline="")))
check("CSV 4 ban ghi (xuong dong van la mot) %s" % _rec, len(_rec) == 4 and _rec[1][1] == "dong 1\ndong 2")
check("CSV cong thuc co ' dau", _rec[1][0].startswith("'=") and _rec[3][1] == "'@x")
check("CSV giu Viet + Han", _rec[2] == ["Nguyễn Văn Á", "김철수 -5"])
check("CSV None -> rong", _rec[3][0] == "")
check("XUAT_COT co product + value_num, khong token", "product" in db.XUAT_COT and "value_num" in db.XUAT_COT
      and "token" not in db.XUAT_COT)

# YAML loi -> khong khoi dong
_bad = copy.deepcopy(DATA)
del _bad["questions"][0]["ko"]
check("YAML thieu ko -> tao_app nem", raises(lambda: api.tao_app(data=_bad, rate_limit=5), RuntimeError))
_bad = copy.deepcopy(DATA)
_bad["meta"]["version"] = 1
check("YAML version 1 -> tao_app nem", raises(lambda: api.tao_app(data=_bad, rate_limit=5), RuntimeError))
check("rate_limit 0 -> nem", raises(lambda: api.tao_app(data=DATA, rate_limit=0), RuntimeError))
os.environ["KHAOSAT_RATE_LIMIT"] = "ba"
check("KHAOSAT_RATE_LIMIT khong phai so -> nem", raises(lambda: api.tao_app(data=DATA)))
os.environ.pop("KHAOSAT_RATE_LIMIT")
check("app mac dinh (YAML that) nap duoc", api.app is not None)

# quyen quan tri + DB chua cau hinh + tan suat (khong can DB: kiem truoc khi noi)
_c = TestClient(api.tao_app(data=DATA, rate_limit=1000))
check("/health 200, version 2", _c.get("/health").json() == {"ok": True, "version": 2})
check("xuat.csv: env chua dat -> 503", _c.get("/xuat.csv").status_code == 503)
os.environ["KHAOSAT_ADMIN_TOKEN"] = "dung-" + secrets.token_hex(8)
check("xuat.csv: khong header -> 401", _c.get("/xuat.csv").status_code == 401)
check("xuat.json: khong header -> 401", _c.get("/xuat.json").status_code == 401)
check("xuat.csv: Bearer rong -> 401", _c.get("/xuat.csv", headers={"Authorization": "Bearer "}).status_code == 401)
check("xuat.csv: token sai -> 403", _c.get("/xuat.csv", headers={"Authorization": "Bearer sai"}).status_code == 403)
check("xuat.json: token sai -> 403", _c.get("/xuat.json", headers={"Authorization": "Bearer x"}).status_code == 403)
_h = {"Authorization": "Bearer " + os.environ["KHAOSAT_ADMIN_TOKEN"]}
check("xuat.csv: token dung, DB chua cau hinh -> 503", _c.get("/xuat.csv", headers=_h).status_code == 503)
check("cau-hoi: DB chua cau hinh -> 503", _c.get("/cau-hoi", params={"k": "x"}).status_code == 503)
check("danh-muc: DB chua cau hinh -> 503 (van doi k)", _c.get("/danh-muc", params={"k": "x"}).status_code == 503)
check("tra-loi: DB chua cau hinh -> 503", _c.post("/tra-loi", json={"token": "x"}).status_code == 503)
os.environ.pop("KHAOSAT_ADMIN_TOKEN")
os.environ["KHAOSAT_RATE_LIMIT"] = "3"
_c3 = TestClient(api.tao_app(data=DATA))
_st = [_c3.get("/xuat.json").status_code for _ in range(4)]
check("env 3/phut: lan 4 -> 429 (%s)" % _st, _st == [503, 503, 503, 429])
check("/health khong bi gioi han", _c3.get("/health").status_code == 200)
_c3b = TestClient(api.tao_app(data=DATA))
_st = [_c3b.get("/danh-muc", params={"k": "x"}).status_code for _ in range(4)]
check("danh-muc cung bi gioi han: lan 4 -> 429 (%s)" % _st, _st == [503, 503, 503, 429])
os.environ.pop("KHAOSAT_RATE_LIMIT")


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
        # Khong -p: khong mo cong nao tren may chu; test noi IP bridge cua container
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
            check("KHONG noi duoc IP bridge %s cua container tam (%s) — DUNG, khong tu mo cong" % (ip, e), False)
            return
        conn.autocommit = True
        check("DSN tro vao container tam (%s), khong phai sun_postgres" % ip, ip and "@%s:" % ip in dsn)
        _docker_cases(conn, dsn)
        conn.close()
    finally:
        sh(["docker", "rm", "-f", "-v", cname])


def _docker_cases(conn, dsn):
    def q1(sql, args=()):
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall()

    db.tao_schema(conn)
    db.tao_schema(conn)
    check("tao_schema chay lai duoc (IF NOT EXISTS)", q1("SELECT count(*) FROM khaosat.round")[0][0] == 0)
    cols = q1("SELECT table_name || '.' || column_name FROM information_schema.columns WHERE table_schema = 'khaosat' "
              "AND (column_name ILIKE '%%mail%%' OR column_name ILIKE '%%phone%%' OR column_name ILIKE '%%sdt%%' "
              "OR column_name ILIKE '%%dien_thoai%%' OR column_name ILIKE '%%tel%%')")
    check("khong co cot email/phone (%s)" % cols, cols == [])
    check("3 bang khaosat", sorted(r[0] for r in q1("SELECT table_name FROM information_schema.tables "
                                                  "WHERE table_schema = 'khaosat'")) == ["answer", "respondent", "round"])
    check("B50 cot respondent.product text NOT NULL DEFAULT 'chat_ai'",
          q1("SELECT data_type, is_nullable, column_default FROM information_schema.columns WHERE table_schema = "
             "'khaosat' AND table_name = 'respondent' AND column_name = 'product'")
          == [("text", "NO", "'chat_ai'::text")])

    ra, ka = db.mo_vong("vong-A", conn)
    rb, kb = db.mo_vong("vong-B", conn)
    rc, kc = db.mo_vong("vong-C", conn)
    check("link_key khac nhau, du dai", len({ka, kb, kc}) == 3 and min(map(len, (ka, kb, kc))) >= 30)

    data = copy.deepcopy(DATA)
    app = api.tao_app(data=data, dsn=dsn, rate_limit=100000)
    c = TestClient(app)

    # ---- /danh-muc
    r0 = c.get("/danh-muc")
    check("B49b danh-muc thieu k -> 200, vong mo sau cung (%s %s)" % (r0.status_code, r0.text[:80]),
          r0.status_code == 200 and r0.json().get("round_id") == rc and r0.json().get("round") == "vong-C")
    check("danh-muc k sai -> 403", c.get("/danh-muc", params={"k": ka + "x"}).status_code == 403)
    rd = c.get("/danh-muc", params={"k": ka})
    dm = rd.json() if rd.status_code == 200 else {}
    check("danh-muc k dung -> 200", rd.status_code == 200)
    check("B49b danh-muc k cu -> round_id cua chinh vong do", dm.get("round_id") == ra and dm.get("round") == "vong-A")
    check("danh-muc langs", dm.get("langs") == ["vi", "en", "ko"])
    for _key in ("job_titles", "levels", "factories"):
        _want = [x["id"] for x in DATA["meta"][_key]]
        _got = dm.get(_key) or []
        check("danh-muc %s dung id, dung thu tu" % _key, [x.get("id") for x in _got] == _want)
        check("danh-muc %s du nhan vi/en/ko khong rong" % _key,
              _got and all(isinstance(x.get(lg), str) and x[lg].strip() for x in _got for lg in ch.LANGS))
    check("danh-muc products: chi chat_ai (dang mo), active true (%s)" % dm.get("products"),
          dm.get("products") == [{"id": "chat_ai", "vi": "Trợ lý AI Sun", "en": "Sun AI assistant",
                                  "ko": DATA["meta"]["products"][0]["ko"], "active": True}])
    check("danh-muc product_default chat_ai", dm.get("product_default") == "chat_ai")
    check("danh-muc intro du 3 ngon ngu", dm.get("intro") == {lg: DATA["meta"]["intro"][lg] for lg in ch.LANGS})
    check("danh-muc bo need3_prompt", "need3_prompt" not in dm)
    check("danh-muc khong lo link_key / token", ka not in rd.text and "token" not in rd.text)

    # ---- /cau-hoi
    p = {"job_title": "Line Leader", "level": "Staff", "lang": "vi"}
    check("B49b cau-hoi thieu k -> 200 (vong mo sau cung)", c.get("/cau-hoi", params=p).status_code == 200)
    check("cau-hoi k sai -> 403", c.get("/cau-hoi", params=dict(p, k="sai" + ka)).status_code == 403)
    r = c.get("/cau-hoi", params=dict(p, k=ka))
    check("cau-hoi k dung -> 200", r.status_code == 200)
    j = r.json()
    check("cau-hoi: thieu product -> chat_ai", j.get("product") == "chat_ai")
    check("cau-hoi: blocks A-D nhan vi", j["blocks"] == [{"id": "A", "label": "Hiện trạng"},
                                                         {"id": "B", "label": "Nhu cầu"},
                                                         {"id": "C", "label": "Mốc & kỳ vọng"},
                                                         {"id": "D", "label": "Niềm tin"}])
    check("cau-hoi: thu tu A1..D4", [q["id"] for q in j["questions"]] == IDS)
    check("cau-hoi: so_cau 25, so_giay 376", (j["so_cau"], j["so_giay"]) == (25, 376))
    check("cau-hoi: B1 items SX", [x["id"] for x in j["questions"][6]["items"]] == DOC["SX"])
    check("cau-hoi: product=chat_ai tuong minh -> 200",
          c.get("/cau-hoi", params=dict(p, k=ka, product="chat_ai")).status_code == 200)
    jd = c.get("/cau-hoi", params={"k": ka, "job_title": "Line Leader", "level": "Director", "lang": "ko"}).json()
    check("cau-hoi: Line Leader/Director B1 co GD", [x["id"] for x in jd["questions"][6]["items"]][-6:] == DOC["GD"])
    check("cau-hoi: nhan ko", jd["blocks"][0]["label"] == DATA["meta"]["blocks"][0]["ko"])
    for bad in ({"job_title": "CEO"}, {"level": "Boss"}, {"lang": "fr"}, {"product": "xyz"}, {"product": "mes"},
                {"product": "chatbox_ai"}, {"job_title": ""}):
        check("cau-hoi %s -> 422" % bad, c.get("/cau-hoi", params=dict(p, k=ka, **bad)).status_code == 422)

    # ---- /nguoi-tra-loi
    def moi(k, **kw):
        body = dict({"k": k, "name": "Nguyễn Văn A", "job_title": "Line Leader", "level": "Staff", "factory": "TMS",
                     "lang": "vi"}, **kw)
        return c.post("/nguoi-tra-loi", json=body)

    check("nguoi k sai -> 403", moi("x").status_code == 403)
    check("B49b nguoi k thieu, thieu truong -> 422 (khong con 403)",
          c.post("/nguoi-tra-loi", json={"name": "a"}).status_code == 422)
    for bad in ({"job_title": "CEO"}, {"level": "x"}, {"lang": "fr"}, {"factory": "HN"}, {"name": "  "},
                {"name": "a" * 201}, {"product": "mes"}, {"product": "xyz"}, {"product": 5}):
        check("nguoi %s -> 422" % bad, moi(ka, **bad).status_code == 422)
    rp = moi(ka, name="Nguyễn Văn A 0912 345 678")
    check("nguoi dat -> token, round, product", rp.status_code == 200 and uuid.UUID(rp.json()["token"]) and
          rp.json()["round"] == "vong-A" and rp.json().get("product") == "chat_ai")
    tp = rp.json()["token"]
    check("nguoi luu product chat_ai", q1("SELECT product FROM khaosat.respondent WHERE token = %s", (tp,))
          == [("chat_ai",)])
    check("nguoi product tuong minh chat_ai -> 200", moi(ka, product="chat_ai").status_code == 200)
    tq = moi(ka, name="김철수", job_title="Line Leader", level="Director", factory="DJVN", lang="ko").json()["token"]
    ti = moi(ka, name="IT", job_title="IT/MES Admin", level="Staff").json()["token"]
    tb = moi(kb, name="B").json()["token"]
    tc = moi(kc, name="C").json()["token"]
    check("ten da che SDT khi luu", q1("SELECT name FROM khaosat.respondent WHERE token = %s", (tp,))[0][0]
          == "Nguyễn Văn A [so-dien-thoai]")

    # ---- /tra-loi tung kieu
    def tl(token, qid, value, item="", k=ka):
        return c.post("/tra-loi", json={"k": k, "token": token, "question_id": qid, "item": item, "value": value})

    def dong(token, qid, item=""):
        return [(None if a is None else float(a), b) for a, b in q1(
            "SELECT a.value_num, a.value_text FROM khaosat.answer a JOIN khaosat.respondent r "
            "ON r.id = a.respondent_id WHERE r.token = %s AND a.question_id = %s AND a.item = %s", (token, qid, item))]

    def items(token, qid):
        return sorted(r[0] for r in q1("SELECT a.item FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = "
                                       "a.respondent_id WHERE r.token = %s AND a.question_id = %s", (token, qid)))

    for v in (-1, 481, "30", True, None, [30]):
        check("number A1 %r -> 422" % (v,), tl(tp, "A1-PHUT-NGAY", v).status_code == 422)
    check("number A1 30 -> value_num 30", tl(tp, "A1-PHUT-NGAY", 30).status_code == 200
          and dong(tp, "A1-PHUT-NGAY") == [(30.0, None)])
    check("number A1 co item -> 422", tl(tp, "A1-PHUT-NGAY", 30, item="x").status_code == 422)
    r1, r2 = tl(tp, "A3-THOI-GIAN-1-CAU", "p5_15"), tl(tp, "A3-THOI-GIAN-1-CAU", "p5_15")
    check("choice gui 2 lan -> 200, 1 dong, value_num = option.value 10",
          r1.status_code == r2.status_code == 200 and dong(tp, "A3-THOI-GIAN-1-CAU") == [(10.0, "p5_15")])
    check("choice doi sang 'khong lay duoc' -> value_num NULL",
          tl(tp, "A3-THOI-GIAN-1-CAU", "khong_lay_duoc").status_code == 200
          and dong(tp, "A3-THOI-GIAN-1-CAU") == [(None, "khong_lay_duoc")])
    check("choice la -> 422", tl(tp, "A5-LECH-SO", "n11").status_code == 422)
    for v in (0, 6, 3.5):
        check("scale D1 %r -> 422" % v, tl(tp, "D1-TIN-MES", v).status_code == 422)
    check("scale D1 5 -> 200", tl(tp, "D1-TIN-MES", 5).status_code == 200 and dong(tp, "D1-TIN-MES") == [(5.0, None)])
    check("multi D2 [] -> 422", tl(tp, "D2-DE-TIN", []).status_code == 422)
    check("multi D2 dat -> JSON", tl(tp, "D2-DE-TIN", ["nguon", "mo_mes"]).status_code == 200
          and dong(tp, "D2-DE-TIN") == [(None, '["nguon","mo_mes"]')])
    check("rank C1 fixed dat", tl(tp, "C1-UU-TIEN", ["M4", "M1", "M7"]).status_code == 200)
    check("rank C1 muc la -> 422", tl(tp, "C1-UU-TIEN", ["M1", "M8"]).status_code == 422)
    check("rank C1 4 muc -> 422", tl(tp, "C1-UU-TIEN", ["M1", "M2", "M3", "M4"]).status_code == 422)

    # ---- B1 -> B2 -> B3/B4 va xoa day chuyen
    check("B2 truoc khi luu B1 -> 422 (khong co muc de xep)", tl(tp, "B2-TOP3", ["SX-01"]).status_code == 422)
    check("B1 muc GD o cap Staff -> 422", tl(tp, "B1-CAU-CAN", ["SX-01", "GD-01"]).status_code == 422)
    check("B1 rong -> 200", tl(tp, "B1-CAU-CAN", []).status_code == 200 and dong(tp, "B1-CAU-CAN") == [(None, "[]")])
    check("B1 4 muc -> 200", tl(tp, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03", "SX-04"]).status_code == 200)
    check("B2 muc ngoai B1 -> 422", tl(tp, "B2-TOP3", ["SX-01", "SX-05"]).status_code == 422)
    check("B2 4 muc -> 422", tl(tp, "B2-TOP3", ["SX-01", "SX-02", "SX-03", "SX-04"]).status_code == 422)
    check("B3 truoc B2 -> 422", tl(tp, "B3-TAN-SUAT", "hang_ngay", item="SX-01").status_code == 422)
    check("B2 dat", tl(tp, "B2-TOP3", ["SX-01", "SX-02", "SX-03"]).status_code == 200)
    check("B3 item rong -> 422", tl(tp, "B3-TAN-SUAT", "hang_ngay").status_code == 422)
    check("B3 item ngoai top -> 422", tl(tp, "B3-TAN-SUAT", "hang_ngay", item="SX-04").status_code == 422)
    for it_ in ("SX-01", "SX-02", "SX-03"):
        check("B3/B4 %s -> 200" % it_, tl(tp, "B3-TAN-SUAT", "hang_ngay", item=it_).status_code == 200
              and tl(tp, "B4-PHUT-MOI-LAN", "p5_15", item=it_).status_code == 200)
    check("B3 value_num 22 (lan/thang)", dong(tp, "B3-TAN-SUAT", "SX-01") == [(22.0, "hang_ngay")])
    check("B3 hiem khi -> 0.3", tl(tp, "B3-TAN-SUAT", "hiem_khi", item="SX-03").status_code == 200
          and dong(tp, "B3-TAN-SUAT", "SX-03") == [(0.3, "hiem_khi")])
    # doi top: bo SX-01 -> o B3/B4 cua SX-01 bi xoa, SX-02/SX-03 giu
    check("doi B2 -> 200", tl(tp, "B2-TOP3", ["SX-02", "SX-03", "SX-04"]).status_code == 200)
    check("day chuyen B2: B3 con SX-02, SX-03 (%s)" % items(tp, "B3-TAN-SUAT"),
          items(tp, "B3-TAN-SUAT") == ["SX-02", "SX-03"] and items(tp, "B4-PHUT-MOI-LAN") == ["SX-02", "SX-03"])
    # B1 doi nhung van chua du B2 -> khong xoa gi
    check("B1 mo rong (van chua B2) -> B2, B3, B4 giu",
          tl(tp, "B1-CAU-CAN", ["SX-02", "SX-03", "SX-04", "SX-05"]).status_code == 200
          and dong(tp, "B2-TOP3") == [(None, '["SX-02","SX-03","SX-04"]')] and items(tp, "B3-TAN-SUAT") == ["SX-02",
                                                                                                          "SX-03"])
    # B1 sai (422) -> khong xoa gi
    check("B1 sai -> 422, B2 giu", tl(tp, "B1-CAU-CAN", ["SX-99"]).status_code == 422 and len(dong(tp, "B2-TOP3")) == 1)
    # B1 bo muc dang trong top -> B2 xoa ca, kem moi o B3/B4; cau khac giu
    check("B1 bo SX-02 -> 200", tl(tp, "B1-CAU-CAN", ["SX-03", "SX-05"]).status_code == 200)
    check("day chuyen B1: B2 bi xoa", dong(tp, "B2-TOP3") == [])
    check("day chuyen B1: B3 / B4 bi xoa het", items(tp, "B3-TAN-SUAT") == [] and items(tp, "B4-PHUT-MOI-LAN") == [])
    check("day chuyen B1: A1, C1, D1 giu", dong(tp, "A1-PHUT-NGAY") == [(30.0, None)] and len(dong(tp, "C1-UU-TIEN"))
          == 1 and dong(tp, "D1-TIN-MES") == [(5.0, None)])
    check("B3 sau khi B2 bi xoa -> 422", tl(tp, "B3-TAN-SUAT", "hang_ngay", item="SX-03").status_code == 422)
    # nguoi khac khong bi anh huong
    tl(tb, "B1-CAU-CAN", ["SX-01", "SX-02"], k=kb)
    tl(tb, "B2-TOP3", ["SX-01"], k=kb)
    tl(tb, "B3-TAN-SUAT", "hang_tuan", item="SX-01", k=kb)
    tl(tp, "B1-CAU-CAN", ["SX-06"])
    check("day chuyen cua A khong dung toi B", items(tb, "B3-TAN-SUAT") == ["SX-01"] and len(dong(tb, "B2-TOP3")) == 1)
    # Director / IT
    check("Director: B1 co GD-01 -> 200", tl(tq, "B1-CAU-CAN", ["SX-01", "GD-01"]).status_code == 200)
    check("IT/Staff: B1 IT-01 -> 200, GD-01 -> 422", tl(ti, "B1-CAU-CAN", ["IT-01"]).status_code == 200
          and tl(ti, "B1-CAU-CAN", ["GD-01"]).status_code == 422)

    # hai luong song song (va them 6 luong) cung (nguoi, cau, muc) -> van 1 dong
    rao = threading.Barrier(8)
    st = []

    def luong(i):
        cl = TestClient(app)
        rao.wait()
        st.append(cl.post("/tra-loi", json={"k": ka, "token": tp, "question_id": "A5-LECH-SO", "item": "",
                                            "value": ["n0", "gt10"][i % 2]}).status_code)

    ths = [threading.Thread(target=luong, args=(i,)) for i in range(8)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    check("8 luong song song -> deu 200 (%s), 1 dong" % st, st == [200] * 8 and len(dong(tp, "A5-LECH-SO")) == 1)
    # 8 luong song song doi B1 / B2 cua cung nguoi: giao dich + khoa bai -> khong loi, B2 luon thuoc B1
    tl(tp, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03"])
    rao2 = threading.Barrier(8)
    st2 = []

    def luong2(i):
        cl = TestClient(app)
        rao2.wait()
        if i % 2:
            st2.append(cl.post("/tra-loi", json={"token": tp, "question_id": "B1-CAU-CAN", "item": "",
                                                 "value": [["SX-01", "SX-02", "SX-03"], ["SX-04"]][i % 4 // 2]})
                       .status_code)
        else:
            st2.append(cl.post("/tra-loi", json={"token": tp, "question_id": "B2-TOP3", "item": "",
                                                 "value": ["SX-01", "SX-02"]}).status_code)

    ths = [threading.Thread(target=luong2, args=(i,)) for i in range(8)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    b1 = set(json.loads(dong(tp, "B1-CAU-CAN")[0][1]))
    b2 = dong(tp, "B2-TOP3")
    check("B1/B2 song song: chi 200/422, khong 500 (%s)" % st2, set(st2) <= {200, 422})
    check("B1/B2 song song: B2 (neu con) thuoc B1 (%s / %s)" % (b1, b2),
          not b2 or set(json.loads(b2[0][1])) <= b1)
    # them hai ket noi DB thang (khong qua API) chen cung luc
    rid = q1("SELECT id FROM khaosat.respondent WHERE token = %s", (tp,))[0][0]
    b2_ = threading.Barrier(2)

    def luong_db(v):
        cn = db.connect(dsn)
        b2_.wait()
        db.luu(cn, rid, "A6-CHAM-QUYET-DINH", "", None, v)
        cn.close()

    ths = [threading.Thread(target=luong_db, args=(v,)) for v in ("n0", "gt10")]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    check("2 ket noi DB song song -> 1 dong", len(dong(tp, "A6-CHAM-QUYET-DINH")) == 1)
    # giao dich loi -> rollback, ket noi van dung duoc
    try:
        with db.giao_dich(conn, rid):
            db.luu(conn, rid, "A2-LAN-TUAN", "", 7, None)
            raise RuntimeError("gia lap")
    except RuntimeError:
        pass
    check("giao_dich loi -> ROLLBACK, khong luu A2", dong(tp, "A2-LAN-TUAN") == [])
    check("ket noi van dung sau rollback", q1("SELECT 1") == [(1,)])

    # link_key / token
    check("B49b tra-loi k sai bi bo qua -> 200", tl(tp, "A3-THOI-GIAN-1-CAU", "lt1", k="sai").status_code == 200)
    check("B49b tra-loi k thieu -> 200", tl(tp, "A3-THOI-GIAN-1-CAU", "lt1", k="").status_code == 200)
    check("B49b tra-loi token vong A + k vong B -> 200 (vong theo token)",
          tl(tp, "A3-THOI-GIAN-1-CAU", "lt1", k=kb).status_code == 200)
    check("tra-loi token ngau nhien -> 404", tl(str(uuid.uuid4()), "A3-THOI-GIAN-1-CAU", "lt1").status_code == 404)
    check("tra-loi token khong phai uuid -> 404", tl("abc'--", "A3-THOI-GIAN-1-CAU", "lt1").status_code == 404)
    db.dong_vong(rc, conn)
    check("vong da dong: tra-loi -> 403", tl(tc, "A3-THOI-GIAN-1-CAU", "lt1", k=kc).status_code == 403)
    check("B49b vong da dong: tra-loi khong k -> 403", tl(tc, "A3-THOI-GIAN-1-CAU", "lt1", k="").status_code == 403)
    check("vong da dong: cau-hoi -> 403", c.get("/cau-hoi", params=dict(p, k=kc)).status_code == 403)
    check("vong da dong: nguoi moi -> 403", moi(kc).status_code == 403)
    check("vong da dong: GET tra-loi -> 403", c.get("/tra-loi", params={"k": kc, "token": tc}).status_code == 403)
    check("vong da dong: danh-muc -> 403", c.get("/danh-muc", params={"k": kc}).status_code == 403)
    check("vong B van mo", tl(tb, "A3-THOI-GIAN-1-CAU", "lt1", k=kb).status_code == 200)

    # ca pha 422
    check("cau khong ton tai -> 422", tl(tp, "K2-SX-01", "rat_can").status_code == 422)
    check("cau v1 (khong con) -> 422", tl(tp, "K4-GOP-Y", "x").status_code == 422)
    check("text > 2000 -> 422", tl(tp, "D4-GOP-Y", "a" * 2001).status_code == 422)
    check("body thieu value -> 422", tl(tp, "A5-LECH-SO", None).status_code == 422)
    check("text che SDT/email khi luu", tl(tp, "D4-GOP-Y", "goi 0912.345.678 hoac a.b@x.com").status_code == 200 and
          dong(tp, "D4-GOP-Y")[0][1] == "goi [so-dien-thoai] hoac [email]")
    check("text cong thuc luu nguyen", tl(tp, "B5-THEM", '=HYPERLINK("http://x","bam")').status_code == 200)
    check("text xuong dong + Han", tl(tq, "D4-GOP-Y", "dòng 1\n좋아요 2").status_code == 200)
    # bai cua san pham khac (du lieu tay) khong tra loi duoc cau chat_ai
    tm =db.them_nguoi(conn, rb, "Mes", "Line Leader", "Staff", "TMS", "vi", "mes")
    check("bai product mes gui cau chat_ai -> 422", tl(tm, "A1-PHUT-NGAY", 30, k=kb).status_code == 422)

    # ---- GET /tra-loi
    g = c.get("/tra-loi", params={"k": ka, "token": tp})
    gj = g.json()
    vals = {(a["question_id"], a["item"]): a["value"] for a in gj.get("answers", [])}
    check("GET tra-loi 200, product chat_ai", g.status_code == 200 and gj.get("product") == "chat_ai")
    check("GET tra-loi: number int, choice id, scale int, list", vals.get(("A1-PHUT-NGAY", "")) == 30
          and isinstance(vals.get(("A1-PHUT-NGAY", "")), int) and vals.get(("A3-THOI-GIAN-1-CAU", "")) == "lt1"
          and vals.get(("D1-TIN-MES", "")) == 5 and vals.get(("D2-DE-TIN", "")) == ["nguon", "mo_mes"]
          and vals.get(("C1-UU-TIEN", "")) == ["M4", "M1", "M7"])
    check("GET tra-loi khong lo token/id", "token" not in gj and "id" not in gj and gj["job_title"] == "Line Leader")
    check("GET tra-loi token ngau nhien -> 404",
          c.get("/tra-loi", params={"k": ka, "token": str(uuid.uuid4())}).status_code == 404)
    check("GET tra-loi token rac -> 404", c.get("/tra-loi", params={"k": ka, "token": "x"}).status_code == 404)
    check("B49b GET tra-loi token vong A + k vong B -> 200 (k bo qua)",
          c.get("/tra-loi", params={"k": kb, "token": tp}).status_code == 200)
    check("B49b GET tra-loi hang cu factory 'TMS' -> factories ['TMS'], factory 'TMS'",
          gj.get("factories") == ["TMS"] and gj.get("factory") == "TMS")
    gq = c.get("/tra-loi", params={"k": ka, "token": tq}).json()
    check("GET tra-loi cua Q khong co cau cua P", {a["question_id"] for a in gq["answers"]} == {"B1-CAU-CAN",
                                                                                               "D4-GOP-Y"})

    # ---- xuat
    check("xuat.csv env chua dat -> 503", c.get("/xuat.csv").status_code == 503)
    os.environ["KHAOSAT_ADMIN_TOKEN"] = adm = secrets.token_urlsafe(16)
    check("xuat.csv khong token -> 401", c.get("/xuat.csv").status_code == 401)
    check("xuat.csv token sai -> 403", c.get("/xuat.csv", headers={"Authorization": "Bearer " + adm + "x"})
          .status_code == 403)
    h = {"Authorization": "Bearer " + adm}
    rc_ = c.get("/xuat.csv", headers=h)
    raw = rc_.content
    check("xuat.csv 200, bat dau EF BB BF", rc_.status_code == 200 and raw[:3] == b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    rec = list(csv.DictReader(io.StringIO(txt, newline="")))
    n_db = q1("SELECT (SELECT count(*) FROM khaosat.answer) + (SELECT count(*) FROM khaosat.respondent r WHERE NOT "
              "EXISTS (SELECT 1 FROM khaosat.answer a WHERE a.respondent_id = r.id))")[0][0]
    check("xuat.csv so ban ghi = so dong DB (%d / %d)" % (len(rec), n_db), len(rec) == n_db)
    check("xuat.csv cot product, value_num, block, type", rec and all(k in rec[0] for k in ("product", "value_num",
                                                                                            "block", "type")))
    check("xuat.csv product chat_ai + mes", {x["product"] for x in rec} == {"chat_ai", "mes"})
    # B3 cua SX-01 da bi test doi sang "hang_tuan" o buoc truoc -> value_num phai bang value cua lua chon DANG LUU
    # (4 lan/thang), khong phai 22 cua lan luu dau.
    _gt_b3 = {o["id"]: o.get("value") for o in q_("B3-TAN-SUAT").get("options") or []}
    check("xuat.csv B3 value_num = value cua lua chon dang luu / block B / type choice",
          any(x["question_id"] == "B3-TAN-SUAT" and x["value_text"] in _gt_b3 and x["value_num"] != ""
              and float(x["value_num"]) == float(_gt_b3[x["value_text"]]) and x["block"] == "B"
              and x["type"] == "choice" for x in rec))
    check("xuat.csv A3 value_num 0.5 / block A", any(x["question_id"] == "A3-THOI-GIAN-1-CAU" and x["value_text"] == "lt1"
                                                     and x["value_num"] in ("0.5", "0.50") and x["block"] == "A"
                                                     for x in rec))
    check("xuat.csv doc lai dung Viet + Han", any(x["name"] == "Nguyễn Văn A [so-dien-thoai]" for x in rec)
          and any(x["name"] == "김철수" for x in rec))
    check("xuat.csv text xuong dong la 1 ban ghi", sum(1 for x in rec if x["value_text"] == "dòng 1\n좋아요 2") == 1)
    check("xuat.csv cong thuc co ' dau", any(x["value_text"] == "'=HYPERLINK(\"http://x\",\"bam\")" for x in rec))
    check("xuat.csv khong cot token", "token" not in (rec[0].keys() if rec else ["token"]))
    toks = [r[0] for r in q1("SELECT token::text FROM khaosat.respondent")]
    check("xuat.csv khong chua gia tri token nao", not any(t in txt for t in toks))
    check("xuat.csv?round_id=B chi vong B", {x["round_name"] for x in csv.DictReader(io.StringIO(
        c.get("/xuat.csv", params={"round_id": rb}, headers=h).content.decode("utf-8-sig"), newline=""))} == {"vong-B"})
    rj = c.get("/xuat.json", headers=h)
    jj = rj.json()
    check("xuat.json 200, so_dong khop", rj.status_code == 200 and jj["so_dong"] == n_db == len(jj["rows"]))
    check("xuat.json value_num la so", any(x["question_id"] == "A1-PHUT-NGAY" and x["value_num"] == 30
                                           for x in jj["rows"]))
    check("xuat.json khong token", not any(t in rj.text for t in toks))
    check("xuat.json token sai -> 403", c.get("/xuat.json", headers={"Authorization": "Bearer z"}).status_code == 403)
    _b49b(c, conn, dsn, data, h, ka, kb, kc, ra, rb, rc, tp, q1)
    os.environ.pop("KHAOSAT_ADMIN_TOKEN")


def _b49b(c, conn, dsn, data, h, ka, kb, kc, ra, rb, rc, tp, q1):
    """B49b: link tron (vong mo sau cung), vong theo token, chon mot hoac ca hai nha may.
    Luc vao: A, B mo; C da dong; tp la bai vong A (factory 'TMS' kieu cu)."""
    def moi(k=None, **kw):
        body = dict({"name": "Người B49b", "job_title": "Line Leader", "level": "Staff", "factories": ["TMS"],
                     "lang": "vi"}, **kw)
        if k is not None:
            body["k"] = k
        return c.post("/nguoi-tra-loi", json=body)

    def tl(token, qid, value, **kw):
        return c.post("/tra-loi", json=dict({"token": token, "question_id": qid, "item": "", "value": value}, **kw))

    def o_factory(token):
        return q1("SELECT factory FROM khaosat.respondent WHERE token = %s", (token,))[0][0]

    # ---- vong mo sau cung
    r = moi()
    check("B49b khong k: A, B mo -> bai moi vao vong-B (%s %s)" % (r.status_code, r.text[:80]),
          r.status_code == 200 and r.json().get("round") == "vong-B")
    rd, kd = db.mo_vong("vong-D", conn)
    r = moi()
    check("B49b hai vong cung mo -> bai moi vao vong mo sau (vong-D) (%s)" % r.text[:80],
          r.status_code == 200 and r.json().get("round") == "vong-D")
    td = r.json().get("token")
    check("B49b danh-muc khong k -> round_id vong-D", c.get("/danh-muc").json().get("round_id") == rd)
    check("B49b k cu (vong-A) van dung vong-A", moi(k=ka).json().get("round") == "vong-A")
    check("B49b k sai -> 403 detail cu", moi(k=ka + "zz").status_code == 403 and
          moi(k=ka + "zz").json().get("detail") != "chua mo vong")
    check("B49b k cua vong da dong -> 403", moi(k=kc).status_code == 403)
    check("B49b token vong A lam tiep sau khi mo vong moi (POST) -> 200",
          tl(tp, "A4-MAN-HINH", 3).status_code == 200)
    g = c.get("/tra-loi", params={"token": tp})
    check("B49b token vong A lam tiep (GET) -> 200, co cau vua luu",
          g.status_code == 200 and any(a["question_id"] == "A4-MAN-HINH" for a in g.json()["answers"]))
    check("B49b bai vong A van thuoc vong A", q1("SELECT round_id FROM khaosat.respondent WHERE token = %s",
                                                 (tp,))[0][0] == ra)
    check("B49b token vong D -> 200", tl(td, "A3-THOI-GIAN-1-CAU", "lt1").status_code == 200)

    # ---- nha may
    r = moi(factories=["TMS", "DJVN"])
    t2 = r.json().get("token") if r.status_code == 200 else None
    check("B49b factories [TMS, DJVN] -> 200, luu 'TMS,DJVN' (%s)" % r.status_code,
          r.status_code == 200 and o_factory(t2) == "TMS,DJVN")
    g = c.get("/tra-loi", params={"token": t2}).json()
    check("B49b GET tra-loi factories list + factory chuoi (%s)" % g.get("factories"),
          g.get("factories") == ["TMS", "DJVN"] and g.get("factory") == "TMS,DJVN")
    r = moi(factories=["DJVN", "TMS"])
    check("B49b factories [DJVN, TMS] -> luu cung thu tu YAML 'TMS,DJVN'",
          r.status_code == 200 and o_factory(r.json()["token"]) == "TMS,DJVN")
    r = moi(factories=["DJVN"])
    check("B49b factories [DJVN] -> 'DJVN'", r.status_code == 200 and o_factory(r.json()["token"]) == "DJVN" and
          c.get("/tra-loi", params={"token": r.json()["token"]}).json().get("factories") == ["DJVN"])
    for bad in ([], ["HN"], ["TMS", "TMS"], ["TMS", "DJVN", "TMS"], ["TMS", "DJVN", "HN"], [5], "TMS", ["TMS\x00"],
                None):
        r = moi(factories=bad)
        check("B49b factories %r -> 422 (%s)" % (bad, r.status_code), r.status_code == 422)
    n0 = q1("SELECT count(*) FROM khaosat.respondent")[0][0]
    moi(factories=[])
    check("B49b factories [] khong tao bai", q1("SELECT count(*) FROM khaosat.respondent")[0][0] == n0)
    r = c.post("/nguoi-tra-loi", json={"name": "Ban cu", "job_title": "Line Leader", "level": "Staff",
                                       "factory": "TMS", "lang": "vi"})
    check("B49b factory 'TMS' kieu cu -> 200, luu 'TMS'", r.status_code == 200 and o_factory(r.json()["token"]) == "TMS")
    r = c.post("/nguoi-tra-loi", json={"k": ka, "name": "Ban cu k", "job_title": "Line Leader", "level": "Staff",
                                       "factory": "DJVN", "lang": "vi"})
    check("B49b ban cu k + factory -> 200 vong-A", r.status_code == 200 and r.json().get("round") == "vong-A")
    check("B49b factory 'HN' kieu cu -> 422", moi(factories=None, factory="HN").status_code == 422)
    r = moi(factories=["DJVN"], factory="HN")
    check("B49b co factories thi bo qua factory", r.status_code == 200 and o_factory(r.json()["token"]) == "DJVN")
    tcu = db.them_nguoi(conn, rd, "Hang cu", "Line Leader", "Staff", "DJVN", "vi")
    check("B49b hang cu 'DJVN' -> GET factories ['DJVN'], product mac dinh chat_ai",
          c.get("/tra-loi", params={"token": tcu}).json().get("factories") == ["DJVN"]
          and c.get("/tra-loi", params={"token": tcu}).json().get("product") == "chat_ai")

    # ---- CSV / JSON co o nhieu nha may
    rec = list(csv.DictReader(io.StringIO(c.get("/xuat.csv", headers=h).content.decode("utf-8-sig"), newline="")))
    check("B49b CSV co o 'TMS,DJVN', khong them dau '",
          any(x["factory"] == "TMS,DJVN" for x in rec) and not any(x["factory"].startswith("'") for x in rec))
    check("B49b CSV van du cot (o co dau phay duoc dat ngoac)", all(None not in x for x in rec))
    jr = c.get("/xuat.json", headers=h).json()["rows"]
    check("B49b JSON co factory 'TMS,DJVN'", any(x["factory"] == "TMS,DJVN" for x in jr))
    check("B49b xuat.csv khong header -> 401", c.get("/xuat.csv").status_code == 401)
    check("B49b xuat.json sai token -> 403", c.get("/xuat.json", headers={"Authorization": "Bearer sai"})
          .status_code == 403)

    # ---- gioi han tan suat van chay voi link tron
    c2 = TestClient(api.tao_app(data=data, dsn=dsn, rate_limit=2))
    st = [c2.get("/danh-muc").status_code for _ in range(3)]
    check("B49b rate_limit=2: danh-muc khong k lan 3 -> 429 (%s)" % st, st == [200, 200, 429])

    # ---- khong con vong mo
    for rid in (ra, rb, rd):
        db.dong_vong(rid, conn)
    r = c.get("/danh-muc")
    check("B49b khong vong mo: danh-muc -> 403 detail 'chua mo vong' (%s %s)" % (r.status_code, r.text[:80]),
          r.status_code == 403 and r.json().get("detail") == "chua mo vong")
    r = c.get("/cau-hoi", params={"job_title": "Line Leader", "level": "Staff"})
    check("B49b khong vong mo: cau-hoi -> 403 chua mo vong", r.status_code == 403 and
          r.json().get("detail") == "chua mo vong")
    r = moi()
    check("B49b khong vong mo: nguoi moi -> 403 chua mo vong", r.status_code == 403 and
          r.json().get("detail") == "chua mo vong")
    r = c.get("/danh-muc", params={"k": ka})
    check("B49b khong vong mo, k vong da dong -> 403 detail link sai", r.status_code == 403 and
          r.json().get("detail") != "chua mo vong")
    check("B49b vong A da dong: token A -> 403", tl(tp, "A5-LECH-SO", "n0").status_code == 403)
    check("B49b vong A da dong: GET token A -> 403", c.get("/tra-loi", params={"token": tp}).status_code == 403)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan B — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env()

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
