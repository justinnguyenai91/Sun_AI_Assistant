# -*- coding: utf-8 -*-
"""B10b-1a (G10b.2, luat chu SP H16 08/10): graph THUC THE PO/GI — mes_core.kg_tt_node / kg_tt_edge (core_98_kg_tt.sql).

Ca: (s) tinh: hang so (3 rel, do chac qua_po, layer thuc_the), thu tu file (sau n7, truoc core_99), ALL_TABLES giu
kg_node / kg_edge cuoi, SQL dung CUNG dieu kien canh xuat (_KG_MOVE_OK + _KG_PO) va CUNG bieu thuc ngay nhan
(KG_TT_LABEL_DATE), phep tinh lai doc lap khong dung cac hang do; cot cam.
(a) TMS: nhan DELETED / dot in DELETED bo, state la (DELETE) giu; PO DELETED (502) / PO nha may khac trung id / PO NULL
-> nut khong canh, --check dem; PO lay tu dot in SERIAL (khong tu t_label.label_detail_id); xuat DELETED / nhan xuat
DELETED / xuat cho PO DELETED / nhan nha may khac -> khong nut; nhan vat tu khong lo / khong vat tu; nhan vua SP vua VT;
hai luot xuat cung ngay gop n_rows 2; id trung nha may khac (FAC02) khong lot; --check sach, stats dung tinh tay.
DJVN: nhan tro PO truoc go-live -> khong canh, M1 thap chi WARNING; xuat truoc go-live bo.
(b) hong: dot bien core_98_kg_tt (bo loc DELETED, bo nha may khi noi, dao chieu canh, n_rows + 1, bo nha may PO, doi
kieu cot) va phep tinh lai bo loc PO -> --check SAI; sua tay kho (xoa nut po, nhan doi nut) -> SAI; kg_node / kg_edge
cu khong doi khi co / khong co core_98_kg_tt.

Chay:  python tests/test_build_core_kg_tt.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import SENT, insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, logs_of, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n = 0
TT = "core_98_kg_tt.sql"
# KHOAN-76: these read kg_tt_node, so a build without core_98_kg_tt drops them too.
TT_DEPENDENTS = ("core_98_lot.sql", "core_98_serial_defect.sql")
T, D = "raw_tms_20260918", "raw_djvn_20260918"


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def tt_errs(e):
    return [x[:220] for x in e if x.startswith(("kg_tt_node", "kg_tt_edge"))]


def sql_text():
    with open(os.path.join(bc.SQL_DIR, TT), encoding="utf-8") as f:
        return f.read()


def sql_code():
    # Bo chu thich, gop khoang trang: so chuoi tren ma SQL that
    return re.sub(r"\s+", " ", "\n".join(ln.split("--", 1)[0] for ln in sql_text().splitlines()))


# --------------------------------------------------------------------------- (s) tinh
check("(s) 3 rel dung chieu, do chac qua_po chi o po_xuat_nhan_vt, layer thuc_the",
      bc.KG_TT_RELS == (("nhan_sp", "nhan_sp_thuoc_po", "po"), ("po", "po_xuat_nhan_vt", "nhan_vt"),
                        ("nhan_vt", "nhan_vt_la", "material"))
      and bc.KG_TT_REL_DO_CHAC == {"nhan_sp_thuoc_po": "thang", "po_xuat_nhan_vt": "qua_po", "nhan_vt_la": "thang"}
      and bc.KG_TT_REL_TIME == {"nhan_sp_thuoc_po": "su_kien", "po_xuat_nhan_vt": "su_kien", "nhan_vt_la": "hieu_luc"}
      and bc.KG_TT_LAYER == "thuc_the" and set(bc.KG_TT_DM_TYPES) <= set(bc.KG_NODE_TYPES))
check("(s) ALL_TABLES co kg_tt_*, kg_node / kg_edge van la hai bang cuoi",
      set(bc.KG_TT_TABLES) <= set(bc.ALL_TABLES) and bc.ALL_TABLES[-2:] == ("kg_node", "kg_edge")
      and len(bc.ALL_TABLES) == len(set(bc.ALL_TABLES)))
_names = [os.path.basename(f) for f in bc.sql_files()]
check("(s) core_98_kg_tt chay sau moi core_98_kg*, truoc core_99 %s" % _names[-4:],
      TT in _names and _names.index(TT) > max(i for i, x in enumerate(_names) if x.startswith("core_98_kg") and x != TT)
      and all(_names.index(TT) < i for i, x in enumerate(_names) if x.startswith("core_99")))
_c = sql_code()
_move = bc._kg_sub(bc._KG_MOVE_OK + " AND " + bc._KG_PO, "m").replace(bc.SCHEMA + ".", "mes_core_new.")
check("(s) dieu kien canh xuat GIONG HET po_nhan_vat_tu (2 lan: nut nhan_vt + canh)", _c.count(_move) == 2)
check("(s) ngay nhan GIONG HET KG_TT_LABEL_DATE (nhan SP 2, nhan VT 1)",
      _c.count(bc.KG_TT_LABEL_DATE.format(a="l")) == 2 and _c.count(bc.KG_TT_LABEL_DATE.format(a="t")) == 1)
check("(s) luat nhan song B09c2b6 o ca nut lan canh nhan_sp",
      _c.count("l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'") == 2)
check("(s) moi phep noi nhan / dot in co nha may",
      _c.count("l.i_factory_code = sl.i_factory_code") == 2
      and "sd.i_factory_code = sl.serial_label_detail_factory_code" in _c
      and "sd.i_prod_order_factory_code = :'factory'" in _c and "g.label_factory_code = m.factory" in _c
      and _c.count("t.i_factory_code = g.label_factory_code") == 1 and "t.i_factory_code = n.factory" in _c)
_rc = set(bc._kg_tt_ctes.__code__.co_names) | set(bc._kg_tt_src_sql.__code__.co_names)
check("(s) phep tinh lai doc lap khong dung _KG_MOVE_OK / _KG_PO / KG_TT_LABEL_DATE %s" % sorted(_rc),
      not {"_KG_MOVE_OK", "_KG_PO", "KG_TT_LABEL_DATE", "_kg_sub", "MOVE_TABLE"} & _rc
      and "fact_stock_move" not in bc._kg_tt_src_sql("FAC01")[1] + bc._kg_tt_ctes("FAC01")
      and "fact_production_order" not in bc._kg_tt_ctes("FAC01").replace('"fact_production_order"', ""))
check("(s) cot cam kg_tt_node co re_print_reason / remark / reason",
      {"re_print_reason", "remark", "reason"} <= bc.FORBIDDEN_BY_TABLE[bc.KG_TT_NODE_TABLE]
      and not any(x in _c.lower() for x in ("re_print_reason", "remark", "i_usr_log")))


# --------------------------------------------------------------------------- seed
def seed_tt(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ts = "2026-09-30 18:00"  # UTC -> ngay VN 2026-10-01
    # Ngay nhan co dinh (seed goc de now())
    lr.psql("UPDATE public.t_label SET i_dte_log_i = '2026-09-01 20:00'", db)

    def lab(lid, did, **kw):
        ins("t_label", **dict(dict(label_id=lid, label_detail_id=did, label_no="TL%d" % lid, i_state="RUNNING",
                                   i_dte_log_i=ts, re_print_reason="%s_re_print_reason" % SENT), **kw))

    def det(did, mid, **kw):
        ins("t_label_detail", **dict(dict(label_detail_id=did, i_material_id=mid, i_state="RUNNING",
                                          remark="%s_remark" % SENT, reason="%s_reason" % SENT), **kw))

    def sp(lid, did, sdid, **kw):
        lab(lid, did, **kw)
        ins("t_serial_label", label_id=lid, label_detail_id=sdid, epass_no="EP%d" % lid)

    def sd(sdid, po, **kw):
        ins("t_serial_label_detail", **dict(dict(label_detail_id=sdid, i_prod_order_id=po, generate_qty=1), **kw))

    def gi(rid, plan, lid, d, **kw):
        ins("t_good_issue_result", **dict(dict(gi_result_id=rid, i_gi_plan_id=plan, label_id=lid, label_no="G%d" % lid,
                                               bin_id=1, gi_qty=1, i_good_issue_date=d, i_state="RUNNING"), **kw))
    det(22001, 42)
    det(22002, 42, i_state="DELETED")
    det(22003, 42, i_state="HIDDEN")
    sd(21001, 500)
    sd(21002, 502)                                   # PO DELETED
    sd(21003, 500, i_prod_order_factory_code="FAC02")  # PO nha may khac trung id
    sd(21004, None)                                  # khong PO
    sp(20001, 22001, 21001)                          # nhan_sp -> PO 500
    sp(20002, 22001, 21001, i_state="DELETED")       # nhan DELETED -> bo
    sp(20003, 22002, 21001)                          # dot in DELETED -> bo
    sp(20004, 22001, 21001, i_state="DELETE")        # gia tri la: khong phai DELETED -> giu, log
    sp(20005, 22001, 21002)
    sp(20006, 22001, 21003)
    sp(20007, 22001, 21004)
    sp(20008, 22003, 21001)                          # dot in t_label 22003 (HIDDEN) khac dot in serial 21001
    # id trung o nha may khac (raw khong loc o fixture): khong duoc lot vao FAC01
    insert(db, "t_label", "FAC02", label_id=20009, label_detail_id=22001, label_no="X", i_state="RUNNING",
           i_dte_log_i=ts, label_detail_factory_code=fac)
    insert(db, "t_serial_label", "FAC02", label_id=20009, label_detail_id=21001, serial_label_detail_factory_code=fac)
    # nhan serial FAC01 tro t_label chi co o FAC02 -> khong nut
    insert(db, "t_serial_label", fac, label_id=20010, label_detail_id=21001)
    insert(db, "t_label", "FAC02", label_id=20010, label_detail_id=22001, label_no="Y", i_state="RUNNING",
           i_dte_log_i=ts, label_detail_factory_code=fac)
    # Nhan vat tu: 9010 co lo (vat tu 40), 9015 khong noi duoc vat tu, 9011/9012/9013/9014 khong nut
    lab(9010, 9110, lot_no="LOT10")
    det(9110, 40)
    insert(db, "t_label", "FAC02", label_id=9010, label_detail_id=9110, label_no="Z", lot_no="LOTX", i_state="RUNNING",
           i_dte_log_i=ts)
    lab(9011, 9110, lot_no="L11")
    lab(9012, 9110, lot_no="L12", i_state="DELETED")
    lab(9013, 9110, lot_no="L13")
    insert(db, "t_label", "FAC02", label_id=9014, label_detail_id=9110, label_no="W", lot_no="L14", i_state="RUNNING",
           i_dte_log_i=ts)
    lab(9015, None, lot_no="L15")
    ins("t_md_good_issue_plan", i_gi_plan_id=811, gi_no="GI811", plan_date="2026-09-01", plan_qty=5,
        gi_type="D020005", material_id=40, i_state="RUNNING")
    ins("t_md_production_gi_plan", i_gi_plan_id=811, line_id=1, i_prod_order_id=502)
    gi(8110, 810, 9010, "2026-09-12")
    gi(8116, 810, 9010, "2026-09-12")                # cung (PO, nhan, ngay) -> n_rows 2
    gi(8111, 810, 9011, "2026-09-12", i_state="DELETED")
    gi(8112, 810, 9012, "2026-09-12")                # nhan DELETED -> move_filter bo
    gi(8113, 811, 9013, "2026-09-12")                # xuat cho PO DELETED
    gi(8114, 810, 9014, "2026-09-12", label_factory_code="FAC02")  # nhan nha may khac
    gi(8115, 810, 9015, "2026-09-14")
    gi(8117, 810, 20001, "2026-09-13")               # nhan SP xuat cho PO -> vua nhan_sp vua nhan_vt


def node_rows(db):
    return lr.psql("SELECT coalesce(string_agg(node_type || ':' || node_id || ':' || coalesce(code, '-') || ':' || "
                   "coalesce(state, '-') || ':' || coalesce(lot_no, '-'), ',' ORDER BY node_type, node_id), '') "
                   "FROM mes_core.kg_tt_node", db)[0]


def edge_rows(db):
    return lr.psql("SELECT coalesce(string_agg(src_id || ':' || rel || ':' || dst_id || ':' || n_rows || ':' || "
                   "first_date || ':' || coalesce(last_date::text, '-'), ',' ORDER BY rel, src_id, dst_id, first_date),"
                   " '') FROM mes_core.kg_tt_edge", db)[0]


WANT_N = ("nhan_sp:20001:TL20001:RUNNING:-,nhan_sp:20004:TL20004:DELETE:-,nhan_sp:20005:TL20005:RUNNING:-,"
          "nhan_sp:20006:TL20006:RUNNING:-,nhan_sp:20007:TL20007:RUNNING:-,nhan_sp:20008:TL20008:RUNNING:-,"
          "nhan_vt:9003:TL9003:RUNNING:-,nhan_vt:9010:TL9010:RUNNING:LOT10,nhan_vt:9015:TL9015:RUNNING:L15,"
          "nhan_vt:20001:TL20001:RUNNING:-")
WANT_E = ("20001:nhan_sp_thuoc_po:500:1:2026-10-01:2026-10-01,20004:nhan_sp_thuoc_po:500:1:2026-10-01:2026-10-01,"
          "20008:nhan_sp_thuoc_po:500:1:2026-10-01:2026-10-01,"
          "9003:nhan_vt_la:42:1:2026-09-02:-,9010:nhan_vt_la:40:1:2026-10-01:-,20001:nhan_vt_la:42:1:2026-10-01:-,"
          "500:po_xuat_nhan_vt:9003:1:2026-09-10:2026-09-10,500:po_xuat_nhan_vt:9003:1:2026-09-11:2026-09-11,"
          "500:po_xuat_nhan_vt:9010:2:2026-09-12:2026-09-12,500:po_xuat_nhan_vt:9015:1:2026-09-14:2026-09-14,"
          "500:po_xuat_nhan_vt:20001:1:2026-09-13:2026-09-13")
WANT_COVER = dict(m1=(3, 6), m4=(3, 6), no_po=1, po_other_factory=1, po_not_live=1, gi_rows=7, gi_no_label=1,
                  nhan_vt=4, vt_no_lot=2, vt_no_material=1, odd_state=1, sp_and_vt=1)


def mutated(pairs, drop=False):
    """Thu muc SQL tam (mkdtemp) = ban sao SQL_DIR, core_98_kg_tt bi thay chuoi (hoac bo han). Nguoi goi xoa."""
    t = tempfile.mkdtemp(prefix="b10b1a_sql_")
    for f in bc.sql_files():
        if not (drop and os.path.basename(f) in (TT,) + TT_DEPENDENTS):
            shutil.copy(f, t)
    if drop:
        return t
    p = os.path.join(t, TT)
    s = open(p, encoding="utf-8").read()
    for a, b in pairs:
        if a not in s:
            raise AssertionError("khong tim thay chuoi dot bien: %r" % a)
        s = s.replace(a, b, 1)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    return t


def build_with(db, fac, pairs, drop=False):
    t = mutated(pairs, drop)
    try:
        bc.build_db(db, fac, sql_dir=t)
    finally:
        shutil.rmtree(t, ignore_errors=True)


def kg_digest(db):
    return lr.psql("SELECT (SELECT md5(coalesce(string_agg(x::text, ',' ORDER BY x::text), '')) FROM mes_core.kg_node x)"
                   " || '|' || (SELECT md5(coalesce(string_agg(y::text, ',' ORDER BY y::text), '')) "
                   "FROM mes_core.kg_edge y)", db)[0]


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        for db, fac in ((T, "FAC01"), (D, "DJVN1")):
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
        seed_tt(T, "FAC01")
        bc.build_db(T, "FAC01")
        check("(a) TMS nut dung tinh tay %s" % node_rows(T), node_rows(T) == WANT_N)
        check("(a) TMS canh dung tinh tay %s" % edge_rows(T), edge_rows(T) == WANT_E)
        r = lr.psql("SELECT count(*) FILTER (WHERE layer <> 'thuc_the' OR factory <> 'FAC01' OR bom_level IS NOT NULL "
                    "OR shift IS NOT NULL OR shift_defaulted IS NOT NULL OR level IS NOT NULL OR time_kind <> CASE rel "
                    "WHEN 'nhan_vt_la' THEN 'hieu_luc' ELSE 'su_kien' END) FROM mes_core.kg_tt_edge", T)[0]
        check("(a) canh: layer / factory / cot danh muc NULL / time_kind theo rel (%s lech)" % r, r == "0")
        r = lr.psql("SELECT count(*) FROM mes_core.kg_tt_node x WHERE x::text LIKE '%%%s%%'" % SENT, T)[0]
        check("(a) cot cam khong lot vao kg_tt_node (%s dong)" % r, r == "0")
        ty = {}
        for x in lr.psql("SELECT table_name || '|' || column_name || '|' || data_type FROM information_schema.columns "
                         "WHERE table_schema = 'mes_core' AND table_name LIKE 'kg%%'", T):
            t_, c_, d_ = x.split("|")
            ty.setdefault(t_, {})[c_] = d_
        check("(a) kieu cot kg_tt GIONG kg_node / kg_edge (+ lot_no) %s" % ty,
              ty.get("kg_tt_edge") == ty.get("kg_edge") == bc.KG_TT_EXPECTED_TYPES["kg_tt_edge"]
              and ty.get("kg_tt_node") == dict(ty.get("kg_node", {}), lot_no="text")
              == bc.KG_TT_EXPECTED_TYPES["kg_tt_node"])
        st = {}
        e, lg = logs_of(lambda: bc.check_db(T, "FAC01", st))
        check("(a) --check TMS sach %s" % [x[:200] for x in e][:3], e == [])
        kt = st.get("kg_tt") or {}
        check("(a) stats nut / canh core = tinh lai %s" % kt,
              kt.get("nodes") == {"nhan_sp": 6, "nhan_vt": 4} == kt.get("nodes_src")
              and kt.get("edges") == {"nhan_sp|nhan_sp_thuoc_po|po": 3, "po|po_xuat_nhan_vt|nhan_vt": 5,
                                      "nhan_vt|nhan_vt_la|material": 3} == kt.get("edges_src")
              and kt.get("node_diff") == (0, 0) == kt.get("edge_diff") and kt.get("dangling") == 0)
        got = {k: kt.get(k) for k in WANT_COVER}
        check("(a) do phu / ly do dung tinh tay %s" % got, got == WANT_COVER)
        check("(a) log do phu M1 / M4 va qua_po %s" % [x for x in lg if "do phu M1" in x][:1],
              any("do phu M1 nhan SP song co PO: 3/6 (50.00%)" in x and "M4" in x and "khong phai lo lap" in x
                  for x in lg))
        check("(a) M1 = 50% khong WARNING thap; state la co WARNING",
              not any("do phu M1 thap" in x for x in lg) and any("1 nut trang thai ngoai" in x for x in lg))

        # ---- DJVN: nhan tro PO truoc go-live, xuat truoc go-live
        ins = lambda t, **kw: insert(D, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_production_order", i_prod_order_id=503, i_prod_order_no="PO3", line_id=1, model_id=42,
            i_plan_date="2026-05-10", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=5, i_state="RUNNING")
        ins("t_label_detail", label_detail_id=22001, i_material_id=42, i_state="RUNNING")
        for sdid, po in ((21001, 500), (21005, 503)):
            ins("t_serial_label_detail", label_detail_id=sdid, i_prod_order_id=po)
        for lid, sdid in ((20001, 21001), (20021, 21005), (20022, 21005)):
            ins("t_label", label_id=lid, label_detail_id=22001, label_no="DJ%d" % lid, i_state="RUNNING",
                i_dte_log_i="2026-06-02 01:00")
            ins("t_serial_label", label_id=lid, label_detail_id=sdid)
        ins("t_good_issue_result", gi_result_id=8120, i_gi_plan_id=810, label_id=9001, label_no="LB9001", bin_id=1,
            gi_qty=1, i_good_issue_date="2026-05-20", i_state="RUNNING")
        bc.build_db(D, "DJVN1")
        r = lr.psql("SELECT coalesce(string_agg(src_id || ':' || rel || ':' || dst_id, ',' ORDER BY rel, src_id, "
                    "dst_id, first_date), '') FROM mes_core.kg_tt_edge WHERE rel <> 'nhan_vt_la'", D)[0]
        check("(a) DJVN chi nhan PO sau go-live co canh, xuat 20/05 bo %s" % r,
              r == "20001:nhan_sp_thuoc_po:500,500:po_xuat_nhan_vt:9003,500:po_xuat_nhan_vt:9003")
        sd_ = {}
        e, lg = logs_of(lambda: bc.check_db(D, "DJVN1", sd_))
        check("(a) --check DJVN sach %s" % [x[:200] for x in e][:3], e == [])
        kt = sd_.get("kg_tt") or {}
        check("(a) DJVN M1 1/3, PO khong trong fact 2 %s" % kt,
              kt.get("m1") == (1, 3) and kt.get("po_not_live") == 2 and kt.get("m4") == (0, 3))
        check("(a) DJVN M1 thap chi WARNING (khong SAI)",
              any("do phu M1 thap: 1/3 (33.33%)" in x and "KHONG phai kho hong" in x for x in lg))

        # ---- (b) kg_node / kg_edge cu khong doi khi co / khong co core_98_kg_tt
        before = kg_digest(T)
        build_with(T, "FAC01", [], drop=True)
        check("(b) dung khong core_98_kg_tt: kg_node / kg_edge y het", kg_digest(T) == before)
        bc.build_db(T, "FAC01")

        # ---- (b) dot bien core_98_kg_tt -> --check SAI
        cases = (
            ("bo loc DELETED nhan (nut)", [("WHERE sl.i_factory_code = :'factory' AND l.i_state IS DISTINCT FROM "
                                            "'DELETED' AND", "WHERE sl.i_factory_code = :'factory' AND")],
             "kg_tt_node nhan_sp 7 nut != tinh lai doc lap 6"),
            ("bo nha may khi noi nhan xuat",
             [("JOIN public.t_label t ON t.label_id = g.label_id AND t.i_factory_code = g.label_factory_code",
               "JOIN public.t_label t ON t.label_id = g.label_id")], "kg_tt_edge lech phep tinh lai doc lap"),
            ("bo nha may cua PO", [("      AND sd.i_prod_order_factory_code = :'factory'\n", "")],
             "kg_tt_edge nhan_sp nhan_sp_thuoc_po po 4 canh != tinh lai doc lap 3"),
            ("dao chieu canh nhan_sp_thuoc_po",
             [("SELECT 'nhan_sp'::text AS src_type, l.label_id::bigint AS src_id",
               "SELECT 'po'::text AS src_type, sd.i_prod_order_id::bigint AS src_id"),
              ("'po'::text AS dst_type, sd.i_prod_order_id::bigint AS dst_id",
               "'nhan_sp'::text AS dst_type, l.label_id::bigint AS dst_id")],
             "kg_tt_edge quan he la po nhan_sp_thuoc_po nhan_sp"),
            ("n_rows + 1", [("count(*)::bigint, m.date, m.date", "count(*)::bigint + 1, m.date, m.date")],
             "kg_tt_edge lech phep tinh lai doc lap"),
            ("doi kieu lot_no", [("       n.lot_no\n", "       n.lot_no::varchar AS lot_no\n")],
             "kg_tt_node.lot_no kieu character varying"),
        )
        for name, pairs, want in cases:
            build_with(T, "FAC01", pairs)
            e = bc.check_db(T, "FAC01")
            check("(b) dot bien %s -> SAI %r %s" % (name, want, tt_errs(e)[:3]), any(want in x for x in e))
        bc.build_db(T, "FAC01")
        # ---- (b) phep tinh lai bo loc PO (fact_filter tra 'true') -> lech (PO 502 co canh o tinh lai)
        ff = bc.fact_filter
        try:
            bc.fact_filter = lambda t, f: "true" if t == "fact_production_order" else ff(t, f)
            e = bc.check_db(T, "FAC01")
        finally:
            bc.fact_filter = ff
        check("(b) tinh lai bo loc PO -> SAI %s" % tt_errs(e)[:3],
              any("kg_tt_edge nhan_sp nhan_sp_thuoc_po po 3 canh != tinh lai doc lap 4" in x for x in e))
        # ---- (b) sua tay kho
        lr.psql("DELETE FROM mes_core.kg_node WHERE node_type = 'po' AND node_id = 500", T)
        e = bc.check_db(T, "FAC01")
        check("(b) xoa nut po 500 -> SAI canh tro nut khong ton tai %s" % tt_errs(e)[:3],
              any("kg_tt_edge 8 canh tro nut khong ton tai" in x for x in e))
        bc.build_db(T, "FAC01")
        lr.psql("INSERT INTO mes_core.kg_tt_node SELECT * FROM mes_core.kg_tt_node WHERE node_id = 9010", T)
        e = bc.check_db(T, "FAC01")
        check("(b) nhan doi nut -> SAI trung %s" % tt_errs(e)[:3],
              any("kg_tt_node trung (node_type, node_id): 1 dong thua" in x for x in e))
        lr.psql("UPDATE mes_core.kg_tt_edge SET last_date = first_date WHERE rel = 'nhan_vt_la'", T)
        e = bc.check_db(T, "FAC01")
        check("(b) hieu_luc co last_date -> SAI moc thoi gian %s" % tt_errs(e)[:3],
              any("kg_tt_edge 3 canh moc thoi gian sai" in x for x in e))
        # ---- (b) bang con "1-0..1" raw khong PK: nhan serial nhan doi -> nut / canh nhan doi -> SAI (khong im lang)
        insert(T, "t_serial_label", "FAC01", label_id=20001, label_detail_id=21001)
        bc.build_db(T, "FAC01")
        e = bc.check_db(T, "FAC01")
        check("(b) t_serial_label trung -> SAI trung nut %s" % tt_errs(e),
              any("kg_tt_node trung (node_type, node_id): 1 dong thua" in x for x in e)
              and any("kg_tt_edge trung (src_type, src_id, rel, dst_type, dst_id, first_date): 1 dong thua" in x
                      for x in e))
        lr.psql("DELETE FROM public.t_serial_label WHERE label_id = 20001 AND ctid <> (SELECT min(ctid) "
                "FROM public.t_serial_label WHERE label_id = 20001)", T)
        bc.build_db(T, "FAC01")
        check("(b) dung lai that -> sach", bc.check_db(T, "FAC01") == [])
        # ---- (a) bang raw rong (nha may khong co dong) -> bang rong, sach
        for t in ("t_serial_label", "t_serial_label_detail", "t_good_issue_result"):
            lr.psql("DELETE FROM public.%s" % t, D)
        bc.build_db(D, "DJVN1")
        r = lr.psql("SELECT (SELECT count(*) FROM mes_core.kg_tt_node) + (SELECT count(*) FROM mes_core.kg_tt_edge)",
                    D)[0]
        e, lg = logs_of(lambda: bc.check_db(D, "DJVN1"))
        check("(a) raw rong -> kg_tt rong (%s), --check sach %s" % (r, tt_errs(e)[:2]), r == "0" and e == [])
        check("(a) raw rong -> M1 0/0 WARNING", any("do phu M1 thap: 0/0" in x for x in lg))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    docker_part()
else:
    print("BO QUA phan docker — khong co docker")
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
