# -*- coding: utf-8 -*-
"""Kiem thu doc lap B03z (sun-tester, 22/09): tinh DOC LAP that cua --check.

Moi ca lam hong DUNG mot phia (core sua tay, hoac bo loc/SQL cua lan dung bi dot bien nhung --check dem
bang CUNG bo loc do) va doi --check phai SAI nho phep kiem khong dung chung bo loc voi build:
  - sua tay core: doi don vi da suy, xoa PO giu-vi-quet, xoa ton thang 06 DJVN, doi src_rows / closing_qty /
    location giua hai nhom (tong theo thang khong doi)
  - dot bien build (ca build lan --check cung thay): stock_filter cat 2026-07, go_live_cond bo nhanh NULL,
    bo luat giu PO co quet, luat giu PO nhan ca quet khong cuoi, core_70 bo loc uom DELETED, bo coalesce khoa
    gia cong, gia cong giu dong ghi TRUOC
  - bien: material_code/noi NULL, bang ton trong, TMS khong moc, quet cua nha may khac.

Chay:  python tests/test_build_core_b03z_kiemthu.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw / _data; file SQL that khong bi sua (dot bien tren ban sao trong mkdtemp).
"""
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")
INDEP = "lech phep tinh lai doc lap"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("dat ", name[:170])


def sh(args, **kw):
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


_COLS = {}


def insert(db, table, factory, **vals):
    key = (db, table)
    if key not in _COLS:
        _COLS[key] = lr.psql("SELECT column_name || '|' || data_type || '|' || is_nullable FROM "
                             "information_schema.columns WHERE table_schema='public' AND table_name=%s "
                             "ORDER BY ordinal_position" % lr._lit(table), db)
    names, values = [], []
    for row in _COLS[key]:
        c, typ, nullable = row.split("|")
        if c in vals:
            v = vals[c]
            v = "NULL" if v is None else (lr._lit(v) if isinstance(v, str) else str(v))
        elif c == "i_factory_code" or c.endswith("factory_code"):
            v = lr._lit(factory)
        elif nullable == "YES":
            continue
        elif typ in ("character varying", "text"):
            v = "'x'"
        elif typ.startswith("timestamp"):
            v = "now()"
        elif typ == "boolean":
            v = "false"
        else:
            v = "0"
        names.append(c)
        values.append(v)
    lr.psql("INSERT INTO public.%s (%s) VALUES (%s)" % (lr._q(table), ", ".join(names), ", ".join(values)), db)


def seed(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
    ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
    ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
    ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")

    def po(pid, plan):
        ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42,
            i_plan_date=plan, i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_actual_qty=7,
            i_state="RUNNING")

    def scan(sid, pid, date, **kw):
        base = dict(i_scan_id=sid, i_prod_order_id=pid, workstation_id=100, final_yn="Y", i_state="RUNNING",
                    i_scan_date=date, i_scan_time=date + " 10:00", scan_type="SERIAL", i_serial_qty=1,
                    i_shift="D001001")
        base.update(kw)
        ins("t_production_scan", **base)

    po(601, "2026-05-20")   # ke hoach 05, quet 06 -> giu vi quet
    po(602, "2026-05-20")   # ke hoach 05, chi quet 05 -> bo
    po(603, None)           # ke hoach NULL -> di qua
    po(604, "2026-06-01")   # dung moc -> giu
    po(605, "2026-05-25")   # chi co quet KHONG cuoi (final_yn N) thang 06 -> bo
    po(606, "2026-05-26")   # quet 06 nhung ma nha may cua PO tren luot quet khac (FAC01) -> bo
    po(607, "2025-12-31")   # ranh gioi nam: ke hoach 31/12/2025, quet 01/01/2027 -> giu
    scan(7001, 601, "2026-06-02")
    scan(7002, 602, "2026-05-30")
    scan(7003, 605, "2026-06-03", final_yn="N")
    scan(7004, 606, "2026-06-04", i_prod_order_factory_code="FAC01")
    scan(7005, 607, "2027-01-01")
    for lid, d in ((9001, "2026-05-31"), (9002, "2026-06-01"), (9003, "2026-12-31"), (9004, "2027-01-01")):
        ins("t_loss_time", loss_time_id=lid, loss_date=d, loss_start_time=d + " 08:00", loss_end_time=d + " 08:30",
            loss_time=1800, loss_type="D031001", shift="D001001", input_type="MANUAL", i_state="RUNNING")


