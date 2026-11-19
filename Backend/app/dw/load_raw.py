# -*- coding: utf-8 -*-
"""G9.2 — Nap backup MES (pg_dump custom) vao container sun_dw thanh DB `raw_<nguon>_<yyyymmdd>`.

  python -m app.dw.load_raw                    # nap moi nguon complete trong drive_manifest.json
  python -m app.dw.load_raw --source TMS       # chi mot nguon
  python -m app.dw.load_raw --check            # kiem DB moi nhat moi nguon (du bang, 0 dong nha may la)
  python -m app.dw.load_raw --force            # nap lai ca khi DB da nap tu dung file va dung danh sach bang

Manifest nap ghi `tables_sig` (chu ky danh sach bang da nap): doi CORE_TABLES thi lan chay sau tu
nap lai, khong can --force. NAP LAI (--force hoac chu ky lech) thay ca DB raw -> MAT schema
`mes_core` nam trong DB do: phai chay `python -m app.dw.build_core` ngay sau.

Chi nap bang loi (CORE_TABLES, muc 2 docs/kho-du-lieu-MES.md), chi giu dong cua nha may song
(TMS -> FAC01, DJVN -> DJVN1), giu DW_KEEP ban moi nhat moi nguon (default 1, owner 19/11 GS E641: the older copy is dropped only after the new one loaded OK).
Truoc moi pg_restore kiem cho trong (DW_DISK_PATH, mac dinh "/"): can file x DW_FREE_HE_SO (2.5) + DW_FREE_DU_GB (5)
GB; thieu -> nguon `loi` "thieu cho trong: con X GB, can Y GB", khong nap, khong xoa gi.

pg_restore/psql chay BEN TRONG sun_dw qua `docker exec -i` (DW_PG_EXEC): image backend chi co
pg_restore 15, khong doc duoc dump cua pg_dump 16. Vi vay job chay noi co Docker CLI.

Nap vao `<ten>_loading` roi moi RENAME: DB `<ten>` luon la ban da loc xong, cau hoi chay giua
chung khong bao gio thay du lieu nha may khac. Chi DROP/RENAME DB qua parse_raw — kho co the
nam chung may voi tms_review, djvn_review, sun_mes. ANALYZE `<ten>_loading` sau khi loc, truoc khi
doi ten: build_core chay ngay sau nap can thong ke dung (khong cho autoanalyze). Khoa `load_raw.lock` chan hai lan nap chong nhau.

Manifest tro file cu hon DW_KEEP ban dang giu -> nguon `cu_bo_qua` (khong nap, khong tinh loi): nap roi xoay vong
DROP ngay chi ton ca gio pg_restore (B05). Manifest nap ghi `last_run` (nguon, reloaded, dropped) cho job dem doc.
File backup khong con tren dia (don_dep xoa khi da co ban MOI HON nap OK — luat 27/09; hoac xoa tay): DB da nap
dung file + id + danh sach bang -> `da_co`, khong can file;
phai nap lai (--force / chu ky lech) ma file khong con -> `loi` kem cach tai lai (drive_fetch --tai-lai).

Luu y cho B03: `pg_restore -t` chi nap bang + du lieu, KHONG nap index/khoa/default.

Doc lap voi app.settings (giong drive_fetch).
"""
import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time

from app.dw import drive_fetch
from app.planner.factory_registry import LIVE_MAP as LIVE  # MUSE-BAI57: alias nguon duy nhat, khong khai lai

log = logging.getLogger("load_raw")

LOAD_MANIFEST_NAME = "load_manifest.json"

# Nha may song cua tung ban backup: moi ban chua ca ban chep cu cua nha may khac (xem muc 1 tai lieu).
# LIVE la chinh LIVE_MAP cua factory_registry (cung object): them nha may o do thi load_raw thay ngay.
FACTORY_COL = "i_factory_code"
# Bang giu nguyen, khong loc nha may. t_user_action_log la nhat ky cua chinh he thong MES trong
# ban backup (ai mo trang nao), khong co cot i_factory_code o ca TMS lan DJVN (nap that 19/09).
# Chi them ten vao day khi da xac nhan tren dump that; bang khac thieu cot van lam hong ca nguon.
# t_common_code (B03t): bang ma dung chung cua ca he thong, DDL ca hai dump khong co i_factory_code.
NO_FACTORY_FILTER = frozenset({"t_user_action_log", "t_common_code"})

