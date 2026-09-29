# -*- coding: utf-8 -*-
"""B04 — check_api: kiem khop kho sun_core <-> snapshot API MES (20 cau lop A).

(a) Thuan: parser tren snapshot THAT (18/09) ra dung so planner da do (PO TMS 08 55.406 / 50.153, loi TMS 08 359 dong,
    nhap mua 331.901,44...), khu trung theo khoa that, phan trang, chup truoc het ky, moi ky chi MOT nhom chup moi
    nhat (B04e); dung sai dung bien 0,2%;
    sun_core thieu / cu -> ma 2. Snapshot that nam ngoai git (tests/eval/snapshots hoac $DW_API_SNAPSHOTS) — khong
    co thi GHI NHAN va bo qua phan do.
(b) Docker: container tam qua _sun_core_base.start(), them du lieu ky 07/08 vao hai DB raw fixture, dung mes_core +
    sun_core; snapshot GIA trong mkdtemp khop fixture -> 20/20 DAT, ma 0; sua mot so API -> SAI dung cau (ma 1);
    DB raw moi hon nguon sun_core -> ma 2.
(c) B04c: fixture tron loi AUTO + MANUAL (co PO / khong PO, trong ky / sau lan chup) -> check_api chi dem MANUAL;
    dot bien bo loc MANUAL -> moi cau co loi (K01/K04/K05/K07/K08/K09) phai SAI.
(d) B04h: phieu nhap SX D019007 (EXPIRED) nhom (a) co dong nhap -> so; (b) khong dong nhap, actualQty = planQty ->
    chi ghi chu; (c) khong dong nhap, actualQty != planQty -> K17 SAI, ma 1 (ca hai nguon core / facts).

Container tam sun_test_<ngau nhien>, thu muc mkdtemp (xoa qua dung bien do). Khong dung sun_dw, khong goi Groq / MES.
Chay:  python tests/test_check_api.py   (tu thu muc Backend).
"""
import gzip
import io
import json
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import check_api as ca  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _fact_base import DB, IMAGE, docker_ok, restore_env, sh  # noqa: E402
from _move_base import gr, seed_plans  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, Hoi, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def near(a, b):
    return abs(a - b) < 1e-6


