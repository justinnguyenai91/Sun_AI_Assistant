# -*- coding: utf-8 -*-
"""B03a/B03b/B03c — Dung schema `mes_core` (bang dim_*, fact_*) ben trong DB raw moi nhat cua tung nguon.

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
# Thong diep Postgres khi ::date gap chuoi rac -> gan them goi y de nguoi van hanh biet tim o dau
DATE_ERR_RX = re.compile(r"invalid input syntax for type date|date/time field value out of range|datestyle",
                         re.IGNORECASE)
# Cot ngay kieu chuoi trong raw -> (bang, khoa, cot ngay). Loi ::date chi noi "dong nao do sai":
# gan luon lenh dan-la-chay de nguoi van hanh thay ngay dong hong, khong phai tu viet truy van.
DATE_COLS = (("t_production_scan", "i_scan_id", "i_scan_date"),
             ("t_md_production_order", "i_prod_order_id", "i_plan_date"),
             ("t_process_defect", "process_defect_id", "defect_date"),
             ("t_part_defect", "part_defect_id", "defect_date"))
DATE_HINT = "tim dong ngay hong (thay <db> bang ten DB raw):\n" + "\n".join(
    "  docker exec -i sun_dw psql -U sun_dw -d <db> -Atc \"SELECT %s, %s FROM public.%s "
    "WHERE %s !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' LIMIT 20\"" % (key, col, tbl, col)
    for tbl, key, col in DATE_COLS)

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

# Bang fact -> (bang raw nguon, bi danh trong dieu kien loc, dieu kien loc). So dong fact phai bang
# so dong raw qua CUNG dieu kien voi SQL: dieu kien chi viet o day roi truyen sang psql qua `-v`,
# SQL chi co `WHERE :scan_filter` -> khong the lech hai ben nua.
# Dieu kien PHAI co bi danh: trong SQL, scan/defect deu noi voi line/process/workstation von cung co
# cot i_state -> `i_state = ...` tran se la "column reference is ambiguous".
# Trang thai "con tinh" cua BANG SU KIEN. HIDDEN khong phai la da xoa: MES an mot muc di de nguoi
# dung khong chon nham khi tao du lieu MOI (vd line ngung san xuat), con du lieu qua khu da phat sinh
# thi bao cao van phai cong. Chi DELETED moi la "khong ton tai". Bang dim KHONG loc gi ca (con phai
# tra nguoc ma cu), day chi ap cho fact.
# Bo DELETED that su doi so: PO raw 18/09 TMS 3.300 -> 3.292 (bot 8 dong, 8.888 san pham ke hoach),
# DJVN 4.792 -> 4.790 (bot 400).
STATE_LIVE = "i_state <> 'DELETED'"
SCAN_FILTER = "s.final_yn = 'Y' AND s.%s AND s.i_cancel_time IS NULL" % STATE_LIVE
DEFECT_FILTER = "d." + STATE_LIVE
PO_FILTER = "o." + STATE_LIVE
FACT_SOURCE = {
    "fact_production_order": ("t_md_production_order", "o", PO_FILTER),
    "fact_production_scan": ("t_production_scan", "s", SCAN_FILTER),
}
# fact_defect gop hai bang raw (hai cach dang ky loi) nen khong nam trong FACT_SOURCE: --check dem
# rieng tung source_table. Gia tri = level bat buoc cua nguon do.
DEFECT_TABLE = "fact_defect"
DEFECT_SOURCE = {"t_process_defect": "product", "t_part_defect": "part"}
DEFECT_LEVELS = frozenset(DEFECT_SOURCE.values())
# 'none' = loi cong doan khong co dong nao o t_serial_process_defect lan t_model_process_defect:
# van la mot su kien loi that, qty dem 1 (xem core_30_defect.sql)
DEFECT_MODES = frozenset({"serial", "model", "none"})
FACT_TABLES = tuple(FACT_SOURCE) + (DEFECT_TABLE,)
ALL_TABLES = DIM_TABLES + FACT_TABLES
# Khoa ma cau hoi san luong luon can: NULL o day nghia la mot phep noi da gay (raw that = 0)
# qty/date NULL: sum()/loc theo ngay bo qua dong do am tham. plan_date cua PO KHONG o day (PO co the
# chua co ngay ke hoach hop le).
# scan.shift co mac dinh (xem core_20) nen bat buoc khac NULL; defect.date/po/line KHONG o day: raw
# that co dong thieu, do la chuyen cua MES -> chi dem trong --check.
# po_no/model_code KHONG o day nua (B03c): tu khi PO loc DELETED, mot luot quet tro toi PO da xoa se
# mat po_no ma van la dong that -> dem vao *_po_orphan (raw 18/09: 0 dong ca hai nguon) thay vi bao loi.
FACT_NOT_NULL = {
    "fact_production_scan": ("line_code", "workstation_code", "qty", "date", "shift"),
    DEFECT_TABLE: ("level", "register_mode", "qty", "source_table", "src_id"),
}
# Ty le dong tro toi PO ma khong noi duoc, tu day tro len thi ghi ro la bat thuong trong log
PO_ORPHAN_WARN_PCT = 1.0
# Lenh "hoan thanh" dung de so sum(qty) scan voi actual_qty cua PO (chi ghi log)
PO_DONE_STATUS = "D019003"

# Kieu cot ma cau hoi tinh toan dua vao: kieu lech (vd qty thanh text vi raw doi kieu) thi sum/so
# sanh ngay se sai am tham -> --check bat. Gia tri = cac data_type chap nhan (information_schema).
_TS = frozenset({"timestamp without time zone", "timestamp with time zone"})
_NUM = frozenset({"double precision", "numeric"})
EXPECTED_TYPES = {
    "fact_production_scan.qty": frozenset({"numeric"}),
    "fact_production_scan.date": frozenset({"date"}),
    "fact_production_scan.scan_time": _TS,
    "fact_production_order.plan_qty": _NUM,
    "fact_production_order.actual_qty": _NUM,
    "fact_production_order.defect_qty": _NUM,
    "fact_production_order.plan_date": frozenset({"date"}),
    # qty cua loi la phan so that (vat tu tinh theo met/kg) -> numeric, khong duoc thanh text/int
    "fact_defect.qty": frozenset({"numeric"}),
    "fact_defect.scrap_qty": frozenset({"numeric"}),
    "fact_defect.date": frozenset({"date"}),
    "fact_defect.defect_time": _TS,
}

# --check chi doc: bang mes_core dang bi dung/khoa thi bao SAI nhanh thay vi xep hang vo han
CHECK_LOCK_TIMEOUT = "10s"
CHECK_STATEMENT_TIMEOUT = "120s"

# Cot khong bao gio duoc vao mes_core (thong tin lien lac, ngan hang, thue, bi mat dang nhap)
FORBIDDEN_COLUMNS = frozenset({
    "i_account_number", "i_account_name", "i_param", "additional_info", "i_remote_address",
    "i_tax_code", "i_phone", "i_address", "i_email", "i_representative",
    "i_business_registration_no", "i_pic", "i_fax", "password", "access_token",
    "mobile_number", "phone_number", "birthday", "i_tax_address", "i_full_name",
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

    application_name dat ngay luc ket noi (conninfo) chu khong SET LOCAL: phien mang ten tu dau,
    ke ca khi dang cho khoa o cau dau tien. `db` duoc ghep vao conninfo nen phai qua guard_db
    truoc (chi [a-z0-9_], khong co khoang trang/dau nhay de chen them tham so ket noi).
    """
    if not isinstance(factory, str) or factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    guard_db(db)
    timeout = lr.env_int("DW_BUILD_TIMEOUT", DEFAULT_BUILD_TIMEOUT)
    app = "sun_build_core_%s" % secrets.token_hex(6)
    # DateStyle co dinh: i_scan_date/i_plan_date la chuoi, ::date doc theo DateStyle cua server ->
    # cung mot chuoi '03/04/2026' ra ngay khac nhau tuy cau hinh. ISO,YMD chi nhan dang nam truoc;
    # chuoi rac thi ca lan dung loi (ban cu giu nguyen) thay vi ra ngay sai am tham.
    head = ("BEGIN;\nSET LOCAL DateStyle = 'ISO, YMD';\nSET LOCAL lock_timeout = '%s';\n"
            "SET LOCAL statement_timeout = '%ds';\n" % (lock_timeout(), timeout))
    # scan_filter/defect_filter di qua -v chu khong ghep vao chuoi SQL: dieu kien loc chi dinh nghia
    # mot lan o file nay, --check dem raw bang dung chuoi do -> khong con canh "sua SQL quen sua check"
    args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s" % (db, app),
                                "-X", "-q", "-v", "ON_ERROR_STOP=1", "-v", "factory=" + factory,
                                "-v", "po_filter=" + PO_FILTER, "-v", "scan_filter=" + SCAN_FILTER,
                                "-v", "defect_filter=" + DEFECT_FILTER, "-f", "-"]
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
        err = (p.stderr or "").strip()
        hint = " — loi dinh dang ngay: %s" % DATE_HINT if DATE_ERR_RX.search(err) else ""
        raise CoreError("psql thoat %d: %s%s" % (p.returncode, err[-lr.STDERR_KEEP:], hint))
    return p.stdout or ""


