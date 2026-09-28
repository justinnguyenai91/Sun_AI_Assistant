# -*- coding: utf-8 -*-
"""B45 — API khao sat Khaosat/api.py + Khaosat/db.py.

A. Khong Docker: loc cau theo job_title x level (GD, K2-TOP3), thu tu khoi 2 -> 1 -> 4, nhan dung ngon ngu,
   kiem gia tri tung type, che email/SDT, CSV (BOM, cong thuc, xuong dong), YAML loi -> khong khoi dong,
   quyen quan tri 401/403/503, vuot tan suat 429 (env KHAOSAT_RATE_LIMIT=3), DB chua cau hinh -> 503.
B. Docker: container tam sun_test_<hex> (image sun-postgres, KHONG publish cong — noi thang IP bridge lay tu
   docker inspect), tao schema khaosat, chay API qua fastapi.testclient: autosave idempotent (ca 2 luong song song),
   link_key sai/thieu/vong khac/vong dong -> 403, token la -> 404, ca pha 422, xuat CSV/JSON, khong cot email/phone.
   Khong dung sun_postgres that; finally `docker rm -f -v` dung ten container da tao.
   B49b: link tron (khong k) -> vong mo sau cung; khong vong mo -> 403 "chua mo vong"; /tra-loi theo token (k bo
   qua); factories 1-2 nha may luu "TMS,DJVN" theo thu tu YAML, ban cu factory chuoi van nhan; CSV/JSON; 429.

Chay: python tests/test_khaosat_api.py (tu thu muc Backend).
"""
import copy
import csv
import io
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
PRODUCT = "chatbox_ai"
YORDER = [q["id"] for q in DATA["questions"]]


def ds(t, lv, lang="vi", data=DATA):
    return ch.danh_sach(data, t, lv, PRODUCT, lang)


def thu_tu_dung(lst, yorder=YORDER):
    blocks = [q["block"] for q in lst]
    ok_khoi = blocks == sorted(blocks, key=ch.THU_TU_KHOI.index)
    ok_yaml = all([q["id"] for q in lst if q["block"] == b] ==
                  [i for i in yorder if i in {q["id"] for q in lst if q["block"] == b}] for b in set(blocks))
    return ok_khoi and ok_yaml


# ============================================================================ A. khong Docker
_ll = ds("Line Leader", "Staff")
check("Line Leader/Staff khong thay cau GD-xx", not any((q["source"] or "").startswith("GD-") for q in _ll))
check("Line Leader/Staff thay SX-01..12", sum(1 for q in _ll if (q["source"] or "").startswith("SX-")) == 12)
_lld = ds("Line Leader", "Director")
check("Line Leader/Director thay du 6 cau GD", sorted(q["source"] for q in _lld if q["source"])
      == ["GD-0%d" % i for i in range(1, 7)])
# B49b (chu SP 28/09): IT/MES Admin moi cap thay GD -> co K2-TOP3
check("IT/MES Admin/Staff co K2-TOP3 + 6 GD", "K2-TOP3" in [q["id"] for q in ds("IT/MES Admin", "Staff")]
      and sum(1 for q in ds("IT/MES Admin", "Staff") if (q["source"] or "").startswith("GD-")) == 6)
check("IT/MES Admin/Director co K2-TOP3 (roles_director *)", "K2-TOP3" in [q["id"] for q in ds("IT/MES Admin",
                                                                                               "Director")])
for _t in [x["id"] for x in DATA["meta"]["job_titles"]]:
    for _lv in [x["id"] for x in DATA["meta"]["levels"]]:
        _l = ds(_t, _lv)
        check("%s/%s: thu tu khoi 2->1->4, trong khoi giu thu tu YAML" % (_t, _lv), thu_tu_dung(_l))
        check("%s/%s: danh_sach cung tap voi questions_for" % (_t, _lv),
              [q["id"] for q in _l] and sorted(q["id"] for q in _l)
              == sorted(q["id"] for q in ch.questions_for(DATA, _t, _lv, PRODUCT)))
