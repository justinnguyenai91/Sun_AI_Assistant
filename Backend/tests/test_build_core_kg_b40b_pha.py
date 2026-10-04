# -*- coding: utf-8 -*-
"""B40b — sun-tester doc lap (vong 2): co tinh lam hong canh NCC -> vat tu (ncc_giao_vat_tu / ncc_kiem_nhap).

Container tam sun_test_<ngau nhien> (qua _sun_core_base.start), thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw,
khong goi MES / Groq. Ca (TMS, doi tac 70..73, vat tu 71/72, ke hoach 900..905):
  P1 RT RETURN + CANCEL RETURN tren phieu mua vao NGAY KHONG CO GR (21/09) -> khong co canh 21/09
  P2 kiem theo nhan (khong ke hoach, khong NCC) -> khong canh, dem qc_label
  P3 NCC trung id giua hai nha may TRONG CUNG raw: (70, FAC01) va (70, DJVN1) ten khac; ke hoach 902 tro (70, DJVN1)
     -> canh KHONG duoc gan nham vao NCC 70 cua FAC01 (hoac --check phai SAI)
  P4 qc_result la: chu thuong 'd024001', co khoang trang 'D024001 ', rong '' -> khong canh, dem qc_odd
  P5 nhap thieu ngay: i_good_receipt_date NULL (qty co) -> khong canh; qty NULL + t_stock_movement.gr_date UTC
     17/09 18:00 -> ngay VN 18/09 (canh 18/09)
  P6 ranh gioi UTC+7 cua kiem: inspection_time la UTC (raw that: gio 0..10 + 23 — gio lam viec VN 7..17);
     31/12 23:30 UTC = 01/01 06:30 VN -> canh phai la 2027-01-01
  P7 DJVN truoc go-live: kiem 31/05 17:30 UTC (= 01/06 00:30 VN) va GR 31/05 -> GR cat; kiem nen giu (ngay VN 01/06)
  P8 bad_type: fact_stock_move.partner_id / line_id -> text, fact_inspection.date -> text, partner_id -> numeric, moi ca
     KEM kg_edge ncc_* n_rows + 1: --check van SAI o cot kieu VA o kg_edge (tinh lai doc lap tu raw), khong vang loi
  P8 (B40h): cot lech kieu chi bo cong nguoc rel doc cot do (SAI, ghi rel + cot); qty text khong vang loi _check_move
  P11 (B40h) lan kiem nhan lech ngay (cot date) -> --check SAI o phep tinh lai doc lap fact_inspection
  P10 dot bien core_60 bo +7 gio (ngay UTC) -> --check SAI (vong 2)
  P9 bang trong: nha may khong co nhap / kiem mua -> --check sach, do phu WARNING (khong SAI)
Chay: python tests/test_build_core_kg_b40b_pha.py (tu Backend).
"""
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
from _fact_base import DB, docker_ok, restore_env, sh  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.recs = []

    def emit(self, record):
        self.recs.append(record)


def grab_check(db, fac):
    st, g = {}, _Grab()
    lv0, pr0 = bc.log.level, bc.log.propagate
    bc.log.addHandler(g)
    bc.log.setLevel(logging.DEBUG)
    bc.log.propagate = False
    try:
        try:
            e = bc.check_db(db, fac, st)
        except bc.CoreError as ex:
            e = ["VANG LOI: %s" % str(ex)[-300:]]
    finally:
        bc.log.removeHandler(g)
        bc.log.setLevel(lv0)
        bc.log.propagate = pr0
    return e, st, [r.getMessage() for r in g.recs if r.levelno >= logging.WARNING]


def gr_plan(ins, pid, mat, supplier=None, sup_fac=None, prod=False):
    ins("t_md_good_receipt_plan", i_gr_plan_id=pid, gr_no="GR%d" % pid, plan_date="2026-09-01", plan_qty=10,
        gr_type="D020001", material_id=mat, i_state="RUNNING")
    if prod:
        ins("t_md_production_gr_plan", i_gr_plan_id=pid, line_id=1)
        return
    kw = dict(i_gr_plan_id=pid, pur_order_no="PUR%d" % pid, supplier_id=supplier)
    if sup_fac:
        kw["supplier_factory_code"] = sup_fac
    ins("t_md_purchase_gr_plan", **kw)