def seed_stock(db, fac):
    wh, ln, sp, mt = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier", "maintenance"))

    def s(tbl, sid, **kw):
        base = {tbl[2:] + "_id": sid, "month": "2026-08", "material_id": "40", "material_code": "M1",
                "material_desc": "m1", "unit_id": "EA", "closing_qty": 1, "current_qty": 777, "i_state": "RUNNING"}
        base.update(kw)
        insert(db, tbl, fac, **base)
    uom = lambda uid, code, st="RUNNING": insert(db, "t_md_uom", fac, i_uom_id=uid, i_code=code,  # noqa: E731
                                                 i_name=code, i_state=st)
    mm = lambda mid, code, unit: insert(db, "t_md_material_master", fac, i_material_master_id=mid,  # noqa: E731
                                        i_code=code, i_name=code, i_main_unit=unit, i_state="RUNNING")
    # kho: thang 05 (bi moc), 06, 07 (hai vat tu cung thang de doi qua lai), 08
    s(wh, 1, stock="WH1", month="2026-05", closing_qty=50)
    s(wh, 2, stock="WH1", month="2026-06", closing_qty=6)
    s(wh, 3, stock="WH1", month="2026-06", material_code="M2", closing_qty=16)
    s(wh, 4, stock="WH1", month="2026-07", closing_qty=7)
    s(wh, 5, stock="WH2", month="2026-07", closing_qty=17)
    s(wh, 6, stock="WH1", closing_qty=8)
    # noi NULL: EXCEPT phai coi NULL = NULL (khong bao lech gia). material_code NULL la loi co chu dich cua
    # --check (NOT NULL) nen khong dung o day
    s(wh, 7, stock=None, material_code="M3", closing_qty=3)
    # line: C1 rong -> danh muc PCS; CX danh muc tro uom DELETED -> rong; L1/L2 hai nhom cung thang
    uom(11, "PCS")
    uom(12, "BOX", "DELETED")
    mm(501, "C1", 11)
    mm(502, "CX", 12)
    s(ln, 100, line="L1", material_code="C1", unit_id="", closing_qty=2)
    s(ln, 101, line="L2", material_code="CX", unit_id="", closing_qty=3)
    s(ln, 102, line="L1", material_code="M1", unit_id="EA", closing_qty=4)
    # gia cong: lo NULL (ghi truoc, 1) va lo '' (ghi sau, 2) cung khoa -> mot dong, qty 2
    s(sp, 200, supplier="P1", material_code="S1", lot_no=None, i_dte_log_i="2026-09-01 10:00", closing_qty=1)
    s(sp, 201, supplier="P1", material_code="S1", lot_no="", i_dte_log_i="2026-09-02 10:00", closing_qty=2)
    s(mt, 300, stock="MT1", material_code="T1", closing_qty=9)