def _psql(sql: str, db: str) -> list:
    # Chi --check goi ham nay: sun_dw de timeout = 0, mot lan dung/phien giu khoa mes_core se lam
    # --check treo theo -> cat bang lock_timeout/statement_timeout cua rieng phien kiem
    head = "SET lock_timeout = '%s'; SET statement_timeout = '%s'; " % (CHECK_LOCK_TIMEOUT, CHECK_STATEMENT_TIMEOUT)
    try:
        return lr.psql(head + sql, db)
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
    orphan_process = so process bi loai khoi dim_org vi khong noi duoc line, po_match = (khop, tong),
    scan_shift_defaulted = so luot quet phai lay ca mac dinh, defect_by_level = {level: (dong, sum qty)},
    defect_qty_nonpositive = so dong loi co qty <= 0."""
    errs = []
    have = set(_psql("SELECT table_name FROM information_schema.tables WHERE table_schema=%s"
                     % lr._lit(SCHEMA), db))
    missing = [t for t in ALL_TABLES if t not in have]
    if missing:
        errs.append("thieu bang %s.%s" % (SCHEMA, ", ".join(missing)))
    rows = _psql("SELECT table_name || '.' || column_name || '|' || data_type FROM information_schema.columns "
                 "WHERE table_schema=%s" % lr._lit(SCHEMA), db)
    types = dict(r.split("|", 1) for r in rows)
    bad_cols = sorted(c for c in types if c.split(".", 1)[-1] in FORBIDDEN_COLUMNS)
    if bad_cols:
        errs.append("cot cam: %s" % ", ".join(bad_cols))
    bad_type = set()
    for c, ok_types in sorted(EXPECTED_TYPES.items()):
        if c.split(".", 1)[0] not in have:
            continue
        if types.get(c) not in ok_types:
            bad_type.add(c.split(".", 1)[0])
            errs.append("%s kieu %s, can %s" % (c, types.get(c, "<khong co cot>"), "|".join(sorted(ok_types))))
    if _psql("SELECT 1 FROM pg_namespace WHERE nspname=%s" % lr._lit(SCHEMA_NEW), db):
        errs.append("con sot %s" % SCHEMA_NEW)

    for t in ALL_TABLES:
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
    errs.extend(_check_facts(db, have, bad_type, stats))
    return errs


def _check_facts(db: str, have: set, bad_type: set, stats) -> list:
    """Dem/NULL chay tren moi bang fact co mat; so khop PO chi khi kieu cot dung (qty text thi sum() loi)."""
    errs = []
    for t, (src, alias, cond) in FACT_SOURCE.items():
        if t not in have:
            continue
        n_fact = int(_psql("SELECT count(*) FROM %s.%s" % (SCHEMA, lr._q(t)), db)[0])
        n_raw = int(_psql("SELECT count(*) FROM public.%s %s%s"
                          % (lr._q(src), alias, " WHERE " + cond if cond else ""), db)[0])
        log.info("  %s.%s %d dong / public.%s %d dong%s", SCHEMA, t, n_fact, src, n_raw,
                 " (loc: %s)" % cond if cond else "")
        if n_fact != n_raw:
            errs.append("%s %d dong != %s %d dong theo dieu kien loc" % (t, n_fact, src, n_raw))
    for t, cols in FACT_NOT_NULL.items():
        if t not in have:
            continue
        r = _psql("SELECT %s FROM %s.%s" % (", ".join("count(*) FILTER (WHERE %s IS NULL)" % lr._q(c) for c in cols),
                                            SCHEMA, lr._q(t)), db)[0].split("|")
        for c, n in zip(cols, r):
            if int(n):
                errs.append("%s.%s NULL %s dong" % (t, c, n))
    if "fact_production_order" in have:
        # po_id la khoa cua moi cau hoi PO: trung thi sum(plan_qty) gap doi ma dem dong van khop raw
        r = _psql("SELECT count(*) - count(DISTINCT po_id) FROM %s.fact_production_order" % SCHEMA, db)[0]
        if int(r):
            errs.append("fact_production_order trung po_id: %s dong thua" % r)
        # PO khong noi duoc line/model: raw that TMS 3/0 — khong phai loi cua kho nhung cau hoi
        # "lenh nay chay line nao" se tra rong, phai biet co bao nhieu dong nhu vay
        r = _psql("SELECT count(*) FILTER (WHERE line_code IS NULL), count(*) FILTER (WHERE model_code IS NULL) "
                  "FROM %s.fact_production_order" % SCHEMA, db)[0].split("|")
        if stats is not None:
            stats["po_line_null"], stats["po_model_null"] = int(r[0]), int(r[1])
        if int(r[0]) or int(r[1]):
            log.warning("  fact_production_order %s dong line_code NULL, %s dong model_code NULL", r[0], r[1])
    for t, key in (("fact_production_scan", "scan_po_orphan"), (DEFECT_TABLE, "defect_po_orphan")):
        if t not in have or "fact_production_order" not in have:
            continue
        errs.extend(_check_po_link(db, t, key, stats))
    if "fact_production_scan" in have:
        n_def = int(_psql("SELECT count(*) FROM %s.fact_production_scan WHERE shift_defaulted" % SCHEMA, db)[0])
        if stats is not None:
            stats["scan_shift_defaulted"] = n_def
        if n_def:
            # Khong phai loi: TMS that ~44% luot quet khong ghi ca -> da gan ca dau tien (core_20)
            log.warning("  fact_production_scan %d luot quet lay ca mac dinh", n_def)
    if "fact_production_scan" in have and "fact_production_scan" not in bad_type:
        # NaN/Infinity lam sum(qty) thanh NaN/Infinity -> loi. qty am co the la dieu chinh cua MES -> chi bao so.
        r = _psql("SELECT count(*) FILTER (WHERE qty = 'NaN' OR qty IN ('Infinity', '-Infinity')), "
                  "count(*) FILTER (WHERE qty < 0) FROM %s.fact_production_scan" % SCHEMA, db)[0].split("|")
        n_bad, n_neg = int(r[0]), int(r[1])
        if stats is not None:
            stats["scan_qty_negative"] = n_neg
        if n_bad:
            errs.append("fact_production_scan.qty NaN/Infinity %d dong" % n_bad)
        if n_neg:
            log.warning("  fact_production_scan %d luot quet qty am", n_neg)
    if DEFECT_TABLE in have:
        errs.extend(_check_defect(db, bad_type, stats))
    if {"fact_production_scan", "fact_production_order"} <= have and not bad_type:
        # sum(qty) scan theo PO so voi actual_qty cua PO da hoan thanh, trong nam cua ngay scan moi nhat
        # (PO TMS 2022-2023 khong co scan; plan_date rac nam sau khong duoc keo moc di).
        # Chi ghi log: lech nho la chuyen cua MES, khong phai cua kho.
        r = _psql("WITH y AS (SELECT date_trunc('year', max(date))::date AS y0 FROM {s}.fact_production_scan), "
                  "po AS (SELECT o.po_id, o.actual_qty FROM {s}.fact_production_order o CROSS JOIN y "
                  "WHERE o.status = {st} AND o.plan_date >= y.y0 AND o.plan_date < y.y0 + interval '1 year'), "
                  "sc AS (SELECT po_id, sum(qty) AS q FROM {s}.fact_production_scan GROUP BY po_id) "
                  "SELECT count(*), count(*) FILTER (WHERE abs(coalesce(sc.q, 0) - coalesce(po.actual_qty, 0)) < 0.5) "
                  "FROM po LEFT JOIN sc ON sc.po_id = po.po_id"
                  .format(s=SCHEMA, st=lr._lit(PO_DONE_STATUS)), db)[0].split("|")
        total, match = int(r[0]), int(r[1])
        if stats is not None:
            stats["po_match"] = (match, total)
        pct = 100.0 * match / total if total else 100.0
        log.log(logging.INFO if pct >= 99 else logging.WARNING,
                "  PO %s nam moi nhat: sum(qty) scan khop actual_qty %d/%d (%.1f%%)", PO_DONE_STATUS, match, total, pct)
    return errs


def _check_po_link(db: str, table: str, key: str, stats) -> list:
    """Dong co po_id nhung khong noi duoc fact_production_order: PO bi DELETED (khong con vao kho) hoac
    khoa tro sang nha may khac. Dong do van la su kien that -> giu lai, chi dem; nhung neu KHONG dong
    nao noi duoc thi phep noi da gay han, do la loi."""
    errs = []
    r = _psql("SELECT count(*) FILTER (WHERE po_id IS NOT NULL), "
              "count(*) FILTER (WHERE po_id IS NOT NULL AND po_no IS NULL), "
              "count(*) FILTER (WHERE po_no IS NOT NULL AND model_code IS NULL) "
              "FROM %s.%s" % (SCHEMA, lr._q(table)), db)[0].split("|")
    n_po, n_orphan, n_model = (int(x) for x in r)
    if stats is not None:
        stats[key] = n_orphan
    if n_po and n_orphan == n_po:
        errs.append("%s: %d dong co po_id ma KHONG dong nao noi duoc fact_production_order" % (table, n_po))
    elif n_orphan:
        pct = 100.0 * n_orphan / n_po
        log.warning("  %s %d/%d dong (%.2f%%) tro toi PO khong co trong kho (PO bi xoa?)%s",
                    table, n_orphan, n_po, pct, " — BAT THUONG" if pct >= PO_ORPHAN_WARN_PCT else "")
    if n_model:
        log.warning("  %s %d dong noi duoc PO nhung PO khong ra model_code", table, n_model)
    return errs


def _check_defect(db: str, bad_type: set, stats) -> list:
    """fact_defect gop hai bang raw: dem rieng tung source_table, khoa (source_table, src_id) duy nhat,
    level/register_mode chi nhan gia tri da chot. Thieu PO/line/shift chi ghi log (raw that co that)."""
    errs = []
    for src, level in DEFECT_SOURCE.items():
        n_fact, n_wrong = (int(x) for x in _psql(
            "SELECT count(*), count(*) FILTER (WHERE level IS DISTINCT FROM %s) FROM %s.%s WHERE source_table = %s"
            % (lr._lit(level), SCHEMA, DEFECT_TABLE, lr._lit(src)), db)[0].split("|"))
        n_raw = int(_psql("SELECT count(*) FROM public.%s d WHERE %s" % (lr._q(src), DEFECT_FILTER), db)[0])
        log.info("  %s.%s %d dong tu public.%s (raw %d dong, loc: %s)",
                 SCHEMA, DEFECT_TABLE, n_fact, src, n_raw, DEFECT_FILTER)
        if n_fact != n_raw:
            errs.append("%s %d dong tu %s != %d dong raw theo dieu kien loc" % (DEFECT_TABLE, n_fact, src, n_raw))
        if n_wrong:
            errs.append("%s tu %s co %d dong level khac %s" % (DEFECT_TABLE, src, n_wrong, level))
    # Khoa nguon: trung nghia la mot su kien loi bi dem hai lan (join nhan dong) du tong dong van khop
    r = _psql("SELECT count(*) - count(DISTINCT (source_table, src_id)), "
              "count(*) FILTER (WHERE level NOT IN (%s)), count(*) FILTER (WHERE register_mode NOT IN (%s)) "
              "FROM %s.%s" % (", ".join(lr._lit(x) for x in sorted(DEFECT_LEVELS)),
                              ", ".join(lr._lit(x) for x in sorted(DEFECT_MODES)), SCHEMA, DEFECT_TABLE),
              db)[0].split("|")
    if int(r[0]):
        errs.append("%s trung (source_table, src_id): %s dong thua" % (DEFECT_TABLE, r[0]))
    if int(r[1]):
        errs.append("%s co %s dong level la" % (DEFECT_TABLE, r[1]))
    if int(r[2]):
        errs.append("%s co %s dong register_mode la" % (DEFECT_TABLE, r[2]))
    if DEFECT_TABLE not in bad_type:
        # qty product = 1, qty part la so luong vat tu (phan so) -> KHONG cong chung, in theo level
        rows = _psql("SELECT level || '|' || count(*) || '|' || coalesce(sum(qty)::text, '<NULL>') || '|' "
                     "|| count(*) FILTER (WHERE qty = 'NaN' OR qty IN ('Infinity', '-Infinity')) || '|' "
                     "|| count(*) FILTER (WHERE qty <= 0) || '|' || count(*) FILTER (WHERE po_no IS NULL) || '|' "
                     "|| count(*) FILTER (WHERE model_code IS NULL) || '|' || count(*) FILTER (WHERE line_code IS NULL) "
                     "|| '|' || count(*) FILTER (WHERE shift IS NULL) || '|' || count(*) FILTER (WHERE date IS NULL) "
                     "FROM %s.%s GROUP BY level ORDER BY level" % (SCHEMA, DEFECT_TABLE), db)
        by_level = {}
        n_np_all = 0
        for row in rows:
            lv, n, s, n_bad, n_np, n_po, n_mo, n_li, n_sh, n_dt = row.split("|")
            by_level[lv] = (int(n), s)
            n_np_all += int(n_np)
            log.info("  %s level=%s: %s dong, sum(qty)=%s, thieu PO %s, model %s, line %s, ca %s, ngay %s",
                     DEFECT_TABLE, lv, n, s, n_po, n_mo, n_li, n_sh, n_dt)
            if int(n_bad):
                errs.append("%s level=%s qty NaN/Infinity %s dong" % (DEFECT_TABLE, lv, n_bad))
            if int(n_np):
                # qty <= 0: MES van ghi nhan mot su kien loi nhung so luong bang 0 hoac am -> khong
                # phai loi cua kho, nhung cau hoi "hong bao nhieu" se ra so nho hon so lan hong
                log.warning("  %s level=%s %s dong qty <= 0", DEFECT_TABLE, lv, n_np)
        if stats is not None:
            stats["defect_by_level"] = by_level
            stats["defect_qty_nonpositive"] = n_np_all
        # Theo cach dang ky: 'none' la loi cong doan khong tim thay dong con nao -> qty dem 1, neu
        # so nay lon len nghia la bang con chua duoc nap du hoac MES doi cach ghi
        by_mode = {}
        for row in _psql("SELECT register_mode || '|' || count(*) || '|' || coalesce(sum(qty)::text, '<NULL>') "
                         "FROM %s.%s GROUP BY register_mode ORDER BY register_mode" % (SCHEMA, DEFECT_TABLE), db):
            mode, n, s = row.split("|")
            by_mode[mode] = (int(n), s)
            log.info("  %s register_mode=%s: %s dong, sum(qty)=%s", DEFECT_TABLE, mode, n, s)
        if stats is not None:
            stats["defect_by_mode"] = by_mode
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
        m = stats.get("po_match")
        lv = stats.get("defect_by_level") or {}
        log.info("%s: %s.%s %s, process mo coi bi loai: %s, PO khop scan: %s, scan qty am: %s, "
                 "scan lay ca mac dinh: %s, PO thieu line/model: %s/%s, loi theo level: %s", src, db, SCHEMA,
                 "DAT" if not errs else "SAI (%d loi)" % len(errs), stats.get("orphan_process", "?"),
                 "%d/%d" % m if m else "?", stats.get("scan_qty_negative", "?"),
                 stats.get("scan_shift_defaulted", "?"), stats.get("po_line_null", "?"),
                 stats.get("po_model_null", "?"),
                 ", ".join("%s %s dong sum(qty)=%s" % (k, v[0], v[1]) for k, v in sorted(lv.items())) or "?")
        md = stats.get("defect_by_mode") or {}
        log.info("%s: %s.%s loi theo cach dang ky: %s, loi qty <= 0: %s, tro toi PO khong co trong kho: "
                 "scan %s / loi %s", src, db, SCHEMA,
                 ", ".join("%s %s dong sum(qty)=%s" % (k, v[0], v[1]) for k, v in sorted(md.items())) or "?",
                 stats.get("defect_qty_nonpositive", "?"), stats.get("scan_po_orphan", "?"),
                 stats.get("defect_po_orphan", "?"))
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
