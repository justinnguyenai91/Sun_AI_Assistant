# -*- coding: utf-8 -*-
"""B30c — Nap du lieu may `t_equipment_raw_data` (thong so tung con hang) vao DB sun_core, schema eq_tms / eq_djvn.

  python -m app.dw.load_eq                  # nap tu ban backup moi nhat moi nguon trong drive_manifest.json
  python -m app.dw.load_eq --source DJVN    # chi mot nguon (lap lai duoc)
  python -m app.dw.load_eq --force          # nap lai ca khi da nap tu dung file nay
  python -m app.dw.load_eq --check          # kiem: dung cua so thang, so dong khop manifest, loc nha may/go-live,
                                            #   cot suy ra dung, view security_invoker, sun_reader chi doc

Luat (chu san pham duyet 28/09, docs/kho-du-lieu-MES.md muc "Du lieu may"):
  * Cua so: KEEP_MONTHS (12) thang GAN NHAT co dong cua nha may song, cuon chieu (co thang moi thi thang cu nhat roi
    ra, DROP). Khong bao gio truoc go-live (DJVN 2026-06, 03-05/2026 la chay thu). Chi dong i_factory_code =
    LIVE[nguon] (ban DJVN chua ca ban chep cu cua FAC01, xem muc 1 tai lieu).
  * Thang hien tai + thang truoc (theo ngay cua file backup) LUON nap lai: MES van ghi them. Thang da dong chi nap lai
    khi VAN TAY (so dong + sha256 cua cac dong COPY, ca nha may khac) khac lan nap truoc.
  * serial_no giu NGUYEN, la khoa noi sang t_label.label_no (khong co cot serial cat tien to — dieu phoi bo 28/09 vi
    t_label luu nguyen chuoi dai).
  * value_num = value khi la so thap phan ASCII (NUM_RX), khong thi NULL. thoi_gian_vn = interface_time (UTC) doi sang
    gio VN; ngay_vn = interface_date (DA la ngay VN: do DJVN 28/09, moi dong khop ngay VN cua interface_time).

Cach nap (moi thang): `pg_restore -a -t t_equipment_raw_data_YYYY_MM -f -` chay trong sun_dw, stdout chay qua Python:
CHI cac dong du lieu COPY duoc chuyen tiep (dong SET/\\restrict/SQL khac cua dump khong bao gio toi psql), dong COPY
viet lai sang bang tam eq_<nm>._nap_raw (UNLOGGED); dem dong + sha256 ngay tren dong chay. Roi INSERT ... SELECT (loc
nha may + go-live, tinh cot suy ra) vao eq_<nm>.p_YYYY_MM_nap, index, ANALYZE. Cuoi nguon: MOT transaction DETACH +
DROP thang cu / thang roi khoi cua so, RENAME + ATTACH thang moi, GRANT. Hong o bat ky buoc nao truoc do -> ban cu
nguyen ven; bang dung do (_nap_raw, p_*_nap) cua lan chet giua chung duoc don o lan nap sau.
Cot nguon doi ten / them / bot -> HONG (khong doan anh xa).

File backup khong con trong /backups (TMS chua tai lai, don_dep...) -> `cho_file`, ma 0, CANH BAO: khong phai loi cua
buoc nay; --check van DAT neu ban dang co khop manifest. Manifest `<dest>/eq_manifest.json` (last_run cho don_dep
va job dem). Dung chung khoa load_raw.lock (build_sun_core cung ghi sun_core).

Doc lap voi app.settings (giong load_raw / build_core).
"""
import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time

from app.dw import build_core as bc
from app.dw import build_sun_core as bsc
from app.dw import drive_fetch
from app.dw import gio_vn
from app.dw import load_raw as lr

log = logging.getLogger("load_eq")

CORE_DB = bc.SUN_CORE_DB
VIEW = bc.EQ_VIEW
SRC = bc.EQ_SRC
MANIFEST_NAME = "eq_manifest.json"
# Trang thai last_run cua mot nguon ma don_dep coi la "khong can giu file cho eq"
OK_STATES = ("nap_xong", "da_co", "cho_file")
KEEP_MONTHS = 12
PARENT = "thong_so"
STAGE = "_nap_raw"
SRC_TABLE = "t_equipment_raw_data"
# [0-9] chu khong \d (chu so Unicode), fullmatch
MONTH_TABLE_RX = re.compile(r"t_equipment_raw_data_([0-9]{4})_(0[1-9]|1[0-2])", re.ASCII)
PART_RX = re.compile(r"p_([0-9]{4})_(0[1-9]|1[0-2])", re.ASCII)
COPY_RX = re.compile(r"COPY public\.([a-z0-9_]+) \((.*)\) FROM stdin;", re.ASCII)

# 22 cot cua t_equipment_raw_data (DDL hai dump, pg_restore -s 27/09). Kieu o bang tam: chuoi -> text (khong gioi han
# do dai: varchar(255) cua nguon khong phai luat cua kho), so/ngay giu dung kieu de COPY bat du lieu hong.
SRC_COLS = (
    ("i_equipment_raw_data_id", "bigint"), ("i_factory_code", "text"), ("i_dte_log_i", "timestamp"),
    ("i_dte_log_u", "timestamp"), ("i_usr_log_i", "text"), ("i_usr_log_u", "text"), ("i_version", "integer"),
    ("i_state", "text"), ("interface_date", "text"), ("interface_time", "timestamp"), ("parameter", "text"),
    ("serial_no", "text"), ("value", "text"), ("i_equipment_id", "bigint"), ("equipment_id_factory_code", "text"),
    ("material_id", "bigint"), ("material_factory_code", "text"), ("workstation_id", "bigint"),
    ("work_station_factory_code", "text"), ("production_order_no", "text"),
    ("production_order_pk_factorycode", "text"), ("production_order_pk_id", "bigint"),
)
SRC_COL_NAMES = tuple(c for c, _ in SRC_COLS)

# Khong co cot serial "chuan hoa" (dieu phoi bo 28/09): t_label.label_no luu NGUYEN chuoi dai (ma nhan + ma khach),
# serial_no goc khop t_label 93,9% serial, 41 ky tu dau chi 46,3% -> noi nhan phai dung serial_no (docs muc 3b).
# So thap phan ASCII co dau; "1e5", "Left=1.9,...", "NEW", chu so Unicode -> NULL. [.] thay cho \. de chuoi khong co
# dau \ (di qua psql/JSON khong bi hieu nham). KHONG dung dem lap {1,30}: bo regex cua Postgres cham ~15 lan
# (do 28/09: 8,2 s / 0,54 s cho 303.068 dong). Tran numeric chan bang do dai (NUM_MAX_LEN) — cot nguon varchar(255).
NUM_RX = "^[-+]?([0-9]+([.][0-9]*)?|[.][0-9]+)$"
NUM_MAX_LEN = 100
VN_TZ = "Asia/Ho_Chi_Minh"


