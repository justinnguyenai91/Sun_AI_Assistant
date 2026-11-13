# -*- coding: utf-8 -*-
"""Nen chung cua hai bo sun_core gop (B03g): container + hai DB raw fixture da dung mes_core, cac ham hoi sun_core.

Tach tu test_build_sun_core.py (B20e): bo cu 735 s (~64% tran) khi chay rieng, vuot quy tac 15 phut.
test_build_sun_core.py giu phan thuan, ca dung / quyen / khoa / thieu bang / cot lech / loi giua chung;
test_build_sun_core_pha.py giu cac ca pha --check (ham pha). Ca hai dung cung diem xuat phat qua start().
Khong phai bo kiem thu (ten bat dau `_`, run_all khong goi).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, ENV_KEYS, FIXTURE, Env, insert, sh, start_db  # noqa: E402

DJVN = "raw_djvn_20260918"
SAVED_KEYS = ENV_KEYS + (bc.READER_PW_ENV, "DW_BUILD_LOCK_TIMEOUT")


class EnvD(Env):
    """Nhu Env nhung tren DB raw DJVN, ma nha may DJVN1."""

    def __init__(self, tmp):
        super().__init__(tmp)
        self.db = DJVN

    def ins(self, table, **kw):
        insert(self.db, table, "DJVN1", **kw)

    def errs(self):
        return bc.check_db(self.db, "DJVN1")


def start(cname, tmp, check):
    """Container + hai DB raw (TMS 3 luot quet, DJVN 4; id 1001..1003 CO Y trung nhau) da dung mes_core.

    Tra (T, D) hoac None neu container khong len. Goi sau khi da luu moi truong (SAVED_KEYS): ham nay bo mat khau
    sun_reader / DW_BUILD_LOCK_TIMEOUT de ca hai bo chay voi cau hinh mac dinh."""
    os.environ.pop(bc.READER_PW_ENV, None)
    os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
    if not start_db(cname, check):
        return None
    lr.psql("CREATE DATABASE %s" % DJVN)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJVN, "-X", "-q", "-v",
                "ON_ERROR_STOP=1", "-f", "-"], input=f.read(), stdin=None)
    check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
    T, D = Env(tmp), EnvD(tmp)
    T.seed_base()
    D.seed_base()
    D.scan(1004)  # DJVN 4 luot quet, TMS 3 -> dem phan biet duoc hai nha may
    # t_hr_employee is part of raw_dim_schema.sql since KHOAN-412: insert a person, do not recreate the table
    T.ins("t_hr_employee", i_hr_employee_id=1, i_user_last_name="Nguyen")
    bc.build_db(DB, "FAC01")
    bc.build_db(DJVN, "DJVN1")
    return T, D


class Hoi:
    """Cac ham hoi sun_core dung chung (truoc la closure trong docker_part)."""

    def __init__(self, cname, tmp):
        self.cname, self.tmp = cname, tmp

    def core(self, sql):
        return lr.psql(sql, bsc.CORE_DB)

    def reader(self, sql, db=bsc.CORE_DB):
        r = sh(["docker", "exec", "-i", self.cname, "psql", "-U", bc.READER_ROLE, "-d", db, "-X", "-q", "-A", "-t",
                "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql, stdin=None)
        return r.returncode, r.stdout.strip(), r.stderr.strip()

    def run(self):
        return bsc.main(["--dest", self.tmp])

    def chk(self):
        return bsc.main(["--check"])

    def errs(self):
        return bsc.check_errs()

    def build_err(self):
        try:
            bsc.build()
            return ""
        except bc.CoreError as e:
            return str(e)

    def by_factory(self, t="fact_production_scan"):
        return sorted(self.core("SELECT factory || '|' || count(*) FROM core.%s GROUP BY factory" % t))

    def ver(self):
        # oid schema nguon: doi ban that thi doi oid
        return self.core("SELECT string_agg(nspname || ':' || oid, ',' ORDER BY nspname) FROM pg_namespace "
                         "WHERE nspname IN ('core', 'core_tms', 'core_djvn')")