# Muc 2 docs/kho-du-lieu-MES.md. Tai lieu ghi "34 bang" nhung liet ke tach cac cap "+" thanh
# 55 ten, +1 (B03c), +16 (duyet 21/09), +1 t_md_uom (B03y), +2 bang nhan (B03e3c), +14 (B27a)
# = 89 ten, +1 t_stock_movement_adjustment_history (B04k) = 90, +2 bang ky dong so (B09a) = 92, +2 bang xac nhan
# lap rap theo nhan (B10b-0c) = 94; bang khong co trong dump thi ghi `missing`.
# +1 (B03c): t_model_process_defect — tai lieu bo sot. Loi cong doan co hai bang con: serial (moi
# dong mot san pham) va model (giu SO LUONG hong); thieu bang model thi so luong loi dang ky theo
# model bi coi la 1. Co i_factory_code nen loc nha may nhu moi bang khac (DDL doc tu djvn_review).
CORE_TABLES = (
    # danh muc
    "t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line",
    "t_md_process", "t_md_work_station", "t_md_equipment_group", "t_md_equipment_code",
    "t_md_equipment_id", "t_md_material_group", "t_md_material_master", "t_md_bom",
    "t_md_flatting_bom", "t_partner_code", "t_md_supplier", "t_md_shift_info", "t_md_tact_time",
    "t_md_defect_symptom_detail", "t_md_defect_cause_detail", "t_md_loss_master", "t_loss_cause",
    # B03y (duyet 21/09): bang TEN don vi — master.i_main_unit tro vao i_uom_id, dung de suy don vi
    # ton line rong. Khong phai t_md_unit_id (bang ID, master.i_unit_id_id). Co i_factory_code o ca
    # hai dump nen loc nha may nhu bang thuong.
    "t_md_uom",
    # su kien
    "t_md_production_order", "t_production_order_detail",
    "t_production_scan",
    "t_production_report_closing",
    "t_process_defect", "t_serial_process_defect", "t_model_process_defect",
    "t_part_defect", "t_part_defect_by_bom",
    "t_loss_time", "t_machine_loss", "t_production_loss",
    "t_machine_operation_status", "t_machine_transaction",
    "t_good_receipt_result", "t_good_issue_result", "t_stock_movement",
    "t_stock_closing_report", "t_line_stock_report", "t_material_balance_stock",
    "t_inbound_delivery", "t_md_purchase_order", "t_md_purchase_order_detail",
    "t_inspection_gr_result", "t_iqc_defect_report", "t_pqc_defect", "t_market_defect",
    "t_pm_schedule", "t_pm_result", "t_md_maintenance_request",
    "t_md_work_calendar", "t_md_work_calendar_summary",
    "t_user_action_log",
    # duyet 21/09 (chu san pham) — nap lai bang load_raw --force (B03t)
    # B03e1: ton cuoi ky (bang con cua cac bao cao ton da co o tren)
    "t_stock_closing_report_closing_qty", "t_line_stock_report_closing",
    "t_supplier_stock_report_closing", "t_maintenance_stock_closing_report_closing_qty",
    # B03e2: ke hoach nhap/xuat + vi tri kho
    "t_md_good_receipt_plan", "t_md_good_issue_plan", "t_md_purchase_gr_plan",
    "t_md_production_gr_plan", "t_md_production_gi_plan", "t_md_shipping_gi_plan", "t_md_bin",
    # B03n: thiet bi bao tri + kiem nhap theo ke hoach/nhan
    "t_maintenance_equipment", "t_inspection_gr_plan_result", "t_inspection_gr_label_result",
    "t_md_gr_planning",
    # B03h: bang ma dung chung (khong loc nha may, xem NO_FACTORY_FILTER)
    "t_common_code",
    # B03e3c (chu san pham duyet 23/09): vat tu cua nhan lay THEO NHAN, khong theo ke hoach — SPLIT,
    # GR/GI w/t PO, STOCK MOVE, ADJUST, ton dau ky khong co ke hoach. label_id -> t_label.label_detail_id
    # -> t_label_detail.i_material_id. KHONG nap *_history.
    # Ca hai co i_factory_code o hai dump -> loc nha may nhu bang thuong.
    "t_label", "t_label_detail",
    # B27a (chu san pham duyet 23/09, dot 1 — nhan + con nguoi + sua chua): chi vao RAW, chua bang
    # core nao doc. Du lieu ca nhan HR (ten, gioi tinh, ngay vao lam, ma the) chi o raw, KHONG len
    # mes_core. Chi dung 14 bang nay: van khong nap *_history, t_hr_overtime, luong, gia.
    # t_serial_label_construction la con cua t_serial_label_verification (B10b-0c: da nap, het mo coi).
    # DDL hai dump giong het, ca 14 co i_factory_code (pg_restore -s 23/09) -> loc nha may nhu bang thuong.
    "t_serial_label", "t_serial_label_detail", "t_serial_label_construction",
    "t_box_label", "t_box_label_detail", "t_box_label_detail_package", "t_box_label_production_detail",
    "t_intertrade_label", "t_intertrade_label_detail",
    "t_hr_employee", "t_hr_department", "t_md_employee_info", "t_md_daily_workforce_info",
    "t_process_defect_repair",
    # B04k: ngoai le duy nhat cua *_history, chu SP duyet 29/09 (B04k). Nhap kho SX RETURN (gr_type D020004)
    # KHONG ghi dong nao vao t_good_receipt_result — so nhap that chi nam o day (operation_type D026012 RETURN /
    # D026013 CANCEL RETURN). Co i_factory_code -> loc nha may nhu bang thuong. Cac *_history khac van cam.
    "t_stock_movement_adjustment_history",
    # B09a, chu SP duyet 30/09: ky dong so (dim_period). Bang su kien dong ky + danh muc loai ky (INVENTORY,
    # PRODUCTION...). Ca hai co i_factory_code o hai dump -> loc nha may nhu bang thuong. KHONG nap *_history.
    "t_period_closing", "t_md_period_closing",
    # B10b-0c, chu SP H17=a 08/10 (luat H16): lan xac nhan lap rap theo nhan serial — biet chinh xac con nao lap vao
    # (khong phai vat tu nao cung scan; chi TMS co dong). _scan la bang con 1-0..1 (cung khoa id + nha may).
    # t_serial_label_construction (B27a) het mo coi. DDL hai dump co i_factory_code (pg_restore -s 07/10) -> loc nha
    # may nhu bang thuong; dump thieu bang thi ghi `missing` va build_core hong on ao nhu moi bang loi khac.
    "t_serial_label_verification", "t_serial_label_verification_scan",
    # MHM, chu SP duyet 22/10 (mo hinh mien, docs/mo-hinh-mien-20261022.md muc 3): nut con thieu cua cay Ca
    # (work_form -> shift_info) va cay Kho (stock -> zone -> bin) de KG dung du cay; t_md_detail_time van nap (gio nghi
    # = thuoc tinh cua ca, chu SP chot Q3=b 24/10: KHONG la nut KG, de danh tinh gio ca P2b2). DDL hai dump
    # co i_factory_code (pg_restore -s 22/10) -> loc nha may nhu bang thuong. KHONG nap *_history.
    "t_md_work_form", "t_md_detail_time", "t_md_stock", "t_md_zone",
)

# Moi regex ten deu dung fullmatch: `$` cua re khop ca truoc `\n` cuoi, "raw_tms_20260918\n" se lot.
# Hau to: "" = ban chinh, _loading = dang nap, _old = ban cu giu tam trong luc doi ten.
# [0-9] chu khong \d: \d cua re khop ca chu so Unicode ("raw_tms_2026091８" se lot va thanh "moi nhat").
RAW_NAME_RX = re.compile(r"raw_(tms|djvn)_([0-9]{8})(_loading|_old)?")
# Ten file do drive_fetch dat: <NGUON>_backup_<yyyy-mm-dd>_<hhmm>.sql
SAFE_NAME_RX = re.compile(r"[A-Za-z0-9_.-]+")
TOC_TABLE_RX = re.compile(r"^[0-9]+;\s*[0-9]+\s+[0-9]+\s+TABLE\s+(\S+)\s+(\S+)\s", re.ASCII)
IDENT_RX = re.compile(r"[a-z_][a-z0-9_]*")

