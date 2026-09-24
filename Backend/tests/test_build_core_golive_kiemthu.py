# -*- coding: utf-8 -*-
"""Ca kiem thu doc lap B03x (moc go-live DJVN cho fact su kien) — bo sung cho test_build_core_golive_hong.py:
ranh gioi ngay san xuat vs gio quet (ca dem qua nua dem 31/05 -> 01/06), defect_date vs defect_time lech ngay,
lich work_date rac (build phai hong ro rang, ban cu nguyen), rac tren dong DELETED (truoc B03x build duoc),
ranh gioi nam 31/12 -> 01/01, PO ke hoach NULL, hieu nang ANY(ARRAY) voi nhieu PO.

Chay:  python tests/test_build_core_golive_kiemthu.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Khong dung toi sun_dw / _data.
"""
import io
import logging
import os
import secrets
import subprocess
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("dat ", name[:160])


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

    def scan(sid, pid, date, ts):
        ins("t_production_scan", i_scan_id=sid, i_prod_order_id=pid, workstation_id=100, final_yn="Y",
            i_state="RUNNING", i_scan_date=date, i_scan_time=ts, scan_type="SERIAL", i_serial_qty=1,
            i_shift="D001001")

    # Ca dem: ngay san xuat 01/06 nhung quet luc 23:30 ngay 31/05 -> giu (va giu PO 601 ke hoach 05);
    # ngay san xuat 31/05 quet 00:30 ngay 01/06 -> bo (PO 602 chi co luot nay -> bo)
    po(601, "2026-05-20")
    po(602, "2026-05-20")
    po(603, None)          # ke hoach NULL, khong quet -> giu (di qua)
    po(604, "2026-06-01")  # ke hoach dung moc -> giu
    scan(7001, 601, "2026-06-01", "2026-05-31 23:30")
    scan(7002, 602, "2026-05-31", "2026-06-01 00:30")
    # Loi: defect_date la ngay san xuat, defect_time chi dung khi defect_date NULL
    for did, dd, dt in ((8001, "2026-06-01", "2026-05-31 23:30"), (8002, "2026-05-31", "2026-06-01 00:30"),
                        (8003, None, "2026-05-31 23:59:59"), (8004, None, "2026-06-01 00:00:00")):
        ins("t_process_defect", process_defect_id=did, workstation_id=100, defect_date=dd, defect_time=dt,
            shift="D001001", i_state="RUNNING")
    for lid, d in ((9001, "2026-05-31"), (9002, "2026-06-01"), (9003, "2026-12-31"), (9004, "2027-01-01")):
        ins("t_loss_time", loss_time_id=lid, loss_date=d, loss_start_time=d + " 08:00", loss_end_time=d + " 08:30",
            loss_time=1800, loss_type="D031001", shift="D001001", input_type="MANUAL", i_state="RUNNING")
    ins("t_md_work_calendar_summary", i_work_calendar_summary_id=9501, process_id=10, work_date="2026-06-01",
        i_shift_code="D001001", i_type="D045001", work_time=12600, rest_time=1800, over_time=0, i_state="RUNNING")


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    gl0 = dict(bc.GO_LIVE_MONTH)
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
        seed(dj, "DJVN1")
        seed(tm, "FAC01")
        ids = lambda db, t, col: lr.psql("SELECT coalesce(string_agg(%s::text, ',' ORDER BY %s), '') FROM mes_core.%s"  # noqa: E731
                                         % (col, col, t), db)[0]

        # (k1) ranh gioi ca dem: cat theo NGAY SAN XUAT (i_scan_date / defect_date), khong theo gio quet
        bc.build_db(dj, "DJVN1")
        check("(k1) scan: giu ngay SX 01/06 quet 23:30 31/05, bo ngay SX 31/05 quet 00:30 01/06: %s"
              % ids(dj, "fact_production_scan", "scan_id"), ids(dj, "fact_production_scan", "scan_id") == "7001")
        check("(k1) PO: giu 601 (quet ngay SX 01/06), 603 (NULL), 604 (01/06); bo 602: %s"
              % ids(dj, "fact_production_order", "po_id"), ids(dj, "fact_production_order", "po_id") == "601,603,604")
        check("(k1) scan 7001 noi duoc PO", lr.psql("SELECT coalesce(po_no,'-') FROM mes_core.fact_production_scan "
                                                   "WHERE scan_id = 7001", dj) == ["PO601"])
        check("(k1) loi: giu 8001 (date 01/06, time 31/05), 8004; bo 8002 (date 31/05, time 01/06), 8003: %s"
              % ids(dj, "fact_defect", "src_id"), ids(dj, "fact_defect", "src_id") == "8001,8004")
        st = {}
        e = bc.check_db(dj, "DJVN1", st)
        check("(k1) --check DJVN khong loi dem/moc %s" % e, not [x for x in e if "!=" in x or "moc" in x])
        check("(k1) --check dem PO giu nho quet = 1: %s" % st.get("po_kept_by_scan"), st.get("po_kept_by_scan") == 1)
        check("(k1) PO ke hoach NULL -> plan_date NULL trong core (di qua, khong mat)",
              lr.psql("SELECT count(*) FROM mes_core.fact_production_order WHERE plan_date IS NULL", dj) == ["1"])

        # (k2) ranh gioi nam: moc 2027-01 -> 31/12 bo, 01/01 giu (chuoi ngay so sanh dung kieu date, khong so chuoi)
        bc.GO_LIVE_MONTH["DJVN1"] = "2027-01"
        bc.build_db(dj, "DJVN1")
        check("(k2) moc 2027-01: dung may giu 01/01/2027, bo 31/12/2026: %s" % ids(dj, "fact_loss_time", "src_id"),
              ids(dj, "fact_loss_time", "src_id") == "9004")
        check("(k2) moc 2027-01: PO chi con 603 (NULL): %s" % ids(dj, "fact_production_order", "po_id"),
              ids(dj, "fact_production_order", "po_id") == "603")
        e = bc.check_db(dj, "DJVN1")
        check("(k2) --check moc 2027-01 khong loi dem/moc %s" % e, not [x for x in e if "!=" in x or "moc" in x])
        bc.GO_LIVE_MONTH.clear()
        bc.GO_LIVE_MONTH.update(gl0)
        bc.build_db(dj, "DJVN1")

        # (k3) lich work_date rac tren dong song -> build HONG ro rang (CoreError), mes_core cu nguyen
        for junk in ("abc", "", "2026-13-45"):
            insert(dj, "t_md_work_calendar_summary", "DJVN1", i_work_calendar_summary_id=9599, process_id=10,
                   work_date=junk, i_shift_code="D001001", i_type="D045001", work_time=1, rest_time=0, over_time=0,
                   i_state="RUNNING")
            try:
                bc.build_db(dj, "DJVN1")
                check("(k3) work_date rac %r phai CoreError" % junk, False)
            except bc.CoreError as ex:
                check("(k3) work_date rac %r -> CoreError neu ro loi ngay: %s" % (junk, str(ex)[-200:]),
                      "type date" in str(ex) or "out of range" in str(ex))
            check("(k3) mes_core cu nguyen sau build hong (%r)" % junk,
                  ids(dj, "fact_work_calendar", "src_id") == "9501"
                  and ids(dj, "fact_production_scan", "scan_id") == "7001")
            lr.psql("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id = 9599", dj)

        # (k4) rac tren dong DELETED: truoc B03x ::date chi o SELECT (sau WHERE) -> build duoc; B03x dua ::date
        # vao WHERE — phai van build duoc (thu tu AND khong duoc de cast chay truoc bo loc DELETED)
        insert(dj, "t_md_work_calendar_summary", "DJVN1", i_work_calendar_summary_id=9598, process_id=10,
               work_date="rac", i_shift_code="D001001", i_type="D045001", work_time=1, rest_time=0, over_time=0,
               i_state="DELETED")
        insert(dj, "t_loss_time", "DJVN1", loss_time_id=9098, loss_date="rac", loss_start_time="2026-06-01 08:00",
               loss_end_time="2026-06-01 08:30", loss_time=1800, loss_type="D031001", shift="D001001",
               input_type="MANUAL", i_state="DELETED")
        insert(dj, "t_production_scan", "DJVN1", i_scan_id=7098, i_prod_order_id=601, workstation_id=100, final_yn="N",
               i_state="RUNNING", i_scan_date="rac", i_scan_time="2026-06-01 10:00", scan_type="SERIAL",
               i_serial_qty=1, i_shift="D001001")
        for d in (dj, tm):
            try:
                bc.build_db(d, "DJVN1" if d == dj else "FAC01")
                ok = True
            except bc.CoreError as ex:
                ok = False
                print("  ", str(ex)[:300])
            check("(k4) %s: ngay rac chi o dong DELETED / quet khong cuoi -> van build duoc" % d, ok)
            if d == dj:
                e = bc.check_db(dj, "DJVN1")
                check("(k4) --check DJVN voi rac tren dong DELETED khong vo %s" % e,
                      not [x for x in e if "!=" in x or "moc" in x])
        # (k5) hieu nang ANY(ARRAY): 20.000 PO ke hoach 05, moi PO 1 luot quet 06 -> build + --check nhanh
        lr.psql("INSERT INTO public.t_md_production_order SELECT (jsonb_populate_record(NULL::public.t_md_production_order, "
                "to_jsonb(o) || jsonb_build_object('i_prod_order_id', g, 'i_prod_order_no', 'PO' || g))).* "
                "FROM public.t_md_production_order o, generate_series(100000, 119999) g WHERE o.i_prod_order_id = 602", dj)
        lr.psql("INSERT INTO public.t_production_scan SELECT (jsonb_populate_record(NULL::public.t_production_scan, "
                "to_jsonb(s) || jsonb_build_object('i_scan_id', g + 500000, 'i_prod_order_id', g, 'i_scan_date', "
                "CASE WHEN g % 2 = 0 THEN '2026-06-02' ELSE '2026-05-30' END))).* "
                "FROM public.t_production_scan s, generate_series(100000, 119999) g WHERE s.i_scan_id = 7001", dj)
        t0 = time.time()
        bc.build_db(dj, "DJVN1")
        tb = time.time() - t0
        t0 = time.time()
        st = {}
        e = bc.check_db(dj, "DJVN1", st)
        tc = time.time() - t0
        n = lr.psql("SELECT count(*) FROM mes_core.fact_production_order WHERE po_id >= 100000", dj)
        check("(k5) 20.000 PO: giu dung 10.000 PO co quet 06: %s" % n, n == ["10000"])
        check("(k5) --check khong loi %s" % e, not [x for x in e if "!=" in x or "moc" in x])
        check("(k5) po_kept_by_scan = 10.001: %s" % st.get("po_kept_by_scan"), st.get("po_kept_by_scan") == 10001)
        check("(k5) build %.1fs, check %.1fs < 60s" % (tb, tc), tb < 60 and tc < 60)
    finally:
        bc.GO_LIVE_MONTH.clear()
        bc.GO_LIVE_MONTH.update(gl0)
        sh(["docker", "rm", "-f", "-v", cname])
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


main()
print("DAT — 0 loi" if fails == 0 else "CO LOI — %d loi" % fails)
sys.exit(1 if fails else 0)