def gr_res(ins, rid, pid, d, **kw):
    ins("t_good_receipt_result", **dict(dict(gr_result_id=rid, i_gr_plan_id=pid, label_id=rid, label_no="LB%d" % rid,
                                             bin_id=1, i_good_receipt_qty=5, i_good_receipt_date=d,
                                             i_state="RUNNING"), **kw))


def insp(ins, iid, pid, ts, qc, **kw):
    ins("t_inspection_gr_result", **dict(dict(inspection_id=iid, inspection_time=ts, qty=10, sample_qty=2, ng_qty=0,
                                              qc_result=qc, i_state="RUNNING"), **kw))
    if pid is not None:
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=pid)


def seed(T, D):
    ins = T.ins
    ins("t_partner_code", i_partner_code_id=70, i_code="PT70", i_national_name="NCC 70 TMS", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=73, i_code="PT73", i_national_name="NCC 73", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=71, i_code="M71", i_name="m71", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=72, i_code="M72", i_name="m72", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    gr_plan(ins, 900, 71, supplier=70)
    gr_plan(ins, 903, 72, supplier=73)
    # P1: GR 17/09; RT 21/09 (UTC 20/09 20:00 -> VN 21/09) khong co GR
    gr_res(ins, 9000, 900, "2026-09-17")
    for hid, op, q in ((9300, bc.MOVE_RT_RETURN, 3), (9301, bc.MOVE_RT_CANCEL, -3)):
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, i_gr_plan_id=900, operation_type=op,
            stock_qty_change=q, process_time="2026-09-20 20:00", bin_id=1, i_state="RUNNING")
    # P5: ngay NULL, qty co -> khong canh; qty NULL + sm.gr_date UTC 17/09 18:00 -> VN 18/09
    gr_res(ins, 9030, 903, None)
    gr_res(ins, 9031, 903, None, i_good_receipt_qty=None)
    ins("t_stock_movement", stock_movement_id=9531, label_id=9031, gr_date="2026-09-17 18:00", gr_qty=7,
        stock_qty=7, i_gr_plan_id=903, bin_id=1, stock_status="D025001", i_state="RUNNING")
    # P2: kiem theo nhan, khong ke hoach
    insp(ins, 7000, None, "2026-09-17 03:00", "D024001")
    ins("t_label_detail", label_detail_id=7700, i_material_id=71, i_supplier_id=70)
    ins("t_label", label_id=7701, label_detail_id=7700)
    ins("t_inspection_gr_label_result", inspection_id=7000, label_id=7701)
    # P4
    insp(ins, 7010, 900, "2026-09-17 03:00", "d024001")
    insp(ins, 7011, 900, "2026-09-17 03:00", "D024001 ")
    insp(ins, 7012, 900, "2026-09-17 03:00", "")
    # P6: 31/12 23:30 UTC = 01/01 06:30 VN; 01/01 01:00 UTC = 01/01 08:00 VN -> ca hai ngay 2027-01-01
    insp(ins, 7030, 903, "2026-12-31 23:30", "D024002")
    insp(ins, 7031, 903, "2027-01-01 01:00", "D024002")
    # P6b (vong 2): giay cuoi 01/01 VN (16:59:59 UTC) van 01/01; giay dau 02/01 VN (17:00:00 UTC) sang 02/01
    insp(ins, 7032, 903, "2027-01-01 16:59:59", "D024002")
    insp(ins, 7033, 903, "2027-01-01 17:00:00", "D024002")
    # DJVN (P7)
    D.ins("t_partner_code", i_partner_code_id=70, i_code="PT70D", i_national_name="NCC 70 DJVN", i_state="RUNNING")
    D.ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    gr_plan(D.ins, 900, 40, supplier=70)
    gr_res(D.ins, 9000, 900, "2026-05-31")
    insp(D.ins, 7040, 900, "2026-05-31 17:30", "D024002")


def seed_p3(T):
    """P3: cung id 70 nhung ban ghi cua DJVN1 nam trong raw TMS (ten khac); ke hoach 902 tro (70, DJVN1)."""
    ins = T.ins
    ins("t_partner_code", i_partner_code_id=70, i_factory_code="DJVN1", i_code="PT70D",
        i_national_name="NCC 70 DJVN", i_state="RUNNING")
    gr_plan(ins, 902, 72, supplier=70, sup_fac="DJVN1")
    gr_res(ins, 9020, 902, "2026-09-17")
    insp(ins, 7020, 902, "2026-09-17 03:00", "D024002")