STDERR_KEEP = 4000
LOCK_NAME = "load_raw.lock"
# Nap TMS that mat ~1 gio; khoa gia hon 6 gio chac chan do tien trinh da chet de lai
LOCK_STALE_SECS = 6 * 3600
# Raw copies kept per source. Owner 19/11 (GS E641): 1. rotate() runs after the loads, so a source whose new
# copy failed to load still has its previous copy (pick_drop only drops a copy older than a loaded one).
DEFAULT_KEEP = 1
# Kiem cho trong truoc pg_restore (chu SP 16/10): pg_restore + loc + ANALYZE tren DB `_loading` trong khi DB cu van con
# -> can xap xi HE_SO lan file backup, cong DU GB de / khong day han (container khac tren 113 dung chung o)
FREE_HE_SO = 2.5
FREE_DU_GB = 5.0


class LoadError(Exception):
    """Loi nap mot nguon — run() bat, ghi manifest, sang nguon khac."""


# ----------------------------------------------------------------------------- phan thuan
def env_int(name: str, default: int) -> int:
    try:
        v = int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default
    return v if v > 0 else default


def env_float(name: str, default: float) -> float:
    """Nhu env_int: gia tri hong / am -> mac dinh (0 duoc: DW_FREE_DU_GB=0 la khong chua du)."""
    try:
        v = float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default
    return v if v >= 0 and v == v and v != float("inf") else default


def need_free_gb(file_bytes: int, he_so: float, du_gb: float) -> float:
    return file_bytes * he_so / 1e9 + du_gb


def check_free(dest: str, name: str) -> None:
    """LoadError neu o chua kho (DW_DISK_PATH, mac dinh "/") khong du cho cho ban nap file `name`.

    Kiem TRUOC pg_restore: day o giua chung lam hong ca kho lan container khac tren 113. Khong xoa gi de lay cho.
    File khong con tren dia -> bo qua kiem: pg_restore se bao loi file thieu kem cach tai lai (luong co san).
    disk_usage loi -> coi nhu thieu (khong biet con bao nhieu thi khong dam nap)."""
    try:
        size = os.path.getsize(os.path.join(dest, name))
    except OSError:
        return
    need = need_free_gb(size, env_float("DW_FREE_HE_SO", FREE_HE_SO), env_float("DW_FREE_DU_GB", FREE_DU_GB))
    disk = os.getenv("DW_DISK_PATH", "").strip() or "/"
    try:
        free = shutil.disk_usage(disk).free / 1e9
    except OSError as e:
        log.warning("khong doc duoc cho trong cua %s: %s — coi nhu thieu", disk, e)
        raise LoadError("thieu cho trong: khong doc duoc cho trong cua %s (%s), can %.1f GB" % (disk, e, need))
    if free < need:
        raise LoadError("thieu cho trong: con %.1f GB, can %.1f GB (%s; file %s %.1f GB) — khong nap"
                        % (free, need, disk, name, size / 1e9))


def db_name(source: str, file_name: str):
    """`raw_tms_20260918` tu ten file backup; None neu ten khong phai file backup hop le."""
    if source not in LIVE:
        return None
    k = drive_fetch.backup_key(file_name or "")
    if not k:
        return None
    return "raw_%s_%s" % (source.lower(), k[0].replace("-", ""))


def parse_raw(name):
    """(nguon, yyyymmdd, hau_to) neu `name` la DB cua kho raw, nguoc lai None.

    Ngay phai co that: `raw_tms_20261399` / `raw_djvn_00000000` ma lot se thanh "moi nhat"
    va day ban that ra khi xoay vong.
    """
    if not isinstance(name, str):
        return None
    m = RAW_NAME_RX.fullmatch(name)
    if not m:
        return None
    try:
        dt.datetime.strptime(m.group(2), "%Y%m%d")
    except ValueError:
        return None
    return m.group(1), m.group(2), m.group(3) or ""


def pick_drop(names, keep: int) -> list:
    """DB can DROP: moi `_loading` sot lai, `_old` da co ban chinh, ban raw cu hon `keep` ban.

    Chi ten qua parse_raw moi duoc chon; moi ten khac (tms_review, sun_mes, raw_tms_20260918_x,
    ngay khong co that ...) khong bao gio bi dong toi. `_old` KHONG co ban chinh la ban duy nhat
    con lai sau lan doi ten bi chet giua chung -> de restore_orphans() tra ve, khong DROP.
    """
    keep = max(1, int(keep))
    names = list(names)
    drop, by_src = [], {}
    for n in names:
        p = parse_raw(n)
        if not p:
            continue
        src, day, suffix = p
        if suffix == "_loading":
            drop.append(n)
        elif suffix == "_old":
            if n[:-4] in names:
                drop.append(n)
        else:
            by_src.setdefault(src, []).append((day, n))
    for src in sorted(by_src):
        items = sorted(by_src[src], reverse=True)
        drop.extend(n for _, n in items[keep:])
    return drop


def pick_restore(names) -> list:
    """`_old` ma ban chinh khong con: chet giua 2 lan RENAME -> can doi ten tra lai."""
    names = list(names)
    return [n for n in names if (parse_raw(n) or ("", "", ""))[2] == "_old" and n[:-4] not in names]


def newest_db(names, source: str):
    best = None
    for n in names:
        p = parse_raw(n)
        if p and not p[2] and p[0] == source.lower() and (best is None or p[1] > best[0]):
            best = (p[1], n)
    return best[1] if best else None


