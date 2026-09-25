# -*- coding: utf-8 -*-
"""B03g — ca pha cua nguoi kiem thu cho build_sun_core (ngoai 151 ca cua coder).

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp; xong `docker rm -f -v` dung ten do,
xoa thu muc tam qua dung bien. Khong dung sun_dw.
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

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _fact_base import DB, ENV_KEYS, FIXTURE, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
DJVN = "raw_djvn_20260918"


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("DAT ", name)


class EnvD(Env):
    def __init__(self, tmp):
        super().__init__(tmp)
        self.db = DJVN

    def ins(self, table, **kw):
        insert(self.db, table, "DJVN1", **kw)

    def errs(self):
        return bc.check_db(self.db, "DJVN1")


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_sck_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS + (bc.READER_PW_ENV, "DW_BUILD_LOCK_TIMEOUT")}
    os.environ.pop(bc.READER_PW_ENV, None)
    os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
    try:
        if not start_db(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % DJVN)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJVN, "-X", "-q", "-v",
                    "ON_ERROR_STOP=1", "-f", "-"], input=f.read(), stdin=None)
        check("nap fixture DJVN", r.returncode == 0)
        T, D = Env(tmp), EnvD(tmp)
        T.seed_base()
        D.seed_base()
        D.scan(1004)
        bc.build_db(DB, "FAC01")
        bc.build_db(DJVN, "DJVN1")

        def core(sql):
            return lr.psql(sql, bsc.CORE_DB)

        def reader(sql, db=bsc.CORE_DB):
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", bc.READER_ROLE, "-d", db, "-X", "-q", "-A", "-t",
                    "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
            return r.returncode, r.stdout.strip(), r.stderr.strip()

        def run():
            return bsc.main(["--dest", tmp])

        def errs():
            return bsc.check_errs()

        def build_err():
            try:
                bsc.build()
                return ""
            except bc.CoreError as e:
                return str(e)

        def ver():
            return core("SELECT string_agg(nspname || ':' || oid, ',' ORDER BY nspname) FROM pg_namespace "
                        "WHERE nspname IN ('core', 'core_tms', 'core_djvn')")

        def by_factory(t="fact_production_scan"):
            return sorted(core("SELECT factory || '|' || count(*) FROM core.%s GROUP BY factory" % t))

        check("dung lan 1", run() == 0 and errs() == [])

        # ---- 1. pipefail trong sh cua container
        r = sh(["docker", "exec", cname, "sh", "-c", "set -o pipefail; false | cat"])
        check("sh container ho tro pipefail (rc %d, %r)" % (r.returncode, r.stderr.strip()), r.returncode != 0
              and "illegal" not in r.stderr.lower())

        # ---- 2. sun_reader thu tao doi tuong / thoat ra ngoai trong sun_core
        off = "SET default_transaction_read_only = off; "
        for name, sql in (
                ("CREATE TABLE public", "CREATE TABLE public.x (a int);"),
                ("CREATE TABLE core_tms", "CREATE TABLE core_tms.x (a int);"),
                ("CREATE VIEW core", "CREATE VIEW core.x AS SELECT 1 AS a;"),
                ("CREATE FUNCTION public", "CREATE FUNCTION public.f() RETURNS int LANGUAGE sql AS 'SELECT 1';"),
                ("CREATE FUNCTION core_djvn", "CREATE FUNCTION core_djvn.f() RETURNS int LANGUAGE sql AS 'SELECT 1';"),
                ("CREATE SCHEMA", "CREATE SCHEMA hr;"),
                ("CREATE EXTENSION dblink", "CREATE EXTENSION dblink;"),
                ("CREATE EXTENSION postgres_fdw", "CREATE EXTENSION postgres_fdw;"),
                ("SET ROLE sun_dw", "SET ROLE sun_dw;"),
                ("pg_read_file", "SELECT pg_read_file('/etc/passwd');"),
                ("pg_ls_dir", "SELECT pg_ls_dir('.');"),
                ("lo_import server", "SELECT lo_import('/etc/passwd');"),
                ("COPY TO PROGRAM", "COPY (SELECT 1) TO PROGRAM 'id';"),
                ("ALTER VIEW core", "ALTER VIEW core.dim_org SET (security_invoker = false);"),
                ("DROP VIEW core", "DROP VIEW core.dim_org;"),
                ("TRUNCATE core_tms", "TRUNCATE core_tms.dim_org;"),
                ("COMMENT ON SCHEMA", "COMMENT ON SCHEMA core_tms IS 'raw_tms_20990101';"),
                ("GRANT lai cho PUBLIC", "GRANT SELECT ON core_tms.dim_org TO PUBLIC;")):
            rc, out, err = reader(off + sql)
            # GRANT tren doi tuong khong co quyen grant: Postgres chi WARNING "no privileges were granted"
            check("sun_reader %s bi tu choi (%s)" % (name, err[-120:]), rc != 0 or "no privileges were granted" in err)
        rc, out, err = reader("SELECT count(*) FROM pg_extension WHERE extname <> 'plpgsql';")
        check("sun_core khong co extension nao ngoai plpgsql (%r)" % out, rc == 0 and out == "0")
        rc, out, err = reader("SELECT dblink('dbname=%s', 'SELECT 1');" % DB)
        check("dblink khong ton tai (%s)" % err[-80:], rc != 0 and "does not exist" in err)
        # TEMP: PUBLIC mac dinh co TEMP tren moi DB moi -> ghi nhan (khong phai lo du lieu, nhu DB raw)
        rc, out, err = reader(off + "CREATE TEMP TABLE t AS SELECT 1 AS a; SELECT count(*) FROM t;")
        print("GHI NHAN sun_reader CREATE TEMP TABLE trong sun_core: rc=%d %s" % (rc, err[-100:]))
        rc, out, err = reader("SELECT has_database_privilege('sun_reader', 'sun_core', 'CREATE')::text || ',' || "
                              "has_database_privilege('sun_reader', 'sun_core', 'TEMP')::text;")
        print("GHI NHAN quyen DB sun_core cua sun_reader (CREATE,TEMP): %s" % out)
        check("sun_reader khong co CREATE tren DB sun_core", out.startswith("false"))
        # pg_catalog: thay ten DB raw qua COMMENT (chap nhan), khong doc duoc query cua phien khac
        rc, out, err = reader("SELECT count(*) FROM pg_stats WHERE schemaname NOT IN ('core', 'core_tms', 'core_djvn', "
                              "'pg_catalog', 'information_schema');")
        check("pg_stats ngoai core_* rong voi sun_reader (%r)" % out, rc == 0 and out == "0")

        # ---- 3. sun_reader giu transaction doc qua view -> doi ban het lock_timeout, giu ban cu
        v0 = ver()
        os.environ["DW_BUILD_LOCK_TIMEOUT"] = "1s"
        hold = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_reader", "-d",
                                 "dbname=sun_core application_name=sun_test_rd", "-X", "-q", "-c",
                                 "BEGIN; SELECT count(*) FROM core.fact_production_scan; SELECT pg_sleep(60);"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                if core("SELECT count(*) FROM pg_stat_activity WHERE application_name = 'sun_test_rd' "
                        "AND query LIKE '%pg_sleep%'") == ["1"]:
                    break
                time.sleep(0.2)
            t0 = time.time()
            e = build_err()
            check("sun_reader giu doc -> CoreError lock timeout (%.0fs): %s" % (time.time() - t0, e[-150:]),
                  "lock timeout" in e)
            check("sun_reader giu doc -> ban cu nguyen", ver() == v0)
        finally:
            core("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'sun_test_rd'")
            hold.wait(timeout=60)
            os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        check("nha doc -> dung lai 0", run() == 0 and errs() == [])

        # ---- 4. pg_dump bi giet GIUA dong du lieu -> CoreError o buoc dump (pipefail), ban cu nguyen
        _fc = [c for c, _ in bsc.columns("core_tms")["fact_production_scan"]]
        D.q("INSERT INTO mes_core.fact_production_scan (%s) SELECT %s FROM (SELECT * FROM "
            "mes_core.fact_production_scan LIMIT 1) f, generate_series(1, 2000000) g"
            % (", ".join(_fc), ", ".join("100000 + g" if c == "scan_id" else "f." + c for c in _fc)))
        v0 = ver()
        before = by_factory()
        res = {}

        def bg():
            res["e"] = build_err()

        th = threading.Thread(target=bg)
        th.start()
        killed = False
        for _ in range(600):
            k = lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name LIKE "
                        "'sun_build_sun_core_%%' AND datname = %s AND query ILIKE 'COPY%%fact_production_scan%%'"
                        % lr._lit(DJVN))
            if k == ["t"]:
                killed = True
                break
            if not th.is_alive():
                break
            time.sleep(0.05)
        th.join(timeout=600)
        e = res.get("e", "")
        check("(chung minh) da giet pg_dump giua COPY", killed)
        check("pg_dump chet giua chung -> CoreError o buoc dump: %s" % e[-200:],
              "dump %s" % DJVN in e and "thoat" in e)
        check("pg_dump chet -> ban cu nguyen", ver() == v0 and by_factory() == before)
        left = core("SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname IN ('mes_core', 'core_tms_new', "
                    "'core_djvn_new')")
        print("GHI NHAN schema tam con lai sau dump chet: %s" % left)
        D.q("DELETE FROM mes_core.fact_production_scan WHERE scan_id > 100000")
        check("sau dump chet -> dung lai 0, DAT", run() == 0 and errs() == [])

        # ---- 5. --check chi so so dong: view sai NOI DUNG (cung so dong) co bi bat?
        cols = [c for c, _ in bsc.columns("core_tms")["fact_defect"] if c != "factory"]
        sel = ", ".join(("NULL::numeric AS qty" if c == "qty" else '"%s"' % c) for c in cols)
        core("DROP VIEW core.fact_defect; CREATE VIEW core.fact_defect WITH (security_invoker = true) AS "
             "SELECT 'FAC01'::text AS factory, %s FROM core_tms.fact_defect UNION ALL "
             "SELECT 'DJVN1'::text, %s FROM core_djvn.fact_defect; GRANT SELECT ON core.fact_defect TO sun_reader"
             % (sel, sel))
        e = errs()
        # Vong 1 ghi nhan --check KHONG bat (chi dem dong theo factory); sau va: so dinh nghia view -> phai SAI
        check("view core.fact_defect qty = NULL (cung so dong) -> --check SAI %s" % e,
              any("view core.fact_defect sai dinh nghia" in x for x in e))
        check("dung lai sau view sai noi dung -> 0, DAT", run() == 0 and errs() == [])
        _dc = ", ".join('"%s"' % c for c, _ in bsc.columns("core_tms")["dim_org"] if c != "factory")
        core("CREATE OR REPLACE VIEW core.dim_org WITH (security_invoker = true) AS SELECT 'FAC01'::text AS factory, %s, "
             "'Nguyen'::text AS hr FROM core_tms.dim_org UNION ALL SELECT 'DJVN1'::text, %s, 'Nguyen'::text FROM "
             "core_djvn.dim_org" % (_dc, _dc))
        e = errs()
        check("view them cot 'Nguyen' AS hr -> --check SAI %s" % e, any("view core.dim_org sai cot" in x for x in e))
        check("dung lai sau view them cot -> 0, DAT", run() == 0 and errs() == [])
        core("DROP VIEW core.dim_org; CREATE VIEW core.dim_org WITH (security_invoker = true) AS "
             "SELECT 'FAC01'::text AS factory, %s FROM core_tms.dim_org UNION ALL SELECT 'DJVN1'::text, %s "
             "FROM core_djvn.dim_org; GRANT SELECT ON core.dim_org TO sun_reader"
             % tuple([", ".join('"%s"' % c for c, _ in bsc.columns("core_tms")["dim_org"] if c != "factory")] * 2)
             + ";\nCREATE TABLE core_tms.hr_an AS SELECT 'Nguyen'::text AS n; ")
        e = errs()
        check("bang la an trong core_tms -> --check bao %s" % e, any("core_tms.hr_an" in x for x in e))
        core("DROP TABLE core_tms.hr_an")
        check("dung lai", run() == 0)
        # security_invoker viet tat 't' (Postgres chap nhan la true): vong 1 bao sai gia; sau va phai DAT
        core("ALTER VIEW core.dim_org SET (security_invoker = t)")
        e = errs()
        check("security_invoker = t (reloptions %s) -> DAT %s"
              % (core("SELECT reloptions::text FROM pg_class WHERE oid = 'core.dim_org'::regclass"), e), e == [])
        run()
        # view khong security_invoker do owner tao, ten KHONG thuoc ALL_TABLES, trong core_djvn
        core("CREATE VIEW core_djvn.v_owner AS SELECT * FROM core_djvn.dim_org; GRANT SELECT ON core_djvn.v_owner TO "
             "sun_reader")
        e = errs()
        check("view owner khong invoker trong core_djvn -> --check bao %s" % e, any("core_djvn.v_owner" in x for x in e))
        core("DROP VIEW core_djvn.v_owner")
        # matview trong core
        core("CREATE MATERIALIZED VIEW core.mv AS SELECT 1 AS a")
        e = errs()
        check("matview trong core -> --check bao", any("core.mv" in x for x in e))
        core("DROP MATERIALIZED VIEW core.mv")
        check("sach lai DAT", errs() == [])

        # ---- 6. ten DB raw doc / moi hon
        for bad in ("raw_tms_20261399", "raw_tms_20260930_loading", "RAW_TMS_20261231", "raw_tms_20260930x"):
            lr.psql('CREATE DATABASE "%s"' % bad)
        check("DB raw ten doc/ngay sai/_loading bi bo qua -> --check van DAT %s" % errs(), errs() == [])
        check("DB raw ten doc -> dung 0", run() == 0)
        for bad in ("raw_tms_20261399", "raw_tms_20260930_loading", "RAW_TMS_20261231", "raw_tms_20260930x"):
            lr.psql('DROP DATABASE "%s"' % bad)
        # raw moi hon nhung chua co mes_core (load_raw xong, build_core chua chay)
        v0 = ver()
        lr.psql("CREATE DATABASE raw_tms_20260919")
        e = build_err()
        check("raw moi chua co mes_core -> CoreError: %s" % e[-160:], e != "" and ver() == v0)
        e = errs()
        check("raw moi -> --check bao sun_core da cu %s" % e[:2], any("da cu" in x for x in e))
        lr.psql("DROP DATABASE raw_tms_20260919")
        cleft = core("SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname IN ('mes_core', 'core_tms_new', "
                     "'core_djvn_new')")
        print("GHI NHAN schema tam sau dump loi: %s" % cleft)
        check("dung lai 0, DAT", run() == 0 and errs() == [])

        # ---- 7. build_core --check khi sun_core ton tai / khong ton tai
        check("build_core --check DAT khi co sun_core", bc.main(["--check"]) == 0)
        lr.psql("DROP DATABASE sun_core")
        check("build_core --check DAT khi KHONG co sun_core", bc.main(["--check"]) == 0)
        check("build_sun_core --check SAI khi khong co sun_core", bsc.main(["--check"]) == 1)
        # DB khac ten sun_core_x co quyen sun_reader -> build_core phai bao
        lr.psql("CREATE DATABASE sun_core_x")
        lr.psql("CREATE SCHEMA core; CREATE TABLE core.t (a int); GRANT USAGE ON SCHEMA core TO sun_reader; "
                "GRANT SELECT ON core.t TO sun_reader", "sun_core_x")
        e = bc._check_reader(DB)
        check("quyen sun_reader trong DB sun_core_x -> build_core bao %s" % e, any("sun_core_x" in x for x in e))
        lr.psql("DROP DATABASE sun_core_x WITH (FORCE)")
        check("dung lai sau khi xoa -> 0, DAT", run() == 0 and errs() == [] and bc.main(["--check"]) == 0)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
