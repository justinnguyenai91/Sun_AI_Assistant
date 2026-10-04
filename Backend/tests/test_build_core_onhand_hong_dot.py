# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_onhand (B03e3), phan 3/3: dot bien SQL (bo khu nhan, bo / dao duong vat tu theo nhan
(B03e3c), bo cot nha may o chi tiet nhan, loc nhan DELETED, bo DISTINCT ON, bo loc DELETED o ca hai ben, bien psql
sai), chuoi canh gac khong lot vao core, va DJVN1 (moc go-live: giu ton truoc moc, cat moc -> SAI).
Tach tu test_build_core_onhand_hong.py (B20b, ca giu nguyen); nen chung o _onhand_base.py. Ca (o1) chi nam o phan 1:
o day dung nen khong tinh ca, nen hong thi van in SAI.

Chay:  python tests/test_build_core_onhand_hong_dot.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import FIXTURE, ENV_KEYS, IMAGE, Clock, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402
from _onhand_base import SENT, base_ready, oh_errs, seed  # noqa: E402
from _onhand_base import sql_dir as _sql_dir  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def setup(name, cond):
    """Buoc dung nen (khong phai ca, da tinh o phan 1): hong van in SAI de run_all bao HONG."""
    global fails
    if not cond:
        fails += 1
        print("SAI  nen:", name)


def sql_dir(tmp, name, pairs):
    return _sql_dir(tmp, name, pairs, check)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bco_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, setup):
            return
        E = Env(tmp)
        db = E.db
        q, run, chk, n = E.q, E.run, E.chk, E.n
        e = base_ready(E, db)
        setup("dung nen sach %s" % e, e == [])
        if e:
            return
        blk("(m)")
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
        # (m4c) chi noi nhan RUNNING (khac core_80) -> 9002 (nhan HIDDEN) ve ke hoach M5: doc lap bat. B09c2b6: nhan
        # DELETED da bi bo ca dong o buoc loc nen dot bien cu (`<> 'DELETED'` o phep noi) tuong duong, khong con kiem duoc
        d = sql_dir(tmp, "m4c", [("AND l.i_factory_code = s1.label_factory_code",
                                  "AND l.i_factory_code = s1.label_factory_code AND l.i_state = 'RUNNING'")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m4c) chi noi nhan RUNNING -> SAI %s" % e, any("doc lap" in x and "9002" in x for x in e))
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

        blk("(d)")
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
CLOCK.show()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
