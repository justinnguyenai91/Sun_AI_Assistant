# -*- coding: utf-8 -*-
"""B40b — sun-tester (doc lap): canh NCC -> vat tu theo ngay ncc_giao_vat_tu (nhap mua) / ncc_kiem_nhap (kiem nhap,
level = ma qc_result) va cot moi fact_inspection.partner_id.

Container tam sun_test_<ngau nhien> (qua _sun_core_base.start), thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw.
Nen: vat tu 40 o ca hai nha may. Them (TMS):
  doi tac 60 (PT60), 61 (TRUNG ma PT60), 62 chi co ban FAC01 (ke hoach tro ban FAC02); vat tu 41, 42
  ke hoach nhap 800 (41, mua NCC 60): GR 8000 + 8001 17/09 (MOT canh n_rows 2), 8002 18/09, 8003 DELETED, 8004 CUNG nhan
     8000 (id lon hon, 19/09 -> khu, khong canh), 8005 khong ngay khong so luong (khong canh, dem); RT RETURN 9200 +
     CANCEL RETURN 9201 (20/09 VN) tren 800 -> dong RT mua co NCC 60 trong fact nhung KHONG canh
  801 (42, mua NCC 61): GR 8010 17/09 -> canh rieng NCC 61 (khong gop voi 60 du trung ma)
  802 (41, mua NCC 62 nha may FAC02): GR 8020 -> NCC khong noi duoc, khong canh
  804 (41, nhap SX): GR 8030 -> khong canh
  kiem: 6000 + 6001 (800, 17/09, D024001) -> MOT canh n_rows 2; 6002 (800, 17/09, D024003) -> canh rieng level
     D024003; 6003 (801, 18/09, D024002); 6004 ma la D024009, 6005 qc_result NULL -> khong canh, chi log; 6006 (802,
     NCC FAC02); 6007 (804, SX); 6008 DELETED; 6009 khong moc kiem -> khong canh
DJVN (moc go-live 01/06): cung id 800 / 8000 / 6000 / 6001 nhung vat tu 40; 6000 kiem 31/05 16:00 UTC (23:00 VN) -> cat; 6001 17/09 D024002.
Dot bien du lieu (sua tay mes_core, roi tra lai): kg_edge n_rows + 1, doi level, level 'product', mang ca, xoa canh;
fact_stock_move doi NCC / doi kind GR -> RT; fact_inspection doi qc_result / partner_id NULL -> --check SAI.
Dot bien SQL (sql_dir tam): n5 bo dieu kien kind = 'GR' (RT thanh canh), bo dieu kien qc_result IN (ma la / NULL
thanh canh), core_60 lay partner_id nham cot -> --check SAI.
Chay: python tests/test_build_core_kg_b40b_tester.py (tu Backend). Khong goi Groq / MES.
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
    ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=pid)


def seed(T, D):
    ins = T.ins
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=61, i_code="PT60", i_national_name="Cong ty A trung ma", i_state="RUNNING")
    # 62 chi co ban FAC01; ke hoach 802 tro (62, FAC02) -> khong noi duoc (id tran co, nha may khac)
    ins("t_partner_code", i_partner_code_id=62, i_code="PT62", i_national_name="NCC 62", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=41, i_code="M41", i_name="m41", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=42, i_code="M42", i_name="m42", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    gr_plan(ins, 800, 41, supplier=60)
    gr_plan(ins, 801, 42, supplier=61)
    gr_plan(ins, 802, 41, supplier=62, sup_fac="FAC02")
    gr_plan(ins, 804, 41, prod=True)
    gr_res(ins, 8000, 800, "2026-09-17")
    gr_res(ins, 8001, 800, "2026-09-17", i_good_receipt_qty=100)
    gr_res(ins, 8002, 800, "2026-09-18")
    gr_res(ins, 8003, 800, "2026-09-17", i_state="DELETED")
    gr_res(ins, 8004, 800, "2026-09-19", label_id=8000)
    gr_res(ins, 8005, 800, None, i_good_receipt_qty=None)
    gr_res(ins, 8010, 801, "2026-09-17")
    gr_res(ins, 8020, 802, "2026-09-17")
    gr_res(ins, 8030, 804, "2026-09-17")
    for hid, op, q in ((9200, bc.MOVE_RT_RETURN, 3), (9201, bc.MOVE_RT_CANCEL, -3)):
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, i_gr_plan_id=800, operation_type=op,
            stock_qty_change=q, process_time="2026-09-20 03:00", bin_id=1, i_state="RUNNING")
    insp(ins, 6000, 800, "2026-09-17 09:00", "D024001")
    insp(ins, 6001, 800, "2026-09-17 10:00", "D024001")
    insp(ins, 6002, 800, "2026-09-17 11:00", "D024003", ng_qty=4)
    insp(ins, 6003, 801, "2026-09-18 08:00", "D024002")
    insp(ins, 6004, 800, "2026-09-17 12:00", "D024009")
    insp(ins, 6005, 800, "2026-09-17 13:00", None)
    insp(ins, 6006, 802, "2026-09-17 09:00", "D024001")
    insp(ins, 6007, 804, "2026-09-17 09:00", "D024001")
    insp(ins, 6008, 800, "2026-09-17 09:00", "D024001", i_state="DELETED")
    insp(ins, 6009, 800, None, "D024001")
    # DJVN: cung id, vat tu 40; moc go-live 01/06
    D.ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="NCC DJVN", i_state="RUNNING")
    D.ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    gr_plan(D.ins, 800, 40, supplier=60)
    gr_res(D.ins, 8000, 800, "2026-09-17")
    # vong 2: inspection_time la UTC, ngay theo gio VN -> 31/05 16:00 UTC = 31/05 23:00 VN (truoc moc, cat)
    insp(D.ins, 6000, 800, "2026-05-31 16:00", "D024001")
    insp(D.ins, 6001, 800, "2026-09-17 09:00", "D024002")


def edges(q, rel):
    return sorted(q("SELECT concat_ws('|', src_type, src_id, dst_id, first_date, last_date, n_rows, "
                    "coalesce(shift, '-'), shift_defaulted, coalesce(level, '-')) FROM mes_core.kg_edge "
                    "WHERE rel = '%s'" % rel))


def mutate(sql_dir, name, old, new, count=1):
    p = os.path.join(sql_dir, name)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    ok = s.count(old) == count
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(old, new))
    return ok


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b40b_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        got = start(cname, tmp, check)
        if got is None:
            return
        T, D = got
        seed(T, D)
        bc.build_db(DB, "FAC01")
        bc.build_db(DJVN, "DJVN1")
        q, qd = T.q, D.q
        st = {}
        g = _Grab()
        lv0, pr0 = bc.log.level, bc.log.propagate
        bc.log.addHandler(g)
        bc.log.setLevel(logging.DEBUG)
        # root dat CRITICAL: tat lan truyen de ban ghi DEBUG khong in ra, chi handler nay nhan
        bc.log.propagate = False
        try:
            e = bc.check_db(DB, "FAC01", st)
        finally:
            bc.log.removeHandler(g)
            bc.log.setLevel(lv0)
            bc.log.propagate = pr0
        check("TMS --check sach (qc_result la / NULL chi log) %s" % e, e == [])
        gv = edges(q, "ncc_giao_vat_tu")
        check("TMS ncc_giao_vat_tu: 60->41 17/09 n2 + 18/09 n1, 61->42 (trung ma, rieng id); khong DELETED / nhan trung "
              "/ khong ngay / NCC FAC02 / nhap SX / RT %s" % gv,
              gv == sorted(["partner|60|41|2026-09-17|2026-09-17|2|-|f|-", "partner|60|41|2026-09-18|2026-09-18|1|-|f|-",
                            "partner|61|42|2026-09-17|2026-09-17|1|-|f|-"]))
        rt = q("SELECT string_agg(concat_ws(':', src_id, move_type, date, partner_id, qty), ',' ORDER BY src_id) "
               "FROM mes_core.fact_stock_move WHERE kind = 'RT'")
        check("RT RETURN + CANCEL RETURN nam trong fact (mua, NCC 60, 20/09) nhung KHONG thanh canh NCC %s" % rt,
              rt == ["9200:purchase:2026-09-20:60:3,9201:purchase:2026-09-20:60:-3"]
              and not any("2026-09-20" in x for x in gv))
        kn = edges(q, "ncc_kiem_nhap")
        check("TMS ncc_kiem_nhap: level = ma qc_result tho, 6000 + 6001 gop n2, D024003 canh rieng, 61->42 D024002 %s" % kn,
              kn == sorted(["partner|60|41|2026-09-17|2026-09-17|2|-|f|D024001",
                            "partner|60|41|2026-09-17|2026-09-17|1|-|f|D024003",
                            "partner|61|42|2026-09-18|2026-09-18|1|-|f|D024002"]))
        pi = q("SELECT string_agg(concat_ws(':', src_id, coalesce(partner_id::text, '-'), coalesce(partner_code, '-')), "
               "',' ORDER BY src_id) FROM mes_core.fact_inspection")
        check("fact_inspection.partner_id theo id (60 / 61 trung ma; FAC02 va SX NULL) %s" % pi,
              pi == ["6000:60:PT60,6001:60:PT60,6002:60:PT60,6003:61:PT60,6004:60:PT60,6005:60:PT60,6006:-:-,6007:-:-,"
                     "6009:60:PT60"])
        ks = st.get("kg_sum") or {}
        check("TMS cong nguoc + tinh lai doc lap 0/0 %s / %s" % ({r: ks.get(r) for r in bc.KG_REL_RECEIPT},
                                                                   st.get("kg_edge_diff")),
              ks.get("ncc_giao_vat_tu") == (0, 0, 4, 4, ks.get("ncc_giao_vat_tu", (0,) * 5)[4])
              and ks.get("ncc_kiem_nhap", (1,))[:4] == (0, 0, 4, 4) and st.get("kg_edge_diff") == (0, 0)
              and st.get("kg_edges", {}).get("partner|ncc_giao_vat_tu|material") == 3
              and st.get("kg_edges_src", {}).get("partner|ncc_giao_vat_tu|material") == 3
              and st.get("kg_edges_src", {}).get("partner|ncc_kiem_nhap|material") == 3)
        kr = st.get("kg_receipt") or {}
        check("TMS kg_receipt: GR mua 6 (RT mua 2 ngoai), khong ngay 1, NCC khong noi 1; kiem mua 8, khong ngay 1, "
              "NCC khong noi 1, qc NULL 1, qc la D024009 1; do phu 4/6, 4/8 %s" % kr,
              kr == dict(gr=6, rt=2, gr_no_date=1, gr_no_material=0, gr_no_partner=1, qc=8, qc_label=0, qc_no_date=1,
                         qc_no_material=0, qc_no_partner=1, qc_null=1, qc_odd={"D024009": 1},
                         cover={"ncc_giao_vat_tu": (4, 6), "ncc_kiem_nhap": (4, 8)}))
        wn = [r.getMessage() for r in g.recs if r.levelno == logging.WARNING]
        check("qc_result la -> WARNING co ma D024009, khong SAI; do phu 50%% khong WARNING %s"
              % [x for x in wn if "ncc_" in x],
              any("ncc_kiem_nhap" in x and "D024009" in x for x in wn)
              and not any("do phu thap" in x and "ncc_" in x for x in wn))
        check("TMS kg_level ncc_kiem_nhap theo ma %s" % {k: v for k, v in (st.get("kg_level") or {}).items()
                                                        if "ncc" in k},
              {k: v for k, v in (st.get("kg_level") or {}).items() if "ncc" in k} == {
                  "FAC01|ncc_kiem_nhap|D024001": (1, 2), "FAC01|ncc_kiem_nhap|D024002": (1, 1),
                  "FAC01|ncc_kiem_nhap|D024003": (1, 1)})
        std = {}
        e = bc.check_db(DJVN, "DJVN1", std)
        check("DJVN --check sach %s" % e, e == [])
        check("DJVN cung id khong lan: giao 60->40 17/09, kiem chi 6001 (6000 truoc moc) %s %s"
              % (edges(qd, "ncc_giao_vat_tu"), edges(qd, "ncc_kiem_nhap")),
              edges(qd, "ncc_giao_vat_tu") == ["partner|60|40|2026-09-17|2026-09-17|1|-|f|-"]
              and edges(qd, "ncc_kiem_nhap") == ["partner|60|40|2026-09-17|2026-09-17|1|-|f|D024002"])

        # ---- dot bien du lieu: sua tay roi tra lai
        def mut(tag, bad, undo, want=None):
            q(bad)
            try:
                e = bc.check_db(DB, "FAC01")
            finally:
                q(undo)
            check("%s -> --check SAI %s" % (tag, [x[:180] for x in e][:3]),
                  bool(e) and (want is None or any(want in x for x in e)))
        E, K = "UPDATE mes_core.kg_edge SET ", "UPDATE mes_core.kg_edge SET "
        mut("kg_edge ncc_giao_vat_tu n_rows + 1",
            E + "n_rows = n_rows + 1 WHERE rel = 'ncc_giao_vat_tu' AND src_id = 61",
            K + "n_rows = n_rows - 1 WHERE rel = 'ncc_giao_vat_tu' AND src_id = 61", "cong nguoc")
        mut("kg_edge ncc_kiem_nhap doi level D024002 -> D024001",
            E + "level = 'D024001' WHERE rel = 'ncc_kiem_nhap' AND level = 'D024002'",
            K + "level = 'D024002' WHERE rel = 'ncc_kiem_nhap' AND src_id = 61", "cong nguoc")
        mut("kg_edge ncc_kiem_nhap level 'product' (nghia rel loi)",
            E + "level = 'product' WHERE rel = 'ncc_kiem_nhap' AND src_id = 61",
            K + "level = 'D024002' WHERE rel = 'ncc_kiem_nhap' AND src_id = 61", "level ngoai")
        mut("kg_edge ncc_giao_vat_tu mang ca",
            E + "shift = 'D001001' WHERE rel = 'ncc_giao_vat_tu' AND src_id = 61",
            K + "shift = NULL WHERE rel = 'ncc_giao_vat_tu' AND src_id = 61", "rel NCC mang ca")
        mut("kg_edge ncc_kiem_nhap level NULL",
            E + "level = NULL WHERE rel = 'ncc_kiem_nhap' AND src_id = 61",
            K + "level = 'D024002' WHERE rel = 'ncc_kiem_nhap' AND src_id = 61", "thieu level")
        mut("xoa canh ncc_kiem_nhap 61",
            "DELETE FROM mes_core.kg_edge WHERE rel = 'ncc_kiem_nhap' AND src_id = 61",
            "INSERT INTO mes_core.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
            "last_date, time_kind, bom_level, shift, shift_defaulted, level) VALUES ('FAC01', 'danh_muc', 'partner', 61, "
            "'ncc_kiem_nhap', 'material', 42, 1, '2026-09-18', '2026-09-18', 'su_kien', NULL, NULL, false, 'D024002')")
        mut("fact_stock_move 8002 doi NCC 60 -> 61",
            "UPDATE mes_core.fact_stock_move SET partner_id = 61 WHERE kind = 'GR' AND src_id = 8002",
            "UPDATE mes_core.fact_stock_move SET partner_id = 60 WHERE kind = 'GR' AND src_id = 8002", "cong nguoc")
        mut("fact_stock_move 8010 doi kind GR -> RT (nhu RT lot vao)",
            "UPDATE mes_core.fact_stock_move SET kind = 'RT' WHERE kind = 'GR' AND src_id = 8010",
            "UPDATE mes_core.fact_stock_move SET kind = 'GR' WHERE kind = 'RT' AND src_id = 8010", "cong nguoc")
        mut("fact_inspection 6000 doi qc_result D024001 -> D024003",
            "UPDATE mes_core.fact_inspection SET qc_result = 'D024003' WHERE src_id = 6000",
            "UPDATE mes_core.fact_inspection SET qc_result = 'D024001' WHERE src_id = 6000", "cong nguoc")
        mut("fact_inspection 6003 partner_id NULL",
            "UPDATE mes_core.fact_inspection SET partner_id = NULL WHERE src_id = 6003",
            "UPDATE mes_core.fact_inspection SET partner_id = 61 WHERE src_id = 6003", "fact_inspection lech")
        e = bc.check_db(DB, "FAC01")
        check("tra lai sau dot bien du lieu -> sach %s" % e, e == [])

        # ---- dot bien SQL (thu muc tam, chep tu app/dw/sql)
        for tag, fname, old, new, want in (
                ("SA n5 bo kind = 'GR' (RT thanh canh NCC)", "core_98_kg_n5.sql", "WHERE m.kind = 'GR' AND ", "WHERE ",
                 "cong nguoc"),
                ("SB n5 bo qc_result IN (ma la / NULL thanh canh)", "core_98_kg_n5.sql",
                 " AND i.qc_result IN ('D024001', 'D024002', 'D024003')", "", "level"),
                ("SC core_60 partner_id lay nham supplier_id cua nhan", "core_60_inspection.sql",
                 "pt.i_partner_code_id::bigint    AS partner_id", "d.i_supplier_id::bigint AS partner_id",
                 "fact_inspection lech")):
            sd = tempfile.mkdtemp(prefix="sun_test_b40b_sql_")
            try:
                sub = os.path.join(sd, "sql")
                shutil.copytree(bc.SQL_DIR, sub)
                ok = mutate(sub, fname, old, new)
                check("%s: tim thay cho sua" % tag, ok)
                try:
                    bc.build_db(DB, "FAC01", sql_dir=sub)
                    e = bc.check_db(DB, "FAC01")
                except bc.CoreError as ex:
                    e = ["loi dung: %s" % str(ex)[-200:]]
                check("%s -> --check SAI %s" % (tag, [x[:180] for x in e][:3]), bool(e) and any(want in x for x in e))
            finally:
                shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("dung lai sach sau dot bien SQL %s" % e, e == [])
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