def value_num_sql(col: str) -> str:
    return ("CASE WHEN length(%s) <= %d AND btrim(%s) ~ '%s' THEN btrim(%s)::numeric END"
            % (col, NUM_MAX_LEN, col, NUM_RX, col))


def thoi_gian_sql(col: str) -> str:
    return "(%s AT TIME ZONE 'UTC') AT TIME ZONE '%s'" % (col, VN_TZ)


# Bang kho: (cot, kieu, bieu thuc tu bang tam r). i_factory_code giu lai de --check bat dong nha may khac.
def eq_cols(src: str) -> tuple:
    return (
        ("id", "bigint NOT NULL", "r.i_equipment_raw_data_id"),
        ("i_factory_code", "text NOT NULL", "r.i_factory_code"),
        ("ngay_vn", "date NOT NULL", "r.interface_date::date"),
        ("thoi_gian_vn", "timestamp", thoi_gian_sql("r.interface_time")),
        ("serial_no", "text", "r.serial_no"),
        ("parameter", "text", "r.parameter"),
        ("value", "text", "r.value"),
        ("value_num", "numeric", value_num_sql("r.value")),
        ("equipment_id", "bigint", "r.i_equipment_id"),
        ("workstation_id", "bigint", "r.workstation_id"),
        ("material_id", "bigint", "r.material_id"),
        ("production_order_no", "text", "r.production_order_no"),
        ("i_state", "text", "r.i_state"),
    )


# Cot cua view eq.thong_so (sau factory). Bo dong DELETED nhu moi bang core (bc.STATE_LIVE).
VIEW_COLS = ("serial_no", "parameter", "value", "value_num", "thoi_gian_vn", "ngay_vn", "equipment_id",
             "workstation_id", "material_id", "production_order_no", "i_state")
# Index moi phan vung: tra theo con hang (truy vet) va theo may x thoi gian. Ten = <bang>_<hau to>
# Cot tung co o bang cha, da bo: base_sql() DROP neu con (bang tao truoc khi bo)
DROPPED_COLS = ("serial_nhan",)
INDEXES = (("serial", "serial_no"), ("tb", "equipment_id, thoi_gian_vn"))
# --check quet toan bo du lieu (TMS ~7 trieu dong/thang x 12): han rieng, rong hon bc.CHECK_STATEMENT_TIMEOUT
CHECK_TIMEOUT_SECS = 1800


class LoadError(Exception):
    """Loi nap mot nguon — run() bat, ghi manifest, ban cu giu nguyen."""


# ----------------------------------------------------------------------------- phan thuan
def month_of(table: str):
    m = MONTH_TABLE_RX.fullmatch(table or "")
    return "%s-%s" % (m.group(1), m.group(2)) if m else None


def part_name(month: str) -> str:
    return "p_" + month.replace("-", "_")


def month_of_part(name: str):
    m = PART_RX.fullmatch(name or "")
    return "%s-%s" % (m.group(1), m.group(2)) if m else None


