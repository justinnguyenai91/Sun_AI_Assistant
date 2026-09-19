# -*- coding: utf-8 -*-
"""Kiem thu dung mes_core (B03a): hang rao ten DB, SQL danh sach trang, cot cam, doi ban an toan.

Chay:  python tests/test_build_core.py      (tu thu muc Backend). Khong goi Groq / MES.
Phan (b) can Docker va image sun-postgres: tao container tam `sun_test_<ngau nhien>`, nap schema
fixture (tests/fixtures/raw_dim_schema.sql = pg_dump -s cua raw_tms that) + du lieu gia, xong
`docker rm -f -v` dung ten do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import re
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

logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


# Lenh psql lot ra ngoai trong phan thuan roi vao container KHONG ton tai, khong bao gio vao sun_dw
_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
NOWHERE = "sun_test_khong_ton_tai_" + secrets.token_hex(4)
os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


# --------------------------------------------------------------------------- (a) phan thuan
check("guard nhan ban chinh", bc.guard_db("raw_tms_20260918") == "raw_tms_20260918")
for bad in ("tms_review", "djvn_review", "sun_mes", "sun_dw", "postgres", "raw_tms_20260918_loading",
            "raw_djvn_20260918_old", "raw_tms_20260918\n", "raw_tms_20261399", "RAW_TMS_20260918", None, ""):
    try:
        bc.guard_db(bad)
        check("guard phai tu choi %r" % (bad,), False)
    except bc.CoreError as e:
        check("guard tu choi bang rao ten %r" % (bad,), "tu choi" in str(e))
    try:
        bc.build_db(bad, "FAC01")  # lot rao -> psql vao NOWHERE -> loi "psql thoat", khong phai "tu choi"
        check("build_db phai tu choi %r" % (bad,), False)
    except bc.CoreError as e:
        check("build_db tu choi truoc khi goi psql %r" % (bad,), "tu choi" in str(e))

check("7 bang dim", len(bc.DIM_TABLES) == 7 and len(set(bc.DIM_TABLES)) == 7)
check("danh sach cot cam 18 ten", len(bc.FORBIDDEN_COLUMNS) == 18)
_lt0 = os.environ.get("DW_BUILD_LOCK_TIMEOUT")
for v, want in (("", "30s"), ("5s", "5s"), ("500ms", "500ms"), ("2min", "2min"), ("0", "30s"),
                ("5s'; DROP SCHEMA public; --", "30s"), ("５s", "30s"), ("5s\n", "5s"), ("5 s", "30s"), ("abc", "30s")):
    os.environ["DW_BUILD_LOCK_TIMEOUT"] = v
    check("lock_timeout %r -> %r (duoc %r)" % (v, want, bc.lock_timeout()), bc.lock_timeout() == want)
restore_env({"DW_BUILD_LOCK_TIMEOUT": _lt0})
for bad in ("raw_tms_2026091８", "raw_tms_２０２６０９１８", "raw_djvn_2026O918"):
    check("chu so Unicode/ky tu la khong phai DB raw %r" % bad, lr.parse_raw(bad) is None)
check("newest_db khong chon ten chu so Unicode",
      lr.newest_db(["raw_tms_20260918", "raw_tms_2026091９"], "TMS") == "raw_tms_20260918")
files = [os.path.basename(f) for f in bc.sql_files()]
check("file SQL theo thu tu %s" % files, files == ["core_00_begin.sql", "core_10_dim.sql", "core_99_swap.sql"])
SQL = bc.load_sql()
low = SQL.lower()
check("SQL co du 3 file", all(("-- >>> %s" % f) in SQL for f in files))
code = "\n".join(ln.split("--", 1)[0] for ln in low.splitlines())  # bo chu thich
check("khong SELECT *", not re.search(r"select\s+\*|\w\.\*", code))
for c in sorted(bc.FORBIDDEN_COLUMNS):
    check("SQL khong nhac cot cam %s" % c, not re.search(r"\b%s\b" % re.escape(c), low))
drops = re.findall(r"drop\s+schema\s+(?:if\s+exists\s+)?([a-z_0-9\"]+)", code)
check("DROP SCHEMA chi 2 ten hang %s" % drops, drops and set(drops) <= {bc.SCHEMA, bc.SCHEMA_NEW})
check("DROP khac chi DROP SCHEMA", len(re.findall(r"\bdrop\b", code)) == len(drops))
check("khong ALTER/DELETE/UPDATE/INSERT/TRUNCATE ngoai RENAME schema",
      re.findall(r"\b(alter|delete|update|insert|truncate)\b", code) == ["alter"]
      and "alter schema mes_core_new rename to mes_core" in re.sub(r"\s+", " ", code))
check("khong tu mo/dong transaction trong SQL",
      not re.search(r"^\s*(begin|commit|rollback|end|start\s+transaction)\b", code, re.M))
created = re.findall(r"create\s+table\s+([a-z_0-9.]+)", code)
check("moi bang tao trong mes_core_new %s" % created,
      sorted(created) == sorted("mes_core_new." + t for t in bc.DIM_TABLES))
check("moi dim co cot factory = :'factory'", len(re.findall(r":'factory'::text\s+as\s+factory\b", code)) == 7)
check("khong loc state", not re.search(r"\bwhere\b", code))

try:
    bc._psql_script("SELECT 1", "raw_tms_20260918", "FAC02")
    check("_psql_script phai tu choi nha may la", False)
except bc.CoreError as e:
    check("_psql_script tu choi nha may la", "nha may" in str(e))
try:
    bc._psql_script("SELECT 1", "raw_tms_20260918", "FAC01")
    check("_psql_script vao container khong ton tai phai loi", False)
except bc.CoreError:
    pass

tmp = tempfile.mkdtemp(prefix="sun_test_bc_")
try:
    check("main --check khi kho hong -> 1", bc.main(["--check"]) == 1)
    check("main dung khi kho hong -> 1", bc.main(["--dest", tmp]) == 1)
    check("main loi van go khoa", not os.path.exists(os.path.join(tmp, lr.LOCK_NAME)))
    tok = lr.acquire_lock(tmp)
    check("main khi load_raw.lock bi giu -> 1", bc.main(["--dest", tmp]) == 1)
    check("khong go khoa cua ben kia", lr.lock_is_mine(tmp, tok))
    lr.release_lock(tmp, tok)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- (b) Docker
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


def start_container(cname):
    r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
            "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return False
    for _ in range(60):
        if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode == 0:
            break
        time.sleep(1)
    os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
    return True


SENT = "CANHGAC_" + secrets.token_hex(4)
_COLS = {}


def insert(db, table, factory, **vals):
    """Chen mot dong: cot khong truyen -> NOT NULL thi gia tri gia, cot cam thi chuoi canh gac."""
    # Moi DB deu nap cung fixture -> doc cot mot lan (moi lenh docker exec ~1 giay)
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
        elif c in bc.FORBIDDEN_COLUMNS and typ in ("character varying", "text"):
            v = lr._lit("%s_%s_%s" % (SENT, table, c))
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


def load_fixture(cname, db):
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture %s: %s" % (db, r.stderr.strip()[-300:]), r.returncode == 0)


def seed(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_factory", factory_id=1, i_name="Nha may", i_state="RUNNING")
    ins("t_md_plant", plant_id=1, factory_id=1, i_code="PL1", i_name="p", i_state="RUNNING")
    ins("t_md_team", team_id=1, plant_id=1, i_code="TM1", i_name="t", i_state="RUNNING")
    ins("t_md_group", group_id=1, team_id=1, i_code="GRP_ORG", i_name="g", i_state="RUNNING")
    ins("t_md_part", part_id=1, group_id=1, i_code="PA1", i_name="pa", i_state="RUNNING")
    # ma line trung (L01 x2) nhu du lieu that; L03 khong co process
    ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="Line 1", i_state="RUNNING")
    ins("t_md_line", line_id=2, part_id=1, i_code="L01", i_name="Line 1b", i_state="HIDDEN")
    ins("t_md_line", line_id=3, part_id=1, i_code="L03", i_name="Line 3", i_state="DELETED")
    ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="Proc 1", i_state="RUNNING")
    ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="Proc 2", i_state="RUNNING")
    ins("t_md_process", process_id=12, line_id=2, i_code="P1", name="Proc 1 line 2", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="ws1", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=101, process_id=10, i_code="W2", i_name="ws2", i_state="DELETED")
    ins("t_md_work_station", workstation_id=102, process_id=12, i_code="W1", i_name="ws3", i_state="RUNNING")
    # nhom thiet bi id 1 trung id nhom to chuc: noi nham equipment_id.i_equipment_group_id se ra EG_SAI
    ins("t_md_equipment_group", i_equipment_group_id=1, i_code="EG_SAI", i_name="sai", i_state="RUNNING")
    ins("t_md_equipment_group", i_equipment_group_id=5, i_code="EG5", i_name="Nhom 5", i_state="RUNNING")
    ins("t_md_equipment_code", i_equipment_code_id=20, i_equipment_group_id=5, i_code="EC20", i_name="ec",
        i_equipment_type="T", i_state="RUNNING")
    ins("t_md_equipment_id", i_equipment_id_id=30, i_equipment_code_id=20, i_equipment_group_id=1,
        i_code="EQ30", i_name="may 30", i_state="RUNNING")
    ins("t_md_equipment_id", i_equipment_id_id=31, i_equipment_code_id=20, i_equipment_group_id=1,
        i_code="EQ31", i_name="may 31", i_state="DELETED")
    ins("t_md_material_group", i_material_group_id=1, i_code="MG1", i_name="mg", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=40, i_material_group_id=1, i_code="M1", i_name="m1",
        i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=41, i_material_group_id=1, i_code="M1", i_name="m1b",
        i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=42, i_code="M2", i_name="m2", i_state="HIDDEN")
    ins("t_md_flatting_bom", i_bom_id=50, material_top_model_code_id=40, material_parent_code_id=40,
        material_child_code_id=42, level=1, total_qty=2.5, i_state="RUNNING")
    ins("t_md_flatting_bom", i_bom_id=51, material_top_model_code_id=40, material_parent_code_id=42,
        material_child_code_id=41, level=2, total_qty=5, i_state="RUNNING")
    ins("t_md_bom", i_bom_id=1)
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A",
        i_english_name="A Co", i_type="D028001", i_trade_type="D029001", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=61, i_code="PT61", i_national_name="Cong ty B",
        i_english_name="B Co", i_type="D028002", i_trade_type="D029002", i_state="DELETED")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", symptom_class_id=7,
        i_state="RUNNING")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=71, i_code="S2", name="mop", i_state="HIDDEN")
    ins("t_md_loss_master", loss_master_id=80, loss_item="Hong may", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=90, loss_master_id=80, loss_cause="Dut day", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=91, loss_cause="Khac", i_state="RUNNING")


def snapshot(db):
    out = {}
    for t in bc.DIM_TABLES:
        out[t] = lr.psql("SELECT md5(coalesce(string_agg(row_to_json(t)::text, '|' ORDER BY row_to_json(t)::text), ''))"
                         " FROM mes_core.%s t" % t, db)[0]
    return out


def schemas(db):
    return set(lr.psql("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'mes_core%'", db))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bc_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname):
            return
        dbs = {"TMS": "raw_tms_20260918", "DJVN": "raw_djvn_20260918"}
        for db in list(dbs.values()) + ["tms_review", "raw_tms_20260919_loading", "raw_tms_20260917"]:
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db)
        for src, db in dbs.items():
            seed(db, lr.LIVE[src])

        # _psql_script: SQL di qua stdin, bien factory toi duoc psql
        out = bc._psql_script("SELECT 'nha_may=' || :'factory';", dbs["TMS"], "FAC01")
        check("_psql_script qua stdin: %r" % out.strip(), "nha_may=FAC01" in out)

        check("dung lan 1 -> 0", bc.main(["--dest", tmp]) == 0)
        check("--check -> 0", bc.main(["--check"]) == 0)
        check("khoa da go", not os.path.exists(os.path.join(tmp, lr.LOCK_NAME)))
        for src, db in dbs.items():
            fac = lr.LIVE[src]
            check("%s chi co mes_core %s" % (db, schemas(db)), schemas(db) == {"mes_core"})
            check("%s check_db rong" % db, bc.check_db(db, fac) == [])
            q = lambda s: lr.psql(s, db)  # noqa: E731
            check("%s dim_org 5 dong" % db, q("SELECT count(*) FROM mes_core.dim_org") == ["5"])
            check("%s line ma trung giu ca hai" % db,
                  q("SELECT count(DISTINCT line_id) FROM mes_core.dim_org WHERE line_code='L01'") == ["2"])
            check("%s line khong process van co dong" % db,
                  q("SELECT count(*) FROM mes_core.dim_org WHERE line_id=3 AND process_id IS NULL") == ["1"])
            check("%s cay to chuc" % db, q("SELECT DISTINCT factory||'|'||factory_name||'|'||plant_code||'|'||team_code"
                                           "||'|'||group_code||'|'||part_code FROM mes_core.dim_org")
                  == ["%s|Nha may|PL1|TM1|GRP_ORG|PA1" % fac])
            check("%s state giu HIDDEN/DELETED" % db,
                  q("SELECT string_agg(DISTINCT line_state, ',' ORDER BY line_state) FROM mes_core.dim_org")
                  == ["DELETED,HIDDEN,RUNNING"]
                  and q("SELECT state FROM mes_core.dim_org WHERE workstation_id=101") == ["DELETED"])
            check("%s nhom thiet bi qua equipment_code" % db,
                  q("SELECT string_agg(equipment_group_code, ',' ORDER BY equipment_id) FROM mes_core.dim_equipment")
                  == ["EG5,EG5"])
            check("%s material 3 dong, ma trung giu" % db,
                  q("SELECT count(*), count(DISTINCT material_code) FROM mes_core.dim_material") == ["3|2"])
            check("%s bom ma vat tu" % db, q("SELECT top_code||parent_code||child_code||level||'|'||total_qty "
                                             "FROM mes_core.dim_bom ORDER BY bom_id") == ["M1M1M21|2.5", "M1M2M12|5"])
            check("%s partner 2 dong" % db, q("SELECT count(*) FROM mes_core.dim_partner") == ["2"])
            check("%s loss_item" % db, q("SELECT coalesce(loss_item,'-') FROM mes_core.dim_loss_cause ORDER BY 1")
                  == ["-", "Hong may"])
            check("%s factory dung nha may" % db,
                  all(q("SELECT count(*) FROM mes_core.%s WHERE factory <> %s" % (t, lr._lit(fac))) == ["0"]
                      for t in bc.DIM_TABLES))
            # Canh gac: raw co chuoi CANHGAC_* trong cot cam, mes_core khong duoc co
            n_raw = int(q("SELECT count(*) FROM public.t_partner_code WHERE i_account_number LIKE %s"
                          % lr._lit(SENT + "%"))[0])
            check("%s raw co chuoi canh gac (%d)" % (db, n_raw), n_raw == 2)
            for t in bc.DIM_TABLES:
                hit = q("SELECT count(*) FROM mes_core.%s t WHERE row_to_json(t)::text LIKE %s" % (t, lr._lit("%" + SENT + "%")))
                check("%s.%s khong lot chuoi canh gac" % (db, t), hit == ["0"])
            cols = q("SELECT column_name FROM information_schema.columns WHERE table_schema='mes_core'")
            check("%s khong cot cam" % db, cols and not set(cols) & bc.FORBIDDEN_COLUMNS)
        check("khong dung tms_review", schemas("tms_review") == set())
        check("khong dung _loading", schemas("raw_tms_20260919_loading") == set())
        check("khong dung ban cu hon", schemas("raw_tms_20260917") == set())

        # Dung lai -> giong het
        snap = {db: snapshot(db) for db in dbs.values()}
        check("dung lan 2 -> 0", bc.main(["--dest", tmp]) == 0)
        for db in dbs.values():
            check("%s lan 2 giong lan 1" % db, snapshot(db) == snap[db])

        # --check bat: lech so dong, cot cam
        tms = dbs["TMS"]
        insert(tms, "t_partner_code", "FAC01", i_partner_code_id=62, i_code="PT62", i_national_name="c",
               i_english_name="c", i_type="x", i_trade_type="x", i_state="RUNNING")
        check("--check bat lech so dong", bc.main(["--check", "--source", "TMS"]) == 1)
        check("--check DJVN khong anh huong", bc.main(["--check", "--source", "DJVN"]) == 0)
        lr.psql("DELETE FROM public.t_partner_code WHERE i_partner_code_id=62", tms)
        lr.psql("ALTER TABLE mes_core.dim_partner ADD COLUMN i_phone text", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat cot cam %s" % errs, any("i_phone" in e for e in errs))
        check("dung lai xoa cot la", bc.main(["--dest", tmp, "--source", "TMS"]) == 0 and bc.check_db(tms, "FAC01") == [])

        # Process mo coi (line khong ton tai): khong vao dim_org, --check van dat nhung dem ra so bi loai
        insert(tms, "t_md_process", "FAC01", process_id=13, line_id=99, i_code="P9", name="mo coi", i_state="DELETED")
        check("process mo coi -> dung 0", bc.main(["--dest", tmp, "--source", "TMS"]) == 0)
        st = {}
        check("process mo coi -> check dat", bc.check_db(tms, "FAC01", st) == [])
        check("process mo coi duoc dem %s" % st, st.get("orphan_process") == 1)
        # Process trung (id, factory) khong workstation -> dong lap -> --check bat
        insert(tms, "t_md_process", "FAC01", process_id=11, line_id=1, i_code="P2", name="lap", i_state="RUNNING")
        bc.main(["--dest", tmp, "--source", "TMS"])
        errs = bc.check_db(tms, "FAC01")
        check("process lap -> --check bat nhan dong %s" % errs, any("nhan dong" in e for e in errs))
        lr.psql("DELETE FROM public.t_md_process WHERE process_id=13 OR (process_id=11 AND name='lap')", tms)
        check("don xong dung lai sach", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and bc.check_db(tms, "FAC01") == [])

        # Phien doc giu khoa mes_core lau hon lock_timeout -> build loi ro rang, ban cu nguyen, doc duoc
        def hold_reader(secs):
            p = subprocess.Popen(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", tms, "-X", "-q", "-c",
                                  "BEGIN; SELECT count(*) FROM mes_core.dim_org; SELECT pg_sleep(%d); COMMIT;" % secs],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            for _ in range(40):
                if lr.psql("SELECT count(*) FROM pg_stat_activity WHERE query LIKE '%%pg_sleep(%d)%%' "
                           "AND pid <> pg_backend_pid()" % secs, tms) != ["0"]:
                    break
                time.sleep(0.25)
            return p

        env_bt = {k: os.environ.get(k) for k in ("DW_BUILD_LOCK_TIMEOUT", "DW_BUILD_TIMEOUT")}
        try:
            before = snapshot(tms)
            lr.psql("DELETE FROM public.t_loss_cause WHERE loss_cause_id=91", tms)  # thay doi de biet co dung lai
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "2s"
            reader = hold_reader(12)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("lock_timeout: phai loi khi mes_core bi giu", False)
            except bc.CoreError as e:
                check("lock_timeout: loi ro rang (%s)" % str(e)[-120:], "lock timeout" in str(e))
            check("lock_timeout: khong treo (%.1fs)" % (time.time() - t0), time.time() - t0 < 10)
            reader.wait(30)
            check("lock_timeout: ban cu nguyen", snapshot(tms) == before and schemas(tms) == {"mes_core"})

            # Tong thoi gian qua DW_BUILD_TIMEOUT (lock_timeout dai) -> loi, phien bi giet, khong COMMIT muon
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "60s"
            os.environ["DW_BUILD_TIMEOUT"] = "3"
            reader = hold_reader(10)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("DW_BUILD_TIMEOUT: phai loi", False)
            except bc.CoreError as e:
                check("DW_BUILD_TIMEOUT: loi ro rang (%s)" % e, "DW_BUILD_TIMEOUT" in str(e))
            check("DW_BUILD_TIMEOUT: khong treo (%.1fs)" % (time.time() - t0), time.time() - t0 < 10)
            reader.wait(30)
            time.sleep(1)
            check("DW_BUILD_TIMEOUT: phien dung da bi giet",
                  lr.psql("SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'sun_build_core_%'", tms)
                  == ["0"])
            check("DW_BUILD_TIMEOUT: ban cu nguyen, khong COMMIT muon",
                  snapshot(tms) == before and schemas(tms) == {"mes_core"})
            reader = hold_reader(10)
            check("DW_BUILD_TIMEOUT: main -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
            reader.wait(30)
        finally:
            restore_env(env_bt)
        check("sau timeout dung lai binh thuong", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and lr.psql("SELECT count(*) FROM mes_core.dim_loss_cause", tms) == ["1"])

        # Khoa load_raw dang bi giu -> thoat 1, mes_core khong doi
        tok = lr.acquire_lock(tmp)
        lr.psql("DELETE FROM public.t_loss_cause WHERE loss_cause_id=90", tms)
        check("khoa bi giu -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
        check("khoa bi giu -> khong dung lai", lr.psql("SELECT count(*) FROM mes_core.dim_loss_cause", tms) == ["1"])
        lr.release_lock(tmp, tok)

        # Loi giua chung (mat bang raw) -> ROLLBACK: mes_core cu doc duoc, khong con mes_core_new
        before = snapshot(tms)
        lr.psql("DROP TABLE public.t_md_loss_master", tms)
        check("mat bang raw -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
        check("sau loi chi con mes_core %s" % schemas(tms), schemas(tms) == {"mes_core"})
        check("sau loi ban cu nguyen", snapshot(tms) == before)
        check("sau loi van du 7 bang", len(lr.psql("SELECT table_name FROM information_schema.tables "
                                                   "WHERE table_schema='mes_core'", tms)) == 7)
        check("DJVN van dung duoc khi TMS hong", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0)
        check("main ca hai: TMS hong -> 1", bc.main(["--dest", tmp]) == 1)
    finally:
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
