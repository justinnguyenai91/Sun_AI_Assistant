# -*- coding: utf-8 -*-
"""B27b/B27d — role chi doc sun_reader, phan LACH QUYEN: quyen theo cot, doi tuong sun_reader so huu, doi tuong la
trong mes_core (view/matview/ham SECURITY DEFINER/policy/bang).

Tach tu test_dw_reader.py (B20d, ca giu nguyen) — bo do mat 1.310-1.372 s (~90% tran 25 phut) khi tang 1 chay song
song, vuot quy tac 15 phut. Phan con lai (doc/ghi co ban, mat khau SCRAM, dot bien ho quyen, thanh vien role he
thong, cau hinh rieng DB, ensure_reader song song, large object, DB khac, event trigger, mat khau trong log Postgres)
o test_dw_reader.py — chia theo so lan check_db/--check (~10 s/lan) de hai nua ~ ngang nhau.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp. Khong dung sun_dw.
Dang nhap sun_reader qua socket trong container (pg_hba cua image: local trust) -> khong can mat khau o day.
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


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_reader_lach_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS + (bc.READER_PW_ENV,)}
    os.environ.pop(bc.READER_PW_ENV, None)
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        q = E.q
        E.seed_base()
        # t_hr_employee is part of raw_dim_schema.sql since KHOAN-412: insert a person, do not recreate the table
        E.ins("t_hr_employee", i_hr_employee_id=1, i_user_last_name="Nguyen")
        # Diem xuat phat nhu cuoi nua dau: da dung mot lan (role co, quyen dung). Khong them ca kiem o day de tong
        # so ca hai file = so ca cua bo goc
        bc.build_db(DB, "FAC01")

        def reader(sql, db=DB):
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", bc.READER_ROLE, "-d", db, "-X", "-q", "-A", "-t",
                    "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
            return r.returncode, r.stdout.strip(), r.stderr.strip()

        # ---- vong 3: quyen theo COT va doi tuong do sun_reader so huu (ca L6, L6b, L4b cua tester)
        q("ALTER TABLE public.t_hr_employee ADD COLUMN i_user_note text")
        read_hr = "SELECT i_user_last_name FROM public.t_hr_employee LIMIT 1;"
        drop_raw = ("SET default_transaction_read_only = off; BEGIN; DROP TABLE public.t_hr_employee; "
                    "SELECT 'xoa_duoc'; ROLLBACK;")

        def lach(name, bad_sql, probe, want, undo_sql=None):
            """Lach that (probe chay duoc) -> kiem quyen + --check SAI; dung lai -> probe bi chan, kiem quyen rong."""
            q(bad_sql)
            rc, out, err = reader(probe)
            check("%s: (chung minh) dang lach duoc %r %r" % (name, out, err), rc == 0 and out in ("Nguyen", "xoa_duoc"))
            e = bc._check_reader(DB)
            check("%s -> kiem quyen bao %r: %s" % (name, want, e), any(want in x for x in e))
            check("%s -> --check SAI" % name, E.chk() == 1)
            bc.build_db(DB, "FAC01")
            rc, out, err = reader(probe)
            check("%s -> dung lai chan duoc: %r" % (name, err), rc != 0 and "Nguyen" not in out and "xoa_duoc" not in out)
            check("%s -> dung lai kiem quyen rong %s" % (name, bc._check_reader(DB)), bc._check_reader(DB) == [])
            if undo_sql:
                q(undo_sql)
                bc.build_db(DB, "FAC01")
            check("%s -> hoan tac xong rong %s" % (name, bc._check_reader(DB)), bc._check_reader(DB) == [])

        lach("L6 quyen COT HR cho sun_reader",
             "GRANT USAGE ON SCHEMA public TO sun_reader; "
             "GRANT SELECT (i_user_last_name) ON public.t_hr_employee TO sun_reader", read_hr, "public.t_hr_employee")
        lach("L6b quyen COT HR cho PUBLIC",
             "GRANT USAGE ON SCHEMA public TO PUBLIC; "
             "GRANT SELECT (i_user_last_name) ON public.t_hr_employee TO PUBLIC", read_hr, "public.t_hr_employee")
        # Chi USAGE schema (chua bang nao): van SAI — mot GRANT cot/bang sau do la lo ngay
        lach("USAGE public cho sun_reader", "GRANT USAGE ON SCHEMA public TO sun_reader; "
             "GRANT SELECT (i_user_last_name) ON public.t_hr_employee TO sun_reader", read_hr, "USAGE schema public")
        lach("L4b chu schema public la sun_reader", "ALTER SCHEMA public OWNER TO sun_reader", drop_raw,
             "so huu", "ALTER SCHEMA public OWNER TO pg_database_owner")
        # So huu doi tuong khac (ham, kieu, DB) cung bao SAI; dung lai tra ve CURRENT_USER
        for name, bad in (("ham", "CREATE FUNCTION public.f_sun_test() RETURNS int LANGUAGE sql AS 'SELECT 1'; "
                                  "ALTER FUNCTION public.f_sun_test() OWNER TO sun_reader"),
                          ("kieu", "CREATE TYPE public.k_sun_test AS (a int); ALTER TYPE public.k_sun_test OWNER TO sun_reader"),
                          ("DB", "ALTER DATABASE postgres OWNER TO sun_reader")):
            q(bad)
            e = bc._check_reader(DB)
            check("so huu %s -> kiem quyen bao %s" % (name, e), any("so huu" in x for x in e))
            bc.build_db(DB, "FAC01")
            check("so huu %s -> dung lai tra ve, rong %s" % (name, bc._check_reader(DB)), bc._check_reader(DB) == [])
        check("DB postgres khong con thuoc sun_reader",
              q("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = 'postgres'") != ["sun_reader"])
        check("sau vong 3 check_db rong %s" % E.errs(), E.errs() == [])

        # ---- B27d (a): doi tuong la trong mes_core. View/matview/ham SECURITY DEFINER do superuser tao chay bang
        # quyen chu -> sun_reader doc HR qua chung ma khong can quyen gi tren public.
        def la(name, bad_sql, probe, want, leaks=True):
            q(bad_sql)
            if leaks:
                rc, out, err = reader(probe)
                check("%s: (chung minh) dang lach duoc %r %r" % (name, out, err), rc == 0 and "Nguyen" in out)
            e = E.errs()
            check("%s -> check_db bao %r: %s" % (name, want, e), any(want in x for x in e))
            check("%s -> --check SAI" % name, E.chk() == 1)
            bc.build_db(DB, "FAC01")
            rc, out, err = reader(probe)
            check("%s -> dung lai chan duoc %r" % (name, err), rc != 0 or "Nguyen" not in out)
            check("%s -> dung lai check_db rong %s" % (name, E.errs()), E.errs() == [])

        la("V1 view doi ten cot HR", "CREATE VIEW mes_core.v_hr AS SELECT i_user_last_name AS ten FROM "
           "public.t_hr_employee; GRANT SELECT ON mes_core.v_hr TO sun_reader", "SELECT ten FROM mes_core.v_hr;",
           "quan he la mes_core.v_hr")
        la("V2 matview HR", "CREATE MATERIALIZED VIEW mes_core.v_hr AS SELECT i_user_last_name AS ten FROM "
           "public.t_hr_employee; GRANT SELECT ON mes_core.v_hr TO sun_reader", "SELECT ten FROM mes_core.v_hr;",
           "quan he la mes_core.v_hr")
        la("F1 ham SECURITY DEFINER", "CREATE FUNCTION mes_core.f_hr() RETURNS SETOF text LANGUAGE sql SECURITY "
           "DEFINER AS 'SELECT i_user_last_name FROM public.t_hr_employee'", "SELECT * FROM mes_core.f_hr();",
           "ham la mes_core.f_hr()")
        la("F1b clean_text doi thanh SECURITY DEFINER", "ALTER FUNCTION mes_core.clean_text(text) SECURITY DEFINER",
           "SELECT 'Nguyen' WHERE false;", "clean_text", leaks=False)
        la("R1 policy tren dim_org", "ALTER TABLE mes_core.dim_org ENABLE ROW LEVEL SECURITY; CREATE POLICY p_hr ON "
           "mes_core.dim_org FOR SELECT USING (true)", "SELECT 'Nguyen' WHERE false;", "policy p_hr", leaks=False)
        la("bang la trong mes_core", "CREATE TABLE mes_core.t_la AS SELECT i_user_last_name FROM public.t_hr_employee; "
           "GRANT SELECT ON mes_core.t_la TO sun_reader",
           "SELECT * FROM mes_core.t_la;", "quan he la mes_core.t_la")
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