check("Line Leader/Staff: khoi dau la 2, cuoi la 4", _ll[0]["block"] == 2 and _ll[-1]["block"] == 4)
_ko = {q["id"]: q for q in ds("Line Leader", "Staff", "ko")}
_src = {q["id"]: q for q in DATA["questions"]}
check("nhan tieng Han dung cau", all(q["text"] == _src[i]["ko"] for i, q in _ko.items()))
_n3 = _ko["K2-SX-01"]["options"]
check("need3 lay options tu meta, nhan ko (%s)" % _n3,
      [o["id"] for o in _n3] == ["rat_can", "co_thi_tot", "khong_can"] and _n3[0]["label"] == "꼭 필요함")
_kc = _ko["K1-CACH-LAY"]
check("K1-CACH-LAY kem repeat_for/multi/required", _kc["repeat_for"] == "top3" and _kc["multi"] is True
      and _kc["required"] is True and len(_kc["options"]) == 5)
check("K2-TOP3 kem options_from", _ko["K2-TOP3"]["options_from"] == "need3_da_hien")
check("K4-GOP-Y required false", _ko["K4-GOP-Y"]["required"] is False)
check("en: nhan tieng Anh", ds("Line Leader", "Staff", "en")[0]["text"] == _src[_ll[0]["id"]]["en"])
# B44b(1): loi dan need3 di kem tung cau need3, dung ngon ngu; cau khac None
_PR = DATA["meta"]["answer_types"]["need3"]["prompt"]
for _lg in ch.LANGS:
    _l = ds("Line Leader", "Director", _lg)
    check("prompt need3 %s = meta (%s)" % (_lg, _PR[_lg]),
          all(q["prompt"] == _PR[_lg] for q in _l if q["type"] == "need3") and any(q["type"] == "need3" for q in _l))
    check("prompt cau khac need3 %s = None" % _lg, all(q["prompt"] is None for q in _l if q["type"] != "need3"))
check("prompt vi dung chu", _ll[0]["prompt"] == "Anh/chị có cần hỏi Sun câu này không?")


def q_(qid, **kw):
    q = dict(_src.get(qid) or {"id": qid})
    q.update(kw)
    t = q.get("type")
    need3 = {o["id"] for o in DATA["meta"]["answer_types"]["need3"]["options"]}
    q["_opts"] = need3 if t == "need3" else {o["id"] for o in q.get("options") or []}
    return q


def loi_gt(q, v, need3=frozenset()):
    return raises(lambda: api.kiem_gia_tri(q, v, set(need3)), ValueError)


_s5 = q_("K4-X", type="scale5")
check("scale5 0 -> loi", loi_gt(_s5, 0))
check("scale5 6 -> loi", loi_gt(_s5, 6))
check("scale5 true -> loi (bool la int)", loi_gt(_s5, True))
check("scale5 '3' -> loi", loi_gt(_s5, "3"))
check("scale5 3 -> (3, None)", api.kiem_gia_tri(_s5, 3, set()) == (3, None))
check("need3 lua chon la -> loi", loi_gt(q_("K2-SX-01"), "can_lam"))
check("need3 rat_can dat", api.kiem_gia_tri(q_("K2-SX-01"), "rat_can", set()) == (None, "rat_can"))
check("choice don gui list -> loi", loi_gt(q_("K1-THOI-GIAN"), ["duoi_15p"]))
check("multi lua chon la -> loi", loi_gt(q_("K4-AI-LAM"), ["tra_so", "xyz"]))
check("multi trung -> loi", loi_gt(q_("K4-AI-LAM"), ["tra_so", "tra_so"]))
check("multi rong -> loi", loi_gt(q_("K4-AI-LAM"), []))
check("multi dat -> chuoi noi phay", api.kiem_gia_tri(q_("K4-AI-LAM"), ["tra_so", "vi_sao"], set())
      == (None, "tra_so,vi_sao"))
_N = {"K2-SX-01", "K2-SX-02", "K2-SX-03", "K2-SX-04"}
check("pick3 chon 4 -> loi", loi_gt(q_("K2-TOP3"), sorted(_N), _N))
check("pick3 cau chua hien -> loi", loi_gt(q_("K2-TOP3"), ["K2-SX-01", "K2-GD-01"], _N))
check("pick3 trung -> loi", loi_gt(q_("K2-TOP3"), ["K2-SX-01", "K2-SX-01"], _N))
check("pick3 dat", api.kiem_gia_tri(q_("K2-TOP3"), ["K2-SX-01", "K2-SX-03"], set(_N))
      == (None, "K2-SX-01,K2-SX-03"))