def next_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return "%04d-%02d" % (y + m // 12, m % 12 + 1)


def prev_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return "%04d-%02d" % (y - (m == 1), 12 if m == 1 else m - 1)


def bounds(month: str) -> tuple:
    return month + "-01", next_month(month) + "-01"


def toc_months(toc_text: str) -> list:
    """Thang co bang phan vung trong `pg_restore -l`, moi nhat truoc."""
    return sorted({m for m in (month_of(t) for t in lr.parse_toc(toc_text)) if m}, reverse=True)


def go_live(src: str):
    return bc.GO_LIVE_MONTH.get(lr.LIVE[src])


def backup_month(name: str):
    k = drive_fetch.backup_key(name or "")
    return k[0][:7] if k else None


def is_open(month: str, bmonth: str) -> bool:
    """Thang con dang ghi: tu thang truoc thang cua file backup tro di (ca thang 'tuong lai' tao san)."""
    return month >= prev_month(bmonth)


def candidates(months, gl) -> list:
    """Thang xet theo thu tu moi nhat truoc, khong truoc go-live."""
    return [m for m in sorted(set(months), reverse=True) if not gl or m >= gl]


def parse_copy(line: str, table: str):
    """Danh sach cot cua dong `COPY public.<table> (...) FROM stdin;` hoac None."""
    m = COPY_RX.fullmatch(line.rstrip("\n"))
    if not m or m.group(1) != table:
        return None
    return [c.strip() for c in m.group(2).split(",")]


def _q(ident: str) -> str:
    try:
        return lr._q(ident)
    except lr.LoadError as e:
        raise LoadError(str(e))


def _qual(schema: str, name: str) -> str:
    # Hang rao: chi ghep ten trong eq_* va dung mau ten cua module nay
    if schema not in SRC.values() and schema != VIEW:
        raise LoadError("tu choi schema %r: khong phai eq_*" % (schema,))
    return "%s.%s" % (_q(schema), _q(name))


# ----------------------------------------------------------------------------- manifest
def read_manifest(dest: str) -> dict:
    path = os.path.join(dest, MANIFEST_NAME)
    data = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            log.warning("%s hong (%s) — coi nhu chua co", MANIFEST_NAME, e)
    if not isinstance(data, dict):
        data = {}
    srcs = data.get("sources")
    data["sources"] = {k: v for k, v in srcs.items() if isinstance(v, dict)} if isinstance(srcs, dict) else {}
    return data


def last_state(dest: str, src: str):
    """Trang thai cua `src` trong last_run cua eq_manifest (None khi chua co) — don_dep doc."""
    last = read_manifest(dest).get("last_run")
    srcs = last.get("sources") if isinstance(last, dict) else None
    return srcs.get(src) if isinstance(srcs, dict) else None


def write_manifest(dest: str, data: dict) -> None:
    data["updated_at"] = dt.datetime.now(VN).isoformat(timespec="seconds")
    path = os.path.join(dest, MANIFEST_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------- goi Postgres
def _sql(sql: str, what: str) -> list:
    """Kich ban trong CORE_DB, MOT transaction, han nhu build_sun_core (DW_BUILD_TIMEOUT + han cuoi trong kich ban,
    het gio giet phien theo application_name). Tra cac dong ket qua (-A -t)."""
    timeout = lr.env_int("DW_BUILD_TIMEOUT", bc.DEFAULT_BUILD_TIMEOUT)
    app = "sun_load_eq_" + secrets.token_hex(6)
    head = ("BEGIN;\nSET LOCAL lock_timeout = '%s';\nSET LOCAL statement_timeout = '%ds';\n"
            "SET LOCAL DateStyle = 'ISO, YMD';\n" % (bc.lock_timeout(), timeout))
    args = ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s" % (CORE_DB, app), "-X", "-q", "-A",
            "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"]
    first, last = bc.deadline_guards(timeout)
    try:
        out = bsc._run(args, app, what, head + first + sql + "\n" + last + "COMMIT;\n")
    except bc.CoreError as e:
        raise LoadError(str(e))
    return [ln for ln in out.splitlines() if ln != ""]


def _check_q(sql: str) -> list:
    """Cau doc cua --check trong CORE_DB (mot tien trinh moi cau; --check chi vai chuc cau)."""
    head = ("SET lock_timeout = '%s'; SET statement_timeout = '%ds'; SET DateStyle = 'ISO, YMD'; "
            % (bc.CHECK_LOCK_TIMEOUT, CHECK_TIMEOUT_SECS))
    try:
        return lr.psql(head + sql, CORE_DB, timeout=CHECK_TIMEOUT_SECS + 60)
    except lr.LoadError as e:
        raise LoadError(str(e))


def _in_pg(name: str) -> str:
    return "%s/%s" % ((os.getenv("DW_BACKUP_DIR_IN_PG", "").strip() or "/backups").rstrip("/"), name)


def file_in_pg(name: str) -> bool:
    try:
        return lr._run(["test", "-f", _in_pg(name)], check=False).returncode == 0
    except lr.LoadError as e:
        raise LoadError(str(e))


def stream(path: str, table: str, schema=None) -> tuple:
    """(so dong, sha256) cac dong du lieu COPY cua `table` trong file `path` (duong dan TRONG container). `schema` khac
    None: dong thoi COPY cac dong do vao <schema>._nap_raw (TRUNCATE truoc). Chi dong du lieu duoc chuyen tiep: dong
    lenh cua dump (SET, \\restrict, ...) khong bao gio toi psql. Cot khac SRC_COLS -> LoadError."""
    pre = lr._exec_prefix()
    e1, e2 = tempfile.TemporaryFile(), tempfile.TemporaryFile()
    p1 = p2 = None
    h, rows, state = hashlib.sha256(), 0, 0  # state: 0 truoc COPY, 1 trong COPY, 2 da gap "\."
    head = ("COPY public.%s (" % table).encode()

    def err(f):
        f.seek(0)
        return f.read().decode("utf-8", "replace").strip()[-lr.STDERR_KEEP:]

    try:
        p1 = subprocess.Popen(pre + ["pg_restore", "-a", "-t", table, "-f", "-", path], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=e1, bufsize=1 << 20)
        if schema:
            app = "sun_load_eq_" + secrets.token_hex(6)
            p2 = subprocess.Popen(pre + ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s"
                                         % (CORE_DB, app), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", "-"],
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=e2, bufsize=1 << 20)
            # TRUNCATE ngay tu dau: bang khong co khoi COPY nao thi bang tam van phai rong, khong mang dong thang truoc
            p2.stdin.write(("SET client_encoding = 'UTF8';\nTRUNCATE %s;\n" % _qual(schema, STAGE)).encode())
        for line in p1.stdout:
            if state == 1:
                if line == b"\\.\n":
                    state = 2
                    if p2:
                        p2.stdin.write(line)
                    continue
                h.update(line)
                rows += 1
                if p2:
                    p2.stdin.write(line)
            elif state == 0 and line.startswith(head):
                cols = parse_copy(line.decode("utf-8", "replace"), table)
                if cols is None or len(cols) != len(SRC_COLS) or set(cols) != set(SRC_COL_NAMES):
                    got = cols if cols is not None else line[:300]
                    raise LoadError("cot nguon %s doi (khong doan anh xa): co %s, can %s"
                                    % (table, got, list(SRC_COL_NAMES)))
                if p2:
                    p2.stdin.write(("COPY %s (%s) FROM stdin;\n" % (_qual(schema, STAGE), ", ".join(_q(c) for c in cols)))
                                   .encode())
                state = 1
        rc1 = p1.wait()
        rc2 = 0
        if p2:
            p2.stdin.close()
            rc2 = p2.wait()
    except BrokenPipeError:
        # psql chet giua chung (vd du lieu hong) -> loi that nam o stderr cua psql
        for p in (p1, p2):
            if p and p.poll() is None:
                p.kill()
            if p:
                p.wait()
        raise LoadError("COPY %s -> %s._nap_raw hong: %s" % (table, schema, err(e2)))
    except BaseException:
        for p in (p1, p2):
            if p and p.poll() is None:
                p.kill()
                p.wait()
        raise
    finally:
        for p in (p1, p2):
            if p is not None:
                for f in (p.stdout, p.stdin):
                    try:
                        if f:
                            f.close()
                    except OSError:
                        pass
    if rc1 != 0:
        raise LoadError("pg_restore %s thoat %d: %s" % (table, rc1, err(e1)))
    if state == 1:
        raise LoadError("khoi COPY %s khong ket thuc (thieu \\.) — dump cut?" % table)
    if rc2 != 0:
        raise LoadError("psql COPY %s thoat %d: %s" % (table, rc2, err(e2)))
    e1.close()
    e2.close()
    return rows, h.hexdigest()


# ----------------------------------------------------------------------------- DDL
def parent_ddl(src: str) -> str:
    cols = ",\n  ".join("%s %s" % (_q(c), t) for c, t, _ in eq_cols(src))
    return ("CREATE TABLE IF NOT EXISTS %s (\n  %s\n) PARTITION BY RANGE (ngay_vn);\n"
            % (_qual(SRC[src], PARENT), cols))


def view_sql(schema: str = VIEW) -> str:
    """CREATE VIEW <schema>.thong_so: factory la HANG SO cua nhanh (nhu core.*: planner bo nhanh nha may kia), khong
    tham chieu core_* (build_sun_core DROP CASCADE core_* moi lan dung)."""
    cols = ", ".join(_q(c) for c in VIEW_COLS)
    branches = ["SELECT %s::text AS factory, %s FROM %s WHERE %s" % (lr._lit(lr.LIVE[s]), cols, _qual(SRC[s], PARENT),
                                                                     bc.STATE_LIVE) for s in SRC]
    return "CREATE VIEW %s.%s WITH (security_invoker = true) AS\n%s;\n" % (
        _q(schema), _q(PARENT), "\nUNION ALL\n".join(branches))


def base_sql() -> str:
    """Schema + bang cha + view, roi dat lai quyen tu dau: thu MOI quyen cua PUBLIC/sun_reader trong 3 schema (ai do
    GRANT INSERT tay, GRANT CREATE schema...) roi chi cap USAGE + SELECT tren view, bang cha, phan vung dang gan."""
    r = bc.READER_ROLE
    names = ", ".join(_q(s) for s in bc.EQ_SCHEMAS)
    sql = "".join("CREATE SCHEMA IF NOT EXISTS %s;\n" % _q(s) for s in bc.EQ_SCHEMAS)
    sql += "".join(parent_ddl(s) for s in SRC)
    # Cot da bo (28/09): bang cha tao truoc do van con -> DROP (lan xuong moi phan vung, index tren cot di theo). View
    # doc cot nay nen phai bo view truoc
    sql += "DROP VIEW IF EXISTS %s;\n" % _qual(VIEW, PARENT)
    sql += "".join("ALTER TABLE %s DROP COLUMN IF EXISTS %s;\n" % (_qual(s, PARENT), _q(c))
                   for s in SRC.values() for c in DROPPED_COLS)
    # DROP + CREATE (khong CREATE OR REPLACE): doi cot/thu tu cot cua view thi REPLACE loi
    sql += "DROP VIEW IF EXISTS %s;\n" % _qual(VIEW, PARENT) + view_sql()
    # Round 7 (group 3, direction (a) approved by S2 in PHAN-HOI-v7): Backend readers may only
    # touch core.* relations (common law wins over design 4.4, no exception), so the same union
    # is also exposed as core.thong_so, built here on the existing nightly load path. Nightly
    # order is build_sun_core BEFORE load_eq, so this view is recreated after every core
    # rebuild; eq.thong_so remains the load-side view and dw_reader reads core.thong_so.
    sql += "CREATE SCHEMA IF NOT EXISTS %s;\n" % _q(bc.SUN_CORE_VIEW)
    sql += "DROP VIEW IF EXISTS %s.%s;\n" % (_q(bc.SUN_CORE_VIEW), _q(bc.EQ_CORE_VIEW))
    sql += view_sql(bc.SUN_CORE_VIEW)
    sql += "GRANT USAGE ON SCHEMA %s TO %s;\n" % (_q(bc.SUN_CORE_VIEW), r)
    sql += "GRANT SELECT ON %s.%s TO %s;\n" % (_q(bc.SUN_CORE_VIEW), _q(bc.EQ_CORE_VIEW), r)
    sql += "REVOKE ALL ON ALL TABLES IN SCHEMA %s FROM PUBLIC, %s;\n" % (names, r)
    sql += "REVOKE ALL ON SCHEMA %s FROM PUBLIC, %s;\n" % (names, r)
    sql += "GRANT USAGE ON SCHEMA %s TO %s;\n" % (names, r)
    sql += "GRANT SELECT ON %s TO %s;\n" % (", ".join([_qual(VIEW, PARENT)] + [_qual(s, PARENT) for s in SRC.values()]), r)
    # Phan vung dang gan: bang la (khong gan) trong eq_* KHONG duoc cap — --check bao chung la quan he la
    sql += ("DO $$ DECLARE x record; BEGIN\n"
            "  FOR x IN SELECT i.inhrelid::regclass::text AS t FROM pg_inherits i WHERE i.inhparent IN (%s) LOOP\n"
            "    EXECUTE format('GRANT SELECT ON %%s TO %s', x.t);\n"
            "  END LOOP;\nEND $$;\n"
            % (", ".join("%s::regclass" % lr._lit("%s.%s" % (s, PARENT)) for s in SRC.values()), r))
    return sql


def prepare() -> list:
    """Role, DB, don bang dung do, schema + bang cha + view + quyen. Chay moi lan nap (ca khi moi nguon deu cho_file):
    view can CA HAI bang cha. Tra danh sach bang dung do da don."""
    bc.ensure_reader()
    bsc.ensure_db()
    left = cleanup()
    _sql(base_sql(), "tao schema eq")
    return left


def partitions(schema: str) -> dict:
    """{ten phan vung dang gan vao <schema>.thong_so: thang (None neu ten khong dung mau)}."""
    out = {}
    for r in _check_q("SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
                      "WHERE i.inhparent = (SELECT k.oid FROM pg_class k JOIN pg_namespace n ON n.oid = k.relnamespace "
                      "WHERE n.nspname = %s AND k.relname = %s) ORDER BY 1" % (lr._lit(schema), lr._lit(PARENT))):
        out[r] = month_of_part(r)
    return out


def cleanup() -> list:
    """DROP bang dung do (_nap_raw, p_*_nap) cua lan nap bi giet. CHI trong eq_tms/eq_djvn, CHI ten khop EQ_NAP_RX."""
    rows = _check_q("SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname IN (%s) AND c.relkind = 'r' ORDER BY 1" % bc._lits(SRC.values()))
    drop = [r for r in rows if bc._eq_staging(r)]
    if drop:
        _sql("".join("DROP TABLE IF EXISTS %s;\n" % _qual(*r.split(".", 1)) for r in drop), "don bang dung do")
        log.warning("don bang dung do cua lan nap truoc: %s", ", ".join(drop))
    return drop


# ----------------------------------------------------------------------------- nap mot nguon
def load_month(src: str, path: str, month: str, rec: dict) -> dict:
    """Nap mot thang vao <schema>.p_YYYY_MM_nap (chua gan). Tra muc manifest cua thang."""
    schema, table = SRC[src], "%s_%s" % (SRC_TABLE, month.replace("-", "_"))
    nap = part_name(month) + "_nap"
    lo, hi = bounds(month)
    gl = go_live(src)
    stage_cols = ", ".join("%s %s" % (_q(c), t) for c, t in SRC_COLS)
    _sql("CREATE UNLOGGED TABLE IF NOT EXISTS %s (%s);\nDROP TABLE IF EXISTS %s;\n"
         % (_qual(schema, STAGE), stage_cols, _qual(schema, nap)), "bang tam %s" % month)
    lr.touch_lock()
    t0 = time.time()
    rows, sha = stream(path, table, schema)
    t_copy = time.time() - t0
    cols = eq_cols(src)
    cond = "r.i_factory_code = %s" % lr._lit(lr.LIVE[src])
    if gl:
        cond += " AND r.interface_date::date >= DATE %s" % lr._lit(gl + "-01")
    # CHECK dung khoang thang + NOT NULL cua cot khoa: ATTACH khong phai quet lai bang de kiem rang buoc phan vung
    t0 = time.time()
    kept = int(_sql("CREATE TABLE %s (LIKE %s INCLUDING DEFAULTS, CONSTRAINT thang CHECK (ngay_vn >= DATE %s AND "
                    "ngay_vn < DATE %s));\nINSERT INTO %s (%s) SELECT %s FROM %s r WHERE %s;\nSELECT count(*) FROM %s;\n"
                    % (_qual(schema, nap), _qual(schema, PARENT), lr._lit(lo), lr._lit(hi), _qual(schema, nap),
                       ", ".join(_q(c) for c, _, _ in cols), ", ".join(e for _, _, e in cols), _qual(schema, STAGE),
                       cond, _qual(schema, nap)), "loc %s" % month)[-1])
    t_ins = time.time() - t0
    lr.touch_lock()
    t_idx = 0.0
    if kept:
        t0 = time.time()
        _sql("".join("CREATE INDEX %s ON %s (%s);\n" % (_q("%s_%s" % (nap, suf)), _qual(schema, nap), cols_)
                     for suf, cols_ in INDEXES) + "ANALYZE %s;\n" % _qual(schema, nap), "index %s" % month)
        t_idx = time.time() - t0
    else:
        _sql("DROP TABLE %s;\n" % _qual(schema, nap), "bo thang rong %s" % month)
    lr.touch_lock()
    log.info("%s %s: %d dong trong dump, giu %d (%s), COPY %.1f s, loc %.1f s, index+ANALYZE %.1f s", src, month,
             rows, kept, lr.LIVE[src], t_copy, t_ins, t_idx)
    return {"rows": rows, "sha256": sha, "kept": kept, "nap": True, "copy_secs": round(t_copy, 1),
            "insert_secs": round(t_ins, 1), "index_secs": round(t_idx, 1)}


def swap_sql(src: str, attach, drop) -> str:
    """MOT transaction: DETACH + DROP thang cu (ke ca thang se thay), RENAME + ATTACH thang moi, GRANT, bo bang tam."""
    schema = SRC[src]
    sql = ""
    for m in sorted(drop):
        p = _qual(schema, part_name(m))
        sql += "ALTER TABLE %s DETACH PARTITION %s;\nDROP TABLE %s;\n" % (_qual(schema, PARENT), p, p)
    for m in sorted(attach):
        new, nap = part_name(m), part_name(m) + "_nap"
        lo, hi = bounds(m)
        sql += "ALTER TABLE %s RENAME TO %s;\n" % (_qual(schema, nap), _q(new))
        for suf, _ in INDEXES:
            sql += "ALTER INDEX %s RENAME TO %s;\n" % (_qual(schema, "%s_%s" % (nap, suf)), _q("%s_%s" % (new, suf)))
        sql += ("ALTER TABLE %s ATTACH PARTITION %s FOR VALUES FROM (%s) TO (%s);\n"
                % (_qual(schema, PARENT), _qual(schema, new), lr._lit(lo), lr._lit(hi)))
        sql += "GRANT SELECT ON %s TO %s;\n" % (_qual(schema, new), bc.READER_ROLE)
    return sql + "DROP TABLE IF EXISTS %s;\n" % _qual(schema, STAGE)


# Vietnam time is fixed at +07:00 (no daylight saving). The tz object is the
# shared one from gio_vn (law B64-2: no hand-rolled +7 in this module). This
# is deliberately NOT named VN_TZ: that name already holds the SQL time zone
# name used by thoi_gian_sql, and redefining it broke the loaded timestamps.
VN = gio_vn.VN
CUTOFF_TZ = VN


def cutoff_comment_sql(src: str, cutoff) -> str:
    """Return the COMMENT statement stamping a source parent table with its cutoff.

    The comment is exactly cutoff=<ISO 8601 timestamp in +07:00>, where the
    value is max(thoi_gian_vn) of that source, computed once at load time.
    A None (or blank) cutoff clears the comment, so a reader that finds no
    comment reports cutoff None instead of a stale value. The input may be a
    datetime or ISO 8601 text (as psql prints it, including a bare +07
    offset); anything else is a load error, never a guessed comment.
    """
    if src not in SRC:
        raise LoadError("load_eq_unknown_source")
    if cutoff is None:
        return "COMMENT ON TABLE %s IS NULL;\n" % _qual(SRC[src], PARENT)
    if isinstance(cutoff, str):
        text = cutoff.strip()
        if not text:
            return "COMMENT ON TABLE %s IS NULL;\n" % _qual(SRC[src], PARENT)
        try:
            value = dt.datetime.fromisoformat(text)
        except ValueError:
            if re.search(r"[+-][0-9]{2}$", text):
                try:
                    value = dt.datetime.fromisoformat(text + ":00")
                except ValueError:
                    raise LoadError("load_eq_cutoff_not_iso8601") from None
            else:
                raise LoadError("load_eq_cutoff_not_iso8601") from None
    elif isinstance(cutoff, dt.datetime):
        value = cutoff
    else:
        raise LoadError("load_eq_cutoff_bad_type")
    if value.tzinfo is None:
        value = value.replace(tzinfo=CUTOFF_TZ)
    else:
        value = value.astimezone(CUTOFF_TZ)
    return "COMMENT ON TABLE %s IS %s;\n" % (_qual(SRC[src], PARENT), lr._lit("cutoff=" + value.isoformat()))


def _set_cutoff_comment(src: str) -> None:
    """Stamp the parent-table cutoff comment for one source after its partitions attach.

    The maximum is read once here, at load time; question-time readers only
    read the comment, so they never scan the partitions for it.
    """
    rows = _check_q("SELECT max(thoi_gian_vn) FROM %s" % _qual(SRC[src], PARENT))
    value = rows[0] if rows else None
    if isinstance(value, str) and not value.strip():
        value = None
    _sql(cutoff_comment_sql(src, value), "cutoff %s" % SRC[src])


def load_source(src: str, entry: dict, rec: dict, old: dict, force: bool = False) -> None:
    """Nap nguon `src` tu file `entry`; ghi dan ket qua vao `rec`. Loi -> LoadError, ban trong kho giu nguyen.
    `force`: nap lai ca thang da dong van tay khong doi."""
    path = _in_pg(entry["name"])
    bm = backup_month(entry["name"])
    if not bm:
        raise LoadError("ten file khong co ngay backup: %s" % entry["name"])
    months = toc_months(lr._run(["pg_restore", "-l", path]).stdout)
    if not months:
        raise LoadError("dump khong co bang thang %s_YYYY_MM" % SRC_TABLE)
    schema, gl = SRC[src], go_live(src)
    have = {m for m in partitions(schema).values() if m}
    old_months = old.get("months") if isinstance(old.get("months"), dict) else {}
    rec["toc_months"] = [months[-1], months[0], len(months)]
    window, attach, info = [], [], {}
    for m in candidates(months, gl):
        if len(window) >= KEEP_MONTHS:
            break
        o = old_months.get(m) if isinstance(old_months.get(m), dict) else {}
        table = "%s_%s" % (SRC_TABLE, m.replace("-", "_"))
        if not force and not is_open(m, bm) and o and (m in have or o.get("kept") == 0):
            # Thang da dong: chi doc de lay van tay, nap lai khi khac lan truoc. So dong trong kho lech manifest (ai
            # sua tay) cung nap lai: khong thi --check SAI moi dem cho toi khi co nguoi chay --force
            t0 = time.time()
            n_kho = int(_check_q("SELECT count(*) FROM %s" % _qual(schema, part_name(m)))[0]) if m in have else 0
            if n_kho != o.get("kept"):
                log.warning("%s %s: kho co %d dong, manifest %s — nap lai", src, m, n_kho, o.get("kept"))
            else:
                rows, sha = stream(path, table)
                if rows == o.get("rows") and sha == o.get("sha256"):
                    info[m] = {"rows": rows, "sha256": sha, "kept": o.get("kept"), "nap": False,
                               "hash_secs": round(time.time() - t0, 1)}
                    if o.get("kept"):
                        window.append(m)
                    log.info("%s %s: thang da dong, van tay khong doi (%d dong) — giu", src, m, rows)
                    continue
                log.warning("%s %s: thang da dong nhung van tay doi (%s/%s -> %d/%s) — nap lai", src, m,
                            o.get("rows"), str(o.get("sha256"))[:12], rows, sha[:12])
        info[m] = load_month(src, path, m, rec)
        if info[m]["kept"]:
            window.append(m)
            attach.append(m)
    drop = sorted((have - set(window)) | (have & set(attach)))
    rec["months"] = info
    rec["window"] = sorted(window)
    t0 = time.time()
    _sql(swap_sql(src, attach, drop), "doi ban %s" % schema)
    _set_cutoff_comment(src)
    rec["swap_secs"] = round(time.time() - t0, 1)
    rec["attached"] = sorted(attach)
    rec["dropped"] = sorted(m for m in drop if m not in attach)
    sizes = _check_q("SELECT c.relname || '|' || pg_total_relation_size(c.oid) FROM pg_inherits i JOIN pg_class c ON "
                     "c.oid = i.inhrelid WHERE i.inhparent = %s::regclass ORDER BY 1"
                     % lr._lit("%s.%s" % (schema, PARENT)))
    rec["bytes"] = {month_of_part(a): int(b) for a, b in (r.split("|") for r in sizes)}
    log.info("%s: cua so %s (%d thang), gan %s, DROP %s, %.1f GB", src, ", ".join(rec["window"]) or "-",
             len(window), ", ".join(rec["attached"]) or "-", ", ".join(rec["dropped"]) or "-",
             sum(rec["bytes"].values()) / 1e9)


# ----------------------------------------------------------------------------- job
def run(dest: str, sources=tuple(lr.LIVE), force=False) -> dict:
    """Tra {"ok", "sources": {nguon: nap_xong|da_co|cho_file|bo_qua|loi}, "canh_bao": [...]}. Khoa load_raw.lock."""
    os.makedirs(dest, exist_ok=True)
    token = lr.acquire_lock(dest)
    if not token:
        return {"ok": False, "locked": True, "sources": {}, "canh_bao": []}
    lr._HELD.update(dest=dest, token=token)
    try:
        return _run_locked(dest, sources, force)
    finally:
        lr._HELD.update(dest=None, token=None)
        lr.release_lock(dest, token)


def _run_locked(dest: str, sources, force: bool) -> dict:
    drive = drive_fetch.read_manifest(dest)
    em = read_manifest(dest)
    result = {"ok": True, "sources": {}, "canh_bao": []}
    try:
        prepare()
    except (LoadError, bc.CoreError, lr.LoadError, OSError) as e:
        log.error("khong chuan bi duoc schema eq: %s", e)
        result["ok"] = False
        result["sources"] = {s: "loi" for s in sources}
    for src in sources if result["ok"] else ():
        entry, why = lr.source_entry(drive, src)
        if not entry:
            log.warning("%s: BO QUA — %s", src, why)
            result["sources"][src] = "bo_qua"
            result["ok"] = False
            continue
        old = em["sources"].get(src) or {}
        try:
            have = sorted(m for m in partitions(SRC[src]).values() if m)
            present = file_in_pg(entry["name"])
        except LoadError as e:
            log.error("%s: %s", src, e)
            result["sources"][src] = "loi"
            result["ok"] = False
            continue
        same = (old.get("status") == "ok" and old.get("file") == entry["name"] and old.get("id") == entry["id"]
                and sorted(old.get("window") or []) == have)
        if same and not force:
            log.info("%s: da nap eq tu %s (%d thang), bo qua", src, entry["name"], len(have))
            result["sources"][src] = "da_co"
            continue
        if not present:
            msg = "%s: cho file %s (khong co trong %s) — eq giu ban %s" % (
                src, entry["name"], _in_pg(""), old.get("file") or "(chua nap lan nao)")
            log.warning("CANH BAO: %s", msg)
            result["sources"][src] = "cho_file"
            result["canh_bao"].append(msg)
            continue
        rec = {"source": src, "file": entry["name"], "id": entry["id"], "live_factory": lr.LIVE[src],
               "go_live": go_live(src), "status": "loading", "error": None,
               "started_at": dt.datetime.now(VN).isoformat(timespec="seconds")}
        t0 = time.time()
        try:
            load_source(src, entry, rec, old, force)
            rec["status"] = "ok"
            result["sources"][src] = "nap_xong"
        except (LoadError, lr.LoadError, bc.CoreError, OSError) as e:
            rec["status"] = "error"
            rec["error"] = str(e)[-lr.STDERR_KEEP:]
            result["sources"][src] = "loi"
            result["ok"] = False
            log.error("%s: %s (eq giu ban cu)", src, e)
            try:
                cleanup()
            except (LoadError, OSError) as e2:
                log.error("%s: khong don duoc bang dung do: %s", src, e2)
        rec["secs"] = round(time.time() - t0, 1)
        rec["finished_at"] = dt.datetime.now(VN).isoformat(timespec="seconds")
        if rec["status"] == "ok" or not old:
            em["sources"][src] = rec
        else:
            # Ban cu con nguyen trong kho -> giu ban ghi cu (--check so voi no), kem loi lan nay
            em["sources"][src] = dict(old, last_error=rec["error"], last_error_file=entry["name"])
        write_manifest(dest, em)
    em["last_run"] = {"at": dt.datetime.now(VN).isoformat(timespec="seconds"), "ok": result["ok"],
                      "sources": dict(result["sources"]), "canh_bao": list(result["canh_bao"])}
    write_manifest(dest, em)
    return result


# ----------------------------------------------------------------------------- kiem
def _view_errs() -> list:
    """View eq.thong_so phai DUNG ban view_sql() sinh ra (so md5 pg_get_viewdef trong transaction ROLLBACK, nhu
    build_sun_core._check_view_defs) va security_invoker."""
    exp = "eq_kiem"
    q = ("SELECT %s || '|' || coalesce((SELECT md5(pg_get_viewdef(c.oid)) || '|' || coalesce(array_to_string("
         "c.reloptions, ','), '') FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind = 'v' "
         "AND n.nspname = %s AND c.relname = %s), '-|-')")
    sql = ("BEGIN;\nSET LOCAL lock_timeout = '%s';\nSET LOCAL statement_timeout = '%s';\nCREATE SCHEMA %s;\n%s%s;\n"
           "ROLLBACK;\n" % (bc.CHECK_LOCK_TIMEOUT, bc.CHECK_STATEMENT_TIMEOUT, exp, view_sql(exp),
                            "\nUNION ALL ".join(q % (lr._lit(s), lr._lit(s), lr._lit(PARENT)) for s in (exp, VIEW))))
    app = "sun_load_eq_" + secrets.token_hex(6)
    args = ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s" % (CORE_DB, app), "-X", "-q", "-A", "-t",
            "-v", "ON_ERROR_STOP=1", "-f", "-"]
    try:
        out = bsc._run(args, app, "dung view mong doi", sql)
    except bc.CoreError as e:
        return ["khong so duoc dinh nghia view %s.%s: %s" % (VIEW, PARENT, str(e)[-300:])]
    got = {}
    for ln in out.splitlines():
        if ln.count("|") >= 2:
            s, md5, opts = ln.split("|", 2)
            got[s] = (md5, opts)
    act, want = got.get(VIEW), got.get(exp)
    if not act or act[0] == "-":
        return ["thieu view %s.%s" % (VIEW, PARENT)]
    errs = []
    if not want or act[0] != want[0]:
        errs.append("view %s.%s sai dinh nghia (khac ban load_eq sinh ra) — chay load_eq" % (VIEW, PARENT))
    return errs


