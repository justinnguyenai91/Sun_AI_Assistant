# -*- coding: utf-8 -*-
"""B10b-2a — truy_vet tren SQL THAT: container tam, hai DB raw fixture (TMS / DJVN, id nhan / PO / vat tu CO Y trung
nhau) dung mes_core (core_98_kg_tt) roi sun_core, truy tren view core.kg_tt_* / kg_node / kg_edge qua PREPARE / EXECUTE
($n nhu driver). Doi chieu tinh tay + truy van DOC LAP (JOIN thang, khong dung SQL cua truy_vet): nguoc nhan SP -> PO /
line / model / nhan VT / lo / vat tu / NCC; xuoi lo dung o 2 PO -> moi nhan SP; nhan chi o nha may kia; nhan khong PO;
PO vuot tran; chuoi doc qua $n khong pha kho. Dot bien SQL (bo loc nha may o tim nhan / o canh xuat, tran - 1, dao chieu
canh nhan_sp_thuoc_po) -> ket qua sai bi bat.

Chay:  python tests/test_truy_vet_db.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import datetime as dt
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import truy_vet as tv  # noqa: E402
from _core_base import insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n = 0
T, D = "raw_tms_20260918", "raw_djvn_20260918"
SAVED = ENV_KEYS + (bc.READER_PW_ENV, "DW_BUILD_LOCK_TIMEOUT")
CORE = bsc.CORE_DB


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- run qua PREPARE / EXECUTE
def _lit(v):
    if isinstance(v, (list, tuple)):
        # chi mang id (bigint[]) — truy_vet khong truyen mang chuoi
        return "ARRAY[%s]::bigint[]" % ", ".join(str(int(x)) for x in v) if v else "'{}'::bigint[]"
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return lr._lit(str(v))


def run(sql, params):
    """Nhu driver that: $n la tham so (PREPARE / EXECUTE), khong noi chuoi vao SQL."""
    run.calls += 1
    return [tuple(ln.split("|")) for ln in lr.psql("PREPARE p AS %s; EXECUTE p(%s)" % (
        sql, ", ".join(_lit(x) for x in params)), CORE)]


run.calls = 0


def q(sql):
    return lr.psql(sql, CORE)


# --------------------------------------------------------------------------- seed
def seed_tv():
    ts = "2026-09-30 18:00"  # UTC -> ngay VN 2026-10-01
    for db, fac in ((T, "FAC01"), (D, "DJVN1")):
        lr.psql("UPDATE public.t_label SET i_dte_log_i = '2026-09-01 20:00'", db)
    ins = lambda t, **kw: insert(T, t, "FAC01", **kw)  # noqa: E731
    ind = lambda t, **kw: insert(D, t, "DJVN1", **kw)  # noqa: E731

    def lab(i, lid, did, no, lot=None):
        i("t_label", label_id=lid, label_detail_id=did, label_no=no, lot_no=lot, i_state="RUNNING", i_dte_log_i=ts)

    def sp(i, lid, sdid, no):
        lab(i, lid, 22001, no)
        i("t_serial_label", label_id=lid, label_detail_id=sdid, epass_no="EP%d" % lid)

    def gi(i, rid, plan, lid, d):
        i("t_good_issue_result", gi_result_id=rid, i_gi_plan_id=plan, label_id=lid, label_no="G%d" % lid, bin_id=1,
          gi_qty=1, i_good_issue_date=d, i_state="RUNNING")

    for i in (ins, ind):
        i("t_label_detail", label_detail_id=22001, i_material_id=42, i_state="RUNNING")
        i("t_label_detail", label_detail_id=9110, i_material_id=40, i_state="RUNNING")
        i("t_serial_label_detail", label_detail_id=21001, i_prod_order_id=500, generate_qty=1)
    # ---- TMS
    ins("t_serial_label_detail", label_detail_id=21002, i_prod_order_id=502, generate_qty=1)  # PO DELETED
    ins("t_serial_label_detail", label_detail_id=21006, i_prod_order_id=501, generate_qty=1)  # PO HIDDEN (con trong kho)
    sp(ins, 20001, 21001, "TL20001")
    sp(ins, 20005, 21002, "TL20005")                     # khong canh PO
    for k in range(20101, 20113):                        # PO 500 co 13 nhan SP > tran 5
        sp(ins, k, 21001, "TL%d" % k)
    sp(ins, 20201, 21006, "TL20201")
    lab(ins, 9010, 9110, "TL9010", "LOT10")
    lab(ins, 9016, 9110, "TL9016", "LOT10")
    lab(ins, 9017, 9110, "TL9017", "LOT10")
    ins("t_md_good_issue_plan", i_gi_plan_id=812, gi_no="GI812", plan_date="2026-09-01", plan_qty=5,
        gi_type="D020005", material_id=40, i_state="RUNNING")
    ins("t_md_production_gi_plan", i_gi_plan_id=812, line_id=2, i_prod_order_id=501)
    gi(ins, 8110, 810, 9010, "2026-09-12")
    gi(ins, 8116, 810, 9010, "2026-09-12")              # cung (PO, nhan, ngay) -> 2 luot
    gi(ins, 8118, 810, 9016, "2026-09-13")
    gi(ins, 8119, 812, 9017, "2026-09-14")              # lo LOT10 dung o PO thu hai (501)
    # ---- DJVN: CUNG id 20001 / 9010 / PO 500 / vat tu 40 voi ma khac; DJONLY chi co o DJVN
    sp(ind, 20001, 21001, "DJ20001")
    sp(ind, 20301, 21001, "DJONLY")
    lab(ind, 9010, 9110, "DJ9010", "LOTDJ")
    lab(ind, 9018, 9110, "DJ9018", "LOT10")
    gi(ind, 8110, 810, 9010, "2026-09-12")
    gi(ind, 8120, 810, 9018, "2026-09-12")
    # Nhap mua ke hoach 6900 (seed goc: vat tu 40, NCC 60) -> canh ncc_giao_vat_tu: TMS 2 dong, DJVN 1
    for i, rids in ((ins, (8200, 8201)), (ind, (8200,))):
        for k, rid in enumerate(rids):
            i("t_good_receipt_result", gr_result_id=rid, i_gr_plan_id=6900, label_id=rid, label_no="LB%d" % rid,
              bin_id=1, i_good_receipt_qty=10, i_good_receipt_date="2026-09-0%d" % (5 + k), i_state="RUNNING")


# --------------------------------------------------------------------------- doc lap
def doc_lap_vt(fac, po):
    """(code, lot, so_luot) nhan VT da xuat cho PO — JOIN thang, sap theo code."""
    return [tuple(x.split("|")) for x in q(
        "SELECT n.code, coalesce(n.lot_no, ''), sum(e.n_rows) FROM core.kg_tt_edge e JOIN core.kg_tt_node n "
        "ON n.factory = e.factory AND n.node_type = e.dst_type AND n.node_id = e.dst_id WHERE e.factory = %s "
        "AND e.rel = 'po_xuat_nhan_vt' AND e.src_id = %d GROUP BY n.code, n.lot_no ORDER BY 1" % (lr._lit(fac), po))]


def doc_lap_sp(fac, po):
    return q("SELECT n.code FROM core.kg_tt_edge e JOIN core.kg_tt_node n ON n.factory = e.factory AND "
             "n.node_type = 'nhan_sp' AND n.node_id = e.src_id WHERE e.factory = %s AND e.rel = 'nhan_sp_thuoc_po' "
             "AND e.dst_id = %d ORDER BY 1" % (lr._lit(fac), po))


def doc_lap_ncc(fac, mats):
    return [tuple(x.split("|")) for x in q(
        "SELECT e.dst_id, p.code, sum(e.n_rows) FROM core.kg_edge e JOIN core.kg_node p ON p.factory = e.factory "
        "AND p.node_type = 'partner' AND p.node_id = e.src_id WHERE e.factory = %s AND e.rel = 'ncc_giao_vat_tu' "
        "AND e.dst_id IN (%s) GROUP BY 1, 2 ORDER BY 1, 2" % (lr._lit(fac), ", ".join(str(m) for m in mats)))]


def vt(o):
    return [(x["code"], x["lot_no"] or "", str(x["so_luot_xuat"])) for x in o["nhan_vt"]["nut"]]


# --------------------------------------------------------------------------- ca
def ca_chinh():
    # ---- nguoc TMS
    o = tv.nguoc("FAC01", "TL20001", run)
    check("(a) nguoc TL20001: ok, PO 500 PO1 thang %s" % o.get("po"),
          o["trang_thai"] == "ok" and [(x["id"], x["code"], x["nhan_sp_id"]) for x in o["po"]["nut"]]
          == [(500, "PO1", 20001)] and o["po"]["do_chac"] == "thang")
    check("(a) nguoc: line L01 / model M1 (vat tu cha cua bom 42) %s %s" % (o["line"]["nut"], o["model"]["nut"]),
          [(x["id"], x["code"]) for x in o["line"]["nut"]] == [(1, "L01")]
          and [(x["id"], x["code"]) for x in o["model"]["nut"]] == [(40, "M1")])
    want = [("TL9003", "", "2"), ("TL9010", "LOT10", "2"), ("TL9016", "LOT10", "1")]
    check("(a) nguoc: nhan VT PO 500 = tinh tay = doc lap %s" % vt(o),
          vt(o) == want == doc_lap_vt("FAC01", 500) and o["nhan_vt"]["do_chac"] == "qua_po"
          and o["lo"] == ["LOT10"] and not o["nhan_vt"]["bi_cat"])
    check("(a) nguoc: vat tu M1 (40, 2 nhan) / M2 (42, 1 nhan) %s" % o["vat_tu"]["nut"],
          [(x["id"], x["code"], x["so_nhan_vt"]) for x in o["vat_tu"]["nut"]] == [(40, "M1", 2), (42, "M2", 1)])
    ncc = [(str(x["material_id"]), x["code"], str(x["so_dong_nhap"])) for x in o["ncc"]["nut"]]
    check("(a) nguoc: NCC theo vat tu = doc lap, co PT60 cho vat tu 40 %s" % ncc,
          ncc == doc_lap_ncc("FAC01", [40, 42]) and ("40", "PT60", "2") in ncc
          and [(x["ngay_dau"], x["ngay_cuoi"]) for x in o["ncc"]["nut"] if x["code"] == "PT60"]
          == [(dt.date(2026, 9, 5), dt.date(2026, 9, 6))]
          and o["ncc"]["do_chac"] == "theo_vat_tu")
    # ---- id trung: DJVN 20001 / 9010 / PO 500
    o = tv.nguoc("DJVN1", "DJ20001", run)
    check("(a) nguoc DJVN DJ20001: chi du lieu DJVN = doc lap %s" % vt(o),
          o["trang_thai"] == "ok" and vt(o) == doc_lap_vt("DJVN1", 500)
          and ("DJ9010", "LOTDJ", "1") in vt(o) and ("DJ9018", "LOT10", "1") in vt(o)
          and not any(x[0].startswith("TL90") and x[0] != "TL9003" for x in vt(o)) and o["lo"] == ["LOT10", "LOTDJ"]
          and [(x["material_id"], x["code"], x["so_dong_nhap"]) for x in o["ncc"]["nut"]] == [(40, "PT60", 1)])
    o = tv.nguoc("FAC01", "TL20001", run)
    check("(a) nguoc TMS khong lan DJVN (id 9010 trung)", "DJ9010" not in [x[0] for x in vt(o)]
          and "LOTDJ" not in o["lo"])
    for f, m in (("FAC01", "DJONLY"), ("DJVN1", "TL20001"), ("FAC01", "KHONGCO")):
        o = tv.nguoc(f, m, run)
        check("(a) %s khong co o %s -> khong_tim_thay, khong nhac nha may kia (%s)" % (m, f, o["ly_do"]),
              o["trang_thai"] == "khong_tim_thay" and ("DJVN1" if f == "FAC01" else "FAC01") not in o["ly_do"])
    o = tv.nguoc("FAC01", "TL20005", run)
    check("(a) TL20005 (PO DELETED) -> khong_noi_duoc + ly do", o["trang_thai"] == "khong_noi_duoc"
          and o["ly_do"] == tv.LY_DO_KHONG_PO)
    o = tv.nguoc("FAC01", "TL9010", run)
    check("(a) nguoc ma nhan VT -> goi y truy xuoi", o["trang_thai"] == "khong_tim_thay" and "VAT TU" in o["ly_do"])
    # ---- xuoi
    o = tv.xuoi("FAC01", run, lot_no="LOT10")
    want_sp = ["TL20001"] + ["TL%d" % k for k in range(20101, 20113)]
    check("(a) xuoi LOT10: 3 nhan VT -> PO 500 (2 nhan, 3 luot) / 501 (1, 1) %s" % o["po"]["nut"],
          [x["code"] for x in o["nhan_vt"]["nut"]] == ["TL9010", "TL9016", "TL9017"]
          and [(x["id"], x["so_nhan_vt"], x["so_luot_xuat"]) for x in o["po"]["nut"]] == [(500, 2, 3), (501, 1, 1)]
          and o["po"]["do_chac"] == "qua_po")
    check("(a) xuoi LOT10: moi nhan SP cua 2 PO = doc lap",
          [(x["po_id"], x["code"]) for x in o["nhan_sp"]["nut"]]
          == [(500, c) for c in want_sp] + [(501, "TL20201")]
          and want_sp == doc_lap_sp("FAC01", 500) and doc_lap_sp("FAC01", 501) == ["TL20201"]
          and not o["nhan_sp"]["bi_cat"])
    check("(a) xuoi LOT10: line cua 2 PO (L01 cho 500; 501 o line 2 cung ma L01)",
          [(x["po_id"], x["id"]) for x in o["line"]["nut"]] == [(500, 1), (501, 2)])
    o = tv.xuoi("FAC01", run, lot_no="LOT10", tran=5)
    check("(a) tran 5: nhan SP bi_cat, 5 nut dau theo (PO, ma)",
          o["nhan_sp"]["bi_cat"] and [x["code"] for x in o["nhan_sp"]["nut"]] == want_sp[:5])
    # Ranh N / N + 1 (14 nhan SP): tran 14 khong cat, tran 13 cat dung nhan cuoi
    o14, o13 = (tv.xuoi("FAC01", run, lot_no="LOT10", tran=t) for t in (14, 13))
    check("(a) ranh tran 14 (= so nhan) khong cat / 13 cat dung 1 nhan cuoi",
          not o14["nhan_sp"]["bi_cat"] and len(o14["nhan_sp"]["nut"]) == 14 and o13["nhan_sp"]["bi_cat"]
          and [x["code"] for x in o13["nhan_sp"]["nut"]] == [x["code"] for x in o14["nhan_sp"]["nut"]][:13])
    # Nut nhan doi trong kho (kg_tt_node khong UNIQUE; --check bao SAI nhung truy vet khong duoc nhan dong)
    truoc = tv.nguoc("FAC01", "TL20001", run), tv.xuoi("FAC01", run, lot_no="LOT10")
    q("INSERT INTO core_tms.kg_tt_node SELECT * FROM core_tms.kg_tt_node WHERE node_id IN (9010, 20101)")
    try:
        sau = tv.nguoc("FAC01", "TL20001", run), tv.xuoi("FAC01", run, lot_no="LOT10")
        check("(a) nut nhan doi -> ket qua y het, khong nhan dong", sau == truoc)
    finally:
        q("DELETE FROM core_tms.kg_tt_node a USING core_tms.kg_tt_node b WHERE a.ctid > b.ctid "
          "AND a.node_type = b.node_type AND a.node_id = b.node_id")
    o = tv.xuoi("DJVN1", run, lot_no="LOT10")
    check("(a) xuoi DJVN LOT10: chi DJ9018 -> PO 500 DJVN -> DJ20001 / DJONLY",
          [x["code"] for x in o["nhan_vt"]["nut"]] == ["DJ9018"]
          and [x["code"] for x in o["nhan_sp"]["nut"]] == ["DJ20001", "DJONLY"])
    o = tv.xuoi("FAC01", run, label_no="TL9017")
    check("(a) xuoi nhan VT TL9017 -> PO 501 -> TL20201", [x["id"] for x in o["po"]["nut"]] == [501]
          and [x["code"] for x in o["nhan_sp"]["nut"]] == ["TL20201"])
    check("(a) xuoi lo chi o DJVN tu TMS -> khong_tim_thay",
          tv.xuoi("FAC01", run, lot_no="LOTDJ")["trang_thai"] == "khong_tim_thay")
    # ---- chuoi doc qua $n
    ne = q("SELECT (SELECT count(*) FROM core.kg_tt_node) || '|' || (SELECT count(*) FROM core.kg_tt_edge)")
    for m in ("TL20001'; DROP TABLE mes_core.kg_tt_node; --", "$1", "a\\'b", "' OR '1'='1", "모델", " TL20001",
              "TL20001 ", " TL20001", "%s%d", "A" * 100):
        try:
            o = tv.nguoc("FAC01", m, run)
            ok = o["trang_thai"] == "khong_tim_thay"
        except Exception as e:  # noqa: BLE001
            print("     (%r: %s: %s)" % (m[:30], type(e).__name__, e))
            ok = False
        check("(a) ma doc %r qua $n: 0 khop, khong loi SQL" % (m[:30],), ok)
        try:
            ok = tv.xuoi("FAC01", run, lot_no=m)["trang_thai"] == "khong_tim_thay"
        except Exception:  # noqa: BLE001
            ok = False
        check("(a) lo doc %r qua $n: 0 khop" % (m[:30],), ok)
    check("(a) kho con nguyen sau chuoi doc",
          q("SELECT (SELECT count(*) FROM core.kg_tt_node) || '|' || (SELECT count(*) FROM core.kg_tt_edge)") == ne)


def dot_bien():
    goc = {k: getattr(tv, k) for k in ("sql_tim_nhan", "sql_nhan_vt_cua_po", "sql_nhan_sp_cua_po",
                                       "sql_po_cua_nhan_sp")}

    def thay(ten, a, b):
        f = goc[ten]

        def moi(*x, **kw):
            s = f(*x, **kw)
            if a not in s:
                raise AssertionError("khong tim thay chuoi dot bien %r trong %s" % (a, ten))
            return s.replace(a, b)
        setattr(tv, ten, moi)

    try:
        thay("sql_tim_nhan", "n.factory = $1::text AND ", "$1::text IS NOT NULL AND ")
        o = tv.nguoc("FAC01", "DJONLY", run)
        check("(b) dot bien bo nha may o tim nhan -> DJONLY lot vao TMS (bat)", o["trang_thai"] != "khong_tim_thay")
        setattr(tv, "sql_tim_nhan", goc["sql_tim_nhan"])
        thay("sql_nhan_vt_cua_po", "WHERE e.factory = $1::text AND", "WHERE $1::text IS NOT NULL AND")
        o = tv.nguoc("FAC01", "TL20001", run)
        check("(b) dot bien bo nha may o canh xuat -> lech doc lap (bat) %s" % vt(o),
              vt(o) != doc_lap_vt("FAC01", 500))
        setattr(tv, "sql_nhan_vt_cua_po", goc["sql_nhan_vt_cua_po"])
        thay("sql_nhan_sp_cua_po", "LIMIT $3::int", "LIMIT $3::int - 1")
        o = tv.xuoi("FAC01", run, lot_no="LOT10", tran=5)
        check("(b) dot bien tran - 1 -> mat dau hieu bi cat (bat)", not o["nhan_sp"]["bi_cat"])
        setattr(tv, "sql_nhan_sp_cua_po", goc["sql_nhan_sp_cua_po"])
        thay("sql_po_cua_nhan_sp", "e.src_type = 'nhan_sp' AND e.rel = 'nhan_sp_thuoc_po' AND e.dst_type = 'po' "
             "AND e.src_id", "e.src_type = 'po' AND e.rel = 'nhan_sp_thuoc_po' AND e.dst_type = 'nhan_sp' AND e.src_id")
        o = tv.nguoc("FAC01", "TL20001", run)
        check("(b) dot bien dao chieu nhan_sp_thuoc_po -> khong ra PO (bat)", o["trang_thai"] != "ok")
    finally:
        for k, f in goc.items():
            setattr(tv, k, f)
    o = tv.nguoc("FAC01", "TL20001", run)
    check("(b) tra lai ham goc -> ket qua dung lai", o["trang_thai"] == "ok" and vt(o) == doc_lap_vt("FAC01", 500))


def ke_hoach_index():
    """B10b-2c vong 2: view core.kg_tt_node co factory la HANG -> index (factory, ...) cua bang con chi quet het duoc
    (sun_dw that: sql_nhan_sp_cua_po 49-60 s, sql_nhan_vt_cua_po 22 s). Bang con phai co index node_type dung dau va
    ke hoach cua cac cau truy theo id / lo phai dung no. Du lieu mau vai dong thi planner chon gi cung re -> them 200k
    nut gia (id / ma / lo rieng, khong noi canh nao) cho bang con co kich co gan that roi ANALYZE. Chay SAU ca_chinh /
    dot_bien: nut gia khong anh huong cac ca do."""
    for s in bc.SUN_CORE_SRC.values():
        ix = q("SELECT indexdef FROM pg_indexes WHERE schemaname = '%s' AND tablename = 'kg_tt_node' ORDER BY 1" % s)
        check("IDX %s.kg_tt_node co (node_type, node_id) (%s)" % (s, ix),
              any(d.endswith("(node_type, node_id)") for d in ix))
        check("IDX %s.kg_tt_node co (node_type, lot_no)" % s, any(d.endswith("(node_type, lot_no)") for d in ix))
    for s in bc.SUN_CORE_SRC.values():
        q("INSERT INTO %s.kg_tt_node (layer, node_type, node_id, code, name, state, lot_no) SELECT 'thuc_the', "
          "CASE WHEN g %% 2 = 0 THEN 'nhan_sp' ELSE 'nhan_vt' END, 900000000 + g, 'ZZ' || g, NULL, 'RUNNING', "
          "'ZL' || (g / 7) FROM generate_series(1, 200000) g; ANALYZE %s.kg_tt_node" % (s, s))
    po = q("SELECT dst_id FROM core.kg_tt_edge WHERE factory = 'FAC01' AND src_type = 'nhan_sp' ORDER BY 1 LIMIT 1")
    po_vt = q("SELECT src_id FROM core.kg_tt_edge WHERE factory = 'FAC01' AND src_type = 'po' "
              "AND dst_type = 'nhan_vt' ORDER BY 1 LIMIT 1")
    lot = q("SELECT lot_no FROM core.kg_tt_node WHERE factory = 'FAC01' AND lot_no IS NOT NULL ORDER BY 1 LIMIT 1")
    check("ke hoach: co du lieu mau PO / lo (%s %s %s)" % (po, po_vt, lot), bool(po and po_vt and lot))
    if not (po and po_vt and lot):
        return
    for ten, sql, params, idx in (
            ("sql_nhan_sp_cua_po", tv.sql_nhan_sp_cua_po(), ["FAC01", [int(po[0])], 501], "node_type_node_id"),
            ("sql_nhan_vt_cua_po", tv.sql_nhan_vt_cua_po(), ["FAC01", [int(po_vt[0])], 501], "node_type_node_id"),
            ("sql_tim_nhan(lot_no)", tv.sql_tim_nhan("lot_no"), ["FAC01", "nhan_vt", lot[0], 501],
             "node_type_lot_no")):
        plan = "\n".join(q("PREPARE p AS %s; EXPLAIN EXECUTE p(%s)" % (
            sql, ", ".join(_lit(x) for x in params))))
        check("ke hoach %s dung index kg_tt_node_%s_idx%s" % (ten, idx, "" if "kg_tt_node_%s_idx" % idx in plan
                                                               else "\n" + plan), "kg_tt_node_%s_idx" % idx in plan)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b10b2a_")
    saved = {k: os.environ.get(k) for k in SAVED}
    try:
        os.environ.pop(bc.READER_PW_ENV, None)
        os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        if not start_container(cname, check):
            return
        for db, fac in ((T, "FAC01"), (D, "DJVN1")):
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
        seed_tv()
        bc.build_db(T, "FAC01")
        bc.build_db(D, "DJVN1")
        check("dung sun_core -> 0", bsc.main(["--dest", tmp]) == 0)
        r = q("SELECT factory || ':' || count(*) FROM core.kg_tt_node GROUP BY factory ORDER BY 1")
        check("core.kg_tt_node co ca hai nha may %s" % r, len(r) == 2)
        ca_chinh()
        dot_bien()
        ke_hoach_index()
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan docker — khong co docker")
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