check("text 2001 ky tu -> loi", loi_gt(q_("K4-GOP-Y"), "a" * 2001))
check("text 2000 ky tu dat", api.kiem_gia_tri(q_("K4-GOP-Y"), "a" * 2000, set()) == (None, "a" * 2000))
check("text co NUL -> loi", loi_gt(q_("K4-GOP-Y"), "a\x00b"))
check("text khong phai chuoi -> loi", loi_gt(q_("K4-GOP-Y"), 5))
check("text rong o cau khong bat buoc dat", api.kiem_gia_tri(q_("K4-GOP-Y"), "", set()) == (None, ""))
check("doc lai pick3 thanh list", api.doc_gia_tri(q_("K2-TOP3"), None, "K2-SX-01,K2-SX-03")
      == ["K2-SX-01", "K2-SX-03"])
check("doc lai scale5 thanh int", api.doc_gia_tri(_s5, 4, None) == 4)

# che email / SDT (chu SP: khong luu)
for _raw, _want in [("goi 0912 345 678 nhe", "goi [so-dien-thoai] nhe"),
                    ("0912.345.678", "[so-dien-thoai]"),
                    ("+84 912 345 678", "[so-dien-thoai]"),
                    ("sdt 010-1234-5678", "sdt [so-dien-thoai]"),
                    ("+82 10-1234-5678", "[so-dien-thoai]"),
                    ("mail a.b@dongjin.vn nhe", "mail [email] nhe"),
                    ("ngay 2026-09-28 duoc 1.200.000 cai", "ngay 2026-09-28 duoc 1.200.000 cai"),
                    ("15-30 phut, 150 cai", "15-30 phut, 150 cai")]:
    check("che(%r) = %r (ra %r)" % (_raw, _want, db.che(_raw)), db.che(_raw) == _want)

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

# YAML loi -> khong khoi dong
_bad = copy.deepcopy(DATA)
del _bad["questions"][0]["ko"]
check("YAML thieu ko -> tao_app nem", raises(lambda: api.tao_app(data=_bad, rate_limit=5), RuntimeError))
check("rate_limit 0 -> nem", raises(lambda: api.tao_app(data=DATA, rate_limit=0), RuntimeError))
os.environ["KHAOSAT_RATE_LIMIT"] = "ba"
check("KHAOSAT_RATE_LIMIT khong phai so -> nem", raises(lambda: api.tao_app(data=DATA)))
os.environ.pop("KHAOSAT_RATE_LIMIT")
check("app mac dinh (YAML that) nap duoc", api.app is not None)

