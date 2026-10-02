# -*- coding: utf-8 -*-
"""B45 / B50 / B50c — API khao sat Khaosat/api.py + Khaosat/db.py, bo cau v3 (hop dong §9 + §12 docs/khao-sat-v2.md).

A. Khong Docker: danh_sach theo job_title x level (muc B1 theo vai tro, GD cho Director), thu tu khoi A -> D, khoa §9,
   kiem gia tri tung type v2 (number / choice / multi / scale / pick_list / rank / text), doc lai dung dang,
   che email/SDT, CSV (BOM, cong thuc, xuong dong), YAML loi -> khong khoi dong, quyen quan tri 401/403/503,
   vuot tan suat 429 (env KHAOSAT_RATE_LIMIT=3), DB chua cau hinh -> 503.
B. Docker: container tam sun_test_<hex> (image sun-postgres, KHONG publish cong — noi thang IP bridge lay tu
   docker inspect), tao schema khaosat, chay API qua fastapi.testclient: danh-muc (products, product_default,
   intro), cau-hoi (25 man hinh / 394 s), nguoi-tra-loi (product), tra-loi tung type + value_num, XOA DAY CHUYEN
   (B1 -> B2 -> B6; C8 -> C9 show_if) trong mot giao dich, autosave idempotent (ca 8 luong song song), link_key sai/thieu/vong khac/
   vong dong -> 403, token la -> 404, ca pha 422, xuat CSV/JSON co product + value_num, khong cot email/phone.
   Khong dung sun_postgres that; finally `docker rm -f -v` dung ten container da tao.
   B49b: link tron (khong k) -> vong mo sau cung; khong vong mo -> 403 "chua mo vong"; /tra-loi theo token (k bo
   qua); factories 1-2 nha may luu "TMS,DJVN" theo thu tu YAML, ban cu factory chuoi van nhan; CSV/JSON; 429.
A2/B. B50b (§10.2): POST /nop (lan dau, goi lai giu thoi diem, token la 404, vong dong 403, "thieu" dung: bo cau
   khong bat buoc, B2 khi B1 rong, B6 khi B2 rong, C9 khi C8 khong can), /tra-loi sau nop 409 (ca khi /nop chen giua — kiem lai sau
   khoa), GET /tra-loi submitted_at, xuat co cot submitted_at, nop / tra-loi song song. A2 chay khong Docker bang DB
   gia trong bo nho (thay ham db.*, tra lai nguyen goc).
A1. B50c (§11.2): /danh-muc tra gioi_thieu vi/en/ko (bo ko_draft), van giu intro; YAML khong co gioi_thieu -> null;
   gioi_thieu sai khuon -> app khong khoi dong (DB gia: chi thay db.connect / db.vong_mo_moi_nhat).
A3. B50c v3 (§12, DB gia trong bo nho): {phut} da thay o /danh-muc (7 phut), /cau-hoi co cap / show_if / exclusive /
   rank min (25 man hinh / 394 s); POST /tra-loi: exclusive dung mot minh, rank.min = min(min, so muc B1), cau
   show_if dang an -> 422, doi C8 lam C9 an -> xoa C9 (va chuoi D6 -> C9 -> C8 tren YAML gia), /nop "thieu" bo C9 an.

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
import time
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
        check("%s/%s: 25 man hinh, 394 s" % (_t, _lv), ch.count_for(_t, _lv, PRODUCT, DATA) == (25, 394))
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
# v3 khong con cau scale (D1 da cat) — luat scale van giu trong API, kiem tren cau gia
_D1 = q_("D9-SCALE", type="scale", min=1, max=5)
for _v in (0, 6, 3.5, "3", True):
    check("scale %r -> loi" % (_v,), loi_gt(_D1, _v))
check("scale 3 -> (3, None)", api.kiem_gia_tri(_D1, 3) == (3, None))
_D2 = q_("D2-YEU-TO-TIN")
check("multi rong -> loi", loi_gt(_D2, []))
check("multi trung -> loi", loi_gt(_D2, ["link_mes", "link_mes"]))
check("multi la -> loi", loi_gt(_D2, ["link_mes", "xyz"]))
check("multi chuoi -> loi", loi_gt(_D2, "link_mes"))
check("multi dat -> JSON", api.kiem_gia_tri(_D2, ["link_mes", "cach_tinh"]) == (None, '["link_mes","cach_tinh"]'))
# B50c: lua chon exclusive phai dung mot minh
_C5, _D3 = q_("C5-HINH-THUC-NGUON"), q_("D3-LO-NGAI")
check("B50c chuan_bi: _excl C5 = {khong_can}, D3 = {khong_lo}, D2 rong",
      (_C5["_excl"], _D3["_excl"], _D2["_excl"]) == ({"khong_can"}, {"khong_lo"}, set()))
check("B50c exclusive mot minh dat", api.kiem_gia_tri(_C5, ["khong_can"]) == (None, '["khong_can"]')
      and api.kiem_gia_tri(_D3, ["khong_lo"]) == (None, '["khong_lo"]'))
check("B50c exclusive + lua chon khac -> loi (ca hai thu tu)", loi_gt(_C5, ["khong_can", "link_mes"])
      and loi_gt(_C5, ["link_mes", "khong_can"]) and loi_gt(_D3, ["sai_so", "khong_lo"]))
check("B50c khong exclusive: chon nhieu van dat", api.kiem_gia_tri(_C5, ["link_mes", "bang_chi_tiet"])[1]
      == '["link_mes","bang_chi_tiet"]')
check("B50c exclusive trung lap [khong_can, khong_can] -> loi trung", loi_gt(_C5, ["khong_can", "khong_can"]))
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
check("rank muc chua chon o B1 -> loi", loi_gt(_B2, ["SX-01", "SX-02", "SX-09"], _S))
check("rank trung -> loi", loi_gt(_B2, ["SX-01", "SX-01", "SX-02"], _S))
check("rank giu thu tu", api.kiem_gia_tri(_B2, ["SX-03", "SX-01", "SX-04"], _S) == (None, '["SX-03","SX-01","SX-04"]'))
# B50c rank.min: hop le khi so muc >= min(min, so lua chon dang co)
check("B50c rank min 3, B1 co 4: 2 muc -> loi, 1 muc -> loi", loi_gt(_B2, ["SX-01", "SX-02"], _S)
      and loi_gt(_B2, ["SX-01"], _S))
check("B50c rank min 3, B1 co 2: 2 muc dat, 1 muc -> loi", api.kiem_gia_tri(_B2, ["SX-02", "SX-01"], {"SX-01", "SX-02"})
      == (None, '["SX-02","SX-01"]') and loi_gt(_B2, ["SX-01"], {"SX-01", "SX-02"}))
check("B50c rank min 3, B1 co 1: 1 muc dat", api.kiem_gia_tri(_B2, ["SX-04"], {"SX-04"}) == (None, '["SX-04"]'))
check("B50c rank khong min: 1 muc dat (nhu v2)", api.kiem_gia_tri(q_("B2-TOP3", min=None), ["SX-01"], _S)[1]
      == '["SX-01"]')
# v3 khong con rank fixed (C1 M1..M7 da bo) — luat van giu, kiem tren cau gia lay lua chon C6
_C1 = q_("C6-THOI-GIAN", type="rank", options_from="fixed", max=3, min=2)
check("rank fixed dat", api.kiem_gia_tri(_C1, ["thang", "hom_nay", "khac"]) == (None, '["thang","hom_nay","khac"]'))
check("rank fixed muc la -> loi", loi_gt(_C1, ["hom_nay", "M8"]))
check("rank fixed khong dung cho_phep", loi_gt(_C1, ["SX-01", "SX-02"], {"SX-01", "SX-02"}))
check("B50c rank fixed min 2 (7 lua chon): 1 muc -> loi", loi_gt(_C1, ["hom_nay"]))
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
check("doc lai list v1 'a,b' van doc", api.doc_gia_tri(_D2, None, "link_mes,khac") == ["link_mes", "khac"])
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


# ============================================================================ A1. B50c /danh-muc gioi_thieu (DB gia)
# Chi thay db.connect / db.vong_mo_moi_nhat (link tron) trong khoi nay, tra lai nguyen goc ngay sau.
def _danh_muc_gia(data, duong="/danh-muc", params=None):
    class _C:
        def close(self):
            pass
    goc = (db.connect, db.vong_mo_moi_nhat)
    db.connect = lambda dsn=None: _C()
    db.vong_mo_moi_nhat = lambda conn: {"id": 5, "name": "chat-v2"}
    try:
        return TestClient(api.tao_app(data=data, rate_limit=1000)).get(duong, params=params)
    finally:
        db.connect, db.vong_mo_moi_nhat = goc


_r = _danh_muc_gia(DATA)
_dm = _r.json() if _r.status_code == 200 else {}
check("B50c danh-muc (DB gia) -> 200 (%s)" % _r.status_code, _r.status_code == 200 and _dm.get("round_id") == 5)
_gt = _dm.get("gioi_thieu") or {}
check("B50c danh-muc gioi_thieu du vi/en/ko, khong ko_draft (%s)" % list(_gt), list(_gt) == ["vi", "en", "ko"])
check("B50c danh-muc gioi_thieu = YAML tung ngon ngu ({phut} -> 7)",
      all(_gt.get(lg) == ch.thay_phut(DATA["meta"]["gioi_thieu"][lg], 7) for lg in ch.LANGS))
# B50c §12.4: so phut tinh tu bo cau (394 s -> 7), khong con {phut} tho lot ra giao dien
check("B50c danh-muc: khong con '{phut}' trong phan hoi", "{phut}" not in _r.text)
check("B50c danh-muc: 'khoảng **7 phút**' / 'about **7 minutes**' / '약 **7분**' o gioi_thieu + intro",
      _gt.get("vi", {}).get("thoi_gian") == "khoảng **7 phút**" and _gt["en"]["thoi_gian"] == "about **7 minutes**"
      and _gt["ko"]["thoi_gian"] == "약 **7분**" and "khoảng **7 phút**" in _dm["intro"]["vi"]
      and "Tổng thời gian: khoảng **7 phút**" == _gt["vi"]["the"][2]["tong_thoi_gian"]
      and _gt["vi"]["cta_chu"].startswith("Khoảng 7 phút"))
check("B50c danh-muc gioi_thieu vi: tieu de + nut + 4 the",
      _gt.get("vi", {}).get("tieu_de") == "Khảo sát về Sun" and _gt["vi"].get("cta_nut") == "Bắt đầu khảo sát"
      and [t["so"] for t in _gt["vi"]["the"]] == ["01", "02", "03", "04"])
check("B50c danh-muc van giu intro cu ({phut} -> 7)",
      _dm.get("intro") == ch.thay_phut({lg: DATA["meta"]["intro"][lg] for lg in ch.LANGS}, 7))
_d0 = copy.deepcopy(DATA)
_d0["meta"]["answer_types"]["text"]["seconds"] = 143
_r0 = _danh_muc_gia(_d0)
check("B50c danh-muc: bo cau dai hon (600 s) -> 10 phut, tu dong",
      _r0.status_code == 200 and _r0.json()["gioi_thieu"]["vi"]["thoi_gian"] == "khoảng **10 phút**")
_d0 = copy.deepcopy(DATA)
del _d0["meta"]["gioi_thieu"]
_r = _danh_muc_gia(_d0)
check("B50c YAML khong co gioi_thieu -> app van chay, gioi_thieu null (%s)" % _r.status_code,
      _r.status_code == 200 and "gioi_thieu" in _r.json() and _r.json()["gioi_thieu"] is None)
_d0 = copy.deepcopy(DATA)
_d0["meta"]["gioi_thieu"]["vi"]["the"][0]["tinh_nang"][0]["icon"] = "kinh_lup"
check("B50c gioi_thieu icon la -> khong khoi dong", raises(lambda: api.tao_app(data=_d0), RuntimeError))


# ============================================================================ A2. B50b /nop khong Docker (DB gia)
# Thay cac ham db.* ma api goi bang ban trong bo nho: kiem luong /nop, 409, "thieu" ngay tai may khong co Docker.
# Luong that (khoa dong, COALESCE, ALTER) kiem o phan B.
check("B50b XUAT_COT co submitted_at sau created_at", "submitted_at" in db.XUAT_COT
      and db.XUAT_COT.index("submitted_at") == db.XUAT_COT.index("created_at") + 1)
_cn = TestClient(api.tao_app(data=DATA, rate_limit=1000))
check("B50b /nop DB chua cau hinh -> 503", _cn.post("/nop", json={"token": "x"}).status_code == 503)
check("B50b /nop body > 64 KB -> 413", _cn.post("/nop", content=b'{"token": "' + b"a" * 70000 + b'"}',
                                                headers={"content-type": "application/json"}).status_code == 413)
check("B50b /nop body khong phai JSON object -> 422", _cn.post("/nop", json=["x"]).status_code == 422)


class _GiaDB:
    """Mot bai trong bo nho. mo = vong con mo; khoa_nop = submitted_at ma giao_dich thay SAU khi khoa (gia lap /nop
    chay chen giua)."""

    def __init__(self, jt="Line Leader", lv="Staff", mo=True):
        self.p = {"id": 7, "round_id": 1, "name": "A", "job_title": jt, "level": lv, "factory": "TMS", "lang": "vi",
                  "product": PRODUCT, "submitted_at": None}
        self.ans = {}
        self.mo = mo
        self.khoa_nop = None
        self.so_lan_nop = 0

    def cai(self):
        import contextlib
        import datetime as _dt
        goc = {k: getattr(db, k) for k in ("connect", "nguoi_theo_token", "vong_theo_id_mo", "nop", "bai_cua",
                                           "giao_dich", "lay", "luu", "xoa")}
        self.goc = goc
        tok = self.tok = str(uuid.uuid4())

        class _C:
            def close(self):
                pass

        def nguoi(conn, token):
            return dict(self.p) if token == tok else None

        def nop(conn, rid):
            self.so_lan_nop += 1
            if self.p["submitted_at"] is None:
                self.p["submitted_at"] = _dt.datetime(2026, 9, 30, 5, 0, self.so_lan_nop, tzinfo=_dt.timezone.utc)
            return self.p["submitted_at"]

        def bai_cua(conn, rid):
            t = _dt.datetime(2026, 9, 30, 4, 0, tzinfo=_dt.timezone.utc)
            return [{"question_id": q, "item": i, "value_num": vn, "value_text": vt, "answered_at": t}
                    for (q, i), (vn, vt) in self.ans.items()]

        @contextlib.contextmanager
        def giao_dich(conn, rid):
            yield {"id": rid, "submitted_at": self.khoa_nop or self.p["submitted_at"]}

        def lay(conn, rid, qid, item=""):
            v = self.ans.get((qid, item))
            return None if v is None else {"value_num": v[0], "value_text": v[1]}

        def luu(conn, rid, qid, item, vn, vt):
            self.ans[(qid, item)] = (vn, vt)
            return _dt.datetime(2026, 9, 30, 4, 30, tzinfo=_dt.timezone.utc)

        db.connect = lambda dsn=None: _C()
        db.nguoi_theo_token = nguoi
        db.vong_theo_id_mo = lambda conn, rid: {"id": rid} if self.mo else None
        db.nop = nop
        db.bai_cua = bai_cua
        db.giao_dich = giao_dich
        db.lay = lay
        db.luu = luu
        def xoa(conn, rid, qids, giu_item=None):
            bo = [k for k in self.ans if k[0] in qids and (giu_item is None or k[1] not in giu_item)]
            for k in bo:
                del self.ans[k]
            return len(bo)

        db.xoa = xoa
        return self

    def go(self):
        for k, v in self.goc.items():
            setattr(db, k, v)

    def dat(self, qid, value, item=""):
        """Luu nhu API (value_text JSON cho list)."""
        if isinstance(value, list):
            self.ans[(qid, item)] = (None, db.list_text(value))
        elif isinstance(value, str):
            self.ans[(qid, item)] = (None, value)
        else:
            self.ans[(qid, item)] = (value, None)


def _du(jt="Line Leader", lv="Staff"):
    """Dap an hop le cho moi cau bat buoc khong phu thuoc (B1 = [] -> B2, B6 bo qua hop le). Lua chon dau: C8 =
    rat_can -> C9 hien, can tra loi (co trong out)."""
    out = {}
    for q in ds(jt, lv):
        t = q["type"]
        if q["repeat_for"] or (t == "rank" and q["options_from"] != ch.FIXED) or not q["required"]:
            continue
        out[q["id"]] = {"number": q["min"], "scale": q["min"], "choice": (q["options"] or [{}])[0].get("id"),
                        "multi": [o["id"] for o in q["options"][:1]], "pick_list": [],
                        "rank": [o["id"] for o in q["options"][:q["max"] or 1]], "text": "x"}[t]
    return out


_BB = [q["id"] for q in ds("Line Leader", "Staff") if q["required"] and not q["repeat_for"]
       and not (q["type"] == "rank" and q["options_from"] != ch.FIXED) and not q["show_if"]]
check("B50b: B1, B5, D4 khong bat buoc theo YAML (thieu tinh dung dua vao day)",
      [q["id"] for q in ds("Line Leader", "Staff") if not q["required"]] == ["B1-CAU-CAN", "B5-THEM", "D4-GOP-Y"])
_g = _GiaDB().cai()
try:
    _ca = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=1000))
    _r = _ca.get("/tra-loi", params={"token": _g.tok})
    check("B50b GET tra-loi chua nop -> submitted_at null", _r.status_code == 200 and "submitted_at" in _r.json()
          and _r.json()["submitted_at"] is None)
    _r = _ca.post("/nop", json={"token": _g.tok})
    _j = _r.json()
    check("B50b nop bai trong -> 200 ok, submitted_at iso (%s)" % _r.text[:120],
          _r.status_code == 200 and _j.get("ok") is True and _j.get("submitted_at") == "2026-09-30T05:00:01+00:00")
    check("B50b thieu bai trong = moi cau bat buoc, khong B1/B5/D4, khong B2 (B1 chua luu), khong B6, khong C9 (C8"
          " chua tra loi -> an) (%s)" % _j.get("thieu"), _j.get("thieu") == _BB and "B2-TOP3" not in _BB
          and "A1-PHUT-NGAY" in _BB and "C8-CANH-BAO" in _BB and "C9-LOAI-CANH-BAO" not in _BB)
    _r2 = _ca.post("/nop", json={"token": _g.tok, "k": "bo-qua"})
    check("B50b nop lan 2 -> 200, submitted_at CU", _r2.status_code == 200
          and _r2.json().get("submitted_at") == _j.get("submitted_at") and _g.so_lan_nop == 2)
    _r = _ca.get("/tra-loi", params={"token": _g.tok})
    check("B50b GET tra-loi sau nop -> submitted_at", _r.json().get("submitted_at") == _j.get("submitted_at"))
    _r = _ca.post("/tra-loi", json={"token": _g.tok, "question_id": "A1-PHUT-NGAY", "item": "", "value": 30})
    check("B50b tra-loi sau nop -> 409 {'detail': 'da nop'} (%s)" % _r.text[:80],
          _r.status_code == 409 and _r.json() == {"detail": "da nop"} and not _g.ans)
    _r = _ca.post("/tra-loi", json={"token": _g.tok, "question_id": "K9-KHONG-CO", "item": "", "value": 1})
    check("B50b tra-loi sau nop, cau la -> van 409 (bai khoa truoc khi xet cau)", _r.status_code == 409)
    check("B50b nop token la -> 404", _ca.post("/nop", json={"token": str(uuid.uuid4())}).status_code == 404)
    check("B50b nop token rong / thieu -> 404", _ca.post("/nop", json={"token": ""}).status_code == 404
          and _ca.post("/nop", json={}).status_code == 404)
    check("B50b nop token sai kieu -> 422", _ca.post("/nop", json={"token": 5}).status_code == 422)
finally:
    _g.go()

# thieu theo tung truong hop B1 -> B2 -> B6 va C8 -> C9 (show_if)
for _ten, _sua, _muon in (
        ("du het, B1 = [] -> thieu []", lambda g: None, []),
        ("B1 co muc, chua B2 -> thieu [B2]", lambda g: g.dat("B1-CAU-CAN", ["SX-01", "SX-02"]), ["B2-TOP3"]),
        ("B2 [SX-01, SX-02], B6 chi SX-01 -> thieu [B6]",
         lambda g: [g.dat("B1-CAU-CAN", ["SX-01", "SX-02"]), g.dat("B2-TOP3", ["SX-01", "SX-02"]),
                    g.dat("B6-TRA-LOI", ["chi_so"], "SX-01")], ["B6-TRA-LOI"]),
        ("B2 du, B6 du -> thieu []",
         lambda g: [g.dat("B1-CAU-CAN", ["SX-01"]), g.dat("B2-TOP3", ["SX-01"]),
                    g.dat("B6-TRA-LOI", ["nguyen_nhan", "link_mes"], "SX-01")], []),
        ("B6 cua muc cu ngoai top (du lieu la) khong bu cho muc thieu",
         lambda g: [g.dat("B1-CAU-CAN", ["SX-01", "SX-02"]), g.dat("B2-TOP3", ["SX-02"]),
                    g.dat("B6-TRA-LOI", ["chi_so"], "SX-01")], ["B6-TRA-LOI"]),
        ("C8 khong_can, C9 chua tra loi -> C9 an, khong thieu",
         lambda g: [g.dat("C8-CANH-BAO", "khong_can"), g.ans.pop(("C9-LOAI-CANH-BAO", ""))], []),
        ("C8 khong_quan_trong, C9 con sot -> van khong thieu",
         lambda g: g.dat("C8-CANH-BAO", "khong_quan_trong"), []),
        ("C8 can, C9 chua tra loi -> thieu [C9]",
         lambda g: [g.dat("C8-CANH-BAO", "can"), g.ans.pop(("C9-LOAI-CANH-BAO", ""))], ["C9-LOAI-CANH-BAO"]),
        ("C8 chua tra loi -> thieu [C8], khong C9 (an)",
         lambda g: [g.ans.pop(("C8-CANH-BAO", "")), g.ans.pop(("C9-LOAI-CANH-BAO", ""))], ["C8-CANH-BAO"]),
        ("thieu A1 + D5, theo thu tu hien thi", lambda g: [g.ans.pop(("D5-NGUYEN-NHAN", "")),
                                                          g.ans.pop(("A1-PHUT-NGAY", ""))],
         ["A1-PHUT-NGAY", "D5-NGUYEN-NHAN"])):
    _g = _GiaDB().cai()
    try:
        for _q, _v in _du().items():
            _g.dat(_q, _v)
        _sua(_g)
        _r = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=1000)).post("/nop", json={"token": _g.tok})
        check("B50b thieu: %s (%s)" % (_ten, _r.json().get("thieu")), _r.status_code == 200
              and _r.json().get("thieu") == _muon)
    finally:
        _g.go()
# Director: B1 co them GD; cau khong bat buoc van khong tinh
_g = _GiaDB(lv="Director").cai()
try:
    for _q, _v in _du(lv="Director").items():
        _g.dat(_q, _v)
    _r = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=1000)).post("/nop", json={"token": _g.tok})
    check("B50b thieu Director du -> []", _r.json().get("thieu") == [])
finally:
    _g.go()
# vong da dong -> 403, khong nop
_g = _GiaDB(mo=False).cai()
try:
    _r = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=1000)).post("/nop", json={"token": _g.tok})
    check("B50b nop vong da dong -> 403, khong goi db.nop", _r.status_code == 403 and _g.so_lan_nop == 0)
finally:
    _g.go()
# /nop chen giua: p doc truoc khoa chua nop, giao_dich (sau khoa) thay da nop -> 409, khong luu
_g = _GiaDB().cai()
try:
    import datetime as _dtm
    _g.khoa_nop = _dtm.datetime(2026, 9, 30, 5, 0, tzinfo=_dtm.timezone.utc)
    _r = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=1000)).post(
        "/tra-loi", json={"token": _g.tok, "question_id": "A1-PHUT-NGAY", "item": "", "value": 30})
    check("B50b nop chen giua (kiem lai sau khoa) -> 409, khong luu", _r.status_code == 409 and not _g.ans)
finally:
    _g.go()
# gioi han tan suat ap cho /nop
_g = _GiaDB().cai()
try:
    _c2 = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=2))
    _st = [_c2.post("/nop", json={"token": _g.tok}).status_code for _ in range(3)]
    check("B50b /nop rate_limit=2: lan 3 -> 429 (%s)" % _st, _st == [200, 200, 429])
finally:
    _g.go()
check("B50b db.* tra lai nguyen goc sau test gia", db.connect.__module__ == "Khaosat.db"
      and db.giao_dich.__module__ == "Khaosat.db")


# ============================================================================ A3. B50c v3 (DB gia)
# /cau-hoi: hop dong moi (cap, show_if, exclusive, rank min), dem xau nhat
_r = _danh_muc_gia(DATA, "/cau-hoi", {"job_title": "Warehouse Keeper", "level": "Director", "lang": "en"})
_j = _r.json() if _r.status_code == 200 else {}
check("B50c cau-hoi (DB gia) 200, so_cau 25, so_giay 394 (C9 show_if tinh nhu hien) (%s)" % _r.status_code,
      (_j.get("so_cau"), _j.get("so_giay")) == (25, 394))
_jq = {q["id"]: q for q in _j.get("questions", [])}
check("B50c cau-hoi: moi cau co cap + show_if, moi option co exclusive", _jq and all(
    "cap" in q and "show_if" in q and all("exclusive" in o for o in q["options"]) for q in _jq.values()))
check("B50c cau-hoi: C9 show_if, B2 min 3, C5 khong_can exclusive, B6 cap",
      _jq.get("C9-LOAI-CANH-BAO", {}).get("show_if") == {"question": "C8-CANH-BAO", "in": ["rat_can", "can"]}
      and _jq["B2-TOP3"]["min"] == 3 and _jq["C5-HINH-THUC-NGUON"]["options"][-1]["exclusive"] is True
      and _jq["B6-TRA-LOI"]["cap"] == ["06", "08", "10"])
check("B50c cau-hoi en: C11 dung cau chu SP", _jq.get("C11-DO-CHINH-XAC", {}).get("text")
      == "What share of answers must Sun get right before you'd switch to it?")


def _tl(c, g, qid, value, item=""):
    return c.post("/tra-loi", json={"token": g.tok, "question_id": qid, "item": item, "value": value})


_g = _GiaDB().cai()
try:
    _ca = TestClient(api.tao_app(data=DATA, dsn="gia", rate_limit=1000))
    # exclusive
    check("B50c tra-loi C5 [khong_can, link_mes] -> 422", _tl(_ca, _g, "C5-HINH-THUC-NGUON",
                                                              ["khong_can", "link_mes"]).status_code == 422)
    check("B50c tra-loi C5 [khong_can] -> 200", _tl(_ca, _g, "C5-HINH-THUC-NGUON", ["khong_can"]).status_code == 200)
    check("B50c tra-loi D3 [sai_so, khong_lo] -> 422, khong luu", _tl(_ca, _g, "D3-LO-NGAI", ["sai_so", "khong_lo"])
          .status_code == 422 and ("D3-LO-NGAI", "") not in _g.ans)
    check("B50c tra-loi D3 [sai_so, cham] -> 200", _tl(_ca, _g, "D3-LO-NGAI", ["sai_so", "cham"]).status_code == 200)
    # rank min = min(3, so muc B1)
    _tl(_ca, _g, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03", "SX-04"])
    check("B50c B1 co 4, B2 2 muc -> 422", _tl(_ca, _g, "B2-TOP3", ["SX-01", "SX-02"]).status_code == 422)
    check("B50c B1 co 4, B2 3 muc -> 200", _tl(_ca, _g, "B2-TOP3", ["SX-03", "SX-01", "SX-02"]).status_code == 200)
    check("B50c B6 muc trong top -> 200", _tl(_ca, _g, "B6-TRA-LOI", ["nguyen_nhan", "bieu_do"], "SX-03").status_code == 200)
    check("B50c B6 muc ngoai top -> 422", _tl(_ca, _g, "B6-TRA-LOI", ["chi_so"], "SX-04").status_code == 422)
    _tl(_ca, _g, "B1-CAU-CAN", ["SX-02", "SX-03"])
    check("B50c B1 bo SX-01 -> xoa day chuyen B2 + B6 (B6 la multi lap)", ("B2-TOP3", "") not in _g.ans
          and ("B6-TRA-LOI", "SX-03") not in _g.ans)
    check("B50c B1 con 2, B2 1 muc -> 422 (can min(3, 2) = 2)", _tl(_ca, _g, "B2-TOP3", ["SX-02"]).status_code == 422)
    check("B50c B1 con 2, B2 2 muc -> 200", _tl(_ca, _g, "B2-TOP3", ["SX-03", "SX-02"]).status_code == 200)
    # show_if C8 -> C9
    check("B50c C9 khi C8 chua tra loi -> 422 (cau dang an)", _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["loi_tang"])
          .status_code == 422 and ("C9-LOAI-CANH-BAO", "") not in _g.ans)
    _tl(_ca, _g, "C8-CANH-BAO", "khong_can")
    _r = _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["loi_tang"])
    check("B50c C9 khi C8 = khong_can -> 422 detail show_if (%s)" % _r.text[:80],
          _r.status_code == 422 and "show_if" in _r.json().get("detail", ""))
    _tl(_ca, _g, "C8-CANH-BAO", "can")
    check("B50c C9 khi C8 = can -> 200", _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["loi_tang", "lenh_tre"]).status_code == 200)
    check("B50c doi C8 can -> rat_can (van hien) -> C9 giu", _tl(_ca, _g, "C8-CANH-BAO", "rat_can").status_code == 200
          and ("C9-LOAI-CANH-BAO", "") in _g.ans)
    check("B50c C8 gia tri sai (422) -> C9 giu", _tl(_ca, _g, "C8-CANH-BAO", "rat-can").status_code == 422
          and ("C9-LOAI-CANH-BAO", "") in _g.ans)
    check("B50c doi C8 -> khong_quan_trong -> 200, C9 bi xoa (cung giao dich)",
          _tl(_ca, _g, "C8-CANH-BAO", "khong_quan_trong").status_code == 200 and ("C9-LOAI-CANH-BAO", "") not in _g.ans
          and _g.ans.get(("C8-CANH-BAO", "")) == (1, "khong_quan_trong"))
    check("B50c xoa C9 khong dung cau khac (C5, D3, B2 giu)", all(
        (k, "") in _g.ans for k in ("C5-HINH-THUC-NGUON", "D3-LO-NGAI", "B2-TOP3", "C8-CANH-BAO")))
    check("B50c C9 sau khi an -> 422", _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["loi_tang"]).status_code == 422)
    _r = _ca.post("/nop", json={"token": _g.tok})
    check("B50c /nop: C9 dang an khong nam trong thieu, C8 da tra loi (%s)" % _r.json().get("thieu"),
          _r.status_code == 200 and "C9-LOAI-CANH-BAO" not in _r.json()["thieu"]
          and "C8-CANH-BAO" not in _r.json()["thieu"] and "A1-PHUT-NGAY" in _r.json()["thieu"])
finally:
    _g.go()
# chuoi show_if D6 -> C9 -> C8 (YAML gia): doi C8 lam C9 an -> xoa ca D6
_d6 = copy.deepcopy(DATA)
_d6["questions"] = [q for q in _d6["questions"] if q["id"] != "D4-GOP-Y"]
_d6["questions"].append(dict(copy.deepcopy(SRC["C9-LOAI-CANH-BAO"]), id="D6-CHUOI", block="D",
                             show_if={"question": "C9-LOAI-CANH-BAO", "in": ["loi_tang"]}))
_g = _GiaDB().cai()
try:
    _ca = TestClient(api.tao_app(data=_d6, dsn="gia", rate_limit=1000))
    _tl(_ca, _g, "C8-CANH-BAO", "can")
    _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["loi_tang"])
    check("B50c chuoi: D6 hien khi C9 co loi_tang -> 200", _tl(_ca, _g, "D6-CHUOI", ["lenh_tre"]).status_code == 200)
    _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["lenh_tre"])
    check("B50c chuoi: doi C9 bo loi_tang -> D6 bi xoa, C9 giu", ("D6-CHUOI", "") not in _g.ans
          and ("C9-LOAI-CANH-BAO", "") in _g.ans)
    _tl(_ca, _g, "C9-LOAI-CANH-BAO", ["loi_tang"])
    _tl(_ca, _g, "D6-CHUOI", ["lenh_tre"])
    _tl(_ca, _g, "C8-CANH-BAO", "khong_can")
    check("B50c chuoi: doi C8 -> khong_can -> xoa ca C9 va D6 (lan tiep)", ("C9-LOAI-CANH-BAO", "") not in _g.ans
          and ("D6-CHUOI", "") not in _g.ans)
    _r = _ca.post("/nop", json={"token": _g.tok})
    check("B50c chuoi: /nop khong tinh C9, D6 dang an", not {"C9-LOAI-CANH-BAO", "D6-CHUOI"} & set(_r.json()["thieu"]))
finally:
    _g.go()
check("B50c db.* tra lai nguyen goc", db.xoa.__module__ == "Khaosat.db" and db.lay.__module__ == "Khaosat.db")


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
    check("danh-muc intro du 3 ngon ngu ({phut} -> %d)" % ch.so_phut(DATA),
          dm.get("intro") == ch.thay_phut({lg: DATA["meta"]["intro"][lg] for lg in ch.LANGS}, ch.so_phut(DATA)))
    check("B50c danh-muc gioi_thieu du 3 ngon ngu, bo ko_draft, {phut} da thay",
          dm.get("gioi_thieu") == ch.thay_phut({lg: DATA["meta"]["gioi_thieu"][lg] for lg in ch.LANGS},
                                               ch.so_phut(DATA)) and "{phut}" not in rd.text)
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
    check("cau-hoi: so_cau 25, so_giay 394", (j["so_cau"], j["so_giay"]) == (25, 394))
    check("cau-hoi: B1 items SX", [x["id"] for x in j["questions"][IDS.index("B1-CAU-CAN")]["items"]] == DOC["SX"])
    check("B50c cau-hoi: moi cau co cap + show_if", all("cap" in q and "show_if" in q for q in j["questions"]))
    check("cau-hoi: product=chat_ai tuong minh -> 200",
          c.get("/cau-hoi", params=dict(p, k=ka, product="chat_ai")).status_code == 200)
    jd = c.get("/cau-hoi", params={"k": ka, "job_title": "Line Leader", "level": "Director", "lang": "ko"}).json()
    check("cau-hoi: Line Leader/Director B1 co GD", [x["id"] for x in jd["questions"][IDS.index("B1-CAU-CAN")]["items"]]
          [-6:] == DOC["GD"])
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
    # v3: thang 4 muc (choice, value 3..0) thay cho scale D1 da cat; exclusive (C5, D3)
    check("choice thang 4 C1 rat_can -> value_num 3", tl(tp, "C1-HOI-TIEP", "rat_can").status_code == 200
          and dong(tp, "C1-HOI-TIEP") == [(3.0, "rat_can")])
    check("choice thang 4 C1 so 3 (khong phai id) -> 422", tl(tp, "C1-HOI-TIEP", 3).status_code == 422)
    check("cau da cat D1-TIN-MES -> 422", tl(tp, "D1-TIN-MES", 5).status_code == 422)
    check("multi D2 [] -> 422", tl(tp, "D2-YEU-TO-TIN", []).status_code == 422)
    check("multi D2 dat -> JSON", tl(tp, "D2-YEU-TO-TIN", ["du_lieu_nguon", "link_mes"]).status_code == 200
          and dong(tp, "D2-YEU-TO-TIN") == [(None, '["du_lieu_nguon","link_mes"]')])
    check("B50c exclusive C5 [khong_can, link_mes] -> 422, khong luu",
          tl(tp, "C5-HINH-THUC-NGUON", ["khong_can", "link_mes"]).status_code == 422
          and dong(tp, "C5-HINH-THUC-NGUON") == [])
    check("B50c exclusive C5 [khong_can] -> 200", tl(tp, "C5-HINH-THUC-NGUON", ["khong_can"]).status_code == 200)
    check("B50c exclusive D3 [khong_lo, sai_so] -> 422", tl(tp, "D3-LO-NGAI", ["khong_lo", "sai_so"]).status_code == 422)
    # B50c show_if C8 -> C9, xoa C9 cung giao dich khi C8 doi sang muc an
    check("B50c C9 khi C8 chua tra loi -> 422", tl(tp, "C9-LOAI-CANH-BAO", ["loi_tang"]).status_code == 422)
    check("B50c C8 can -> C9 200", tl(tp, "C8-CANH-BAO", "can").status_code == 200
          and tl(tp, "C9-LOAI-CANH-BAO", ["loi_tang"]).status_code == 200)
    check("B50c C8 rat_can -> C9 giu", tl(tp, "C8-CANH-BAO", "rat_can").status_code == 200
          and len(dong(tp, "C9-LOAI-CANH-BAO")) == 1)
    check("B50c C8 khong_can -> C9 bi xoa", tl(tp, "C8-CANH-BAO", "khong_can").status_code == 200
          and dong(tp, "C9-LOAI-CANH-BAO") == [] and dong(tp, "C8-CANH-BAO") == [(0.0, "khong_can")])
    check("B50c C9 khi C8 khong_can -> 422", tl(tp, "C9-LOAI-CANH-BAO", ["loi_tang"]).status_code == 422)
    rid_ = q1("SELECT id FROM khaosat.respondent WHERE token = %s", (tp,))[0][0]
    db.luu(conn, rid_, "C9-LOAI-CANH-BAO", "", None, '["loi_tang"]')
    db.luu(conn, rid_, "C8-CANH-BAO", "", 2, "can")
    _goc_xoa = db.xoa

    def _xoa_hong(*a, **k):
        raise RuntimeError("gia lap mat ket noi giua giao dich")
    db.xoa = _xoa_hong
    try:
        try:
            tl(tp, "C8-CANH-BAO", "khong_quan_trong")
        except RuntimeError:
            pass
    finally:
        db.xoa = _goc_xoa
    check("B50c loi khi xoa C9 -> ROLLBACK ca luu C8 (C8 van can, C9 van con)",
          dong(tp, "C8-CANH-BAO") == [(2.0, "can")] and len(dong(tp, "C9-LOAI-CANH-BAO")) == 1)
    check("B50c sau rollback van luu duoc", tl(tp, "C8-CANH-BAO", "khong_quan_trong").status_code == 200
          and dong(tp, "C9-LOAI-CANH-BAO") == [])

    # ---- B1 -> B2 -> B6 va xoa day chuyen
    check("B2 truoc khi luu B1 -> 422 (khong co muc de xep)", tl(tp, "B2-TOP3", ["SX-01"]).status_code == 422)
    check("B1 muc GD o cap Staff -> 422", tl(tp, "B1-CAU-CAN", ["SX-01", "GD-01"]).status_code == 422)
    check("B1 rong -> 200", tl(tp, "B1-CAU-CAN", []).status_code == 200 and dong(tp, "B1-CAU-CAN") == [(None, "[]")])
    check("B1 4 muc -> 200", tl(tp, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03", "SX-04"]).status_code == 200)
    check("B2 muc ngoai B1 -> 422", tl(tp, "B2-TOP3", ["SX-01", "SX-02", "SX-05"]).status_code == 422)
    check("B2 4 muc -> 422", tl(tp, "B2-TOP3", ["SX-01", "SX-02", "SX-03", "SX-04"]).status_code == 422)
    check("B50c B2 2 muc khi B1 co 4 (min 3) -> 422", tl(tp, "B2-TOP3", ["SX-01", "SX-02"]).status_code == 422)
    check("B6 truoc B2 -> 422", tl(tp, "B6-TRA-LOI", ["chi_so"], item="SX-01").status_code == 422)
    check("B2 dat", tl(tp, "B2-TOP3", ["SX-01", "SX-02", "SX-03"]).status_code == 200)
    check("B6 item rong -> 422", tl(tp, "B6-TRA-LOI", ["chi_so"]).status_code == 422)
    check("B6 item ngoai top -> 422", tl(tp, "B6-TRA-LOI", ["chi_so"], item="SX-04").status_code == 422)
    for it_ in ("SX-01", "SX-02", "SX-03"):
        check("B6 %s -> 200" % it_, tl(tp, "B6-TRA-LOI", ["nguyen_nhan", "link_mes"], item=it_).status_code == 200)
    check("B6 'Chi con so' kem lua chon khac -> 422 (exclusive, reviewer B50c)",
          tl(tp, "B6-TRA-LOI", ["chi_so", "bieu_do"], item="SX-01").status_code == 422)
    check("B6 luu JSON, value_num NULL", dong(tp, "B6-TRA-LOI", "SX-01") == [(None, '["nguyen_nhan","link_mes"]')])
    check("B6 doi dang tra loi -> ghi de", tl(tp, "B6-TRA-LOI", ["de_xuat"], item="SX-03").status_code == 200
          and dong(tp, "B6-TRA-LOI", "SX-03") == [(None, '["de_xuat"]')])
    # doi top: bo SX-01 -> o B6 cua SX-01 bi xoa, SX-02/SX-03 giu
    check("doi B2 -> 200", tl(tp, "B2-TOP3", ["SX-02", "SX-03", "SX-04"]).status_code == 200)
    check("day chuyen B2: B6 con SX-02, SX-03 (%s)" % items(tp, "B6-TRA-LOI"),
          items(tp, "B6-TRA-LOI") == ["SX-02", "SX-03"])
    # B1 doi nhung van chua du B2 -> khong xoa gi
    check("B1 mo rong (van chua B2) -> B2, B6 giu",
          tl(tp, "B1-CAU-CAN", ["SX-02", "SX-03", "SX-04", "SX-05"]).status_code == 200
          and dong(tp, "B2-TOP3") == [(None, '["SX-02","SX-03","SX-04"]')] and items(tp, "B6-TRA-LOI") == ["SX-02",
                                                                                                         "SX-03"])
    # B1 sai (422) -> khong xoa gi
    check("B1 sai -> 422, B2 giu", tl(tp, "B1-CAU-CAN", ["SX-99"]).status_code == 422 and len(dong(tp, "B2-TOP3")) == 1)
    # B1 bo muc dang trong top -> B2 xoa ca, kem moi o B6; cau khac giu
    check("B1 bo SX-02 -> 200", tl(tp, "B1-CAU-CAN", ["SX-03", "SX-05"]).status_code == 200)
    check("day chuyen B1: B2 bi xoa", dong(tp, "B2-TOP3") == [])
    check("day chuyen B1: B6 bi xoa het", items(tp, "B6-TRA-LOI") == [])
    check("day chuyen B1: A1, C1, C5 giu", dong(tp, "A1-PHUT-NGAY") == [(30.0, None)]
          and dong(tp, "C1-HOI-TIEP") == [(3.0, "rat_can")] and len(dong(tp, "C5-HINH-THUC-NGUON")) == 1)
    check("B6 sau khi B2 bi xoa -> 422", tl(tp, "B6-TRA-LOI", ["chi_so"], item="SX-03").status_code == 422)
    check("B50c B1 con 2 -> B2 2 muc dat (min(3, 2))", tl(tp, "B2-TOP3", ["SX-05", "SX-03"]).status_code == 200)
    # nguoi khac khong bi anh huong
    tl(tb, "B1-CAU-CAN", ["SX-01", "SX-02"], k=kb)
    tl(tb, "B2-TOP3", ["SX-01", "SX-02"], k=kb)
    tl(tb, "B6-TRA-LOI", ["bieu_do"], item="SX-01", k=kb)
    tl(tb, "C8-CANH-BAO", "can", k=kb)
    tl(tb, "C9-LOAI-CANH-BAO", ["lenh_tre"], k=kb)
    tl(tp, "B1-CAU-CAN", ["SX-06"])
    tl(tp, "C8-CANH-BAO", "khong_can")
    check("day chuyen cua A khong dung toi B (B6, C9 cua B giu)", items(tb, "B6-TRA-LOI") == ["SX-01"]
          and len(dong(tb, "B2-TOP3")) == 1 and len(dong(tb, "C9-LOAI-CANH-BAO")) == 1)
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
                                                 "value": ["SX-01", "SX-02", "SX-03"]}).status_code)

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
    check("GET tra-loi: number int, choice id, list", vals.get(("A1-PHUT-NGAY", "")) == 30
          and isinstance(vals.get(("A1-PHUT-NGAY", "")), int) and vals.get(("A3-THOI-GIAN-1-CAU", "")) == "lt1"
          and vals.get(("C1-HOI-TIEP", "")) == "rat_can"
          and vals.get(("D2-YEU-TO-TIN", "")) == ["du_lieu_nguon", "link_mes"]
          and vals.get(("C5-HINH-THUC-NGUON", "")) == ["khong_can"] and ("C9-LOAI-CANH-BAO", "") not in vals)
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
    # C8 da doi nhieu lan (can -> rat_can -> khong_can -> ...) -> value_num phai bang value cua lua chon DANG LUU
    _gt_c8 = {o["id"]: o.get("value") for o in q_("C8-CANH-BAO").get("options") or []}
    check("xuat.csv C8 value_num = value cua lua chon dang luu / block C / type choice",
          any(x["question_id"] == "C8-CANH-BAO" and x["value_text"] in _gt_c8 and x["value_num"] != ""
              and float(x["value_num"]) == float(_gt_c8[x["value_text"]]) and x["block"] == "C"
              and x["type"] == "choice" for x in rec))
    check("xuat.csv B6 multi lap: item = ma cau, block B, type multi", any(
        x["question_id"] == "B6-TRA-LOI" and x["item"] == "SX-01" and x["block"] == "B" and x["type"] == "multi"
        for x in rec))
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
    _b50b(c, conn, dsn, data, h, tp, q1)
    _b49b(c, conn, dsn, data, h, ka, kb, kc, ra, rb, rc, tp, q1)
    os.environ.pop("KHAOSAT_ADMIN_TOKEN")


def _b50b(c, conn, dsn, data, h, tp, q1):
    """B50b (§10.2): POST /nop, 409 sau nop, GET /tra-loi submitted_at, xuat co cot submitted_at, "thieu".
    Mo vong-E rieng va DONG lai cuoi ham -> _b49b van thay A, B la hai vong mo (link tron vao B)."""
    check("B50b cot respondent.submitted_at timestamptz NULL duoc",
          q1("SELECT data_type, is_nullable, column_default FROM information_schema.columns WHERE table_schema = "
             "'khaosat' AND table_name = 'respondent' AND column_name = 'submitted_at'")
          == [("timestamp with time zone", "YES", None)])
    check("B50b bai truoc do (tp) chua nop -> NULL",
          q1("SELECT submitted_at FROM khaosat.respondent WHERE token = %s", (tp,)) == [(None,)])
    re_, ke = db.mo_vong("vong-E", conn)

    def moi(**kw):
        body = dict({"k": ke, "name": "Người B50b", "job_title": "Line Leader", "level": "Staff",
                     "factories": ["TMS"], "lang": "vi"}, **kw)
        r = c.post("/nguoi-tra-loi", json=body)
        return r.json()["token"]

    def tl(token, qid, value, item=""):
        return c.post("/tra-loi", json={"token": token, "question_id": qid, "item": item, "value": value})

    def nop(token):
        return c.post("/nop", json={"token": token})

    def o_nop(token):
        return q1("SELECT submitted_at FROM khaosat.respondent WHERE token = %s", (token,))[0][0]

    bb = [q["id"] for q in ds("Line Leader", "Staff") if q["required"] and not q["repeat_for"]
          and not (q["type"] == "rank" and q["options_from"] != ch.FIXED) and not q["show_if"]]

    # ---- bai trong -> thieu moi cau bat buoc (khong B2, B6 vi B1 chua luu; khong C9 vi C8 chua tra loi)
    t1 = moi()
    check("B50b GET tra-loi bai moi -> submitted_at null", c.get("/tra-loi", params={"token": t1}).json()
          .get("submitted_at", "x") is None)
    r = nop(t1)
    j = r.json()
    check("B50b nop bai trong -> 200, thieu = cau bat buoc (%s)" % r.text[:160],
          r.status_code == 200 and j.get("ok") is True and j.get("thieu") == bb)
    check("B50b submitted_at DB khop phan hoi", o_nop(t1) is not None and o_nop(t1).isoformat() == j["submitted_at"])

    # ---- B1 co muc, chua B2 -> thieu co B2; B2 [SX-01, SX-02], B6 thieu SX-02 -> thieu co B6
    t2 = moi()
    tl(t2, "B1-CAU-CAN", ["SX-01", "SX-02", "SX-03"])
    tl(t2, "C8-CANH-BAO", "can")
    t3 = moi()
    tl(t3, "B1-CAU-CAN", ["SX-01", "SX-02"])
    tl(t3, "B2-TOP3", ["SX-01", "SX-02"])
    tl(t3, "B6-TRA-LOI", ["chi_so"], "SX-01")
    tl(t3, "C8-CANH-BAO", "khong_quan_trong")
    j2, j3 = nop(t2).json(), nop(t3).json()
    check("B50b B1 co muc, chua B2 -> thieu co B2-TOP3, khong B6; C8 can -> thieu co C9 (%s)" % j2.get("thieu"),
          "B2-TOP3" in j2.get("thieu", []) and "B6-TRA-LOI" not in j2["thieu"]
          and "C9-LOAI-CANH-BAO" in j2["thieu"])
    check("B50b B6 thieu mot muc -> thieu co B6, khong B2; C8 khong_quan_trong -> khong C9 (%s)" % j3.get("thieu"),
          "B6-TRA-LOI" in j3.get("thieu", []) and "B2-TOP3" not in j3["thieu"]
          and "C9-LOAI-CANH-BAO" not in j3["thieu"])

    # ---- bai du -> thieu []; nop lai giu thoi diem; 409 sau nop
    t4 = moi()
    for q in ds("Line Leader", "Staff"):
        t = q["type"]
        if q["repeat_for"] or (t == "rank" and q["options_from"] != ch.FIXED):
            continue
        v = {"number": q["min"], "scale": q["min"], "choice": (q["options"] or [{}])[0].get("id"),
             "multi": [o["id"] for o in q["options"][:1]], "pick_list": [],
             "rank": [o["id"] for o in q["options"][:q["max"] or 1]], "text": "góp ý"}[t]
        check("B50b bai du: luu %s -> 200" % q["id"], tl(t4, q["id"], v).status_code == 200)
    n_ans = q1("SELECT count(*) FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = a.respondent_id "
               "WHERE r.token = %s", (t4,))[0][0]
    r = nop(t4)
    j4 = r.json()
    check("B50b bai du (B1 = []) -> thieu [] (%s)" % r.text[:160], r.status_code == 200 and j4.get("thieu") == [])
    at4 = j4.get("submitted_at")
    time.sleep(0.05)
    r = nop(t4)
    check("B50b nop lai -> 200, submitted_at CU (%s / %s)" % (at4, r.json().get("submitted_at")),
          r.status_code == 200 and r.json().get("submitted_at") == at4 and o_nop(t4).isoformat() == at4)
    r = tl(t4, "A1-PHUT-NGAY", 60)
    check("B50b tra-loi sau nop -> 409 da nop (%s)" % r.text[:80], r.status_code == 409 and r.json() == {"detail": "da nop"})
    check("B50b tra-loi sau nop: B1 (day chuyen) cung 409", tl(t4, "B1-CAU-CAN", ["SX-01"]).status_code == 409)
    check("B50b sau 409 khong doi gi (A1 van la min, so dong giu)",
          q1("SELECT count(*) FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = a.respondent_id "
             "WHERE r.token = %s", (t4,))[0][0] == n_ans
          and float(q1("SELECT a.value_num FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = a.respondent_id "
                       "WHERE r.token = %s AND a.question_id = 'A1-PHUT-NGAY'", (t4,))[0][0]) == 0)
    g = c.get("/tra-loi", params={"token": t4}).json()
    check("B50b GET tra-loi sau nop -> submitted_at, answers van tra", g.get("submitted_at") == at4
          and len(g.get("answers", [])) == n_ans)
    check("B50b nop token la -> 404", nop(str(uuid.uuid4())).status_code == 404)
    check("B50b nop token rac -> 404", nop("abc'--").status_code == 404)

    # ---- /nop chen voi /tra-loi: khong cau nao luu SAU luc nop
    t6 = moi()
    rao = threading.Barrier(8)
    st = []

    def luong(i):
        cl = TestClient(c.app)
        rao.wait()
        if i % 2:
            st.append(("nop", cl.post("/nop", json={"token": t6}).status_code))
        else:
            st.append(("tl", cl.post("/tra-loi", json={"token": t6, "question_id": "A%d-%s" % (1, "PHUT-NGAY"),
                                                      "item": "", "value": 10 * i}).status_code))

    ths = [threading.Thread(target=luong, args=(i,)) for i in range(8)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    check("B50b nop / tra-loi song song: nop deu 200, tra-loi 200 hoac 409 (%s)" % st,
          all(s == 200 for k, s in st if k == "nop") and all(s in (200, 409) for k, s in st if k == "tl"))
    sau = q1("SELECT count(*) FROM khaosat.answer a JOIN khaosat.respondent r ON r.id = a.respondent_id "
             "WHERE r.token = %s AND a.answered_at > r.submitted_at", (t6,))[0][0]
    check("B50b song song: khong cau nao luu sau submitted_at (%d)" % sau, sau == 0 and o_nop(t6) is not None)

    # ---- xuat co submitted_at
    rec = list(csv.DictReader(io.StringIO(c.get("/xuat.csv", params={"round_id": re_}, headers=h)
                                          .content.decode("utf-8-sig"), newline="")))
    check("B50b xuat.csv co cot submitted_at sau created_at",
          rec and list(rec[0].keys()).index("submitted_at") == list(rec[0].keys()).index("created_at") + 1)
    check("B50b xuat.csv submitted_at bai da nop khong rong", rec and all(x["submitted_at"] for x in rec))
    jr = c.get("/xuat.json", params={"round_id": re_}, headers=h).json()["rows"]
    check("B50b xuat.json submitted_at = luc nop", jr and {x["submitted_at"] for x in jr if x["question_id"] ==
                                                           "A1-PHUT-NGAY" and x["respondent_id"] == q1(
        "SELECT id FROM khaosat.respondent WHERE token = %s", (t4,))[0][0]} == {at4})
    t5 = moi()
    rows_all = c.get("/xuat.json", params={"round_id": re_}, headers=h).json()["rows"]
    check("B50b xuat.json bai chua nop -> submitted_at null",
          any(x["submitted_at"] is None and x["question_id"] is None for x in rows_all))

    # ---- vong dong -> 403, khong nop
    db.dong_vong(re_, conn)
    r = nop(t5)
    check("B50b nop vong da dong -> 403, van NULL (%s)" % r.status_code, r.status_code == 403 and o_nop(t5) is None)
    check("B50b nop lai bai da nop khi vong dong -> 403", nop(t4).status_code == 403)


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