def _object_errs() -> list:
    """eq_tms/eq_djvn chi bang cha thong_so (p) + phan vung p_YYYY_MM (r) gan vao no; eq chi view thong_so security
    _invoker; khong ham/policy; khong quan he nao trong 3 schema cho sun_reader GHI."""
    errs = []
    ok = ("(n.nspname IN (%s) AND ((c.relkind = 'p' AND c.relname = %s) OR (c.relkind = 'r' AND c.relname ~ %s AND "
          "EXISTS (SELECT 1 FROM pg_inherits i JOIN pg_class k ON k.oid = i.inhparent WHERE i.inhrelid = c.oid AND "
          "k.relname = %s AND k.relnamespace = c.relnamespace)))) OR (n.nspname = %s AND c.relkind = 'v' AND "
          "c.relname = %s)" % (bc._lits(SRC.values()), lr._lit(PARENT), lr._lit("^" + PART_RX.pattern + "$"),
                              lr._lit(PARENT), lr._lit(VIEW), lr._lit(PARENT)))
    for r in _check_q("SELECT n.nspname || '.' || c.relname || ' (' || c.relkind::text || ')' FROM pg_class c JOIN "
                      "pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname IN (%s) AND c.relkind IN ('r', 'p', "
                      "'v', 'm', 'f', 'S') AND NOT (%s) ORDER BY 1" % (bc._lits(bc.EQ_SCHEMAS), ok)):
        errs.append("quan he la %s" % r)
    for r in _check_q("SELECT n.nspname || '.' || p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = "
                      "p.pronamespace WHERE n.nspname IN (%s) ORDER BY 1" % bc._lits(bc.EQ_SCHEMAS)):
        errs.append("ham la %s" % r)
    for r in _check_q("SELECT p.polname || ' tren ' || n.nspname || '.' || c.relname FROM pg_policy p JOIN pg_class c "
                      "ON c.oid = p.polrelid JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname IN (%s) "
                      "ORDER BY 1" % bc._lits(bc.EQ_SCHEMAS)):
        errs.append("policy %s" % r)
    for r in _check_q("SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = "
                      "c.relnamespace WHERE n.nspname IN (%s) AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND "
                      "has_table_privilege(%s, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE') ORDER BY 1"
                      % (bc._lits(bc.EQ_SCHEMAS), lr._lit(bc.READER_ROLE))):
        errs.append("role %s GHI duoc %s" % (bc.READER_ROLE, r))
    for r in _check_q("SELECT c.relname FROM pg_class c WHERE c.relkind = 'v' AND c.relnamespace = %s::regnamespace "
                      "AND c.relname = %s AND NOT EXISTS (SELECT 1 FROM pg_options_to_table(c.reloptions) o WHERE "
                      "o.option_name = 'security_invoker' AND o.option_value::boolean)"
                      % (lr._lit(VIEW), lr._lit(PARENT))):
        errs.append("view %s.%s khong security_invoker (chay bang quyen chu)" % (VIEW, r))
    return errs


