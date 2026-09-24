# -*- coding: utf-8 -*-
"""Ca co tinh lam hong build_core (B03a): nhan dong khi noi, ma NULL/rong, tiem SQL, transaction, --check.

Chay:  python tests/test_build_core_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Phan Docker tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do.
Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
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


def note(msg):
    print("GHI NHAN", msg)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
NOWHERE = "sun_test_khong_ton_tai_" + secrets.token_hex(4)
os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


# --------------------------------------------------------------------------- (c) tiem SQL, phan thuan
for fac in ("FAC01'; DROP SCHEMA public CASCADE; --", "FAC01 ", " FAC01", "fac01", "", None, "DJVN1\n",
            "FAC01\x00", 1, "FAC02", "FAC01;DJVN1", "Ｆ AC01"):
    try:
        bc._psql_script("SELECT 1", "raw_tms_20260918", fac)
        check("_psql_script phai chan factory %r" % (fac,), False)
    except bc.CoreError as e:
        # "nha may" = bi chan truoc khi goi psql (neu lot, loi se la "psql thoat"/"khong chay duoc")
        check("factory %r bi chan truoc psql: %s" % (fac, e), "nha may" in str(e))
for db in ('raw_tms_20260918; DROP DATABASE sun_dw', 'raw_tms_20260918" -c "DROP', "-draw_tms_20260918",
           "raw_tms_20260918 ", "raw_tms_2026091８", "raw_tms_20260918/*", "raw_TMS_20260918",
           "raw_tms_20260230", "raw_tms_20251231x", ["raw_tms_20260918"], 20260918):
    try:
        bc.build_db(db, "FAC01")
        check("build_db phai chan DB %r" % (db,), False)
    except bc.CoreError as e:
        check("DB %r bi chan truoc psql: %s" % (db, e), "tu choi" in str(e))
    except Exception as e:  # noqa: BLE001
        check("DB %r nem loi la %r" % (db, e), False)
# Ranh gioi ngay 31/12 - 01/01: ca hai deu la ban chinh hop le
for db in ("raw_tms_20251231", "raw_djvn_20260101", "raw_tms_20240229"):
    check("guard nhan ngay ranh gioi %s" % db, bc.guard_db(db) == db)
check("newest qua nam moi", lr.newest_db(["raw_tms_20251231", "raw_tms_20260101"], "TMS") == "raw_tms_20260101")
for argv in (["--source", "tms"], ["--source", "FAC01"], ["--source", "TMS;DROP"]):
    try:
        bc.main(argv + ["--check"])
        check("--source %r phai bi argparse chan" % argv, False)
    except SystemExit as e:
        check("--source la -> thoat 2 (%r)" % argv, e.code == 2)


# --------------------------------------------------------------------------- Docker
def sh(args, **kw):
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return sh(["docker", "image", "inspect", IMAGE], timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


_COLS = {}


def insert(db, table, factory, **vals):
    if table not in _COLS:
        _COLS[table] = lr.psql("SELECT column_name || '|' || data_type || '|' || is_nullable FROM "
                               "information_schema.columns WHERE table_schema='public' AND table_name=%s "
                               "ORDER BY ordinal_position" % lr._lit(table), db)
    names, values = [], []
    for row in _COLS[table]:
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


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bch_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    reader = None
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
        db = "raw_tms_20260918"
        lr.psql("CREATE DATABASE %s" % db)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("nap fixture: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        q = lambda s: lr.psql(s, db)  # noqa: E731
        ins = lambda t, **kw: insert(db, t, "FAC01", **kw)  # noqa: E731
        run = lambda *a: bc.main(["--dest", tmp, "--source", "TMS"] + list(a))  # noqa: E731
        chk = lambda: bc.main(["--check", "--source", "TMS"])  # noqa: E731

        # (e) --check khi CHUA co mes_core -> 1, thong bao ro
        check("(e) --check chua co mes_core -> 1", chk() == 1)
        errs = bc.check_db(db, "FAC01")
        check("(e) thong bao thieu bang %s" % errs, any("thieu bang" in e and "dim_org" in e for e in errs))
        # (e') con sot mes_core_new (vd may sap giua chung o phien ban khac) ma khong co mes_core
        q("CREATE SCHEMA mes_core_new")
        errs = bc.check_db(db, "FAC01")
        check("(e') bat mes_core_new sot %s" % errs, any("mes_core_new" in e for e in errs))
        # bang trong: dung duoc, 7 dim rong, --check dat, va da don mes_core_new sot
        check("bang trong -> dung 0", run() == 0)
        check("bang trong -> --check 0", chk() == 0)
        check("bang trong -> 7 dim rong",
              all(q("SELECT count(*) FROM mes_core.%s" % t) == ["0"] for t in bc.DIM_TABLES))
        check("mes_core_new sot da bi don",
              q("SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname LIKE 'mes_core%'") == ["mes_core"])

        # Du lieu co ban
        ins("t_md_factory", factory_id=1, i_name="NM", i_state="RUNNING")
        ins("t_md_plant", plant_id=1, factory_id=1, i_code="PL1", i_name="p", i_state="RUNNING")
        ins("t_md_team", team_id=1, plant_id=1, i_code="TM1", i_name="t", i_state="RUNNING")
        ins("t_md_group", group_id=1, team_id=1, i_code="G1", i_name="g", i_state="RUNNING")
        ins("t_md_part", part_id=1, group_id=1, i_code="PA1", i_name="pa", i_state="RUNNING")
        ins("t_md_part", part_id=2, group_id=1, i_code="PA2", i_name="pa2", i_state="RUNNING")
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        ins("t_md_line", line_id=3, part_id=2, i_code="L03", i_name="l3 khong process", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_equipment_group", i_equipment_group_id=5, i_code="EG5", i_name="eg", i_state="RUNNING")
        ins("t_md_equipment_code", i_equipment_code_id=20, i_equipment_group_id=5, i_code="EC20", i_name="ec",
            i_state="RUNNING")
        ins("t_md_equipment_id", i_equipment_id_id=30, i_equipment_code_id=20, i_code="EQ30", i_name="m30",
            i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        ins("t_md_flatting_bom", i_bom_id=50, material_top_model_code_id=40, material_parent_code_id=40,
            material_child_code_id=40, level=1, total_qty=1, i_state="RUNNING")
        ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="A", i_english_name="A",
            i_state="RUNNING")
        ins("t_md_loss_master", loss_master_id=80, loss_item="Hong", i_state="RUNNING")
        ins("t_loss_cause", loss_cause_id=90, loss_master_id=80, loss_cause="Dut", i_state="RUNNING")
        check("co ban -> dung 0", run() == 0)
        check("co ban -> --check 0", chk() == 0)
        base_org = int(q("SELECT count(*) FROM mes_core.dim_org")[0])
        check("co ban dim_org 2 dong (%d)" % base_org, base_org == 2)

        # (a1) equipment_code trung (id, factory) -> dim_equipment nhan doi; --check phai bat (so voi nguon)
        ins("t_md_equipment_code", i_equipment_code_id=20, i_equipment_group_id=5, i_code="EC20B", i_name="ec",
            i_state="RUNNING")
        check("(a1) dung van 0 (khong co rang buoc)", run() == 0)
        check("(a1) dim_equipment bi nhan 2", q("SELECT count(*) FROM mes_core.dim_equipment") == ["2"])
        check("(a1) --check bat nhan dong equipment", chk() == 1)
        q("DELETE FROM public.t_md_equipment_code WHERE i_code='EC20B'")
        # (a2) material_master trung -> dim_bom (3 lan noi) nhan 8; --check bat
        ins("t_md_material_master", i_material_master_id=40, i_code="M1dup", i_name="m1", i_state="RUNNING")
        run()
        n_bom = q("SELECT count(*) FROM mes_core.dim_bom")[0]
        check("(a2) dim_bom nhan 2^3=8 (%s)" % n_bom, n_bom == "8")
        check("(a2) --check bat nhan dong bom/material", chk() == 1)
        q("DELETE FROM public.t_md_material_master WHERE i_code='M1dup'")
        # (a3) part trung cho line co workstation -> lap workstation -> --check bat
        ins("t_md_part", part_id=1, group_id=1, i_code="PA1dup", i_name="pa", i_state="RUNNING")
        run()
        check("(a3) --check bat lap workstation", chk() == 1)
        q("DELETE FROM public.t_md_part WHERE i_code='PA1dup'")
        # (a4) part trung cho line KHONG co process -> dim_org line 3 thanh 2 dong
        ins("t_md_part", part_id=2, group_id=1, i_code="PA2dup", i_name="pa2", i_state="RUNNING")
        run()
        n_l3 = q("SELECT count(*) FROM mes_core.dim_org WHERE line_id=3")[0]
        check("(a4) line 3 nhan doi trong dim_org (%s dong)" % n_l3, n_l3 == "2")
        check("(a4) --check phai bat dim_org nhan dong (line 3 x2, count(*) theo line sai)", chk() == 1)
        q("DELETE FROM public.t_md_part WHERE i_code='PA2dup'")
        # (a5) process trung (id, factory) khong co workstation -> dong process lap
        ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2", i_state="RUNNING")
        ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="p2 dup", i_state="RUNNING")
        run()
        n_p11 = q("SELECT count(*) FROM mes_core.dim_org WHERE process_id=11")[0]
        check("(a5) --check phai bat process 11 lap %s dong" % n_p11, chk() == 1)
        q("DELETE FROM public.t_md_process WHERE process_id=11")
        check("sau (a) dung lai sach", run() == 0 and chk() == 0)

        # (b) ma NULL / rong / khoang trang: giu nguyen dong, khong trim, khong mat
        ins("t_md_material_master", i_material_master_id=41, i_code="M3", i_name="trung sau trim", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=42, i_code="", i_name="rong", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=43, i_code="  M3 ", i_name="trang", i_state="RUNNING")
        ins("t_md_line", line_id=4, part_id=1, i_code="", i_name="line rong", i_state="RUNNING")
        ins("t_md_line", line_id=5, part_id=1, i_code=" ", i_name="line trang", i_state="RUNNING")
        # khoa noi factory NULL tren bang chinh (LEFT JOIN): dong phai con, chi mat ten nhom
        ins("t_md_equipment_id", i_equipment_id_id=31, i_equipment_code_id=20, code_i_factory_code="DJVN1",
            i_code="EQ31", i_name="m31", i_state="RUNNING")
        ins("t_md_line", line_id=6, part_id=1, part_i_factory_code=None, i_code="L06", i_name="l6",
            i_state="RUNNING")
        check("(b) dung 0", run() == 0)
        check("(b) --check 0", chk() == 0)
        check("(b) material giu rong/khoang trang nguyen van (i_code NOT NULL trong raw)",
              q("SELECT '<' || material_code || '>' FROM mes_core.dim_material WHERE material_id IN (41,42,43) "
                "ORDER BY material_id") == ["<M3>", "<>", "<  M3 >"])
        check("(b) line ma rong/trang/part_factory NULL con trong dim_org",
              q("SELECT count(*) FROM mes_core.dim_org WHERE line_id IN (4,5,6)") == ["3"])
        check("(b) equipment factory lech tren khoa noi con dong, nhom NULL",
              q("SELECT coalesce(equipment_class_code,'<NULL>') FROM mes_core.dim_equipment WHERE equipment_id=31")
              == ["<NULL>"])
        check("(b) line part_factory NULL -> part_code NULL, dong con",
              q("SELECT coalesce(part_code,'<NULL>') FROM mes_core.dim_org WHERE line_id=6") == ["<NULL>"])
        # workstation co pr_i_factory_code NULL -> mat khoi dim_org -> --check phai bat
        ins("t_md_work_station", workstation_id=101, process_id=10, pr_i_factory_code=None, i_code="W2",
            i_name="w2", i_state="RUNNING")
        run()
        check("(b) ws factory NULL bi mat -> --check bat", chk() == 1)
        q("DELETE FROM public.t_md_work_station WHERE workstation_id=101")
        # process co line_i_factory_code NULL, khong co workstation -> mat am tham?
        ins("t_md_process", process_id=12, line_id=1, line_i_factory_code=None, i_code="P3", name="p3",
            i_state="RUNNING")
        run()
        lost = q("SELECT count(*) FROM mes_core.dim_org WHERE process_id=12")[0]
        rc = chk()
        if lost == "0" and rc == 0:
            note("(b) process khong noi duoc line va khong co workstation bi loai am tham, --check khong bat "
                 "(giong 1 process DJVN DELETED coder da bao)")
        q("DELETE FROM public.t_md_process WHERE process_id=12")
        check("sau (b) dung lai sach", run() == 0 and chk() == 0)

        # (d1) mot bang loi giua chung (cot bi xoa/doi) -> ROLLBACK, mes_core cu doc duoc, khong mes_core_new
        def snap():
            return [q("SELECT md5(coalesce(string_agg(row_to_json(t)::text, '|' ORDER BY row_to_json(t)::text),''))"
                      " FROM mes_core.%s t" % t)[0] for t in bc.DIM_TABLES]
        before = snap()
        q("ALTER TABLE public.t_partner_code RENAME COLUMN i_trade_type TO i_trade_type_x")
        ins("t_md_line", line_id=7, part_id=1, i_code="L07", i_name="l7 moi", i_state="RUNNING")
        check("(d1) cot doi ten -> 1", run() == 1)
        check("(d1) chi con mes_core",
              q("SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname LIKE 'mes_core%'") == ["mes_core"])
        check("(d1) ban cu nguyen (line 7 chua vao)", snap() == before)
        q("ALTER TABLE public.t_partner_code RENAME COLUMN i_trade_type_x TO i_trade_type")
        q("ALTER TABLE public.t_md_flatting_bom ALTER COLUMN total_qty TYPE text USING total_qty::text")
        rc = run()
        typ = q("SELECT data_type FROM information_schema.columns WHERE table_schema='mes_core' "
                "AND table_name='dim_bom' AND column_name='total_qty'")
        note("(d1') doi kieu raw total_qty -> text: dung=%d, dim_bom.total_qty=%s (kieu lan theo raw, --check khong kiem kieu)"
             % (rc, typ))
        q("ALTER TABLE public.t_md_flatting_bom ALTER COLUMN total_qty TYPE numeric USING total_qty::numeric")
        check("sau (d1) dung lai 0", run() == 0)

        # (d2) phien doc giu khoa mes_core khi swap
        hold = 15
        reader = subprocess.Popen(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-c",
                                   "BEGIN; SELECT count(*) FROM mes_core.dim_org; SELECT pg_sleep(%d); COMMIT;" % hold],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        for _ in range(20):
            if q("SELECT count(*) FROM pg_stat_activity WHERE query LIKE '%%pg_sleep(%d)%%' AND pid<>pg_backend_pid()"
                 % hold) != ["0"]:
                break
            time.sleep(0.5)
        res = {}

        def bg():
            t0 = time.time()
            res["rc"] = run()
            res["dt"] = time.time() - t0
        th = threading.Thread(target=bg)
        th.start()
        time.sleep(4)
        # Nguoi doc moi (vd chatbot) trong luc build dang cho khoa
        try:
            lr.psql("SET lock_timeout='2s'; SELECT count(*) FROM mes_core.dim_org", db)
            blocked = False
        except lr.LoadError:
            blocked = True
        th.join(120)
        check("(d2) build xong sau khi phien doc ket thuc", not th.is_alive() and res.get("rc") == 0)
        note("(d2) phien doc giu mes_core %ds: build cho %.1fs roi xong (rc=%s); khong co lock_timeout -> phien "
             "idle-in-transaction se lam build treo vo han; nguoi doc moi trong luc cho: %s"
             % (hold, res.get("dt", -1), res.get("rc"), "BI CHAN (xep hang sau DROP SCHEMA)" if blocked else "doc duoc"))
        check("(d2) --check sau swap 0", chk() == 0)
    finally:
        if reader is not None and reader.poll() is None:
            reader.kill()
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
print("%s — %d loi" % ("DAT" if fails == 0 else "CO LOI", fails))
sys.exit(1 if fails else 0)
