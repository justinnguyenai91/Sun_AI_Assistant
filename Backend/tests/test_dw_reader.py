# -*- coding: utf-8 -*-
"""B27b — role chi doc sun_reader: doc duoc mes_core, KHONG doc duoc raw (public, co bang nhan su tu B27a), khong ghi.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp. Khong dung sun_dw.
Dang nhap sun_reader qua socket trong container (pg_hba cua image: local trust) -> khong can mat khau o day;
mat khau TCP (scram) la viec cua B10.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from _fact_base import DB, ENV_KEYS, IMAGE, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---- phan thuan
check("ten role hang so", bc.READER_ROLE == "sun_reader" and bc.READER_PW_ENV == "DW_READER_PASSWORD")
check("GRANT_TAIL noi sau RENAME (cuoi kich ban), truoc COMMIT cua _psql_script",
      bc.load_sql().rstrip().lower().endswith("rename to mes_core;")
      and "commit" not in bc.GRANT_TAIL.lower())


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_reader_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS + (bc.READER_PW_ENV,)}
    os.environ.pop(bc.READER_PW_ENV, None)
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        q = E.q
        E.seed_base()
        q("CREATE TABLE public.t_hr_employee (i_user_last_name text)")
        q("INSERT INTO public.t_hr_employee VALUES ('Nguyen')")

        def reader(sql, db=DB):
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", bc.READER_ROLE, "-d", db, "-X", "-q", "-A", "-t",
                    "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
            return r.returncode, r.stdout.strip(), r.stderr.strip()

        def errs():
            return [e for e in E.errs() if bc.READER_ROLE in e]

        # Chua dung lan nao: role chua co -> --check phai SAI
        check("chua dung -> role khong ton tai %s" % errs(), any("khong ton tai" in e for e in errs()))

        for lan in (1, 2):
            bc.build_db(DB, "FAC01")
            check("lan %d check_db rong %s" % (lan, E.errs()), E.errs() == [])
            rc, out, err = reader("SELECT count(*) FROM mes_core.dim_org;")
            check("lan %d sun_reader doc mes_core: %r %r" % (lan, out, err), rc == 0 and out == "1")
            rc, out, err = reader("SELECT count(*) FROM mes_core.fact_production_scan;")
            check("lan %d sun_reader doc fact: %r %r" % (lan, out, err), rc == 0 and out == "3")
            rc, out, err = reader("SELECT i_user_last_name FROM public.t_hr_employee;")
            check("lan %d public.t_hr_employee bi tu choi: %r" % (lan, err),
                  rc != 0 and "permission denied" in err and "Nguyen" not in out)
            rc, out, err = reader("SELECT count(*) FROM public.t_md_line;")
            check("lan %d bang raw khac cung bi tu choi: %r" % (lan, err), rc != 0 and "permission denied" in err)
            rc, out, err = reader("INSERT INTO mes_core.dim_org (factory) VALUES ('FAC01');")
            check("lan %d ghi mes_core bi tu choi: %r" % (lan, err),
                  rc != 0 and ("read-only" in err or "permission denied" in err))
            # Tat read-only trong phien van khong ghi duoc: chan bang quyen, khong chi bang tham so phien
            rc, out, err = reader("SET default_transaction_read_only = off; DELETE FROM mes_core.dim_org;")
            check("lan %d tat read-only van khong xoa duoc: %r" % (lan, err), rc != 0 and "permission denied" in err)
            rc, out, err = reader("SET default_transaction_read_only = off; CREATE TABLE mes_core.x (a int);")
            check("lan %d khong tao bang trong mes_core: %r" % (lan, err), rc != 0 and "permission denied" in err)
            check("lan %d mes_core con nguyen" % lan, q("SELECT count(*) FROM mes_core.dim_org") == ["1"])
        r = q("SELECT rolsuper::text || rolcreatedb::text || rolcreaterole::text || rolcanlogin::text || '|' || "
              "array_to_string(rolconfig, ',') FROM pg_roles WHERE rolname = 'sun_reader'")
        check("thuoc tinh role %s" % r, r == ["falsefalsefalsetrue|default_transaction_read_only=on"])
        # Gioi han da biet (ghi cho B10): role thuong van doc pg_catalog -> thay TEN cot HR, khong thay noi dung
        rc, out, err = reader("SELECT count(*) FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                              "WHERE c.relname = 't_hr_employee' AND a.attname = 'i_user_last_name';")
        check("biet truoc: ten cot HR van hien qua pg_catalog %r %r" % (out, err), rc == 0 and out == "1")

        # Mat khau: vao role (dang SCRAM), khong vao log
        pw = secrets.token_hex(24)
        os.environ[bc.READER_PW_ENV] = pw
        buf = io.StringIO()
        h = logging.StreamHandler(buf)
        lg = logging.getLogger("build_core")
        lg.addHandler(h)
        lg.setLevel(logging.DEBUG)
        try:
            check("dung co mat khau -> 0", E.run() == 0)
            check("--check co mat khau -> 0", E.chk() == 0)
        finally:
            lg.removeHandler(h)
            lg.setLevel(logging.NOTSET)
        check("mat khau luu dang SCRAM",
              q("SELECT left(rolpassword, 14) FROM pg_authid WHERE rolname = 'sun_reader'") == ["SCRAM-SHA-256$"])
        check("mat khau khong vao log", pw not in buf.getvalue() and buf.getvalue() != "")
        os.environ.pop(bc.READER_PW_ENV, None)

        # ---- dot bien: moi kieu ho quyen -> kiem quyen bao loi; dung lai (hoac thu hoi tay) -> het loi.
        # _check_reader thay vi check_db day du (~10 s/lan): check_db chi noi them loi cua no (xem `full` ben duoi)
        def mut(name, bad_sql, want, fix_sql=None, full=False):
            q(bad_sql)
            e = bc._check_reader(DB)
            check("%s -> kiem quyen bao %r: %s" % (name, want, e), any(want in x for x in e))
            if full:
                check("%s -> check_db bao %s" % (name, want), any(want in x for x in errs()))
                check("%s -> --check SAI" % name, E.chk() == 1)
            if fix_sql:
                q(fix_sql)
            else:
                bc.build_db(DB, "FAC01")
            check("%s -> sua xong het loi %s" % (name, bc._check_reader(DB)), bc._check_reader(DB) == [])

        mut("GRANT SELECT bang HR", "GRANT SELECT ON public.t_hr_employee TO sun_reader", "doc duoc ngoai mes_core",
            "REVOKE SELECT ON public.t_hr_employee FROM sun_reader", full=True)
        check("thu hoi tay xong --check DAT", E.chk() == 0)
        mut("GRANT SELECT bang HR cho PUBLIC", "GRANT SELECT ON public.t_hr_employee TO PUBLIC",
            "public.t_hr_employee")
        mut("thieu SELECT dim_org", "REVOKE SELECT ON mes_core.dim_org FROM sun_reader", "khong SELECT duoc mes_core.dim_org")
        mut("thieu USAGE mes_core", "REVOKE USAGE ON SCHEMA mes_core FROM sun_reader", "khong co USAGE")
        mut("GRANT INSERT", "GRANT INSERT ON mes_core.fact_defect TO sun_reader", "GHI duoc mes_core.fact_defect",
            "REVOKE INSERT ON mes_core.fact_defect FROM sun_reader")
        mut("GRANT DELETE", "GRANT DELETE ON mes_core.dim_org TO sun_reader", "GHI duoc mes_core.dim_org")
        mut("superuser", "ALTER ROLE sun_reader SUPERUSER", "la superuser")
        mut("createrole", "ALTER ROLE sun_reader CREATEROLE", "la createrole")
        mut("mat read-only", "ALTER ROLE sun_reader RESET default_transaction_read_only", "default_transaction_read_only")
        # Role mat han: DROP OWNED thu moi quyen trong DB nay (quyen chi nam o day), roi DROP ROLE
        mut("role khong ton tai", "DROP OWNED BY sun_reader; DROP ROLE sun_reader", "khong ton tai", full=True)
        check("tao lai role xong check_db rong %s" % E.errs(), E.errs() == [])
        rc, out, err = reader("SELECT count(*) FROM mes_core.dim_org;")
        check("sau khi tao lai role doc duoc %r %r" % (out, err), rc == 0 and out == "1")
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