def stock_errs(db, fac, stats=None):
    return [e for e in bc.check_db(db, fac, stats) if "stock" in e]


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b03z_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    real_sf, real_glc = bc.stock_filter, bc.go_live_cond
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        # B03f2c: initdb khoi dong lai server -> cho N lan SELECT 1 lien tiep, khong tin mot lan pg_isready
        from _fact_base import wait_container
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return  # finally van don container
        time.sleep(2)
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        dj, tm = "raw_djvn_20260918", "raw_tms_20260918"
        for db in (dj, tm):
            lr.psql("CREATE DATABASE %s" % db)
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                    "-f", "-"], input=schema, stdin=None)
            check("nap fixture %s: %s" % (db, r.stderr.strip()[-300:]), r.returncode == 0)
        q = lambda s, db=dj: lr.psql(s, db)  # noqa: E731
        indep = lambda e: [x for x in e if INDEP in x]  # noqa: E731

        # (z0) bang ton trong + khong fact: phep doc lap 0/0, khong loi gia
        bc.build_db(dj, "DJVN1")
        st = {}
        e = stock_errs(dj, "DJVN1", st)
        check("(z0) bang trong -> stock_key_diff 0/0, khong loi ton %s %s" % (st.get("stock_key_diff"), e),
              st.get("stock_key_diff") == (0, 0) and e == [])

        seed(dj, "DJVN1")
        seed_stock(dj, "DJVN1")
        bc.build_db(dj, "DJVN1")
        st = {}
        e = bc.check_db(dj, "DJVN1", st)
        pos = q("SELECT string_agg(po_id::text, ',' ORDER BY po_id) FROM mes_core.fact_production_order")[0]
        check("(z1) co ban DJVN: --check sach %s" % e, e == [])
        check("(z1) PO giu 601,603,604,607 (bo 602 quet 05, 605 quet khong cuoi, 606 quet nha may khac) %s" % pos,
              pos == "601,603,604,607")
        check("(z1) stock_key_diff 0/0 voi noi NULL %s" % (st.get("stock_key_diff"),),
              st.get("stock_key_diff") == (0, 0))
        check("(z1) po_plan_null_kept = 1 (603) %s" % st.get("po_plan_null_kept"), st.get("po_plan_null_kept") == 1)
        got = q("SELECT string_agg(material_code || ':' || unit || ':' || unit_filled, ',' ORDER BY material_code) "
                "FROM mes_core.fact_stock_month WHERE scope='line' AND unit_filled OR material_code='CX'")[0]
        check("(z1) C1 suy PCS tu danh muc, CX (uom DELETED) de rong %s" % got, got == "C1:PCS:true,CX::false")
        got = q("SELECT src_rows || ':' || closing_qty FROM mes_core.fact_stock_month WHERE scope='supplier'")
        check("(z1) gia cong lo NULL/'' khu -> 1 dong qty 2 %s" % got, got == ["1:2"])

        # ---------------------------------------------------------------- (z2) SUA TAY CORE
        def hand(label, sql, want_indep=True, want=None):
            q(sql)
            e = bc.check_db(dj, "DJVN1")
            if want_indep:
                check("(z2) %s -> phep doc lap ton SAI %s" % (label, e), len(indep(e)) == 1)
            if want:
                check("(z2) %s -> --check bat %r %s" % (label, want, e), any(want in x for x in e))
            bc.build_db(dj, "DJVN1")
        hand("doi don vi da suy C1 PCS -> EA",
             "UPDATE mes_core.fact_stock_month SET unit='EA' WHERE scope='line' AND material_code='C1'")
        hand("xoa ton thang 2026-06 DJVN", "DELETE FROM mes_core.fact_stock_month WHERE month='2026-06'")
        hand("doi src_rows giua hai nhom kho 2026-07 (tong khong doi)",
             "UPDATE mes_core.fact_stock_month SET src_rows = CASE location WHEN 'WH1' THEN 2 ELSE 0 END "
             "WHERE scope='warehouse' AND month='2026-07'")
        hand("doi closing_qty +5/-5 giua hai nhom kho 2026-07 (tong khong doi)",
             "UPDATE mes_core.fact_stock_month SET closing_qty = closing_qty + CASE location WHEN 'WH1' THEN 5 ELSE -5 END "
             "WHERE scope='warehouse' AND month='2026-07'")
        hand("doi cho location WH1<->WH2 thang 2026-07 (so khoa, tong khong doi)",
             "UPDATE mes_core.fact_stock_month SET location = CASE location WHEN 'WH1' THEN 'WH2' ELSE 'WH1' END "
             "WHERE scope='warehouse' AND month='2026-07'")
        hand("doi material_code M1<->M2 thang 2026-06",
             "UPDATE mes_core.fact_stock_month SET material_code = CASE material_code WHEN 'M1' THEN 'M2' ELSE 'M1' END "
             "WHERE scope='warehouse' AND month='2026-06'")
        hand("xoa PO 601 (giu vi quet)", "DELETE FROM mes_core.fact_production_order WHERE po_id=601",
             want_indep=False, want="thieu 1 PO phai giu theo moc go-live")
        hand("xoa PO 607 (ke hoach 31/12/2025, quet 01/01/2027)",
             "DELETE FROM mes_core.fact_production_order WHERE po_id=607", want_indep=False, want="po_id 607")
        hand("chen PO 605 (chi quet khong cuoi)",
             "INSERT INTO mes_core.fact_production_order (factory, po_id) VALUES ('DJVN1', 605)",
             want_indep=False, want="thua 1 PO")
        hand("doi po_id 601 -> 606 (so dong khong doi)",
             "UPDATE mes_core.fact_production_order SET po_id=606 WHERE po_id=601", want_indep=False, want="po_id 601")
        e = bc.check_db(dj, "DJVN1")
        check("(z2) sau sua tay -> dung lai sach %s" % e, e == [])

        # ---------------------------------------------------------------- (z3) DOT BIEN BO LOC (build + check cung thay)
        def mutate_py(label, patch, want, independent_only=True):
            patch(True)
            try:
                try:
                    bc.build_db(dj, "DJVN1")
                    e = bc.check_db(dj, "DJVN1")
                except bc.CoreError as ex:
                    e = ["DUNG LOI: %s" % ex]
            finally:
                patch(False)
            if independent_only:
                check("(z3) %s -> dem dong theo cung bo loc van khop (khong co '!=') %s" % (label, e),
                      not [x for x in e if "!=" in x])
            check("(z3) %s -> --check SAI (%r) %s" % (label, want, e), any(want in x for x in e))
            bc.build_db(dj, "DJVN1")

        def p_stock07(on):
            bc.stock_filter = (lambda f: real_sf(f).replace("'2026-06'", "'2026-07'")) if on else real_sf
        mutate_py("stock_filter cat 2026-07", p_stock07, INDEP)

        def p_nonull(on):
            bc.go_live_cond = ((lambda f, x, keep="": real_glc(f, x, keep).replace("%s IS NULL OR " % x, "", 1))
                               if on else real_glc)
        mutate_py("go_live_cond bo nhanh NULL (PO 603 ke hoach NULL bi loai)", p_nonull, "po_id 603")

        # (z3b) cung dot bien, nhung dong ngay NULL o fact KHONG phai PO (kiem nhap kho, inspection_time NULL:
        # TMS that co 1 dong, --check chi WARNING). Build va dem raw dung chung bo loc -> khop; phep "cat thua"
        # dem dong bi loai bang `base AND NOT (moc)` -> NOT(NULL >= moc) = NULL -> dong khong duoc dem, <NULL>
        # khong bao gio hien -> dong bi mat AM THAM. --check phai SAI.
        insert(dj, "t_inspection_gr_result", "DJVN1", inspection_id=6100, inspection_time=None, qty=10, sample_qty=2,
               ng_qty=0, qc_result="D024002", i_state="RUNNING")
        # B03f2b-2: lan kiem phai ra vat tu (material_code NOT NULL), neu khong --check SAI vi ly do khac
        insert(dj, "t_md_good_receipt_plan", "DJVN1", i_gr_plan_id=6900, gr_no="GR6900", material_id=40,
               i_state="RUNNING")
        insert(dj, "t_inspection_gr_plan_result", "DJVN1", inspection_id=6100, i_gr_plan_id=6900)
        bc.build_db(dj, "DJVN1")
        n_insp = q("SELECT count(*) FROM mes_core.fact_inspection WHERE date IS NULL")
        check("(z3b) kiem nhap kho ngay NULL di qua moc (bo loc that) %s" % n_insp, n_insp == ["1"])
        p_nonull(True)
        try:
            bc.build_db(dj, "DJVN1")
            n_insp = q("SELECT count(*) FROM mes_core.fact_inspection WHERE date IS NULL")
            e = bc.check_db(dj, "DJVN1")
        finally:
            p_nonull(False)
        check("(z3b) dot bien bo nhanh NULL -> dong kiem ngay NULL bi loai khoi core (%s dong con lai)" % n_insp,
              n_insp == ["0"])
        check("(z3b) dot bien bo nhanh NULL -> --check phai bat dong kiem ngay NULL bi loai %s" % e,
              any("fact_inspection" in x for x in e))
        q("DELETE FROM public.t_inspection_gr_result WHERE inspection_id=6100")
        bc.build_db(dj, "DJVN1")

        def p_nokeep(on):
            bc.go_live_cond = (lambda f, x, keep="": real_glc(f, x, "")) if on else real_glc
        mutate_py("bo luat giu PO co quet tu moc", p_nokeep, "po_id 601,607")

        def p_nonfinal(on):
            bc.go_live_cond = ((lambda f, x, keep="": real_glc(f, x, keep.replace("s.final_yn = 'Y'", "true")))
                               if on else real_glc)
        mutate_py("luat giu PO nhan ca quet khong cuoi", p_nonfinal, "thua 1 PO ma moc go-live 2026-06-01 phai loai "
                                                                      "— vd po_id 605")

        def p_anyfac(on):
            bc.go_live_cond = ((lambda f, x, keep="": real_glc(f, x, keep.replace("s.i_prod_order_factory_code = 'DJVN1'",
                                                                                   "true")))
                               if on else real_glc)
        mutate_py("luat giu PO bo dieu kien nha may cua luot quet", p_anyfac, "po_id 606")

        # ---------------------------------------------------------------- (z4) DOT BIEN core_70 (ban sao trong tmp)
        def mutate_sql(name, pairs, want):
            d = os.path.join(tmp, "sql_" + name)
            os.makedirs(d)
            for f in bc.sql_files():
                shutil.copy(f, d)
            p = os.path.join(d, "core_70_stock.sql")
            with open(p, encoding="utf-8") as fh:
                s = fh.read()
            for a, b in pairs:
                check("(z4) %s: tim thay %r" % (name, a), a in s)
                s = s.replace(a, b)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(s)
            try:
                bc.build_db(dj, "DJVN1", sql_dir=d)
                e = stock_errs(dj, "DJVN1")
            except bc.CoreError as ex:
                e = ["DUNG LOI: %s" % ex]
            check("(z4) dot bien %s -> phep doc lap bat %s" % (name, e), len(indep(e)) == 1)
            if want:
                check("(z4) dot bien %s -> %r %s" % (name, want, e), any(want in x for x in e))
            bc.build_db(dj, "DJVN1")
        mutate_sql("bo_loc_uom_deleted", [("AND u.i_state <> 'DELETED' ", "")], "CX:L2:BOX")
        mutate_sql("bo_coalesce_lo", [("coalesce(trim(k.lot_no), '')", "trim(k.lot_no)")], "supplier:2026-08:S1:P1:EA:2:3")
        mutate_sql("gia_cong_giu_dong_truoc", [("ORDER BY k.i_dte_log_i DESC", "ORDER BY k.i_dte_log_i ASC")],
                   "supplier:2026-08:S1:P1:EA:1:1")
        e = bc.check_db(dj, "DJVN1")
        check("(z4) sau dot bien -> dung lai sach %s" % e, e == [])

        # ---------------------------------------------------------------- (z5) TMS khong moc
        seed(tm, "FAC01")
        seed_stock(tm, "FAC01")
        bc.build_db(tm, "FAC01")
        st = {}
        e = bc.check_db(tm, "FAC01", st)
        check("(z5) TMS sach, khong kiem PO go-live, stock_key_diff 0/0 %s %s" % (e, st.get("stock_key_diff")),
              e == [] and st.get("po_plan_null_kept") is None and st.get("stock_key_diff") == (0, 0))
        n05 = q("SELECT count(*) FROM mes_core.fact_stock_month WHERE month='2026-05'", tm)
        check("(z5) TMS giu ton thang 05 %s" % n05, n05 == ["1"])
        q("DELETE FROM mes_core.fact_stock_month WHERE month='2026-05'", tm)
        e = stock_errs(tm, "FAC01")
        check("(z5) TMS xoa ton 05 -> doc lap SAI %s" % e, len(indep(e)) == 1)
    finally:
        bc.stock_filter, bc.go_live_cond = real_sf, real_glc
        sh(["docker", "rm", "-f", "-v", cname])
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
