# -*- coding: utf-8 -*-
"""B09c2b6 — kiem thu doc lap (sun-tester): co pha luat "nhan / dot in DELETED -> bo moi bien dong kho".

Ca (moi ca chay cho CA HAI nha may FAC01 va DJVN1, cung mot container, xoa bang public giua hai luot):
  910 nhan DELETED, khong co dot in (label_detail_id NULL)       -> BO (chinh nhan da xoa)
  911 nhan RUNNING, khong co dot in (mo coi)                      -> GIU
  912 nhan i_state 'deleted' (chu thuong)                         -> GIU (so khop dung 'DELETED' nhu STATE_LIVE)
  913 nhan i_state ' DELETED' (co khoang trang)                   -> GIU (nhu tren) — ghi nhan hanh vi
  914 nhan RUNNING, dot in o nha may khac (OTH2) DELETED          -> BO (noi theo label_detail_factory_code)
  915 nhan chi co o nha may khac (OTHER) va DELETED               -> GIU (khong khop nhan + nha may)
  916 nhan HIDDEN, dot in HIDDEN (i_state NOT NULL trong DDL) -> GIU
  917 nhan RUNNING, dot in DELETED, dong bien dong HIDDEN         -> BO
  918 nhan DELETED, dot in RUNNING, dong bien dong HIDDEN         -> BO
  919 dong co label_id 919 nhung label_factory_code NULL (nhan 919 DELETED co that) -> GIU
  920 label_id khong co trong t_label                             -> GIU
  NULL dong khong nhan                                            -> GIU
  900 nhan song                                                   -> GIU
Kiem nhap khong ke hoach: 6100 (900 song + 917 chet) -> BO ca lan; 6101 (920 khong co t_label) -> GIU;
6102 (912 'deleted') -> GIU.
Moi bang: fact_stock_period (tong gr_to_wh = tong cac luy thua 2 cua dong giu), fact_stock_onhand, fact_stock_move,
fact_inspection, doi_chieu_ky.sql_dong; --check phai sach (core va phep tinh lai doc lap dong y nhau).

Chay:  python tests/test_build_core_label_deleted_b09c2b6_tester.py  (tu Backend). Khong Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; mkdtemp xoa qua dung bien do.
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
from app.dw import doi_chieu_ky as dk  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, ENV_KEYS, IMAGE, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
SP, OH, IN, MV = bc.STOCK_PERIOD_TABLE, bc.ONHAND_TABLE, bc.INSP_TABLE, bc.MOVE_TABLE

# label -> (luy thua 2 cho so luong, giu?)
CASES = {900: (0, True), 910: (1, False), 911: (2, True), 912: (3, True), 913: (4, True), 914: (5, False),
         915: (6, True), 916: (7, True), 917: (8, False), 918: (9, False), 919: (10, True), 920: (11, True),
         None: (12, True)}
TABLES = ("t_md_period_closing", "t_period_closing", "t_md_material_master", "t_label", "t_label_detail",
          "t_stock_movement_adjustment_history", "t_stock_movement", "t_md_good_receipt_plan", "t_md_purchase_gr_plan",
          "t_inspection_gr_result", "t_inspection_gr_label_result", "t_inspection_gr_plan_result",
          "t_good_receipt_result", "t_good_issue_result", "t_md_good_issue_plan", "t_md_shipping_gi_plan")


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def seed(F):
    def ins(t, fac=F, **kw):
        insert(DB, t, fac, **kw)

    ins("t_md_period_closing", i_period_closing_item_id=1, i_item="INVENTORY", i_rank=1, i_type="INVENTORY",
        i_state="RUNNING")
    ins("t_period_closing", period_closing_id=102, i_period_closing_item_id=1, month="2026-07",
        start_time="2026-06-30 10:00:00", process_time="2026-07-31 10:00:00", status="DONE", i_state="RUNNING",
        number_of_run=1, item="x", process="x")
    ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING",
        i_material_id="R40")
    # (label, detail, label_state, detail_state, label_fac, detail_fac)
    labs = [(900, 9900, "RUNNING", "RUNNING", F, F), (910, None, "DELETED", None, F, None),
            (911, None, "RUNNING", None, F, None), (912, 9912, "deleted", "RUNNING", F, F),
            (913, 9913, " DELETED", "RUNNING", F, F), (914, 9914, "RUNNING", "DELETED", F, "OTH2"),
            (915, 9915, "DELETED", "RUNNING", "OTHER", "OTHER"), (916, 9916, "HIDDEN", "HIDDEN", F, F),
            (917, 9917, "RUNNING", "DELETED", F, F), (918, 9918, "DELETED", "RUNNING", F, F),
            (919, 9919, "DELETED", "RUNNING", F, F)]
    for lab, det, ls, ds, lf, df in labs:
        ins("t_label", fac=lf, label_id=lab, label_detail_id=det, label_detail_factory_code=df, label_no="TL%d" % lab,
            i_state=ls)
        if det is not None:
            ins("t_label_detail", fac=df, label_detail_id=det, i_material_id=40, i_material_factory_code=F,
                i_state=ds)
    ins("t_md_good_receipt_plan", i_gr_plan_id=1, gr_no="GR1", gr_type="D020001", material_id=40, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=1, pur_order_no="PUR1")
    ins("t_md_good_issue_plan", i_gi_plan_id=11, gi_no="GI11", plan_date="2026-07-01", plan_qty=10, gi_type="D020001",
        material_id=40, i_state="RUNNING")
    ins("t_md_shipping_gi_plan", i_gi_plan_id=11, so_no="SO1")
    for lab, (p, _keep) in CASES.items():
        q = 2 ** p
        st = "HIDDEN" if lab in (917, 918) else "RUNNING"
        lf = None if lab in (919, None) else F
        n = p + 1
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=n, operation_type="D026001",
            stock_qty_change=q, process_time="2026-07-10 03:00", label_id=lab, label_factory_code=lf, i_state=st,
            i_dte_log_i="2026-07-10 03:00", i_gr_plan_id=1)
        ins("t_stock_movement", stock_movement_id=5000 + n, label_id=lab, label_factory_code=lf,
            stock_status="D025001", stock_qty=q, gr_qty=q, gr_date="2026-07-10 01:00", i_gr_plan_id=1, i_state=st)
        ins("t_good_receipt_result", gr_result_id=7000 + n, i_gr_plan_id=1, label_id=lab, label_factory_code=lf,
            label_no="LB%d" % n, i_good_receipt_qty=q, i_good_receipt_date="2026-07-10", i_state=st)
        ins("t_good_issue_result", gi_result_id=8000 + n, i_gi_plan_id=11, label_id=lab, label_factory_code=lf,
            label_no="LB%d" % n, gi_qty=q, i_good_issue_date="2026-07-11", i_state=st)

    def insp(iid, labels):
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-07-10 03:00",
            i_dte_log_i="2026-07-10 01:00", qty=10, sample_qty=1, ng_qty=0, qc_result="D024001", i_state="RUNNING")
        for k, lab in enumerate(labels):
            ins("t_inspection_gr_label_result", inspection_id=iid, gr_plan_inspection_id=iid * 10 + k, label_id=lab)
    insp(6100, (900, 917))
    insp(6101, (920,))
    insp(6102, (912,))


def run_factory(F):
    seed(F)
    bc.build_db(DB, F)
    keep_n = sorted(CASES[k][0] + 1 for k in CASES if CASES[k][1])
    want_qty = sum(2 ** CASES[k][0] for k in CASES if CASES[k][1])
    r = lr.psql("SELECT coalesce(sum(gr_to_wh), 0)::bigint || '|' || coalesce(sum(src_rows), 0) FROM mes_core.%s "
                "WHERE month = '2026-07'" % SP, DB)
    check("[%s] fact_stock_period gr_to_wh = %d, src_rows = %d: %s" % (F, want_qty, len(keep_n), r),
          r == ["%d|%d" % (want_qty, len(keep_n))])
    oh = sorted(int(x) - 5000 for x in lr.psql("SELECT src_id FROM mes_core.%s" % OH, DB))
    check("[%s] fact_stock_onhand giu dung %s: %s" % (F, keep_n, oh), oh == keep_n)
    gr = sorted(int(x) - 7000 for x in lr.psql("SELECT src_id FROM mes_core.%s WHERE kind = 'GR'" % MV, DB))
    gi = sorted(int(x) - 8000 for x in lr.psql("SELECT src_id FROM mes_core.%s WHERE kind = 'GI'" % MV, DB))
    check("[%s] fact_stock_move GR giu dung %s: %s" % (F, keep_n, gr), gr == keep_n)
    check("[%s] fact_stock_move GI giu dung %s: %s" % (F, keep_n, gi), gi == keep_n)
    ik = sorted(lr.psql("SELECT src_id FROM mes_core.%s" % IN, DB))
    check("[%s] fact_inspection: bo 6100 (co nhan chet), giu 6101 / 6102: %s" % (F, ik), ik == ["6101", "6102"])
    dong = lr.psql(dk.sql_dong(F, "2026-06-30 10:00:00", "2026-07-31 10:00:00"), DB)
    tot = 0
    for x in dong:
        parts = x.split("|")
        nums = [p for p in parts if p.lstrip("-").replace(".", "", 1).isdigit()]
        tot += int(float(nums[-1])) if nums else 0
    check("[%s] doi_chieu_ky.sql_dong tong = %d: %s" % (F, want_qty, dong), tot == want_qty)
    # 6101 (nhan 920 khong co t_label) khong ra vat tu -> --check bao "material_code NULL" (luat co tu truoc B09c2b6,
    # khong lien quan nhan chet) -> loai rieng dong do, moi loi khac phai rong
    e = [x for x in bc.check_db(DB, F) if not x.startswith("fact_inspection.material_code NULL 1 dong")]
    check("[%s] --check sach (core va phep tinh lai doc lap dong y o moi ca la) %s" % (F, e), e == [])


def mutate_label_dead(F):
    """Dot bien DINH NGHIA chung: label_dead quen nhanh dot in (chi xet nhan). Core (core_75 / core_90 / move) va
    doi_chieu_ky doi theo; phep tinh lai doc lap cua onhand / move KHONG doi -> phai SAI. fact_stock_period: --check
    dung chung label_live qua doi_chieu_ky nen KHONG bat duoc (ghi nhan, chi K21 vs API bat)."""
    real = bc.label_dead
    bc.label_dead = lambda a: real(a).replace(" OR xd.i_state = 'DELETED'", "")
    try:
        check("(m) dot bien that su doi chuoi", "xd.i_state" not in bc.label_live("s"))
        bc.build_db(DB, F)
        e = bc.check_db(DB, F)
    finally:
        bc.label_dead = real
    check("(m) label_dead quen dot in -> --check SAI fact_stock_onhand %s" % e,
          any(x.startswith(OH) for x in e))
    check("(m) label_dead quen dot in -> --check SAI fact_stock_move %s" % e, any(x.startswith(MV) for x in e))
    check("(m) ghi nhan: fact_stock_period KHONG bi --check bat (dung chung label_live) %s" % e,
          not any(x.startswith(SP) for x in e))
    bc.build_db(DB, F)


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b09c2b6t_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        run_factory("FAC01")
        mutate_label_dead("FAC01")
        lr.psql("TRUNCATE %s" % ", ".join("public." + t for t in TABLES), DB)
        run_factory("DJVN1")
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    main()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
