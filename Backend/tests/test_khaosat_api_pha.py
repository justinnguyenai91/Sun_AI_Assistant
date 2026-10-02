# -*- coding: utf-8 -*-
"""B45 — ca PHA cua tester cho API khao sat (Khaosat/api.py, Khaosat/db.py).

A. Khong Docker: che() khong che nham so luong / ma lenh; che du SDT dang hay go; CSV mo lai dung so ban ghi.
B. Docker: container tam sun_test_<hex> (image sun-postgres, KHONG -p, noi IP bridge), tao schema khaosat:
   SQL injection qua job_title / question_id / text / k / token / name; unicode la trong name (emoji, RTL,
   zero-width, surrogate le); NUL trong k / token / question_id; body thieu truong / sai kieu / khong phai JSON;
   request ~1 MB; vong dong giua chung; hai nguoi trung ten; thoi gian 404 token dung dang vs rac; CSV so ban ghi
   khi text co dau phay / ngoac kep / xuong dong; B50: doi B1 / B2 sau khi da tra loi B6 (xoa day chuyen,
   khong dung toi nguoi khac, 422 khong xoa gi, luu lai y het khong xoa gi; B50c: B2 phai du min(3, so muc B1)).
   finally `docker rm -f -v` dung ten container da tao.
   B49b: factories rac (chu thuong, khoang trang, dau phay, null, dict, trung, NUL, surrogate, 100k) -> 422/413;
   dong vong moi nhat -> link tron lui ve vong con mo.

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
PRODUCT = "chat_ai"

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
_qn = api.chuan_bi(next(q for q in DATA["questions"] if q["id"] == "D2-YEU-TO-TIN"))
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
# B50: moi kieu v2 nhan gia tri rac -> ValueError (422), khong TypeError (500)
_RAC = ([{"a": 1}], [["x"]], {"a": 1}, [None], 1e308, -1e308, [1, 1.0], "", None, True, float("nan"), [True])
# B50c: them B6 (multi lap), C5 / D3 (multi co exclusive), C9 (show_if) — v3 khong con C1 rank fixed / D1 scale
for _qid in ("A1-PHUT-NGAY", "A3-THOI-GIAN-1-CAU", "B1-CAU-CAN", "B2-TOP3", "B6-TRA-LOI", "C5-HINH-THUC-NGUON",
             "C9-LOAI-CANH-BAO", "D3-LO-NGAI", "D4-GOP-Y"):
    _qq = api.chuan_bi(next(q for q in DATA["questions"] if q["id"] == _qid))
    for _v in _RAC:
        if _qid == "D4-GOP-Y" and _v == "":
            continue  # D4 khong bat buoc: "" la cau tra loi hop le
        try:
            api.kiem_gia_tri(_qq, _v, {"SX-01"})
            _ok = False
        except ValueError:
            _ok = True
        except Exception as e:  # noqa: BLE001
            _ok = False
            print("   kiem_gia_tri(%s, %r) nem %s" % (_qid, _v, type(e).__name__))
        check("B50 %s gia tri rac %r -> ValueError" % (_qid, _v), _ok)


# ---------------------------------------------------------------------------- A2. vong 2 (tester)
# ten_hop_le: ky tu Hangul "trong" (U+3164 HANGUL FILLER, U+115F/U+1160) va U+2800 BRAILLE BLANK la chu (Lo/So), khong
# phai Cf, nhung hien thi trong — Kakao/Zalo hay dung de dat "ten trong". Phai coi nhu name rong.
for _nm in ["\u3164", "\u115f\u1160", "\u2800", "\u3164 \u3164", " \u3164\u200b "]:
    check("v2 ten_hop_le(%r) -> None (chi ky tu trong)" % _nm, api.ten_hop_le(_nm) is None)
# ten hop le co ky tu Hangul filler xen giua ten that van giu
check("v2 ten_hop_le('Kim Min') giu nguyen", api.ten_hop_le("Kim Min") == "Kim Min")
check("v2 ten_hop_le chi U+202E + khoang trang -> None", api.ten_hop_le(" \u202e \u202d ") is None)
check("v2 ten_hop_le 200 ky tu + 5 U+202E -> giu 200", api.ten_hop_le("a" * 200 + "\u202e" * 5) == "a" * 200)
check("v2 ten_hop_le 201 ky tu -> None", api.ten_hop_le("a" * 201) is None)
# che(): SDT go bang chu so toan chieu (IME Han/Nhat) van la SDT
for _raw in ["\uff10\uff19\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18",
             "\uff0b\uff18\uff14\uff19\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18"]:
    _o = db.che(_raw)
    check("v2 che phai che SDT toan chieu %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o)
# che(): NNBSP U+202F, ky tu dao chieu chen giua so, SDT dinh chu
for _raw in ["0912\u202f345\u202f678", "\u202e0912345678", "091\u202e2345678", "SDT0912345678.", "(84) 912 345 678"]:
    _o = db.che(_raw)
    check("v2 che phai che %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o and "912" not in _o)
# che(): khong che nham tien / ngay ranh gioi / ma lenh
for _raw in ["84.000.000.000", "1.084.000.000.000 dong", "31/12/2026-01/01/2027", "PO-20261231-0001",
             "-84.000.000.000", "SL -1.200.000", "84,000,000,000"]:
    _o = db.che(_raw)
    check("v2 che khong che nham %r (ra %r)" % (_raw, _o), _o == _raw)


# ---------------------------------------------------------------------------- A3. vong 3 (tester)
# Ten co ky tu trong + chu that -> nhan va giu nguyen (khong bi bo filler khi luu)
for _nm, _ky in [("\u3164\uae40", "\u3164\uae40"), ("\uae40\u3164", "\uae40\u3164"), (" \u3164\uae40 ", "\u3164\uae40"),
                 ("\u2800A", "\u2800A"), ("Kim\u3164Min", "Kim\u3164Min")]:
    check("v3 ten_hop_le(%r) -> %r (ra %r)" % (_nm, _ky, api.ten_hop_le(_nm)), api.ten_hop_le(_nm) == _ky)
for _nm in ["\u3000", "\u3164\u3000\u2800", "\uffa0\u200b\u115f"]:
    check("v3 ten_hop_le(%r) -> None" % _nm, api.ten_hop_le(_nm) is None)
# GHI NHAN: chu so toan chieu trong text duoc luu thanh ASCII (chap nhan)
_o = db.che("s\u1ed1 l\u01b0\u1ee3ng \uff11\uff10\uff10\uff10 c\u00e1i")
check("v3 che 'so luong \uff11\uff10\uff10\uff10 cai' -> '1000' ASCII, khong che (ra %r)" % _o,
      _o == "s\u1ed1 l\u01b0\u1ee3ng 1000 c\u00e1i")
_o = db.che("ng\u00e0y \uff13\uff11/\uff11\uff12/\uff12\uff10\uff12\uff16")
check("v3 che ngay toan chieu 31/12/2026 khong bi che (ra %r)" % _o, "[so-dien-thoai]" not in _o)
# SDT toan chieu co dau noi toan chieu (IME Han o che do toan chieu go ca '－', '．', '（）')
for _raw in ["\uff10\uff11\uff10\uff0d\uff11\uff12\uff13\uff14\uff0d\uff15\uff16\uff17\uff18",
             "\uff10\uff19\uff11\uff12\uff0e\uff13\uff14\uff15\uff0e\uff16\uff17\uff18",
             "\uff08\uff10\uff12\uff18\uff09\uff13\uff18\uff12\uff13\uff14\uff15\uff16\uff17",
             "\uff10\uff19\uff11\uff12\u3000\uff13\uff14\uff15\u3000\uff16\uff17\uff18"]:
    _o = db.che(_raw)
    check("v3 che phai che SDT toan chieu co dau noi %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o)
_o = db.che("kim\uff20dongjin.com")
check("v3 che phai che email co '\uff20' toan chieu (ra %r)" % _o, "dongjin" not in _o)


# ---------------------------------------------------------------------------- A4. B45c vong 1 (tester)
# SDT co dau cach ASCII / email toan chieu ca '@' lan '.' ten mien -> phai che
for _raw in ["010 1234 5678", "\uff10\uff11\uff10\uff0d\uff11\uff12\uff13\uff14\uff0d\uff15\uff16\uff17\uff18",
             "\uff08\uff10\uff11\uff10\uff09\uff11\uff12\uff13\uff14\uff0d\uff15\uff16\uff17\uff18"]:
    _o = db.che(_raw)
    check("v4 che phai che %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o and "1234" not in _o)
for _raw in ["kim\uff20dongjin\uff0ecom", "kim\uff0elee\uff20dongjin\uff0eco\uff0ekr", "kim@dongjin\uff0ecom"]:
    _o = db.che(_raw)
    check("v4 che phai che email toan chieu %r (ra %r)" % (_raw, _o), _o == "[email]")
# SDT noi bang gach Unicode (Word/PDF/IME tu doi '-' thanh U+2010/2011/2013/2212) -> phai che
for _raw in ["\uff10\uff11\uff10\u2010\uff11\uff12\uff13\uff14\u2010\uff15\uff16\uff17\uff18",
             "010\u20101234\u20105678", "010\u20111234\u20115678", "010\u20131234\u20135678",
             "010\u22121234\u22125678"]:
    _o = db.che(_raw)
    check("v4 che phai che SDT gach Unicode %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o and "1234" not in _o)
# Khong che nham: khoang ngay / ma lenh noi bang gach Unicode, tien toan chieu co dau phay
for _raw, _ky in [("31/12/2026\u201301/01/2027", "31/12/2026\u201301/01/2027"),
                  ("PO\u201020261231\u20100001", "PO\u201020261231\u20100001"),
                  ("\uff11\uff12\uff0c\uff10\uff10\uff10 \u0111\u1ed3ng", "12\uff0c000 \u0111\u1ed3ng")]:
    _o = db.che(_raw)
    check("v4 che khong che nham %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" not in _o and "[email]" not in _o)

# ---------------------------------------------------------------------------- A5. B45c vong 2 (tester)
# Khong che nham so luong / tien / ngay / ma lenh noi bang gach Unicode hoac cham giua
for _raw in ["S\u1ea3n l\u01b0\u1ee3ng 1.200.000 c\u00e1i, l\u1ed7i 3\u20135%",
             "Doanh thu 84.000.000.000 \u0111\u1ed3ng",
             "Ng\u00e0y 31\u201312\u20132025 \u0111\u1ebfn 01\u201301\u20132026",
             "N\u0103m 2024\u20132025 t\u0103ng 12,5%",
             "Ca 06:00\u201314:00", "Nhi\u1ec7t \u22125 \u0111\u1ebfn 30",
             "Gi\u00e1 150.000 VND \u00b7 20 c\u00e1i",
             "\u0110\u01a1n 20251231\u22120101", "lot DJVN1\u2011240101\u20110005",
             "PO\u201420250101\u2014001 giao 2.500 pcs"]:
    _o = db.che(_raw)
    check("v5 che khong che nham %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" not in _o)
# SDT VN / Han pho bien voi gach Unicode, cham giua
for _raw in ["0912\u2011345\u2011678", "g\u1ecdi 0912\u2013345\u2013678 nh\u00e9", "010\u00b71234\u00b75678",
             "010\u30fb1234\u30fb5678", "+82 10\u20131234\u20135678", "02\u2013123\u20134567",
             "(028) 3823\u20134567", "+84 912 345 678"]:
    _o = db.che(_raw)
    check("v5 che phai che %r (ra %r)" % (_raw, _o), "[so-dien-thoai]" in _o and "345" not in _o and "1234" not in _o
          and "4567" not in _o)


# ---------------------------------------------------------------------------- B49b (tester doc lap 28/09), khong Docker
import logging  # noqa: E402

_f = api.BoQueryLog()
for _path in ("/?k=abcSECRET", "/tra-loi?token=SECRETtok", "/danh-muc?k=abcSECRET&x=1", "/cau-hoi?job_title=a"):
    _rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                             ("1.2.3.4:5", "GET", _path, "1.1", 200), None)
    _f.filter(_rec)
    check("T7 access log bo query %r -> %r" % (_path, _rec.getMessage()),
          "SECRET" not in _rec.getMessage() and "?" not in _rec.getMessage())
check("T7 BoQueryLog gan tren uvicorn.access",
      any(isinstance(x, api.BoQueryLog) for x in logging.getLogger("uvicorn.access").filters))
# B50 (§0: v1 hoi IT/MES Admin 6 cau GD, ho cham "Khong can" ca 6): IT/MES Admin duoi Director chi thay IT-01..06,
# cap Director them GD; 25 man hinh / 394 s moi cap (v3)
_IT = ["IT-0%d" % i for i in range(1, 7)]
_GD = ["GD-0%d" % i for i in range(1, 7)]
for _lv in [x["id"] for x in DATA["meta"]["levels"]]:
    _m = [x["id"] for x in ch.items_for(DATA, "IT/MES Admin", _lv)]
    _cnt = ch.count_for("IT/MES Admin", _lv, PRODUCT, DATA)
    check("T8 IT/MES Admin/%s: 25 cau / 394 s (%s), B1 %s" % (_lv, _cnt, _m),
          _cnt == (25, 394) and _m == (_IT + _GD if _lv == "Director" else _IT))
# Chuc vu khac (tru Plant Manager — GD la nhom cua chinh ho) KHONG thay GD duoi cap Director
for _t in [x["id"] for x in DATA["meta"]["job_titles"] if x["id"] != "Plant Manager"]:
    for _lv in ("Staff", "Supervisor", "Manager"):
        _m = [x["id"] for x in ch.items_for(DATA, _t, _lv)]
        check("T8 %s/%s khong thay GD" % (_t, _lv), _m and not any(m.startswith("GD-") for m in _m))
    check("T8 %s/Director thay du 6 GD" % _t, set(_GD) <= {x["id"] for x in ch.items_for(DATA, _t, "Director")})
# id nha may trong YAML khong chua dau phay (neu co, "TMS,DJVN" tach sai)
check("T4 id nha may khong chua ','", all("," not in x["id"] for x in DATA["meta"]["factories"])
      and len(DATA["meta"]["factories"]) == 2)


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
    # B49b: /tra-loi bo qua k (vong theo token) -> SQLi o k khong toi DB
    check("SQLi k (tra-loi, k bo qua) -> 200", tl(tok, "A3-THOI-GIAN-1-CAU", "lt1", k="' OR '1'='1").status_code == 200)
    check("SQLi k (nguoi) -> 403", moi(k="' OR '1'='1").status_code == 403)
    check("SQLi k (cau-hoi) -> 403", c.get("/cau-hoi", params={"k": "' OR 1=1 --", "job_title": "Line Leader",
                                                               "level": "Staff"}).status_code == 403)
    check("SQLi token -> 404", tl("' OR 1=1 --", "A3-THOI-GIAN-1-CAU", "lt1").status_code == 404)
    na = n_ans()
    txt = "'); DELETE FROM khaosat.answer; --"
    r = tl(tok, "D4-GOP-Y", txt)
    check("SQLi text -> 200 luu nguyen van", r.status_code == 200 and q1(
        "SELECT value_text FROM khaosat.answer WHERE question_id = 'D4-GOP-Y'")[0][0] == txt)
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
    r = tl(tok, "D4-GOP-Y", "a‮b‭c")
    check("text bo ky tu dao chieu khi luu", r.status_code == 200 and q1(
        "SELECT a.value_text FROM khaosat.answer a JOIN khaosat.respondent p ON p.id = a.respondent_id "
        "WHERE p.token = %s AND a.question_id = 'D4-GOP-Y'", (tok,))[0][0] == "abc")
    for nm in ["​​", "​", "﻿", "　", "  "]:
        check("name chi co ky tu vo hinh %r -> 422 (nhu name rong)" % nm, moi(name=nm).status_code == 422)
    # surrogate le: JSON hop le nhung Postgres UTF-8 khong nhan
    body = json.dumps(dict(base, name="\\ud800X")).replace("\\\\ud800", "\\ud800")
    r = raw_post("/nguoi-tra-loi", body)
    check("name surrogate le -> 422 (khong 500) (%s)" % r.status_code, r.status_code == 422)
    body = json.dumps({"k": ka, "token": tok, "question_id": "D4-GOP-Y", "item": "", "value": "a\\udfffb"}) \
        .replace("\\\\udfff", "\\udfff")
    r = raw_post("/tra-loi", body)
    check("text surrogate le -> 422 (khong 500) (%s)" % r.status_code, r.status_code == 422)

    # ---- NUL o cac truong chuoi
    _st = tl(tok, "A3-THOI-GIAN-1-CAU", "lt1", k=ka + "\x00").status_code
    check("B49b k co NUL (tra-loi, k bo qua) -> 200 khong 500 (%s)" % _st, _st == 200)
    rr = c.get("/cau-hoi", params={"k": "a\x00b", "job_title": "Line Leader", "level": "Staff"})
    check("k co NUL (cau-hoi) -> 403 khong 500 (%s)" % rr.status_code, rr.status_code == 403)
    rr = moi(k="\x00")
    check("k co NUL (nguoi) -> 403 khong 500 (%s)" % rr.status_code, rr.status_code == 403)
    check("token co NUL -> 404", tl(tok[:-1] + "\x00", "A3-THOI-GIAN-1-CAU", "lt1").status_code == 404)
    check("question_id co NUL -> 422", tl(tok, "K2-SX-01\x00", "rat_can").status_code == 422)
    check("item co NUL -> 422", tl(tok, "A3-THOI-GIAN-1-CAU", "lt1", item="\x00").status_code == 422)
    check("name co NUL giua -> 422", moi(name="a\x00b").status_code == 422)

    # ---- body thieu truong / sai kieu / khong phai JSON
    # B49b: khong k = vong mo sau cung -> {} la thieu truong (422); tra-loi khong token -> 404
    check("B49b body {} nguoi -> 422", c.post("/nguoi-tra-loi", json={}).status_code == 422)
    check("B49b body {} tra-loi -> 404", c.post("/tra-loi", json={}).status_code == 404)
    check("body khong phai JSON -> 422", raw_post("/tra-loi", "abc").status_code == 422)
    check("body JSON la mang -> 422", raw_post("/tra-loi", "[]").status_code == 422)
    check("body rong -> 422", raw_post("/nguoi-tra-loi", "").status_code == 422)
    check("name la so -> 422", moi(name=123).status_code == 422)
    check("k la list -> 422", moi(k=[ka]).status_code == 422)
    check("job_title null -> 422", moi(job_title=None).status_code == 422)
    check("question_id la so -> 422", tl(tok, 5, "rat_can").status_code == 422)
    check("token la dict -> 422", tl({"a": 1}, "A3-THOI-GIAN-1-CAU", "lt1").status_code == 422)
    check("value dict o choice -> 422", tl(tok, "A3-THOI-GIAN-1-CAU", {"x": 1}).status_code == 422)
    check("value list chua dict o pick_list -> 422", tl(tok, "B1-CAU-CAN", [{"a": 1}]).status_code == 422)
    check("value float o cau khong co -> 422", tl(tok, "K4-KHONG-CO", 3.5).status_code == 422)
    check("truong thua trong body -> van xu ly", c.post("/tra-loi", json={
        "k": ka, "token": tok, "question_id": "A3-THOI-GIAN-1-CAU", "item": "", "value": "lt1", "admin": True})
        .status_code == 200)

    # ---- request ~1 MB: vong 2 (dieu phoi) gioi han body 64 KB -> 413 truoc khi parse
    big = "x" * (1 << 20)
    check("text 1 MB -> 413", tl(tok, "D4-GOP-Y", big).status_code == 413)
    check("name 1 MB -> 413", moi(name=big).status_code == 413)
    check("k 1 MB -> 413", tl(tok, "A3-THOI-GIAN-1-CAU", "lt1", k=big).status_code == 413)
    check("question_id 1 MB -> 413", tl(tok, big, "rat_can").status_code == 413)
    check("multi list 100k phan tu -> 413", tl(tok, "D2-YEU-TO-TIN", ["link_mes"] * 100000).status_code == 413)
    check("pick_list list 100k -> 413", tl(tok, "B1-CAU-CAN", ["SX-01"] * 100000).status_code == 413)
    check("text 2001 ky tu (duoi 64 KB) -> 422", tl(tok, "D4-GOP-Y", "x" * 2001).status_code == 422)
    check("multi list 200 phan tu (duoi 64 KB) -> 422", tl(tok, "D2-YEU-TO-TIN", ["link_mes"] * 200).status_code
          == 422)
    check("B50c exclusive lap 200 lan [khong_can]*200 -> 422 (trung)", tl(tok, "C5-HINH-THUC-NGUON",
                                                                       ["khong_can"] * 200).status_code == 422)

    # body chunked khong Content-Length -> dem byte, van 413
    def _chunks():
        yield b'{"k": "' + ka.encode() + b'", "name": "'
        for _ in range(80):
            yield b"x" * 1024
        yield b'"}'
    r = c.post("/nguoi-tra-loi", content=_chunks(), headers={"Content-Type": "application/json"})
    check("body chunked > 64 KB -> 413 (%s)" % r.status_code, r.status_code == 413)
    check("text 2000 ky tu 4 byte (emoji) -> 200", tl(tok, "D4-GOP-Y", "😀" * 2000).status_code == 200)

    # ---- vong dong giua chung
    tz = moi(k=kz).json()["token"]
    check("vong-dong: tra loi truoc khi dong -> 200", tl(tz, "A3-THOI-GIAN-1-CAU", "lt1", k=kz).status_code == 200)
    db.dong_vong(rz, conn)
    check("vong-dong: tra loi sau khi dong -> 403", tl(tz, "A5-LECH-SO", "n0", k=kz).status_code == 403)
    check("vong-dong: sua cau cu sau khi dong -> 403, gia tri cu giu",
          tl(tz, "A3-THOI-GIAN-1-CAU", "p1_5", k=kz).status_code == 403 and q1(
              "SELECT a.value_text FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = a.respondent_id "
              "WHERE r.token = %s", (tz,)) == [("lt1",)])
    check("vong-dong: dung k vong mo + token vong dong -> 403", tl(tz, "A5-LECH-SO", "n0", k=ka).status_code == 403)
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
    tl(t1, "A3-THOI-GIAN-1-CAU", "lt1")
    tl(t2, "A3-THOI-GIAN-1-CAU", "p1_5")
    g1 = c.get("/tra-loi", params={"k": ka, "token": t1}).json()["answers"]
    g2 = c.get("/tra-loi", params={"k": ka, "token": t2}).json()["answers"]
    check("trung ten: bai tach rieng", [a["value"] for a in g1] == ["lt1"] and
          [a["value"] for a in g2] == ["p1_5"])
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
    check("CSV API: text la -> 200", tl(tt, "D4-GOP-Y", 'a, "b"\r\nc,\rd""').status_code == 200)
    rc_ = c.get("/xuat.csv", headers=h)
    rec = list(csv.DictReader(io.StringIO(rc_.content.decode("utf-8-sig"), newline="")))
    n_db = q1("SELECT (SELECT count(*) FROM khaosat.answer) + (SELECT count(*) FROM khaosat.respondent r WHERE NOT "
              "EXISTS (SELECT 1 FROM khaosat.answer a WHERE a.respondent_id = r.id))")[0][0]
    check("CSV API: so ban ghi = DB (%d / %d)" % (len(rec), n_db), len(rec) == n_db)
    check("CSV API: ten va text doc lai nguyen van", any(r["name"] == 'Lê, "Văn"\nC' and
                                                         r["value_text"] == 'a, "b"\r\nc,\rd""' for r in rec))
    check("CSV API: moi ban ghi du cot", all(None not in r and len(r) == len(db.XUAT_COT) + 2 for r in rec))

    # ---- B50 xoa day chuyen: doi B2 sau khi da tra loi B6 -> muc bi bo khoi top khong duoc o lai
    tk = moi(name="Top3").json()["token"]

    def bai(t):
        return {(a["question_id"], a["item"]): a["value"]
                for a in c.get("/tra-loi", params={"k": ka, "token": t}).json()["answers"]}

    def lap(t, qid="B6-TRA-LOI"):
        return sorted(i for (q, i) in bai(t) if q == qid)

    tl(tk, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03", "SX-04", "SX-05"])
    tl(tk, "B2-TOP3", ["SX-01", "SX-02", "SX-03"])
    check("top: B6 item SX-01 -> 200", tl(tk, "B6-TRA-LOI", ["chi_so"], item="SX-01").status_code == 200)
    tl(tk, "B2-TOP3", ["SX-02", "SX-03", "SX-04"])
    check("top doi: B6 item SX-01 (da bo khoi top) khong con trong bai (con %s)" % lap(tk), "SX-01" not in lap(tk))
    # doi top giu lai muc cu -> o B6 cua muc do con
    check("B50 top doi: SX-02 van trong top -> B6 SX-02 con",
          tl(tk, "B6-TRA-LOI", ["bieu_do"], item="SX-02").status_code == 200 and
          tl(tk, "B2-TOP3", ["SX-02", "SX-05", "SX-01"]).status_code == 200 and lap(tk) == ["SX-02"])
    # B50c rank.min: B1 co 5 -> B2 phai du 3; 2 muc -> 422 va khong xoa gi
    r = tl(tk, "B2-TOP3", ["SX-02", "SX-05"])
    check("B50c B2 2 muc khi B1 co 5 -> 422, B2 / B6 giu (%s)" % r.status_code, r.status_code == 422
          and bai(tk).get(("B2-TOP3", "")) == ["SX-02", "SX-05", "SX-01"] and lap(tk) == ["SX-02"])
    # luu lai y het -> khong xoa gi (B2 lan B1)
    check("B50 luu lai B2 y het -> B6 giu",
          tl(tk, "B2-TOP3", ["SX-02", "SX-05", "SX-01"]).status_code == 200 and lap(tk) == ["SX-02"])
    check("B50 luu lai B1 y het -> B2, B6 giu",
          tl(tk, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03", "SX-04", "SX-05"]).status_code == 200
          and bai(tk).get(("B2-TOP3", "")) == ["SX-02", "SX-05", "SX-01"] and lap(tk) == ["SX-02"])
    check("B50 B1 doi thu tu, cung tap -> B2 giu",
          tl(tk, "B1-CAU-CAN", ["SX-05", "SX-04", "SX-03", "SX-02", "SX-01"]).status_code == 200
          and bai(tk).get(("B2-TOP3", "")) == ["SX-02", "SX-05", "SX-01"])
    # doi cua nguoi A khong dung toi nguoi B
    tb = moi(name="Top3-B").json()["token"]
    tl(tb, "B1-CAU-CAN", ["SX-01", "SX-02"])
    tl(tb, "B2-TOP3", ["SX-01", "SX-02"])
    tl(tb, "B6-TRA-LOI", ["chi_so"], item="SX-01")
    tl(tk, "B2-TOP3", ["SX-03", "SX-04", "SX-05"])
    check("B50 doi B2 cua A khong xoa B6 cua B (B con %s)" % lap(tb), lap(tb) == ["SX-01"])
    check("B50 A doi sang 3 muc khac -> B6 cua A rong (%s)" % lap(tk), lap(tk) == [])
    # B2 / B1 sai (422) khong duoc xoa gi
    tl(tb, "B6-TRA-LOI", ["de_xuat"], item="SX-02")
    r = tl(tb, "B2-TOP3", ["SX-99"])
    check("B50 B2 sai -> 422 va B3 cu giu nguyen (%s, %s)" % (r.status_code, lap(tb)),
          r.status_code == 422 and lap(tb) == ["SX-01", "SX-02"])
    r = tl(tb, "B1-CAU-CAN", ["SX-01", "GD-01"])
    check("B50 B1 sai (muc vai tro khac) -> 422 va B2 / B3 giu (%s)" % r.status_code,
          r.status_code == 422 and bai(tb).get(("B2-TOP3", "")) == ["SX-01", "SX-02"] and lap(tb) == ["SX-01", "SX-02"])
    # cac cau khac (khong phu thuoc) khong bi xoa khi doi B1 / B2
    tl(tb, "D4-GOP-Y", "giu toi")
    tl(tb, "C5-HINH-THUC-NGUON", ["khong_can"])
    tl(tb, "C8-CANH-BAO", "rat_can")
    tl(tb, "C9-LOAI-CANH-BAO", ["loi_tang"])
    tl(tb, "B1-CAU-CAN", [])
    check("B50 B1 rong -> B2, B6 xoa; D4, C5, C9 (show_if, nguon khac) con",
          ("B2-TOP3", "") not in bai(tb) and lap(tb) == [] and ("D4-GOP-Y", "") in bai(tb)
          and bai(tb).get(("C5-HINH-THUC-NGUON", "")) == ["khong_can"]
          and bai(tb).get(("C9-LOAI-CANH-BAO", "")) == ["loi_tang"])
    check("B50 B6 item rac (dict / SQLi) -> 422", tl(tk, "B6-TRA-LOI", ["chi_so"], item="' OR 1=1 --").status_code
          == 422)
    # B50c show_if: C8 gui rac (422) khong xoa C9; C9 item khac "" -> 422; doi C8 sang khong_can -> xoa C9
    check("B50c C8 rac -> 422, C9 giu", tl(tb, "C8-CANH-BAO", ["rat_can"]).status_code == 422
          and ("C9-LOAI-CANH-BAO", "") in bai(tb))
    check("B50c C9 co item -> 422", tl(tb, "C9-LOAI-CANH-BAO", ["loi_tang"], item="x").status_code == 422)
    check("B50c C8 khong_can -> C9 xoa, C5 / D4 giu", tl(tb, "C8-CANH-BAO", "khong_can").status_code == 200
          and ("C9-LOAI-CANH-BAO", "") not in bai(tb) and ("C5-HINH-THUC-NGUON", "") in bai(tb))

    # ten chi ky tu Hangul/Braille trong -> 422 nhu name rong
    for nm in ["\u3164", "\u3164\u3164\u3164", "\u2800"]:
        r = moi(name=nm)
        check("v2 name chi ky tu trong %r -> 422 (%s)" % (nm, r.status_code), r.status_code == 422)
    # U+202E + SDT trong ten -> bo dao chieu va che
    r = moi(name="\u202e0912345678")
    check("v2 name U+202E+SDT -> luu '[so-dien-thoai]'", r.status_code == 200 and q1(
        "SELECT name FROM khaosat.respondent WHERE token = %s", (r.json()["token"],))[0][0] == "[so-dien-thoai]")
    # NUL o lang/factory/level/job_title -> 422
    for f in ("lang", "factory", "level", "job_title"):
        r = moi(**{f: "vi\x00"})
        check("v2 %s co NUL -> 422 (%s)" % (f, r.status_code), r.status_code == 422)
    # surrogate le trong khoa dict / phan tu list cua value -> 422 khong 500
    body = json.dumps({"k": ka, "token": tok, "question_id": "A3-THOI-GIAN-1-CAU", "item": "", "value": {"@@": 1}}) \
        .replace("@@", "\\ud800")
    r = raw_post("/tra-loi", body)
    check("v2 value dict khoa surrogate -> 422 (%s)" % r.status_code, r.status_code == 422)
    body = json.dumps({"k": ka, "token": tok, "question_id": "D2-YEU-TO-TIN", "item": "", "value": ["@@"]}) \
        .replace("@@", "\\udc00")
    r = raw_post("/tra-loi", body)
    check("v2 value list phan tu surrogate -> 422 (%s)" % r.status_code, r.status_code == 422)
    body = json.dumps(dict(base, k="@@")).replace("@@", "\\ud800")
    r = raw_post("/nguoi-tra-loi", body)
    check("v2 k surrogate -> 422 hoac 403 (%s)" % r.status_code, r.status_code in (403, 422))
    # query GET co %-escape UTF-8 hong / NUL -> khong 500
    r = c.get("/cau-hoi?k=%ED%A0%80&job_title=Line+Leader&level=Staff")
    check("v2 GET cau-hoi k UTF-8 hong -> 403 (%s)" % r.status_code, r.status_code == 403)
    r = c.get("/tra-loi?k=%s&token=%%ED%%A0%%80" % ka)
    check("v2 GET tra-loi token UTF-8 hong -> 404 (%s)" % r.status_code, r.status_code == 404)
    r = c.get("/tra-loi?k=%s&token=%%00" % ka)
    check("v2 GET tra-loi token NUL -> 404 (%s)" % r.status_code, r.status_code == 404)
    r = c.get("/cau-hoi", params={"k": ka, "job_title": "Line Leader", "level": "Staff", "lang": "vi\x00"})
    check("v2 GET cau-hoi lang NUL -> 422 (%s)" % r.status_code, r.status_code == 422)
    # ranh gioi body: dung 64 KB -> khong 413; 64 KB + 1 -> 413
    def _pad(nbytes):
        head = json.dumps({"k": ka, "token": tok, "question_id": "A3-THOI-GIAN-1-CAU", "item": "", "value": "lt1"})
        return (head[:-1] + " " * (nbytes - len(head)) + "}").encode("utf-8")
    b0 = _pad(api.MAX_BODY)
    r = c.post("/tra-loi", content=b0, headers={"Content-Type": "application/json"})
    check("v2 body dung %d byte -> 200 (%s)" % (len(b0), r.status_code), len(b0) == api.MAX_BODY and r.status_code == 200)
    b1 = _pad(api.MAX_BODY + 1)
    r = c.post("/tra-loi", content=b1, headers={"Content-Type": "application/json"})
    check("v2 body %d byte -> 413 (%s)" % (len(b1), r.status_code), r.status_code == 413)
    # chunked dung nguong -> khong 413
    def _ch(nbytes):
        b = _pad(nbytes)
        for i in range(0, len(b), 4096):
            yield b[i:i + 4096]
    r = c.post("/tra-loi", content=_ch(api.MAX_BODY), headers={"Content-Type": "application/json"})
    check("v2 chunked dung 64 KB -> 200 (%s)" % r.status_code, r.status_code == 200)
    r = c.post("/tra-loi", content=_ch(api.MAX_BODY + 1), headers={"Content-Type": "application/json"})
    check("v2 chunked 64 KB + 1 -> 413 (%s)" % r.status_code, r.status_code == 413)
    # GET khong bi middleware lam hong
    check("v2 GET /health sau middleware -> 200", c.get("/health").status_code == 200)
    # 422 handler: loc so nguyen (chi so list) van render duoc
    r = raw_post("/tra-loi", json.dumps({"k": ka, "token": tok, "question_id": ["a", "b"]}))
    check("v2 422 loc la list -> 422 JSON (%s)" % r.status_code, r.status_code == 422 and "detail" in r.json())
    # ================================================================ vong 3 (tester)
    r = moi(name="\u3164\uae40")
    check("v3 name '\u3164\uae40' -> 200 va luu nguyen (%s)" % r.status_code, r.status_code == 200 and q1(
        "SELECT name FROM khaosat.respondent WHERE token = %s", (r.json()["token"],))[0][0] == "\u3164\uae40")
    r = moi(name="\uffa0\u115f\u1160")
    check("v3 name chi U+FFA0/U+115F/U+1160 -> 422 (%s)" % r.status_code, r.status_code == 422)

    # ================================================================ B49b: link tron + nhieu nha may
    b2 = dict({k: v for k, v in base.items() if k not in ("k", "factory")}, factories=["TMS"])

    def moi2(**kw):
        return c.post("/nguoi-tra-loi", json=dict(b2, **kw))

    n0 = q1("SELECT count(*) FROM khaosat.respondent")[0][0]
    for bad in (["tms"], [" TMS"], ["TMS,DJVN"], ["TMS", "DJVN,"], [None], [{"a": 1}], [["TMS"]], {"TMS": 1}, 1,
                ["TMS"] * 3, ["TMS\x00"], [""]):
        r = moi2(factories=bad)
        check("B49b pha factories %r -> 422 (%s)" % (bad, r.status_code), r.status_code == 422)
    check("B49b pha factories sai khong tao bai", q1("SELECT count(*) FROM khaosat.respondent")[0][0] == n0)
    check("B49b pha factories 100k phan tu -> 413", moi2(factories=["TMS"] * 100000).status_code == 413)
    body = json.dumps(dict(b2, factories=["@@"])).replace("@@", "\\ud800")
    r = raw_post("/nguoi-tra-loi", body)
    check("B49b pha factories surrogate le -> 422 khong 500 (%s)" % r.status_code, r.status_code == 422)
    r = moi2(factories=["DJVN", "TMS"])
    check("B49b pha khong k -> vong-A (vong mo duy nhat), 'TMS,DJVN'", r.status_code == 200 and
          r.json().get("round") == "vong-A" and q1("SELECT factory FROM khaosat.respondent WHERE token = %s",
                                                   (r.json()["token"],))[0][0] == "TMS,DJVN")
    check("B49b pha k chi khoang trang -> 403 (khong coi la link tron)", moi2(k=" ").status_code == 403)
    check("B49b pha GET tra-loi khong token -> 404", c.get("/tra-loi").status_code == 404)
    # mo vong moi roi dong -> link tron lui ve vong con mo (A), khong ket o vong da dong
    re_, ke = db.mo_vong("vong-E", conn)
    check("B49b pha mo vong-E -> danh-muc khong k = E", c.get("/danh-muc").json().get("round_id") == re_)
    te = moi2().json()["token"]
    check("B49b pha token vong A lam tiep trong luc E mo", tl(tok, "A5-LECH-SO", "n0", k="").status_code == 200)
    db.dong_vong(re_, conn)
    check("B49b pha dong E -> danh-muc khong k lui ve A", c.get("/danh-muc").json().get("round_id") == ra)
    check("B49b pha dong E -> token E 403", tl(te, "A3-THOI-GIAN-1-CAU", "lt1").status_code == 403)
    check("B49b pha dong E -> k cua E 403", c.get("/danh-muc", params={"k": ke}).status_code == 403)
    # ================================================================ B49b (tester doc lap 28/09)
    os.environ["KHAOSAT_ADMIN_TOKEN"] = adm2 = secrets.token_urlsafe(16)
    hq = {"Authorization": "Bearer " + adm2}
    # --- T1 hai vong cung mo: opened_at trung -> id lon hon; vong hen gio (opened_at tuong lai) khong tinh;
    #     vong closed_at o tuong lai van tinh la mo
    q1("INSERT INTO khaosat.round (name, link_key, opened_at) VALUES ('t-trung1', 'kt1', '2026-01-01T00:00:00Z'),"
       " ('t-trung2', 'kt2', '2026-01-01T00:00:00Z') RETURNING id")
    q1("INSERT INTO khaosat.round (name, link_key, opened_at) VALUES ('t-hen', 'kth', now() + interval '1 day')"
       " RETURNING id")
    r = c.get("/danh-muc")
    check("T1 co vong-A mo sau (opened_at moi hon) -> link tron = vong-A (%s)" % r.json().get("round"),
          r.status_code == 200 and r.json().get("round_id") == ra)
    check("T1 vong hen gio -> k cua no 403", c.get("/danh-muc", params={"k": "kth"}).status_code == 403)
    q1("UPDATE khaosat.round SET opened_at = '2026-01-01T00:00:00Z' WHERE id = %s RETURNING id", (ra,))
    q1("INSERT INTO khaosat.round (name, link_key, opened_at, closed_at) VALUES ('t-trung3', 'kt3', "
       "'2026-01-01T00:00:00Z', now() + interval '1 hour') RETURNING id")
    r = c.get("/danh-muc")
    check("T1 opened_at trung -> id lon nhat (t-trung3, closed_at tuong lai van mo) (%s)" % r.json().get("round"),
          r.json().get("round") == "t-trung3")
    rt = moi2(factories=["DJVN"])
    check("T1 nguoi link tron vao t-trung3", rt.status_code == 200 and rt.json().get("round") == "t-trung3")
    t3 = rt.json()["token"]
    check("T1 link cu k=kt1 van vao dung vong t-trung1", c.get("/danh-muc", params={"k": "kt1"}).json().get("round")
          == "t-trung1")
    r = moi2(k=ka, factories=["TMS"])
    check("T1 link cu ?k= vong-A van tao bai o vong-A", r.status_code == 200 and r.json().get("round") == "vong-A")
    tA = r.json()["token"]
    # --- T3 token vong cu khi da mo vong moi: k gui kem (cua vong khac / vong dong / rac) bi bo qua
    check("T3 token vong-A + k cua vong khac -> 200",
          tl(tA, "A3-THOI-GIAN-1-CAU", "lt1", k="kt3").status_code == 200)
    check("T3 token vong-A + k vong da dong -> 200 (k bo qua)",
          tl(tA, "A5-LECH-SO", "n0", k=kz).status_code == 200)
    g = c.get("/tra-loi", params={"token": tA, "k": "kt3"})
    check("T3 GET bai vong-A kem k vong khac -> dung bai, factories ['TMS']",
          g.status_code == 200 and g.json().get("factories") == ["TMS"] and g.json().get("factory") == "TMS"
          and len(g.json().get("answers")) == 2)
    # --- T4 factories
    n0 = q1("SELECT count(*) FROM khaosat.respondent")[0][0]
    for bad in ([], ["Tms"], ["DJVN", "TMS", "TMS"], ["TMS", "DJVN", "HN"], "TMS", "TMS,DJVN", True, 0.5,
                ["tms", "djvn"]):
        r = moi2(factories=bad)
        check("T4 factories %r -> 422 (%s)" % (bad, r.status_code), r.status_code == 422)
    for bad in ("", "tms", "HN", "TMS ", " TMS"):
        r = c.post("/nguoi-tra-loi", json=dict({k2: v for k2, v in b2.items() if k2 != "factories"}, factory=bad))
        check("T4 factory cu %r -> 422 (%s)" % (bad, r.status_code), r.status_code == 422)
    r = c.post("/nguoi-tra-loi", json={k2: v for k2, v in b2.items() if k2 != "factories"})
    check("T4 thieu ca factories lan factory -> 422 (%s)" % r.status_code, r.status_code == 422)
    check("T4 ca sai khong tao bai", q1("SELECT count(*) FROM khaosat.respondent")[0][0] == n0)
    r = c.post("/nguoi-tra-loi", json=dict({k2: v for k2, v in b2.items() if k2 != "factories"}, factories=None,
                                           factory="DJVN"))
    check("T4 factories null + factory 'DJVN' (ban cu) -> 200 luu 'DJVN'", r.status_code == 200 and q1(
        "SELECT factory FROM khaosat.respondent WHERE token = %s", (r.json()["token"],))[0][0] == "DJVN")
    r = moi2(factories=["DJVN"], factory="rac")
    check("T4 co factories thi bo qua factory rac -> 200 'DJVN'", r.status_code == 200 and q1(
        "SELECT factory FROM khaosat.respondent WHERE token = %s", (r.json()["token"],))[0][0] == "DJVN")
    r = moi2(factories=[], factory="TMS")
    check("T4 factories [] khong lui ve factory -> 422 (%s)" % r.status_code, r.status_code == 422)
    tb = moi2(factories=["DJVN", "TMS"], name="=HYPERLINK(1)").json()["token"]
    g = c.get("/tra-loi", params={"token": tb}).json()
    check("T4 GET bai ca hai -> factories ['TMS','DJVN'], factory 'TMS,DJVN'",
          g.get("factories") == ["TMS", "DJVN"] and g.get("factory") == "TMS,DJVN")
    tl(tb, "D4-GOP-Y", "-1, +2, =3")
    # --- T5 CSV: 'TMS,DJVN' mot o; ten / text bat dau bang cong thuc co ' dau; admin 401/403
    rc = c.get("/xuat.csv", headers=hq)
    check("T5 xuat.csv admin -> 200", rc.status_code == 200)
    rec = list(csv.DictReader(io.StringIO(rc.content.decode("utf-8-sig"), newline="")))
    mine = [x for x in rec if x["name"].endswith("=HYPERLINK(1)")]
    check("T5 CSV co dong cua bai ca hai nha may", bool(mine))
    check("T5 CSV factory 'TMS,DJVN' la MOT o (khong tach cot)", all(x["factory"] == "TMS,DJVN" for x in mine)
          and all(len(x) == len(rec[0]) and None not in x for x in rec))
    check("T5 CSV ten cong thuc co ' dau", all(x["name"] == "'=HYPERLINK(1)" for x in mine))
    check("T5 CSV text '-1, +2, =3' co ' dau", any(x["value_text"] == "'-1, +2, =3" for x in mine))
    js = c.get("/xuat.json", headers=hq).json()
    check("T5 xuat.json factory nguyen 'TMS,DJVN'", any(x["factory"] == "TMS,DJVN" for x in js["rows"]))
    check("T5 xuat.csv khong header -> 401", c.get("/xuat.csv").status_code == 401)
    check("T5 xuat.json token sai -> 403", c.get("/xuat.json", headers={"Authorization": "Bearer x"}).status_code == 403)
    check("T5 xuat.csv 'Bearer ' rong -> 401", c.get("/xuat.csv", headers={"Authorization": "Bearer "}).status_code == 401)
    check("T5 CSV khong co cot token", "token" not in rec[0])
    # --- T6 gioi han tan suat khi khong co k (app rieng, 3/phut)
    c3 = TestClient(api.tao_app(data=copy.deepcopy(DATA), dsn=dsn, rate_limit=3), raise_server_exceptions=False)
    ss = [c3.get("/danh-muc").status_code for _ in range(4)]
    check("T6 /danh-muc khong k: 3 lan 200, lan 4 429 (%s)" % ss, ss == [200, 200, 200, 429])
    ss = [c3.get("/cau-hoi", params=({"k": ka} if i % 2 else {}) | {"job_title": "Line Leader", "level": "Staff"})
          .status_code for i in range(4)]
    check("T6 /cau-hoi xen k / khong k chung mot dem (%s)" % ss, ss == [200, 200, 200, 429])
    ss = [c3.post("/nguoi-tra-loi", json=b2).status_code for _ in range(4)]
    check("T6 POST nguoi khong k lan 4 -> 429 (%s)" % ss, ss[:3] == [200, 200, 200] and ss[3] == 429)
    # --- T2 khong con vong nao mo (dong tat ca trong DB tam)
    q1("UPDATE khaosat.round SET closed_at = now() WHERE closed_at IS NULL OR closed_at > now() RETURNING id")
    r = c.get("/danh-muc")
    check("T2 khong vong mo -> /danh-muc 403 'chua mo vong' (%s %s)" % (r.status_code, r.text[:60]),
          r.status_code == 403 and r.json().get("detail") == "chua mo vong")
    check("T2 /cau-hoi khong k -> 403", c.get("/cau-hoi", params={"job_title": "Line Leader", "level": "Staff"})
          .status_code == 403)
    n1 = q1("SELECT count(*) FROM khaosat.respondent")[0][0]
    r = moi2()
    check("T2 POST nguoi khong k -> 403 'chua mo vong', khong tao bai", r.status_code == 403 and r.json().get(
        "detail") == "chua mo vong" and q1("SELECT count(*) FROM khaosat.respondent")[0][0] == n1)
    r = moi2(k=ka)
    check("T2 k cu vong da dong -> 403 detail khac 'chua mo vong'", r.status_code == 403
          and r.json().get("detail") != "chua mo vong")
    check("T2 token cu -> POST 403", tl(t3, "A3-THOI-GIAN-1-CAU", "lt1").status_code == 403)
    check("T2 token cu -> GET 403", c.get("/tra-loi", params={"token": t3}).status_code == 403)
    check("T2 xuat van chay khi moi vong dong", c.get("/xuat.json", headers=hq).status_code == 200)
    check("T2 /health van 200", c.get("/health").status_code == 200)
    os.environ.pop("KHAOSAT_ADMIN_TOKEN", None)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan B — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env()

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
