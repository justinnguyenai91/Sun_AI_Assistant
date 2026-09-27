# -*- coding: utf-8 -*-
"""Tester B08 vong 2: ca co tinh lam hong --check facts_daily_* sau khi so o MUC KHOA DAY DU (EXCEPT ALL hai chieu).

(d) docker: khoa NULL o nhieu cot (ngay + line + model NULL, line NULL o OEE), so le lam tron (0,1 + 0,2 double),
ranh gioi nam 31/12/2025 - 01/01/2026, ma trieu chung tieng Han + dau ':' (dau noi cua concat_ws), dung am, line co
quet khong co lich; (u) goi thang _facts_*_sums_sql -> (0, 0) tren ban that; (p) sua tay bang gop: doi o khoa NULL,
xoa nhom NULL, dong trung khoa y het (EXCEPT khong ALL se lot), tach mot dong thanh hai cung khoa (tong nhom van dung),
lech 1e-6, co lich OEE 0/false thay NULL, doi so qua nam, bang gop rong khi fact co dong -> --check phai SAI.

Chay:  python tests/test_tester_b08_v2.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import (ENV_KEYS, IMAGE, Env, docker_ok, restore_env, sh, start_db)  # noqa: E402
from _move_base import gr, seed_plans  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
KR = "긁힘:scratch"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("dat ", name[:150])


def fd_errs(db, only=None):
    e = bc._check_facts_daily(db, set(bc.ALL_TABLES), set(), None, "FAC01")
    return [x for x in e if only is None or x.startswith(only)]


def seed(E):
    ins = E.ins
    E.seed_base()
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    ins("t_md_line", line_id=2, part_id=1, i_code="L02", i_name="l2", i_state="RUNNING")
    ins("t_md_process", process_id=20, line_id=2, i_code="Q1", name="q1", final_yn="Y", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=200, process_id=20, i_code="W2", i_name="w2", i_state="RUNNING")
    # line 2: chi co quet 18/09 (ca dem), KHONG co lich
    E.scan(2001, workstation_id=200, i_prod_order_id=None, i_shift="D001002", i_scan_date="2026-09-18",
           i_scan_time="2026-09-18 13:00", i_serial_qty=7)
    # tram khong co trong danh muc -> line / model NULL: nhom OEE line NULL
    E.scan(2002, workstation_id=999, i_prod_order_id=None, i_serial_qty=4)
    E.scan(2003, workstation_id=999, i_prod_order_id=None, i_serial_qty=5, i_shift="D001002")
    # ranh gioi nam (TMS khong co moc go-live)
    E.scan(2004, i_prod_order_id=None, i_scan_date="2025-12-31", i_scan_time="2025-12-31 10:00", i_serial_qty=11)
    E.scan(2005, i_prod_order_id=None, i_scan_date="2026-01-01", i_scan_time="2026-01-01 10:00", i_serial_qty=13)
    ins("t_md_work_calendar_summary", i_work_calendar_summary_id=3001, process_id=10, work_date="2026-09-17",
        i_shift_code="D001001", i_type="D045001", start_time="06:00", end_time="10:00", work_time=14400,
        rest_time=0, over_time=0, i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=80, loss_cause="thieu vat tu", productivity="Y", classification="C",
        loss_cls="L", loss_type="D031001", i_state="RUNNING")
    E.lo(4001, loss_time=1800, loss_cause_id=80)
    ins("t_production_loss", loss_time_id=4001, i_prod_order_id=500, workstation_id=100)
    E.lo(4003, loss_time=-60, loss_cause_id=80)
    ins("t_production_loss", loss_time_id=4003, i_prod_order_id=500, workstation_id=100)
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code=KR, name="xuoc", i_state="RUNNING")
    dfx = dict(symptom_detail_id=70, symptom_detail_code="FAC01", i_state="RUNNING", i_prod_order_plan_id=500)
    ins("t_process_defect", process_defect_id=5001, defect_date="2026-09-17", register_type="D062002",
        input_type="MANUAL", workstation_id=100, **dfx)
    ins("t_model_process_defect", process_defect_id=5001, defect_qty=2)
    # loi khong ngay, khong tram -> ngay + line + model... NULL cung luc
    ins("t_process_defect", process_defect_id=5003, defect_date=None, defect_time=None, register_type="D062001",
        input_type="MANUAL", workstation_id=None, **dfx)
    ins("t_process_defect", process_defect_id=5004, defect_date=None, defect_time=None, register_type="D062001",
        input_type="MANUAL", workstation_id=None, **dfx)
    # 0,1 + 0,2 double cung khoa -> 0,3 (khong phai 0,30000000000000004)
    for pid, q in ((6001, 0.1), (6002, 0.2)):
        ins("t_part_defect", part_defect_id=pid, defect_date="2026-09-17", defect_qty=q, i_scrap_qty=0,
            action="A", defect_reason="R", line_id=2, material_id=40, i_state="RUNNING")
    seed_plans(E.db, "FAC01")
    gr(E.db, "FAC01", 100, i_good_receipt_qty=5, i_good_receipt_date="2026-09-10")
    gr(E.db, "FAC01", 101, i_good_receipt_qty=None, i_good_receipt_date=None)
    gr(E.db, "FAC01", 102, i_good_receipt_qty=None, i_good_receipt_date=None)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_tb08v2_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db, q = E.db, E.q
        seed(E)
        bc.build_db(db, "FAC01")
        # tram la -> fact_production_scan.line_code / workstation_code NULL la canh bao cu cua check_db (khong phai B08)
        e = [x for x in bc.check_db(db, "FAC01") if "facts_daily" in x]
        check("(d) ban that + du lieu v2 --check facts sach %s" % e, e == [])

        # (u) SQL so tung dong tra (0, 0) tren ban that
        for t in bc.FACTS_DAILY:
            d = bc._diff_rows(lr.psql(bc._facts_daily_sums_sql(t), db))
            check("(u) %s so muc khoa day du (0, 0) %s" % (t, d), d[:2] == (0, 0))
        d = bc._diff_rows(lr.psql(bc._facts_oee_sums_sql(), db))
        check("(u) line_oee so (line, ngay) (0, 0) %s" % (d,), d[:2] == (0, 0))

        got = q("SELECT string_agg(qty::text, ',') FROM mes_core.facts_daily_defect WHERE level = 'part' "
                "AND line_code = 'L02'")
        check("(d) 0,1 + 0,2 (double) -> 0.3 %s" % got, got and got[0] is not None and float(got[0]) == 0.3)
        got = q("SELECT count(*) || ':' || coalesce(sum(rows), 0) || ':' || string_agg(concat_ws('/', "
                "coalesce(line_id::text, 'N'), coalesce(line_code, 'N'), coalesce(model_code, 'N'), "
                "coalesce(part_material_code, 'N')), ',') FROM mes_core.facts_daily_defect WHERE date IS NULL "
                "AND level = 'product'")
        print("  nhom ngay NULL:", got)
        check("(d) nhom loi ngay NULL (nhieu o khoa NULL) co mat, 2 dong fact %s" % got,
              got and got[0].split(":")[1] == "2")
        got = q("SELECT string_agg(coalesce(line_code, '-') || ':' || out_qty::int || ':' || coalesce(work_minutes::int"
                "::text, 'NULL') || ':' || coalesce(fixed_shifts::text, 'NULL') || ':' || coalesce(overlap::text, "
                "'NULL'), ',' ORDER BY line_code NULLS FIRST, date) FROM mes_core.facts_daily_line_oee "
                "WHERE date = '2026-09-17' OR line_id = 2")
        print("  OEE:", got)
        check("(d) OEE line NULL (tram la) 17/09 quet 9, khong lich NULL %s" % got,
              got and "-:9:NULL:NULL:NULL" in got[0].split(","))
        check("(d) OEE line 2 co quet khong lich: work_minutes / co lich NULL %s" % got,
              got and "L02:7:NULL:NULL:NULL" in got[0].split(","))
        got = q("SELECT string_agg(date || '=' || qty::int, ',' ORDER BY date) FROM mes_core.facts_daily_output "
                "WHERE date IN ('2025-12-31', '2026-01-01')")
        check("(d) ranh gioi nam tach 31/12 / 01/01 %s" % got, got == ["2025-12-31=11,2026-01-01=13"])
        got = q("SELECT count(*) FROM mes_core.facts_daily_defect WHERE symptom_code = %s" % lr._lit(KR))
        check("(d) ma trieu chung tieng Han + ':' giu nguyen %s" % got, got and int(got[0]) >= 1)

        def poke(name, sql, want, only=None, clean=False):
            lr.psql(sql, db)
            e = fd_errs(db, only)
            if clean:
                check("(p) %s -> van sach (dung sai FACTS_ROUND) %s" % (name, e), e == [])
            else:
                check("(p) %s -> SAI chua %r %s" % (name, want, e), any(want in x for x in e))
            bc.build_db(db, "FAC01")
            return e

        # khoa NULL nhieu cot
        poke("defect nhom ngay+line NULL: gan line_code L01", "UPDATE mes_core.facts_daily_defect SET line_code = "
             "'L01' WHERE date IS NULL AND line_id IS NULL", "facts_daily_defect lech")
        poke("defect nhom ngay+line NULL: gan ngay 17/09", "UPDATE mes_core.facts_daily_defect SET date = "
             "'2026-09-17' WHERE date IS NULL AND line_id IS NULL", "facts_daily_defect lech")
        poke("defect nhom NULL: xoa", "DELETE FROM mes_core.facts_daily_defect WHERE date IS NULL",
             "facts_daily_defect lech")
        poke("defect nhom NULL: symptom NULL", "UPDATE mes_core.facts_daily_defect SET symptom_code = NULL "
             "WHERE date IS NULL", "facts_daily_defect lech")
        poke("move nhom ngay NULL: qty_null_rows 0", "UPDATE mes_core.facts_daily_move SET qty_null_rows = 0 "
             "WHERE date IS NULL", "facts_daily_move lech")
        poke("move nhom ngay NULL: qty NULL -> 0", "UPDATE mes_core.facts_daily_move SET qty = 0 WHERE date IS NULL "
             "AND qty IS NULL", "facts_daily_move lech")
        poke("OEE line NULL: xoa", "DELETE FROM mes_core.facts_daily_line_oee WHERE line_id IS NULL",
             "facts_daily_line_oee lech")
        poke("OEE line NULL: gan line 1", "UPDATE mes_core.facts_daily_line_oee SET line_id = 1, line_code = 'L01' "
             "WHERE line_id IS NULL", "facts_daily_line_oee")
        # so le / lam tron
        poke("defect 0.3 + 1e-6", "UPDATE mes_core.facts_daily_defect SET qty = qty + 0.000001 WHERE level = 'part' "
             "AND line_code = 'L02'", "facts_daily_defect lech")
        poke("defect 0.3 + 1e-7 (duoi FACTS_ROUND)", "UPDATE mes_core.facts_daily_defect SET qty = qty + 0.0000001 "
             "WHERE level = 'part' AND line_code = 'L02'", "", clean=True)
        poke("defect 0.3 -> 0.30000000000000004 (double)", "UPDATE mes_core.facts_daily_defect SET qty = "
             "0.30000000000000004 WHERE level = 'part' AND line_code = 'L02'", "", clean=True)
        # dong trung khoa: EXCEPT (khong ALL) coi hai dong y het la mot -> phai la ALL
        lr.psql("INSERT INTO mes_core.facts_daily_output SELECT * FROM mes_core.facts_daily_output "
                "WHERE date = '2026-09-17' AND line_id = 1 AND shift = 'D001001'", db)
        d = bc._diff_rows(lr.psql(bc._facts_daily_sums_sql("facts_daily_output"), db))
        check("(p) output dong trung y het -> EXCEPT ALL (1, 0) %s" % (d[:2],), d[:2] == (1, 0))
        e = fd_errs(db, "facts_daily_output")
        check("(p) output dong trung -> trung khoa + lech %s" % e, any("trung khoa" in x for x in e)
              and any("lech" in x for x in e))
        bc.build_db(db, "FAC01")
        # tach mot dong thanh hai cung khoa: tong nhom van dung, chi so tung dong moi bat
        lr.psql("INSERT INTO mes_core.facts_daily_output SELECT factory, date, shift, line_id, line_code, model_code, "
                "1, 1 FROM mes_core.facts_daily_output WHERE date = '2026-09-17' AND line_id = 1 AND shift = 'D001001';"
                "UPDATE mes_core.facts_daily_output SET rows = rows - 1, qty = qty - 1 WHERE date = '2026-09-17' "
                "AND line_id = 1 AND shift = 'D001001' AND qty > 1", db)
        d = bc._diff_rows(lr.psql(bc._facts_daily_sums_sql("facts_daily_output"), db))
        check("(p) output tach dong cung khoa (tong nhom dung) -> (2, 1) %s" % (d[:2],), d[:2] == (2, 1))
        bc.build_db(db, "FAC01")
        lr.psql("INSERT INTO mes_core.facts_daily_line_oee SELECT * FROM mes_core.facts_daily_line_oee "
                "WHERE line_id = 2", db)
        d = bc._diff_rows(lr.psql(bc._facts_oee_sums_sql(), db))
        check("(p) OEE dong trung y het (line co quet khong lich) -> (1, 0) %s" % (d[:2],), d[:2] == (1, 0))
        bc.build_db(db, "FAC01")
        # line co quet khong co lich: co lich phai NULL
        for col, v in (("fixed_shifts", "0"), ("overlap", "false"), ("night_scan_no_calendar", "false")):
            poke("OEE L02 khong lich: %s = %s" % (col, v), "UPDATE mes_core.facts_daily_line_oee SET %s = %s "
                 "WHERE line_id = 2" % (col, v), "facts_daily_line_oee lech")
        poke("OEE L02 khong lich: out_qty 7 -> 8", "UPDATE mes_core.facts_daily_line_oee SET out_qty = 8 "
             "WHERE line_id = 2", "facts_daily_line_oee lech")
        # ranh gioi nam
        poke("output doi qty 31/12 <-> 01/01", "UPDATE mes_core.facts_daily_output SET qty = CASE WHEN date = "
             "'2025-12-31' THEN 13 ELSE 11 END WHERE date IN ('2025-12-31', '2026-01-01')", "facts_daily_output lech")
        poke("output doi ngay 31/12 -> 01/01/2025 (cung ngay, khac nam)", "UPDATE mes_core.facts_daily_output SET "
             "date = '2025-01-01' WHERE date = '2026-01-01'", "facts_daily_output lech")
        # ma tieng Han
        poke("defect symptom tieng Han -> tieng Anh", "UPDATE mes_core.facts_daily_defect SET symptom_code = "
             "'scratch' WHERE symptom_code = %s" % lr._lit(KR), "facts_daily_defect lech")
        # so am
        poke("loss dung am -1 -> +1", "UPDATE mes_core.facts_daily_loss SET minutes = abs(minutes)",
             "facts_daily_loss lech")
        # bang gop rong khi fact co dong / ca hai rong
        poke("output rong", "DELETE FROM mes_core.facts_daily_output", "facts_daily_output lech")
        lr.psql("DELETE FROM mes_core.facts_daily_move; DELETE FROM mes_core.fact_stock_move", db)
        e = fd_errs(db, "facts_daily_move")
        check("(p) move: bang gop + fact goc cung rong -> sach %s" % e, e == [])
        bc.build_db(db, "FAC01")
        e = [x for x in bc.check_db(db, "FAC01") if "facts_daily" in x]
        check("(d) dung lai ban that -> facts sach %s" % e, e == [])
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
