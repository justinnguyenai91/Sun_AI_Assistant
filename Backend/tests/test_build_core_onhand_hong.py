# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_onhand (B03e3): sua tay so ton / vat tu / nguon vat tu / blocked / trang thai, xoa
dong, chen dong DELETED, them cot cam (ke ca ten viet hoa co khoang trang), va dot bien SQL (bo khu nhan, bo / dao
duong vat tu theo nhan (B03e3c), bo cot nha may o chi tiet nhan, loc nhan DELETED, bo DISTINCT ON, bo loc DELETED o ca
hai ben; DJVN1: cat moc go-live) -> moi ca --check phai SAI; dung lai thi sach.

Chay:  python tests/test_build_core_onhand_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import FIXTURE, ENV_KEYS, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
SENT = "CANHGAC_" + secrets.token_hex(4)


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def oh_errs(db, fac="FAC01", stats=None):
    """Chi loi lien quan fact_stock_onhand (DB nho: cac fact khac co the bao loi khong lien quan)."""
    return [e for e in bc.check_db(db, fac, stats) if "stock_onhand" in e]


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_90."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, "core_90_onhand.sql")
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def seed(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_uom", i_uom_id=1, i_code="Kg ", i_name="kilogram", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=43, i_code="M5", i_name="m5", i_state="RUNNING", i_main_unit=1)
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=2, i_code="B2", i_name="Bin 2", i_state="RUNNING")
    ins("t_md_good_receipt_plan", i_gr_plan_id=800, gr_no="GR800", plan_date="2026-09-01", plan_qty=20,
        gr_type="D020001", material_id=43, i_state="RUNNING")
    ins("t_md_good_issue_plan", i_gi_plan_id=810, gi_no="GI810", plan_date="2026-09-01", plan_qty=5,
        gi_type="D020005", material_id=40, i_state="RUNNING")
    ins("t_md_production_gi_plan", i_gi_plan_id=810, line_id=1, i_prod_order_id=500)
    # xuat cua nhan 9003 theo ke hoach 810 (M1); vat tu cua ton lay theo nhan, khong qua lan xuat
    ins("t_good_issue_result", gi_result_id=8100, i_gi_plan_id=810, label_id=9003, label_no="LBX3", bin_id=1,
        gi_qty=2, i_good_issue_date="2026-09-10", i_state="RUNNING")

    def smv(sid, **kw):
        base = dict(stock_movement_id=sid, label_id=sid, i_gr_plan_id=800, bin_id=1, stock_status="D025001",
                    operation_type="D026001", gr_date="2026-09-01 08:00", gr_qty=10, total_gi_qty=0, stock_qty=10,
                    gr_pic=SENT, last_gi_pic=SENT, i_state="RUNNING")
        base.update(kw)
        ins("t_stock_movement", **base)
    smv(9000, label_id=9001, stock_qty=999, i_state="DELETED")
    smv(9001)
    smv(9002, stock_qty=7.5, operation_type="D026006", i_state="HIDDEN", bin_id=2)
    smv(9003, i_gr_plan_id=None, stock_status="D025002", stock_qty=3)
    smv(9004, i_gr_plan_id=None, stock_qty=4, gr_date="2026-05-15 10:00")
    smv(9006, label_id=9001, stock_qty=50)

    # B03e3c: vat tu theo nhan. Van ban tu do cua bang nhan mang chuoi canh gac -> khong duoc lot vao core
    def lab(lid, did, **kw):
        base = dict(label_id=lid, label_detail_id=did, i_state="RUNNING", re_print_reason=SENT)
        base.update(kw)
        ins("t_label", **base)

    def det(did, mid, **kw):
        base = dict(label_detail_id=did, i_material_id=mid, i_state="RUNNING", remark=SENT, reason=SENT)
        base.update(kw)
        ins("t_label_detail", **base)
    # 9001 -> M5 (trung ke hoach 800)
    lab(9001, 9101)
    det(9101, 43)
    # 9002: nhan DELETED -> M1, KHAC ke hoach 800 (M5): lay theo nhan
    lab(9002, 9102, i_state="DELETED")
    det(9102, 40)
    # 9003 khong ke hoach nhap -> M1 chi qua nhan
    lab(9003, 9103)
    det(9103, 40)
    # 9004: nhan tro chi tiet cua FAC02 (da bi loc); chi tiet 9104 cung id o nha may song (M5) KHONG duoc lay
    lab(9004, 9104, label_detail_factory_code="FAC02")
    det(9104, 43)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bco_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, run, chk, n = E.q, E.run, E.chk, E.n
        E.seed_base()
        seed(db, "FAC01")
        # ------------------------------------------------------------------ (o1) co ban
        rc = run()
        st = {}
        e = oh_errs(db, stats=st)
        check("(o1) dung 0, --check sach %s" % e, rc == 0 and e == [] and chk() == 0)
        check("(o1) 4 dong, vat tu theo nhan (9002 khac ke hoach, 9003 khong ke hoach) / chi tiet mo coi -> khong co",
              q("SELECT string_agg(src_id || ':' || coalesce(material_code, '-') || ':' || coalesce(material_source, '-') "
                "|| ':' || stock_qty, ',' ORDER BY src_id) FROM mes_core.fact_stock_onhand")
              == ["9001:M5:t_label:10,9002:M1:t_label:7.5,9003:M1:t_label:3,9004:-:-:4"])
        check("(o1) stats %s" % ({k: v for k, v in st.items() if k.startswith("onhand")},),
              st.get("onhand_rows") == (4, 4) and st.get("onhand_key_diff") == (0, 0)
              and st.get("onhand_by_status") == {"D025001": (3, "21.5"), "D025002": (1, "3")}
              and st.get("onhand_label_miss") == {"chi_tiet_mo_coi": (1, 1, "4")})

        def bad(name, sql, want):
            """Sua tay core bang `sql`, --check phai SAI va co thong diep chua `want`; dung lai -> sach."""
            q(sql)
            e = oh_errs(db)
            check("(%s) %s -> SAI %s" % (name, sql, e), any(want in x for x in e))
            check("(%s) main --check -> 1" % name, chk() == 1)
            rc = run()
            check("(%s) dung lai sach" % name, rc == 0 and oh_errs(db) == [])

        # (o2) sua tay so ton: tong theo stock_status lech + phep tinh lai doc lap lech
        bad("o2", "UPDATE mes_core.fact_stock_onhand SET stock_qty = 11 WHERE src_id = 9001", "doc lap")
        bad("o2b", "UPDATE mes_core.fact_stock_onhand SET stock_qty = 11 WHERE src_id = 9001", "tong stock_qty")
        # (o3) xoa dong -> so dong lech raw
        bad("o3", "DELETE FROM mes_core.fact_stock_onhand WHERE src_id = 9002", "4 dong")
        # (o4) chen lai dong raw DELETED (9000, nhan 9001) -> so dong + trung nhan + doc lap
        bad("o4", "INSERT INTO mes_core.fact_stock_onhand (factory, as_of, src_id, label_id, material_code, stock_status, "
                  "blocked, stock_qty, before_go_live, state) VALUES ('FAC01', DATE '2026-09-18', 9000, 9001, 'M5', "
                  "'D025001', false, 999, false, 'DELETED')", "trung label_id")
        # (o5) doi vat tu -> chi phep tinh lai doc lap bat (tong ton khong doi)
        bad("o5", "UPDATE mes_core.fact_stock_onhand SET material_code = 'M1' WHERE src_id = 9001", "doc lap")
        # (o5b) doi vat tu ve theo ke hoach (M5) o dong nhan noi M1 -> doc lap bat
        bad("o5b", "UPDATE mes_core.fact_stock_onhand SET material_code = 'M5' WHERE src_id = 9002", "doc lap")
        # (o5c) B03e3c: doi nguon vat tu (ma giu nguyen) -> doc lap bat
        bad("o5c", "UPDATE mes_core.fact_stock_onhand SET material_source = 'gr_plan' WHERE src_id = 9001", "doc lap")
        bad("o5d", "UPDATE mes_core.fact_stock_onhand SET material_source = 't_label' WHERE src_id = 9004", "doc lap")
        # (o5e..g) tester B03e3c t5/t6: sua id / don vi / ten vat tu, GIU material_code -> doc lap phai bat
        bad("o5e", "UPDATE mes_core.fact_stock_onhand SET unit = 'EA' WHERE src_id = 9001", "doc lap")
        bad("o5f", "UPDATE mes_core.fact_stock_onhand SET unit = NULL WHERE src_id = 9001", "doc lap")
        bad("o5g", "UPDATE mes_core.fact_stock_onhand SET material_id = 41 WHERE src_id = 9002", "doc lap")
        bad("o5h", "UPDATE mes_core.fact_stock_onhand SET material_name = 'ten sai' WHERE src_id = 9003", "doc lap")
        # (o6) cot cam: ten thuong, ten viet hoa co khoang trang
        bad("o6", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN gr_pic text", "fact_stock_onhand.gr_pic")
        bad("o6b", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN \" GR_PIC \" text", "fact_stock_onhand. GR_PIC ")
        bad("o6c", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN i_usr_log_u text", "fact_stock_onhand.i_usr_log_u")
        # B03e3c: van ban tu do cua t_label / t_label_detail
        bad("o6d", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN re_print_reason text",
            "fact_stock_onhand.re_print_reason")
        bad("o6e", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN \"Remark\" text", "fact_stock_onhand.Remark")
        bad("o6f", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN reason text", "fact_stock_onhand.reason")
        # (o7) blocked sai chieu, (o8) trang thai la, (o9) doi bin
        bad("o7", "UPDATE mes_core.fact_stock_onhand SET blocked = NOT blocked WHERE src_id = 9003", "blocked")
        bad("o8", "UPDATE mes_core.fact_stock_onhand SET stock_status = 'D025009' WHERE src_id = 9004",
            "stock_status la: D025009")
        bad("o9", "UPDATE mes_core.fact_stock_onhand SET bin_code = 'B1' WHERE src_id = 9002", "doc lap")
        # (o10) stock_qty NULL -> NOT NULL
        bad("o10", "UPDATE mes_core.fact_stock_onhand SET stock_qty = NULL WHERE src_id = 9004", "stock_qty NULL")
        # (o11) kieu cot: stock_qty thanh text
        bad("o11", "ALTER TABLE mes_core.fact_stock_onhand ALTER COLUMN stock_qty TYPE text", "stock_qty kieu text")

        # ------------------------------------------------------------------ dot bien SQL
        # (m1) bo khu nhan -> 9006 cung nhan 9001 lot vao: so dong + trung nhan
        d = sql_dir(tmp, "m1", [("FROM s WHERE s.rn = 1 OR s.label_id IS NULL", "FROM s WHERE true")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m1) bo khu nhan -> SAI %s" % e, any("5 dong != t_stock_movement 4 dong" in x for x in e)
              and any("trung label_id" in x for x in e))
        # (m2) khu nhan giu id LON nhat -> 9006 (50) thay 9001 (10): so dong khop, doc lap + tong bat
        d = sql_dir(tmp, "m2", [("ORDER BY s.stock_movement_id) AS rn", "ORDER BY s.stock_movement_id DESC) AS rn")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m2) khu nhan sai chieu -> SAI %s" % e, any("doc lap" in x for x in e) and not any("!= t_stock" in x for x in e))
        # (m3) bo duong nhan -> 9003 mat M1, 9002 ve M5 theo ke hoach: doc lap bat (material_code khong NOT NULL)
        d = sql_dir(tmp, "m3", [("ON l.label_id = s1.label_id AND l.i_factory_code = s1.label_factory_code",
                                 "ON false")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m3) bo duong nhan -> SAI %s" % e, any("doc lap" in x and "9003" in x and "9002" in x for x in e))
        # (m4) ke hoach nhap dung TRUOC nhan -> 9002 ra M5: doc lap bat
        d = sql_dir(tmp, "m4", [("      AND ml.i_material_master_id IS NULL\n", ""),
                                ("coalesce(ml.i_code, m.i_code)", "coalesce(m.i_code, ml.i_code)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m4) ke hoach truoc nhan -> SAI %s" % e, any("doc lap" in x and "9002" in x for x in e))
        # (m4b) noi chi tiet bo cot nha may -> 9004 an chi tiet 9104 cua nha may song (M5): doc lap bat
        d = sql_dir(tmp, "m4b", [(" AND d.i_factory_code = l.label_detail_factory_code", "")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m4b) bo nha may o chi tiet -> SAI %s" % e, any("doc lap" in x and "9004" in x for x in e))
        # (m4c) loc DELETED o nhan (khac core_80) -> 9002 (nhan DELETED) ve ke hoach M5: doc lap bat
        d = sql_dir(tmp, "m4c", [("AND l.i_factory_code = s1.label_factory_code",
                                  "AND l.i_factory_code = s1.label_factory_code AND l.i_state <> 'DELETED'")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m4c) loc nhan DELETED -> SAI %s" % e, any("doc lap" in x and "9002" in x for x in e))
        # (m4d) nguon vat tu ghi sai ('gr_plan' cho dong theo nhan) -> doc lap bat
        d = sql_dir(tmp, "m4d", [("THEN 't_label'", "THEN 'gr_plan'")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m4d) nguon vat tu sai -> SAI %s" % e, any("doc lap" in x for x in e))
        # (m4e) bo DISTINCT ON cua label_no tu dong nhap: nhan co hai dong nhap -> nhan dong ton
        insert(db, "t_good_receipt_result", "FAC01", gr_result_id=8000, i_gr_plan_id=800, label_id=9001, label_no="LB1",
               bin_id=1, i_good_receipt_qty=10, i_good_receipt_date="2026-09-01", i_state="RUNNING")
        insert(db, "t_good_receipt_result", "FAC01", gr_result_id=8001, i_gr_plan_id=800, label_id=9001, label_no="LB1b",
               bin_id=1, i_good_receipt_qty=10, i_good_receipt_date="2026-09-01", i_state="RUNNING")
        d = sql_dir(tmp, "m4e", [("SELECT DISTINCT ON (r.label_id) r.label_id,", "SELECT r.label_id,")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m4e) bo DISTINCT ON dong nhap -> SAI %s" % e, any("trung src_id" in x for x in e)
              and any("5 dong != t_stock_movement 4 dong" in x for x in e))
        q("DELETE FROM public.t_good_receipt_result WHERE gr_result_id IN (8000, 8001)")
        # (m5) bo loc DELETED o CA lan dung lan phep dem (onhand_filter) -> dem khop; phep doc lap bat
        real = bc.onhand_filter
        bc.onhand_filter = lambda fac: "true"
        try:
            bc.build_db(db, "FAC01")
            e = oh_errs(db)
        finally:
            bc.onhand_filter = real
        check("(m5) bo DELETED o ca hai ben -> doc lap bat %s" % e,
              not any("!= t_stock" in x for x in e) and any("doc lap" in x for x in e))
        # (m6) bo co before_go_live cua DJVN khong lam --check SAI (chi log) nhung SQL thieu bien -> ROLLBACK
        d = sql_dir(tmp, "m6", [(":'as_of'::date", ":'as_of_sai'::date")])
        try:
            bc.build_db(db, "FAC01", sql_dir=d)
            check("(m6) bien psql sai ten phai loi", False)
        except bc.CoreError:
            check("(m6) ban cu nguyen sau loi", E.only_core())
        rc = run()
        check("sau dot bien sach", rc == 0 and oh_errs(db) == [] and chk() == 0)
        check("khong lot chuoi canh gac",
              q("SELECT count(*) FROM mes_core.fact_stock_onhand t WHERE row_to_json(t)::text LIKE %s"
                % lr._lit("%" + SENT + "%")) == ["0"] and n("fact_stock_onhand") == 4)
        # (o12) dong KHONG nhan (label_id NULL, song): core_90 co y giu (khong co gi de khu) -> dung + --check
        # phai SACH (label_id khong NOT NULL), hai dong NULL khong bi coi la trung nhan, so dong va tong ton
        # cua chung duoc dem (tester vong 1: truoc day --check SAI "label_id NULL"). Raw 20/09: 0 dong.
        insert(db, "t_stock_movement", "FAC01", stock_movement_id=9100, label_id=None, i_gr_plan_id=800, bin_id=1,
               stock_status="D025001", operation_type="D026001", gr_qty=5, total_gi_qty=0, stock_qty=5,
               i_state="RUNNING")
        insert(db, "t_stock_movement", "FAC01", stock_movement_id=9101, label_id=None, i_gr_plan_id=800, bin_id=1,
               stock_status="D025002", operation_type="D026001", gr_qty=2, total_gi_qty=2, stock_qty=0,
               i_state="RUNNING")
        rc = run()
        st = {}
        e = oh_errs(db, stats=st)
        check("(o12) dong khong nhan -> dung 0, --check sach %s" % e, rc == 0 and e == [] and chk() == 0)
        check("(o12) giu ca hai dong khong nhan", n("fact_stock_onhand") == 6 and st.get("onhand_rows") == (6, 6))
        check("(o12) dem dong khong nhan (dong, con ton, tong ton) %s" % (st.get("onhand_no_label"),),
              st.get("onhand_no_label") == (2, 1, "5"))
        check("(o12) tong ton theo trang thai co dong khong nhan %s" % (st.get("onhand_by_status"),),
              st.get("onhand_by_status") == {"D025001": (4, "26.5"), "D025002": (2, "3")})
        # nhan that trung van SAI khi co dong NULL (kiem trung chi bo qua NULL)
        q("UPDATE mes_core.fact_stock_onhand SET label_id = 9002 WHERE src_id = 9001")
        e = oh_errs(db)
        check("(o12) trung nhan that van bat khi co dong NULL %s" % e, any("trung label_id" in x for x in e))
        q("DELETE FROM public.t_stock_movement WHERE stock_movement_id IN (9100, 9101)")
        rc = run()
        check("sau (o12) sach", rc == 0 and oh_errs(db) == [] and n("fact_stock_onhand") == 4)

        # ------------------------------------------------------------------ DJVN1 (co moc go-live)
        # Ton KHONG cat moc (chu san pham 23/09: ton dau ky that); 9004 nhap 15/05 phai con, co before_go_live.
        dj = "raw_djvn_20260918"
        lr.psql("CREATE DATABASE %s" % dj)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", dj, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                    "-f", "-"], input=f.read(), stdin=None)
        check("(d0) nap fixture DJVN %s" % r.stderr.strip()[-300:], r.returncode == 0)
        insert(dj, "t_md_material_master", "DJVN1", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        seed(dj, "DJVN1")
        qd = lambda s: lr.psql(s, dj)  # noqa: E731
        bc.build_db(dj, "DJVN1")
        st = {}
        e = oh_errs(dj, "DJVN1", st)
        check("(d1) DJVN dung + --check sach %s" % e, e == [] and st.get("onhand_rows") == (4, 4))
        check("(d1) DJVN giu nhan truoc moc, co before_go_live",
              qd("SELECT string_agg(src_id || ':' || coalesce(material_code, '-') || ':' || before_go_live, ',' "
                 "ORDER BY src_id) FROM mes_core.fact_stock_onhand")
              == ["9001:M5:false,9002:M1:false,9003:M1:false,9004:-:true"]
              and st.get("onhand_before_go_live") == (1, 1, "4"))
        # (d2) SQL cat moc go-live -> so dong lech raw qua onhand_filter
        d = sql_dir(tmp, "d2", [("WHERE :onhand_filter",
                                 "WHERE :onhand_filter AND coalesce(s.gr_date >= nullif(:'onhand_go_live', '')::date, true)")])
        bc.build_db(dj, "DJVN1", sql_dir=d)
        e = oh_errs(dj, "DJVN1")
        check("(d2) cat moc go-live trong SQL -> SAI %s" % e, any("3 dong != t_stock_movement 4 dong" in x for x in e))
        # (d3) cat moc o CA lan dung lan phep dem (onhand_filter) -> dem khop; phep tinh lai doc lap bat
        real = bc.onhand_filter
        bc.onhand_filter = lambda fac: real(fac) + " AND coalesce(s.gr_date >= DATE '2026-06-01', true)"
        try:
            bc.build_db(dj, "DJVN1")
            e = oh_errs(dj, "DJVN1")
        finally:
            bc.onhand_filter = real
        check("(d3) cat moc o ca hai ben -> doc lap bat %s" % e,
              not any("!= t_stock" in x for x in e) and any("doc lap" in x and "9004" in x for x in e))
        # (d4) bo DISTINCT ON cua label_no tu dong xuat: nhan 9003 co them lan xuat mang so nhan -> nhan dong ton
        insert(dj, "t_good_issue_result", "DJVN1", gi_result_id=8101, i_gi_plan_id=810, label_id=9003, label_no="LBX3b",
               bin_id=1, gi_qty=1, i_good_issue_date="2026-09-11", i_state="RUNNING")
        d = sql_dir(tmp, "d4", [("SELECT DISTINCT ON (g.label_id) g.label_id,", "SELECT g.label_id,")])
        bc.build_db(dj, "DJVN1", sql_dir=d)
        e = oh_errs(dj, "DJVN1")
        check("(d4) bo DISTINCT ON dong xuat -> SAI %s" % e, any("trung src_id" in x for x in e))
        bc.build_db(dj, "DJVN1")
        check("(d5) DJVN dung lai sach", oh_errs(dj, "DJVN1") == []
              and lr.psql("SELECT count(*) FROM mes_core.fact_stock_onhand", dj) == ["4"])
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
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