def write_rec(root, folder, name, path, params, data, recorded="2026-09-18T02:00:00Z", status=200):
    d = os.path.join(root, folder)
    os.makedirs(d, exist_ok=True)
    rec = {"status": status, "path": path, "method": "GET", "params": params, "recorded_at": recorded,
           "body": json.dumps({"statusCode": "success", "data": data})}
    with gzip.open(os.path.join(d, name + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(rec, f)


def paged(rows, number=0, total_pages=1):
    return {"content": rows, "number": number, "totalPages": total_pages, "totalElements": len(rows)}


def period(frm, to, page=0):
    return [["factoryCode", "x"], ["from", frm], ["to", to], ["page", str(page)], ["size", "500"]]


# ============================================================================ (a) thuan
# ---- dung sai: dung bien 0,2% cua |API|, san 1e-6
check("dung sai dung 0,2% -> DAT", ca.compare({"k": {"x": 1000.0}}, {"k": {"x": 1002.0}}) == [])
check("qua 0,2% -> SAI", ca.compare({"k": {"x": 1000.0}}, {"k": {"x": 1002.001}}) == [("k", "x", 1002.001, 1000.0)])
check("am cung dung |API|", ca.compare({"k": {"x": -1000.0}}, {"k": {"x": -998.0}}) == [])
check("API 0: san 1e-6", ca.compare({"k": {"x": 0.0}}, {"k": {"x": 1e-6}}) == []
      and ca.compare({"k": {"x": 0.0}}, {"k": {"x": 2e-6}}) != [])
check("khoa chi co o kho -> so voi 0", ca.compare({}, {"k": {"x": 5.0}}) == [("k", "x", 5.0, 0.0)])
check("khoa chi co o API, gia tri 0 -> DAT", ca.compare({"k": {"x": 0.0}}, {}) == [])
check("hang so dung sai", ca.REL_TOL == 0.002 and ca.ABS_TOL == 1e-6)
check("uniq giu dong khong khoa, bo dong trung khoa",
      len(ca.uniq([{"id": 1}, {"id": 1}, {"id": None}, {"id": None}], lambda r: r["id"])) == 3)
check("qty loi: model lay defectQty, serial la 1",
      ca._defect_qty({"processDefect": {"registerType": {"code": "D062002"}, "defectQty": 3.0}}) == 3.0
      and ca._defect_qty({"processDefect": {"registerType": {"code": "D062001"}, "defectQty": None}}) == 1.0
      and ca._defect_qty({"processDefect": {"registerType": {"code": "D062002"}, "defectQty": None}}) == 1.0)
check("20 cau K01..K20", [c.code for c in ca.CAU] == ["K%02d" % i for i in range(1, 21)])
# B31b: nhom chup SAU ngay raw (gio VN) -> LECH ghi "(du lieu moi hon kho)"; cung ngay / truoc -> khong
import datetime as _dt  # noqa: E402
_raw = {"FAC01": _dt.date(2026, 9, 20), "DJVN1": _dt.date(2026, 9, 25)}
check("newer: chup 21/09 > raw TMS 20/09, 17:30Z 20/09 = 00:30 VN 21/09 cung moi hon, DJVN chup 25/09 khong",
      ca.newer([("FAC01", "2026-09-21T02:00:00Z"), ("FAC01", "2026-09-20T17:30:00Z"),
                ("DJVN1", "2026-09-25T02:00:00Z")], _raw) == [("FAC01", "2026-09-21", "2026-09-20")]
      and ca.newer([("FAC01", "2026-09-20T16:59:00Z"), ("FAC01", "khong-phai-ngay")], _raw) == [])
check("_late_cond: co ngay chup -> date > ngay; khong co -> false",
      ca._late_cond("2026-09-18") == "date > '2026-09-18'" and ca._late_cond(None) == "false")
# B04c: moi SQL so loi voi API loc MANUAL (chu san pham 27/09) — ca khong can docker, bat nguoi xoa bo loc o mot cho
check("B04c: MANUAL_ONLY = input_type = 'MANUAL', co trong _defect_sql, _LATE, _po_sql",
      ca.MANUAL_ONLY == "input_type = 'MANUAL'" and ca.MANUAL_ONLY in ca._defect_sql(ca.TMS08, "line_code")
      and ca.MANUAL_ONLY in ca._LATE and ca.MANUAL_ONLY in ca._po_sql(ca.TMS08, "line_code", "2026-09-18"))
check("B04c: ten cau co loi deu ghi MANUAL (K01, K02, K04..K10)",
      all("MANUAL" in c.title for c in ca.CAU if c.code in ("K01", "K02", "K04", "K05", "K06", "K07", "K08", "K09",
                                                           "K10")))
check("khong dung lai tests/eval/expected.py", "expected" not in open(ca.__file__, encoding="utf-8").read()
      .split('"""', 2)[2])

# ---- B04h tester: c_gr_production tren phieu EXPIRED (thuan, gia api_gr / _gr_kho — khong docker, khong kho)
def _k17(rows, kho_rows):
    """rows: dong API; kho_rows: {grNo: qty} kho co dong nhap. Tra (a, k, note, sai)."""
    oa, ok = ca.api_gr, ca._gr_kho
    try:
        ca.api_gr = lambda _s, _f, _p, _fr, _to: list(rows)
        ca._gr_kho = lambda _p, _mt, nos: ca.OrderedDict(
            (g, {"qty": kho_rows[g], "dong": 1.0}) for g in sorted(set(nos)) if g in kho_rows)
        a, k, note = ca.c_gr_production(None, ca.Period("FAC01", "2026-08-01", "2026-08-31"))
    finally:
        ca.api_gr, ca._gr_kho = oa, ok
    return a, k, note, ca.compare(a, k)


def _ex(no, plan, act):
    return {"grNo": no, "planDate": "2026-08-20", "planQty": plan, "actualQty": act, "grStatus": {"code": "D019007"}}


_a, _k, _note, _sai = _k17([_ex("E1", 317.32, 317.32000000000005)], {})
check("B04h-T: float cong don 317.32000000000005 = plan -> nhom (b), khong so", "E1" not in _a and _sai == [])
_a, _k, _note, _sai = _k17([_ex("E1", 317.32, 317.33)], {})
check("B04h-T: lech 0,01 -> nhom (c), SAI", ("E1", "qty", 0.0, 317.33) in _sai)
_a, _k, _note, _sai = _k17([_ex("E1", 317.32, 317.3203)], {})
check("B04h-T: lech thap phan nho 0,0003 (plan 317,32) -> van so (c), khong giau (%s)" % _sai,
      any(s[0] == "E1" for s in _sai))
_a, _k, _note, _sai = _k17([_ex("E1", 2002.0, 2001.999)], {})
check("B04h-T: plan 2002 / actual 2001,999 kg, kho 0 dong -> van so (c), khong giau (%s)" % _sai,
      any(s[0] == "E1" for s in _sai))
_a, _k, _note, _sai = _k17([_ex("E1", 5.0, -5.0)], {})
check("B04h-T: actualQty am -> nhom (c), SAI", ("E1", "qty", 0.0, -5.0) in _sai)
_a, _k, _note, _sai = _k17([_ex("E1", None, 3.0)], {})
check("B04h-T: planQty rong, actualQty 3 -> van so, SAI", ("E1", "qty", 0.0, 3.0) in _sai)
_a, _k, _note, _sai = _k17([_ex("E1", None, None), _ex("E2", "", "")], {})
check("B04h-T: planQty + actualQty rong -> nhom (b), khong SAI", _sai == [] and "E1" not in _a and "E2" not in _a)
_a, _k, _note, _sai = _k17([_ex("E1", 8.0, 8.0)], {"E1": 0.0})
check("B04h-T: EXPIRED co dong nhap qty 0, actual = plan 8 -> nhom (a), SAI kho 0 / API 8 (%s)" % _sai,
      ("E1", "qty", 0.0, 8.0) in _sai and "0 phieu khong co dong nhap ma" in _note[-1])
_a, _k, _note, _sai = _k17([_ex(None, 7.0, 4.0), _ex("", 7.0, None)], {})
check("B04h-T: EXPIRED khong grNo -> van so (khoa '-', API 4), ghi chu 2 phieu khong grNo (%s)" % _sai,
      ("-", "qty", 0.0, 4.0) in _sai and "2 phieu khong co grNo" in _note[-1])
_a, _k, _note, _sai = _k17([_ex("E1", 10.0, 10.0)], {})
check("B04h-T: (gioi han da biet) phieu nhap DU roi het han ma kho mat dong -> bi bo o nhom (b), chi con ghi chu",
      _sai == [] and "1 phieu khong co dong nhap, actualQty = planQty/rong, tong 10" in _note[-1])
_a, _k, _note, _sai = _k17([dict(_ex("E1", 10.0, 10.0), grStatus={"code": "D019003"})], {})
check("B04h-T: phieu D019003 (khong EXPIRED) actual = plan, kho mat dong -> van SAI", ("E1", "qty", 0.0, 10.0) in _sai)
_a, _k, _note, _sai = _k17([], {})
check("B04h-T: bang trong -> khong SAI, khong ghi chu EXPIRED", _sai == [] and len(_note) == 1)
try:
    ca.uniq([_ex("X", 5.0, 5.0), dict(_ex("X", 5.0, 5.0), grStatus={"code": "D019003"})], lambda r: r.get("grNo"))
    _dup = False
except ca.CantCheck:
    _dup = True
check("B04h-T: grNo trung giua hai trang thai -> CantCheck (ma 2), khong chon bua", _dup)
# ---- B04h tester vong 2: nguong tuyet doi 1e-6, so lon, actualQty dang chuoi
check("B04h-T2: lech dung 1e-6 -> nhom (b); lech 2e-6 (tren / duoi) -> van so",
      ca._plan_filled(_ex("E1", 10.0, 10.000001)) and not ca._plan_filled(_ex("E1", 10.0, 10.000002))
      and not ca._plan_filled(_ex("E1", 10.0, 9.999998)))
check("B04h-T2: float cong don 0,1+0,2 / tong 11000 x 0,1 = 1100 -> nhom (b)",
      ca._plan_filled(_ex("E1", 0.3, 0.1 + 0.2)) and ca._plan_filled(_ex("E1", 1100.0, sum([0.1] * 11000))))
_a, _k, _note, _sai = _k17([_ex("E1", 1e9, 1e9 + 0.001)], {})
check("B04h-T2: so lon plan 1e9 / actual 1e9+0,001, kho 0 dong -> van so (c) (%s)" % _sai,
      any(s[0] == "E1" for s in _sai))
_a, _k, _note, _sai = _k17([_ex("E1", "317.32", "317.32")], {})
check("B04h-T2: planQty / actualQty dang chuoi bang nhau -> nhom (b)", _sai == [] and "E1" not in _a)
_a, _k, _note, _sai = _k17([_ex("E1", "317.32", " 317.33 ")], {})
check("B04h-T2: actualQty chuoi ' 317.33 ' khac plan -> van so, SAI API 317,33", ("E1", "qty", 0.0, 317.33) in _sai)

# ---- snapshot gia: phan trang, trung trang, chup truoc het ky
t = tempfile.mkdtemp(prefix="sun_test_check_api_")
try:
    row = lambda i, d: {"pk": {"id": i}, "planDate": d, "planQty": 10, "actualQty": 5, "line": {"code": "L"}}  # noqa
    write_rec(t, "TMS", "p0", "/api/rest/v1/productionOrder/search", period("2026-08-01", "2026-08-31"),
              paged([row(1, "2026-08-02"), row(2, "2026-08-03")], 0, 2))
    s = ca.Snapshots(t)
    try:
        s.period("FAC01", "/productionOrder/search", "2026-08-01", "2026-08-31")
        check("thieu trang 1/2 -> khong kiem duoc", False)
    except ca.CantCheck as e:
        check("thieu trang -> CantCheck neu ro (%s)" % e, "thieu trang" in str(e))
    write_rec(t, "TMS", "p1", "/api/rest/v1/productionOrder/search",
              period("2026-08-01", "2026-08-31", 1),
              paged([row(3, "2026-08-04"), row(2, "2026-08-03")], 1, 2), recorded="2026-09-18T02:01:00Z")
    # cung trang 0 chup lai trong CUNG lan chup (30 giay sau, truoc trang 1) + mot nhom khac tham so (featureCode) chup SOM hon
    write_rec(t, "TMS", "p0b", "/api/rest/v1/productionOrder/search", period("2026-08-01", "2026-08-31"),
              paged([row(1, "2026-08-02"), row(2, "2026-08-03")], 0, 2), recorded="2026-09-18T02:00:30Z")
    write_rec(t, "TMS", "f", "/api/rest/v1/productionOrder/search",
              [["from", "2026-07-01"], ["to", "2026-08-31"], ["featureCode", "user.create"]],
              [row(1, "2026-08-02"), row(9, "2026-07-09")], recorded="2026-09-18T01:00:00Z")
    s = ca.Snapshots(t)
    got = ca.api_po(s, "FAC01", "2026-08-01", "2026-08-31")
    check("du trang + trung trang, nhom 08 moi hon nhom 07..08 -> chi nhom 08, khu trung pk.id: 3 lenh (%s)"
          % [r["pk"]["id"] for r in got], sorted(r["pk"]["id"] for r in got) == [1, 2, 3])
    check("ghi nhom da chon: hai trang nhom 08, recorded_at nho nhat (%s)" % s.used,
          s.used == ["FAC01 /productionOrder/search 2026-08-01..2026-08-31: TMS/p0b.json.gz, TMS/p1.json.gz chup "
                     "2026-09-18T02:00:30Z"])
    check("ky 07 lay tu nhom 07..08, loc planDate", [r["pk"]["id"] for r in ca.api_po(s, "FAC01", "2026-07-01",
                                                                                     "2026-07-31")] == [9])
    # nhom 07..08 chup lai MUON hon, thieu pk 3 -> lay nhom nay (moi nhat), KHONG hop voi nhom 08
    write_rec(t, "TMS", "g", "/api/rest/v1/productionOrder/search",
              [["from", "2026-07-01"], ["to", "2026-08-31"], ["featureCode", "user.create"]],
              [row(1, "2026-08-02"), row(9, "2026-07-09")], recorded="2026-09-19T01:00:00Z")
    got = ca.api_po(ca.Snapshots(t), "FAC01", "2026-08-01", "2026-08-31")
    check("nhom phu ky chup moi nhat thang, khong hop nhom (%s)" % [r["pk"]["id"] for r in got],
          [r["pk"]["id"] for r in got] == [1])
    # chup truoc ngay cuoi ky -> khong dung
    write_rec(t, "TMS", "early", "/api/rest/v1/loss-time/machine/search-v2", period("2026-09-01", "2026-09-30"),
              paged([]), recorded="2026-09-18T02:00:00Z")
    try:
        ca.Snapshots(t).period("FAC01", "/loss-time/machine/search-v2", "2026-09-01", "2026-09-30")
        check("chup 18/09 cho ky den 30/09 -> khong kiem duoc", False)
    except ca.CantCheck:
        check("chup truoc het ky -> CantCheck", True)
    # status khac 200 khong duoc tinh la da co snapshot
    write_rec(t, "DJVN", "loi", "/api/rest/v1/work-calendar/search", period("2026-07-01", "2026-07-31"), [],
              status=500)
    try:
        ca.Snapshots(t).period("DJVN1", "/work-calendar/search", "2026-07-01", "2026-07-31")
        check("status 500 -> khong kiem duoc", False)
    except ca.CantCheck:
        check("status 500 -> CantCheck", True)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---- sun_core thieu / cu -> ma 2 (khong goi Postgres: thay reader_sql)
real_reader = ca.reader_sql


def fake_reader(names, comments, has_col=True):
    def f(sql):
        if "pg_database" in sql:
            return names
        if "obj_description" in sql:
            return ["%s|%s" % kv for kv in comments.items()]
        # chi cau kiem cot cua source_of_core; cau PO (B31b) cung nhac input_type nhung la cau hoi kho
        if "information_schema" in sql and "input_type" in sql:
            return ["1"] if has_col else []
        if sql.startswith("SELECT coalesce(sum(late.l_n)"):
            return ["0|0|0"]  # ghi chu loi sau lan chup (_po_note)
        return []  # cau hoi kho: rong
    return f


def run_capture(snap):
    lines = []
    rc = ca.run(snap, out=lines.append)
    return rc, lines


t = tempfile.mkdtemp(prefix="sun_test_check_api_")
try:
    write_rec(t, "TMS", "x", "/api/rest/v1/productionOrder/search", period("2026-08-01", "2026-08-31"), [])
    ok_names = ["raw_djvn_20260920", "raw_tms_20260920", "sun_core"]
    ok_com = {"core_tms": "raw_tms_20260920", "core_djvn": "raw_djvn_20260920"}
    ca.reader_sql = fake_reader(ok_names + ["raw_tms_20260921"], ok_com)
    rc, lines = run_capture(t)
    check("raw TMS moi hon nguon sun_core -> ma 2 (%s)" % lines[-1:],
          rc == 2 and lines[-1].startswith("KET QUA: KHONG KIEM DUOC") and "sun_core da cu" in lines[-1])
    ca.reader_sql = fake_reader(ok_names, {"core_tms": "raw_tms_20260920"})
    rc, lines = run_capture(t)
    check("thieu schema core_djvn -> ma 2", rc == 2 and "thieu schema core_djvn" in lines[-1])
    ca.reader_sql = fake_reader(ok_names, ok_com, has_col=False)
    rc, lines = run_capture(t)
    check("sun_core chua co cot input_type -> ma 2", rc == 2 and "input_type" in lines[-1])

    def boom(sql):
        raise ca.CantCheck('FATAL: database "sun_core" does not exist')
    ca.reader_sql = boom
    rc, lines = run_capture(t)
    check("khong co DB sun_core -> ma 2 (%s)" % lines[-1:], rc == 2 and "chua co" in lines[-1])
    ca.reader_sql = fake_reader(ok_names, ok_com)
    rc, lines = run_capture(t)
    check("snapshot thieu cau (K01 co, K02 DJVN khong) -> ma 2, khong phai SAI (%s)" % lines[-2:],
          rc == 2 and any(ln.startswith("K01 DAT") for ln in lines) and "K02" in lines[-1]
          and "KHONG KIEM DUOC" in lines[-1])
    check("bao cao in nhom da chon cho K01 (file + recorded_at) (%s)" % lines[:6],
          "    nhom: FAC01 /productionOrder/search 2026-08-01..2026-08-31: TMS/x.json.gz chup 2026-09-18T02:00:00Z"
          in lines)
    check("khong co nhom DJVN -> ghi ro (%s)" % lines[-1:], "khong co nhom nao cho duong dan nay" in lines[-1])
    rc, lines = run_capture(os.path.join(t, "khong_co"))
    check("khong co thu muc snapshot -> ma 2", rc == 2)
    # B08: --nguon facts ma sun_core chua co view facts_daily_* -> ma 2 (dung lai), khong phai SAI
    lines = []
    rc = ca.run(t, out=lines.append, nguon="facts")
    check("facts: sun_core chua co facts_daily_* -> ma 2 (%s)" % lines[-1:],
          rc == 2 and "facts_daily_po" in lines[-1] and "B08" in lines[-1])
    lines = []
    rc = ca.run(t, out=lines.append, nguon="kho_la")
    check("--nguon la -> ma 2", rc == 2 and "KHONG KIEM DUOC" in lines[-1])
    check("sau run(nguon=facts) nguon tro ve core", ca._nguon == ca.NGUON_CORE)
    check("main --nguon chi nhan core|facts", ca.NGUONS == ("core", "facts"))
finally:
    ca.reader_sql = real_reader
    shutil.rmtree(t, ignore_errors=True)

# ---- parser tren snapshot THAT (so planner do 26/09)
REAL = os.getenv(ca.SNAP_ENV, "").strip() or ca.DEFAULT_SNAP
if os.path.isdir(os.path.join(REAL, "TMS")):
    s = ca.Snapshots(REAL)
    T8, T7, D7 = ("FAC01", "2026-08-01", "2026-08-31"), ("FAC01", "2026-07-01", "2026-07-31"), \
        ("DJVN1", "2026-07-01", "2026-07-31")
    po = ca.api_po(s, *T8)
    check("PO TMS 08: 77 lenh, 55.406 / 50.153",
          len(po) == 77 and near(sum(ca._num(r.get("planQty")) for r in po), 55406)
          and near(sum(ca._num(r.get("actualQty")) for r in po), 50153))
    # B31b: cot loi = defectQty cua lenh (so planner do 26/09)
    _loi = {k: sum(ca.PO_COLS["loi"](r) for r in ca.api_po(s, *p)) for k, p in (("T8", T8), ("T7", T7), ("D7", D7))}
    check("PO defectQty TMS 08 382, TMS 07 320, DJVN 07 0 (%s)" % _loi,
          near(_loi["T8"], 382) and near(_loi["T7"], 320) and near(_loi["D7"], 0))
    check("PO DJVN 07: 1.283 lenh, 16 line", len(ca.api_po(s, *D7)) == 1283
          and len(ca.group(ca.api_po(s, *D7), lambda r: ca._get(r, "line", "code"), ca.PO_COLS)) == 16)
    df = ca.api_defect(s, *T8)
    by = ca.group(df, ca._line_of_defect, ca.DEFECT_COLS)
    check("loi TMS 08: 359 dong (nhom 07..08 chup moi nhat, 2 trang, khu theo processDefect.pk.id)", len(df) == 359)
    check("loi TMS 08 theo line qty CA01 14, MO01 313, RA01 31, SA01 23 (%s)" % {k: v["qty"] for k, v in by.items()},
          {k: v["qty"] for k, v in by.items()} == {"CA01": 14, "MO01": 313, "RA01": 31, "SA01": 23})
    check("loi TMS 07: 316 dong (trang 0 + 1 cua nhom 07..08, 675 dong)", len(ca.api_defect(s, *T7)) == 316)
    check("loi DJVN 07: 0 dong", ca.api_defect(s, *D7) == [])
    lm = ca.api_loss(s, "FAC01", "/loss-time/machine/search-v2", "2026-08-01", "2026-08-31")
    check("dung may TMS 08: 127 dong / 11.901,07 phut (lossTime la giay)",
          len(lm) == 127 and abs(sum(ca.LOSS_COLS["phut"](r) for r in lm) - 11901.07) < 0.01)
    lp = ca.api_loss(s, "FAC01", "/production/search-v2", "2026-07-01", "2026-07-31")
    check("dung line TMS 07: 235 dong / 3.787 phut", len(lp) == 235 and near(sum(ca.LOSS_COLS["phut"](r)
                                                                                  for r in lp), 3787))
    gp = ca.api_gr(s, "FAC01", "/gr/purchase/search", "2026-08-01", "2026-08-31")
    check("nhap mua TMS 08: 75 phieu, 331.901,44", len(gp) == 75
          and abs(sum(ca._num(r.get("actualQty")) for r in gp) - 331901.44) < 1e-6)
    gpr = ca.api_gr(s, "FAC01", "/gr/production/search", "2026-08-01", "2026-08-31")
    pl = [r for r in gpr if ca._get(r, "grStatus", "code") == ca.GR_PLANNED]
    # Snapshot 28/09: 79 phieu khac D019001, trong do 17 D019007 (EXPIRED); 9 phieu EXPIRED actualQty = planQty
    # (LR00003370..78) tong 1.539,46 -> K17 so tren 70 phieu (B04h)
    ex = [r for r in gpr if ca._get(r, "grStatus", "code") == ca.GR_EXPIRED]
    ex_pf = [r for r in ex if r.get("grNo") and ca._plan_filled(r)]
    check("nhap SX TMS 08: 79 phieu khac D019001, D019001 co actualQty 1.528,2; 17 D019007, 9 actualQty = planQty "
          "tong 1.539,46 (%d, %s, %d, %d, %s)" % (len(gpr) - len(pl), ca.fmt(sum(ca._num(r.get("actualQty")) for r in pl)),
                                                  len(ex), len(ex_pf),
                                                  ca.fmt(sum(ca._num(r.get("actualQty")) for r in ex_pf))),
          len(gpr) - len(pl) == 79 and abs(sum(ca._num(r.get("actualQty")) for r in pl) - 1528.2) < 1e-6
          and len(ex) == 17 and len(ex_pf) == 9
          and abs(sum(ca._num(r.get("actualQty")) for r in ex_pf) - 1539.46) < 1e-6)
    check("ton kho 08: 1.024.806,564", abs(sum(ca._num(r.get("closingQty")) for r in s.month(
        "FAC01", "/stock-closing-report/search", "2026-08")) - 1024806.564) < 1e-6)
    cal = ca.api_calendar(s, *T8)
    check("lich TMS 08: 1.724 doan / 378.915 phut", len(cal) == 1724
          and near(sum(ca._num(i.get("workTime")) for i in cal), 378915))
    cal = ca.api_calendar(s, *D7)
    check("lich DJVN 07: 6.393 doan / 1.477.898 phut", len(cal) == 6393
          and near(sum(ca._num(i.get("workTime")) for i in cal), 1477898))
    try:
        s.period("FAC01", "/process-defect/search-v2", "2026-09-01", "2026-09-30")
        check("thang 09 (chup 18/09) -> khong dung", False)
    except ca.CantCheck:
        check("thang 09 chup 18/09 -> CantCheck", True)
else:
    print("GHI NHAN khong co snapshot that o %s (dat %s) — bo qua phan so that" % (REAL, ca.SNAP_ENV))


# ============================================================================ (b) docker
def seed(T, D):
    """Du lieu ky 07/08 tren nen _fact_base.seed_base (line L01 / process P1 final / tram W1 / model M1 qua bom 42)."""
    ins = T.ins
    ins("t_md_production_order", i_prod_order_id=510, i_prod_order_no="PO10", line_id=1, model_id=42,
        i_plan_date="2026-08-05", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=100, i_actual_qty=90,
        i_defect_qty=99, i_state="RUNNING")  # so MES 99: kho KHONG dung (B31b)
    ins("t_md_production_order", i_prod_order_id=511, i_prod_order_no="PO11", line_id=1, model_id=42,
        i_plan_date="2026-07-10", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=50, i_actual_qty=45,
        i_state="RUNNING")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", i_state="RUNNING")
    dfx = dict(workstation_id=100, symptom_detail_id=70, symptom_detail_code="FAC01", i_state="RUNNING")
    # B31b: loi gan lenh -> cot `loi` cua K01/K02/K04-K06. PO 510: MANUAL 1 (serial) + 3 (model) = 4, AUTO 2102 bo,
    # 2104 ghi 20/09 (sau lan chup 18/09) co trong kho ma API chua co -> check_api tru; PO 511: 1 (2103)
    ins("t_process_defect", process_defect_id=2100, defect_date="2026-08-06", register_type="D062001",
        input_type="MANUAL", i_prod_order_plan_id=510, **dfx)
    ins("t_serial_process_defect", process_defect_id=2100, label_id=7)
    ins("t_process_defect", process_defect_id=2101, defect_date="2026-08-07", register_type="D062002",
        input_type="MANUAL", i_prod_order_plan_id=510, **dfx)
    ins("t_model_process_defect", process_defect_id=2101, defect_qty=3)
    # AUTO: kho co, API khong tra -> check_api phai loc
    ins("t_process_defect", process_defect_id=2102, defect_date="2026-08-06", register_type="D062001",
        input_type="AUTO", i_prod_order_plan_id=510, **dfx)
    ins("t_process_defect", process_defect_id=2103, defect_date="2026-07-15", register_type="D062001",
        input_type="MANUAL", i_prod_order_plan_id=511, **dfx)
    ins("t_process_defect", process_defect_id=2104, defect_date="2026-09-20", register_type="D062002",
        input_type="MANUAL", i_prod_order_plan_id=510, **dfx)
    ins("t_model_process_defect", process_defect_id=2104, defect_qty=2)
    # B04c: them AUTO o hai cho de bo loc MANUAL bi thu o moi noi no dung: 2105 AUTO cua PO 510 ghi 20/09 (phan
    # tru _LATE cua cot loi), 2106 AUTO thang 07 khong PO (giong 1.720 dong AUTO that: khong PO, khong ca) cho K09
    ins("t_process_defect", process_defect_id=2105, defect_date="2026-09-20", register_type="D062001",
        input_type="AUTO", i_prod_order_plan_id=510, **dfx)
    ins("t_process_defect", process_defect_id=2106, defect_date="2026-07-16", register_type="D062001",
        input_type="AUTO", **dfx)
    ins("t_md_equipment_id", i_equipment_id_id=30, i_code="EQ30", i_name="may 30", i_state="RUNNING",
        i_equipment_line_id=1, i_equipment_process_id=10, i_equipment_workstation_id=100)
    T.lo(4100, loss_date="2026-08-07", loss_start_time="2026-08-07 08:00", loss_end_time="2026-08-07 08:30",
         loss_time=1800)
    ins("t_machine_loss", loss_time_id=4100, i_equipment_id=30)
    T.lo(4101, loss_date="2026-08-08", loss_start_time="2026-08-08 08:00", loss_end_time="2026-08-08 08:15",
         loss_time=900)
    ins("t_production_loss", loss_time_id=4101, i_prod_order_id=510, workstation_id=100)
    T.lo(4102, loss_date="2026-07-03", loss_start_time="2026-07-03 08:00", loss_end_time="2026-07-03 08:10",
         loss_time=600)
    ins("t_machine_loss", loss_time_id=4102, i_equipment_id=30)
    ins("t_md_work_calendar_summary", i_work_calendar_summary_id=5100, process_id=10, work_date="2026-08-05",
        i_shift_code="D001001", i_type="D045001", work_time=12600, rest_time=1800, over_time=0, start_time="03:30",
        end_time="07:30", over_type_type="N", i_state="RUNNING")
    # nhap: GR1 mua (2 dong, mot dong sang thang 09 van thuoc phieu), GR2 san xuat
    seed_plans(T.db, "FAC01")
    gr(T.db, "FAC01", 100, i_good_receipt_qty=5, i_good_receipt_date="2026-08-10")
    gr(T.db, "FAC01", 101, i_good_receipt_qty=7, i_good_receipt_date="2026-09-02")
    gr(T.db, "FAC01", 102, i_gr_plan_id=2, i_good_receipt_qty=4, i_good_receipt_date="2026-08-11")
    # B04h: GR3 phieu EXPIRED (D019007) nhom (a) — co dong nhap that trong kho nen van so nhu thuong
    T.ins("t_md_good_receipt_plan", i_gr_plan_id=3, gr_no="GR3", plan_date="2026-08-13", plan_qty=8,
          gr_type="D070001", material_id=40, i_state="RUNNING")
    T.ins("t_md_production_gr_plan", i_gr_plan_id=3, line_id=1, prod_order_id=500)
    gr(T.db, "FAC01", 103, i_gr_plan_id=3, i_good_receipt_qty=6, i_good_receipt_date="2026-08-13")
    stk = dict(month="2026-08", material_id="40", material_code="M1", material_desc="m1", unit_id="EA",
               lot_no="LOT1", i_state="RUNNING")
    ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=7000, stock="WH1", closing_qty=10,
        label_no="LB1", **stk)
    ins(bc.STOCK_SOURCE["line"], line_stock_report_closing_id=7100, line="L01", closing_qty=20, **stk)
    ins(bc.STOCK_SOURCE["supplier"], supplier_stock_report_closing_id=7200, supplier="PT60", closing_qty=2.5, **stk)
    D.ins("t_md_production_order", i_prod_order_id=520, i_prod_order_no="PO20", line_id=1, model_id=42,
          i_plan_date="2026-07-20", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=30, i_actual_qty=30,
          i_state="RUNNING")
    D.ins("t_md_work_calendar_summary", i_work_calendar_summary_id=5200, process_id=10, work_date="2026-07-02",
          i_shift_code="D001001", i_type="D045001", work_time=14400, rest_time=0, over_time=0, start_time="07:30",
          end_time="11:30", over_type_type="N", i_state="RUNNING")


def po_row(i, d, plan, actual, loi=0.0):
    return {"pk": {"id": i}, "planDate": d, "planQty": plan, "actualQty": actual, "defectQty": loi,
            "line": {"code": "L01"}, "modelId": {"parentCode": {"code": "M1"}}}


def defect_row(i, d, reg, qty):
    return {"processDefect": {"pk": {"id": i}, "defectDate": d, "registerType": {"code": reg}, "defectQty": qty,
                              "workStation": {"process": {"line": {"code": "L01"}}},
                              "defectSymptomDetail": {"code": "S1"}}}


def write_fake(root, loss_secs=1800, loi510=4.0, expired_c=False):
    """Snapshot gia khop seed(). API khong ghi AUTO (2102); phieu D019001 GR9 co actualQty ke hoach, kho khong co.
    Phieu D019007 (B04h): GR3 (a) co dong nhap kho 6; GR4 (b) khong dong nhap, actualQty = planQty 11.
    expired_c -> them GR5 (c) khong dong nhap, actualQty 3 != planQty 7: phai ra SAI K17."""
    grs = [{"grNo": "GR2", "planDate": "2026-08-11", "actualQty": 4.0, "grStatus": {"code": "D019002"}},
           {"grNo": "GR9", "planDate": "2026-08-12", "actualQty": 9.0, "grStatus": {"code": "D019001"}},
           {"grNo": "GR3", "planDate": "2026-08-13", "planQty": 8.0, "actualQty": 6.0,
            "grStatus": {"code": "D019007"}},
           {"grNo": "GR4", "planDate": "2026-08-14", "planQty": 11.0, "actualQty": 11.0,
            "grStatus": {"code": "D019007"}}]
    if expired_c:
        grs.append({"grNo": "GR5", "planDate": "2026-08-15", "planQty": 7.0, "actualQty": 3.0,
                    "grStatus": {"code": "D019007"}})
    tms, dj = "TMS", "DJVN"
    write_rec(root, tms, "po", "/api/rest/v1/productionOrder/search", period("2026-07-01", "2026-08-31"),
              [po_row(510, "2026-08-05", 100, 90, loi510), po_row(511, "2026-07-10", 50, 45, 1.0)])
    # loi chia hai trang (khu trung + du trang)
    write_rec(root, tms, "df0", "/api/rest/v1/process-defect/search-v2", period("2026-07-01", "2026-08-31"),
              paged([defect_row(2100, "2026-08-06", "D062001", None), defect_row(2101, "2026-08-07", "D062002", 3.0)],
                    0, 2))
    write_rec(root, tms, "df1", "/api/rest/v1/process-defect/search-v2",
              period("2026-07-01", "2026-08-31", 1),
              paged([defect_row(2103, "2026-07-15", "D062001", None)], 1, 2))
    write_rec(root, tms, "lm", "/api/rest/v1/loss-time/machine/search-v2", period("2026-07-01", "2026-08-31"),
              paged([{"pk": {"id": 4100}, "lossDate": "2026-08-07", "lossTime": float(loss_secs),
                      "equipmentID": {"code": "EQ30"}},
                     {"pk": {"id": 4102}, "lossDate": "2026-07-03", "lossTime": 600.0,
                      "equipmentID": {"code": "EQ30"}}]))
    write_rec(root, tms, "lp", "/api/rest/v1/production/search-v2", period("2026-07-01", "2026-08-31"),
              paged([{"pk": {"id": 4101}, "lossDate": "2026-08-08", "lossTime": 900.0,
                      "workStation": {"code": "W1"}}]))
    write_rec(root, tms, "grp", "/api/rest/v1/gr/purchase/search", period("2026-08-01", "2026-08-31"),
              [{"grNo": "GR1", "planDate": "2026-08-10", "actualQty": 12.0, "grStatus": {"code": "D019003"}}])
    write_rec(root, tms, "grs", "/api/rest/v1/gr/production/search", period("2026-08-01", "2026-08-31"), grs)
    m = [["month", "2026-08"], ["page", "0"], ["size", "500"]]
    write_rec(root, tms, "wh", "/api/rest/v1/stock-closing-report/search", m,
              [{"material": {"code": "M1"}, "bin": {"code": "B1"}, "closingQty": 10.0}])
    write_rec(root, tms, "ln", "/api/rest/v1/line-stock-report/search", m,
              [{"material": {"code": "M1"}, "line": {"code": "L01"}, "closingQty": 20.0}])
    write_rec(root, tms, "sp", "/api/rest/v1/supplier-stock-report/search", m,
              [{"material": {"code": "M1"}, "supplier": {"code": "PT60"}, "closingQty": 2.5}])
    cal = lambda i, d, mins: {"pk": {"id": i}, "workDate": d, "workTime": mins,  # noqa: E731
                              "process": {"line": {"code": "L01"}}}
    write_rec(root, tms, "cal", "/api/rest/v1/work-calendar/search", period("2026-08-01", "2026-08-31"),
              [{"workTime": 210, "workCalendarSummaryItem": [cal(5100, "2026-08-05", 210)]}])
    d7 = period("2026-07-01", "2026-07-31")
    write_rec(root, dj, "po", "/api/rest/v1/productionOrder/search", d7, [po_row(520, "2026-07-20", 30, 30)])
    write_rec(root, dj, "df", "/api/rest/v1/process-defect/search-v2", d7, paged([], 0, 0))
    write_rec(root, dj, "lm", "/api/rest/v1/loss-time/machine/search-v2", d7, paged([], 0, 0))
    write_rec(root, dj, "cal", "/api/rest/v1/work-calendar/search", d7,
              [{"workItems": 1, "workCalendarSummaryItem": [cal(5200, "2026-07-02", 240)]}])


CODES = frozenset("K%02d" % i for i in range(1, 21))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_check_api_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        E = start(cname, tmp, check)
        if E is None:
            return
        T, D = E
        seed(T, D)
        bc.build_db(DB, "FAC01")
        bc.build_db(DJVN, "DJVN1")
        H = Hoi(cname, tmp)
        check("dung sun_core -> 0", H.run() == 0)
        snap = os.path.join(tmp, "snap")
        write_fake(snap)
        rc, lines = run_capture(snap)
        dat = [ln for ln in lines if ln[:3] in CODES and " DAT " in ln]
        check("snapshot gia khop fixture -> 20/20 DAT, ma 0 (rc=%s)\n%s" % (rc, "\n".join(lines)),
              rc == 0 and len(dat) == 20 and lines[-1].startswith("KET QUA: DAT 20/20"))
        check("in nguon sun_core (COMMENT schema)", any("core_tms=raw_tms_20260918" in ln and
                                                         "core_djvn=raw_djvn_20260918" in ln for ln in lines[:2])
              and "core_tms=raw_tms_20260918" in lines[-1])
        k07 = [ln for ln in lines if ln.startswith("K07")]
        check("K07: 2 dong MANUAL, qty 4, AUTO bi loc %s" % k07,
              k07 and "dong kho 2 / API 2" in k07[0] and "qty kho 4 / API 4" in k07[0]
              and any("bo 1 dong AUTO" in ln for ln in lines))
        k09 = [ln for ln in lines if ln.startswith("K09")]
        check("K09 (B04c): AUTO khong PO thang 07 bi loc -> 1 / 1 %s" % k09,
              k09 and k09[0].startswith("K09 DAT") and "dong kho 1 / API 1" in k09[0])
        check("B04c: kho van GIU dong AUTO trong fact_defect (2102, 2105, 2106)",
              lr.psql("SELECT string_agg(src_id::text, ',' ORDER BY src_id) FROM mes_core.fact_defect "
                      "WHERE level = 'product' AND input_type = 'AUTO'", DB) == ["2102,2105,2106"])
        # ---- B04c dot bien: bo loc MANUAL (ca MANUAL_ONLY lan _LATE da dung san) -> moi cau co loi phai SAI.
        # Neu mot cau van DAT thi cau do khong con kiem bo loc
        real_only, real_late = ca.MANUAL_ONLY, ca._LATE
        try:
            ca.MANUAL_ONLY = "true"
            ca._LATE = real_late.replace("input_type = 'MANUAL'", "true")
            rc, mlines = run_capture(snap)
        finally:
            ca.MANUAL_ONLY, ca._LATE = real_only, real_late
        sai = [ln[:3] for ln in mlines if ln[:3] in CODES and " SAI " in ln]
        check("dot bien bo loc MANUAL -> ma 1, SAI K01/K04/K05 (tru AUTO sau chup) + K07/K08/K09 (dem AUTO) (%s)" % sai,
              rc == 1 and sai == ["K01", "K04", "K05", "K07", "K08", "K09"])
        check("dot bien: LECH K07 in so that kho 3 / API 2",
              any("LECH K07 khoa=L01 cot=dong kho=3 API=2" in ln for ln in mlines))
        check("K17: D019001 in rieng, khong SAI", any("rieng D019001: 1 phieu, 1 co actualQty ke hoach tong 9" in ln
                                                      for ln in lines))
        # ---- B04h: phieu EXPIRED. GR3 (a) so nhu thuong -> 2 khoa GR2 + GR3, qty 10; GR4 (b) chi o ghi chu
        k17 = [ln for ln in lines if ln.startswith("K17")]
        check("K17 (a): GR3 EXPIRED co dong nhap van so, DAT 2 khoa qty 10 / 10 %s" % k17,
              k17 and k17[0].startswith("K17 DAT") and "2 khoa" in k17[0] and "qty kho 10 / API 10" in k17[0]
              and "bo D019001 + D019007 khong dong nhap" in k17[0])
        check("K17 (b): GR4 EXPIRED khong dong nhap, actualQty = planQty -> ghi chu, khong so",
              any("rieng D019007 (EXPIRED, khong tinh la da nhap): 2 phieu, 1 co dong nhap trong kho" in ln
                  and "1 phieu khong co dong nhap, actualQty = planQty/rong, tong 11" in ln
                  and "0 phieu khong co dong nhap ma actualQty khac planQty" in ln for ln in lines)
              and not any("GR4" in ln for ln in lines))
        snap4 = os.path.join(tmp, "snap4")
        write_fake(snap4, expired_c=True)
        for ng in ("core", "facts"):
            lines4 = []
            rc = ca.run(snap4, out=lines4.append, nguon=ng)
            sai = [ln[:3] for ln in lines4 if ln[:3] in CODES and " SAI " in ln]
            check("%s K17 (c): GR5 EXPIRED khong dong nhap, actualQty 3 != planQty 7 -> ma 1, chi K17 SAI (%s)"
                  % (ng, sai), rc == 1 and sai == ["K17"])
            check("%s K17 (c): LECH in so that GR5 kho 0 / API 3, tong kho 10 / API 13" % ng,
                  any("LECH K17 khoa=GR5 cot=qty kho=0 API=3 " in ln for ln in lines4)
                  and any(ln.startswith("K17 SAI") and "qty kho 10 / API 13" in ln for ln in lines4)
                  and any("1 phieu khong co dong nhap ma actualQty khac planQty — van so" in ln for ln in lines4))
        check("K16: phieu GR1 cong ca dong thang 09 (12)", any(ln.startswith("K16 DAT") and "qty kho 12 / API 12" in ln
                                                               for ln in lines))
        # ---- B08: cung snapshot, so kho tu bang gop facts_daily_* -> 20/20 DAT, cung dong so nhu bang goc
        core_lines = lines
        lines = []
        rc = ca.run(snap, out=lines.append, nguon="facts")
        check("facts: snapshot gia -> 20/20 DAT, ma 0 (rc=%s)\n%s" % (rc, "\n".join(lines)),
              rc == 0 and lines[-1].startswith("KET QUA: DAT 20/20") and "(facts_daily)" in lines[-1]
              and any(ln.startswith("SO KHO: K01-K17 tu bang gop") for ln in lines))
        _k = lambda ls: [ln for ln in ls if ln[:3] in CODES]  # noqa: E731
        check("facts: moi dong K01..K20 giong het nguon core (so + ghi chu)",
              _k(lines) == _k(core_lines) and len(_k(lines)) == 20)
        check("facts: ghi chu loi sau lan chup va AUTO bi loc giu nguyen",
              any("tru 1 dong / 2 loi ghi ngay > 2026-09-18" in ln for ln in lines)
              and any("bo 1 dong AUTO" in ln for ln in lines))
        # ---- B31b: cot loi cua lenh. Kho: 510 = 1 + 3 + 2 (2104 ghi 20/09), AUTO bo; so MES 99 khong dung
        check("B31b kho defect_qty 510 = 6 (MANUAL gom ca loi sau chup), 511 = 1; mes_defect_qty 99",
              lr.psql("SELECT string_agg(po_id || ':' || defect_qty || ':' || coalesce(mes_defect_qty::text, '-'), ',' "
                      "ORDER BY po_id) FROM mes_core.fact_production_order WHERE po_id IN (510, 511)", DB)
              == ["510:6:99,511:1:-"])
        k01 = [ln for ln in lines if ln.startswith("K01")]
        check("K01 cot loi: kho tru loi ghi sau lan chup -> 4 / API 4 %s" % k01,
              k01 and k01[0].startswith("K01 DAT") and "loi kho 4 / API 4" in k01[0])
        check("K01 ghi chu so loi da tru (1 dong / 2 loi ngay > 2026-09-18)",
              any("FAC01 2026-08: loi kho = defect_qty (loi MANUAL) tru 1 dong / 2 loi ghi ngay > 2026-09-18" in ln
                  for ln in lines))
        check("K05 cot loi ca ba ky (TMS 08 4, TMS 07 1, DJVN 07 0)",
              any(ln.startswith("K05 DAT") and "FAC01 2026-08 loi kho 4 / API 4" in ln
                  and "FAC01 2026-07 loi kho 1 / API 1" in ln and "DJVN1 2026-07 loi kho 0 / API 0" in ln
                  for ln in lines))
        # ---- loi ghi LUI ngay (API chup truoc khi co loi 2101 ma ngay loi van trong thang 08) -> khong bat duoc,
        # phai LECH kem so that chu khong duoc noi dung sai
        snap3 = os.path.join(tmp, "snap3")
        write_fake(snap3, loi510=1.0)
        rc, lines = run_capture(snap3)
        sai = [ln[:3] for ln in lines if ln[:3] in CODES and " SAI " in ln]
        check("API loi 510 = 1 (kho 4) -> ma 1, SAI K01/K04/K05 (%s)" % sai,
              rc == 1 and sai == ["K01", "K04", "K05"])
        check("LECH in so that kho 4 / API 1",
              any("LECH K01 khoa=L01 cot=loi kho=4 API=1" in ln for ln in lines))
        lines = []
        rc = ca.run(snap3, out=lines.append, nguon="facts")
        sai = [ln[:3] for ln in lines if ln[:3] in CODES and " SAI " in ln]
        check("facts: API loi 510 = 1 -> cung SAI K01/K04/K05 (%s)" % sai, rc == 1 and sai == ["K01", "K04", "K05"])
        # ---- sua MOT so API (dung may TMS 08: 1800 -> 1900 giay) -> chi K11 SAI, ma 1
        snap2 = os.path.join(tmp, "snap2")
        write_fake(snap2, loss_secs=1900)
        rc, lines = run_capture(snap2)
        sai = [ln[:3] for ln in lines if ln[:3] in CODES and " SAI " in ln]
        check("sua lossTime -> ma 1, chi K11 SAI (%s)" % sai, rc == 1 and sai == ["K11"])
        check("in cau / khoa / cot / so kho / so API",
              any("LECH K11 khoa=EQ30 cot=phut kho=30 API=31.666667" in ln for ln in lines)
              and "lech K11" in lines[-1])
        lines = []
        rc = ca.run(snap2, out=lines.append, nguon="facts")
        sai = [ln[:3] for ln in lines if ln[:3] in CODES and " SAI " in ln]
        check("facts: sua lossTime -> chi K11 SAI (%s)" % sai, rc == 1 and sai == ["K11"]
              and any("LECH K11 khoa=EQ30 cot=phut kho=30 API=31.666667" in ln for ln in lines))
        # ---- DB raw moi hon nguon sun_core -> ma 2 (khong phai SAI)
        lr.psql("CREATE DATABASE raw_tms_20260930")
        rc, lines = run_capture(snap)
        check("raw moi hon sun_core -> ma 2 (%s)" % lines[-1:], rc == 2 and "sun_core da cu" in lines[-1])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