def _source_errs(dest: str, src: str, rec: dict, last: dict, raws, stats: dict) -> list:
    schema, fac, gl = SRC[src], lr.LIVE[src], go_live(src)
    errs = []
    # Cot bang cha dung thu tu/ten eq_cols (bang tao boi phien ban cu, vd con serial_nhan -> chay load_eq)
    want_cols = [c for c, _, _ in eq_cols(src)]
    got_cols = _check_q("SELECT a.attname FROM pg_attribute a WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT "
                        "a.attisdropped ORDER BY a.attnum" % lr._lit("%s.%s" % (schema, PARENT)))
    if got_cols != want_cols:
        errs.append("%s: cot %s.%s %s, can %s — chay load_eq" % (src, schema, PARENT, got_cols, want_cols))
    parts = partitions(schema)
    have = {m: p for p, m in parts.items() if m}
    state = last.get(src)
    raw = lr.newest_db(raws, src)
    raw_day = lr.parse_raw(raw)[1] if raw else None
    if rec.get("status") != "ok" or not isinstance(rec.get("window"), list):
        if state == "cho_file" and not have:
            log.warning("CANH BAO: %s: chua nap eq lan nao (cho file backup)", src)
            stats[src] = {"thang": 0, "dong": 0}
            return []
        return ["%s: eq_manifest khong co ban nap OK (trang thai %r) ma %s co %d thang"
                % (src, rec.get("status"), schema, len(have))]
    k = drive_fetch.backup_key(str(rec.get("file") or ""))
    eq_day = k[0].replace("-", "") if k else None
    if raw_day and (not eq_day or eq_day < raw_day):
        if state == "cho_file":
            log.warning("CANH BAO: %s: eq tu %s cu hon DB raw moi nhat %s (cho file backup)", src, rec.get("file"), raw)
        else:
            errs.append("%s: eq nap tu %s, cu hon DB raw moi nhat %s (last_run %r) — chay load_eq"
                        % (src, rec.get("file"), raw, state))
    window = sorted(rec["window"])
    months = rec.get("months") if isinstance(rec.get("months"), dict) else {}
    if len(window) > KEEP_MONTHS:
        errs.append("%s: cua so %d thang > %d" % (src, len(window), KEEP_MONTHS))
    for m in window:
        if gl and m < gl:
            errs.append("%s: thang %s truoc go-live %s trong cua so" % (src, m, gl))
    bm = backup_month(str(rec.get("file") or ""))
    for m in window:
        if bm and m > next_month(bm):
            errs.append("%s: thang %s sau thang cua file backup %s" % (src, m, bm))
    for m in sorted(set(window) - set(have)):
        errs.append("%s: thieu thang %s (manifest co, %s khong co phan vung %s)" % (src, m, schema, part_name(m)))
    for m in sorted(set(have) - set(window)):
        errs.append("%s: thang %s ngoai cua so (%s.%s)" % (src, m, schema, have[m]))
    for p, m in parts.items():
        if not m:
            errs.append("%s: phan vung ten la %s.%s" % (src, schema, p))
    # Mot lan quet moi nguon: so dong tung thang + cac dieu kien sai. Cot suy ra tinh lai bang CUNG ham luc nap
    bad = {
        "nha_may": "i_factory_code IS DISTINCT FROM %s" % lr._lit(fac),
        "truoc_go_live": ("ngay_vn < DATE %s" % lr._lit(gl + "-01")) if gl else "false",
        "value_num": "value_num IS DISTINCT FROM (%s)" % value_num_sql("value"),
        "lech_ngay": "thoi_gian_vn::date <> ngay_vn",
    }
    got = {}
    if have:
        sel = ", ".join("count(*) FILTER (WHERE %s)" % c for c in bad.values())
        for r in _check_q("SELECT to_char(ngay_vn, 'YYYY-MM') || '|' || count(*) || '|' || count(*) FILTER (WHERE "
                          "i_state <> 'DELETED') || '|' || concat_ws('|', %s) FROM %s GROUP BY to_char(ngay_vn, 'YYYY-MM') ORDER BY 1"
                          % (sel, _qual(schema, PARENT))):
            f = r.split("|")
            got[f[0]] = [int(x) for x in f[1:]]
    tot = [0] * (2 + len(bad))
    for m, v in got.items():
        tot = [a + b for a, b in zip(tot, v)]
    for m in window:
        want = (months.get(m) or {}).get("kept")
        n = got.get(m, [0])[0]
        if want != n:
            errs.append("%s: so dong thang %s = %d, manifest %s" % (src, m, n, want))
    for i, (name, _) in enumerate(bad.items()):
        if tot[2 + i]:
            errs.append("%s: %d dong sai %s" % (src, tot[2 + i], name))
    stats[src] = {"thang": len(have), "dong": tot[0], "dong_song": tot[1], "file": rec.get("file")}
    log.info("%s: %s — %d thang (%s), %d dong, %d dong khong DELETED", src, schema, len(have),
             ", ".join(sorted(have)) or "-", tot[0], tot[1])
    return errs