def edges(q, rel):
    return sorted(q("SELECT concat_ws('|', src_id, dst_id, first_date, n_rows, coalesce(level, '-')) "
                    "FROM mes_core.kg_edge WHERE rel = '%s'" % rel))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b40b_pha_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        got = start(cname, tmp, check)
        if got is None:
            return
        T, D = got
        q, qd = T.q, D.q
        # P9 truoc khi nap: nha may chua co nhap / kiem mua nao
        e, st, wn = grab_check(DB, "FAC01")
        check("P9 bang trong: --check sach %s" % e, e == [])
        check("P9 bang trong: do phu WARNING (khong SAI), kg_receipt gr=0 qc=0 %s"
              % (st.get("kg_receipt") or {}).get("cover"),
              (st.get("kg_receipt") or {}).get("gr") == 0 and (st.get("kg_receipt") or {}).get("qc") == 0
              and any("do phu thap" in x and "ncc_giao_vat_tu" in x for x in wn))
        check("P9 bang trong: 0 canh NCC", edges(q, "ncc_giao_vat_tu") == [] and edges(q, "ncc_kiem_nhap") == [])

        seed(T, D)
        bc.build_db(DB, "FAC01")
        bc.build_db(DJVN, "DJVN1")
        e, st, wn = grab_check(DB, "FAC01")
        check("TMS --check sach %s" % e, e == [])
        gv, kn = edges(q, "ncc_giao_vat_tu"), edges(q, "ncc_kiem_nhap")
        print("     giao:", gv)
        print("     kiem:", kn)
        kr = st.get("kg_receipt") or {}
        print("     kg_receipt:", kr)

        # P1
        check("P1 RT tren phieu mua 21/09 khong sinh canh %s" % gv, not any("2026-09-21" in x for x in gv)
              and not any("2026-09-20" in x for x in gv))
        check("P1 rt dem 2 dong RT mua %s" % kr.get("rt"), kr.get("rt") == 2)
        check("P1 GR 17/09 cua NCC 70 -> vat tu 71 la mot canh n1", "70|71|2026-09-17|1|-" in gv)
        # P2
        check("P2 kiem theo nhan dem qc_label = 1, khong canh %s" % kr.get("qc_label"), kr.get("qc_label") == 1)
        # P4
        check("P4 qc_result la 'd024001' / 'D024001 ' / '' khong thanh canh, dem qc_odd %s" % kr.get("qc_odd"),
              not any(x.startswith("70|71|") and "2026-09-17" in x for x in kn)
              and sum((kr.get("qc_odd") or {}).values()) == 3)
        check("P4 WARNING co ma la", any("ncc_kiem_nhap" in x and "d024001" in x for x in wn))
        # P5
        check("P5 GR ngay NULL khong canh, dem gr_no_date >= 1 %s" % kr.get("gr_no_date"),
              (kr.get("gr_no_date") or 0) >= 1 and not any("None" in x for x in gv))
        check("P5 GR qty NULL lay ngay VN tu gr_date UTC 17/09 18:00 -> 18/09 %s" % gv, "73|72|2026-09-18|1|-" in gv)
        # P6
        check("P6 kiem 31/12 23:30 UTC (01/01 06:30 VN) + 01/01 01:00 + 01/01 16:59:59 UTC -> MOT canh 2027-01-01 n3, "
              "khong con canh 31/12 %s" % kn,
              "73|72|2027-01-01|3|D024002" in kn and not any("2026-12-31" in x for x in kn))
        check("P6b 01/01 17:00:00 UTC (= 02/01 00:00 VN) -> canh 2027-01-02 n1 %s" % kn, "73|72|2027-01-02|1|D024002" in kn)
        fd = q("SELECT string_agg(src_id || ':' || date, ',' ORDER BY src_id) FROM mes_core.fact_inspection "
               "WHERE src_id BETWEEN 7030 AND 7033")
        check("P6 fact_inspection.date theo gio VN, inspection_time giu UTC %s" % fd,
              fd == ["7030:2027-01-01,7031:2027-01-01,7032:2027-01-01,7033:2027-01-02"]
              and q("SELECT inspection_time::text FROM mes_core.fact_inspection WHERE src_id = 7030")
              == ["2026-12-31 23:30:00"])
        # P7
        ed = bc.check_db(DJVN, "DJVN1")
        check("P7 DJVN --check sach %s" % ed, ed == [])
        dg, dk = edges(qd, "ncc_giao_vat_tu"), edges(qd, "ncc_kiem_nhap")
        check("P7 DJVN GR 31/05 cat moc go-live %s" % dg, dg == [])
        check("P7 DJVN kiem 31/05 17:30 UTC (= 01/06 00:30 VN) giu, canh 2026-06-01 %s" % dk,
              dk == ["70|40|2026-06-01|1|D024002"])

        # P8 bad_type + kg_edge hong cung luc
        def bad(tag, alter, undo, rel, want_type):
            q(alter)
            q("UPDATE mes_core.kg_edge SET n_rows = n_rows + 1 WHERE rel = '%s' AND src_id = 73" % rel)
            try:
                e, _st, wn = grab_check(DB, "FAC01")
            finally:
                q("UPDATE mes_core.kg_edge SET n_rows = n_rows - 1 WHERE rel = '%s' AND src_id = 73" % rel)
                q(undo)
            check("%s -> --check SAI o cot kieu %s" % (tag, [x[:160] for x in e][:4]),
                  any(want_type in x and "kieu" in x for x in e))
            check("%s -> kg_edge hong VAN bi bat (tinh lai doc lap) %s" % (tag, [x[:160] for x in e if "kg_edge" in x][:2]),
                  any("kg_edge" in x and "tinh lai doc lap" in x for x in e))
            check("%s -> khong vang loi psql" % tag, not any(x.startswith("VANG LOI") for x in e))
            return e
        e8 = bad("P8a fact_stock_move.partner_id -> text",
                 "ALTER TABLE mes_core.fact_stock_move ALTER COLUMN partner_id TYPE text",
                 "ALTER TABLE mes_core.fact_stock_move ALTER COLUMN partner_id TYPE bigint USING partner_id::bigint",
                 "ncc_giao_vat_tu", "fact_stock_move.partner_id")
        # B40h(1): bo cong nguoc la SAI (truoc la WARNING), ghi ro rel + cot
        check("P8a SAI bo cong nguoc ghi ro rel + cot %s" % [x[:160] for x in e8 if "bo cong nguoc" in x],
              any("rel ncc_giao_vat_tu bo cong nguoc ve fact_stock_move: cot lech kieu fact_stock_move.partner_id" in x
                  for x in e8))
        e8 = bad("P8b fact_stock_move.line_id -> text (cot KHONG dung trong canh NCC)",
                 "ALTER TABLE mes_core.fact_stock_move ALTER COLUMN line_id TYPE text",
                 "ALTER TABLE mes_core.fact_stock_move ALTER COLUMN line_id TYPE bigint USING line_id::bigint",
                 "ncc_giao_vat_tu", "fact_stock_move.line_id")
        # B40h(1): cot lech kieu khong thuoc rel nay -> ncc_giao_vat_tu VAN cong nguoc (bat n_rows + 1 o phep cong),
        # chi line_nhan_vat_tu (doc line_id) bi bo
        check("P8b cot lech kieu khong thuoc rel -> ncc_giao_vat_tu van cong nguoc (bat n_rows + 1) %s"
              % [x[:160] for x in e8 if "ncc_giao_vat_tu" in x][:2],
              any("kg_edge ncc_giao_vat_tu cong nguoc sum(n_rows)" in x for x in e8)
              and not any("rel ncc_giao_vat_tu bo cong nguoc" in x for x in e8))
        check("P8b line_nhan_vat_tu (doc line_id) bo cong nguoc, SAI",
              any("rel line_nhan_vat_tu bo cong nguoc ve fact_stock_move: cot lech kieu fact_stock_move.line_id" in x
                  for x in e8))
        # B40h(3): qty text -> _check_move khong goi _move_keys_sql (truoc: CoreError giua --check)
        e8 = bad("P8f fact_stock_move.qty -> text",
                 "ALTER TABLE mes_core.fact_stock_move ALTER COLUMN qty TYPE text",
                 "ALTER TABLE mes_core.fact_stock_move ALTER COLUMN qty TYPE numeric USING qty::numeric",
                 "ncc_giao_vat_tu", "fact_stock_move.qty")
        check("P8f qty text -> SAI 'bo phep tinh lai doc lap tung dong' %s" % [x[:120] for x in e8][:4],
              any("fact_stock_move co cot lech kieu -> bo phep tinh lai doc lap tung dong" in x for x in e8))
        bad("P8c fact_inspection.date -> text",
            "ALTER TABLE mes_core.fact_inspection ALTER COLUMN date TYPE text",
            "ALTER TABLE mes_core.fact_inspection ALTER COLUMN date TYPE date USING date::date",
            "ncc_kiem_nhap", "fact_inspection.date")
        bad("P8d fact_inspection.partner_id -> numeric",
            "ALTER TABLE mes_core.fact_inspection ALTER COLUMN partner_id TYPE numeric",
            "ALTER TABLE mes_core.fact_inspection ALTER COLUMN partner_id TYPE bigint",
            "ncc_kiem_nhap", "fact_inspection.partner_id")
        # P8e: cot KHONG trong EXPECTED_TYPES (qc_result) doi kieu -> khong duoc im lang, khong vang loi
        q("ALTER TABLE mes_core.fact_inspection ALTER COLUMN qc_result TYPE character varying(20)")
        try:
            e, _st, _wn = grab_check(DB, "FAC01")
        finally:
            q("ALTER TABLE mes_core.fact_inspection ALTER COLUMN qc_result TYPE text")
        check("P8e qc_result -> varchar(20): --check khong vang loi %s" % [x[:160] for x in e][:3],
              not any(x.startswith("VANG LOI") for x in e))
        e = bc.check_db(DB, "FAC01")
        check("tra lai sau P8 -> sach %s" % [x[:160] for x in e][:3], e == [])
        # P11 B40h(2): lech ngay kiem (cot date) cua lan kiem theo nhan -> phep tinh lai doc lap fact_inspection bat
        P11 = "UPDATE mes_core.fact_inspection SET date = date + %d WHERE src_id = 7030 AND date IS NOT NULL"
        n11 = q("SELECT count(*) FROM mes_core.fact_inspection WHERE src_id = 7030 AND date IS NOT NULL")
        q(P11 % 1)
        try:
            e, _st, _wn = grab_check(DB, "FAC01")
        finally:
            q(P11 % -1)
        check("P11 lan kiem nhan lech ngay 1 ngay -> SAI tinh lai doc lap (co cot date) (%s dong src_id 7030) %s"
              % (n11, [x[:200] for x in e if "fact_inspection" in x][:1]),
              n11 != ["0"] and any("fact_inspection lech phep tinh lai doc lap" in x and ":first_ng:date)" in x
                                   for x in e))
        e = bc.check_db(DB, "FAC01")
        check("tra lai sau P11 -> sach %s" % [x[:160] for x in e][:3], e == [])
        # P10 (vong 2): core_60 quay lai ngay UTC (bo +7 gio) trong khi FACT_DATE giu +7 -> --check phai SAI
        # (canh ncc_kiem_nhap tinh lai tu raw theo ngay VN lech canh dung tu fact)
        sd = tempfile.mkdtemp(prefix="sun_test_b40b_pha_sql_")
        try:
            sub = os.path.join(sd, "sql")
            shutil.copytree(bc.SQL_DIR, sub)
            p = os.path.join(sub, "core_60_inspection.sql")
            with open(p, encoding="utf-8") as f:
                s = f.read()
            old = "(i.inspection_time + interval '7 hours')::date AS date"
            check("P10 tim thay bieu thuc ngay VN o core_60", s.count(old) == 1)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(old, "i.inspection_time::date AS date"))
            try:
                bc.build_db(DB, "FAC01", sql_dir=sub)
                e = bc.check_db(DB, "FAC01")
            except bc.CoreError as ex:
                e = ["loi dung: %s" % str(ex)[-200:]]
            check("P10 core_60 bo +7 gio -> --check SAI %s" % [x[:160] for x in e][:3], bool(e))
        finally:
            shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("P10 dung lai sach %s" % [x[:160] for x in e][:3], e == [])
        # P3 (cuoi cung, lam ban raw)
        seed_p3(T)
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        gv, kn = edges(q, "ncc_giao_vat_tu"), edges(q, "ncc_kiem_nhap")
        pid = q("SELECT coalesce(partner_id::text, '-') || ':' || coalesce(partner_code, '-') FROM mes_core.fact_stock_move "
                "WHERE kind = 'GR' AND src_id = 9020")
        print("     P3 fact_stock_move 9020 partner:", pid, "giao:", gv, "kiem:", kn)
        wrong = [x for x in gv + kn if x.startswith("70|72|")]
        check("P3 NCC (70, DJVN1) trong raw TMS: canh 70->72 %s -> --check phai SAI (nut partner 70 hai nghia) %s"
              % (wrong, [x[:160] for x in e][:3]), not wrong or any("kg_node" in x or "partner" in x for x in e))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
