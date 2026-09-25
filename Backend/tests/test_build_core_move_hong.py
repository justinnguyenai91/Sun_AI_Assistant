# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_move (B03e2a): nhan nhap trung (ke ca dong DELETED id nho hon cung nhan — khong
duoc gianh cho), bo DELETED giu HIDDEN, moc go-live DJVN (ngay NULL di qua, nhan trung qua moc), ngay rac ->
ROLLBACK voi DATE_HINT dung bang, vat tu / bang con mo coi -> NOT NULL SAI, sua tay core -> --check SAI, va dot
bien (bo khu trung / bo moc / bo DELETED) phai do. (v6, B03e2b): nhap thieu so luong lay ngay VN / so luong / so
nhan tu ban ghi ton cua nhan (sm DELETED khong gianh cho, chi co sm DELETED -> NULL), moc go-live cat theo ngay lay
duoc, xuat thieu ngay lay ngay luc ghi; dot bien bo +7 gio / bo loc DELETED o sm / khu nhan sm sai chieu phai do.

Chay:  python tests/test_build_core_move_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import (ENV_KEYS, FIXTURE, IMAGE, Clock, Env, docker_ok, insert, logs_of, restore_env, sh,  # noqa: E402
                        start_db)

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0
DJ = "raw_djvn_20260918"
SENT = "CANHGAC_" + secrets.token_hex(4)
LABEL_DUP_LOG = "raw t_label %d cap (label_id, i_factory_code) trung"
LABEL_DUP_HINT = "co the do t_label trung"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def move_errs(db, fac, stats=None):
    """Chi loi lien quan fact_stock_move (DB nho: cac fact khac co the bao loi khong lien quan)."""
    return [e for e in bc.check_db(db, fac, stats) if "stock_move" in e]


def ids(db, where="true"):
    return lr.psql("SELECT coalesce(string_agg(kind || src_id, ',' ORDER BY kind DESC, src_id), '') "
                   "FROM mes_core.fact_stock_move WHERE %s" % where, db)[0]


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_80."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, "core_80_move.sql")
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def seed_plans(db, fac):
    """Danh muc + ke hoach dung chung cho hai nha may. Cot cam mang chuoi canh gac / so de bat ro ri."""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_material_master", i_material_master_id=41, i_code="M2", i_name="m2", i_state="HIDDEN", i_main_unit=1)
    ins("t_md_uom", i_uom_id=1, i_code="Kg ", i_name="kilogram", i_state="RUNNING")
    # uom DELETED: nhu buoc cu cua core_70 -> khong dung, unit NULL
    ins("t_md_material_master", i_material_master_id=43, i_code="M3", i_name="m3", i_state="RUNNING", i_main_unit=2)
    ins("t_md_uom", i_uom_id=2, i_code="EA", i_name="each", i_state="DELETED")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING", i_person_in_charge=SENT + "_pic")
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A", i_state="RUNNING")
    # GR 1 mua hang (M2, NCC PT60), GR 2 nhap san xuat (M1, line L01, PO1) ma loai la D070001 (nhu 28 dong TMS)
    ins("t_md_good_receipt_plan", i_gr_plan_id=1, gr_no="GR1", order_no="ORD1", plan_date="2026-09-01", plan_qty=10,
        gr_type="D020001", material_id=41, approval_id=77, remark=SENT + "_remark", i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=1, pur_order_no="PUR1", supplier_id=60, i_currency=SENT + "_cur",
        i_exchange_rate=25000)
    ins("t_md_good_receipt_plan", i_gr_plan_id=2, gr_no="GR2", plan_date="2026-09-01", plan_qty=10, gr_type="D070001",
        material_id=40, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=2, line_id=1, prod_order_id=500)
    ins("t_md_good_issue_plan", i_gi_plan_id=11, gi_no="GI11", plan_date="2026-09-01", plan_qty=10, gi_type="D020001",
        material_id=43, i_state="RUNNING")
    ins("t_md_shipping_gi_plan", i_gi_plan_id=11, so_no="SO1", supplier_id=60, i_unit_price=12.5, exchangerate=3,
        currency=SENT + "_cur")
    ins("t_md_good_issue_plan", i_gi_plan_id=12, gi_no="GI12", plan_date="2026-09-01", plan_qty=10, gi_type="D020005",
        material_id=40, i_state="RUNNING")
    ins("t_md_production_gi_plan", i_gi_plan_id=12, line_id=1, i_prod_order_id=500)


def gr(db, fac, rid, **kw):
    base = dict(gr_result_id=rid, i_gr_plan_id=1, label_id=rid, label_no="LB%d" % rid, lot_no="LOT1", bin_id=1,
                i_good_receipt_qty=5, i_good_receipt_date="2026-09-01", i_state="RUNNING")
    base.update(kw)
    insert(db, "t_good_receipt_result", fac, **base)


