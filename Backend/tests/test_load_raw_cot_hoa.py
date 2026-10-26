# -*- coding: utf-8 -*-
"""B03wb: cot nha may khong phan biet hoa/thuong, gom truy van information_schema.

Chay:  python tests/test_load_raw_cot_hoa.py   (tu thu muc Backend)
Phan thuan khong can DB (gia psql, kiem tra logic loc o Python). Phan Docker
can image sun-postgres: tao container tam `sun_test_<ngau nhien>`, xong
`docker rm -f -v` dung ten do. Khong dung toi sun_dw hay DB MES that.
"""
import io
import os
import secrets
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import load_raw as lr  # noqa: E402

fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER", "DW_BACKUP_DIR_IN_PG", "DW_RESTORE_JOBS", "DW_KEEP")


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- (a) phan thuan: gia psql
# Cac dong dung dinh dang psql -A -t cua truy van LEFT JOIN: "bang|cot",
# bang khong cot nao cho dong "bang|" (cot NULL in rong).
_FAKE_ROWS = [
    "t_hoa|I_FACTORY_CODE", "t_lan|i_Factory_Code", "t_cach| i_factory_code ",
    "t_thuong|i_factory_code", "t_khong|id", "t_rong|",
    "t_phantram|i_factory_code%", "t_nhay|i_fact'ory_code",
]
_seen_sql = []


def _fake_psql(sql, db="postgres"):
    _seen_sql.append(sql)
    if "information_schema.tables" in sql:
        return sorted({r.split("|", 1)[0] for r in _FAKE_ROWS})
    return list(_FAKE_ROWS)


_saved_psql = lr.psql
lr.psql = _fake_psql
try:
    check("gia: cot hoa", "t_hoa" in lr.cot_cua_bang("db_x", lr.FACTORY_COL))
    check("gia: hoa-thuong lan", "t_lan" in lr.cot_cua_bang("db_x", lr.FACTORY_COL))
    check("gia: cot co khoang trang hai dau", "t_cach" in lr.cot_cua_bang("db_x", lr.FACTORY_COL))
    check("gia: ten cot truyen vao hoa + khoang trang van khop",
          "t_thuong" in lr.cot_cua_bang("db_x", " I_FACTORY_CODE "))
    check("gia: bang khong cot nha may", "t_khong" not in lr.cot_cua_bang("db_x", lr.FACTORY_COL))
    check("gia: bang khong cot nao", "t_rong" not in lr.cot_cua_bang("db_x", lr.FACTORY_COL))
    check("gia: khong loc cot -> bang khong cot van co", "t_rong" in lr.cot_cua_bang("db_x"))
    check("gia: khong loc cot -> du bang", lr.cot_cua_bang("db_x") == lr.public_tables("db_x"))
    check("gia: % la ky tu thuong, khong phai wildcard",
          lr.cot_cua_bang("db_x", "i_factory_code%") == {"t_phantram"})
    check("gia: % khong khop cot thuong", "t_thuong" not in lr.cot_cua_bang("db_x", "i_factory%"))
    check("gia: cot chua ' khop chinh xac", "t_nhay" in lr.cot_cua_bang("db_x", "i_fact'ory_code"))
    inj = "i_factory_code' OR '1'='1"
    check("gia: chuoi chen ' khong tra ve bang nao", lr.cot_cua_bang("db_x", inj) == set())
    check("gia: ten cot khong noi vao SQL", all(inj not in s for s in _seen_sql))
finally:
    lr.psql = _saved_psql


# --------------------------------------------------------------------------- (b) Docker
def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, **kw)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return sh(["docker", "image", "inspect", IMAGE], timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        from _fact_base import wait_container
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
        db = "cot_hoa"
        lr.psql("CREATE DATABASE %s" % db)
        # (a) hoa / lan / khoang trang, ke ca bang 0 dong
        lr.psql('CREATE TABLE t_hoa (id int, "I_FACTORY_CODE" varchar(20))', db)
        lr.psql('CREATE TABLE t_lan (id int, "i_Factory_Code" varchar(20))', db)
        lr.psql('CREATE TABLE t_cach (id int, " i_factory_code " varchar(20))', db)
        lr.psql("CREATE TABLE t_thuong (id int, i_factory_code varchar(20))", db)
        # (b) khong cot nha may, bang khong cot nao, bang rong co cot
        lr.psql("CREATE TABLE t_khong (id int, ten varchar(20)); INSERT INTO t_khong VALUES (1, 'x')", db)
        lr.psql("CREATE TABLE t_rong ()", db)
        # (c) cot chua % va '
        lr.psql('CREATE TABLE t_phantram (id int, "i_factory_code%" varchar(20))', db)
        lr.psql('CREATE TABLE t_nhay (id int, "i_fact\'ory_code" varchar(20))', db)
        # (d) schema khac, ke ca trung ten bang public
        lr.psql("CREATE SCHEMA khac", db)
        lr.psql('CREATE TABLE khac.t_ngoai (id int, "I_FACTORY_CODE" varchar(20))', db)
        lr.psql("CREATE TABLE t_chung (id int, ten varchar(20))", db)
        lr.psql('CREATE TABLE khac.t_chung (id int, "I_FACTORY_CODE" varchar(20))', db)
        lr.psql("CREATE VIEW v_hoa AS SELECT 1 AS \"I_FACTORY_CODE\"", db)
        with_col = lr.cot_cua_bang(db, lr.FACTORY_COL)
        check("docker: cot hoa", "t_hoa" in with_col)
        check("docker: hoa-thuong lan", "t_lan" in with_col)
        check("docker: cot co khoang trang", "t_cach" in with_col)
        check("docker: bang rong co cot thuong van co", "t_thuong" in with_col)
        check("docker: bang khong cot nha may", "t_khong" not in with_col)
        check("docker: bang khong cot nao", "t_rong" not in with_col)
        check("docker: bang khong cot nao van la bang public", "t_rong" in lr.public_tables(db))
        check("docker: public_tables == cot khong loc", lr.public_tables(db) == lr.cot_cua_bang(db))
        check("docker: view khong phai bang public", "v_hoa" not in lr.public_tables(db))
        check("docker: % khop chinh xac", lr.cot_cua_bang(db, "i_factory_code%") == {"t_phantram"})
        check("docker: % khong khop cot thuong", "t_thuong" not in lr.cot_cua_bang(db, "i_factory%"))
        check("docker: ' khop chinh xac", "t_nhay" in lr.cot_cua_bang(db, "i_fact'ory_code"))
        inj = "i_factory_code' OR '1'='1"
        check("docker: chuoi chen ' khong tra ve bang nao", lr.cot_cua_bang(db, inj) == set())
        check("docker: sau chen van chay binh thuong", "t_thuong" in lr.cot_cua_bang(db, lr.FACTORY_COL))
        check("docker: bang schema khac khong vao public", "t_ngoai" not in lr.public_tables(db))
        check("docker: bang schema khac khong vao cot", "t_ngoai" not in with_col)
        check("docker: trung ten o schema khac khong lan sang public",
              "t_chung" not in with_col)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    docker_part()
else:
    print("BO QUA Docker — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi" % ("DAT" if fails == 0 else "CO LOI", fails))
sys.exit(1 if fails else 0)