def source_entry(manifest: dict, source: str):
    """Muc hop le cua nguon trong drive_manifest, hoac (None, ly do) de bo qua nguon."""
    files = manifest.get("files") if isinstance(manifest, dict) else None
    entry = files.get(source) if isinstance(files, dict) else None
    if not isinstance(entry, dict):
        return None, "khong co trong drive_manifest"
    if entry.get("complete") is not True:
        return None, "file chua tai du (complete != true)"
    name = entry.get("name")
    if not isinstance(name, str) or not SAFE_NAME_RX.fullmatch(name):
        return None, "ten file la: %r" % (name,)
    # Manifest sua tay tro nham file nguon kia -> DB raw_tms_* se chua du lieu DJVN
    if not name.startswith(source + "_"):
        return None, "muc %s tro file cua nguon khac: %s" % (source, name)
    if not db_name(source, name):
        return None, "ten file khong co ngay backup: %s" % name
    fid = entry.get("id")
    if not isinstance(fid, str) or not fid:
        return None, "thieu id file"
    return entry, None


def tables_sig(tables) -> str:
    """Chu ky danh sach bang: khong phu thuoc thu tu/trung lap/kieu tap hop, doi khi them/bot bang."""
    body = "\n".join(sorted(set(tables)))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def parse_toc(text: str) -> set:
    """Ten bang schema public trong ket qua `pg_restore -l` (chi muc TABLE, khong TABLE DATA)."""
    out = set()
    for line in (text or "").splitlines():
        m = TOC_TABLE_RX.match(line.strip())
        if m and m.group(1) == "public":
            out.add(m.group(2))
    return out


def _q(ident: str) -> str:
    # Ten bang/DB deu la hang so hoac da qua regex, van kiem lan nua vi day la cho ghep vao SQL
    if not isinstance(ident, str) or not IDENT_RX.fullmatch(ident):
        raise LoadError("ten dinh danh khong hop le: %r" % ident)
    return '"%s"' % ident


def _lit(v: str) -> str:
    return "'%s'" % v.replace("'", "''")


# ----------------------------------------------------------------------------- goi Postgres
def _exec_prefix() -> list:
    raw = os.getenv("DW_PG_EXEC", "").strip() or "docker exec -i sun_dw"
    try:
        return shlex.split(raw)
    except ValueError as e:
        # vd thieu dau nhay dong: bao loi cau hinh ro rang thay vi traceback
        raise LoadError("DW_PG_EXEC hong (%s): %r" % (e, raw))


def _pg_user() -> str:
    return os.getenv("DW_PG_USER", "").strip() or "sun_dw"


