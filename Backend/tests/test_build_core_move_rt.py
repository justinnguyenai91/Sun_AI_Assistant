# -*- coding: utf-8 -*-
"""fact_stock_move kind 'RT' (B04k): nhap kho SX RETURN tu t_stock_movement_adjustment_history — ngoai le duy nhat cua
luat khong nap *_history (chu SP duyet 29/09). Phieu RETURN (gr_type D020004) khong co dong t_good_receipt_result.

Ca: (r1) RETURN + CANCEL RETURN ra so nhap rong, giu dau, ngay VN = process_time + 7 gio, so nhan tu t_label, move_type
theo bang con cua phieu; bo DELETED, bo thieu phieu, bo ma thao tac khac; dong y het giu; --check dem (khong SAI).
B04n: RETURN am truoc 2024-09-01 dem rieng la du lieu dau trien khai, sau moc dem rieng; CANCEL am khong dem; ca hai giu.
(r2) sua tay qty / ngay RT trong core -> --check SAI; dot bien SQL bo dau CANCEL / bo +7 gio -> SAI.
(r3) raw cu thieu bang -> dung va --check bao loi ro ten bang. (r4) DJVN: RT truoc go-live bi cat theo ngay VN.

Chay:  python tests/test_build_core_move_rt.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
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

import _move_base as mb  # noqa: E402
from _fact_base import ENV_KEYS, FIXTURE, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402
from _move_base import DJ, ids, move_errs, seed_plans  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0

RETURN, CANCEL = "D026012", "D026013"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rt(db, fac, hid, **kw):
    base = dict(stock_mov_adj_his_id=hid, i_gr_plan_id=3, label_id=800, bin_id=1, operation_type=RETURN,
                stock_qty_change=10, process_time="2026-08-10 18:00", i_dte_log_i="2026-08-10 18:00",
                i_state="RUNNING")
    base.update(kw)
    insert(db, "t_stock_movement_adjustment_history", fac, **base)


def seed_rt_plan(db, fac):
    """Phieu 3 = nhap SX RETURN (D020004, bang con production), vat tu M1; nhan 800 co so nhan trong t_label."""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_good_receipt_plan", i_gr_plan_id=3, gr_no="GR3RT", plan_date="2026-08-01", plan_qty=10,
        gr_type="D020004", material_id=40, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=3, line_id=1, prod_order_id=500)
    ins("t_label", label_id=800, label_no="TL800", i_state="RUNNING")


def sql_dir(tmp, name, pairs):
    return mb.sql_dir(tmp, name, pairs, check)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcrt_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q = E.q
        E.seed_base()
        seed_plans(db, "FAC01")
        seed_rt_plan(db, "FAC01")
        r = lambda hid, **kw: rt(db, "FAC01", hid, **kw)  # noqa: E731
        # ------------------------------------------------------------------ (r1)
        r(1)                                                                  # RETURN 10, 18:00 UTC -> 11/08 VN
        r(2, operation_type=CANCEL, stock_qty_change=-4, process_time="2026-08-12 01:00")
        r(3, i_state="DELETED", stock_qty_change=99)                          # DELETED -> bo
        r(4, i_gr_plan_id=None, stock_qty_change=7)                           # thieu phieu -> bo, dem
        r(5, operation_type="D026006", stock_qty_change=50)                   # ADJUST -> khong phai nhap
        r(6, i_gr_plan_id=1, stock_qty_change=2, label_id=None)               # RETURN tren phieu mua D020001 -> giu, dem
        r(7, i_dte_log_i="2026-08-10 18:00:00.5")                             # y het dong 1 -> giu, dem
        r(8, i_state="HIDDEN", stock_qty_change=1, process_time="2026-08-20 03:00")  # HIDDEN la dong song
        # B04n: RETURN am tren phieu mua — truoc moc 2024-09-01 la du lieu dau trien khai, sau moc dem rieng; ca hai giu
        r(9, i_gr_plan_id=1, stock_qty_change=-3, label_id=None, process_time="2024-03-05 03:00")
        r(10, i_gr_plan_id=1, stock_qty_change=-5, label_id=None, process_time="2026-08-15 03:00")
        # CANCEL am nam 2024 la binh thuong -> khong dem vao dau trien khai
        r(11, i_gr_plan_id=1, operation_type=CANCEL, stock_qty_change=-2, label_id=None, process_time="2024-04-01 03:00")
        rc = E.run()
        st = {}
        e = move_errs(db, "FAC01", st)
        check("(r1) dung 0, --check sach %s rc=%s" % (e, rc), rc == 0 and e == [])
        check("(r1) giu RT1,2,6,7,8,9,10,11: %s" % ids(db, "kind = 'RT'"),
              ids(db, "kind = 'RT'") == "RT1,RT2,RT6,RT7,RT8,RT9,RT10,RT11")
        q9 = q("SELECT src_id || '|' || qty || '|' || date FROM mes_core.fact_stock_move WHERE kind = 'RT' "
               "AND src_id IN (9, 10) ORDER BY src_id")
        check("(r1) RETURN am giu nguyen so MES trong core %s" % q9, q9 == ["9|-3|2024-03-05", "10|-5|2026-08-15"])
        row = q("SELECT move_type || '|' || object_type || '|' || date || '|' || qty || '|' || qty_source || '|' "
                "|| label_no || '|' || plan_no || '|' || material_code || '|' || bin_code || '|' || coalesce(line_code, '') "
                "FROM mes_core.fact_stock_move WHERE kind = 'RT' AND src_id = 1")
        check("(r1) RT1 production/D020004/ngay VN 11/08/qty 10/adj_history/TL800/GR3RT/M1/B1/L01 %s" % row,
              row == ["production|D020004|2026-08-11|10|adj_history|TL800|GR3RT|M1|B1|L01"])
        s = q("SELECT sum(qty)::text FROM mes_core.fact_stock_move WHERE kind = 'RT' AND move_type = 'production' "
              "AND plan_no = 'GR3RT'")
        check("(r1) RETURN + CANCEL ra rong 10 - 4 + 10 + 1 = 17 %s" % s, s == ["17"])
        c = q("SELECT qty::text || '|' || date FROM mes_core.fact_stock_move WHERE kind = 'RT' AND src_id = 2")
        check("(r1) CANCEL giu dau am %s" % c, c == ["-4|2026-08-12"])
        m6 = q("SELECT move_type || '|' || object_type || '|' || coalesce(label_no, '<NULL>') || '|' || partner_code "
               "FROM mes_core.fact_stock_move WHERE kind = 'RT' AND src_id = 6")
        check("(r1) RETURN tren phieu mua -> purchase, nhan NULL %s" % m6, m6 == ["purchase|D020001|<NULL>|PT60"])
        check("(r1) dem RT %s" % (st.get("move_rt"),),
              st.get("move_rt") == {"no_plan": 1, "not_return_type": 4, "cancel": 2, "dup": 1,
                                    "dau_trien_khai": (1, -3), "am_sau_moc": (1, -5),
                                    "khong_ngay": (0, 0.0)})
        check("(r1) move_by_kind RT 8 %s" % (st.get("move_by_kind"),), (st.get("move_by_kind") or {}).get("RT") == 8)
        check("(r1) nguon so luong RT %s" % (st.get("move_qty_source"),),
              (st.get("move_qty_source") or {}).get("RT") == {"adj_history": 8})
        # dot bien moc: doi thanh 2024-01-01 thi dong 2024-03 khong con la dau trien khai
        real_moc = bc.MOVE_RT_DAU_TRIEN_KHAI
        bc.MOVE_RT_DAU_TRIEN_KHAI = "2024-01-01"
        try:
            st2 = {}
            move_errs(db, "FAC01", st2)
        finally:
            bc.MOVE_RT_DAU_TRIEN_KHAI = real_moc
        dt = (st2.get("move_rt") or {}).get("dau_trien_khai")
        check("(r1) dot bien moc 2024-01-01 -> dau trien khai 0 dong %s" % (dt,), dt is not None and dt[0] == 0)
        # facts_daily_move cong RT rieng (kind la cot khoa)
        fd = q("SELECT rows || '|' || qty FROM mes_core.facts_daily_move WHERE kind = 'RT' AND plan_no = 'GR3RT' "
               "AND date = '2026-08-11'")
        check("(r1) facts_daily_move RT 11/08: 2 dong 20 %s" % fd, fd == ["2|20"])

        # ------------------------------------------------------------------ (r2) sua tay / dot bien
        q("UPDATE mes_core.fact_stock_move SET qty = qty + 1 WHERE kind = 'RT' AND src_id = 1")
        e = move_errs(db, "FAC01")
        check("(r2) sua tay qty RT -> SAI doc lap %s" % e, any("doc lap" in x for x in e))
        E.run()
        q("UPDATE mes_core.fact_stock_move SET date = date - 1 WHERE kind = 'RT' AND src_id = 2")
        e = move_errs(db, "FAC01")
        check("(r2) sua tay ngay RT -> SAI doc lap %s" % e, any("doc lap" in x for x in e))
        E.run()
        q("DELETE FROM mes_core.fact_stock_move WHERE kind = 'RT' AND src_id = 7")
        e = move_errs(db, "FAC01")
        check("(r2) xoa dong RT y het -> SAI (dem thang + doc lap) %s" % e,
              any("RT 2026-08 core 5 != raw 6" in x for x in e) and any("doc lap" in x for x in e))
        d = sql_dir(tmp, "abs", [("h.stock_qty_change::numeric,", "abs(h.stock_qty_change)::numeric,")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(r2) dot bien bo dau CANCEL -> SAI %s" % e, any("doc lap" in x for x in e))
        d = sql_dir(tmp, "utc", [("(h.process_time + interval '7 hours')::date,", "h.process_time::date,")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(r2) dot bien bo +7 gio -> SAI %s" % e, any("doc lap" in x for x in e))
        d = sql_dir(tmp, "ops", [("WHERE :rt_filter;", "WHERE h.i_state <> 'DELETED' AND h.i_gr_plan_id IS NOT NULL;")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = move_errs(db, "FAC01")
        check("(r2) dot bien bo loc ma thao tac -> SAI %s" % e, any("RT 2026-08 core 7 != raw 6" in x for x in e))
        # bo ma thao tac o CA build lan dem (move_filter) -> chi phep doc lap (ma viet tay) con bat
        real_ops = bc.MOVE_RT_OPS
        bc.MOVE_RT_OPS = (RETURN,)
        try:
            bc.build_db(db, "FAC01")
            e = move_errs(db, "FAC01")
        finally:
            bc.MOVE_RT_OPS = real_ops
        check("(r2) bo CANCEL o ca build lan dem -> doc lap bat %s" % e,
              not [x for x in e if "!=" in x] and any("doc lap" in x for x in e))
        E.run()
        check("(r2) dung lai sach", move_errs(db, "FAC01") == [])

        # ------------------------------------------------------------------ (r3) raw cu thieu bang
        q("ALTER TABLE public.t_stock_movement_adjustment_history RENAME TO t_smah_tam")
        try:
            try:
                bc.build_db(db, "FAC01")
                msg = ""
            except bc.CoreError as x:
                msg = str(x)
            check("(r3) dung tren raw thieu bang -> CoreError neu ten bang %r" % msg[-300:],
                  "raw thieu bang t_stock_movement_adjustment_history" in msg)
            check("(r3) mes_core cu giu nguyen", ids(db, "kind = 'RT'") == "RT1,RT2,RT6,RT7,RT8,RT9,RT10,RT11")
            e = move_errs(db, "FAC01")
            check("(r3) --check tren raw thieu bang -> SAI ro ten %s" % e,
                  any("thieu bang t_stock_movement_adjustment_history" in x and "load_raw" in x for x in e))
        finally:
            q("ALTER TABLE public.t_smah_tam RENAME TO t_stock_movement_adjustment_history")

        # ------------------------------------------------------------------ (r4) DJVN moc go-live
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        res = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                  "-f", "-"], input=schema, stdin=None)
        check("nap fixture DJVN: %s" % res.stderr.strip()[-300:], res.returncode == 0)
        dins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        dins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        dins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        dins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
             i_plan_date="2026-06-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_state="RUNNING")
        seed_plans(DJ, "DJVN1")
        seed_rt_plan(DJ, "DJVN1")
        dr = lambda hid, **kw: rt(DJ, "DJVN1", hid, **kw)  # noqa: E731
        dr(20, process_time="2026-05-31 16:59")    # 23:59 VN 31/05 -> cat
        dr(21, process_time="2026-05-31 17:00")    # 00:00 VN 01/06 -> giu
        dr(22, process_time=None)                  # ngay NULL di qua moc
        dr(23, operation_type="D026006", process_time="2026-05-01 00:00")  # ADJUST truoc moc: khong dem la bi cat
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        check("(r4) DJVN --check sach %s" % e, e == [])
        check("(r4) cat RT20, giu RT21 + RT22: %s" % ids(DJ, "kind = 'RT'"), ids(DJ, "kind = 'RT'") == "RT21,RT22")
        bg = (st.get("fact_before_go_live") or {}).get("fact_stock_move/t_stock_movement_adjustment_history")
        check("(r4) dem dong RT bi moc cat 2026-05: 1 (khong tinh ADJUST) %s" % bg, bg == {"2026-05": 1})
        d = sql_dir(tmp, "moc", [("WHERE :rt_filter;", "WHERE h.i_state <> 'DELETED' AND h.operation_type IN "
                                  "('D026012', 'D026013') AND h.i_gr_plan_id IS NOT NULL;")])
        bc.build_db(DJ, "DJVN1", sql_dir=d)
        e = move_errs(DJ, "DJVN1")
        check("(r4) bo moc RT trong SQL -> SAI %s" % e, any("RT 2026-05 core 1 != raw 0" in x for x in e))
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
