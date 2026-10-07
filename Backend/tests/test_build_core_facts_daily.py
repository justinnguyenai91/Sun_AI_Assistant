# -*- coding: utf-8 -*-
"""B08 (G10.3): bang gop theo ngay facts_daily_* (core_98_facts_daily.sql) va --check doc lap (_check_facts_daily).

Ca: (s) ca tinh: 6 bang trong ALL_TABLES / nhom moc go-live, core_98 khong JOIN / khong doc raw, phep kiem khong doc
core_98 va lay mau so OEE tu fact_line_work_minutes; (a) ban that: so tung bang dung, o khoa NULL (ngay / line / plan_date)
con nguyen, line x ngay khong lich -> work_minutes NULL (khong 0), --check sach; (b) dot bien core_98 -> --check SAI:
bo o NULL, JOIN nhan dong, khoa trung, mau so lay lich moi process, luu ty le, khong lich ghi 0; (f) DJVN: dong truoc
2026-06-01 khong vao bang gop, --check sach; (t) B08b tu so OP theo tact cua lenh: tact_sec = i_tact_time nguyen so,
ideal_minutes / no_tact_qty (tact 30 / 0 / -5 / NULL, quet khong PO, PO nha may khac, hai lenh cung line x ngay, qty am,
tact rat nho, 31/12-01/01, OP > 100% luu nguyen); dot bien: tact 0 la that, /60 -> *60, JOIN theo po_no / bo nha may
(nhan dong), bo quet khong PO khoi no_tact, luu op_pct -> SAI.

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
_flat = re.sub(r"\s+", " ", _code)
# B08b: JOIN duy nhat la luot quet -> lenh (lay tact) theo khoa po_id + nha may cua PO tren luot
check("(s) core_98 chi mot LEFT JOIN quet -> lenh theo po_id + nha may, khong doc raw public.*, chi doc mes_core_new.fact_*",
      len(re.findall(r"\bjoin\b", _code)) == 1
      and "left join mes_core_new.fact_production_order o on o.po_id = s.po_id and o.factory = s.po_factory_code" in _flat
      and "public." not in _code
      and set(re.findall(r"from\s+(mes_core_new\.\w+)", _code)) == {
          "mes_core_new.fact_production_scan", "mes_core_new.fact_production_order", "mes_core_new.fact_defect",
          "mes_core_new.fact_loss_time", "mes_core_new.fact_stock_move", "mes_core_new.fact_line_work_minutes"})
check("(s) core_98 khong luu ty le (phep chia duy nhat: giay -> phut cua ideal_minutes), OEE lay lich process cuoi",
      _code.count("/") == 1 and "coalesce(sum(u.ideal_sec), 0) / 60 as ideal_minutes" in _flat
      and "fact_work_calendar" not in _code and "from mes_core_new.fact_line_work_minutes w" in _flat)
check("(s) B08b: tact_sec trong core_20 la so MES nguyen (i_tact_time), khong loc / doi dau",
      re.search(r"o\.i_tact_time\s+as tact_sec", open(os.path.join(bc.SQL_DIR, "core_20_production.sql"),
                                                       encoding="utf-8").read().lower()) is not None
      and bc.EXPECTED_TYPES.get("fact_production_order.tact_sec") == frozenset({"double precision", "numeric"}))
_chk = bc._facts_daily_sums_sql("facts_daily_loss") + bc._facts_oee_sums_sql()
check("(s) --check tinh lai tu fact goc, khong doc core_98 / mes_core_new",
      "core_98" not in _chk and "mes_core_new" not in _chk and "mes_core.fact_line_work_minutes" in _chk
      and "fact_work_calendar" not in _chk
      and not {"load_sql", "SQL_DIR", "sql_files"} & set(bc._check_facts_daily.__code__.co_names))
check("(s) B08b: --check tinh lai tu so OP tu fact_production_order gom theo (nha may, po_id), khong noi theo po_no",
      "fact_production_order group by factory, po_id" in _chk.lower() and "po_no" not in bc._facts_oee_sums_sql())
check("(s) khoa / cot so cua tung bang", bc.FACTS_DAILY["facts_daily_loss"][3] == ("scope", "is_valid")
      and bc.FACTS_DAILY["facts_daily_defect"][3] == ("level", "input_type")
      and bc.FACTS_DAILY["facts_daily_move"][3] == ("kind",)
      and bc.FACTS_OEE_COLS == ("work_minutes", "line_loss_minutes", "out_qty", "defect_qty_manual", "fixed_shifts",
                                "overlap", "night_scan_no_calendar", "ideal_minutes", "no_tact_qty"))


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


def seed_tact(E):
    """B08b: line 3 rieng (them SAU (a)/(b) nen so cua line 1/2 o (a) khong doi). Tact cua lenh: 30 / 0 / -5 / NULL /
    0.001 / 45 / 3600, hai lenh trung so PO30 (so lenh khong duy nhat)."""
    ins = E.ins
    ins("t_md_line", line_id=3, part_id=1, i_code="L03", i_name="l3", i_state="RUNNING")
    ins("t_md_process", process_id=30, line_id=3, i_code="R1", name="r1", final_yn="Y", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=300, process_id=30, i_code="W3", i_name="w3", i_state="RUNNING")
    for pid, no, tact in ((510, "PO30", 30), (511, "PO31", 0), (512, "PO32", -5), (513, "PO33", None),
                          (514, "PO34", 0.001), (515, "PO35", 45), (516, "PO36", 3600), (517, "PO30", 30), (518, "PO37", "NaN"),
                          (519, "PO38", "Infinity"), (520, "PO39", 1000)):
        # B09d4b: 520 DELETED (tact 1000) — khong co trong fact_production_order nen khong duoc vao tact_sum / mau
        ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no=no, line_id=3, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=10, i_actual_qty=0,
            i_state="DELETED" if pid == 520 else "RUNNING", i_tact_time=tact)
    s = lambda sid, po, q, d="2026-09-17", **kw: E.scan(sid, i_prod_order_id=po, workstation_id=300,  # noqa: E731
                                                          i_serial_qty=q, i_scan_date=d, i_scan_time=d + " 10:00", **kw)
    # L03 17/09: tact>0: 4x30 + 2x45 - 1x30 (qty am giu nguyen) + 2x3600 = 7380 s = 123 phut
    #            khong tact: tact 0 (3) + tact -5 (1) + tact NULL (2) + khong PO (5) + PO khong co (1) + PO nha may khac (6)
    #            + NaN (1) + Infinity (1) = 20
    s(7001, 510, 4)
    s(7002, 515, 2)
    s(7003, 511, 3)
    s(7004, 512, 1)
    s(7005, 513, 2)
    s(7006, None, 5)
    s(7007, 999, 1)
    s(7008, 510, 6, i_prod_order_factory_code="DJVN1")
    s(7009, 510, -1)
    s(7010, 516, 2)
    s(7014, 518, 1)                   # tact NaN: Postgres coi NaN > 0 -> phai chan, khong de ideal thanh NaN
    s(7015, 519, 1)                   # tact Infinity -> khong tact
    s(7011, 514, 7, "2026-09-18")     # tact rat nho: 0.007 s = 0.000117 phut (lam tron 6 so)
    s(7012, 510, 2, "2026-12-31")     # 60 s
    s(7013, 510, 3, "2027-01-01")     # 90 s: ranh gioi nam khong dong sang ngay khac
    # lich 60 phut L03 17/09 -> ideal 123 > 60: OP > 100% van luu nguyen tu so (khong cat)
    E.ins("t_md_work_calendar_summary", i_work_calendar_summary_id=3010, process_id=30, work_date="2026-09-17",
          i_shift_code="D001001", i_type="D045001", start_time="06:00", end_time="07:00", work_time=3600, rest_time=0,
          over_time=0, i_state="RUNNING")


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
            ("luu_ty_le", [("       coalesce(sum(u.no_tact_q), 0)  AS no_tact_qty\n",
                            "       coalesce(sum(u.no_tact_q), 0)  AS no_tact_qty,\n"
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

        # (t) B08b: tu so OP theo tact cua lenh
        blk("(t)")
        seed_tact(E)
        bc.build_db(db, "FAC01")
        e = bc.check_db(db, "FAC01")
        check("(t) --check sach khi co tact %s" % e, e == [])
        tact = q("SELECT string_agg(po_id || ':' || coalesce(tact_sec::text, 'NULL'), ',' ORDER BY po_id) "
                 "FROM mes_core.fact_production_order WHERE po_id BETWEEN 510 AND 519")[0]
        check("(t) tact_sec = i_tact_time nguyen so MES (0 / am / NULL giu) %s" % tact,
              tact == "510:30,511:0,512:-5,513:NULL,514:0.001,515:45,516:3600,517:30,518:NaN,519:Infinity")
        t3 = q("SELECT string_agg(concat_ws(':', date, coalesce(work_minutes::int::text, 'NULL'), "
               "round(ideal_minutes, 6), no_tact_qty::int, out_qty::int), ',' ORDER BY date) "
               "FROM mes_core.facts_daily_line_oee WHERE line_code = 'L03'")[0]
        # 17/09: OP > 100% (123 / 60) luu nguyen; 18/09 tact rat nho; 31/12 va 01/01 khong dong sang nhau
        check("(t) L03 ideal_minutes / no_tact_qty theo ngay %s" % t3,
              t3 == "2026-09-17:60:123.000000:20:27,2026-09-18:NULL:0.000117:0:7,2026-12-31:NULL:1.000000:0:2,"
                    "2027-01-01:NULL:1.500000:0:3")
        old = q("SELECT string_agg(line_code || ':' || date || ':' || round(ideal_minutes, 6) || ':' || no_tact_qty::int, ',' "
                "ORDER BY line_code, date) FROM mes_core.facts_daily_line_oee WHERE line_code IN ('L01', 'L02')")[0]
        check("(t) PO 500 khong tact -> L01/L02 ideal 0, toan bo san luong vao no_tact %s" % old,
              old == "L01:2026-09-16:0.000000:2,L01:2026-09-17:0.000000:8,L02:2026-09-17:0.000000:11")
        check("(t) out_qty = phan co tact + no_tact_qty (khong mat / khong dem hai lan)",
              q("SELECT count(*) FROM mes_core.facts_daily_line_oee o WHERE o.out_qty <> o.no_tact_qty + coalesce(("
                "SELECT sum(s.qty) FROM mes_core.fact_production_scan s JOIN mes_core.fact_production_order p "
                "ON p.po_id = s.po_id AND p.factory = s.po_factory_code WHERE p.tact_sec > 0 AND p.tact_sec < 'Infinity' "
                "AND s.line_id IS NOT DISTINCT FROM o.line_id AND s.date IS NOT DISTINCT FROM o.date), 0)") == ["0"])
        # B09d4b: tu / mau avgTactTime. L03 17/09 co tact: 30 + 0.001 + 45 + 3600 + 30 (5 lenh); 0 / -5 / NULL / NaN /
        # Infinity khong vao ca tu lan mau; 520 DELETED khong vao. L01 (PO 500 khong tact) -> 0 / 0, khong NULL.
        tp = q("SELECT string_agg(concat_ws(':', coalesce(line_code, 'NULL'), po_count, tact_sum, tact_po_count), ',' "
               "ORDER BY line_code NULLS LAST) FROM mes_core.facts_daily_po")[0]
        check("(t) B09d4b facts_daily_po tact_sum / tact_po_count chi lenh co tact %s" % tp,
              tp == "L01:1:0:0,L03:10:3705.001:5,NULL:1:0:0")

        def poke(name, sql, want="facts_daily_line_oee lech tong fact goc"):
            lr.psql(sql, db)
            e = fd_errs(db, "FAC01")
            check("(t) sua tay %s -> SAI %s" % (name, e), any(want in x for x in e))
            bc.build_db(db, "FAC01")
        poke("tact_po_count + 1", "UPDATE mes_core.facts_daily_po SET tact_po_count = tact_po_count + 1 "
                                  "WHERE line_code = 'L03'", "facts_daily_po lech tong fact goc")
        poke("tact_sum + 0.000001", "UPDATE mes_core.facts_daily_po SET tact_sum = tact_sum + 0.000001 "
                                    "WHERE line_code = 'L03'", "facts_daily_po lech tong fact goc")
        poke("ideal_minutes + 0.000001", "UPDATE mes_core.facts_daily_line_oee SET ideal_minutes = ideal_minutes + "
                                         "0.000001 WHERE line_code = 'L03' AND date = '2026-09-18'")
        poke("no_tact_qty doi 31/12 <-> 01/01", "UPDATE mes_core.facts_daily_line_oee SET no_tact_qty = 1 "
                                                "WHERE line_code = 'L03' AND date = '2026-12-31'")
        tmuts = [
            ("tact_0_la_that", [("o.tact_sec > 0", "o.tact_sec >= 0")], "facts_daily_line_oee lech tong fact goc"),
            ("nan_la_tact", [(" AND o.tact_sec < 'Infinity'", "")], "facts_daily_line_oee lech tong fact goc"),
            ("giay_nhan_60", [("coalesce(sum(u.ideal_sec), 0) / 60", "coalesce(sum(u.ideal_sec), 0) * 60")],
             "facts_daily_line_oee lech tong fact goc"),
            ("join_po_no_nhan_dong", [("ON o.po_id = s.po_id AND o.factory = s.po_factory_code",
                                       "ON o.po_no = s.po_no")], "facts_daily_line_oee lech tong fact goc"),
            ("join_bo_nha_may", [("ON o.po_id = s.po_id AND o.factory = s.po_factory_code", "ON o.po_id = s.po_id")],
             "facts_daily_line_oee lech tong fact goc"),
            ("bo_quet_khong_po", [("CASE WHEN o.tact_sec > 0 AND o.tact_sec < 'Infinity' THEN NULL ELSE s.qty END",
                                   "CASE WHEN (o.tact_sec > 0 AND o.tact_sec < 'Infinity') OR o.po_id IS NULL THEN NULL "
                                   "ELSE s.qty END")],
             "facts_daily_line_oee lech tong fact goc"),
            ("luu_op_pct", [("       coalesce(sum(u.no_tact_q), 0)  AS no_tact_qty\n",
                             "       coalesce(sum(u.no_tact_q), 0)  AS no_tact_qty,\n"
                             "       coalesce(sum(u.ideal_sec), 0) / 60 / nullif(sum(u.work_min) - coalesce(sum(u.loss_min), "
                             "0), 0) AS op_pct\n")], "facts_daily_line_oee co cot ngoai khoa"),
            # B09d4b: luu trung binh thay tu so; mau dem ca lenh khong tact; tu so cong ca 0 / am / NaN / Infinity
            ("po_tact_chia_po_count", [("'Infinity'), 0) AS tact_sum", "'Infinity'), 0) / count(*) AS tact_sum")],
             "facts_daily_po lech tong fact goc"),
            ("po_mau_bo_filter", [("count(*) FILTER (WHERE o.tact_sec > 0 AND o.tact_sec < 'Infinity') AS tact_po_count",
                                   "count(*) AS tact_po_count")], "facts_daily_po lech tong fact goc"),
            ("po_tu_bo_filter", [("coalesce(sum(o.tact_sec::numeric) FILTER (WHERE o.tact_sec > 0 AND o.tact_sec < "
                                  "'Infinity'), 0) AS tact_sum",
                                  "coalesce(sum(CASE WHEN o.tact_sec < 'Infinity' THEN o.tact_sec::numeric END), 0) "
                                  "AS tact_sum")], "facts_daily_po lech tong fact goc"),
            ("po_luu_avg_tact", [("'Infinity') AS tact_po_count",
                                  "'Infinity') AS tact_po_count,\n       avg(o.tact_sec) AS avg_tact")],
             "facts_daily_po co cot ngoai khoa"),
        ]
        for name, pairs, want in tmuts:
            blk("(t)")
            bc.build_db(db, "FAC01", sql_dir=sql_dir(tmp, "t_" + name, pairs))
            e = fd_errs(db, "FAC01")
            check("(t) %s -> SAI chua %r %s" % (name, want, e), any(want in x for x in e))
        bc.build_db(db, "FAC01")
        check("(t) dung lai ban that -> sach", fd_errs(db, "FAC01") == [])
        # B09d4b: kho cu chua dung lai (thieu tact_sum) -> --check bao thieu cot, khong vang loi psql
        lr.psql("ALTER TABLE mes_core.facts_daily_po DROP COLUMN tact_sum", db)
        try:
            e = bc.check_db(db, "FAC01")
            check("(t) B09d4b kho cu thieu tact_sum -> --check bao thieu cot %s" % e,
                  any("facts_daily_po thieu cot tact_sum" in x for x in e))
        except Exception as ex:  # noqa: BLE001
            check("(t) B09d4b kho cu thieu tact_sum -> --check khong vang loi %r" % (ex,), False)
        bc.build_db(db, "FAC01")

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
        # B09d4b: tact cua DJVN chi o kho DJVN (tact 20 vao, tact 0 khong vao mau)
        for pid, tact in ((901, 20), (902, 0)):
            ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="DJ%d" % pid, line_id=1, model_id=42,
                i_plan_date="2026-07-02", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=5, i_actual_qty=0,
                i_state="RUNNING", i_tact_time=tact)
        bc.build_db(DJ, "DJVN1")
        e = [x for x in bc.check_db(DJ, "DJVN1") if "facts_daily" in x]
        check("(f) DJVN --check facts_daily sach %s" % e, e == [])
        got = lr.psql("SELECT string_agg(date || ':' || qty::int, ',') FROM mes_core.facts_daily_output", DJ)
        check("(f) dong truoc moc 2026-06-01 khong vao bang gop %s" % got, got == ["2026-07-02:3"])
        got = lr.psql("SELECT string_agg(factory || ':' || po_count || ':' || tact_sum || ':' || tact_po_count, ',') "
                      "FROM mes_core.facts_daily_po", DJ)
        check("(f) B09d4b DJVN tact_sum / mau rieng nha may %s" % got, got == ["DJVN1:2:20:1"])
        got = q("SELECT string_agg(DISTINCT factory, ',') || ':' || sum(tact_po_count) FROM mes_core.facts_daily_po")
        check("(f) B09d4b kho FAC01 khong lan tact DJVN %s" % got, got == ["FAC01:5"])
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
