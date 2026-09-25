# -*- coding: utf-8 -*-
"""Nen chung cua hai bo ca hong fact_stock_move (B03e2a/b): du lieu mau, dong nhap/xuat (v1), dot bien SQL, loc loi.

Tach tu test_build_core_move_hong.py (B20e): mot file 845 s (~67% tran) khi chay rieng, vuot quy tac 15 phut.
test_build_core_move_hong.py giu (v1)-(v4) TMS; test_build_core_move_hong_djvn.py giu (v5)-(v6k) DJVN + B03e2b
va dung lai trang thai raw TMS sau (v1)-(v4) bang seed_v1 (cac khoi (v2)-(v4) chi sua core / them roi xoa raw).
Khong phai bo kiem thu (ten bat dau `_`, run_all khong goi).
"""
import os
import secrets
import shutil
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import insert  # noqa: E402

DJ = "raw_djvn_20260918"
# Chuoi canh gac trong van ban tu do cua nguon: thay trong core la lot cot cam
SENT = "CANHGAC_" + secrets.token_hex(4)
LABEL_DUP_LOG = "raw t_label %d cap (label_id, i_factory_code) trung"
LABEL_DUP_HINT = "co the do t_label trung"


def move_errs(db, fac, stats=None):
    """Chi loi lien quan fact_stock_move (DB nho: cac fact khac co the bao loi khong lien quan)."""
    return [e for e in bc.check_db(db, fac, stats) if "stock_move" in e]


def ids(db, where="true"):
    return lr.psql("SELECT coalesce(string_agg(kind || src_id, ',' ORDER BY kind DESC, src_id), '') "
                   "FROM mes_core.fact_stock_move WHERE %s" % where, db)[0]


def sql_dir(tmp, name, pairs, check):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_80.

    `check` cua bo goi: moi cap la mot ca (khong tim thay chuoi goc = dot bien khong con tac dung)."""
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


def seed_v1(db):
    """Dong nhap/xuat TMS cua khoi (v1). Bo _djvn dua vao day de dung lai dung trang thai raw TMS sau (v1)-(v4):
    so dem (v6) (nguon so luong, dong thieu ngay) gom ca cac dong nay."""
    g = lambda rid, **kw: gr(db, "FAC01", rid, **kw)  # noqa: E731
    o = lambda rid, **kw: gi(db, "FAC01", rid, **kw)  # noqa: E731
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
