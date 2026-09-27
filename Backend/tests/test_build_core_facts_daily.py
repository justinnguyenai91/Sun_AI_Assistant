# -*- coding: utf-8 -*-
"""B08 (G10.3): bang gop theo ngay facts_daily_* (core_98_facts_daily.sql) va --check doc lap (_check_facts_daily).

Ca: (s) ca tinh: 6 bang trong ALL_TABLES / nhom moc go-live, core_98 khong JOIN / khong doc raw, phep kiem khong doc
core_98 va lay mau so OEE tu fact_line_work_minutes; (a) ban that: so tung bang dung, o khoa NULL (ngay / line / plan_date)
con nguyen, line x ngay khong lich -> work_minutes NULL (khong 0), --check sach; (b) dot bien core_98 -> --check SAI:
bo o NULL, JOIN nhan dong, khoa trung, mau so lay lich moi process, luu ty le, khong lich ghi 0; (f) DJVN: dong truoc
2026-06-01 khong vao bang gop, --check sach.

Chay:  python tests/test_build_core_facts_daily.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data. Nen chung o _fact_base.py.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import (ENV_KEYS, FIXTURE, IMAGE, Clock, Env, docker_ok, insert, restore_env, sh,  # noqa: E402
                        start_db)
from _move_base import gr, seed_plans  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0
DJ = "raw_djvn_20260918"
CORE98 = "core_98_facts_daily.sql"
FD = ("facts_daily_output", "facts_daily_po", "facts_daily_defect", "facts_daily_loss", "facts_daily_move",
      "facts_daily_line_oee")


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- (s) ca tinh, khong can docker
blk("(s)")
check("(s) 6 bang gop trong FACT_TABLES / ALL_TABLES, dung ten",
      bc.FACTS_DAILY_TABLES == FD and all(t in bc.FACT_TABLES and t in bc.ALL_TABLES for t in FD)
      and not set(FD) & set(bc.FACT_SOURCE))
check("(s) nhom moc go-live: po theo luat lenh (OWN), 5 bang con lai cat theo ngay (CUT)",
      "facts_daily_po" in bc.GO_LIVE_OWN and "facts_daily_po" not in bc.GO_LIVE_CUT
      and all(t in bc.GO_LIVE_CUT and t not in bc.GO_LIVE_OWN for t in FD if t != "facts_daily_po"))
_files = [os.path.basename(f) for f in bc.sql_files()]
check("(s) core_98 chay sau moi fact (core_97) va truoc swap (core_99) %s" % _files,
      CORE98 in _files and _files.index(CORE98) > _files.index("core_97_workforce.sql")
      and _files.index(CORE98) < _files.index("core_99_swap.sql"))
_code = "\n".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, CORE98), encoding="utf-8").read()
                  .lower().splitlines())
check("(s) core_98 khong JOIN, khong doc raw public.*, chi doc mes_core_new.fact_*",
      not re.search(r"\bjoin\b", _code) and "public." not in _code
      and set(re.findall(r"from\s+(mes_core_new\.\w+)", _code)) == {
          "mes_core_new.fact_production_scan", "mes_core_new.fact_production_order", "mes_core_new.fact_defect",
          "mes_core_new.fact_loss_time", "mes_core_new.fact_stock_move", "mes_core_new.fact_line_work_minutes"})
check("(s) core_98 khong luu ty le (khong phep chia), OEE lay lich process cuoi",
      "/" not in _code and "fact_work_calendar" not in _code
      and "from mes_core_new.fact_line_work_minutes w" in re.sub(r"\s+", " ", _code))
_chk = bc._facts_daily_sums_sql("facts_daily_loss") + bc._facts_oee_sums_sql()
check("(s) --check tinh lai tu fact goc, khong doc core_98 / mes_core_new",
      "core_98" not in _chk and "mes_core_new" not in _chk and "mes_core.fact_line_work_minutes" in _chk
      and "fact_work_calendar" not in _chk
      and not {"load_sql", "SQL_DIR", "sql_files"} & set(bc._check_facts_daily.__code__.co_names))
check("(s) khoa / cot so cua tung bang", bc.FACTS_DAILY["facts_daily_loss"][3] == ("scope", "is_valid")
      and bc.FACTS_DAILY["facts_daily_defect"][3] == ("level", "input_type")
      and bc.FACTS_DAILY["facts_daily_move"][3] == ("kind",)
      and bc.FACTS_OEE_COLS == ("work_minutes", "line_loss_minutes", "out_qty", "defect_qty_manual", "fixed_shifts",
                                "overlap", "night_scan_no_calendar"))


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_98."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE98)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def fd_errs(db, fac):
    return bc._check_facts_daily(db, set(bc.ALL_TABLES), set(), None, fac)


def load_djvn(cname):
    lr.psql("CREATE DATABASE %s" % DJ)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
    return r.returncode == 0


def seed(E):
    ins = E.ins
    E.seed_base()  # line 1 / process 10 (final) / tram 100, PO 500 ke hoach 17/09, 3 luot quet 17/09
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    # line 1 them process 11 (khong final) -> lich cua no KHONG vao mau so OEE line
    ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2", final_yn="N", i_state="RUNNING")
    # line 2: co quet 17/09 nhung KHONG co lich -> work_minutes NULL
    ins("t_md_line", line_id=2, part_id=1, i_code="L02", i_name="l2", i_state="RUNNING")
    ins("t_md_process", process_id=20, line_id=2, i_code="Q1", name="q1", final_yn="Y", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=200, process_id=20, i_code="W2", i_name="w2", i_state="RUNNING")
    E.scan(1004, i_serial_qty=5)                                 # line 1 17/09: 1+1+1+5 = 8
    E.scan(1005, i_scan_date="2026-09-16", i_scan_time="2026-09-16 10:00", i_serial_qty=2)
    E.scan(2001, workstation_id=200, i_serial_qty=7)             # line 2 17/09
    E.scan(2002, workstation_id=200, i_shift="D001002", i_serial_qty=4)
    # PO ke hoach NULL, line NULL -> nhom khoa NULL cua facts_daily_po
    ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO2", line_id=None, model_id=42,
        i_plan_date=None, i_prod_status="D019001", i_po_type="D020001", i_plan_qty=4, i_actual_qty=0,
        i_state="RUNNING")

    def cal(cid, pid, st, et, wt, rt=0, **kw):
        base = dict(i_work_calendar_summary_id=cid, process_id=pid, work_date="2026-09-17", i_shift_code="D001001",
                    i_type="D045001", start_time=st, end_time=et, work_time=wt, rest_time=rt, over_time=0,
                    i_state="RUNNING")
        base.update(kw)
        ins("t_md_work_calendar_summary", **base)
    # line 1 17/09: process cuoi 10 hai ca 240 + 180 = 420 phut; process 11 cung gio (cong moi process se ra 840)
    cal(3001, 10, "06:00", "10:00", 14400)
    cal(3002, 10, "14:00", "17:00", 10800, i_shift_code="D001002")
    cal(3003, 11, "06:00", "10:00", 14400)
    cal(3004, 11, "14:00", "17:00", 10800, i_shift_code="D001002")
    # dung: nguyen nhan tinh OEE (productivity Y)
    ins("t_loss_cause", loss_cause_id=80, loss_cause="thieu vat tu", productivity="Y", classification="C",
        loss_cls="L", loss_type="D031001", i_state="RUNNING")
    E.lo(4001, loss_time=1800, loss_cause_id=80)                  # production line 1 17/09 30 phut
    ins("t_production_loss", loss_time_id=4001, i_prod_order_id=500, workstation_id=100)
    E.lo(4002, loss_time=600, loss_cause_id=80)                   # production line 1 17/09 10 phut
    ins("t_production_loss", loss_time_id=4002, i_prod_order_id=500, workstation_id=100)
    E.lo(4003, loss_time=-60, loss_cause_id=80)                   # production khong hop le -> khong vao OEE
    ins("t_production_loss", loss_time_id=4003, i_prod_order_id=500, workstation_id=100)
    ins("t_md_equipment_id", i_equipment_id_id=30, i_code="EQ30", i_name="may 30", i_state="RUNNING",
        i_equipment_line_id=1, i_equipment_process_id=10, i_equipment_workstation_id=100)
    E.lo(4004, loss_time=3000)                                    # machine -> KHONG vao dung line
    ins("t_machine_loss", loss_time_id=4004, i_equipment_id=30)
    E.lo(4005, loss_time=120)                                     # none: khong may, khong tram -> line NULL
    # loi: MANUAL (vao OEE), AUTO (khong), MANUAL khong tram + khong ngay (khoa NULL), part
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
    # nhap: dong co ngay + so luong, dong THIEU ca hai (lan nhap that, B03e2b) -> nhom ngay NULL
    seed_plans(E.db, "FAC01")
    gr(E.db, "FAC01", 100, i_good_receipt_qty=5, i_good_receipt_date="2026-09-10")
    gr(E.db, "FAC01", 101, i_good_receipt_qty=None, i_good_receipt_date=None)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcfd_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check) or not load_djvn(cname):
            return
        E = Env(tmp)
        db, q = E.db, E.q
        seed(E)

        blk("(a)")
        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(a) ban that: --check sach %s" % e, e == [])
        fd = st.get("facts_daily") or {}
        check("(a) stats co du 6 bang, khong lech %s" % fd, sorted(fd) == sorted(FD)
              and all(v[1] == (0, 0) for v in fd.values()))
        oee = q("SELECT string_agg(concat_ws(':', coalesce(line_code, '-'), date, coalesce(work_minutes::int::text, "
                "'NULL'), line_loss_minutes::int, out_qty::int, defect_qty_manual::int, coalesce(fixed_shifts::text, "
                "'NULL')), ',' ORDER BY line_code NULLS LAST, date NULLS LAST) FROM mes_core.facts_daily_line_oee")[0]
        # L01 17/09: lich process cuoi 420 (khong 840), dung line 40 (bo dong am, bo dung may), quet 8, loi MANUAL 2
        # L01 16/09: quet 2, khong lich -> NULL; L02 17/09 quet 11, khong lich -> NULL; line NULL: loi MANUAL khong ngay
        # (concat_ws bo o NULL: dong cuoi khong co ngay)
        check("(a) OEE line x ngay: mau so process cuoi, khong lich -> NULL, dong khoa NULL con %s" % oee,
              oee == "L01:2026-09-16:NULL:0:2:0:NULL,L01:2026-09-17:420:40:8:2:0,L02:2026-09-17:NULL:0:11:0:NULL,"
                     "-:NULL:0:0:1:NULL")
        check("(a) OEE khong co cot ty le", not q("SELECT 1 FROM information_schema.columns WHERE table_schema = "
                                                  "'mes_core' AND table_name = 'facts_daily_line_oee' AND (column_name "
                                                  "LIKE '%pct%' OR column_name IN ('oa', 'oq', 'op', 'oee'))"))
        out = q("SELECT string_agg(concat_ws(':', line_code, date, shift, rows, qty::int), ',' ORDER BY line_code, "
                "date, shift) FROM mes_core.facts_daily_output")[0]
        check("(a) san luong theo line x ngay x ca %s" % out,
              out == "L01:2026-09-16:D001001:1:2,L01:2026-09-17:D001001:4:8,L02:2026-09-17:D001001:1:7,"
                     "L02:2026-09-17:D001002:1:4")
        po = q("SELECT string_agg(concat_ws(':', coalesce(plan_date::text, 'NULL'), coalesce(line_code, 'NULL'), "
               "po_count, plan_qty::int, actual_qty::int, defect_qty::int), ',' ORDER BY plan_date NULLS LAST) "
               "FROM mes_core.facts_daily_po")[0]
        check("(a) lenh theo plan_date, PO ke hoach NULL / line NULL giu nhom rieng, loi = MANUAL cua lenh %s" % po,
              po == "2026-09-17:L01:1:10:3:3,NULL:NULL:1:4:0:0")
        df = q("SELECT string_agg(concat_ws(':', coalesce(date::text, 'NULL'), level, coalesce(input_type, 'NULL'), "
               "coalesce(line_code, 'NULL'), rows, qty, scrap_qty), ',' ORDER BY level, input_type NULLS LAST, "
               "date NULLS LAST) FROM mes_core.facts_daily_defect")[0]
        check("(a) loi tach level / input_type, loi khong ngay khong line giu %s" % df,
              df == "2026-09-17:part:NULL:L01:1:1.5:0.5,2026-09-17:product:AUTO:L01:1:1:0,"
                    "2026-09-17:product:MANUAL:L01:1:2:0,NULL:product:MANUAL:NULL:1:1:0")
        lo = q("SELECT string_agg(concat_ws(':', scope, is_valid::text, coalesce(line_code, 'NULL'), rows, minutes::int), ','"
               " ORDER BY scope, is_valid) FROM mes_core.facts_daily_loss")[0]
        check("(a) dung tach scope / is_valid, 'none' line NULL giu %s" % lo,
              lo == "machine:true:L01:1:50,none:true:NULL:1:2,production:false:L01:1:-1,production:true:L01:2:40")
        mv = q("SELECT string_agg(concat_ws(':', coalesce(date::text, 'NULL'), kind, plan_no, rows, "
               "coalesce(qty::text, 'NULL'), qty_null_rows), ',' ORDER BY date NULLS LAST) "
               "FROM mes_core.facts_daily_move")[0]
        check("(a) nhap thieu ngay + so luong giu nhom ngay NULL, dem qty_null_rows %s" % mv,
              mv == "2026-09-10:GR:GR1:1:5:0,NULL:GR:GR1:1:NULL:1")

        # (b) dot bien core_98 -> --check SAI (moi dot bien dung lai ban that sau do)
        muts = [
            ("bo_null_defect", [("FROM mes_core_new.fact_defect d\nGROUP BY",
                                 "FROM mes_core_new.fact_defect d\nWHERE d.line_code IS NOT NULL\nGROUP BY")],
             "facts_daily_defect lech tong fact goc"),
            ("bo_null_move", [("FROM mes_core_new.fact_stock_move m\nGROUP BY",
                               "FROM mes_core_new.fact_stock_move m\nWHERE m.date IS NOT NULL\nGROUP BY")],
             "facts_daily_move lech tong fact goc"),
            ("bo_null_po", [("FROM mes_core_new.fact_production_order o\nGROUP BY",
                             "FROM mes_core_new.fact_production_order o\nWHERE o.plan_date IS NOT NULL\nGROUP BY")],
             "facts_daily_po lech tong fact goc"),
            ("join_nhan", [("FROM mes_core_new.fact_production_scan s\nGROUP BY",
                            "FROM mes_core_new.fact_production_scan s\nJOIN public.t_md_process p ON p.line_id = "
                            "s.line_id\nGROUP BY")], "facts_daily_output lech tong fact goc"),
            ("khoa_trung", [("GROUP BY s.date, s.shift, s.line_id, s.line_code, s.model_code;",
                             "GROUP BY s.date, s.shift, s.line_id, s.line_code, s.model_code, s.scan_id;")],
             "facts_daily_output trung khoa"),
            ("loc_them_loss", [("FROM mes_core_new.fact_loss_time l\nGROUP BY",
                                "FROM mes_core_new.fact_loss_time l\nWHERE l.is_valid\nGROUP BY")],
             "facts_daily_loss lech tong fact goc"),
            ("lich_moi_process", [("    FROM mes_core_new.fact_line_work_minutes w\n",
                                   "    FROM (SELECT c.line_id, c.line_code, c.date, c.fixed_minutes AS minutes, "
                                   "0 AS fixed_segments, false AS overlap, false AS night_scan_no_calendar "
                                   "FROM mes_core_new.fact_work_calendar c WHERE c.fixed_is_valid) w\n")],
             "facts_daily_line_oee lech tong fact goc"),
            ("luu_ty_le", [("       bool_or(u.night_scan_no_calendar) AS night_scan_no_calendar\n",
                            "       bool_or(u.night_scan_no_calendar) AS night_scan_no_calendar,\n"
                            "       (sum(u.work_min) - coalesce(sum(u.loss_min), 0)) / nullif(sum(u.work_min), 0) "
                            "AS oa_pct\n")], "facts_daily_line_oee co cot ngoai khoa"),
            ("khong_lich_0", [("       sum(u.work_min)                AS work_minutes,",
                               "       coalesce(sum(u.work_min), 0)   AS work_minutes,")],
             "KHONG co lich ma work_minutes khac NULL"),
            ("loss_ca_may", [("    WHERE l.scope = 'production' AND l.is_valid AND l.productivity = 'Y'",
                              "    WHERE l.is_valid AND l.productivity IS DISTINCT FROM 'N'")],
             "facts_daily_line_oee lech tong fact goc"),
        ]
        for name, pairs, want in muts:
            blk("(b)")
            bc.build_db(db, "FAC01", sql_dir=sql_dir(tmp, name, pairs))
            e = fd_errs(db, "FAC01")
            check("(b) %s -> SAI chua %r %s" % (name, want, e), any(want in x for x in e))
        bc.build_db(db, "FAC01")
        check("(b) dung lai ban that -> sach", fd_errs(db, "FAC01") == [])

        blk("(f)")
        ins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
        for sid, d in ((1, "2026-05-20"), (2, "2026-07-02")):
            ins("t_production_scan", i_scan_id=sid, i_prod_order_id=None, workstation_id=100, final_yn="Y",
                i_state="RUNNING", i_scan_date=d, i_scan_time=d + " 10:00", scan_type="SERIAL", i_serial_qty=3,
                i_shift="D001001")
        bc.build_db(DJ, "DJVN1")
        e = [x for x in bc.check_db(DJ, "DJVN1") if "facts_daily" in x]
        check("(f) DJVN --check facts_daily sach %s" % e, e == [])
        got = lr.psql("SELECT string_agg(date || ':' || qty::int, ',') FROM mes_core.facts_daily_output", DJ)
        check("(f) dong truoc moc 2026-06-01 khong vao bang gop %s" % got, got == ["2026-07-02:3"])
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
CLOCK.show()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
