# -*- coding: utf-8 -*-
"""Ca hong cua moc go-live DJVN cho moi fact su kien (B03x): ranh gioi 2026-05-31 / 2026-06-01, ngay NULL
khong mat am tham, luat giu PO (phuong an B, chu san pham 21/09), TMS cung ngay giu nguyen, --check dem
dong bi loai va bat core con dong truoc moc.

Chay:  python tests/test_build_core_golive_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Schema nho (fixture
raw_dim_schema.sql, vai dong moi bang) de khong keo dai bo fact_hong.
Khong dung toi sun_dw, sun_postgres hay _data.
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


n_checks = 0  # so check() thuc chay, in o dong cuoi (B03z: doi chieu khi tach/doi bo, khong mat ca)


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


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


def seed(db, fac, djvn):
    """Cung mot bo dong cho hai nha may; `djvn` them cac ca chi co nghia khi co moc."""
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
                    i_scan_date=date, i_scan_time="2026-06-01 10:00", scan_type="SERIAL", i_serial_qty=1,
                    i_shift="D001001")
        base.update(kw)
        ins("t_production_scan", **base)

    # PO501 ke hoach 27/05, quet that 01/06 (nhu PO00000248) -> giu; PO502 ke hoach 07/05 chi quet 31/05 -> bo
    po(501, "2026-05-27")
    po(502, "2026-05-07")
    scan(1001, 501, "2026-06-01")
    scan(1002, 502, "2026-05-31")
    scan(1007, 501, "2026-05-31")
    ins("t_part_defect", part_defect_id=3001, line_id=1, process_id=10, workstation_id=100, material_id=40,
        defect_qty=1, defect_date="2026-05-31", shift="D001001", i_state="RUNNING")
    ins("t_process_defect", process_defect_id=2001, workstation_id=100, defect_date="2026-05-31", shift="D001001",
        i_state="RUNNING")

    def lo(lid, date):
        ins("t_loss_time", loss_time_id=lid, loss_date=date, loss_start_time=date + " 08:00",
            loss_end_time=date + " 08:30", loss_time=1800, loss_type="D031001", shift="D001001",
            input_type="MANUAL", i_state="RUNNING")

    def cal(cid, date):
        ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid, process_id=10, work_date=date,
            i_shift_code="D001001", i_type="D045001", work_time=12600, rest_time=1800, over_time=0, i_state="RUNNING")

    # B03f2b-2: moi lan kiem phai ra vat tu (material_code NOT NULL) -> dong ke hoach 6900 (M1)
    ins("t_md_good_receipt_plan", i_gr_plan_id=6900, gr_no="GR6900", material_id=40, i_state="RUNNING")

    def insp(iid, ts):
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time=ts, qty=10, sample_qty=2, ng_qty=0,
            qc_result="D024002", i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=6900)
    lo(4001, "2026-05-31")
    cal(5001, "2026-05-31")
    # B40b vong 2: inspection_time la UTC, moc cat theo ngay VN -> 31/05 16:59:59 UTC = 31/05 23:59:59 VN (truoc moc)
    insp(6001, "2026-05-31 16:59:59")
    if not djvn:
        return
    # PO khac: 503 quet sau moc nhung khong phai quet cuoi, 506 quet sau moc DELETED, 507 quet sau moc tro khoa
    # nha may khac (core_20 khong noi duoc) -> ca ba bo; 504 ke hoach 01/06 giu; 505 ke hoach NULL giu
    for pid, plan in ((503, "2026-05-20"), (504, "2026-06-01"), (505, None), (506, "2026-05-10"), (507, "2026-05-15")):
        po(pid, plan)
    scan(1003, 503, "2026-06-02", final_yn="N")
    scan(1004, 504, "2026-06-01")
    scan(1005, 506, "2026-06-03", i_state="DELETED")
    scan(1006, 507, "2026-06-05", i_prod_order_factory_code="FAC01")
    ins("t_process_defect", process_defect_id=2002, workstation_id=100, defect_date="2026-06-01", shift="D001001",
        i_state="RUNNING")
    ins("t_part_defect", part_defect_id=3002, line_id=1, process_id=10, workstation_id=100, material_id=40,
        defect_qty=1, defect_date="2026-06-01", shift="D001001", i_state="RUNNING")
    # defect_date NULL chi co o t_process_defect (t_part_defect NOT NULL): ngay = defect_time, ca hai NULL -> giu
    for did, dt in ((2003, None), (2004, "2026-05-20 10:00"), (2005, "2026-06-02 01:00")):
        ins("t_process_defect", process_defect_id=did, workstation_id=100, defect_date=None, defect_time=dt,
            shift="D001001", i_state="RUNNING")
    lo(4002, "2026-06-01")
    cal(5002, "2026-06-01")
    # 31/05 17:00 UTC = 01/06 00:00 VN (giay dau tien sau moc)
    insp(6002, "2026-05-31 17:00:00")
    insp(6003, None)


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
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
        seed(dj, "DJVN1", True)
        seed(tm, "FAC01", False)
        ids = lambda db, t, col: lr.psql("SELECT coalesce(string_agg(%s::text, ',' ORDER BY %s), '') FROM mes_core.%s"  # noqa: E731
                                         % (col, col, t), db)[0]

        # (g1) DJVN: 31/05 bo, 01/06 giu, ngay NULL giu, PO theo luat B
        bc.build_db(dj, "DJVN1")
        check("(g1) PO giu 501 (quet 01/06), 504, 505 (NULL); bo 502/503/506/507: %s" % ids(dj, "fact_production_order", "po_id"),
              ids(dj, "fact_production_order", "po_id") == "501,504,505")
        check("(g1) scan giu 01/06, bo 31/05: %s" % ids(dj, "fact_production_scan", "scan_id"),
              ids(dj, "fact_production_scan", "scan_id") == "1001,1004,1006")
        check("(g1) luot quet sau moc cua PO ke hoach truoc moc giu ma PO",
              lr.psql("SELECT coalesce(po_no, '-') || ':' || coalesce(model_code, '-') FROM mes_core.fact_production_scan "
                      "WHERE scan_id = 1001", dj) == ["PO501:M1"])
        check("(g1) PO giu so actual_qty MES", lr.psql("SELECT actual_qty FROM mes_core.fact_production_order WHERE "
                                                      "po_id = 501", dj) == ["7"])
        check("(g1) loi: bo 31/05 va defect_time 20/05, giu 01/06 + NULL + defect_time 02/06: %s"
              % ids(dj, "fact_defect", "src_id"), ids(dj, "fact_defect", "src_id") == "2002,2003,2005,3002")
        check("(g1) dung may / lich / kiem giu tu 01/06 (kiem ngay NULL giu)",
              ids(dj, "fact_loss_time", "src_id") == "4002" and ids(dj, "fact_work_calendar", "src_id") == "5002"
              and ids(dj, "fact_inspection", "src_id") == "6002,6003")
        st = {}
        e = bc.check_db(dj, "DJVN1", st)
        check("(g1) --check DJVN khong loi dem dong / moc %s" % e,
              not [x for x in e if "!=" in x or "moc" in x or "NULL" in x])
        bg = st.get("fact_before_go_live")
        want = {"fact_production_order/t_md_production_order": {"2026-05": 4},
                "fact_production_scan/t_production_scan": {"2026-05": 2},
                "fact_defect/t_process_defect": {"2026-05": 2}, "fact_defect/t_part_defect": {"2026-05": 1},
                "fact_loss_time/t_loss_time": {"2026-05": 1}, "fact_work_calendar/t_md_work_calendar_summary": {"2026-05": 1},
                "fact_inspection/t_inspection_gr_result": {"2026-05": 1}}
        check("(g1) --check dem dong raw bi loai theo bang x thang %s" % bg, bg == want)
        check("(g1) --check dem PO giu nho quet %s" % st.get("po_kept_by_scan"), st.get("po_kept_by_scan") == 1)
        # B03z: PO ke hoach NULL di qua moc -> dem (505), khong loi
        check("(g1) --check dem PO ke hoach NULL di qua moc %s" % st.get("po_plan_null_kept"),
              st.get("po_plan_null_kept") == 1 and not [x for x in e if "thieu" in x or "thua" in x])

        # (g2) scan ngay NULL KHONG mat am tham: vao core, --check bao date NULL (khong phai lech dem dong)
        insert(dj, "t_production_scan", "DJVN1", i_scan_id=1008, i_prod_order_id=504, workstation_id=100, final_yn="Y",
               i_state="RUNNING", i_scan_date=None, i_scan_time="2026-06-01 10:00", scan_type="SERIAL", i_serial_qty=1,
               i_shift="D001001")
        bc.build_db(dj, "DJVN1")
        e = bc.check_db(dj, "DJVN1")
        check("(g2) scan ngay NULL vao core", ids(dj, "fact_production_scan", "scan_id") == "1001,1004,1006,1008")
        check("(g2) --check bat date NULL, khong lech dem %s" % e,
              any(x.startswith("fact_production_scan.date NULL 1") for x in e) and not [x for x in e if "!=" in x])
        lr.psql("DELETE FROM public.t_production_scan WHERE i_scan_id = 1008", dj)
        bc.build_db(dj, "DJVN1")

        # (g3) --check bat core con dong truoc moc / PO truoc moc khong co quet tu moc (core bi sua tay)
        lr.psql("UPDATE mes_core.fact_loss_time SET date = DATE '2026-05-31'", dj)
        lr.psql("DELETE FROM mes_core.fact_production_scan WHERE scan_id = 1001", dj)
        e = bc.check_db(dj, "DJVN1")
        check("(g3) --check bat dong core truoc moc %s" % e, any("fact_loss_time con 1 dong ngay truoc moc" in x for x in e))
        check("(g3) --check bat PO truoc moc khong con quet %s" % e,
              any(x.startswith("fact_production_order 1 PO ke hoach truoc moc") for x in e))
        bc.build_db(dj, "DJVN1")

        # (g3b) B03z: sua tay core XOA PO duoc giu vi co quet (501) -> phep kiem PO doc lap (JOIN raw, khong
        # dung fact_filter) bao thieu dung po_id; them PO da bi moc loai (502) -> bao thua
        lr.psql("DELETE FROM mes_core.fact_production_order WHERE po_id = 501", dj)
        e = bc.check_db(dj, "DJVN1")
        check("(g3b) xoa PO giu-vi-quet trong core -> --check bat thieu po_id 501 %s" % e,
              any(x.startswith("fact_production_order thieu 1 PO phai giu theo moc go-live") and x.endswith("po_id 501")
                  for x in e))
        bc.build_db(dj, "DJVN1")
        lr.psql("INSERT INTO mes_core.fact_production_order (factory, po_id) VALUES ('DJVN1', 502)", dj)
        e = bc.check_db(dj, "DJVN1")
        check("(g3b) chen PO bi moc loai vao core -> --check bat thua po_id 502 %s" % e,
              any(x.startswith("fact_production_order thua 1 PO") and x.endswith("po_id 502") for x in e))
        bc.build_db(dj, "DJVN1")

        # (g5) B03z — bo loc moc HONG (cat tai 2026-07 thay vi 2026-06) o CA build lan --check: dem dong van khop
        # vi dung chung bo loc; chi phep "cat thua" (thang cua dong bi loai >= moc) va phep PO doc lap bat duoc.
        real_cond = bc.go_live_cond
        bc.go_live_cond = lambda f, x, keep="": real_cond(f, x, keep).replace("DATE '2026-06-01'", "DATE '2026-07-01'")
        try:
            bc.build_db(dj, "DJVN1")
            e = bc.check_db(dj, "DJVN1")
        finally:
            bc.go_live_cond = real_cond
        check("(g5) moc hong -> dem dong khop (khong co '!='), nhung bat cat thua o dung may / lich / kiem / quet %s" % e,
              not [x for x in e if "!=" in x]
              and all(any(x.startswith(k + ": moc go-live 2026-06-01 loai ca") and "2026-06 " in x for x in e)
                      for k in ("fact_loss_time/t_loss_time", "fact_work_calendar/t_md_work_calendar_summary",
                                "fact_inspection/t_inspection_gr_result", "fact_production_scan/t_production_scan")))
        check("(g5) moc hong -> PO doc lap bat thieu 501 (quet 01/06) va 504 (ke hoach 01/06) %s" % e,
              any(x.startswith("fact_production_order thieu 2 PO") and x.endswith("po_id 501,504") for x in e))
        bc.build_db(dj, "DJVN1")
        e = bc.check_db(dj, "DJVN1")
        check("(g5) dung lai bo loc that -> het loi moc %s" % e, not [x for x in e if "moc" in x or "!=" in x])

        # (g4) TMS: cung ngay 31/05, ke hoach 05 khong quet sau moc -> giu het, --check khong dem moc
        bc.build_db(tm, "FAC01")
        check("(g4) TMS giu moi dong truoc 06/2026",
              ids(tm, "fact_production_order", "po_id") == "501,502"
              and ids(tm, "fact_production_scan", "scan_id") == "1001,1002,1007"
              and ids(tm, "fact_defect", "src_id") == "2001,3001" and ids(tm, "fact_loss_time", "src_id") == "4001"
              and ids(tm, "fact_work_calendar", "src_id") == "5001" and ids(tm, "fact_inspection", "src_id") == "6001")
        st = {}
        e = bc.check_db(tm, "FAC01", st)
        check("(g4) TMS --check khong loi dem dong %s" % e, not [x for x in e if "!=" in x or "moc" in x])
        check("(g4) TMS khong co thong ke moc", "fact_before_go_live" not in st)
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