def gi(db, fac, rid, **kw):
    base = dict(gi_result_id=rid, i_gi_plan_id=12, label_id=900, label_no="LB900", bin_id=1, gi_qty=1.25,
                i_good_issue_date="2026-09-03", i_state="RUNNING")
    base.update(kw)
    insert(db, "t_good_issue_result", fac, **base)


def smv(db, fac, sid, **kw):
    """Ban ghi ton cua nhan (t_stock_movement): nguon ngay/so luong cho dong nhap thieu (B03e2b)."""
    base = dict(stock_movement_id=sid, i_gr_plan_id=1, bin_id=1, stock_status="D025001", stock_qty=0,
                i_state="RUNNING")
    base.update(kw)
    insert(db, "t_stock_movement", fac, **base)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcm_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, run, chk, n = E.q, E.run, E.chk, E.n
        E.seed_base()
        seed_plans(db, "FAC01")
        g = lambda rid, **kw: gr(db, "FAC01", rid, **kw)  # noqa: E731
        o = lambda rid, **kw: gi(db, "FAC01", rid, **kw)  # noqa: E731
        blk("(v1)")
        # ------------------------------------------------------------------ (v1) co ban TMS
        # 100 + 101 cung nhan 900 -> giu 100 (id nho nhat). 99 DELETED cung nhan 901, id NHO hon 102 -> bi loc
        # TRUOC, khong gianh cho 102. 103 HIDDEN (nhap san xuat) -> giu. 104 thieu ngay + so luong + so nhan (nhu
        # 10.122 dong TMS) -> giu voi NULL. 105 DELETED -> bo.
        g(100, label_id=900, label_no="LB900", i_dte_log_i="2026-09-01 08:00:00")
        g(101, label_id=900, label_no="LB900", i_dte_log_i="2026-09-01 08:00:00.1")
        g(99, label_id=901, i_state="DELETED", i_good_receipt_qty=999)
        g(102, label_id=901)
        g(103, i_gr_plan_id=2, i_state="HIDDEN", i_good_receipt_qty=7, lot_no=None)
        g(104, i_gr_plan_id=2, label_no=None, i_good_receipt_qty=None, i_good_receipt_date=None,
          i_dte_log_i="2026-06-15 10:00")
        g(105, i_state="DELETED")
        # Xuat nhan 900 nhieu lan (xuat tung phan) -> giu het. 202 y het 201 ghi sau 0,5 giay -> giu, --check dem.
        # 203 DELETED -> bo. 204 so luong 0 -> giu, dem. 200 xuat ban (shipping) cho khach PT60.
        o(200, i_gi_plan_id=11, gi_qty=2, i_good_issue_date="2026-09-02")
        o(201, i_dte_log_i="2026-09-03 09:00:00")
        o(202, i_dte_log_i="2026-09-03 09:00:00.5")
        o(203, i_state="DELETED", gi_qty=50)
        o(204, gi_qty=0, label_id=902, label_no="LB103")
        rc = run()
        st = {}
        e = move_errs(db, "FAC01", st)
        check("(v1) dung 0, --check TMS khong loi nhap/xuat %s" % e, rc == 0 and e == [] and chk() == 0)
        check("(v1) dong giu: %s" % ids(db), ids(db) == "GR100,GR102,GR103,GR104,GI200,GI201,GI202,GI204")
        got = q("SELECT concat_ws(':', kind, src_id, move_type, object_type, date, plan_id, plan_no, order_no, "
                "material_code, material_name, unit, qty, bin_code, bin_name, label_no, lot_no, partner_code, "
                "pur_order_no, so_no, line_code, po_no, state) FROM mes_core.fact_stock_move "
                "WHERE src_id IN (100, 103, 104, 200, 201) ORDER BY kind DESC, src_id")
        check("(v1) cot tung dong (vat tu theo id, don vi KG tu danh muc, uom DELETED -> NULL, NCC/line/PO) %s" % got,
              got == ["GR:100:purchase:D020001:2026-09-01:1:GR1:ORD1:M2:m2:KG:5:B1:Bin 1:LB900:LOT1:PT60:PUR1:RUNNING",
                      "GR:103:production:D070001:2026-09-01:2:GR2:M1:m1:7:B1:Bin 1:LB103:L01:PO1:HIDDEN",
                      "GR:104:production:D070001:2:GR2:M1:m1:B1:Bin 1:LOT1:L01:PO1:RUNNING",
                      "GI:200:shipping:D020001:2026-09-02:11:GI11:M3:m3:2:B1:Bin 1:LB900:PT60:SO1:RUNNING",
                      "GI:201:production:D020005:2026-09-03:12:GI12:M1:m1:1.25:B1:Bin 1:LB900:L01:PO1:RUNNING"])
        cols = q("SELECT column_name FROM information_schema.columns WHERE table_schema='mes_core' "
                 "AND table_name='fact_stock_move' ORDER BY ordinal_position")
        check("(v1) dung danh sach cot %s" % cols,
              cols == ["factory", "src_id", "kind", "move_type", "object_type", "date", "log_time", "plan_id", "plan_no",
                       "order_no", "material_id", "material_code", "material_name", "unit", "qty", "qty_source", "bin_code",
                       "bin_name", "label_no", "lot_no", "partner_code", "pur_order_no", "so_no", "line_code", "po_no",
                       "state"])
        check("(v1) khong lot chuoi canh gac / gia ban / ty gia",
              q("SELECT count(*) FROM mes_core.fact_stock_move t WHERE row_to_json(t)::text LIKE %s "
                "OR row_to_json(t)::text LIKE '%%12.5%%' OR row_to_json(t)::text LIKE '%%25000%%'"
                % lr._lit("%" + SENT + "%")) == ["0"])
        check("(v1) stats: nhan trung 1/1/0, doc lap 0/0, xuat y het 1, qty<=0 GI 1, loai la D070001 x2 %s" % st,
              st.get("move_label_dup") == (1, 1, 0) and st.get("move_key_diff") == (0, 0) and st.get("move_gi_dup") == 1
              and st.get("move_nonpositive") == {"GI": 1, "GR": 0}
              and st.get("move_object_type_odd") == {"GR": {"D070001": 2}}
              and st.get("move_by_kind") == {"GR": 4, "GI": 4})
        check("(v1) dem dong thieu ngay/so luong theo thang ghi %s" % st.get("move_missing"),
              st.get("move_missing") == {"GR": {"2026-06": (1, 1)}})
        # nhan LB900: nhap 5, xuat 2 + 1,25 + 1,25 = 4,5 -> khong vuot; LB103: nhap 7, xuat 0
        check("(v1) nhan xuat vuot nhap 0 %s" % (st.get("move_label_over"),), st.get("move_label_over") == (0, 0))
        check("(v1) nguon so luong: 104 khong co ban ghi ton -> NULL %s" % st.get("move_qty_source"),
              st.get("move_qty_source") == {"GR": {"result": 3, "<NULL>": 1}, "GI": {"result": 4}}
              and st.get("move_gr_date_vs_sm") == (0, 0) and st.get("move_gi_date_from_log") == (0, 0))
        check("(v1) TMS khong co thong ke moc", "fact_before_go_live" not in st)

        blk("(v2)")
        # ------------------------------------------------------------------ (v2) sua tay core -> --check SAI
        indep = lambda e: [x for x in e if "lech phep tinh lai doc lap" in x]  # noqa: E731
        q("UPDATE mes_core.fact_stock_move SET qty = 6 WHERE kind = 'GR' AND src_id = 100")
        e = move_errs(db, "FAC01")
        check("(v2) sua qty -> chi phep doc lap bat, in hai chieu %s" % e,
              len(e) == 1 and len(indep(e)) == 1 and "(GR:100:M2:purchase:6.000000:2026-09-01:result:LB900)" in e[0]
              and "(GR:100:M2:purchase:5.000000:2026-09-01:result:LB900)" in e[0])
        check("(v2) main --check -> 1", chk() == 1)
        run()
        q("UPDATE mes_core.fact_stock_move SET move_type = 'production' WHERE kind = 'GR' AND src_id = 100")
        e = move_errs(db, "FAC01")
        check("(v2) sua move_type (gia tri hop le nhung sai) -> SAI %s" % e,
              len(indep(e)) == 1 and "GR:100:M2:production" in indep(e)[0])
        run()
        q("UPDATE mes_core.fact_stock_move SET move_type = 'shipping' WHERE kind = 'GR' AND src_id = 102")
        e = move_errs(db, "FAC01")
        check("(v2) move_type la voi kind -> bao gia tri la %s" % e,
              any("kind/move_type la: GR/shipping (1 dong)" in x for x in e))
        run()
        q("DELETE FROM mes_core.fact_stock_move WHERE kind = 'GI' AND src_id = 202")
        e = move_errs(db, "FAC01")
        check("(v2) xoa mot dong -> lech dem theo thang + doc lap %s" % e,
              any("GI 2026-09 core 3 != raw 4" in x for x in e) and len(indep(e)) == 1)
        run()
        q("INSERT INTO mes_core.fact_stock_move (factory, src_id, kind, move_type, material_code) "
          "SELECT factory, src_id, kind, move_type, material_code FROM mes_core.fact_stock_move WHERE src_id = 200")
        e = move_errs(db, "FAC01")
        check("(v2) nhan doi dong -> trung (kind, src_id) %s" % e,
              any("trung (kind, src_id): 1 dong thua" in x for x in e))
        run()
        check("sau (v2) sach", move_errs(db, "FAC01") == [])

        blk("(v3)")
        # ------------------------------------------------------------------ (v3) ngay rac / mo coi
        before = ids(db)
        for tbl, key, col, rid, mk in (("t_good_receipt_result", "gr_result_id", "i_good_receipt_date", 110, g),
                                        ("t_good_issue_result", "gi_result_id", "i_good_issue_date", 210, o)):
            # '2026/09/01' Postgres tu doc duoc thanh ngay (khong phai loi) -> chi dung chuoi that su rac
            for v in ("abc", "2026-13-01", ""):
                mk(rid, **{col: v})
                try:
                    bc.build_db(db, "FAC01")
                    check("(v3) %s %r -> build_db phai loi" % (col, v), False)
                except bc.CoreError as ex:
                    check("(v3) %s %r -> loi ngay + DATE_HINT chi dung bang" % (col, v),
                          bc.DATE_HINT in str(ex) and ("public.%s WHERE %s !~" % (tbl, col)) in str(ex)
                          and ("SELECT %s, %s" % (key, col)) in str(ex))
                check("(v3) %s %r -> ban cu nguyen" % (col, v), ids(db) == before and E.only_core())
                q("DELETE FROM public.%s WHERE %s = %d" % (tbl, key, rid))
        # dong DELETED mang ngay rac: TMS khong co moc -> ::date chi chay tren dong da loc
        g(111, i_state="DELETED", i_good_receipt_date="rac")
        check("(v3) ngay rac o dong DELETED (TMS) -> dung 0", run() == 0 and ids(db) == before)
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id = 111")
        # vat tu mo coi (ke hoach tro vat tu 999) va ke hoach khong co bang con -> NOT NULL SAI, dong van o lai
        insert(db, "t_md_good_receipt_plan", "FAC01", i_gr_plan_id=3, gr_no="GR3", plan_date="2026-09-01",
               plan_qty=1, gr_type="D020001", material_id=999, i_state="RUNNING")
        g(112, i_gr_plan_id=3)
        run()
        e = move_errs(db, "FAC01")
        check("(v3) vat tu + bang con mo coi -> NOT NULL SAI, dem van khop %s" % e,
              "fact_stock_move.material_code NULL 1 dong" in e and "fact_stock_move.move_type NULL 1 dong" in e
              and not [x for x in e if "!=" in x or "doc lap" in x])
        # ke hoach mo coi han (result tro ke hoach khong ton tai)
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id = 112")
        g(113, i_gr_plan_id=77)
        run()
        e = move_errs(db, "FAC01")
        check("(v3) result mo coi ke hoach -> van giu dong, NOT NULL SAI %s" % e,
              "fact_stock_move.material_code NULL 1 dong" in e and ids(db, "src_id = 113") == "GR113")
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id = 113")
        # bang con lap dong (raw mat khoa chinh) -> nhan doi dong: dem theo thang + trung khoa bat
        insert(db, "t_md_purchase_gr_plan", "FAC01", i_gr_plan_id=1, pur_order_no="PUR1", supplier_id=60)
        run()
        e = move_errs(db, "FAC01")
        check("(v3) bang con lap dong -> SAI (dem + trung khoa) %s" % e,
              any("trung (kind, src_id)" in x for x in e) and any("GR 2026-09 core" in x for x in e))
        q("DELETE FROM public.t_md_purchase_gr_plan WHERE ctid = (SELECT max(ctid) FROM public.t_md_purchase_gr_plan "
          "WHERE i_gr_plan_id = 1)")
        check("sau (v3) sach", run() == 0 and move_errs(db, "FAC01") == [] and ids(db) == before)

        blk("(v4)")
        # ------------------------------------------------------------------ (v4) dot bien phai do
        # (a) bo khu nhan trung trong SQL
        d = sql_dir(tmp, "a", [("WHERE r.rn = 1 OR r.label_id IS NULL", "WHERE true")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v4a) bo khu nhan trung -> SAI (dem + doc lap) %s" % e,
              any("GR 2026-09 core 4 != raw 3" in x for x in e) and any("doc lap" in x for x in e))
        # (b) bo DELETED ca o lan dung LAN phep dem (STATE_LIVE doc luc goi): dem van khop, chi phep doc lap bat
        keep = bc.STATE_LIVE
        bc.STATE_LIVE = "i_state IS NOT NULL"
        try:
            bc.build_db(db, "FAC01")
            e = move_errs(db, "FAC01")
        finally:
            bc.STATE_LIVE = keep
        check("(v4b) bo DELETED o ca build lan dem -> chi phep doc lap bat %s" % e,
              len(e) == 1 and "doc lap" in e[0] and "GI:203" in e[0])
        # (c) khu trung truoc khi loc DELETED (99 DELETED gianh cho 102)
        d = sql_dir(tmp, "c", [("AND tl.i_factory_code = r.label_factory_code\n    WHERE :gr_filter\n)",
                                "AND tl.i_factory_code = r.label_factory_code\n)"),
                               ("WHERE r.rn = 1 OR r.label_id IS NULL", "WHERE (r.rn = 1 OR r.label_id IS NULL) "
                                                                        "AND r.i_state <> 'DELETED'")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v4c) khu truoc loc sau -> 102 mat, SAI %s" % e,
              ids(db, "kind = 'GR'") == "GR100,GR103,GR104" and any("doc lap" in x for x in e)
              and any("!=" in x for x in e))
        run()
        check("sau (v4) sach", move_errs(db, "FAC01") == [])

        blk("(v5)")
        # ------------------------------------------------------------------ (v5) DJVN moc go-live
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        dins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        dins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        dins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        dins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
             i_plan_date="2026-06-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_state="RUNNING")
        seed_plans(DJ, "DJVN1")
        dg = lambda rid, **kw: gr(DJ, "DJVN1", rid, **kw)  # noqa: E731
        do = lambda rid, **kw: gi(DJ, "DJVN1", rid, **kw)  # noqa: E731
        dg(300, i_good_receipt_date="2026-05-31")
        dg(301, i_good_receipt_date="2026-06-01")
        dg(302, i_good_receipt_date=None, i_good_receipt_qty=None, label_no=None, i_dte_log_i="2026-05-20 10:00")
        # nhan 950: 303 truoc moc (id nho) + 304 sau moc -> loc truoc, khu sau: giu 304
        dg(303, label_id=950, i_good_receipt_date="2026-05-30")
        dg(304, label_id=950, i_good_receipt_date="2026-06-02")
        do(400, i_good_issue_date="2026-05-31")
        do(401, i_good_issue_date="2026-06-01")
        do(402, i_good_issue_date=None, i_dte_log_i="2026-06-05 10:00")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        check("(v5) DJVN --check khong loi nhap/xuat %s" % e, e == [])
        check("(v5) giu tu 01/06 + ngay NULL, nhan trung qua moc giu dong sau moc: %s" % ids(DJ),
              ids(DJ) == "GR301,GR302,GR304,GI401,GI402")
        bg = st.get("fact_before_go_live") or {}
        check("(v5) --check dem dong bi moc loai theo bang x thang %s" % bg,
              bg.get("fact_stock_move/t_good_receipt_result") == {"2026-05": 2}
              and bg.get("fact_stock_move/t_good_issue_result") == {"2026-05": 1})
        check("(v5) nhan trung sau loc = 0 (303 da bi moc loai) %s" % (st.get("move_label_dup"),),
              st.get("move_label_dup") == (0, 0, 0))
        # B03e2b: 402 thieu ngay xuat -> lay ngay luc ghi (05/06), khong con thieu
        check("(v5) dong thieu ngay ghi thang 05 van di qua moc, duoc dem %s" % st.get("move_missing"),
              st.get("move_missing") == {"GR": {"2026-05": (1, 1)}})
        # (d) bo moc chi o lan dung (SQL) -> 300 + 303 (thang 05) vao core, 303 lai gianh nhan 950 cua 304 -> dem lech
        d = sql_dir(tmp, "d", [("WHERE :gr_filter", "WHERE r.i_state <> 'DELETED'")])
        bc.build_db(DJ, "DJVN1", sql_dir=d)
        e = move_errs(DJ, "DJVN1")
        check("(v5d) bo moc trong SQL -> SAI %s" % e, any("GR 2026-05 core 2 != raw 0" in x for x in e))
        # (e) bo moc o CA build lan dem (move_filter) -> dem khop; phep doc lap + cat-thua/core truoc moc bat
        real_mf = bc.move_filter
        bc.move_filter = lambda kind, fac: real_mf(kind, "FAC01")
        try:
            bc.build_db(DJ, "DJVN1")
            e = move_errs(DJ, "DJVN1")
        finally:
            bc.move_filter = real_mf
        check("(v5e) bo moc o ca hai ben -> doc lap + core con dong truoc moc bat %s" % e,
              not [x for x in e if "!=" in x] and any("doc lap" in x for x in e)
              and any("fact_stock_move con 3 dong ngay truoc moc go-live" in x for x in e))
        bc.build_db(DJ, "DJVN1")
        check("sau (v5) sach", move_errs(DJ, "DJVN1") == [])

        blk("(v6)")
        # ------------------------------------------------------------------ (v6) B03e2b: nhap thieu -> ban ghi ton
        # 120: thieu ca ba, sm 700 song -> ngay VN / so luong sm, so nhan t_label. 121: sm 701 DELETED id nho hon
        # (so 99) KHONG gianh cho sm 702 song. 122: nhan chi co sm DELETED -> giu NULL, qty_source NULL (nhu 45 dong
        # DJVN, B03e2e). 123: sm 704 luc 23:30 UTC -> ngay hom sau; sm 705 cung nhan id lon hon -> bi khu. 124: dong
        # result co so -> giu so result du nhan co sm.
        miss = dict(i_good_receipt_qty=None, i_good_receipt_date=None, label_no=None)
        g(120, label_id=960, **miss)
        smv(db, "FAC01", 700, label_id=960, gr_date="2026-09-04 10:00", gr_qty=8.5)
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="HIDDEN")
        g(121, label_id=961, **miss)
        smv(db, "FAC01", 701, label_id=961, gr_date="2026-09-10 10:00", gr_qty=99, i_state="DELETED")
        smv(db, "FAC01", 702, label_id=961, gr_date="2026-09-05 01:00", gr_qty=3)
        g(122, label_id=962, i_dte_log_i="2026-09-05 10:00", **miss)
        smv(db, "FAC01", 703, label_id=962, gr_date="2026-09-05 01:00", gr_qty=4, i_state="DELETED")
        g(123, label_id=963, **miss)
        smv(db, "FAC01", 704, label_id=963, gr_date="2026-09-06 23:30", gr_qty=2)
        smv(db, "FAC01", 705, label_id=963, gr_date="2026-09-20 10:00", gr_qty=77)
        g(124, label_id=964)
        smv(db, "FAC01", 706, label_id=964, gr_date="2026-08-31 20:00", gr_qty=6)
        # 125 (B03e2f): sm 707 SONG nhung gr_qty NULL -> KHONG thay the gi ca (dieu kien thay the can sm.gr_qty co so):
        # date = ngay cua dong result (NULL), qty NULL, so nhan cua result (NULL), qty_source NULL — khong co dong
        # 'stock_movement' ma qty NULL, va khong lay ngay sm (8/9) ghep voi qty rong. t_label TL965 khong duoc dung.
        g(125, label_id=965, i_dte_log_i="2026-09-05 11:00", **miss)
        smv(db, "FAC01", 707, label_id=965, gr_date="2026-09-08 03:00", gr_qty=None)
        insert(db, "t_label", "FAC01", label_id=965, label_no="TL965", i_state="RUNNING")
        rc = run()
        st = {}
        e, lg = logs_of(lambda: move_errs(db, "FAC01", st))
        check("(v6) dung 0, --check sach %s" % e, rc == 0 and e == [])
        check("(v6) t_label sach -> log 0 cap trung %s" % [x for x in lg if "t_label" in x],
              any(LABEL_DUP_LOG % 0 in x for x in lg) and st.get("move_label_raw_dup") == 0)
        got = q("SELECT concat_ws(':', src_id, coalesce(date::text, '-'), coalesce(qty::text, '-'), "
                "coalesce(label_no, '-'), coalesce(qty_source, '-')) FROM mes_core.fact_stock_move "
                "WHERE kind = 'GR' AND src_id BETWEEN 120 AND 125 ORDER BY src_id")
        check("(v6) ngay VN / so luong / so nhan / nguon tu sm; sm gr_qty NULL khong thay the %s" % got,
              got == ["120:2026-09-04:8.5:TL960:stock_movement", "121:2026-09-05:3:-:stock_movement",
                      "122:-:-:-:-", "123:2026-09-07:2:-:stock_movement", "124:2026-09-01:5:LB124:result",
                      "125:-:-:-:-"])
        check("(v6) stats nguon so luong %s" % st.get("move_qty_source"),
              st.get("move_qty_source") == {"GR": {"result": 4, "stock_movement": 3, "<NULL>": 3}, "GI": {"result": 4}})
        check("(v6) con thieu: 104 (khong co sm) + 122 (sm DELETED) + 125 (sm gr_qty NULL) %s" % st.get("move_missing"),
              st.get("move_missing") == {"GR": {"2026-06": (1, 1), "2026-09": (2, 2)}})
        # B03e2f: phep doc lap so ca label_no -> sua tay so nhan la SAI
        q("UPDATE mes_core.fact_stock_move SET label_no = 'SUA_TAY' WHERE kind = 'GR' AND src_id = 120")
        e = move_errs(db, "FAC01")
        check("(v6) sua tay label_no -> doc lap SAI %s" % e,
              len([x for x in e if "lech phep tinh lai doc lap" in x]) == 1
              and "GR:120:M2:purchase:8.500000:2026-09-04:stock_movement:SUA_TAY" in e[0]
              and "GR:120:M2:purchase:8.500000:2026-09-04:stock_movement:TL960" in e[0])
        run()
        check("(v6) ngay result vs ngay VN cua sm: 124 khop (20:00 UTC = 01/09 VN) %s" % (st.get("move_gr_date_vs_sm"),),
              st.get("move_gr_date_vs_sm") == (0, 1) and st.get("move_gi_date_from_log") == (0, 0))
        # dot bien: chi sua core_80, build_core giu nguyen -> phep doc lap phai bat
        dq = lambda e: [x for x in e if "lech phep tinh lai doc lap" in x]  # noqa: E731
        d = sql_dir(tmp, "f", [("THEN (sm.gr_date + interval '7 hours')::date ELSE", "THEN sm.gr_date::date ELSE")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v6f) bo +7 gio -> 123 ra 06/09, doc lap SAI %s" % e,
              len(dq(e)) == 1 and "GR:123:M2:purchase:2.000000:2026-09-06:stock_movement" in dq(e)[0])
        d = sql_dir(tmp, "g", [("    FROM public.t_stock_movement s\n    WHERE :onhand_filter\n)",
                                "    FROM public.t_stock_movement s\n)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v6g) bo loc DELETED o sm -> 701 gianh cho, 122 co so, doc lap SAI %s" % e,
              len(dq(e)) == 1 and "GR:121:M2:purchase:99.000000:2026-09-10:stock_movement" in dq(e)[0]
              and "GR:122:M2:purchase:4.000000:2026-09-05:stock_movement" in dq(e)[0])
        # Bo han `AND sm.rn = 1` thi dong nhan doi lai bi khu nhan cua result gop ve mot dong CHON NGAU NHIEN (row_number
        # hoa theo gr_result_id) -> khong on dinh de kiem; dot bien on dinh: khu nhan o sm giu id LON nhat (705, so 77)
        d = sql_dir(tmp, "h", [("row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id)",
                                "row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id DESC)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(v6h) khu nhan o sm sai (giu id lon nhat) -> 123 lay so 77, doc lap SAI %s" % e,
              len(dq(e)) == 1 and "GR:123:M2:purchase:77.000000:2026-09-20:stock_movement" in dq(e)[0])
        check("sau (v6) TMS sach", run() == 0 and move_errs(db, "FAC01") == [])
        # (v6j) B03e2g: t_label khong co PK/UNIQUE -> 2 dong cung (label_id, factory) nhan dong o CA core_80 lan phep doc
        # lap, moi ben tu chon mot so nhan. Cung so nhan thi van sach; --check chi LOG so cap trung (khong SAI), va khi
        # phep doc lap lech thi in them goi y de nguoi doc khong nham voi lech that.
        # core_90 cung noi t_label -> fact_stock_onhand nhan dong va --check onhand SAI (loi "... t_stock_movement ..."
        # lot qua bo loc "stock_move") — dung, nhung khong phai viec cua ca nay nen bo ra.
        mv = lambda e: [x for x in e if not x.startswith("fact_stock_onhand")]  # noqa: E731
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: mv(move_errs(db, "FAC01", st)))
        check("(v6j) t_label trung 1 cap -> log 1, khong SAI %s / %s" % (e, [x for x in lg if "t_label" in x]),
              e == [] and any(LABEL_DUP_LOG % 1 in x for x in lg) and st.get("move_label_raw_dup") == 1
              and not any(LABEL_DUP_HINT in x for x in lg))
        q("UPDATE mes_core.fact_stock_move SET label_no = 'SUA_TAY' WHERE kind = 'GR' AND src_id = 120")
        e, lg = logs_of(lambda: mv(move_errs(db, "FAC01")))
        check("(v6j) t_label trung + doc lap lech -> SAI kem goi y %s" % [x for x in lg if "t_label" in x],
              len(dq(e)) == 1 and any(LABEL_DUP_HINT in x for x in lg))
        q("DELETE FROM public.t_label WHERE ctid = (SELECT max(ctid) FROM public.t_label WHERE label_id = 960)")
        check("sau (v6j) TMS sach", run() == 0 and move_errs(db, "FAC01") == [])
        # (v6k) tester B03e2g: dem trung theo (label_id, NHA MAY) — cung label_id khac nha may khong phai trung; nhan
        # DELETED trung van dem (ca core_80 lan phep doc lap noi moi trang thai); 3 dong cung khoa = 1 cap; nhan khong
        # dung toi cung dem. Khong bao gio SAI. Ghi nhan them: t_label trung nhan dong fact_stock_onhand -> --check SAI.
        blk("(v6k)")
        insert(db, "t_label", "DJVN1", label_id=960, label_no="TL960_DJ", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: move_errs(db, "FAC01", st))
        check("(v6k) cung label_id khac nha may -> 0 cap, sach %s / %s" % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 0 and any(LABEL_DUP_LOG % 0 in x for x in lg)
              and not any(LABEL_DUP_HINT in x for x in lg))
        # (v6k) B03e2h: cap trung cua nha may KHAC nam trong cung DB -> khong dem cho nha may dang kiem
        insert(db, "t_label", "DJVN1", label_id=960, label_no="TL960_DJ", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: move_errs(db, "FAC01", st))
        check("(v6k) trung khoa (960, DJVN1) trong DB FAC01 -> FAC01 dem 0 cap %s / %s"
              % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 0 and any(LABEL_DUP_LOG % 0 in x for x in lg))
        q("DELETE FROM public.t_label WHERE label_id = 960 AND i_factory_code = 'DJVN1'")
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="DELETED")
        insert(db, "t_label", "FAC01", label_id=960, label_no="TL960", i_state="DELETED")
        insert(db, "t_label", "FAC01", label_id=99001, label_no="X1", i_state="RUNNING")
        insert(db, "t_label", "FAC01", label_id=99001, label_no="X1", i_state="RUNNING")
        run()
        st = {}
        e, lg = logs_of(lambda: mv(move_errs(db, "FAC01", st)))
        check("(v6k) 3 dong 960 (2 DELETED) + 99001 x2 -> 2 cap, khong SAI, khong goi y %s / %s"
              % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 2 and any(LABEL_DUP_LOG % 2 in x for x in lg)
              and not any(LABEL_DUP_HINT in x for x in lg))
        e_all = bc.check_db(db, "FAC01")
        oh = [x for x in e_all if x.startswith("fact_stock_onhand")]
        check("(v6k) ghi nhan: t_label trung nhan dong onhand -> --check onhand SAI %s" % [x[:160] for x in oh[:3]],
              len(oh) > 0)
        q("DELETE FROM public.t_label WHERE label_id = 99001 OR (label_id = 960 AND i_state = 'DELETED')")
        check("sau (v6k) TMS sach", run() == 0 and move_errs(db, "FAC01") == []
              and not [x for x in bc.check_db(db, "FAC01") if x.startswith("fact_stock_onhand")])
        # DJVN: ngay lay tu sm cat theo moc (16:59 UTC 31/05 = 23:59 VN -> cat; 17:00 UTC = 01/06 VN -> giu); xuat
        # thieu ngay ghi 04/2026 -> ngay tu luc ghi -> cat (nhu 137887/137888)
        dg(305, label_id=970, **miss)
        smv(DJ, "DJVN1", 710, label_id=970, gr_date="2026-05-31 16:59", gr_qty=1)
        dg(306, label_id=971, **miss)
        smv(DJ, "DJVN1", 711, label_id=971, gr_date="2026-05-31 17:00", gr_qty=1)
        do(403, i_good_issue_date=None, i_dte_log_i="2026-04-10 10:00")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        check("(v6) DJVN --check sach %s" % e, e == [])
        check("(v6) DJVN giu 306 (01/06 VN), cat 305 + 403: %s" % ids(DJ),
              ids(DJ) == "GR301,GR302,GR304,GR306,GI401,GI402")
        bg = st.get("fact_before_go_live") or {}
        check("(v6) DJVN dem dong bi cat theo ngay lay duoc %s" % bg,
              bg.get("fact_stock_move/t_good_receipt_result") == {"2026-05": 3}
              and bg.get("fact_stock_move/t_good_issue_result") == {"2026-04": 1, "2026-05": 1})
        got = lr.psql("SELECT string_agg(kind || src_id || ':' || date || ':' || qty_source, ',' ORDER BY src_id) "
                      "FROM mes_core.fact_stock_move WHERE src_id IN (306, 402)", DJ)
        check("(v6) DJVN ngay 306 (tu sm) / 402 (tu luc ghi) %s, xuat lay ngay luc ghi %s"
              % (got, st.get("move_gi_date_from_log")),
              got == ["GR306:2026-06-01:stock_movement,GI402:2026-06-05:result"]
              and st.get("move_gi_date_from_log") == (1, 2))
        # dot bien bo +7 gio ca o SQL LAN MOVE_SOURCE (dem khop nhau): 306 ra 31/05 -> bi cat ca hai ben, chi phep doc
        # lap (AT TIME ZONE) con giu 306 -> SAI
        d = sql_dir(tmp, "i", [("THEN (sm.gr_date + interval '7 hours')::date ELSE", "THEN sm.gr_date::date ELSE")])
        real_ms = dict(bc.MOVE_SOURCE)
        bc.MOVE_SOURCE["GR"] = real_ms["GR"][:3] + (real_ms["GR"][3].replace("(sm.gr_date + interval '7 hours')::date",
                                                                            "sm.gr_date::date"),)
        try:
            bc.build_db(DJ, "DJVN1", sql_dir=d)
            e = move_errs(DJ, "DJVN1")
        finally:
            bc.MOVE_SOURCE.clear()
            bc.MOVE_SOURCE.update(real_ms)
        check("(v6i) bo +7 gio o ca hai ben -> dem khop, doc lap bat 306 %s" % e,
              not [x for x in e if "!=" in x] and len(dq(e)) == 1 and "GR:306:" in dq(e)[0])
        bc.build_db(DJ, "DJVN1")
        check("sau (v6) sach", move_errs(DJ, "DJVN1") == [])
        # (v6k) tester B03e2g: log dem t_label trung co o ca DB DJVN; trung o nhan cua dong bi moc cat cung dem, khong SAI
        st = {}
        e, lg = logs_of(lambda: move_errs(DJ, "DJVN1", st))
        check("(v6k) DJVN log 0 cap %s" % [x for x in lg if "t_label" in x],
              e == [] and st.get("move_label_raw_dup") == 0 and any(LABEL_DUP_LOG % 0 in x for x in lg))
        insert(DJ, "t_label", "DJVN1", label_id=970, label_no="TL970", i_state="RUNNING")
        insert(DJ, "t_label", "DJVN1", label_id=970, label_no="TL970", i_state="RUNNING")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e, lg = logs_of(lambda: mv(move_errs(DJ, "DJVN1", st)))
        check("(v6k) DJVN nhan 970 (dong 305 bi moc cat) trung -> 1 cap, khong SAI %s / %s"
              % (e, [x for x in lg if "t_label" in x]),
              e == [] and st.get("move_label_raw_dup") == 1 and any(LABEL_DUP_LOG % 1 in x for x in lg))
        lr.psql("DELETE FROM public.t_label WHERE label_id = 970", DJ)
        bc.build_db(DJ, "DJVN1")
        check("sau (v6k) DJVN sach", move_errs(DJ, "DJVN1") == [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
CLOCK.show()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
