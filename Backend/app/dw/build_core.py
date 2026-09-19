# -*- coding: utf-8 -*-
"""B03a — Dung schema `mes_core` (bang dim_*) ben trong DB raw moi nhat cua tung nguon.

  python -m app.dw.build_core                  # dung cho moi nguon (TMS, DJVN)
  python -m app.dw.build_core --source TMS     # chi mot nguon
  python -m app.dw.build_core --check          # kiem mes_core: du bang, khong cot cam, so dong khop raw

mes_core nam TRONG tung DB raw (khong dblink/fdw): cau hoi doc mot DB la du. SQL nam o
app/dw/sql/core_*.sql, noi theo ten, chay qua `docker exec -i sun_dw psql -f -` trong MOT
transaction: dung mes_core_new -> DROP mes_core -> RENAME. Loi giua chung thi ROLLBACK, ban cu
con nguyen. Dung chung khoa `load_raw.lock` voi load_raw: khong dung trong luc dang nap/doi DB.

Doc lap voi app.settings (giong load_raw).
"""
import argparse
import glob
import logging
import os
import re
import secrets
import subprocess
import sys

from app.dw import drive_fetch
from app.dw import load_raw as lr

log = logging.getLogger("build_core")

SQL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sql")
SQL_GLOB = "core_*.sql"
# Hai ten hang duy nhat duoc DROP; khong bao gio ghep ten schema tu dau vao
SCHEMA = "mes_core"
SCHEMA_NEW = "mes_core_new"

# Dung that ~20 giay cho ca hai nguon; 30 phut la du rong ma van khong treo vo han
DEFAULT_BUILD_TIMEOUT = 1800
DEFAULT_LOCK_TIMEOUT = "30s"
LOCK_TIMEOUT_RX = re.compile(r"[0-9]{1,6}(ms|s|min)", re.ASCII)

# Bang dim -> (bang raw nguon, cot id trong dim). So dong dim phai bang so dong raw.
# dim_org rieng: moi line/workstation co mat dung mot lan (xem check_source).
DIM_SOURCE = {
    "dim_equipment": ("t_md_equipment_id", "equipment_id"),
    "dim_material": ("t_md_material_master", "material_id"),
    "dim_bom": ("t_md_flatting_bom", "bom_id"),
    "dim_partner": ("t_partner_code", "partner_id"),
    "dim_defect_symptom": ("t_md_defect_symptom_detail", "symptom_id"),
    "dim_loss_cause": ("t_loss_cause", "loss_cause_id"),
}
DIM_TABLES = ("dim_org",) + tuple(DIM_SOURCE)

# Cot khong bao gio duoc vao mes_core (thong tin lien lac, ngan hang, thue, bi mat dang nhap)
FORBIDDEN_COLUMNS = frozenset({
    "i_account_number", "i_account_name", "i_param", "additional_info", "i_remote_address",
    "i_tax_code", "i_phone", "i_address", "i_email", "i_representative",
    "i_business_registration_no", "i_pic", "i_fax", "password", "access_token",
    "mobile_number", "phone_number", "birthday",
})


class CoreError(Exception):
    """Loi dung/kiem mes_core cua mot nguon."""


# ----------------------------------------------------------------------------- phan thuan
def guard_db(db) -> str:
    """Chi DB raw ban chinh: tms_review, *_loading, *_old co the dang bi load_raw doi ten/xoa."""
    p = lr.parse_raw(db)
    if not p or p[2] != "":
        raise CoreError("tu choi dung mes_core trong %r: khong phai DB raw ban chinh" % (db,))
    return db


def sql_files(sql_dir: str = SQL_DIR) -> list:
    return sorted(glob.glob(os.path.join(sql_dir, SQL_GLOB)))


def load_sql(sql_dir: str = SQL_DIR) -> str:
    files = sql_files(sql_dir)
    if not files:
        raise CoreError("khong co file %s trong %s" % (SQL_GLOB, sql_dir))
    parts = []
    for f in files:
        with open(f, "r", encoding="utf-8") as fh:
            parts.append("-- >>> %s\n%s\n" % (os.path.basename(f), fh.read()))
    return "".join(parts)


# ----------------------------------------------------------------------------- goi Postgres
def lock_timeout() -> str:
    # Chuoi nay di thang vao SQL -> chi nhan dang so + don vi, sai thi ve mac dinh
    v = os.getenv("DW_BUILD_LOCK_TIMEOUT", "").strip()
    return v if LOCK_TIMEOUT_RX.fullmatch(v) else DEFAULT_LOCK_TIMEOUT


