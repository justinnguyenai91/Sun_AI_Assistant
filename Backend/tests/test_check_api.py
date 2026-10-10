# -*- coding: utf-8 -*-
"""B04 — check_api: kiem khop kho sun_core <-> snapshot API MES (23 cau lop A).

(a) Thuan: parser tren snapshot THAT (28/09) ra dung so planner da do (PO TMS 08 55.406 / 50.153, loi TMS 08 359 dong,
    nhap mua 331.901,44...), khu trung theo khoa that, phan trang, chup truoc het ky, moi ky chi MOT nhom chup moi
    nhat (B04e); dung sai dung bien 0,2%;
    sun_core thieu / cu -> ma 2. Snapshot that nam ngoai git (tests/eval/snapshots hoac $DW_API_SNAPSHOTS) — khong
    co thi GHI NHAN va bo qua phan do.
(b) Docker: container tam qua _sun_core_base.start(), them du lieu ky 07/08 vao hai DB raw fixture, dung mes_core +
    sun_core; snapshot GIA trong mkdtemp khop fixture -> 23/23 DAT, ma 0; sua mot so API -> SAI dung cau (ma 1);
    DB raw moi hon nguon sun_core -> ma 2.
(c) B04c: fixture tron loi AUTO + MANUAL (co PO / khong PO, trong ky / sau lan chup) -> check_api chi dem MANUAL;
    dot bien bo loc MANUAL -> moi cau co loi (K01/K04/K05/K07/K08/K09) phai SAI.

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
check("23 cau K01..K23", [c.code for c in ca.CAU] == ["K%02d" % i for i in range(1, 24)])
# B09c2a: K21 cung nhom snapshot voi K18 (job dem khong ton them luot MES), cot = doi_chieu_ky.COT_KHO
# B09c2b2: K21 them DJVN 07 (khoa co tien to nha may, nhu K20), van mot cau
check("K21: ky TMS 08 + DJVN 07, cot API -> cot fact_stock_period dung COT_KHO",
      ca.CAU[20].period is None and ca.CAU[20].run is ca.c_stock_period
      and ca.STOCK_PERIOD_PERIODS == (ca.TMS08, ca.DJVN07)
      and list(ca.STOCK_PERIOD_COLS.values()) == list(bc.STOCK_PERIOD_QTY))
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

# ---- parser tren snapshot THAT (snapshot 28/09; so planner do 26/09, B04j cap nhat loi / nhap SX / lich)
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
    check("PO defectQty TMS 08 383, TMS 07 320, DJVN 07 0 (%s)" % _loi,
          near(_loi["T8"], 383) and near(_loi["T7"], 320) and near(_loi["D7"], 0))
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
    # B04l: K17 so moi phieu. Day la so kho phai bang cho K17 DAT (kho that raw 28/09, GR + RT = 49.839,66 — do khi
    # chay that 29/09); tang 1 khong doc sun_dw nen phia kho kiem o phan (b)
    check("nhap SX TMS 08 (K17 API): 91 phieu tong 49.839,66", len(gpr) == 91
          and abs(sum(ca._num(r.get("actualQty")) for r in gpr) - 49839.66) < 1e-6)
    pl = [r for r in gpr if ca._get(r, "grStatus", "code") == "D019001"]
    check("nhap SX TMS 08: trong do D019001 12 phieu (8 co actualQty) tong 1.528,2",
          len(pl) == 12 and len([r for r in pl if ca._num(r.get("actualQty"))]) == 8
          and abs(sum(ca._num(r.get("actualQty")) for r in pl) - 1528.2) < 1e-6)
    check("ton kho 08: 1.024.806,564", abs(sum(ca._num(r.get("closingQty")) for r in s.month(
        "FAC01", "/stock-closing-report/search", "2026-08")) - 1024806.564) < 1e-6)
    # B09c2a: phia API cua K21 (cung nhom K18) ra dung tong docs muc 5b va 120 vat tu
    _k21 = ca.group(s.month("FAC01", "/stock-closing-report/search", "2026-08"), lambda r: ca._get(r, "material", "code"),
                    {c: (lambda r, c=c: ca._num(r.get(c))) for c in ca.STOCK_PERIOD_COLS})
    _t21 = {c: sum(v[c] for v in _k21.values()) for c in ca.STOCK_PERIOD_COLS}
    check("K21 API TMS 08: 120 vat tu, grToWH 382.019,44 exceptGR 3.410,66 giToLine 539.639,27 exceptGI 9.655 "
          "adjustDecrease 9 closingQty 1.024.806,564 (%d, %s)" % (len(_k21), _t21),
          len(_k21) == 120 and near(_t21["grToWH"], 382019.44) and near(_t21["exceptGR"], 3410.66)
          and near(_t21["giToLine"], 539639.27) and near(_t21["exceptGI"], 9655) and near(_t21["adjustDecrease"], 9)
          and near(_t21["closingQty"], 1024806.564))
    cal = ca.api_calendar(s, *T8)
    check("lich TMS 08: 1.722 doan / 378.465 phut", len(cal) == 1722
          and near(sum(ca._num(i.get("workTime")) for i in cal), 378465))
    cal = ca.api_calendar(s, *D7)
    check("lich DJVN 07: 6.382 doan / 1.481.220 phut", len(cal) == 6382
          and near(sum(ca._num(i.get("workTime")) for i in cal), 1481220))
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
    # B04k: GR5 nhap SX RETURN (D020004) KHONG co dong result, chi co lich su: RETURN 6 roi CANCEL 1 -> rong 5
    ins("t_md_good_receipt_plan", i_gr_plan_id=5, gr_no="GR5", plan_date="2026-08-13", plan_qty=5, gr_type="D020004",
        material_id=40, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=5, line_id=1, prod_order_id=510)
    for hid, op, qty in ((6100, "D026012", 6), (6101, "D026013", -1)):
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, i_gr_plan_id=5, operation_type=op,
            stock_qty_change=qty, process_time="2026-08-13 02:00", i_state="RUNNING")
    # B04l: phieu D019001 nhu that — GR9 co actualQty 9 va nhap RETURN 9 (dong RT), GR10 actualQty null va khong co
    # dong nhap nao. K17 so moi phieu: bo lai loc D019001 thi ca hai phia cung mat GR9 -> van DAT, nen test phai
    # kiem so phieu va qty trong dong tom tat
    for pid, no in ((9, "GR9"), (10, "GR10")):
        ins("t_md_good_receipt_plan", i_gr_plan_id=pid, gr_no=no, plan_date="2026-08-12", plan_qty=9,
            gr_type="D020004", material_id=40, i_state="RUNNING")
        ins("t_md_production_gr_plan", i_gr_plan_id=pid, line_id=1, prod_order_id=510)
    ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=6102, i_gr_plan_id=9, operation_type="D026012",
        stock_qty_change=9, process_time="2026-08-12 02:00", i_state="RUNNING")
    stk = dict(month="2026-08", material_id="40", material_code="M1", material_desc="m1", unit_id="EA",
               lot_no="LOT1", i_state="RUNNING")
    ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=7000, stock="WH1", closing_qty=10,
        label_no="LB1", **stk)
    ins(bc.STOCK_SOURCE["line"], line_stock_report_closing_id=7100, line="L01", closing_qty=20, **stk)
    ins(bc.STOCK_SOURCE["supplier"], supplier_stock_report_closing_id=7200, supplier="PT60", closing_qty=2.5, **stk)
    # B09c2a (K21): ky INVENTORY 08 da dong (+ ky PRODUCTION cung thang, khong duoc noi). Lich su 6100-6102 (RETURN 6,
    # CANCEL -1, RETURN 9, vat tu M1 qua ke hoach) -> exceptGR 14; ton chot 08 = 10; khong co ton 07 -> ky dau cua kho:
    # monthStartQty 0, currentQty 14, gap -4 (start_known false, K21 in ghi chu)
    # Ton chot lay ma DANH MUC qua material_id (= t_md_material_master.i_material_id): bang chot ghi material_id '40'
    T.q("UPDATE public.t_md_material_master SET i_material_id = i_material_master_id::text")
    for iid, ty in ((1, "INVENTORY"), (2, "PRODUCTION")):
        ins("t_md_period_closing", i_period_closing_item_id=iid, i_item=ty, i_rank=iid, i_type=ty, i_state="RUNNING")
        ins("t_period_closing", period_closing_id=100 + iid, i_period_closing_item_id=iid, month="2026-08",
            start_time="2026-07-31 10:00", process_time="2026-08-31 10:00", status="DONE", i_state="RUNNING",
            number_of_run=1)
    # B04b1 (K22): lan kiem 6600 theo ke hoach nhap 7600, kiem 05/06 03:00 UTC (= 10:00 VN) — API co them mot dong
    # pk null (ke hoach chua kiem, khong vao phep so). K23: phieu PM 12100 lam xong (pk API), 12101 SAVED chua lam
    # ke hoach 07/08 KHONG co trong API -> chi ghi chu "kho them 1 phieu", van DAT (cho H20)
    ins("t_md_good_receipt_plan", i_gr_plan_id=7600, gr_no="GR7600", plan_date="2026-06-03", plan_qty=100,
        gr_type="D020001", material_id=40, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=7600, supplier_id=60, pur_order_no="PUR7600")
    ins("t_inspection_gr_result", inspection_id=6600, inspection_time="2026-06-05 03:00", i_dte_log_i="2026-06-05 01:00",
        qty=100, sample_qty=5, ng_qty=2, qc_result="D024002", i_state="RUNNING")
    ins("t_inspection_gr_plan_result", inspection_id=6600, i_gr_plan_id=7600)
    ins("t_pm_result", pm_result_id=12100, pm_no="PR1", actual_pm_date="2026-07-08", pm_plan_date="2026-07-08",
        app_status="D018003", i_pm_result=True, i_state="RUNNING")
    ins("t_pm_result", pm_result_id=12101, pm_no="PR2", actual_pm_date="", pm_plan_date="2026-07-08",
        app_status="D018001", i_state="RUNNING")
    D.ins("t_md_production_order", i_prod_order_id=520, i_prod_order_no="PO20", line_id=1, model_id=42,
          i_plan_date="2026-07-20", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=30, i_actual_qty=30,
          i_state="RUNNING")
    D.ins("t_md_work_calendar_summary", i_work_calendar_summary_id=5200, process_id=10, work_date="2026-07-02",
          i_shift_code="D001001", i_type="D045001", work_time=14400, rest_time=0, over_time=0, start_time="07:30",
          end_time="11:30", over_type_type="N", i_state="RUNNING")
    # B09c2b2 (K21 DJVN 07): vat tu nhu raw that — bang chot ghi '9664504080 IndB' VA '9664504080 INDB' cung material_id
    # R002977, danh muc '9664504080 INDB' -> kho mot khoa, khop API. Ky 06 + 07 da dong; ton chot 06 = 50 (dau ky
    # 07), nhap 20 qua nhan 960, ton chot 07 = 30 + 12 = 42 -> currentQty 70, gap -28 (khac 0 nhu 25 o DJVN that)
    D.ins("t_md_material_master", i_material_master_id=60, i_code="9664504080 INDB", i_name="indb", i_state="RUNNING",
          i_material_id="R002977")
    D.ins("t_label", label_id=960, label_detail_id=9600, label_no="DL960", i_state="RUNNING")
    D.ins("t_label_detail", label_detail_id=9600, i_material_id=60, i_state="RUNNING")
    D.ins("t_md_period_closing", i_period_closing_item_id=1, i_item="INVENTORY", i_rank=1, i_type="INVENTORY",
          i_state="RUNNING")
    for pid, mo, st, en in ((201, "2026-06", "2026-05-31 10:00", "2026-06-30 10:00"),
                            (202, "2026-07", "2026-06-30 10:00", "2026-07-31 10:00")):
        D.ins("t_period_closing", period_closing_id=pid, i_period_closing_item_id=1, month=mo, start_time=st,
              process_time=en, status="DONE", i_state="RUNNING", number_of_run=1)
    D.ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=6200, label_id=960, operation_type="D026001",
          stock_qty_change=20, process_time="2026-07-10 02:00", i_state="RUNNING")
    for sid, mo, code, q in ((7300, "2026-06", "9664504080 INDB", 50), (7301, "2026-07", "9664504080 IndB", 30),
                             (7302, "2026-07", "9664504080 INDB", 12)):
        D.ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=sid, month=mo, material_id="R002977",
              material_code=code, material_desc="indb", unit_id="EA", closing_qty=q, stock="WH1",
              label_no="DLB%d" % sid, i_state="RUNNING")


def po_row(i, d, plan, actual, loi=0.0):
    return {"pk": {"id": i}, "planDate": d, "planQty": plan, "actualQty": actual, "defectQty": loi,
            "line": {"code": "L01"}, "modelId": {"parentCode": {"code": "M1"}}}


def defect_row(i, d, reg, qty):
    return {"processDefect": {"pk": {"id": i}, "defectDate": d, "registerType": {"code": reg}, "defectQty": qty,
                              "workStation": {"process": {"line": {"code": "L01"}}},
                              "defectSymptomDetail": {"code": "S1"}}}


def write_fake(root, loss_secs=1800, loi510=4.0, ex_gr=14.0):
    """Snapshot gia khop seed(). API khong ghi AUTO (2102); phieu D019001 GR9 (RETURN 9, kho co dong RT) va GR10
    (actualQty null, kho khong co dong)."""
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
    write_rec(root, tms, "grs", "/api/rest/v1/gr/production/search", period("2026-08-01", "2026-08-31"),
              [{"grNo": "GR2", "planDate": "2026-08-11", "actualQty": 4.0, "grStatus": {"code": "D019002"}},
               {"grNo": "GR5", "planDate": "2026-08-13", "actualQty": 5.0, "grStatus": {"code": "D019003"}},
               {"grNo": "GR9", "planDate": "2026-08-12", "actualQty": 9.0, "grStatus": {"code": "D019001"}},
               {"grNo": "GR10", "planDate": "2026-08-12", "actualQty": None, "grStatus": {"code": "D019001"}}])
    m = [["month", "2026-08"], ["page", "0"], ["size", "500"]]
    write_rec(root, tms, "wh", "/api/rest/v1/stock-closing-report/search", m,
              [{"material": {"code": "M1"}, "bin": {"code": "B1"}, "closingQty": 10.0, "monthStartQty": 0.0,
                "grToWH": 0.0, "exceptGR": ex_gr, "adjustIncrease": 0.0, "giToLine": 0.0, "exceptGI": 0.0,
                "adjustDecrease": 0.0, "currentQty": 14.0, "gap": -4.0}])
    write_rec(root, tms, "ln", "/api/rest/v1/line-stock-report/search", m,
              [{"material": {"code": "M1"}, "line": {"code": "L01"}, "closingQty": 20.0}])
    write_rec(root, tms, "sp", "/api/rest/v1/supplier-stock-report/search", m,
              [{"material": {"code": "M1"}, "supplier": {"code": "PT60"}, "closingQty": 2.5}])
    cal = lambda i, d, mins: {"pk": {"id": i}, "workDate": d, "workTime": mins,  # noqa: E731
                              "process": {"line": {"code": "L01"}}}
    write_rec(root, tms, "cal", "/api/rest/v1/work-calendar/search", period("2026-08-01", "2026-08-31"),
              [{"workTime": 210, "workCalendarSummaryItem": [cal(5100, "2026-08-05", 210)]}])
    # B04b1: K22 IQC TMS 06, K23 PM TMS 07 (khop seed)
    write_rec(root, tms, "iqc", "/api/rest/v1/inspection/search", period("2026-06-01", "2026-06-30"),
              [{"pk": {"id": 6600}, "qty": 100.0, "ngQty": 2.0, "inspectionTime": None,
                "goodReceiptPlan": {"planDate": "2026-06-03"}},
               {"pk": None, "qty": 0.0, "ngQty": 0.0, "goodReceiptPlan": {"planDate": "2026-06-20"}}])
    write_rec(root, tms, "pm", "/api/rest/v1/pm-result/search", period("2026-07-01", "2026-07-31"),
              [{"pk": {"id": 12100}, "pmNo": "PR1", "pmResult": True, "approvalStatus": {"code": "D018003"}}])
    d7 =period("2026-07-01", "2026-07-31")
    write_rec(root, dj, "po", "/api/rest/v1/productionOrder/search", d7, [po_row(520, "2026-07-20", 30, 30)])
    write_rec(root, dj, "df", "/api/rest/v1/process-defect/search-v2", d7, paged([], 0, 0))
    write_rec(root, dj, "lm", "/api/rest/v1/loss-time/machine/search-v2", d7, paged([], 0, 0))
    write_rec(root, dj, "cal", "/api/rest/v1/work-calendar/search", d7,
              [{"workItems": 1, "workCalendarSummaryItem": [cal(5200, "2026-07-02", 240)]}])
    # K21 DJVN 07: API tra theo NHAN (hai nhan cua cung vat tu), ma danh muc 'INDB'
    z = {c: 0.0 for c in ca.STOCK_PERIOD_COLS}
    write_rec(root, dj, "wh", "/api/rest/v1/stock-closing-report/search",
              [["month", "2026-07"], ["page", "0"], ["size", "500"]],
              [dict(z, material={"code": "9664504080 INDB"}, monthStartQty=50.0, grToWH=20.0, currentQty=70.0,
                    closingQty=30.0, gap=-40.0),
               dict(z, material={"code": "9664504080 INDB"}, closingQty=12.0, gap=12.0)])


CODES = frozenset("K%02d" % i for i in range(1, 24))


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
        check("snapshot gia khop fixture -> 23/23 DAT, ma 0 (rc=%s)\n%s" % (rc, "\n".join(lines)),
              rc == 0 and len(dat) == 23 and lines[-1].startswith("KET QUA: DAT 23/23"))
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
        check("K16: phieu GR1 cong ca dong thang 09 (12)", any(ln.startswith("K16 DAT") and "qty kho 12 / API 12" in ln
                                                               for ln in lines))
        # B04k + B04l: GR5 chi co dong RT (RETURN 6 + CANCEL -1), GR9 D019001 RETURN 9, GR10 null -> 4 + 5 + 9 = 18.
        # Kiem so khoa va qty: bo lai loc D019001 van DAT (mat GR9 ca hai phia) nhung ra 2 khoa / 9
        k17 = [ln for ln in lines if ln.startswith("K17")]
        check("K17 (B04l): so moi phieu ke ca D019001 -> 4 khoa, qty kho 18 / API 18 %s" % k17,
              k17 and k17[0].startswith("K17 DAT") and "4 khoa" in k17[0] and "qty kho 18 / API 18" in k17[0])
        check("K17: ghi chu dem phieu theo trang thai",
              any("4 phieu API (trang thai D019001 2, D019002 1, D019003 1)" in ln for ln in lines))
        check("K17: khong con ghi chu 'rieng D019001'", not any("rieng D019001" in ln for ln in lines))
        # B09c2a: K21 so 10 cot theo vat tu; ky dau cua kho -> ghi chu start_known
        # B09c2b2: + DJVN 07 — 'IndB' / 'INDB' cung material_id thanh MOT khoa danh muc, gap -28 khac 0 khop API
        k21 = [ln for ln in lines if ln.startswith("K21")]
        check("K21 DAT: TMS 08 exceptGR 14, currentQty 14, closingQty 10, gap -4; DJVN 07 dau 50, nhap 20, ton 42, "
              "gap -28; 2 khoa %s" % k21,
              k21 and k21[0].startswith("K21 DAT") and "2 khoa" in k21[0]
              and "FAC01 2026-08 exceptGR kho 14 / API 14" in k21[0]
              and "FAC01 2026-08 currentQty kho 14 / API 14" in k21[0]
              and "FAC01 2026-08 closingQty kho 10 / API 10" in k21[0] and "FAC01 2026-08 gap kho -4 / API -4" in k21[0]
              and "DJVN1 2026-07 monthStartQty kho 50 / API 50" in k21[0]
              and "DJVN1 2026-07 grToWH kho 20 / API 20" in k21[0]
              and "DJVN1 2026-07 closingQty kho 42 / API 42" in k21[0]
              and "DJVN1 2026-07 gap kho -28 / API -28" in k21[0])
        check("K21 kho DJVN 07: mot khoa ma danh muc '9664504080 INDB' (khong 'IndB')",
              lr.psql("SELECT string_agg(material_code || ':' || closing_qty, ',') FROM mes_core.fact_stock_period "
                      "WHERE month = '2026-07'", DJVN) == ["9664504080 INDB:42"])
        check("K21 ghi chu ky khong co ton chot thang truoc: chi TMS 08 (DJVN 07 co ton 06)",
              any("ghi chu: FAC01: ky 2026-08 khong co ton chot thang truoc" in ln for ln in lines)
              and not any("DJVN1: ky 2026-07 khong co ton chot" in ln for ln in lines))
        # B04b1: K22 theo lan kiem (pk API = src_id), dong pk null bo khoi phep so; K23 theo pk, phieu kho ngoai API
        # chi ghi chu
        k22 = [ln for ln in lines if ln.startswith("K22")]
        check("K22 DAT: 1 lan kiem, qty 100, NG 2; ghi chu 1 dong pk null %s" % k22,
              k22 and k22[0].startswith("K22 DAT") and "1 khoa" in k22[0] and "qty kho 100 / API 100" in k22[0]
              and "ng kho 2 / API 2" in k22[0] and any("API 1 dong pk null" in ln for ln in lines))
        k23 = [ln for ln in lines if ln.startswith("K23")]
        check("K23 DAT: 1 phieu da lam; ghi chu kho them 1 phieu D018001 chua lam %s" % k23,
              k23 and k23[0].startswith("K23 DAT") and "phieu kho 1 / API 1" in k23[0] and "lam kho 1 / API 1" in k23[0]
              and any("kho them 1 phieu ke hoach 2026-07 ngoai tap API (D018001 chua lam 1)" in ln for ln in lines))
        snap4 = os.path.join(tmp, "snap4")
        write_fake(snap4, ex_gr=15.0)
        rc4, l4 = run_capture(snap4)
        sai = [ln[:3] for ln in l4 if ln[:3] in CODES and " SAI " in ln]
        check("API exceptGR 15 (kho 14) -> ma 1, chi K21 SAI, in so that (%s)" % sai,
              rc4 == 1 and sai == ["K21"]
              and any("LECH K21 khoa=FAC01 2026-08 M1 cot=exceptGR kho=14 API=15" in ln for ln in l4))
        real_kinds = ca.GR_KINDS
        try:
            ca.GR_KINDS = ("GR",)
            rc_rt, rt_lines = run_capture(snap)
        finally:
            ca.GR_KINDS = real_kinds
        sai = [ln[:3] for ln in rt_lines if ln[:3] in CODES and " SAI " in ln]
        check("dot bien bo 'RT' khoi _gr_kho -> ma 1, chi K17 SAI (%s)" % sai, rc_rt == 1 and sai == ["K17"])
        # ---- B08: cung snapshot, so kho tu bang gop facts_daily_* -> 23/23 DAT, cung dong so nhu bang goc
        core_lines = lines
        lines = []
        rc = ca.run(snap, out=lines.append, nguon="facts")
        check("facts: snapshot gia -> 23/23 DAT, ma 0 (rc=%s)\n%s" % (rc, "\n".join(lines)),
              rc == 0 and lines[-1].startswith("KET QUA: DAT 23/23") and "(facts_daily)" in lines[-1]
              and any(ln.startswith("SO KHO: K01-K17 tu bang gop") for ln in lines))
        _k = lambda ls: [ln for ln in ls if ln[:3] in CODES]  # noqa: E731
        check("facts: moi dong K01..K23 giong het nguon core (so + ghi chu)",
              _k(lines) == _k(core_lines) and len(_k(lines)) == 23)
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