def _run(args: list, check: bool = True, timeout=None):
    # stdin=DEVNULL: `docker exec -i` se doc stdin cua tien trinh cha (cron/terminal) neu de nguyen.
    # timeout (giay, B05s): mac dinh None = khong han — pg_restore/nap/dung chay hang gio, khong duoc cat.
    # Chi --check (CHECK_CLIENT_TIMEOUT) va kill_build (KILL_CLIENT_TIMEOUT, B05t) truyen han: ben kia treo (ong dut, container dung) thi job dem khong treo theo. Qua han:
    # subprocess.run giet tien trinh con (docker exec); cau tren may chu tu dung o statement_timeout.
    try:
        p = subprocess.run(_exec_prefix() + args, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise LoadError("%s khong tra loi sau %ss (han phia client) — da giet tien trinh" % (args[0], timeout))
    if check and p.returncode != 0:
        raise LoadError("%s thoat %d: %s" % (args[0], p.returncode, (p.stderr or "").strip()[-STDERR_KEEP:]))
    return p


def psql(sql: str, db: str = "postgres", timeout=None) -> list:
    """Chay SQL, tra danh sach dong (cot ngan boi |). ON_ERROR_STOP de loi khong bi nuot. timeout: xem _run."""
    p = _run(["psql", "-U", _pg_user(), "-d", db, "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", sql],
             timeout=timeout)
    return [ln for ln in (p.stdout or "").splitlines() if ln != ""]


def list_dbs() -> list:
    return psql("SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1")


def drop_db(name: str) -> None:
    # Hang rao cuoi: du ai goi sai cung khong DROP duoc DB ngoai kho raw
    if not parse_raw(name):
        raise LoadError("tu choi DROP %r: khong phai DB raw" % (name,))
    psql("DROP DATABASE IF EXISTS %s WITH (FORCE)" % _q(name))


def rename_db(old: str, new: str) -> None:
    # Cung hang rao voi drop_db: doi ten DB ngoai kho cung nguy hiem nhu xoa no
    if not (parse_raw(old) and parse_raw(new)):
        raise LoadError("tu choi RENAME %r -> %r: khong phai DB raw" % (old, new))
    psql("ALTER DATABASE %s RENAME TO %s" % (_q(old), _q(new)))


def cot_cua_bang(db: str, ten_cot=None) -> set:
    # MOT ham duy nhat cho ca hai cho dung information_schema, so ten cot o
    # MOT cho (duoi day). ten_cot=None: danh sach bang public BASE TABLE
    # (gi nguyen dinh nghia cu cua public_tables, ke ca bang khong cot nao).
    # ten_cot cho truoc: cac bang public co cot do. ten_cot khong noi vao
    # SQL nen '%' / "'" chi la ky tu thuong; so khop o Python bang
    # strip+lower o ca hai phia, nen cot hoa/lan/khoang trang hai dau deu
    # khop. Dong khong co '|' (chi ten bang) duoc coi la khop: do la dinh
    # dang tra ve cua truy van cot chi lay ten bang.
    if ten_cot is None:
        return set(psql("SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema='public' AND table_type='BASE TABLE'", db))
    want = ten_cot.strip().lower()
    out = set()
    for r in psql("SELECT table_name, column_name FROM information_schema.columns "
                  "WHERE table_schema='public'", db):
        if "|" not in r:
            out.add(r)
            continue
        t, c = r.split("|", 1)
        if c and c.strip().lower() == want:
            out.add(t)
    return out


def public_tables(db: str) -> set:
    return cot_cua_bang(db)


# ----------------------------------------------------------------------------- manifest nap
def read_load_manifest(dest: str) -> dict:
    path = os.path.join(dest, LOAD_MANIFEST_NAME)
    data = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            log.warning("load_manifest hong (%s) — coi nhu chua co", e)
    if not isinstance(data, dict):
        data = {}
    dbs = data.get("dbs")
    data["dbs"] = {k: v for k, v in dbs.items() if isinstance(v, dict)} if isinstance(dbs, dict) else {}
    return data


def write_load_manifest(dest: str, data: dict) -> None:
    data["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    path = os.path.join(dest, LOAD_MANIFEST_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    # Windows: antivirus/indexer doi khi khoa file tam -> thu lai (giong drive_fetch)
    for attempt in range(3):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 2:
                raise
            time.sleep(0.2)


# ----------------------------------------------------------------------------- nap mot nguon
def load_source(source: str, entry: dict, rec: dict, tables=CORE_TABLES) -> None:
    """Nap file cua `source` vao `<db>_loading`, loc nha may, doi ten thanh `<db>`.

    Ghi dan ket qua vao `rec` (de manifest co du thong tin ca khi hong giua chung).
    """
    name = entry["name"]
    db = db_name(source, name)
    if not db:
        raise LoadError("ten file khong co ngay backup: %s" % name)
    loading = db + "_loading"
    path = "%s/%s" % ((os.getenv("DW_BACKUP_DIR_IN_PG", "").strip() or "/backups").rstrip("/"), name)
    live = LIVE[source]

    toc = parse_toc(_run(["pg_restore", "-l", path]).stdout)
    present = [t for t in tables if t in toc]
    rec["missing"] = [t for t in tables if t not in toc]
    rec["toc_tables"] = present
    if not present:
        raise LoadError("dump khong co bang loi nao (%d bang public trong TOC)" % len(toc))
    log.info("%s: TOC %d bang public, %d/%d bang loi co, thieu: %s", source, len(toc), len(present),
             len(tables), ", ".join(rec["missing"]) or "-")

    if loading in list_dbs():
        drop_db(loading)
    psql("CREATE DATABASE %s" % _q(loading))

    jobs = env_int("DW_RESTORE_JOBS", 4)
    args = ["pg_restore", "-U", _pg_user(), "-d", loading, "-n", "public", "--no-owner",
            "--no-privileges", "-j", str(jobs)]
    for t in present:
        args += ["-t", t]
    args.append(path)
    touch_lock()  # pg_restore TMS that mat ca gio
    t0 = time.time()
    p = _run(args, check=False)
    rec["restore_rc"] = p.returncode
    rec["restore_stderr"] = (p.stderr or "").strip()[-STDERR_KEEP:]
    rec["restore_secs"] = round(time.time() - t0, 1)
    if p.returncode != 0:
        raise LoadError("pg_restore thoat %d: %s" % (p.returncode, rec["restore_stderr"][-500:]))

    have = public_tables(loading)
    lost = [t for t in present if t not in have]
    if lost:
        raise LoadError("co trong TOC nhung khong nap duoc: %s" % ", ".join(lost))

    # Khong doan cot nha may: bang nao thieu cot thi ca nguon hong, de nguoi xem lai tai lieu
    with_col = cot_cua_bang(loading, FACTORY_COL)
    no_col = [t for t in present if t not in with_col and t not in NO_FACTORY_FILTER]
    if no_col:
        raise LoadError("bang thieu cot %s: %s" % (FACTORY_COL, ", ".join(no_col)))

    stats = {}
    for t in present:
        if t in NO_FACTORY_FILTER:
            kept = psql("SELECT count(*) FROM public.%s" % _q(t), loading)
            stats[t] = {"filter": "khong_loc", "deleted": 0, "kept": int(kept[0])}
            continue
        deleted = psql("WITH d AS (DELETE FROM public.%s WHERE %s IS DISTINCT FROM %s RETURNING 1) "
                       "SELECT count(*) FROM d" % (_q(t), FACTORY_COL, _lit(live)), loading)
        kept = psql("SELECT count(*) FROM public.%s" % _q(t), loading)
        stats[t] = {"deleted": int(deleted[0]), "kept": int(kept[0])}
    rec["tables"] = stats
    log.info("%s: loc %s — xoa %d dong nha may khac, con %d dong", source, live,
             sum(s["deleted"] for s in stats.values()), sum(s["kept"] for s in stats.values()))

    # ANALYZE tay SAU loc, TRUOC doi ten: pg_restore khong nap thong ke, autoanalyze chay tre va
    # co khi chay truoc DELETE (thong ke con nha may khac) -> build_core ngay sau nap chon ke hoach
    # sai (TMS fact_production_scan treo > 11 phut ngay 21/09, co thong ke thi 26 s). Lam truoc
    # RENAME de DB `<db>` vua xuat hien da co thong ke dung.
    touch_lock()  # ANALYZE TMS that mat vai phut
    t0 = time.time()
    psql("ANALYZE", loading)
    rec["analyze_secs"] = round(time.time() - t0, 1)
    log.info("%s: ANALYZE %s xong trong %.1f s", source, loading, rec["analyze_secs"])

    # Doi ban: cu -> _old, _loading -> ban chinh, roi moi DROP _old. Chet o bat ky buoc nao
    # thi van con it nhat mot ban da loc; restore_orphans() o lan sau tra _old ve neu can.
    old = db + "_old"
    names = list_dbs()
    if old in names:
        drop_db(old)
    had = db in names
    if had:
        rename_db(db, old)
    rename_db(loading, db)
    if had:
        drop_db(old)


# ----------------------------------------------------------------------------- job
def rotate(keep: int) -> list:
    dropped = []
    for n in pick_drop(list_dbs(), keep):
        drop_db(n)
        dropped.append(n)
        log.info("xoay vong: DROP %s", n)
    return dropped


def keep_newest_only(dest: str) -> int:
    """Keep one raw copy per source (owner 17/11, GS E397): drop the older copies under the load lock.

    Loading still keeps DW_KEEP copies, so the previous night's copy survives until job_dem has seen
    the new copy pass every step; job_dem calls this only then. Same pick_drop rule as rotate():
    names that do not parse as raw copies are never touched."""
    os.makedirs(dest, exist_ok=True)
    token = acquire_lock(dest)
    if not token:
        log.error("KET QUA: CO LOI — another load holds the lock, nothing dropped")
        return 1
    _HELD.update(dest=dest, token=token)
    try:
        dropped = rotate(1)
    except LoadError as e:
        log.error("KET QUA: CO LOI — %s", e)
        return 1
    finally:
        _HELD.update(dest=None, token=None)
        release_lock(dest, token)
    log.info("KET QUA: DU, DROP %s", ", ".join(dropped) or "-")
    return 0


def restore_orphans() -> list:
    """Tra `<db>_old` ve `<db>` khi lan truoc chet giua 2 lan RENAME (ban chinh khong con)."""
    back = []
    for n in pick_restore(list_dbs()):
        rename_db(n, n[:-4])
        back.append(n[:-4])
        log.warning("khoi phuc %s tu %s (lan nap truoc dung giua chung)", n[:-4], n)
    return back


# Khoa dang giu trong tien trinh nay: touch_lock() lam moi mtime trong luc nap dai
_HELD = {"dest": None, "token": None}
# File gac khi chiem khoa mo coi: chi song vai ms, nen cu 10 phut chac chan la mo coi
GUARD_SUFFIX = ".takeover"
GUARD_STALE_SECS = 10 * 60


def _read_lock(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(300).strip()
    except OSError:
        return ""


def _create_lock(path: str):
    """O_EXCL: chi mot tien trinh tao duoc. Tra token hoac None neu file da co."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return None
    token = "%d-%s" % (os.getpid(), secrets.token_hex(8))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("token=%s pid=%d at=%s\n" % (token, os.getpid(), dt.datetime.now().isoformat(timespec="seconds")))
    return token


def _put_back(src: str, dst: str) -> None:
    """Tra file ve cho cu nhung KHONG de len file khac vua duoc tao o `dst`."""
    try:
        if os.name == "nt":
            os.rename(src, dst)  # Windows: rename khong ghi de
        else:
            os.link(src, dst)  # POSIX: link loi neu dst da co, rename thi ghi de
            os.remove(src)
    except OSError as e:
        log.error("khong tra lai duoc khoa %s (%s) — ben kia se thay khoa bi mat", dst, e)


def _take_guard(guard: str) -> bool:
    """Giu file gac chiem khoa mo coi (O_EXCL). Gac cu hon GUARD_STALE_SECS thi coi la mo coi.

    Gac chi ton tai vai ms trong luc chiem; gac cu tuc la tien trinh chet dung trong khe do. Xoa gac
    mo coi co mot khe dua nho (hai ben cung thay gac cu) — chap nhan: can dong thoi ca tien trinh chet
    giua chung lan hai ben chiem cung luc, va cung lam thi chi ton them mot lan nap bi tu choi.
    """
    for _ in range(2):
        try:
            os.close(os.open(guard, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return True
        except FileExistsError:
            pass
        except OSError as e:
            # Thu muc khoa khong ghi duoc (k1, B03sb): khong chiem duoc -> nhuong nhu co ben khac, khong nem
            log.error("khong tao duoc file gac %s: %s", guard, e)
            return False
        try:
            gage = time.time() - os.path.getmtime(guard)
        except OSError:
            continue  # gac vua duoc tra -> thu lai mot lan
        if gage < GUARD_STALE_SECS:
            return False
        log.warning("file gac %s cu %.0f phut — coi la mo coi, xoa", guard, gage / 60)
        try:
            os.remove(guard)
        except OSError:
            pass
    return False


def acquire_lock(dest: str):
    """Tao khoa `load_raw.lock`. Tra token (chuoi) khi giu khoa, None khi da co lan nap khac.

    Hai lan nap chong nhau (cron + chay tay) se DROP/RENAME DB cua nhau. Khoa cu hon
    LOCK_STALE_SECS la mo coi. Chiem khoa mo coi PHAI giu file gac `load_raw.lock.takeover` (O_EXCL):
    khong co gac thi mtime doc truoc khi rename co the la cua khoa cu trong khi ben khac vua chiem
    xong va tao khoa moi -> rename lay mat khoa moi, va neu ben thu ba tao khoa trong khe do thi tra
    lai that bai, hai ben cung nap (do tren 113, B03sb). Giu gac roi moi doc lai mtime, rename, xoa,
    tao. Khong giu duoc gac -> co ben khac dang chiem -> nhuong (tra None). Gac mo coi (tien trinh
    chet trong khe vai ms) cu hon GUARD_STALE_SECS thi xoa, ghi log.
    """
    path = os.path.join(dest, LOCK_NAME)
    token = _create_lock(path)
    if token:
        return token
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        age = None  # khoa vua bi go giua chung
    if age is not None and age < LOCK_STALE_SECS:
        log.error("dang co lan nap khac chay (khoa %s, %.0f phut, %s) — thoat", path, age / 60, _read_lock(path))
        return None
    if age is None:
        token = _create_lock(path)
        if not token:
            log.error("khoa %s vua duoc ben khac tao — thoat", path)
        return token
    guard = path + GUARD_SUFFIX
    if not _take_guard(guard):
        log.error("ben khac dang chiem khoa mo coi %s — nhuong", path)
        return None
    try:
        return _takeover_locked(path)
    finally:
        try:
            os.remove(guard)
        except OSError:
            pass


def _takeover_locked(path: str):
    """Chiem khoa mo coi khi DA giu file gac: doc lai mtime (co the ben khac vua chiem truoc)."""
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        age = None  # khoa vua bi go -> tao thang
    if age is not None and age < LOCK_STALE_SECS:
        log.error("khoa %s vua duoc ben khac chiem (%s) — nhuong", path, _read_lock(path))
        return None
    if age is not None:
        mine = "%s.stale.%d.%s" % (path, os.getpid(), secrets.token_hex(4))
        try:
            os.rename(path, mine)
        except FileNotFoundError:
            mine = None  # ben khac vua chiem truoc
        except OSError as e:
            log.error("khong chiem duoc khoa mo coi %s: %s", path, e)
            return None
        if mine:
            try:
                fresh = time.time() - os.path.getmtime(mine) < LOCK_STALE_SECS
            except OSError:
                fresh = True
            if fresh:
                log.error("khoa %s vua duoc ben khac chiem (%s) — nhuong", path, _read_lock(mine))
                _put_back(mine, path)
                return None
            log.warning("khoa %s cu %.1f gio (%s) — coi la mo coi, chiem lai", path, age / 3600, _read_lock(mine))
            try:
                os.remove(mine)
            except OSError:
                pass
    token = _create_lock(path)
    if not token:
        log.error("khoa %s vua duoc ben khac tao — thoat", path)
    return token


def lock_is_mine(dest: str, token) -> bool:
    return bool(token) and ("token=%s " % token) in (_read_lock(os.path.join(dest, LOCK_NAME)) + " ")


def release_lock(dest: str, token) -> None:
    """Chi go khoa neu dung token cua minh: khoa co the da bi xoa va ben khac dang giu khoa moi."""
    if not lock_is_mine(dest, token):
        log.warning("khoa %s khong con la cua lan nap nay — khong go", os.path.join(dest, LOCK_NAME))
        return
    try:
        os.remove(os.path.join(dest, LOCK_NAME))
    except FileNotFoundError:
        pass


def touch_lock() -> None:
    """Lam moi mtime khoa dang giu: lan nap > LOCK_STALE_SECS khong bi coi la mo coi."""
    dest, token = _HELD["dest"], _HELD["token"]
    if not dest:
        return
    if not lock_is_mine(dest, token):
        log.warning("khoa %s da mat (bi xoa/chiem) — van chay tiep lan nap nay", os.path.join(dest, LOCK_NAME))
        return
    try:
        os.utime(os.path.join(dest, LOCK_NAME))
    except OSError as e:
        log.warning("khong lam moi duoc khoa: %s", e)


def run(dest: str, sources=tuple(LIVE), tables=CORE_TABLES, keep=None, force=False) -> dict:
    """Nap moi nguon. Tra {"ok": bool, "sources": {nguon: trang_thai}, "dropped": [...]}.

    trang_thai: `nap_xong`, `da_co` (DB da nap tu dung file nay VA dung danh sach bang `tables`),
    `bo_qua` (manifest khong dung duoc), `cu_bo_qua` (file cu hon `keep` ban dang giu — van ok), `loi`.
    `bo_qua` cung tinh la khong ok: cron phai thay
    nguon bi thieu. `force` nap lai ca khi da khop (van qua khoa, restore_orphans, xoay vong).
    Da co lan nap khac giu khoa -> {"ok": False, "locked": True, ...}, khong dung toi kho.
    """
    os.makedirs(dest, exist_ok=True)
    token = acquire_lock(dest)
    if not token:
        return {"ok": False, "locked": True, "sources": {}, "dropped": []}
    _HELD.update(dest=dest, token=token)
    try:
        return _run_locked(dest, sources, tables, keep, force)
    finally:
        _HELD.update(dest=None, token=None)
        release_lock(dest, token)


def _run_locked(dest: str, sources, tables, keep, force=False) -> dict:
    keep = keep or env_int("DW_KEEP", DEFAULT_KEEP)
    drive = drive_fetch.read_manifest(dest)
    lm = read_load_manifest(dest)
    sig = tables_sig(tables)
    result = {"ok": True, "sources": {}, "dropped": [], "restored": [], "reloaded": [], "errors": {}}
    try:
        result["restored"] = restore_orphans()
    except (LoadError, OSError) as e:
        log.error("khong kiem/khoi phuc duoc DB _old: %s", e)
        result["ok"] = False
        return result
    for src in sources:
        entry, why = source_entry(drive, src)
        if not entry:
            log.warning("%s: BO QUA — %s", src, why)
            result["sources"][src] = "bo_qua"
            result["ok"] = False
            continue
        db = db_name(src, entry["name"])
        old = lm["dbs"].get(db) or {}
        try:
            existing = list_dbs()
        except (LoadError, OSError) as e:
            log.error("khong liet ke duoc DB trong kho: %s", e)
            result["ok"] = False
            return result
        if db not in existing and db in pick_drop(list(existing) + [db], keep):
            # Manifest tro file cu hon DW_KEEP ban dang giu (sua tay / Drive tra ban cu): nap xong xoay vong DROP
            # ngay -> ton ca gio pg_restore ma khong de lai gi. Khong tinh la loi: cac ban moi hon van con.
            held = sorted(n for n in existing if (parse_raw(n) or ("", "", "x"))[::2] == (src.lower(), ""))
            log.warning("%s: BO QUA %s — cu hon %d ban dang giu (%s), nap xong se bi xoay vong DROP ngay",
                        src, entry["name"], keep, ", ".join(held))
            result["sources"][src] = "cu_bo_qua"
            continue
        same_file = db in existing and old.get("status") == "ok" and old.get("id") == entry["id"]
        if same_file and not force and old.get("tables_sig") == sig:
            log.info("%s: %s da nap tu %s, bo qua", src, db, entry["name"])
            result["sources"][src] = "da_co"
            continue
        reload_why = None
        if same_file:
            # Cung file nhung nap lai: DB raw bi thay ca -> mes_core ben trong mat theo
            if force:
                reload_why = "--force"
            elif not old.get("tables_sig"):
                reload_why = "manifest chua co chu ky danh sach bang"
            else:
                reload_why = "chu ky danh sach bang lech (%s -> %s)" % (old.get("tables_sig"), sig)
            log.warning("%s: NAP LAI %s tu %s — %s", src, db, entry["name"], reload_why)
        rec = {"source": src, "file": entry["name"], "id": entry["id"], "live_factory": LIVE[src],
               "status": "loading", "started_at": dt.datetime.now().isoformat(timespec="seconds"),
               "error": None, "tables_sig": sig, "tables_n": len(set(tables))}
        lm["dbs"][db] = rec
        t0 = time.time()
        try:
            check_free(dest, entry["name"])
            load_source(src, entry, rec, tables)
            rec["status"] = "ok"
            result["sources"][src] = "nap_xong"
            if reload_why:
                result["reloaded"].append(db)
            log.info("%s: xong %s trong %.0fs", src, db, time.time() - t0)
        except (LoadError, OSError) as e:
            if str(e).startswith("pg_restore") and not os.path.lexists(os.path.join(dest, entry["name"])):
                # File da bi xoa (don_dep khi co ban moi hon nap OK, 27/09; hoac xoa tay): pg_restore chi bao "khong mo duoc file" -> noi cach sua.
                # Chi loi cua pg_restore: loi psql / loc nha may khong lien quan toi file
                e = LoadError("%s | file %s khong con trong %s (don_dep xoa sau lan nap OK) — tai lai: "
                              "python -m app.dw.drive_fetch --tai-lai" % (e, entry["name"], dest))
            rec["status"] = "error"
            rec["error"] = str(e)[-STDERR_KEEP:]
            result["sources"][src] = "loi"
            result["errors"][src] = " ".join(str(e).split())[:200]
            result["ok"] = False
            log.error("%s: %s", src, e)
            # Nap lai hong nhung DB cu (da loc xong) van con -> giu ban ghi cu de --check con so TOC
            if old.get("status") == "ok" and db in existing:
                lm["dbs"][db] = dict(old, last_error=rec["error"], last_error_file=entry["name"])
        rec["finished_at"] = dt.datetime.now().isoformat(timespec="seconds")
        write_load_manifest(dest, lm)
        touch_lock()
    try:
        result["dropped"] = rotate(keep)
    except (LoadError, OSError) as e:
        log.error("xoay vong: %s", e)
        result["ok"] = False
    # Bo ban ghi cua DB da bi DROP de manifest khong phinh mai
    for n in result["dropped"]:
        lm["dbs"].pop(n, None)
    # Ket qua lan nap gan nhat: job dem (B05) doc `reloaded` (khac rong -> mes_core trong DB do da mat) tu day
    lm["last_run"] = {"at": dt.datetime.now().isoformat(timespec="seconds"), "ok": result["ok"],
                      "sources": dict(result["sources"]), "reloaded": list(result["reloaded"]),
                      "dropped": list(result["dropped"])}
    write_load_manifest(dest, lm)
    if result["reloaded"]:
        log.warning("da NAP LAI %s — mes_core trong cac DB nay da mat, chay build_core ngay: "
                    "python -m app.dw.build_core", ", ".join(result["reloaded"]))
    return result


def check(dest: str, sources=tuple(LIVE), tables=None) -> bool:
    """DB moi nhat moi nguon: du bang theo TOC luc nap, 0 dong nha may la tren moi bang loi,
    nap theo dung danh sach `tables` (mac dinh CORE_TABLES, doc luc goi de test thay duoc)."""
    want_sig = tables_sig(CORE_TABLES if tables is None else tables)
    lm = read_load_manifest(dest)
    names = list_dbs()
    ok = True
    for src in sources:
        db = newest_db(names, src)
        if not db:
            log.error("%s: khong co DB raw nao", src)
            ok = False
            continue
        rec = lm["dbs"].get(db) or {}
        expected = rec.get("toc_tables")
        have = public_tables(db)
        if not isinstance(expected, list):
            log.error("%s: %s khong co trong load_manifest — khong biet TOC de so", src, db)
            ok = False
        else:
            lost = [t for t in expected if t not in have]
            if lost:
                log.error("%s: %s thieu bang %s", src, db, ", ".join(lost))
                ok = False
            # TOC so o tren chi la cua danh sach cu -> bang moi them vao CORE_TABLES khong bao gio duoc kiem
            if rec.get("tables_sig") != want_sig:
                log.error("%s: %s nap theo danh sach bang cu (chu ky %s, can %s), chay load_raw",
                          src, db, rec.get("tables_sig") or "-", want_sig)
                ok = False
        live = LIVE[src]
        bad_total = 0
        for t in sorted(t for t in have if t in CORE_TABLES or (isinstance(expected, list) and t in expected)):
            if t in NO_FACTORY_FILTER:
                continue  # giu nguyen khi nap; su co mat da kiem o tren theo TOC
            try:
                bad = int(psql("SELECT count(*) FROM public.%s WHERE %s IS DISTINCT FROM %s"
                               % (_q(t), FACTORY_COL, _lit(live)), db)[0])
            except LoadError as e:
                log.error("%s: %s.%s — %s", src, db, t, e)
                ok = False
                continue
            if bad:
                log.error("%s: %s.%s co %d dong %s ngoai %s", src, db, t, bad, FACTORY_COL, live)
                bad_total += bad
        if bad_total:
            ok = False
        log.info("%s: %s — %d bang, %d dong nha may la", src, db, len(have), bad_total)
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Nap backup MES vao kho sun_dw (mes_raw)")
    ap.add_argument("--dest", default=None,
                    help="thu muc chua drive_manifest.json (mac dinh giong drive_fetch)")
    ap.add_argument("--source", action="append", choices=list(LIVE), help="chi nguon nay (lap lai duoc)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="chi kiem DB moi nhat, khong nap")
    mode.add_argument("--force", action="store_true",
                      help="nap lai ca khi da nap tu dung file; mat mes_core -> chay build_core ngay sau")
    mode.add_argument("--keep-newest-only", action="store_true",
                      help="drop every raw copy older than the newest one per source (job_dem runs this only "
                           "after a fully passing night)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s")
    dest = a.dest or drive_fetch.default_dest()
    sources = tuple(a.source or LIVE)
    log.info("thu muc manifest: %s", dest)
    if a.check:
        try:
            ok = check(dest, sources)
        except (LoadError, OSError) as e:
            log.error("%s", e)
            ok = False
        log.info("KIEM: %s", "DAT" if ok else "SAI")
        return 0 if ok else 1
    if a.keep_newest_only:
        return keep_newest_only(dest)
    res = run(dest, sources, force=a.force)
    # Loi tung nguon vao dong KET QUA: job_dem chep dong nay vao bao-cao.md (vd "thieu cho trong: con X GB, can Y GB")
    errs = "; ".join("%s: %s" % kv for kv in sorted((res.get("errors") or {}).items()))
    log.info("KET QUA: %s %s, DROP %s, NAP LAI %s%s", "DU" if res["ok"] else "CO LOI", res["sources"],
             res["dropped"] or "-", res.get("reloaded") or "-", (" | LOI " + errs) if errs else "")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
