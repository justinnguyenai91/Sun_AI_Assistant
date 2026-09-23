# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_onhand (B03e3): sua tay so ton / vat tu / blocked / trang thai, xoa dong, chen dong
DELETED, them cot cam (ke ca ten viet hoa co khoang trang), va dot bien SQL (bo khu nhan, bo nhanh vat tu qua lan
xuat, bo loc DELETED o ca hai ben) -> moi ca --check phai SAI; dung lai thi sach.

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

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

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
    # lan xuat dau tien cua nhan 9003 (khong co ke hoach nhap) -> vat tu M1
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
        check("(o1) 4 dong, vat tu qua ke hoach nhap / lan xuat dau tien / khong co",
              q("SELECT string_agg(src_id || ':' || coalesce(material_code, '-') || ':' || stock_qty, ',' ORDER BY src_id) "
                "FROM mes_core.fact_stock_onhand") == ["9001:M5:10,9002:M5:7.5,9003:M1:3,9004:-:4"])
        check("(o1) stats %s" % ({k: v for k, v in st.items() if k.startswith("onhand")},),
              st.get("onhand_rows") == (4, 4) and st.get("onhand_key_diff") == (0, 0)
              and st.get("onhand_by_status") == {"D025001": (3, "21.5"), "D025002": (1, "3")})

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
        # (o6) cot cam: ten thuong, ten viet hoa co khoang trang
        bad("o6", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN gr_pic text", "fact_stock_onhand.gr_pic")
        bad("o6b", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN \" GR_PIC \" text", "fact_stock_onhand. GR_PIC ")
        bad("o6c", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN i_usr_log_u text", "fact_stock_onhand.i_usr_log_u")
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
        # (m3) bo nhanh vat tu qua lan xuat -> 9003 mat M1: doc lap bat (material_code khong NOT NULL)
        d = sql_dir(tmp, "m3", [("AND m.i_material_master_id IS NULL\n", "AND false\n")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = oh_errs(db)
        check("(m3) bo vat tu qua lan xuat -> SAI %s" % e, any("doc lap" in x and "9003" in x for x in e))
        # (m4) nhanh xuat lay lan xuat CUOI (khac vat tu) -> doc lap bat
        insert(db, "t_md_good_issue_plan", "FAC01", i_gi_plan_id=811, gi_no="GI811", plan_date="2026-09-01", plan_qty=5,
               gi_type="D020005", material_id=43, i_state="RUNNING")
        insert(db, "t_good_issue_result", "FAC01", gi_result_id=8101, i_gi_plan_id=811, label_id=9003, bin_id=1, gi_qty=1,
               i_good_issue_date="2026-09-11", i_state="RUNNING")
        d = sql_dir(tmp, "m4", [("ORDER BY g.label_id, g.gi_result_id\n)", "ORDER BY g.label_id, g.gi_result_id DESC\n)")])
        bc.build_db(db, "FAC01", sql_dir=d)
        st = {}
        e = oh_errs(db, stats=st)
        check("(m4) lay lan xuat cuoi -> SAI %s" % e, any("doc lap" in x and "9003" in x for x in e))
        check("(m4) nhan xuat hai vat tu duoc dem %s" % st.get("onhand_gi_conflict"), st.get("onhand_gi_conflict") == 1)
        q("DELETE FROM public.t_good_issue_result WHERE gi_result_id = 8101")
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
