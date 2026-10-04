# -*- coding: utf-8 -*-
"""Nen chung cua ba bo ca hong fact_stock_onhand (B03e3): du lieu mau, dot bien SQL, loc loi onhand.

Tach tu test_build_core_onhand_hong.py (B20b): mot file ~29 phut chay rieng, vuot tran 25 phut/bo cua run_all.
Ba bo (onhand_hong / onhand_hong_cot / onhand_hong_dot) chay song song, ca giu nguyen, tong 110 ca.
Khong phai bo kiem thu (ten bat dau `_`, run_all khong goi).
"""
import os
import secrets
import shutil
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.dw import build_core as bc  # noqa: E402

from _fact_base import insert  # noqa: E402

# Chuoi canh gac trong van ban tu do cua nguon: thay trong core la lot cot cam
SENT = "CANHGAC_" + secrets.token_hex(4)


def oh_errs(db, fac="FAC01", stats=None):
    """Chi loi lien quan fact_stock_onhand (DB nho: cac fact khac co the bao loi khong lien quan)."""
    return [e for e in bc.check_db(db, fac, stats) if "stock_onhand" in e]


def sql_dir(tmp, name, pairs, check):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_90.

    `check` cua bo goi: moi cap la mot ca (khong tim thay chuoi goc = dot bien khong con tac dung)."""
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
    # 9002: nhan HIDDEN -> M1, KHAC ke hoach 800 (M5): lay theo nhan (nhan khong RUNNING van noi vat tu). Truoc B09c2b6
    # la DELETED; tu luat 04/10 nhan DELETED bi bo han dong ton (test_build_core_label_deleted_b09c2b6)
    lab(9002, 9102, i_state="HIDDEN")
    det(9102, 40)
    # 9003 khong ke hoach nhap -> M1 chi qua nhan
    lab(9003, 9103)
    det(9103, 40)
    # 9004: nhan tro chi tiet cua FAC02 (da bi loc); chi tiet 9104 cung id o nha may song (M5) KHONG duoc lay
    lab(9004, 9104, label_detail_factory_code="FAC02")
    det(9104, 43)


def make_bad(E, db, check):
    """bad(name, sql, want): sua tay core bang `sql`, --check phai SAI va co thong diep chua `want`; dung lai -> sach."""
    def bad(name, sql, want):
        E.q(sql)
        e = oh_errs(db)
        check("(%s) %s -> SAI %s" % (name, sql, e), any(want in x for x in e))
        check("(%s) main --check -> 1" % name, E.chk() == 1)
        rc = E.run()
        check("(%s) dung lai sach" % name, rc == 0 and oh_errs(db) == [])
    return bad


def base_ready(E, db, stats=None):
    """Dung nen FAC01 cho ca ba bo (B20c: bo dau cung goi, khong lap seed). Tra danh sach loi (rong = san sang);
    `stats` (dict) -> nhan so lieu --check cua lan kiem nen (ca (o1) cua bo dau so tren do)."""
    E.seed_base()
    seed(db, "FAC01")
    rc = E.run()
    e = oh_errs(db, stats=stats)
    return ([] if rc == 0 else ["dung nen ma %s" % rc]) + e
