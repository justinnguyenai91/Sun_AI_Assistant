# -*- coding: utf-8 -*-
"""B03g vong 2 — nguoi kiem thu pha _check_view_defs (so dinh nghia view core.* voi ban sinh ra).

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


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_sck2_")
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

        def run():
            return bsc.main(["--dest", tmp])

        def errs():
            return bsc.check_errs()

        def kiem_left():
            return core("SELECT count(*) FROM pg_namespace WHERE nspname = 'core_kiem'")

        check("dung lan 1 -> DAT", run() == 0 and errs() == [])

        def cols(t):
            return [c for c, _ in bsc.columns("core_tms")[t] if c != "factory"]

        def sel(t, repl=None):
            repl = repl or {}
            return ", ".join(repl.get(c, '"%s"' % c) for c in cols(t))

        def remake(t, body):
            core("DROP VIEW core.%s; CREATE VIEW core.%s WITH (security_invoker = true) AS %s; "
                 "GRANT SELECT ON core.%s TO sun_reader" % (t, t, body, t))

        def pha(name, t, body, want="view core.%s"):
            remake(t, body)
            e = errs()
            check("%s -> --check bao %s" % (name, [x for x in e if "view" in x][:2]),
                  any((want % t) in x for x in e))
            check("%s -> dung lai DAT" % name, run() == 0 and errs() == [])

        t = "fact_production_scan"
        pha("doi thu tu UNION (djvn truoc)", t,
            "SELECT 'DJVN1'::text AS factory, %s FROM core_djvn.%s UNION ALL SELECT 'FAC01'::text, %s FROM core_tms.%s"
            % (sel(t), t, sel(t), t))
        pha("doi hang so FAC01<->DJVN1", t,
            "SELECT 'DJVN1'::text AS factory, %s FROM core_tms.%s UNION ALL SELECT 'FAC01'::text, %s FROM core_djvn.%s"
            % (sel(t), t, sel(t), t))
        pha("WHERE loc bot dong, giu cot", t,
            "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s WHERE qty > 0 UNION ALL "
            "SELECT 'DJVN1'::text, %s FROM core_djvn.%s" % (sel(t), t, sel(t), t))
        pha("WHERE luon dung (so dong khong doi)", t,
            "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s WHERE true UNION ALL "
            "SELECT 'DJVN1'::text, %s FROM core_djvn.%s" % (sel(t), t, sel(t), t))
        pha("doi kieu bang cast cung ten (qty::int)", t,
            "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s UNION ALL SELECT 'DJVN1'::text, %s FROM core_djvn.%s"
            % (sel(t, {"qty": "qty::int AS qty"}), t, sel(t, {"qty": "qty::int AS qty"}), t))
        # Doi chung: cast cung kieu (qty::numeric tren cot numeric) Postgres bo luon luc phan tich -> y nghia giong het,
        # --check DAT la dung (khong bao nham)
        remake(t, "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s UNION ALL SELECT 'DJVN1'::text, %s FROM "
               "core_djvn.%s" % (sel(t, {"qty": "qty::numeric AS qty"}), t, sel(t, {"qty": "qty::numeric AS qty"}), t))
        e = errs()
        check("doi chung: cast khong doi kieu (Postgres bo cast) -> DAT %s" % e, e == [])
        pha("hoan doi hai cot cung kieu (line_code<->process_code)", t,
            "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s UNION ALL SELECT 'DJVN1'::text, %s FROM core_djvn.%s"
            % (sel(t, {"line_code": "process_code AS line_code", "process_code": "line_code AS process_code"}), t,
               sel(t, {"line_code": "process_code AS line_code", "process_code": "line_code AS process_code"}), t))
        pha("UNION (khu trung) thay UNION ALL", t,
            "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s UNION SELECT 'DJVN1'::text, %s FROM core_djvn.%s"
            % (sel(t), t, sel(t), t))
        # Doi chung: tao lai y het ban sinh ra (bang tay) -> KHONG bao sai (khong bao nham)
        remake(t, "SELECT 'FAC01'::text AS factory, %s FROM core_tms.%s UNION ALL SELECT 'DJVN1'::text AS factory, %s "
               "FROM core_djvn.%s" % (sel(t), t, sel(t), t))
        e = errs()
        check("doi chung: view tao tay y het -> DAT %s" % e, e == [])
        check("khong sot core_kiem sau cac lan --check", kiem_left() == ["0"])

        # core_kiem ton tai san (sot / co y) -> --check SAI chu khong im
        core("CREATE SCHEMA core_kiem")
        e = errs()
        check("core_kiem co san -> --check SAI %s" % e[:3], e != [])
        core("DROP SCHEMA core_kiem")
        check("xoa core_kiem -> DAT", errs() == [])

        # sun_reader chay --check: khong tao duoc core_kiem, --check SAI (khong DAT gia), khong sot gi
        os.environ["DW_PG_USER"] = "sun_reader"
        try:
            e = bsc._check_view_defs()
        finally:
            os.environ["DW_PG_USER"] = "sun_dw"
        check("sun_reader chay _check_view_defs -> loi, khong DAT gia %s" % e[:1],
              e != [] and ("permission denied" in " ".join(e) or "read-only transaction" in " ".join(e)))
        check("sun_reader -> khong co core_kiem", kiem_left() == ["0"])
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_reader", "-d", "sun_core", "-X", "-q", "-c",
                "SET default_transaction_read_only = off; CREATE SCHEMA core_kiem;"])
        check("sun_reader CREATE SCHEMA core_kiem bi tu choi", r.returncode != 0)

        # --check bi giet giua transaction (sau CREATE SCHEMA core_kiem, dang cho khoa) -> ROLLBACK, khong sot
        hold = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d",
                                 "dbname=sun_core application_name=sun_test_giu2", "-X", "-q", "-c",
                                 "BEGIN; LOCK TABLE core_tms.dim_org IN ACCESS EXCLUSIVE MODE; SELECT pg_sleep(60);"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        res = {}
        try:
            for _ in range(50):
                if core("SELECT count(*) FROM pg_stat_activity WHERE application_name = 'sun_test_giu2' "
                        "AND query LIKE '%pg_sleep%'") == ["1"]:
                    break
                time.sleep(0.2)
            th = threading.Thread(target=lambda: res.setdefault("e", bsc._check_view_defs()))
            th.start()
            killed = False
            for _ in range(150):
                k = core("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name LIKE "
                         "'sun_build_sun_core_%' AND wait_event_type = 'Lock'")
                if k == ["t"]:
                    killed = True
                    break
                time.sleep(0.05)
            th.join(timeout=120)
        finally:
            core("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = 'sun_test_giu2'")
            hold.wait(timeout=60)
        check("(chung minh) giet phien --check dang cho khoa", killed)
        check("--check bi giet -> bao loi %s" % res.get("e", [])[:1], res.get("e") not in (None, []))
        check("--check bi giet -> khong sot core_kiem", kiem_left() == ["0"])
        check("cuoi: DAT", errs() == [])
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
