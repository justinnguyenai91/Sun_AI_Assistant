# -*- coding: utf-8 -*-
"""Tester B08 vong 1: ca co tinh lam hong bang gop facts_daily_* (core_98) va --check (_check_facts_daily).

(t) tinh: check_api --nguon la / run() tra nguon ve core; (d) docker: ca qua dem (OEE vao ngay san xuat), line co lich
khong san luong, dung productivity N, ngay ranh gioi thang 31/08-01/09, go-live DJVN 31/05-01/06; dot bien core_98
(don ngay trong thang, bo ca, cong sai cot, loc productivity, bo MANUAL/productivity o OEE, dem sai qty_null_rows)
va sua tay bang gop -> --check phai SAI.
Vong 1 (27/09): 6 ca (m) ngay_thanh_thang / oee_quet_lech_ngay / bo_ca va (p) doi ngay / doi out_qty / doi line_code
HONG vi --check chi so tong nha may x thang; chua dang ky trong run_all.py — coder dang ky sau khi sua.

Chay:  python tests/test_tester_b08.py   (tu thu muc Backend). Khong goi Groq / MES.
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
from app.dw import check_api as ca  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import (ENV_KEYS, FIXTURE, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db)  # noqa: E402
from _move_base import gr, seed_plans  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DJ = "raw_djvn_20260918"
CORE98 = "core_98_facts_daily.sql"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("dat ", name[:150])


# --------------------------------------------------------------------------- (t) tinh
lines = []
rc = ca.run("/khong/co", out=lines.append, nguon="FACTS")
check("(t) --nguon 'FACTS' (hoa) -> ma 2, khong doan %s" % lines, rc == ca.EXIT_CANT and ca._nguon == ca.NGUON_CORE)
try:
    ca.main(["--nguon", "fact"])
    check("(t) main --nguon fact phai bi argparse chan", False)
except SystemExit as e:
    check("(t) main --nguon fact -> argparse ma 2", e.code == 2)
check("(t) FACTS_VIEWS du 4 bang check_api doc", set(ca.FACTS_VIEWS) == {
    "facts_daily_po", "facts_daily_defect", "facts_daily_loss", "facts_daily_move"})


def sql_dir(tmp, name, pairs):
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE98)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a[:60]), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def fd_errs(db, fac):
    return bc._check_facts_daily(db, set(bc.ALL_TABLES), set(), None, fac)


def seed(E):
    ins = E.ins
    E.seed_base()
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2", final_yn="N", i_state="RUNNING")
    ins("t_md_line", line_id=2, part_id=1, i_code="L02", i_name="l2", i_state="RUNNING")
    ins("t_md_process", process_id=20, line_id=2, i_code="Q1", name="q1", final_yn="Y", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=200, process_id=20, i_code="W2", i_name="w2", i_state="RUNNING")
    # line 3: co lich 17/09, KHONG co san luong / dung / loi
    ins("t_md_line", line_id=3, part_id=1, i_code="L03", i_name="l3", i_state="RUNNING")
    ins("t_md_process", process_id=30, line_id=3, i_code="R1", name="r1", final_yn="Y", i_state="RUNNING")
    E.scan(1004, i_serial_qty=5)
    E.scan(1005, i_scan_date="2026-09-16", i_scan_time="2026-09-16 10:00", i_serial_qty=2)
    E.scan(2001, workstation_id=200, i_serial_qty=7)
    E.scan(2002, workstation_id=200, i_shift="D001002", i_serial_qty=4)
    # ca dem qua nua dem: ngay san xuat 17/09, gio quet 19:30 UTC = 02:30 VN 18/09 -> van thuoc 17/09
    E.scan(1006, i_prod_order_id=None, i_shift="D001002", i_scan_time="2026-09-17 19:30", i_serial_qty=3)
    # ranh gioi thang: 31/08 va 01/09 (khong PO)
    E.scan(1007, i_prod_order_id=None, i_scan_date="2026-08-31", i_scan_time="2026-08-31 10:00", i_serial_qty=6)
    E.scan(1008, i_prod_order_id=None, i_scan_date="2026-09-01", i_scan_time="2026-09-01 10:00", i_serial_qty=9)
    ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO2", line_id=None, model_id=42,
        i_plan_date=None, i_prod_status="D019001", i_po_type="D020001", i_plan_qty=4, i_actual_qty=0,
        i_state="RUNNING")

    def cal(cid, pid, st, et, wt, rt=0, **kw):
        base = dict(i_work_calendar_summary_id=cid, process_id=pid, work_date="2026-09-17", i_shift_code="D001001",
                    i_type="D045001", start_time=st, end_time=et, work_time=wt, rest_time=rt, over_time=0,
                    i_state="RUNNING")
        base.update(kw)
        ins("t_md_work_calendar_summary", **base)
    cal(3001, 10, "06:00", "10:00", 14400)
    cal(3002, 10, "14:00", "17:00", 10800, i_shift_code="D001002")
    cal(3003, 11, "06:00", "10:00", 14400)
    cal(3004, 11, "14:00", "17:00", 10800, i_shift_code="D001002")
    cal(3005, 30, "06:00", "10:00", 14400)                          # line 3 co lich 240 phut
    cal(3006, 10, "06:00", "08:00", 7200, work_date="2026-08-31")   # line 1 31/08 120 phut
    ins("t_loss_cause", loss_cause_id=80, loss_cause="thieu vat tu", productivity="Y", classification="C",
        loss_cls="L", loss_type="D031001", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=81, loss_cause="nghi giua ca", productivity="N", classification="C",
        loss_cls="L", loss_type="D031001", i_state="RUNNING")
    E.lo(4001, loss_time=1800, loss_cause_id=80)
    ins("t_production_loss", loss_time_id=4001, i_prod_order_id=500, workstation_id=100)
    E.lo(4002, loss_time=600, loss_cause_id=80)
    ins("t_production_loss", loss_time_id=4002, i_prod_order_id=500, workstation_id=100)
    E.lo(4003, loss_time=-60, loss_cause_id=80)
    ins("t_production_loss", loss_time_id=4003, i_prod_order_id=500, workstation_id=100)
    E.lo(4006, loss_time=900, loss_cause_id=81)                   # production, productivity N -> khong vao OEE
    ins("t_production_loss", loss_time_id=4006, i_prod_order_id=500, workstation_id=100)
    ins("t_md_equipment_id", i_equipment_id_id=30, i_code="EQ30", i_name="may 30", i_state="RUNNING",
        i_equipment_line_id=1, i_equipment_process_id=10, i_equipment_workstation_id=100)
    E.lo(4004, loss_time=3000)
    ins("t_machine_loss", loss_time_id=4004, i_equipment_id=30)
    E.lo(4005, loss_time=120)
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", i_state="RUNNING")
    dfx = dict(symptom_detail_id=70, symptom_detail_code="FAC01", i_state="RUNNING", i_prod_order_plan_id=500)
    ins("t_process_defect", process_defect_id=5001, defect_date="2026-09-17", register_type="D062002",
        input_type="MANUAL", workstation_id=100, **dfx)
    ins("t_model_process_defect", process_defect_id=5001, defect_qty=2)
    ins("t_process_defect", process_defect_id=5002, defect_date="2026-09-17", register_type="D062001",
        input_type="AUTO", workstation_id=100, **dfx)
    ins("t_process_defect", process_defect_id=5003, defect_date=None, defect_time=None, register_type="D062001",
        input_type="MANUAL", workstation_id=None, **dfx)
    ins("t_part_defect", part_defect_id=6001, defect_date="2026-09-17", defect_qty=1.5, i_scrap_qty=0.5,
        action="A", defect_reason="R", line_id=1, material_id=40, i_state="RUNNING")
    seed_plans(E.db, "FAC01")
    gr(E.db, "FAC01", 100, i_good_receipt_qty=5, i_good_receipt_date="2026-09-10")
    gr(E.db, "FAC01", 101, i_good_receipt_qty=None, i_good_receipt_date=None)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_tb08_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db, q = E.db, E.q
        seed(E)
        bc.build_db(db, "FAC01")
        e = bc.check_db(db, "FAC01")
        check("(d) ban that + du lieu tester: --check sach %s" % e, e == [])
        oee = q("SELECT string_agg(concat_ws(':', coalesce(line_code, '-'), coalesce(date::text, 'NULL'), "
                "coalesce(work_minutes::int::text, 'NULL'), line_loss_minutes::int, out_qty::int, "
                "defect_qty_manual::int), ',' ORDER BY line_code NULLS LAST, date NULLS LAST) "
                "FROM mes_core.facts_daily_line_oee")[0]
        print("  OEE:", oee)
        check("(d) ca dem 02:30 VN 18/09 vao OEE ngay san xuat 17/09 (quet 8 + 3 = 11) %s" % oee,
              "L01:2026-09-17:420:40:11:2" in oee.split(","))
        check("(d) dung productivity N (15 phut) khong vao line_loss_minutes, van o facts_daily_loss",
              "L01:2026-09-17:420:40:11:2" in oee.split(",") and q(
                  "SELECT sum(minutes)::int FROM mes_core.facts_daily_loss WHERE productivity = 'N'")[0] == "15")
        check("(d) line co lich khong san luong -> dong OEE lich 240, dung 0, quet 0", "L03:2026-09-17:240:0:0:0"
              in oee.split(","))
        check("(d) ranh gioi thang: 31/08 lich 120 quet 6, 01/09 khong lich quet 9",
              "L01:2026-08-31:120:0:6:0" in oee.split(",") and "L01:2026-09-01:NULL:0:9:0" in oee.split(","))
        mo = q("SELECT string_agg(to_char(date, 'YYYY-MM') || '=' || s, ',' ORDER BY date) FROM (SELECT date_trunc("
               "'month', date)::date AS date, sum(qty)::int AS s FROM mes_core.facts_daily_output GROUP BY 1) x")[0]
        check("(d) san luong theo thang tach 08 / 09 %s" % mo, mo == "2026-08=6,2026-09=33")

        muts = [
            # du lieu chuyen sang ngay khac TRONG thang: bang ngay thanh bang thang
            ("ngay_thanh_thang", [("SELECT :'factory'::text  AS factory,\n       s.date,",
                                   "SELECT :'factory'::text  AS factory,\n       date_trunc('month', s.date)::date AS "
                                   "date,"), ("GROUP BY s.date, s.shift", "GROUP BY 2, s.shift")],
             "facts_daily_output"),
            ("oee_quet_lech_ngay", [("    SELECT s.line_id, s.line_code, s.date, NULL, NULL, s.qty",
                                     "    SELECT s.line_id, s.line_code, date_trunc('month', s.date)::date, NULL, "
                                     "NULL, s.qty")], "facts_daily_line_oee"),
            ("bo_ca", [("       s.shift,\n       s.line_id,", "       NULL::text AS shift,\n       s.line_id,"),
                       ("GROUP BY s.date, s.shift, s.line_id", "GROUP BY s.date, s.line_id")],
             "facts_daily_output"),
            ("po_sum_sai_cot", [("sum(o.actual_qty) AS actual_qty", "sum(o.plan_qty) AS actual_qty")],
             "facts_daily_po lech tong"),
            ("loss_loc_productivity", [("FROM mes_core_new.fact_loss_time l\nGROUP BY",
                                        "FROM mes_core_new.fact_loss_time l\nWHERE l.productivity = 'Y'\nGROUP BY")],
             "facts_daily_loss lech tong"),
            ("oee_bo_productivity", [("l.is_valid AND l.productivity = 'Y'", "l.is_valid")],
             "facts_daily_line_oee lech tong"),
            ("oee_bo_manual", [("WHERE d.level = 'product' AND d.input_type = 'MANUAL'", "WHERE d.level = 'product'")],
             "facts_daily_line_oee lech tong"),
            ("move_dem_null_nguoc", [("FILTER (WHERE m.qty IS NULL)", "FILTER (WHERE m.qty IS NOT NULL)")],
             "facts_daily_move lech tong"),
            ("defect_bo_nhom_symptom", [("       d.symptom_code,\n", ""), (", d.symptom_code", "")],
             "facts_daily_defect thieu cot"),
        ]
        for name, pairs, want in muts:
            bc.build_db(db, "FAC01", sql_dir=sql_dir(tmp, name, pairs))
            e = fd_errs(db, "FAC01")
            check("(m) %s -> --check SAI chua %r %s" % (name, want, e), any(want in x for x in e))
        bc.build_db(db, "FAC01")
        check("(m) dung lai ban that -> sach", fd_errs(db, "FAC01") == [])

        # sua tay bang gop sau khi dung
        def poke(name, sql, want):
            lr.psql(sql, db)
            e = fd_errs(db, "FAC01")
            check("(p) %s -> SAI chua %r %s" % (name, want, e), any(want in x for x in e))
            bc.build_db(db, "FAC01")
        poke("output doi 17/09 -> 18/09 (cung thang)",
             "UPDATE mes_core.facts_daily_output SET date = date + 1 WHERE date = '2026-09-17'", "facts_daily_output")
        poke("OEE line khong lich ghi 0", "UPDATE mes_core.facts_daily_line_oee SET work_minutes = 0 "
             "WHERE work_minutes IS NULL", "KHONG co lich")
        poke("OEE doi out_qty giua hai ngay cung thang", "UPDATE mes_core.facts_daily_line_oee SET out_qty = CASE "
             "WHEN date = '2026-09-17' THEN out_qty - 9 ELSE out_qty + 9 END WHERE line_code = 'L01' AND date IN "
             "('2026-09-17', '2026-09-01')", "facts_daily_line_oee")
        poke("defect doi line_code", "UPDATE mes_core.facts_daily_defect SET line_code = 'L02' WHERE line_code = "
             "'L01'", "facts_daily_defect")

        # DJVN: ranh gioi go-live 31/05 / 01/06
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("nap fixture DJVN", r.returncode == 0)
        ins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
        for sid, d in ((1, "2026-05-31"), (2, "2026-06-01")):
            ins("t_production_scan", i_scan_id=sid, i_prod_order_id=None, workstation_id=100, final_yn="Y",
                i_state="RUNNING", i_scan_date=d, i_scan_time=d + " 10:00", scan_type="SERIAL", i_serial_qty=3,
                i_shift="D001001")
        bc.build_db(DJ, "DJVN1")
        e = [x for x in bc.check_db(DJ, "DJVN1") if "facts_daily" in x]
        check("(g) DJVN --check facts sach %s" % e, e == [])
        got = lr.psql("SELECT string_agg(date || ':' || qty::int, ',') FROM mes_core.facts_daily_output", DJ)
        check("(g) 31/05 bi cat, 01/06 giu %s" % got, got == ["2026-06-01:3"])
        got = lr.psql("SELECT string_agg(date || ':' || out_qty::int, ',') FROM mes_core.facts_daily_line_oee", DJ)
        check("(g) OEE DJVN chi 01/06 %s" % got, got == ["2026-06-01:3"])
        lr.psql("INSERT INTO mes_core.facts_daily_output VALUES ('DJVN1', '2026-05-31', 'D001001', 1, 'L01', NULL, "
                "1, 3)", DJ)
        e = [x for x in bc.check_db(DJ, "DJVN1") if "facts_daily_output" in x]
        check("(g) chen dong 31/05 vao bang gop DJVN -> SAI %s" % e, e != [])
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
