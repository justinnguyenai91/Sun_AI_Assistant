# -*- coding: utf-8 -*-
"""B27b — role chi doc sun_reader: doc duoc mes_core, KHONG doc duoc raw (public, co bang nhan su tu B27a), khong ghi.

Nua nay: phan thuan, doc/ghi co ban hai lan dung, mat khau SCRAM khong vao log, dot bien ho quyen, thanh vien role he
thong, cau hinh rieng DB, ensure_reader song song, large object, quyen o DB khac, event trigger, mat khau khong lot
vao log Postgres. Quyen theo cot, doi tuong sun_reader so huu va doi tuong la trong mes_core tach sang
test_dw_reader_lach.py (B20d, ca giu nguyen) — ca bo mot file mat 1.310-1.372 s (~90% tran 25 phut) khi tang 1 chay
song song, vuot quy tac 15 phut. Chia theo so lan check_db/--check (~10 s/lan), khong theo chu de.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp. Khong dung sun_dw.
Dang nhap sun_reader qua socket trong container (pg_hba cua image: local trust) -> khong can mat khau o day;
mat khau TCP (scram) la viec cua B10.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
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


# B27b vong 2 (dot bien M2): GRANT_TAIL phai di CUNG mot lan psql voi RENAME, truoc COMMIT. Chan subprocess.run
# (ca lr.psql lan _psql_script deu qua day) -> dem so lan goi va xem input cua lan dung.
def _capture_build():
    calls = []

    class _P:
        returncode, stdout, stderr = 0, "", ""

    def fake_run(args, **kw):
        calls.append((list(args), kw.get("input")))
        return _P()

    real_run, real_ens = bc.subprocess.run, bc.ensure_reader
    bc.subprocess.run, bc.ensure_reader = fake_run, (lambda: None)
    try:
        bc.build_db("raw_tms_20260918", "FAC01")
    finally:
        bc.subprocess.run, bc.ensure_reader = real_run, real_ens
    return calls


_calls = _capture_build()
check("build_db goi psql dung MOT lan (%d)" % len(_calls), len(_calls) == 1)
_inp = (_calls[0][1] or "") if _calls else ""
_lo = _inp.lower()
_i_ren = _lo.rfind("alter schema mes_core_new rename to mes_core;")
_i_tail = _inp.find(bc.GRANT_TAIL)
_i_commit = _lo.rfind("commit;")
check("GRANT_TAIL cung input voi RENAME, sau RENAME, truoc COMMIT (%d < %d < %d)" % (_i_ren, _i_tail, _i_commit),
      0 <= _i_ren < _i_tail < _i_commit and _lo.lstrip().startswith("begin;")
      and _lo.count("commit;") == 1 and _inp.rstrip().lower().endswith("commit;")
      and "-f" in (_calls[0][0] if _calls else []))


# B27d (e): che mat khau trong stderr ca dang nguyen lan dang da escape trong literal SQL
_pw = "ab'c1'2"
_err = "ERROR: x\nLINE 1: ALTER ROLE sun_reader PASSWORD 'ab''c1''2';\nDETAIL: ab'c1'2"
_red = bc._redact(_err, _pw) if hasattr(bc, "_redact") else _err
check("_redact che ca dang nguyen lan dang escape: %r" % _red,
      _pw not in _red and _pw.replace("'", "''") not in _red and "***" in _red)
check("_redact khong mat khau -> giu nguyen", (bc._redact("loi x", "") if hasattr(bc, "_redact") else "") == "loi x")

# B27d (a): core_*.sql khong tao ham/view/matview/policy ngoai danh sach cho phep
_sql_code = "\n".join(ln.split("--", 1)[0] for ln in bc.load_sql().lower().splitlines())
_made = re.findall(r"create\s+(?:or\s+replace\s+)?(function|view|materialized\s+view|policy|procedure)\s+([a-z_0-9.\"]+)",
                   _sql_code)
check("core_*.sql chi tao ham/view trong danh sach cho phep %s" % _made,
      [re.sub(r"\s+", " ", k) + " " + nm for k, nm in _made]
      == ["function mes_core_new.%s" % f.split("(")[0] for f in sorted(getattr(bc, "CORE_FUNCTIONS_OK", {}))])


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
        # t_hr_employee is part of raw_dim_schema.sql since KHOAN-412: insert a person, do not recreate the table
        E.ins("t_hr_employee", i_hr_employee_id=1, i_user_last_name="Nguyen")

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

        # ---- vong 2 (1): thanh vien role he thong -> chay lenh shell / doc file may chu. Chung minh lo that truoc
        prog = ("SET default_transaction_read_only = off; CREATE TEMP TABLE t (a text); "
                "COPY t FROM PROGRAM 'id'; SELECT count(*) FROM t;")
        q("GRANT pg_execute_server_program TO sun_reader")
        rc, out, err = reader(prog)
        check("(dung de chung minh) thanh vien pg_execute_server_program chay duoc shell: %r %r" % (out, err),
              rc == 0 and out == "1")
        e = bc._check_reader(DB)
        check("thanh vien pg_execute_server_program -> kiem quyen bao %s" % e, any("thanh vien" in x for x in e))
        check("thanh vien pg_execute_server_program -> --check SAI", E.chk() == 1)
        bc.build_db(DB, "FAC01")
        check("dung lai thu hoi thanh vien %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        rc, out, err = reader(prog)
        check("sau dung lai khong chay duoc shell: %r" % err, rc != 0 and "permission denied" in err)
        q("CREATE ROLE sun_test_nhom NOLOGIN")
        for g, opt in (("pg_read_server_files", ""), ("pg_read_all_settings", ""), ("pg_read_all_data", " WITH ADMIN OPTION"),
                       ("sun_test_nhom", "")):
            mut("thanh vien %s%s" % (g, opt), "GRANT %s TO sun_reader%s" % (g, opt), "thanh vien %s" % g)
        # Nhieu role cung luc, mot lan dung thu het
        q("GRANT pg_monitor, pg_signal_backend, sun_test_nhom TO sun_reader")
        bc.build_db(DB, "FAC01")
        check("nhieu thanh vien -> dung lai thu het", q("SELECT count(*) FROM pg_auth_members m JOIN pg_roles r "
                                                          "ON r.oid = m.member WHERE r.rolname = 'sun_reader'") == ["0"])

        # ---- vong 2 (2): cau hinh rieng theo DB de read-only (uu tien hon cau hinh chung cua role)
        mut("read-only off rieng DB raw", "ALTER ROLE sun_reader IN DATABASE %s SET default_transaction_read_only = off"
            % DB, "cau hinh rieng DB", full=True)
        mut("cau hinh rieng DB postgres", "ALTER ROLE sun_reader IN DATABASE postgres SET work_mem = '64MB'",
            "cau hinh rieng DB")
        check("sau dung lai khong con cau hinh rieng DB",
              q("SELECT count(*) FROM pg_db_role_setting s JOIN pg_roles r ON r.oid = s.setrole "
                "WHERE r.rolname = 'sun_reader' AND s.setdatabase <> 0") == ["0"])

        # ---- vong 2 (4): ensure_reader song song (4 luong), ca khi role chua co lan khi da co
        def song_song(label):
            res = []

            def one():
                try:
                    bc.ensure_reader()
                    res.append("ok")
                except bc.CoreError as ex:
                    res.append(str(ex)[-200:])
            ts = [threading.Thread(target=one) for _ in range(4)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            check("%s: 4 luong ensure_reader deu xong %s" % (label, [r for r in res if r != "ok"]),
                  res == ["ok"] * 4)

        for vong in range(3):
            q("DROP OWNED BY sun_reader; DROP ROLE sun_reader")
            song_song("vong %d tao moi" % vong)
            song_song("vong %d da co" % vong)
        bc.build_db(DB, "FAC01")
        check("sau song song check_db rong %s" % E.errs(), E.errs() == [])

        # ---- B27d (b): large object. Khong nam trong schema nao -> GRANT tren LO lot moi kiem bang/cot
        def lo_new():
            return q("SELECT lo_from_bytea(0, convert_to('Nguyen HR', 'UTF8'))")[0]

        for name, grant in (("L1 LO cho sun_reader", "sun_reader"), ("L2 LO cho PUBLIC", "PUBLIC")):
            lo = lo_new()
            q("GRANT SELECT ON LARGE OBJECT %s TO %s" % (lo, grant))
            probe = "SELECT convert_from(lo_get(%s), 'UTF8');" % lo
            rc, out, err = reader(probe)
            check("%s: (chung minh) doc duoc %r %r" % (name, out, err), rc == 0 and "Nguyen" in out)
            e = bc._check_reader(DB)
            check("%s -> kiem quyen bao large object: %s" % (name, e), any("large object" in x for x in e))
            check("%s -> --check SAI" % name, E.chk() == 1)
            bc.build_db(DB, "FAC01")
            rc, out, err = reader(probe)
            check("%s -> dung lai chan duoc %r" % (name, err), rc != 0 and "permission denied" in err)
            check("%s -> dung lai kiem quyen rong %s" % (name, bc._check_reader(DB)), bc._check_reader(DB) == [])
            q("SELECT lo_unlink(%s)" % lo)
        lo = lo_new()
        q("ALTER LARGE OBJECT %s OWNER TO sun_reader" % lo)
        e = bc._check_reader(DB)
        check("LO so huu boi sun_reader -> bao: %s" % e, any("large object" in x or "so huu" in x for x in e))
        bc.build_db(DB, "FAC01")
        check("LO so huu -> dung lai rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        q("SELECT lo_unlink(%s)" % lo)

        # ---- B27d (c): quyen/so huu o DB KHAC trong cum (check_db chay tren DB raw van phai thay)
        lr.psql("CREATE TABLE public.hr_copy AS SELECT 'Nguyen'::text AS n; GRANT SELECT ON public.hr_copy TO sun_reader",
                "postgres")
        rc, out, err = reader("SELECT n FROM public.hr_copy;", "postgres")
        check("D1 (chung minh) doc HR o DB postgres %r %r" % (out, err), rc == 0 and out == "Nguyen")
        e = bc._check_reader(DB)
        check("D1 quyen o DB postgres -> bao: %s" % e, any("DB postgres" in x for x in e))
        check("D1 -> --check SAI", E.chk() == 1)
        lr.psql("DROP TABLE public.hr_copy", "postgres")
        check("D1 go xong rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        for name, bad, undo in (
                ("D2 GRANT CONNECT/CREATE DB postgres", "GRANT CREATE ON DATABASE postgres TO sun_reader",
                 "REVOKE CREATE ON DATABASE postgres FROM sun_reader"),
                ("D3 EXECUTE ham trong DB raw", "GRANT EXECUTE ON FUNCTION pg_catalog.lo_import(text) TO sun_reader",
                 "REVOKE EXECUTE ON FUNCTION pg_catalog.lo_import(text) FROM sun_reader")):
            q(bad)
            e = bc._check_reader(DB)
            check("%s -> bao: %s" % (name, e), any("quyen" in x for x in e))
            q(undo)
            check("%s -> go xong rong %s" % (name, bc._check_reader(DB)), bc._check_reader(DB) == [])
        # DB raw khac (nguon kia / ban cu) co mes_core cap cho sun_reader la hop le; bang public o do thi khong
        other = "raw_djvn_20260918"
        lr.psql("CREATE DATABASE %s" % other)
        lr.psql("CREATE SCHEMA mes_core; CREATE TABLE mes_core.dim_org (a int); CREATE TABLE public.t_hr (n text); "
                "GRANT USAGE ON SCHEMA mes_core TO sun_reader; GRANT SELECT ON ALL TABLES IN SCHEMA mes_core TO "
                "sun_reader", other)
        check("DB raw khac: quyen mes_core hop le -> rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        lr.psql("GRANT SELECT ON public.t_hr TO sun_reader", other)
        e = bc._check_reader(DB)
        check("DB raw khac: quyen bang public -> bao: %s" % e, any(other in x for x in e))
        lr.psql("REVOKE SELECT ON public.t_hr FROM sun_reader", other)
        check("DB raw khac: go xong rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        lr.psql("DROP OWNED BY sun_reader", other)
        lr.psql("DROP DATABASE %s" % other)
        # B30c: trong sun_core, quyen tren bang cha phan vung (p) + phan vung (r) cua eq_tms/eq_djvn va view cua eq la
        # hop le; bang thuong trong eq hay view trong eq_tms thi khong
        lr.psql("CREATE DATABASE %s" % bc.SUN_CORE_DB)
        lr.psql("CREATE SCHEMA eq_tms; CREATE SCHEMA eq; CREATE TABLE eq_tms.thong_so (ngay_vn date NOT NULL, a int) "
                "PARTITION BY RANGE (ngay_vn); CREATE TABLE eq_tms.p_2026_09 PARTITION OF eq_tms.thong_so FOR VALUES "
                "FROM ('2026-09-01') TO ('2026-10-01'); CREATE VIEW eq.thong_so WITH (security_invoker = true) AS "
                "SELECT a FROM eq_tms.thong_so; GRANT USAGE ON SCHEMA eq, eq_tms TO sun_reader; GRANT SELECT ON "
                "eq_tms.thong_so, eq_tms.p_2026_09, eq.thong_so TO sun_reader", bc.SUN_CORE_DB)
        e = bc._check_reader(DB)
        check("B30c: quyen eq_tms (p + r) / eq (v) trong sun_core hop le -> rong %s" % e, e == [])
        for name, bad, undo in (
                ("bang thuong trong eq", "CREATE TABLE eq.t_hr (n text); GRANT SELECT ON eq.t_hr TO sun_reader",
                 "DROP TABLE eq.t_hr"),
                ("view trong eq_tms", "CREATE VIEW eq_tms.v AS SELECT 1 AS a; GRANT SELECT ON eq_tms.v TO sun_reader",
                 "DROP VIEW eq_tms.v")):
            lr.psql(bad, bc.SUN_CORE_DB)
            e = bc._check_reader(DB)
            check("B30c: %s co quyen -> bao: %s" % (name, e), any("trong DB sun_core" in x for x in e))
            lr.psql(undo, bc.SUN_CORE_DB)
        check("B30c: go xong rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        lr.psql("DROP OWNED BY sun_reader", bc.SUN_CORE_DB)
        lr.psql("DROP DATABASE %s" % bc.SUN_CORE_DB)
        check("sau B27d check_db rong %s" % E.errs(), E.errs() == [])

        # B27d vong 2 (iv): event trigger chay voi MOI DDL, ke ca DDL cua sun_reader (tu tat read-only, TEMP mac
        # dinh) -> goi duoc ham secdef va lo HR qua NOTICE. Kho khong dung event trigger -> co la SAI.
        q("CREATE FUNCTION public.f_evt_test() RETURNS event_trigger LANGUAGE plpgsql AS 'BEGIN NULL; END'")
        q("CREATE EVENT TRIGGER evt_sun_test ON ddl_command_start EXECUTE FUNCTION public.f_evt_test()")
        e = E.errs()
        check("event trigger -> check_db bao: %s" % e, any("event trigger evt_sun_test" in x for x in e))
        q("DROP EVENT TRIGGER evt_sun_test; DROP FUNCTION public.f_evt_test()")
        check("DROP event trigger -> check_db rong %s" % E.errs(), E.errs() == [])

        # ---- vong 2 (3): ALTER ROLE ... PASSWORD loi -> Postgres khong ghi cau lenh (kem mat khau) vao log.
        # passwordcheck co san trong image (khong cai them), chi nap cho phien sun_dw cua container tam nay:
        # mat khau toan chu so -> "must contain both letters and nonletters" -> ALTER ROLE loi that.
        q("ALTER ROLE sun_dw SET session_preload_libraries = 'passwordcheck'")
        # B27d (e): mat khau co dau nhay -> trong SQL la dang da escape ('') -> phai che ca hai dang
        pw_bad = "%s'%s" % (str(secrets.randbelow(10 ** 15)).zfill(15), str(secrets.randbelow(10 ** 15)).zfill(15))
        pw_esc = pw_bad.replace("'", "''")
        os.environ[bc.READER_PW_ENV] = pw_bad
        try:
            bc.ensure_reader()
            check("mat khau yeu phai lam ensure_reader loi", False)
        except bc.CoreError as ex:
            check("ensure_reader loi vi passwordcheck, che mat khau: %s" % str(ex)[-150:],
                  "letters" in str(ex) and pw_bad not in str(ex) and pw_esc not in str(ex))
        finally:
            os.environ.pop(bc.READER_PW_ENV, None)
            q("ALTER ROLE sun_dw RESET session_preload_libraries")
        lg_all = sh(["docker", "logs", cname])
        dl = (lg_all.stdout or "") + (lg_all.stderr or "")
        check("docker logs co loi passwordcheck (ca thu co tac dung)", "letters and nonletters" in dl)
        check("docker logs KHONG chua mat khau thu (ca dang escape)", pw_bad not in dl and pw_esc not in dl)

        # B27d (e): log_min_duration_statement = 0 ghi MOI cau lenh kem thoi gian, ke ca ALTER ROLE ... PASSWORD
        # thanh cong (log_statement = none khong chan duoc). Bat cho sun_dw trong container tam roi dat mat khau.
        q("ALTER ROLE sun_dw SET log_min_duration_statement = 0")
        pw_ok = "Ab1'" + secrets.token_hex(16)
        os.environ[bc.READER_PW_ENV] = pw_ok
        try:
            bc.ensure_reader()
        finally:
            os.environ.pop(bc.READER_PW_ENV, None)
            q("ALTER ROLE sun_dw RESET log_min_duration_statement")
        lg_all = sh(["docker", "logs", cname])
        dl = (lg_all.stdout or "") + (lg_all.stderr or "")
        check("log_min_duration_statement co tac dung (log co 'duration:')", "duration:" in dl)
        check("log_min_duration_statement=0: docker logs KHONG chua mat khau",
              pw_ok not in dl and pw_ok.replace("'", "''") not in dl)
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