def check_errs(dest: str, sources=tuple(lr.LIVE), stats=None) -> list:
    stats = {} if stats is None else stats
    if CORE_DB not in lr.list_dbs():
        return ["chua co DB %s" % CORE_DB]
    have = set(_check_q("SELECT nspname FROM pg_namespace WHERE nspname IN (%s)" % bc._lits(bc.EQ_SCHEMAS)))
    lost = [s for s in bc.EQ_SCHEMAS if s not in have]
    if lost:
        return ["thieu schema %s trong %s — chay load_eq" % (", ".join(lost), CORE_DB)]
    em = read_manifest(dest)
    last = em.get("last_run") if isinstance(em.get("last_run"), dict) else {}
    last = last.get("sources") if isinstance(last.get("sources"), dict) else {}
    errs = _object_errs() + _view_errs()
    raws = lr.list_dbs()
    for src in sources:
        errs += _source_errs(dest, src, em["sources"].get(src) or {}, last, raws, stats)
    # sun_reader doc duoc view that (qua security_invoker can quyen tren bang cha), khong ghi duoc (default read-only)
    try:
        bsc._reader("SELECT count(*) FROM (SELECT 1 FROM %s LIMIT 1) x" % _qual(VIEW, PARENT), "doc eq")
    except bc.CoreError as e:
        errs.append("role %s khong doc duoc %s.%s: %s" % (bc.READER_ROLE, VIEW, PARENT, str(e)[-300:]))
    return errs