# quyen quan tri + DB chua cau hinh + tan suat (khong can DB: kiem truoc khi noi)
_c = TestClient(api.tao_app(data=DATA, rate_limit=1000))
check("/health 200", _c.get("/health").json().get("ok") is True)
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
    import psycopg2  # noqa: F401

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

    ra, ka = db.mo_vong("vong-A", conn)
    rb, kb = db.mo_vong("vong-B", conn)
    rc, kc = db.mo_vong("vong-C", conn)
    check("link_key khac nhau, du dai", len({ka, kb, kc}) == 3 and min(map(len, (ka, kb, kc))) >= 30)

    data = copy.deepcopy(DATA)
    data["questions"].append({"id": "K4-THU-DIEM", "block": 4, "product": PRODUCT, "type": "scale5", "roles": ["*"],
                              "levels": ["Staff", "Supervisor", "Manager", "Director"], "vi": "Thử điểm",
                              "en": "Test score", "ko": "테스트 점수", "ko_draft": True})
    check("du lieu thu (them 1 cau scale5) van validate", ch.validate(data) == [])
    app = api.tao_app(data=data, dsn=dsn, rate_limit=100000)
    c = TestClient(app)

    # ---- /danh-muc (B46 man 1)
    # B49b: link tron (khong k) -> vong mo sau cung (vong-C)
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
    check("danh-muc nhan ko Line Leader", (dm.get("job_titles") or [{}])[0].get("ko") == "라인 리더")
    _pr = DATA["meta"]["answer_types"]["need3"]["prompt"]
    check("danh-muc need3_prompt du 3 ngon ngu", dm.get("need3_prompt") == {lg: _pr[lg] for lg in ch.LANGS})
    check("danh-muc khong lo link_key / token", ka not in rd.text and "token" not in rd.text)

    # ---- /cau-hoi
    p = {"job_title": "Line Leader", "level": "Staff", "lang": "vi"}
    check("cau-hoi: need3 kem prompt",
          all(q["prompt"] == _pr["vi"] for q in c.get("/cau-hoi", params=dict(p, k=ka)).json()["questions"]
              if q["type"] == "need3"))
    check("B49b cau-hoi thieu k -> 200 (vong mo sau cung)", c.get("/cau-hoi", params=p).status_code == 200)
    check("cau-hoi k sai -> 403", c.get("/cau-hoi", params=dict(p, k="sai" + ka)).status_code == 403)
    r = c.get("/cau-hoi", params=dict(p, k=ka))
    check("cau-hoi k dung -> 200", r.status_code == 200)
    j = r.json()
    check("cau-hoi: khoi 2 -> 1 -> 4", [b["id"] for b in j["blocks"]] == [2, 1, 4] and thu_tu_dung(j["questions"], [q["id"] for q in data["questions"]]))
    check("cau-hoi: Line Leader/Staff khong GD", not any((q["source"] or "").startswith("GD-") for q in j["questions"]))
    check("cau-hoi: so_cau/so_giay", j["so_cau"] == ch.count_for("Line Leader", "Staff", PRODUCT, data)[0] and
          j["so_giay"] > 0)
    jd = c.get("/cau-hoi", params={"k": ka, "job_title": "Line Leader", "level": "Director", "lang": "ko"}).json()
    check("cau-hoi: Line Leader/Director co GD", sum(1 for q in jd["questions"]
                                                    if (q["source"] or "").startswith("GD-")) == 6)
    check("cau-hoi: nhan ko", jd["blocks"][0]["label"] == DATA["meta"]["blocks"][1]["ko"])
    ji = c.get("/cau-hoi", params={"k": ka, "job_title": "IT/MES Admin", "level": "Staff"}).json()
    # du lieu thu co them K4-THU-DIEM (roles *) -> 15 cau YAML + 1
    check("B49b cau-hoi: IT/MES Admin/Staff co K2-TOP3, so_cau 16 = 15 + K4-THU-DIEM (%s)" % ji.get("so_cau"),
          "K2-TOP3" in [q["id"] for q in ji["questions"]] and ji.get("so_cau") == 16
          == ch.count_for("IT/MES Admin", "Staff", PRODUCT, data)[0])
    for bad in ({"job_title": "CEO"}, {"level": "Boss"}, {"lang": "fr"}, {"product": "xyz"}, {"job_title": ""}):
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
                {"name": "a" * 201}):
        check("nguoi %s -> 422" % bad, moi(ka, **bad).status_code == 422)
    rp = moi(ka, name="Nguyễn Văn A 0912 345 678")
    check("nguoi dat -> token", rp.status_code == 200 and uuid.UUID(rp.json()["token"]) and
          rp.json()["round"] == "vong-A")
    tp = rp.json()["token"]
    tq = moi(ka, name="김철수", job_title="Line Leader", level="Director", factory="DJVN", lang="ko").json()["token"]
    tb = moi(kb, name="B").json()["token"]
    tc = moi(kc, name="C").json()["token"]
    check("ten da che SDT khi luu", q1("SELECT name FROM khaosat.respondent WHERE token = %s", (tp,))[0][0]
          == "Nguyễn Văn A [so-dien-thoai]")

    # ---- /tra-loi
    def tl(token, qid, value, item="", k=ka):
        return c.post("/tra-loi", json={"k": k, "token": token, "question_id": qid, "item": item, "value": value})

    def dong(token, qid, item=""):
        return q1("SELECT a.value_num, a.value_text FROM khaosat.answer a JOIN khaosat.respondent r "
                  "ON r.id = a.respondent_id WHERE r.token = %s AND a.question_id = %s AND a.item = %s",
                  (token, qid, item))

    r1, r2 = tl(tp, "K2-SX-01", "rat_can"), tl(tp, "K2-SX-01", "rat_can")
    check("gui 2 lan cung gia tri -> 200, 1 dong", r1.status_code == r2.status_code == 200 and
          dong(tp, "K2-SX-01") == [(None, "rat_can")])
    check("lan 2 gia tri khac -> cap nhat", tl(tp, "K2-SX-01", "khong_can").status_code == 200 and
          dong(tp, "K2-SX-01") == [(None, "khong_can")])

    # hai luong song song (va them 6 luong) cung (nguoi, cau, muc) -> van 1 dong
    rao = threading.Barrier(8)
    st = []

    def luong(i):
        cl = TestClient(app)
        rao.wait()
        st.append(cl.post("/tra-loi", json={"k": ka, "token": tp, "question_id": "K2-SX-02", "item": "",
                                            "value": ["rat_can", "khong_can"][i % 2]}).status_code)

    ths = [threading.Thread(target=luong, args=(i,)) for i in range(8)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    check("8 luong song song -> deu 200 (%s), 1 dong" % st, st == [200] * 8 and len(dong(tp, "K2-SX-02")) == 1)
    # them hai ket noi DB thang (khong qua API) chen cung luc
    rid = q1("SELECT id FROM khaosat.respondent WHERE token = %s", (tp,))[0][0]
    b2 = threading.Barrier(2)

    def luong_db(v):
        cn = db.connect(dsn)
        b2.wait()
        db.luu(cn, rid, "K2-SX-03", "", None, v)
        cn.close()

    ths = [threading.Thread(target=luong_db, args=(v,)) for v in ("rat_can", "co_thi_tot")]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    check("2 ket noi DB song song -> 1 dong", len(dong(tp, "K2-SX-03")) == 1)

    # link_key / token
    # B49b: /tra-loi lay vong theo token, k gui kem bi bo qua
    check("B49b tra-loi k sai bi bo qua -> 200", tl(tp, "K2-SX-01", "khong_can", k="sai").status_code == 200)
    check("B49b tra-loi k thieu -> 200", tl(tp, "K2-SX-01", "khong_can", k="").status_code == 200)
    check("B49b tra-loi token vong A + k vong B -> 200 (vong theo token)",
          tl(tp, "K2-SX-01", "khong_can", k=kb).status_code == 200)
    check("tra-loi token ngau nhien -> 404", tl(str(uuid.uuid4()), "K2-SX-01", "rat_can").status_code == 404)
    check("tra-loi token khong phai uuid -> 404", tl("abc'--", "K2-SX-01", "rat_can").status_code == 404)
    db.dong_vong(rc, conn)
    check("vong da dong: tra-loi -> 403", tl(tc, "K2-SX-01", "rat_can", k=kc).status_code == 403)
    check("B49b vong da dong: tra-loi khong k -> 403", tl(tc, "K2-SX-01", "rat_can", k="").status_code == 403)
    check("B49b vong da dong: tra-loi token C + k vong mo -> van 403",
          tl(tc, "K2-SX-01", "rat_can", k=ka).status_code == 403)
    check("vong da dong: cau-hoi -> 403", c.get("/cau-hoi", params=dict(p, k=kc)).status_code == 403)
    check("vong da dong: nguoi moi -> 403", moi(kc).status_code == 403)
    check("vong da dong: GET tra-loi -> 403", c.get("/tra-loi", params={"k": kc, "token": tc}).status_code == 403)
    check("vong da dong: danh-muc -> 403", c.get("/danh-muc", params={"k": kc}).status_code == 403)
    check("vong B van mo", tl(tb, "K2-SX-01", "rat_can", k=kb).status_code == 200)

    # ca pha 422
    check("cau khong thuoc vai tro (GD voi Staff) -> 422", tl(tp, "K2-GD-01", "rat_can").status_code == 422)
    check("cau khong ton tai -> 422", tl(tp, "K9-XX", "rat_can").status_code == 422)
    check("option la -> 422", tl(tp, "K2-SX-04", "can_lam").status_code == 422)
    check("need3 co item -> 422", tl(tp, "K2-SX-04", "rat_can", item="x").status_code == 422)
    check("scale5 0 -> 422", tl(tp, "K4-THU-DIEM", 0).status_code == 422)
    check("scale5 6 -> 422", tl(tp, "K4-THU-DIEM", 6).status_code == 422)
    check("scale5 5 -> 200", tl(tp, "K4-THU-DIEM", 5).status_code == 200 and dong(tp, "K4-THU-DIEM")[0][0] == 5)
    check("text > 2000 -> 422", tl(tp, "K4-GOP-Y", "a" * 2001).status_code == 422)
    check("K1-CACH-LAY truoc khi co top3 -> 422", tl(tp, "K1-CACH-LAY", ["excel"], item="K2-SX-01").status_code == 422)
    top = ["K2-SX-01", "K2-SX-02", "K2-SX-03"]
    check("pick3 chon 4 -> 422", tl(tp, "K2-TOP3", top + ["K2-SX-04"]).status_code == 422)
    check("pick3 cau chua hien (GD) -> 422", tl(tp, "K2-TOP3", ["K2-SX-01", "K2-GD-01"]).status_code == 422)
    check("pick3 dat", tl(tp, "K2-TOP3", top).status_code == 200)
    check("K1-CACH-LAY item ngoai top3 -> 422", tl(tp, "K1-CACH-LAY", ["excel"], item="K2-SX-04").status_code == 422)
    check("K1-CACH-LAY item rong -> 422", tl(tp, "K1-CACH-LAY", ["excel"]).status_code == 422)
    check("K1-CACH-LAY lua chon la -> 422", tl(tp, "K1-CACH-LAY", ["abc"], item="K2-SX-01").status_code == 422)
    check("K1-CACH-LAY item trong top3 -> 200", tl(tp, "K1-CACH-LAY", ["excel", "hoi_nguoi"],
                                                   item="K2-SX-01").status_code == 200)
    check("K1-THOI-GIAN co item -> 422", tl(tp, "K1-THOI-GIAN", "duoi_15p", item="x").status_code == 422)
    check("body thieu value -> 422", tl(tp, "K1-THOI-GIAN", None).status_code == 422)
    check("text che SDT/email khi luu", tl(tp, "K4-GOP-Y", "goi 0912.345.678 hoac a.b@x.com").status_code == 200 and
          dong(tp, "K4-GOP-Y")[0][1] == "goi [so-dien-thoai] hoac [email]")
    check("text cong thuc luu nguyen", tl(tp, "K2-THEM", '=HYPERLINK("http://x","bam")').status_code == 200)
    check("Director: GD-01 dat", tl(tq, "K2-GD-01", "rat_can").status_code == 200)
    check("text xuong dong + Han", tl(tq, "K4-GOP-Y", "dòng 1\n좋아요 2").status_code == 200)

    # ---- GET /tra-loi
    g = c.get("/tra-loi", params={"k": ka, "token": tp})
    gj = g.json()
    qids = {a["question_id"] for a in gj.get("answers", [])}
    check("GET tra-loi 200, chi bai cua P", g.status_code == 200 and "K2-GD-01" not in qids and "K2-TOP3" in qids)
    vals = {(a["question_id"], a["item"]): a["value"] for a in gj["answers"]}
    check("GET tra-loi: gia tri dung dang da gui", vals.get(("K2-TOP3", "")) == top and
          vals.get(("K1-CACH-LAY", "K2-SX-01")) == ["excel", "hoi_nguoi"] and vals.get(("K4-THU-DIEM", "")) == 5
          and vals.get(("K2-SX-01", "")) == "khong_can")
    check("GET tra-loi khong lo token/id", "token" not in gj and "id" not in gj and gj["job_title"] == "Line Leader")
    check("GET tra-loi token ngau nhien -> 404",
          c.get("/tra-loi", params={"k": ka, "token": str(uuid.uuid4())}).status_code == 404)
    check("GET tra-loi token rac -> 404", c.get("/tra-loi", params={"k": ka, "token": "x"}).status_code == 404)
    check("B49b GET tra-loi token vong A + k vong B -> 200 (k bo qua)",
          c.get("/tra-loi", params={"k": kb, "token": tp}).status_code == 200)
    check("B49b GET tra-loi k sai -> 200 (k bo qua)", c.get("/tra-loi", params={"k": "x", "token": tp}).status_code == 200)
    check("B49b GET tra-loi khong k -> 200", c.get("/tra-loi", params={"token": tp}).status_code == 200)
    check("B49b GET tra-loi hang cu factory 'TMS' -> factories ['TMS'], factory 'TMS'",
          gj.get("factories") == ["TMS"] and gj.get("factory") == "TMS")
    gq = c.get("/tra-loi", params={"k": ka, "token": tq}).json()
    check("GET tra-loi cua Q khong co cau cua P", {a["question_id"] for a in gq["answers"]} == {"K2-GD-01",
                                                                                               "K4-GOP-Y"})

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
    check("xuat.csv doc lai dung Viet + Han", any(x["name"] == "Nguyễn Văn A [so-dien-thoai]" for x in rec)
          and any(x["name"] == "김철수" for x in rec))
    check("xuat.csv text xuong dong la 1 ban ghi", sum(1 for x in rec if x["value_text"] == "dòng 1\n좋아요 2") == 1)
    check("xuat.csv cong thuc co ' dau", any(x["value_text"] == "'=HYPERLINK(\"http://x\",\"bam\")" for x in rec))
    check("xuat.csv khong cot token", "token" not in (rec[0].keys() if rec else ["token"]))
    toks = [r[0] for r in q1("SELECT token::text FROM khaosat.respondent")]
    check("xuat.csv khong chua gia tri token nao", not any(t in txt for t in toks))
    check("xuat.csv co cot block/type", rec and "block" in rec[0] and "type" in rec[0])
    check("xuat.csv?round_id=B chi vong B", {x["round_name"] for x in csv.DictReader(io.StringIO(
        c.get("/xuat.csv", params={"round_id": rb}, headers=h).content.decode("utf-8-sig"), newline=""))} == {"vong-B"})
    rj = c.get("/xuat.json", headers=h)
    jj = rj.json()
    check("xuat.json 200, so_dong khop", rj.status_code == 200 and jj["so_dong"] == n_db == len(jj["rows"]))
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
    # token vong A van lam tiep sau khi mo vong D, khong can k
    check("B49b token vong A lam tiep sau khi mo vong moi (POST) -> 200", tl(tp, "K2-SX-05", "rat_can").status_code == 200)
    g = c.get("/tra-loi", params={"token": tp})
    check("B49b token vong A lam tiep (GET) -> 200, co cau vua luu",
          g.status_code == 200 and any(a["question_id"] == "K2-SX-05" for a in g.json()["answers"]))
    check("B49b bai vong A van thuoc vong A", q1("SELECT round_id FROM khaosat.respondent WHERE token = %s",
                                                 (tp,))[0][0] == ra)
    check("B49b token vong D -> 200", tl(td, "K2-SX-01", "rat_can").status_code == 200)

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
        if bad is None:
            # factories null + factory rong -> 422 (khong nha may nao)
            r = moi(factories=None)
        else:
            r = moi(factories=bad)
        check("B49b factories %r -> 422 (%s)" % (bad, r.status_code), r.status_code == 422)
    n0 = q1("SELECT count(*) FROM khaosat.respondent")[0][0]
    moi(factories=[])
    check("B49b factories [] khong tao bai", q1("SELECT count(*) FROM khaosat.respondent")[0][0] == n0)
    # ban build cu: chi gui factory chuoi
    r = c.post("/nguoi-tra-loi", json={"name": "Ban cu", "job_title": "Line Leader", "level": "Staff",
                                       "factory": "TMS", "lang": "vi"})
    check("B49b factory 'TMS' kieu cu -> 200, luu 'TMS'", r.status_code == 200 and o_factory(r.json()["token"]) == "TMS")
    r = c.post("/nguoi-tra-loi", json={"k": ka, "name": "Ban cu k", "job_title": "Line Leader", "level": "Staff",
                                       "factory": "DJVN", "lang": "vi"})
    check("B49b ban cu k + factory -> 200 vong-A", r.status_code == 200 and r.json().get("round") == "vong-A")
    check("B49b factory 'HN' kieu cu -> 422", moi(factories=None, factory="HN").status_code == 422)
    r = moi(factories=["DJVN"], factory="HN")
    check("B49b co factories thi bo qua factory", r.status_code == 200 and o_factory(r.json()["token"]) == "DJVN")
    # hang cu da co trong DB (chi mot nha may) doc ra list mot phan tu
    tcu = db.them_nguoi(conn, rd, "Hang cu", "Line Leader", "Staff", "DJVN", "vi")
    check("B49b hang cu 'DJVN' -> GET factories ['DJVN']",
          c.get("/tra-loi", params={"token": tcu}).json().get("factories") == ["DJVN"])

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
    check("B49b vong A da dong: token A -> 403", tl(tp, "K2-SX-06", "rat_can").status_code == 403)
    check("B49b vong A da dong: GET token A -> 403", c.get("/tra-loi", params={"token": tp}).status_code == 403)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan B — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env()

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