def _psql_script(sql: str, db: str, factory: str) -> str:
    """Chay ca kich ban qua stdin trong MOT transaction.

    lr._run dat stdin=DEVNULL nen khong dung duoc cho `-f -`; o day truyen input=. ON_ERROR_STOP
    lam psql thoat ngay khi loi -> ket noi dong truoc COMMIT -> Postgres ROLLBACK ca khoi.

    sun_dw de lock_timeout/statement_timeout = 0: mot phien idle-in-transaction dang doc mes_core
    se lam DROP SCHEMA cho mai, va moi nguoi doc moi (chatbot) xep hang sau DROP do. lock_timeout
    cat cho doi khoa; DW_BUILD_TIMEOUT chan tong thoi gian. Het gio thi giet phien cua chinh lan
    dung nay (theo application_name rieng): giet `docker exec` phia client KHONG dung psql trong
    container, phien do van co the COMMIT sau khi ta da bao loi.
    """
    if not isinstance(factory, str) or factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    timeout = lr.env_int("DW_BUILD_TIMEOUT", DEFAULT_BUILD_TIMEOUT)
    app = "sun_build_core_%s" % secrets.token_hex(6)
    head = ("BEGIN;\nSET LOCAL application_name = '%s';\nSET LOCAL lock_timeout = '%s';\n"
            "SET LOCAL statement_timeout = '%ds';\n" % (app, lock_timeout(), timeout))
    args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                                "-v", "factory=" + factory, "-f", "-"]
    try:
        p = subprocess.run(args, input=head + sql + "\nCOMMIT;\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = %s"
                    % lr._lit(app), db)
        except lr.LoadError as e:
            log.error("het gio va khong giet duoc phien %s: %s", app, e)
        raise CoreError("qua %ds (DW_BUILD_TIMEOUT) — da huy lan dung, mes_core cu giu nguyen" % timeout)
    except OSError as e:
        raise CoreError("khong chay duoc %s: %s" % (args[0], e))
    if p.returncode != 0:
        raise CoreError("psql thoat %d: %s" % (p.returncode, (p.stderr or "").strip()[-lr.STDERR_KEEP:]))
    return p.stdout or ""


def _psql(sql: str, db: str) -> list:
    try:
        return lr.psql(sql, db)
    except lr.LoadError as e:
        raise CoreError(str(e))


# ----------------------------------------------------------------------------- dung / kiem
def build_db(db, factory: str, sql_dir: str = SQL_DIR) -> None:
    guard_db(db)
    _psql_script(load_sql(sql_dir), db, factory)


def build(sources) -> dict:
    """Dung mes_core cho tung nguon. Tra {nguon: "xong" | "loi" | "khong_co_db"}."""
    names = lr.list_dbs()
    out = {}
    for src in sources:
        db = lr.newest_db(names, src)
        if not db:
            log.error("%s: khong co DB raw nao", src)
            out[src] = "khong_co_db"
            continue
        try:
            build_db(db, lr.LIVE[src])
            out[src] = "xong"
            log.info("%s: dung %s.%s xong", src, db, SCHEMA)
        except CoreError as e:
            out[src] = "loi"
            log.error("%s: %s — %s (mes_core cu giu nguyen)", src, db, e)
    return out


