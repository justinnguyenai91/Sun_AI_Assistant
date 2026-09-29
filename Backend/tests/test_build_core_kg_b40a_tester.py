# -*- coding: utf-8 -*-
"""B40a — sun-tester (doc lap): co tinh lam hong canh xuat kho po_nhan_vat_tu / line_nhan_vat_tu va 3 cot moi
fact_stock_move (line_id, po_id, po_factory_code).

Container tam sun_test_<ngau nhien> (qua _sun_core_base.start), thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw.
Nen: line 1 / vat tu 40 / PO 500 o ca hai nha may. Them (TMS):
  vat tu 41, 42; PO 510 RUNNING, PO 511 DELETED, PO 520 chi co ban nha may DJVN1 (trong raw TMS)
  GI ke hoach 2000 (41, line 1, PO 500): 9000 30/09; 9001 01/10; 9002 ngay NULL log 30/09 17:30 UTC (= 01/10 VN);
     9003 ngay NULL log 31/12 16:59 UTC (= 31/12 VN); 9004 ngay NULL log 31/12 17:00 UTC (= 01/01 VN); 9020 DELETED
  2001 (41, line 1, PO 520 nha may DJVN1): 9010 30/09 -> chi line
  2002 (42, line 1, PO 511 DELETED): 9011 30/09 -> chi line
  2003 xuat ban (41): 9030; 2004 o CA HAI bang con (ban + SX): 9040 -> khong canh (ban xet truoc)
  2005 (42, line 99 mo coi, PO 510): 9050 30/09 -> chi po
  GR SX 3000 (41, line 1, prod_order_id 510): 9100; RT RETURN tren 3000: 9200 -> po_id 510 / line_id 1, khong canh
DJVN: ke hoach 2000 (40, line 1, PO 500): 9000 31/05 (truoc moc, cat); 9001 NULL log 31/05 17:00 UTC (= 01/06 VN, giu);
  9002 NULL log 31/05 16:59 UTC (= 31/05 VN, cat).
Dot bien (sql_dir tam, chep tu app/dw/sql): MA GI line_id lay nham i_prod_order_id; MB n4 bo dieu kien nha may PO;
MC GI ngay du phong khong +7 gio (core_80 lech MOVE_SOURCE); MD n4 bo dieu kien chuyen noi duoc -> --check phai SAI.
(Vat tu mo coi khong seed: core_80 da bao material_code NULL la SAI tu truoc B40a.)
B40e: tinh lai xuat kho khong doc fact_production_order cua core — sua tay bang do (doi po_id 500, 510) thi tap canh
tinh lai khong doi.
Chay: python tests/test_build_core_kg_b40a_tester.py (tu Backend). Khong goi Groq / MES.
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


def gi_plan(ins, pid, mat, line=None, po=None, po_fac=None, ship=False, prod=True):
    ins("t_md_good_issue_plan", i_gi_plan_id=pid, gi_no="GI%d" % pid, plan_date="2026-09-01", plan_qty=10,
        gi_type="D020005", material_id=mat, i_state="RUNNING")
    if ship:
        ins("t_md_shipping_gi_plan", i_gi_plan_id=pid, so_no="SO%d" % pid)
    if prod:
        kw = dict(i_gi_plan_id=pid, line_id=line, i_prod_order_id=po)
        if po_fac:
            kw["prod_order_factory_code"] = po_fac
        ins("t_md_production_gi_plan", **kw)


def gi_res(ins, rid, pid, d, log="2026-09-30 01:00", **kw):
    ins("t_good_issue_result", **dict(dict(gi_result_id=rid, i_gi_plan_id=pid, label_id=rid, label_no="LB%d" % rid,
                                          bin_id=1, gi_qty=2.5, i_good_issue_date=d, i_dte_log_i=log,
                                          i_state="RUNNING"), **kw))


def seed(T, D):
    ins = T.ins
    ins("t_md_material_master", i_material_master_id=41, i_code="M41", i_name="m41", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=42, i_code="M42", i_name="m42", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    for pid, st, fac in ((510, "RUNNING", "FAC01"), (511, "DELETED", "FAC01"), (520, "RUNNING", "DJVN1")):
        ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state=st,
            i_factory_code=fac)
    gi_plan(ins, 2000, 41, line=1, po=500)
    gi_plan(ins, 2001, 41, line=1, po=520, po_fac="DJVN1")
    gi_plan(ins, 2002, 42, line=1, po=511)
    gi_plan(ins, 2003, 41, ship=True, prod=False)
    gi_plan(ins, 2004, 41, line=1, po=500, ship=True)
    gi_plan(ins, 2005, 42, line=99, po=510)
    gi_res(ins, 9000, 2000, "2026-09-30")
    gi_res(ins, 9001, 2000, "2026-10-01")
    gi_res(ins, 9002, 2000, None, log="2026-09-30 17:30")
    gi_res(ins, 9003, 2000, None, log="2026-12-31 16:59")
    gi_res(ins, 9004, 2000, None, log="2026-12-31 17:00")
    gi_res(ins, 9020, 2000, "2026-09-30", i_state="DELETED")
    gi_res(ins, 9010, 2001, "2026-09-30")
    gi_res(ins, 9011, 2002, "2026-09-30")
    gi_res(ins, 9030, 2003, "2026-09-30")
    gi_res(ins, 9040, 2004, "2026-09-30")
    gi_res(ins, 9050, 2005, "2026-09-30")
    # GR / RT SX: PO o cot prod_order_id (GI la i_prod_order_id)
    ins("t_md_good_receipt_plan", i_gr_plan_id=3000, gr_no="GR3000", plan_date="2026-09-01", plan_qty=10,
        gr_type="D020004", material_id=41, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=3000, line_id=1, prod_order_id=510)
    ins("t_good_receipt_result", gr_result_id=9100, i_gr_plan_id=3000, label_id=9100, label_no="LB9100", bin_id=1,
        i_good_receipt_qty=5, i_good_receipt_date="2026-09-30", i_state="RUNNING")
    ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=9200, i_gr_plan_id=3000,
        operation_type=bc.MOVE_RT_RETURN, stock_qty_change=3, process_time="2026-09-30 03:00", bin_id=1,
        i_state="RUNNING")
    # DJVN: moc go-live 01/06 theo ngay VN
    gi_plan(D.ins, 2000, 40, line=1, po=500)
    gi_res(D.ins, 9000, 2000, "2026-05-31")
    gi_res(D.ins, 9001, 2000, None, log="2026-05-31 17:00")
    gi_res(D.ins, 9002, 2000, None, log="2026-05-31 16:59")


def edges(q, rel):
    return sorted(q("SELECT concat_ws('|', src_id, dst_id, first_date, last_date, n_rows, coalesce(shift, '-'), "
                    "shift_defaulted) FROM mes_core.kg_edge WHERE rel = '%s'" % rel))


def moves(q, where):
    return sorted(q("SELECT concat_ws('|', kind, src_id, coalesce(move_type, '-'), coalesce(date::text, '-'), "
                    "coalesce(line_id::text, '-'), coalesce(po_id::text, '-'), coalesce(po_factory_code, '-')) "
                    "FROM mes_core.fact_stock_move WHERE %s" % where))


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
    tmp = tempfile.mkdtemp(prefix="sun_test_b40a_")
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
        e = bc.check_db(DB, "FAC01", st)
        check("TMS --check sach %s" % e, e == [])
        po = edges(q, "po_nhan_vat_tu")
        check("TMS po_nhan_vat_tu: 30/09, 01/10 (n2, co dong ngay NULL 17:30 UTC), 31/12 16:59, 01/01/2027 17:00; PO 510 "
              "line mo coi van co; PO 520 DJVN1 / 511 DELETED / ban khong %s" % po,
              po == sorted(["500|41|2026-09-30|2026-09-30|1|-|f", "500|41|2026-10-01|2026-10-01|2|-|f",
                            "500|41|2026-12-31|2026-12-31|1|-|f", "500|41|2027-01-01|2027-01-01|1|-|f",
                            "510|42|2026-09-30|2026-09-30|1|-|f"]))
        ln = edges(q, "line_nhan_vat_tu")
        check("TMS line_nhan_vat_tu: line 1 gom ca PO 520 (khac nha may) va PO 511 DELETED; line 99 khong %s" % ln,
              ln == sorted(["1|41|2026-09-30|2026-09-30|2|-|f", "1|41|2026-10-01|2026-10-01|2|-|f",
                            "1|41|2026-12-31|2026-12-31|1|-|f", "1|41|2027-01-01|2027-01-01|1|-|f",
                            "1|42|2026-09-30|2026-09-30|1|-|f"]))
        check("TMS cong nguoc + tinh lai doc lap khop %s / %s" % ((st.get("kg_sum") or {}).get("po_nhan_vat_tu"),
                                                                   (st.get("kg_edges_src") or {}).get(
                                                                       "po|po_nhan_vat_tu|material")),
              (st.get("kg_sum") or {}).get("po_nhan_vat_tu", (1,))[:2] == (0, 0)
              and (st.get("kg_sum") or {}).get("line_nhan_vat_tu", (1,))[:2] == (0, 0)
              and st.get("kg_edges", {}).get("po|po_nhan_vat_tu|material") == 5
              and st.get("kg_edges_src", {}).get("po|po_nhan_vat_tu|material") == 5
              and st.get("kg_edges_src", {}).get("line|line_nhan_vat_tu|material") == 5)
        # B40e: tinh lai xuat kho lay tap PO tu raw (fact_filter cua PO), khong doc fact_production_order cua core ->
        # sua tay bang PO cua core khong doi tap tinh lai (truoc B40e: doi po_id 500 thi canh PO 500 mat khoi tinh lai)
        for fac in ("FAC01", "DJVN1"):
            check("B40e %s _kg_move_src_sql khong nhac fact_production_order" % fac,
                  "fact_production_order" not in bc._kg_move_src_sql(fac)
                  and "public.t_md_production_order o WHERE " + bc.fact_filter("fact_production_order", fac)
                  in bc._kg_move_src_sql(fac))
        # chon rels thi nhanh dau khong dat ten cot (st, si...) -> doc ca dong dang text
        src = "SELECT x::text FROM (%s) x" % bc._kg_edge_src_sql("FAC01", bc.KG_REL_MOVE)
        before = sorted(q(src))
        q("UPDATE mes_core.fact_production_order SET po_id = po_id + 100000 WHERE po_id IN (500, 510)")
        after = sorted(q(src))
        q("UPDATE mes_core.fact_production_order SET po_id = po_id - 100000 WHERE po_id IN (100500, 100510)")
        check("B40e sua tay mes_core.fact_production_order (PO 500, 510) -> tap tinh lai xuat kho khong doi (%d canh, "
              "co PO 500 + 510)" % len(before),
              before == after and len(before) == 10 and any(x.startswith("(po,500,") for x in before)
              and any(x.startswith("(po,510,") for x in before))
        km = st.get("kg_move") or {}
        check("TMS kg_move: xuat ban 2 (9030, 9040 o ca hai bang), PO khac nha may 1, PO DELETED 1, "
              "chuyen mo coi 1 %s" % km,
              km.get("gi_ship") == 2 and km.get("po_other_factory") == 1 and km.get("po_not_live") == 1
              and km.get("no_material") == 0 and km.get("no_line") == 1 and km.get("gi_prod") == 8
              and km.get("cover") == {"po_nhan_vat_tu": (6, 8), "line_nhan_vat_tu": (7, 8)})
        mv = moves(q, "src_id IN (9040, 9030, 9100, 9200, 9010, 9002, 9020)")
        check("fact_stock_move: GR/RT SX po_id tu prod_order_id (510), GI tu i_prod_order_id; ban khong co cot moi; "
              "9002 ngay 01/10; 9020 DELETED vang %s" % mv,
              mv == sorted(["GI|9030|shipping|2026-09-30|-|-|-", "GI|9040|shipping|2026-09-30|1|500|FAC01",
                            "GR|9100|production|2026-09-30|1|510|FAC01", "RT|9200|production|2026-09-30|1|510|FAC01",
                            "GI|9010|production|2026-09-30|1|520|DJVN1", "GI|9002|production|2026-10-01|1|500|FAC01"]))
        dm = q("SELECT coalesce(sum(rows), 0) || '|' || (SELECT count(*) FROM mes_core.fact_stock_move) "
               "FROM mes_core.facts_daily_move")
        check("facts_daily_move sum(rows) = so dong fact_stock_move (cot moi khong nhan dong) %s" % dm,
              len(dm) == 1 and dm[0].split("|")[0] == dm[0].split("|")[1])
        std = {}
        e = bc.check_db(DJVN, "DJVN1", std)
        check("DJVN --check sach %s" % e, e == [])
        dp = edges(qd, "po_nhan_vat_tu")
        check("DJVN moc go-live theo ngay VN: chi 9001 (31/05 17:00 UTC = 01/06) %s" % dp,
              dp == ["500|40|2026-06-01|2026-06-01|1|-|f"] and edges(qd, "line_nhan_vat_tu") == [
                  "1|40|2026-06-01|2026-06-01|1|-|f"])

        # ---- dot bien SQL (thu muc tam, chep tu app/dw/sql)
        for tag, fname, old, new in (
                ("MA GI line_id lay nham i_prod_order_id", "core_80_move.sql",
                 "       -- ke hoach xuat cho SX ghi PO o cot i_prod_order_id (ke hoach nhap: prod_order_id)\n"
                 "       pg.line_id::bigint,",
                 "       pg.i_prod_order_id::bigint,"),
                ("MB n4 bo dieu kien nha may PO", "core_98_kg_n4.sql", " AND m.po_factory_code = m.factory", ""),
                ("MC GI ngay du phong khong +7 gio", "core_80_move.sql",
                 "coalesce(g.i_good_issue_date::date, (g.i_dte_log_i + interval '7 hours')::date),",
                 "coalesce(g.i_good_issue_date::date, g.i_dte_log_i::date),"),
                ("MD n4 bo dieu kien chuyen noi duoc", "core_98_kg_n4.sql", " AND m.line_code IS NOT NULL", "")):
            sd = tempfile.mkdtemp(prefix="sun_test_b40a_sql_")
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
                check("%s -> --check SAI %s" % (tag, [x[:160] for x in e][:3]), bool(e))
            finally:
                shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("dung lai sach sau dot bien %s" % e, e == [])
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
