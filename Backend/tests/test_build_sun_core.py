# -*- coding: utf-8 -*-
"""B03g — DB sun_core gop hai nha may (build_sun_core): dem khop nguon, factory hang so cat nhanh, quyen sun_reader.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp. Khong dung sun_dw.
Hai DB raw fixture raw_tms_20260918 / raw_djvn_20260918 cung schema, dung mes_core bang build_core. Id luot quet
hai nha may CO Y trung nhau (1001..1003) de chung minh view giu du. Moi ca pha: --check SAI (hoac dung bi tu choi)
truoc, sua / dung lai thi DAT sau.

B20e: bo cu 735 s (~64% tran) vuot quy tac 15 phut -> cac ca pha --check (ham pha) tach sang
test_build_sun_core_pha.py (ca giu nguyen). File nay giu phan thuan, ca dung / quyen / khoa / thieu bang / cot lech /
loi giua chung. Nen chung (container, hai DB raw, ham hoi sun_core) o _sun_core_base.py.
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
from _fact_base import DB, IMAGE, docker_ok, restore_env, sh  # noqa: E402
from _fact_base import late_exec, wait_mark  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, Hoi, start  # noqa: E402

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
check("ten hang", (bsc.CORE_DB, bsc.VIEW, bsc.SRC) == ("sun_core", "core", {"TMS": "core_tms", "DJVN": "core_djvn"})
      and set(bsc.SRC) == set(lr.LIVE))
check("schema tam chi mes_core va *_new", bsc.TMP_SCHEMAS == ("mes_core", "core_tms_new", "core_djvn_new"))
_cols = {t: [("factory", "text"), ("a_id", "bigint"), ("b", "text")] for t in bc.ALL_TABLES}
_v = bsc.view_sql(_cols)
# B10b-0c: + fact_serial_verification (bang moi, 31 -> 32); B10b-1a: + kg_tt_node, kg_tt_edge (-> 34)
check("view: 38 view security_invoker (B03v + fact_line_work_minutes, B08 + 6 facts_daily_*, B06 + kg_node, kg_edge, "
      "B09a + dim_period, B09c2a + fact_stock_period, B10b-0c + fact_serial_verification, B10b-1a + kg_tt_*, "
      "LEAD-44 + fact_scan_all_process, KHOAN-412 + fact_shift_workforce, KHOAN-76 + fact_serial_lot, fact_serial_defect)",
      _v.count("WITH (security_invoker = true)") == len(bc.ALL_TABLES) == 38
      and "CREATE VIEW %s.%s WITH" % (bsc._q("core"), bsc._q("dim_period")) in _v)
check("view: hang so nha may lay tu lr.LIVE, factory khong lay tu cot",
      _v.count("SELECT 'FAC01'::text AS factory, \"a_id\", \"b\" FROM \"core_tms\".") == 38
      and _v.count("SELECT 'DJVN1'::text AS factory, \"a_id\", \"b\" FROM \"core_djvn\".") == 38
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

# B20e: doi ban co hai khoi han cuoi (dau / truoc COMMIT); het gio -> giet LAP (dung chung bc.kill_build)
_seen = {}
_real_run = bsc._run
bsc._run = lambda args, app, what, input_text=None: _seen.update(input=input_text) or ""
try:
    bsc._script("SELECT 1;", "thu")
finally:
    bsc._run = _real_run
_inp = _seen.get("input") or ""
check("_script: khoi han cuoi dau ngay sau SET, truoc SQL; khoi cuoi ngay truoc COMMIT %r" % _inp[-200:],
      _inp.index(bc.GUARD_FIRST) < _inp.index("SELECT 1;") < _inp.index(bc.GUARD_LAST)
      and _inp.rstrip().endswith(bc.GUARD_LAST + " - khong COMMIT'; END IF; END$$;\nCOMMIT;")
      if bc.GUARD_FIRST in _inp and bc.GUARD_LAST in _inp else False)
_calls = []
_seq = [["1"], ["1"], ["0"]]
_real_psql, _real_sprun = lr.psql, subprocess.run


def _fake_psql(sql, db="postgres", timeout=None):
    # B05t: kill_build truyen timeout=KILL_CLIENT_TIMEOUT -> gia phai nhan tham so do
    _calls.append(sql)
    return _seq.pop(0) if len(_seq) > 1 else _seq[0]


def _timeout(*a, **kw):
    raise subprocess.TimeoutExpired(a[0] if a else "x", 1)


lr.psql, subprocess.run = _fake_psql, _timeout
try:
    bsc._run(["psql"], bsc.APP_PREFIX + "abc", "thu")
    _e = ""
except bc.CoreError as e:
    _e = str(e)
finally:
    lr.psql, subprocess.run = _real_psql, _real_sprun
check("_run het gio -> CoreError DW_BUILD_TIMEOUT %r" % _e, "DW_BUILD_TIMEOUT" in _e)
check("_run het gio -> giet LAP toi khi 0 phien (%d lan hoi)" % len(_calls),
      len(_calls) == 3 and all("pg_terminate_backend" in q and bsc.APP_PREFIX + "abc" in q for q in _calls))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_sun_core_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        td = start(cname, tmp, check)
        if td is None:
            return
        T, D = td
        H = Hoi(cname, tmp)
        core, reader, run, chk, errs, build_err, by_factory, ver = (H.core, H.reader, H.run, H.chk, H.errs,
                                                                    H.build_err, H.by_factory, H.ver)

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

        # Ca pha --check (ham pha): test_build_sun_core_pha.py (B20e). Ca dung lai duoi day truoc la dong dau khoi
        # pha; giu o day lam diem xuat phat sach cho khoi loi giua chung (dung lai don schema tam cua ca view la)
        check("dung lai truoc ca pha -> 0", run() == 0)

        # ---- loi giua chung -> view cu doc duoc, ban cu nguyen
        # CT4e: phien giu khoa dung bang docker exec — may ban (tang 1 song song) co the mat > 10 s moi ket noi.
        # Truoc day cho co 10 s roi dung luon, phien giu ngu 60 s: may ban -> dung chay khi CHUA co khoa (hoac khoa
        # da het) -> doi ban thanh cong, 4 ca sau do theo. Nay: cho khoa toi GIU_CHO giay va KIEM dieu kien dau
        # (khong co khoa = SAI ro rang, khong am tham chay tiep); phien giu ngu GIU_NGU giay (bi giet o finally);
        # moi ca so voi phien ban NGAY TRUOC lan dung cua chinh no (khong do day chuyen).
        GIU_CHO, GIU_NGU = 120, 180

        def cho_khoa(sql_dem, db=None):
            end = time.time() + GIU_CHO
            while True:
                got = (lr.psql(sql_dem, db) if db else core(sql_dem)) == ["1"]
                if got or time.time() >= end:
                    return got
                time.sleep(0.2)

        # (a) phien dang doc giu khoa core_tms.dim_org -> DROP SCHEMA het lock_timeout -> ROLLBACK ca doi ban
        v0 = ver()
        os.environ["DW_BUILD_LOCK_TIMEOUT"] = "1s"
        hold = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d",
                                 "dbname=sun_core application_name=sun_test_giu", "-X", "-q", "-c",
                                 "BEGIN; LOCK TABLE core_tms.dim_org IN ACCESS SHARE MODE; SELECT pg_sleep(%d);"
                                 % GIU_NGU],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            check("khoa bang: phien giu khoa core_tms.dim_org da co khoa truoc khi dung (cho <= %d s)" % GIU_CHO,
                  cho_khoa("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE "
                           "a.application_name = 'sun_test_giu' AND l.relation = 'core_tms.dim_org'::regclass"))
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
        v0 = ver()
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
        v0 = ver()
        os.environ["DW_BUILD_LOCK_TIMEOUT"] = "1s"
        hold = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d",
                                 "dbname=%s application_name=sun_test_giu" % DJVN, "-X", "-q", "-c",
                                 "BEGIN; LOCK TABLE mes_core.dim_org IN ACCESS EXCLUSIVE MODE; SELECT pg_sleep(%d);"
                                 % GIU_NGU],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            check("pg_dump: phien giu khoa mes_core.dim_org (DJVN) da co khoa truoc khi dung (cho <= %d s)" % GIU_CHO,
                  cho_khoa("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE "
                           "a.application_name = 'sun_test_giu' AND l.mode = 'AccessExclusiveLock' "
                           "AND l.relation = 'mes_core.dim_org'::regclass", DJVN))
            e = build_err()
            check("pg_dump het cho khoa -> CoreError: %s" % e[-200:], "dump raw_djvn_20260918" in e)
            check("pg_dump loi -> ban cu nguyen", ver() == v0)
        finally:
            lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'sun_test_giu'")
            hold.wait(timeout=60)
            os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        # (d) B20e: phien doi ban KET NOI MUON (docker exec cham): client het DW_BUILD_TIMEOUT, giet lap khong thay
        # ai; psql trong container ket noi sau do phai dung o khoi han cuoi DAU kich ban, khong doi ban. late_exec
        # chi hoan lenh doi ban (kich ban co COMMENT ON SCHEMA); don schema tam / dump / doi ten chay binh thuong.
        # CT4e: DW_BUILD_TIMEOUT 20 s CHI dat trong buoc doi ban (boc bsc._script theo nhan buoc). Truoc day dat cho CA
        # lan dung -> may ban (tang 1 song song, bo chay 1333 s thay vi 410 s) buoc don/dump/doi ten qua 20 s -> loi
        # o buoc khac, buoc doi ban khong bao gio chay, (e) cho mark mai (rc=None). Han cua cac buoc khac giu mac dinh.
        real_script = bsc._script

        def han_doi_ban(secs):
            def boc(sql, what):
                if what != "doi ban sun_core":
                    return real_script(sql, what)
                cu = os.environ.get("DW_BUILD_TIMEOUT")
                os.environ["DW_BUILD_TIMEOUT"] = str(secs)
                try:
                    return real_script(sql, what)
                finally:
                    if cu is None:
                        os.environ.pop("DW_BUILD_TIMEOUT", None)
                    else:
                        os.environ["DW_BUILD_TIMEOUT"] = cu
            return boc

        def sessions_gone(secs=60):
            end = time.time() + secs
            while True:
                left = lr.psql("SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE %s"
                               % lr._lit(bsc.APP_PREFIX + "%"))
                if left == ["0"] or time.time() >= end:
                    return left == ["0"]
                time.sleep(0.25)

        pg_exec = os.environ["DW_PG_EXEC"]
        saved_bt = os.environ.get("DW_BUILD_TIMEOUT")
        swap_glob = "*application_name=" + bsc.APP_PREFIX + "*"
        try:
            bsc._script = han_doi_ban(20)
            late_secs = 30
            v0 = ver()
            mark = "/tmp/sun_late_" + secrets.token_hex(4)
            os.environ["DW_PG_EXEC"] = late_exec(pg_exec, mark, late_secs, swap_glob, "COMMENT ON SCHEMA")
            try:
                e = build_err()
            finally:
                os.environ["DW_PG_EXEC"] = pg_exec
            check("ket noi muon: doi ban het gio -> CoreError %s" % e[-200:],
                  "doi ban sun_core" in e and "DW_BUILD_TIMEOUT" in e)
            rc, err = wait_mark(cname, mark, late_secs + 300)
            tail = " / ".join(err.strip().splitlines()[-2:])[-240:]
            check("ket noi muon: psql doi ban muon da chay, khong COMMIT (rc=%s, %s)" % (rc, tail),
                  rc not in (None, "0"))
            check("ket noi muon: dung o khoi han cuoi dau kich ban (%s)" % tail,
                  "qua han DW_BUILD_TIMEOUT" in err and bc.GUARD_FIRST in err and bc.GUARD_LAST not in err)
            sessions_gone()
            check("ket noi muon: sun_core cu nguyen", ver() == v0)

            # (e) B20e: phien doi ban ket noi kip nhung song qua lan giet (bc.kill_build tat han) va chay qua han
            # bang nhieu cau ngan (moi cau < statement_timeout) -> vap khoi han cuoi TRUOC COMMIT, khong doi ban
            n_sleep = 30
            mark = "/tmp/sun_tail_" + secrets.token_hex(4)
            real_view, real_kill = bsc.view_sql, bc.kill_build
            bsc.view_sql = lambda cols, schema=bsc.VIEW: (real_view(cols, schema)
                                                          + "DO $$BEGIN PERFORM pg_sleep(1); END$$;\n" * n_sleep)
            bc.kill_build = lambda app, db: None
            os.environ["DW_PG_EXEC"] = late_exec(pg_exec, mark, 0, swap_glob, "COMMENT ON SCHEMA")
            try:
                e = build_err()
            finally:
                os.environ["DW_PG_EXEC"] = pg_exec
                bsc.view_sql, bc.kill_build = real_view, real_kill
            check("truoc COMMIT: doi ban het gio -> CoreError %s" % e[-200:],
                  "doi ban sun_core" in e and "DW_BUILD_TIMEOUT" in e)
            rc, err = wait_mark(cname, mark, n_sleep + 300)
            tail = " / ".join(err.strip().splitlines()[-2:])[-240:]
            check("truoc COMMIT: psql doi ban vap khoi han cuoi truoc COMMIT (rc=%s, %s)" % (rc, tail),
                  rc not in (None, "0") and "qua han DW_BUILD_TIMEOUT" in err and bc.GUARD_LAST in err)
            sessions_gone()
            check("truoc COMMIT: sun_core cu nguyen", ver() == v0)
        finally:
            bsc._script = real_script
            os.environ["DW_PG_EXEC"] = pg_exec
            if saved_bt is None:
                os.environ.pop("DW_BUILD_TIMEOUT", None)
            else:
                os.environ["DW_BUILD_TIMEOUT"] = saved_bt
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