def check(dest: str, sources=tuple(lr.LIVE)) -> bool:
    stats = {}
    try:
        errs = check_errs(dest, sources, stats)
    except (LoadError, lr.LoadError, bc.CoreError) as e:
        errs = [str(e)]
    for e in errs:
        log.error("%s: %s", CORE_DB, e)
    log.info("eq: %s", "DAT" if not errs else "SAI (%d loi)" % len(errs))
    return not errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Nap t_equipment_raw_data vao sun_core (schema eq_tms/eq_djvn, view eq)")
    ap.add_argument("--dest", default=None, help="thu muc chua drive_manifest.json (mac dinh giong drive_fetch)")
    ap.add_argument("--source", action="append", choices=list(lr.LIVE), help="chi nguon nay (lap lai duoc)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="chi kiem, khong nap")
    mode.add_argument("--force", action="store_true", help="nap lai ca khi da nap tu dung file")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s")
    dest = a.dest or drive_fetch.default_dest()
    sources = tuple(a.source or lr.LIVE)
    if a.check:
        try:
            ok = check(dest, sources)
        except (LoadError, lr.LoadError, bc.CoreError, OSError) as e:
            log.error("%s", e)
            ok = False
        log.info("KIEM: %s", "DAT" if ok else "SAI")
        return 0 if ok else 1
    res = run(dest, sources, force=a.force)
    if res.get("locked"):
        log.error("KET QUA: KHONG CHAY — load_raw.lock dang bi giu (dang nap raw / dung sun_core)")
        return 1
    warn = (" | CANH BAO: " + "; ".join(res["canh_bao"])) if res["canh_bao"] else ""
    log.info("KET QUA: %s %s%s", "DU" if res["ok"] else "CO LOI", res["sources"], warn)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