def check_db(db: str, factory: str, stats=None) -> list:
    """Danh sach loi cua mes_core trong `db` (rong = dat). `stats` (dict) nhan so lieu phu, vd
    orphan_process = so process bi loai khoi dim_org vi khong noi duoc line."""
    errs = []
    have = set(_psql("SELECT table_name FROM information_schema.tables WHERE table_schema=%s"
                     % lr._lit(SCHEMA), db))
    missing = [t for t in DIM_TABLES if t not in have]
    if missing:
        errs.append("thieu bang %s.%s" % (SCHEMA, ", ".join(missing)))
    cols = _psql("SELECT table_name || '.' || column_name FROM information_schema.columns "
                 "WHERE table_schema=%s" % lr._lit(SCHEMA), db)
    bad_cols = sorted(c for c in cols if c.split(".", 1)[-1] in FORBIDDEN_COLUMNS)
    if bad_cols:
        errs.append("cot cam: %s" % ", ".join(bad_cols))
    if _psql("SELECT 1 FROM pg_namespace WHERE nspname=%s" % lr._lit(SCHEMA_NEW), db):
        errs.append("con sot %s" % SCHEMA_NEW)

    for t in DIM_TABLES:
        if t not in have:
            continue
        other = _psql("SELECT count(*) FROM %s.%s WHERE factory IS DISTINCT FROM %s"
                      % (SCHEMA, lr._q(t), lr._lit(factory)), db)
        if int(other[0]):
            errs.append("%s co %s dong factory khac %s" % (t, other[0], factory))
    for t, (src, _id) in DIM_SOURCE.items():
        if t not in have:
            continue
        n_dim = int(_psql("SELECT count(*) FROM %s.%s" % (SCHEMA, lr._q(t)), db)[0])
        n_raw = int(_psql("SELECT count(*) FROM public.%s" % lr._q(src), db)[0])
        log.info("  %s.%s %d dong / public.%s %d dong", SCHEMA, t, n_dim, src, n_raw)
        if n_dim != n_raw:
            errs.append("%s %d dong != %s %d dong" % (t, n_dim, src, n_raw))
    if "dim_org" in have:
        # count(DISTINCT bo ba): bat ca dong lap khong co workstation (line khong process nhan doi vi
        # part trung, process trung khong workstation) — dem theo workstation_id se bo sot
        r = _psql("SELECT count(*), count(DISTINCT (line_id, process_id, workstation_id)), count(DISTINCT line_id), "
                  "count(DISTINCT process_id), count(workstation_id), count(DISTINCT workstation_id) "
                  "FROM %s.dim_org" % SCHEMA, db)[0].split("|")
        n_rows, n_uniq, n_line, n_proc, n_ws, n_ws_d = (int(x) for x in r)
        raw_line = int(_psql("SELECT count(DISTINCT line_id) FROM public.t_md_line", db)[0])
        raw_ws = int(_psql("SELECT count(DISTINCT workstation_id) FROM public.t_md_work_station", db)[0])
        # Process chi vao dim_org khi noi duoc line (cung khoa noi voi core_10_dim.sql)
        r = _psql("SELECT count(DISTINCT p.process_id) FILTER (WHERE l.line_id IS NOT NULL), "
                  "count(DISTINCT p.process_id) FILTER (WHERE l.line_id IS NULL) FROM public.t_md_process p "
                  "LEFT JOIN public.t_md_line l ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code",
                  db)[0].split("|")
        raw_proc, orphan = int(r[0]), int(r[1])
        if stats is not None:
            stats.update(dim_org_rows=n_rows, orphan_process=orphan)
        log.info("  %s.dim_org %d dong, %d line (raw %d), %d process (raw noi duoc line %d), "
                 "%d workstation (raw %d)", SCHEMA, n_rows, n_line, raw_line, n_proc, raw_proc, n_ws_d, raw_ws)
        if orphan:
            # Khong phai loi (vd DJVN: 1 process DELETED tro line nha may khac) nhung phai hien ra
            log.warning("  dim_org loai %d process mo coi (khong noi duoc t_md_line)", orphan)
        if n_rows != n_uniq:
            errs.append("dim_org nhan dong (%d dong / %d bo line-process-workstation)" % (n_rows, n_uniq))
        if n_line != raw_line:
            errs.append("dim_org %d line != t_md_line %d" % (n_line, raw_line))
        if n_proc != raw_proc:
            errs.append("dim_org %d process != %d process noi duoc line" % (n_proc, raw_proc))
        if n_ws != n_ws_d:
            errs.append("dim_org lap workstation (%d dong / %d id)" % (n_ws, n_ws_d))
        if n_ws_d != raw_ws:
            errs.append("dim_org %d workstation != t_md_work_station %d" % (n_ws_d, raw_ws))
    return errs


def check(sources) -> bool:
    names = lr.list_dbs()
    ok = True
    for src in sources:
        db = lr.newest_db(names, src)
        if not db:
            log.error("%s: khong co DB raw nao", src)
            ok = False
            continue
        stats = {}
        try:
            errs = check_db(db, lr.LIVE[src], stats)
        except CoreError as e:
            errs = [str(e)]
        for e in errs:
            log.error("%s: %s — %s", src, db, e)
        ok = ok and not errs
        log.info("%s: %s.%s %s, process mo coi bi loai: %s", src, db, SCHEMA,
                 "DAT" if not errs else "SAI (%d loi)" % len(errs), stats.get("orphan_process", "?"))
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dung mes_core (dim_*) trong DB raw moi nhat")
    ap.add_argument("--dest", default=None,
                    help="thu muc chua load_raw.lock (mac dinh giong drive_fetch/load_raw)")
    ap.add_argument("--source", action="append", choices=list(lr.LIVE), help="chi nguon nay (lap lai duoc)")
    ap.add_argument("--check", action="store_true", help="chi kiem mes_core, khong dung")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s")
    sources = tuple(a.source or lr.LIVE)
    if a.check:
        try:
            ok = check(sources)
        except (CoreError, lr.LoadError, OSError) as e:
            log.error("%s", e)
            ok = False
        log.info("KIEM: %s", "DAT" if ok else "SAI")
        return 0 if ok else 1

    dest = a.dest or drive_fetch.default_dest()
    os.makedirs(dest, exist_ok=True)
    token = lr.acquire_lock(dest)
    if not token:
        log.error("load_raw.lock dang bi giu (dang nap mes_raw) — khong dung mes_core")
        return 1
    try:
        res = build(sources)
    except (CoreError, lr.LoadError, OSError) as e:
        log.error("%s", e)
        return 1
    finally:
        lr.release_lock(dest, token)
    ok = all(v == "xong" for v in res.values())
    log.info("KET QUA: %s %s", "DU" if ok else "CO LOI", res)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
