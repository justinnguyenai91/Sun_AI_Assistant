# -*- coding: utf-8 -*-
"""B03g — DB sun_core gop hai nha may (build_sun_core): dem khop nguon, factory hang so cat nhanh, quyen sun_reader.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp. Khong dung sun_dw.
Hai DB raw fixture raw_tms_20260918 / raw_djvn_20260918 cung schema, dung mes_core bang build_core. Id luot quet
hai nha may CO Y trung nhau (1001..1003) de chung minh view giu du. Moi ca pha: --check SAI (hoac dung bi tu choi)
truoc, sua / dung lai thi DAT sau.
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


# ---- phan thuan
check("ten hang", (bsc.CORE_DB, bsc.VIEW, bsc.SRC) == ("sun_core", "core", {"TMS": "core_tms", "DJVN": "core_djvn"})
      and set(bsc.SRC) == set(lr.LIVE))
check("schema tam chi mes_core va *_new", bsc.TMP_SCHEMAS == ("mes_core", "core_tms_new", "core_djvn_new"))
_cols = {t: [("factory", "text"), ("a_id", "bigint"), ("b", "text")] for t in bc.ALL_TABLES}
_v = bsc.view_sql(_cols)
check("view: 20 view security_invoker (B03o + fact_quality_claim)", _v.count("WITH (security_invoker = true)") == len(bc.ALL_TABLES) == 20)
check("view: hang so nha may lay tu lr.LIVE, factory khong lay tu cot",
      _v.count("SELECT 'FAC01'::text AS factory, \"a_id\", \"b\" FROM \"core_tms\".") == 20
      and _v.count("SELECT 'DJVN1'::text AS factory, \"a_id\", \"b\" FROM \"core_djvn\".") == 20
      and "\"factory\" FROM" not in _v)
_s = bsc.swap_sql({"TMS": "raw_tms_20260918", "DJVN": DJVN}, _cols)
_lo = _s.lower()
check("swap: DROP chi core/core_tms/core_djvn",
      sorted(ln for ln in _lo.splitlines() if ln.startswith("drop "))
      == ['drop schema if exists "core" cascade;', 'drop schema if exists "core_djvn" cascade;',
          'drop schema if exists "core_tms" cascade;'])
check("swap: GRANT_TAIL cuoi, khong GRANT cap DB / DEFAULT PRIVILEGES",
      _s.endswith(bsc.GRANT_TAIL) and "on database" not in _lo and "default privileges" not in _lo
      and "grant select on all tables in schema core, core_tms, core_djvn to sun_reader;" in _lo)
try:
    bsc.dump("TMS", "raw_djvn_20260918")
    check("dump nham nguon phai bi tu choi", False)
except bc.CoreError as e:
    check("dump nham nguon bi tu choi: %s" % e, "tu choi" in str(e))
for bad in ("sun_core", "raw_tms_20260918_old", "raw_tms_20260918; x"):
    try:
        bsc.dump("TMS", bad)
        check("dump %r phai bi tu choi" % bad, False)
    except bc.CoreError:
        check("dump %r bi tu choi" % bad, True)


class EnvD(Env):
    """Nhu Env nhung tren DB raw DJVN, ma nha may DJVN1."""

    def __init__(self, tmp):
        super().__init__(tmp)
        self.db = DJVN

    def ins(self, table, **kw):
        insert(self.db, table, "DJVN1", **kw)

    def errs(self):
        return bc.check_db(self.db, "DJVN1")


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_sun_core_")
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
        check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        T, D = Env(tmp), EnvD(tmp)
        T.seed_base()
        D.seed_base()
        D.scan(1004)  # DJVN 4 luot quet, TMS 3 -> dem phan biet duoc hai nha may
        T.q("CREATE TABLE public.t_hr_employee (i_user_last_name text); INSERT INTO public.t_hr_employee VALUES ('Nguyen')")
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

        def chk():
            return bsc.main(["--check"])

        def errs():
            return bsc.check_errs()

        def build_err():
            try:
                bsc.build()
                return ""
            except bc.CoreError as e:
                return str(e)

        def by_factory(t="fact_production_scan"):
            return sorted(core("SELECT factory || '|' || count(*) FROM core.%s GROUP BY factory" % t))

        def ver():
            # oid schema nguon: doi ban that thi doi oid
            return core("SELECT string_agg(nspname || ':' || oid, ',' ORDER BY nspname) FROM pg_namespace "
                        "WHERE nspname IN ('core', 'core_tms', 'core_djvn')")

        check("check_db TMS truoc sun_core rong %s" % T.errs(), T.errs() == [])
        check("check_db DJVN truoc sun_core rong %s" % D.errs(), D.errs() == [])
        # ---- ca dung
        check("chua co sun_core -> --check SAI", chk() == 1 and errs() == ["chua co DB sun_core"])
        check("dung lan 1 -> 0", run() == 0)
        e = errs()
        check("--check DAT sau dung %s" % e, e == [] and chk() == 0)
        check("ca hai nha may qua core.fact_production_scan %s" % by_factory(),
              by_factory() == ["DJVN1|4", "FAC01|3"])
        rc, out, err = reader("SELECT factory || ':' || count(*) FROM core.fact_production_scan GROUP BY factory ORDER BY 1;")
        check("sun_reader hoi hai nha may mot cau %r %r" % (out, err), rc == 0 and out.split() == ["DJVN1:4", "FAC01:3"])
        rc, out, err = reader("SELECT count(*) FROM core.fact_production_scan WHERE scan_id IN (1001, 1002, 1003);")
        check("id trung giua hai nha may -> view giu du 6 %r %r" % (out, err), rc == 0 and out == "6")
        for t in bc.ALL_TABLES:
            a = int(lr.psql("SELECT count(*) FROM mes_core.%s" % t, DB)[0])
            b = int(lr.psql("SELECT count(*) FROM mes_core.%s" % t, DJVN)[0])
            ct = int(core("SELECT count(*) FROM core_tms.%s" % t)[0])
            cd = int(core("SELECT count(*) FROM core_djvn.%s" % t)[0])
            cv = int(core("SELECT count(*) FROM core.%s" % t)[0])
            check("dem %s: tms %d=%d, djvn %d=%d, view %d" % (t, ct, a, cd, b, cv), ct == a and cd == b and cv == a + b)
        # EXPLAIN: factory hang so -> nhanh nha may kia bi bo, ke ca khi sun_reader hoi (security_invoker)
        for who in ("sun_dw", "sun_reader"):
            for fac, other in (("DJVN1", "core_tms"), ("FAC01", "core_djvn")):
                sql = "EXPLAIN (VERBOSE) SELECT count(*) FROM core.fact_production_scan WHERE factory = '%s';" % fac
                if who == "sun_dw":
                    plan = "\n".join(core(sql))
                else:
                    rc, plan, err = reader(sql)
                mine = "core_djvn" if other == "core_tms" else "core_tms"
                check("EXPLAIN %s factory=%s khong quet %s:\n%s" % (who, fac, other, plan),
                      other not in plan and mine in plan)
        # Doi chung: loc theo cot factory CUA BANG (khong phai hang so) thi phai quet ca hai -> ca tren co y nghia
        plan = "\n".join(core("EXPLAIN (VERBOSE) SELECT count(*) FROM (SELECT * FROM core_tms.fact_production_scan UNION ALL "
                              "SELECT * FROM core_djvn.fact_production_scan) x WHERE factory = 'DJVN1'"))
        check("doi chung: cot factory co san quet ca hai nhanh", "core_tms" in plan and "core_djvn" in plan)
        # Quyen
        rc, out, err = reader("SELECT count(*) FROM public.t_md_line;", DB)
        check("sun_reader doc raw public bi tu choi %r" % err, rc != 0 and "permission denied" in err)
        rc, out, err = reader("SELECT i_user_last_name FROM public.t_hr_employee;", DB)
        check("sun_reader doc HR raw bi tu choi %r" % err, rc != 0 and "Nguyen" not in out)
        rc, out, err = reader("SET default_transaction_read_only = off; INSERT INTO core_tms.dim_org (factory) VALUES ('x');")
        check("sun_reader ghi core_tms bi tu choi %r" % err, rc != 0 and "permission denied" in err)
        rc, out, err = reader("SET default_transaction_read_only = off; CREATE TABLE core.x (a int);")
        check("sun_reader tao bang trong core bi tu choi %r" % err, rc != 0 and "permission denied" in err)
        # build_core --check tren raw van DAT khi sun_core co quyen sun_reader. Doi chung: build_core KHONG biet
        # sun_core (ban truoc B03g) -> quyen o sun_core bi coi la la -> SAI. Chung minh ca van con can.
        check("build_core check_db TMS van rong khi co sun_core %s" % T.errs(), T.errs() == [])
        check("build_core check_db DJVN van rong khi co sun_core %s" % D.errs(), D.errs() == [])
        check("build_core --check hai nguon DAT", bc.main(["--check"]) == 0)
        real = bc.SUN_CORE_DB
        bc.SUN_CORE_DB = "sun_core_khac"
        try:
            e = bc._check_reader(DB)
        finally:
            bc.SUN_CORE_DB = real
        check("doi chung: build_core khong biet sun_core -> SAI %s" % e, any("DB sun_core" in x for x in e))
        # Dump -O -x: GRANT / chu so huu cua mes_core raw khong theo sang (chi GRANT_TAIL cap quyen)
        lr.psql("CREATE ROLE sun_test_ke NOLOGIN")
        lr.psql("GRANT SELECT ON mes_core.dim_org TO sun_test_ke; GRANT SELECT ON mes_core.fact_defect TO PUBLIC; "
                "ALTER TABLE mes_core.dim_bom OWNER TO sun_test_ke", DJVN)
        check("(chung minh) raw DJVN co ACL sun_test_ke",
              lr.psql("SELECT count(*) FROM pg_shdepend d JOIN pg_database b ON b.oid = d.dbid WHERE b.datname = %s "
                      "AND d.refobjid = 'sun_test_ke'::regrole" % lr._lit(DJVN)) == ["2"])
        check("dung khi raw co GRANT la -> 0", run() == 0)
        k = lr.psql("SELECT count(*) FROM pg_shdepend d JOIN pg_database b ON b.oid = d.dbid WHERE b.datname = "
                    "'sun_core' AND d.refobjid = 'sun_test_ke'::regrole")
        check("sun_core khong co ACL / so huu cua sun_test_ke (pg_shdepend) %s" % k, k == ["0"])
        k = core("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace, aclexplode(c.relacl) a "
                 "WHERE n.nspname LIKE 'core%' AND a.grantee = 0")
        check("sun_core khong co quyen PUBLIC tren bang/view %s" % k, k == ["0"])
        k = core("SELECT string_agg(DISTINCT pg_get_userbyid(a.grantee), ',') FROM pg_class c JOIN pg_namespace n "
                 "ON n.oid = c.relnamespace, aclexplode(c.relacl) a WHERE n.nspname LIKE 'core%' "
                 "AND a.grantee <> c.relowner")
        check("quyen trong sun_core chi cho sun_reader %s" % k, k == ["sun_reader"])
        check("--check DAT sau dump co GRANT la %s" % errs(), errs() == [])
        lr.psql("REVOKE SELECT ON mes_core.dim_org FROM sun_test_ke; REVOKE SELECT ON mes_core.fact_defect FROM PUBLIC; "
                "ALTER TABLE mes_core.dim_bom OWNER TO CURRENT_USER", DJVN)
        lr.psql("DROP ROLE sun_test_ke")

        # ---- khoa dang giu -> tu choi, sun_core khong doi
        v0 = ver()
        token = lr.acquire_lock(tmp)
        check("giu khoa load_raw.lock", bool(token))
        try:
            check("khoa dang giu -> dung tu choi (1)", run() == 1)
        finally:
            lr.release_lock(tmp, token)
        check("khoa dang giu -> sun_core khong doi", ver() == v0)
        check("dung lai sau khi nha khoa -> 0, doi ban", run() == 0 and ver() != v0)

        # ---- thieu bang mot ben -> CoreError, sun_core cu nguyen
        v0 = ver()
        lr.psql("DROP TABLE mes_core.fact_defect", DJVN)
        e = build_err()
        check("thieu bang DJVN -> CoreError ghi ro: %s" % e, "core_djvn_new thieu bang fact_defect" in e)
        check("thieu bang -> sun_core cu nguyen", ver() == v0 and by_factory() == ["DJVN1|4", "FAC01|3"])
        rc, out, err = reader("SELECT count(*) FROM core.fact_defect;")
        check("thieu bang -> view cu van doc duoc %r %r" % (out, err), rc == 0)
        e = bsc._check_objects()
        check("schema tam con sot -> --check bao %s" % e, any("schema la core_djvn_new" in x for x in e))
        bc.build_db(DJVN, "DJVN1")
        check("dung lai sau thieu bang -> don schema tam, DAT", run() == 0 and errs() == [])

        # ---- cot lech (doi ten / doi kieu / them) -> CoreError ghi bang.cot, khong doi ban
        for name, bad, want in (
                ("doi ten", "ALTER TABLE mes_core.fact_defect RENAME COLUMN qty TO qty2", "fact_defect.qty"),
                ("doi kieu", "ALTER TABLE mes_core.fact_defect ALTER COLUMN qty TYPE text", "fact_defect.qty: TMS numeric / DJVN text"),
                ("them cot", "ALTER TABLE mes_core.fact_defect ADD COLUMN them int", "fact_defect.them")):
            v0 = ver()
            lr.psql(bad, DJVN)
            e = build_err()
            check("cot lech %s -> CoreError %r: %s" % (name, want, e), "cot lech " + want in e)
            check("cot lech %s -> sun_core cu nguyen" % name, ver() == v0)
            bc.build_db(DJVN, "DJVN1")
        check("dung lai sau cot lech -> DAT", run() == 0 and errs() == [])
        # Quan he la trong mes_core nguon (view SECURITY DEFINER doc HR) -> khong doi ban
        v0 = ver()
        lr.psql("CREATE VIEW mes_core.v_hr AS SELECT 1 AS a", DJVN)
        e = build_err()
        check("view la trong mes_core nguon -> CoreError %s" % e, "quan he la core_djvn_new.v_hr" in e and ver() == v0)
        bc.build_db(DJVN, "DJVN1")

        # ---- --check bat sai lech
        # full: them `--check` qua main (ma thoat 1) — moi lan la mot lan kiem day du nen chi o vai ca dai dien
        def pha(name, bad_sql, want, fix=None, leak=None, full=False):
            core(bad_sql)
            if leak:
                rc, out, err = reader(leak)
                check("%s: (chung minh) sun_reader doc duoc %r %r" % (name, out, err), rc == 0)
            e = errs()
            check("%s -> --check bao %r: %s" % (name, want, e), any(want in x for x in e))
            if full:
                check("%s -> --check SAI" % name, chk() == 1)
            if fix:
                core(fix)
            else:
                check("%s -> dung lai 0" % name, run() == 0)
            e = errs()
            check("%s -> sua xong DAT %s" % (name, e), e == [])

        check("dung lai truoc ca pha -> 0", run() == 0)
        pha("factory khac hang so trong core_djvn", "UPDATE core_djvn.dim_org SET factory = 'FAC01'",
            "core_djvn.dim_org co 1 dong factory khac DJVN1", full=True)
        # View tro nham nhanh (hang so hai nhanh doi cho nhau) tren bang so dong hai ben khac nhau (3 / 4)
        _sc = "".join(", " + c for c, _ in bsc.columns("core_tms")["fact_production_scan"] if c != "factory")
        pha("view ghi nham hang so", "CREATE OR REPLACE VIEW core.fact_production_scan WITH (security_invoker = true) AS "
            "SELECT 'DJVN1'::text AS factory%s FROM core_tms.fact_production_scan UNION ALL "
            "SELECT 'FAC01'::text%s FROM core_djvn.fact_production_scan" % (_sc, _sc),
            "view core.fact_production_scan theo factory", full=True)
        pha("so dong lech nguon", "DELETE FROM core_djvn.fact_production_scan WHERE scan_id = 1004",
            "so dong lech core_djvn.fact_production_scan = 3")
        pha("sun_core cu hon raw", "COMMENT ON SCHEMA core_tms IS 'raw_tms_20260101'", "sun_core da cu")
        # B03g2: cung mot cot cam them vao CA HAI ben -> compare() khong thay lech, --check sun_core phai tu quet cot
        # cam (ten so sau strip().lower(), nhu build_core); ca cot cam chung lan cot cam rieng bang
        pha("cot cam chung o ca hai ben", "ALTER TABLE core_tms.fact_defect ADD COLUMN \"I_Phone \" text; "
            "ALTER TABLE core_djvn.fact_defect ADD COLUMN \"I_Phone \" text",
            "cot cam core_tms.fact_defect.I_Phone ", full=True)
        pha("cot cam rieng bang o ca hai ben", "ALTER TABLE core_tms.fact_stock_move ADD COLUMN remark text; "
            "ALTER TABLE core_djvn.fact_stock_move ADD COLUMN remark text", "cot cam core_djvn.fact_stock_move.remark")
        pha("schema la co quyen", "CREATE SCHEMA hr; CREATE TABLE hr.t AS SELECT 'Nguyen'::text AS n; "
            "GRANT USAGE ON SCHEMA hr TO sun_reader; GRANT SELECT ON hr.t TO sun_reader", "schema la hr",
            fix="DROP SCHEMA hr CASCADE", leak="SELECT n FROM hr.t;", full=True)
        pha("schema la -> doc duoc ngoai", "CREATE SCHEMA hr; CREATE TABLE hr.t AS SELECT 'Nguyen'::text AS n; "
            "GRANT SELECT ON hr.t TO sun_reader", "doc duoc ngoai core/core_tms/core_djvn: hr.t",
            fix="DROP SCHEMA hr CASCADE")
        pha("bang la trong core_tms", "CREATE TABLE core_tms.t_la AS SELECT 1 AS a; GRANT SELECT ON core_tms.t_la TO "
            "sun_reader", "quan he la core_tms.t_la", leak="SELECT a FROM core_tms.t_la;")
        pha("view khong security_invoker", "ALTER VIEW core.dim_org SET (security_invoker = false)",
            "view core.dim_org khong security_invoker")
        pha("view mat security_invoker (RESET)", "ALTER VIEW core.fact_defect RESET (security_invoker)",
            "view core.fact_defect khong security_invoker")
        for val in ("f", "OFF", "0", "no"):
            pha("security_invoker = %s" % val, "ALTER VIEW core.dim_org SET (security_invoker = %s)" % val,
                "view core.dim_org khong security_invoker")
        # Tester B03g: Postgres luu nguyen cach viet boolean -> moi dang dung (t, tr, TRUE, yes, on, 1) phai DAT
        for val in ("t", "tr", "TRUE", "y", "yes", "on", "1"):
            core("ALTER VIEW core.dim_org SET (security_invoker = %s)" % val)
            e = errs()
            check("security_invoker = %s (dang true hop le) -> DAT %s" % (val, e), e == [])
        check("dung lai sau security_invoker viet tat -> 0", run() == 0)
        # Tester B03g: view sai NOI DUNG ma cung so dong / cung factory -> dem dong khong bat, phai so dinh nghia
        _dcols = [c for c, _ in bsc.columns("core_tms")["fact_defect"] if c != "factory"]
        _sel = ", ".join(("NULL::numeric AS qty" if c == "qty" else '"%s"' % c) for c in _dcols)
        pha("view qty = NULL (cung so dong)", "DROP VIEW core.fact_defect; CREATE VIEW core.fact_defect WITH "
            "(security_invoker = true) AS SELECT 'FAC01'::text AS factory, %s FROM core_tms.fact_defect UNION ALL "
            "SELECT 'DJVN1'::text, %s FROM core_djvn.fact_defect; GRANT SELECT ON core.fact_defect TO sun_reader"
            % (_sel, _sel), "view core.fact_defect sai dinh nghia", full=True)
        _ocols = ", ".join('"%s"' % c for c, _ in bsc.columns("core_tms")["dim_org"] if c != "factory")
        pha("view them cot 'Nguyen' AS hr", "CREATE OR REPLACE VIEW core.dim_org WITH (security_invoker = true) AS "
            "SELECT 'FAC01'::text AS factory, %s, 'Nguyen'::text AS hr FROM core_tms.dim_org UNION ALL SELECT "
            "'DJVN1'::text, %s, 'Nguyen'::text FROM core_djvn.dim_org" % (_ocols, _ocols),
            "view core.dim_org sai cot", leak="SELECT hr FROM core.dim_org LIMIT 1;")
        check("so dinh nghia view khong de lai schema core_kiem",
              core("SELECT count(*) FROM pg_namespace WHERE nspname = 'core_kiem'") == ["0"])
        pha("view thua trong core", "CREATE VIEW core.v_la WITH (security_invoker = true) AS SELECT 1 AS a; "
            "GRANT SELECT ON core.v_la TO sun_reader", "quan he la core.v_la (v)")
        pha("ham la trong core", "CREATE FUNCTION core.f() RETURNS int LANGUAGE sql AS 'SELECT 1'", "ham la core.f()")
        pha("ham SECURITY DEFINER trong core_tms", "ALTER FUNCTION core_tms.clean_text(text) SECURITY DEFINER",
            "ham core_tms.clean_text(text) la SECURITY DEFINER")
        pha("GRANT bang public cho PUBLIC", "CREATE TABLE public.hr AS SELECT 'Nguyen'::text AS n; "
            "GRANT USAGE ON SCHEMA public TO PUBLIC; GRANT SELECT ON public.hr TO PUBLIC", "public.hr",
            fix="DROP TABLE public.hr; REVOKE USAGE ON SCHEMA public FROM PUBLIC", leak="SELECT n FROM public.hr;")
        # Dung lai tu thu quyen PUBLIC tren public (bang con do nen van SAI vi quan he la, nhung khong con doc duoc)
        core("CREATE TABLE public.hr AS SELECT 'Nguyen'::text AS n; GRANT USAGE ON SCHEMA public TO PUBLIC; "
             "GRANT SELECT ON public.hr TO PUBLIC")
        check("dung lai khi public co bang cap PUBLIC -> 0", run() == 0)
        rc, out, err = reader("SELECT n FROM public.hr;")
        check("dung lai thu quyen PUBLIC tren public %r" % err, rc != 0 and "permission denied" in err)
        e = errs()
        check("bang public con do -> van SAI %s" % e, e != [] and all("public.hr" in x for x in e))
        core("DROP TABLE public.hr")
        check("xoa bang public -> DAT", errs() == [])
        pha("USAGE public cho sun_reader", "GRANT USAGE ON SCHEMA public TO sun_reader", "USAGE schema public")
        pha("quyen ghi core_tms", "GRANT INSERT ON core_tms.dim_org TO sun_reader", "GHI duoc core_tms.dim_org")
        pha("quyen ghi view core", "GRANT UPDATE ON core.dim_org TO sun_reader", "GHI duoc core.dim_org")
        pha("thieu SELECT core_djvn", "REVOKE SELECT ON core_djvn.fact_defect FROM sun_reader",
            "khong SELECT duoc core_djvn.fact_defect")
        pha("thieu USAGE core", "REVOKE USAGE ON SCHEMA core FROM sun_reader", "khong co USAGE tren core")
        pha("quyen cap DB sun_core", "GRANT CREATE ON DATABASE sun_core TO sun_reader", "doi tuong dung chung cum",
            fix="REVOKE CREATE ON DATABASE sun_core FROM sun_reader")
        # Quyen o sun_core ngoai core_*: build_core --check (tren raw) cung phai thay
        core("CREATE TABLE public.hr2 AS SELECT 1 AS a; GRANT SELECT ON public.hr2 TO sun_reader")
        e = bc._check_reader(DB)
        check("quyen public.hr2 o sun_core -> build_core kiem quyen bao %s" % e,
              any("trong DB sun_core" in x for x in e))
        core("DROP TABLE public.hr2")
        check("xoa -> build_core kiem quyen rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])

        # ---- loi giua chung -> view cu doc duoc, ban cu nguyen
        # (a) phien dang doc giu khoa core_tms.dim_org -> DROP SCHEMA het lock_timeout -> ROLLBACK ca doi ban
        v0 = ver()
        os.environ["DW_BUILD_LOCK_TIMEOUT"] = "1s"
        hold = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d",
                                 "dbname=sun_core application_name=sun_test_giu", "-X", "-q", "-c",
                                 "BEGIN; LOCK TABLE core_tms.dim_org IN ACCESS SHARE MODE; SELECT pg_sleep(60);"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                if core("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE "
                        "a.application_name = 'sun_test_giu' AND l.relation = 'core_tms.dim_org'::regclass") == ["1"]:
                    break
                time.sleep(0.2)
            e = build_err()
            check("khoa bang dang doc -> CoreError lock timeout: %s" % e[-200:], "lock timeout" in e)
            check("khoa bang -> ban cu nguyen", ver() == v0)
            rc, out, err = reader("SELECT factory || ':' || count(*) FROM core.fact_production_scan GROUP BY factory "
                                  "ORDER BY 1;")
            check("khoa bang -> view cu van doc duoc %r %r" % (out, err), rc == 0 and out.split() == ["DJVN1:4", "FAC01:3"])
        finally:
            core("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'sun_test_giu'")
            hold.wait(timeout=60)
            os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        # (b) loi giua transaction doi ban (sau DROP + RENAME) -> ROLLBACK
        real_view = bsc.view_sql
        bsc.view_sql = lambda cols: real_view(cols) + "SELECT loi_co_y FROM khong_co;\n"
        try:
            e = build_err()
        finally:
            bsc.view_sql = real_view
        check("loi giua doi ban -> CoreError %s" % e[-200:], "doi ban sun_core" in e and "khong_co" in e)
        check("loi giua doi ban -> ban cu nguyen", ver() == v0)
        rc, out, err = reader("SELECT count(*) FROM core.fact_production_scan;")
        check("loi giua doi ban -> view cu doc duoc %r %r" % (out, err), rc == 0 and out == "7")
        # (c) pg_dump khong lay duoc khoa bang nguon -> dung loi, ban cu nguyen
        os.environ["DW_BUILD_LOCK_TIMEOUT"] = "1s"
        hold = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d",
                                 "dbname=%s application_name=sun_test_giu" % DJVN, "-X", "-q", "-c",
                                 "BEGIN; LOCK TABLE mes_core.dim_org IN ACCESS EXCLUSIVE MODE; SELECT pg_sleep(60);"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                if lr.psql("SELECT count(*) FROM pg_stat_activity WHERE application_name = 'sun_test_giu' "
                           "AND state = 'active'") == ["1"]:
                    break
                time.sleep(0.2)
            e = build_err()
            check("pg_dump het cho khoa -> CoreError: %s" % e[-200:], "dump raw_djvn_20260918" in e)
            check("pg_dump loi -> ban cu nguyen", ver() == v0)
        finally:
            lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'sun_test_giu'")
            hold.wait(timeout=60)
            os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        check("dung lai sau loi -> 0 va DAT", run() == 0 and errs() == [] and chk() == 0)
        check("build_core --check hai nguon van DAT cuoi bo", bc.main(["--check"]) == 0)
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
