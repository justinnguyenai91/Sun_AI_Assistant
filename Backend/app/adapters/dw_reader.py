"""B10a: backend doc kho sun_core (role chi doc sun_reader) — luong dau: ton cuoi ky INVENTORY da dong.

Nguyen tac:
  * Moi lan goi mot `asyncpg.connect` rieng, KHONG pool: kho nam tren may dung chung, it khi duoc hoi; pool giu
    ket noi mo 24/24 va hong am tham khi sun_dw khoi dong lai (job dem dung lai sun_core).
    Toi da DW_MAX_CONCURRENT ket noi cung luc (B10b3); close treo -> terminate.
  * Chi chay cau SQL la HANG SO trong module nay (tham so qua $1/$2, khong ghep chuoi) va chi doc quan he core.*.
    Viec LLM tu sinh SQL la B10s, khong o day.
  * Moi loi (thieu cau hinh, mang, quyen, qua gio, sai kieu) doi thanh DwUnavailable -> nguoi goi quay ve API MES.
  * Mat khau (DW_READER_PASSWORD, hoac nam trong DW_READ_DSN) khong bao gio vao log hay thong bao loi.

Cau hinh (env):
  DW_READ_ENABLED     true/false — mac dinh false (eval luon false)
  DW_READ_DSN         vd postgresql://sun_reader@sun_dw:5432/sun_core (nen KHONG kem mat khau)
  DW_READER_PASSWORD  mat khau sun_reader (Backend/.env.dw_reader)
  DW_READ_TIMEOUT_S   timeout ket noi, giay (mac dinh 3)
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import os
import re
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import asyncpg

from app.dw import gio_vn
from app.dw import hoi_sau as hs
from app.dw import truy_vet as tv
from app.dw import truy_vet_lot as tvlot
from app.dw import truy_vet_serial as tvse
from app.planner.factory_registry import validate_factory_mapping  # MUSE-BAI57: kiem khoa anh xa

logger = logging.getLogger(__name__)

COMMAND_TIMEOUT_S = 5
STATEMENT_TIMEOUT_MS = "5000"
APP_NAME = "sun_backend"
PERIOD_CACHE_S = 600
# Khoa (factory, month) den tu cau hoi nguoi dung -> tran so khoa, vuot thi bo khoa cu nhat
PERIOD_CACHE_MAX = 256
# B10b3: sun_dw nam tren may dung chung, khong pool -> nhieu cau hoi cung luc = nhieu ket noi cung luc. Tran 4 o phia
# backend (khong dat CONNECTION LIMIT tren DB). Cho luot van tinh vao timeout: het luot qua lau thi quay ve API.
DW_MAX_CONCURRENT = 4
CLOSE_TIMEOUT_S = 2
_sem: Optional[Tuple[Any, asyncio.Semaphore]] = None

# Nhieu dong cung (factory, INVENTORY, month) la loi du lieu (--check cua build_core bat) — van chon mot dong co
# dinh (dong ket thuc muon nhat) thay vi tra ngau nhien.
SQL_CLOSED_PERIOD = (
    "SELECT start_utc, end_utc, start_vn, end_vn FROM core.dim_period "
    "WHERE factory = $1 AND closing_type = 'INVENTORY' AND month = $2 "
    "ORDER BY end_utc DESC NULLS LAST, src_id DESC LIMIT 1"
)

# Gom theo (vat tu, scope, don vi): fact_stock_month con tach theo location (kho/line/NCC cu the); cau hoi "ton
# kho thang X" can muc vat tu. KHONG gom khac scope, KHONG gom khac don vi (kho-du-lieu-MES.md, chu SP 21/09).
# maintenance (kho bao tri) khong thuoc cau hoi ton vat tu san xuat -> bo.
SQL_STOCK_MONTH = (
    "SELECT material_code, max(material_name) AS material_name, scope, unit, sum(closing_qty) AS closing_qty "
    "FROM core.fact_stock_month "
    "WHERE factory = $1 AND month = $2 AND scope IN ('warehouse', 'line', 'supplier') "
    "GROUP BY material_code, scope, unit"
)

# Ngay ban sao: build_sun_core ghi ten DB raw nguon (vd raw_tms_20260918) vao COMMENT cua schema core_tms/core_djvn.
# Khong doc quan he nao (khong FROM) — chi ham danh muc chuan, role nao cung goi duoc.
SQL_SNAPSHOT = "SELECT obj_description(to_regnamespace($1)::oid, 'pg_namespace')"

# KG index (design 4.3 section 7): nodes of the node types declared in B, plus
# edges for every rel declared in B kg.rel (one fixed query per rel, rel as a
# parameter). Fixed SQL with parameters only, like every other query here.
SQL_KG_NODES = (
    "SELECT node_type, node_id, code, name, state FROM core.kg_node "
    "WHERE factory = $1 AND node_type = ANY($2::text[]) ORDER BY node_type, node_id"
)
SQL_KG_EDGES = (
    "SELECT src_type, src_id, rel, dst_type, dst_id FROM core.kg_edge "
    "WHERE factory = $1 AND rel = $2"
)
# Anh xa theo nha may (du lieu rieng tung nha may, khong phai danh sach): khoa phai == nha may song.
SNAPSHOT_SCHEMA = {"FAC01": "core_tms", "DJVN1": "core_djvn"}
validate_factory_mapping(SNAPSHOT_SCHEMA, "dw_reader.SNAPSHOT_SCHEMA")


def _sql_literal(value: str) -> str:
    """Quote a trusted internal string as an SQL literal (single quotes doubled)."""
    return "'" + str(value).replace("'", "''") + "'"


# Parent table of each factory branch of the eq.thong_so view (same shape as
# SNAPSHOT_SCHEMA: API factory code -> eq schema). The cutoff comment is read
# from this parent table, never from a scan of the view itself.
EQ_PARENT_SCHEMA = {"FAC01": "eq_tms", "DJVN1": "eq_djvn"}
validate_factory_mapping(EQ_PARENT_SCHEMA, "dw_reader.EQ_PARENT_SCHEMA")
_EQ_CUTOFF_CASE = (
    "CASE $1 "
    + " ".join("WHEN %s THEN obj_description(%s::regclass, %s)" % (_sql_literal(api), _sql_literal(schema + ".thong_so"), _sql_literal("pg_class")) for api, schema in EQ_PARENT_SCHEMA.items())
    + " ELSE NULL END"
)
# The snapshot is the core-schema comment, like every other reader here
# (SQL_SNAPSHOT with SNAPSHOT_SCHEMA): on a real warehouse the eq-schema
# comment is empty, so reading it would always answer an empty snapshot.
_SNAPSHOT_CASE = (
    "CASE $1 "
    + " ".join("WHEN %s THEN obj_description(to_regnamespace(%s)::oid, %s)" % (_sql_literal(api), _sql_literal(schema), _sql_literal("pg_namespace")) for api, schema in SNAPSHOT_SCHEMA.items())
    + " ELSE NULL END"
)
# Design 4.4 section 5 as fixed in section 8 (round 2), amended round 7 (group 3,
# direction (a)): one parameterised query over core.thong_so, the core.* view of
# the eq union that load_eq builds (common law: Backend readers touch core.*
# only; the eq.* union stays on the load side). GROUPING SETS returns one total row (GROUPING = 1, the
# DISTINCT count over the whole equipment set, never the sum of the per
# equipment rows) plus one row per equipment. Serials exclude NULL and empty
# serials; those rows are counted separately as unlabeled. The cutoff is the
# raw parent-table comment stamped at load time (obj_description, same
# query); there is deliberately no max() over the view here, so answering a
# question never scans every monthly partition. The window is half-open.
SQL_RAW_SERIALS = (
    "SELECT GROUPING(equipment_id) AS is_total, equipment_id, "
    "count(DISTINCT NULLIF(serial_no, " + _sql_literal("") + ")) AS serials, "
    "count(*) FILTER (WHERE serial_no IS NULL OR serial_no = " + _sql_literal("") + ") AS unlabeled, "
    + _EQ_CUTOFF_CASE + " AS cutoff, " + _SNAPSHOT_CASE + " AS snapshot "
    "FROM core.thong_so WHERE factory = $1 AND equipment_id = ANY($2::bigint[]) "
    "AND thoi_gian_vn >= $3 AND thoi_gian_vn < $4 "
    "GROUP BY GROUPING SETS ((), (equipment_id))"
)

# The build-time cutoff comment lives on the per-factory core table (core_tms /
# core_djvn), not on the unified core view, so it is read with a CASE on $1 like
# the eq cutoff above.
_SCAN_ALL_CUTOFF_CASE = (
    "CASE $1 "
    + " ".join("WHEN %s THEN obj_description(%s::regclass, %s)" % (_sql_literal(api), _sql_literal(schema + ".fact_scan_all_process"), _sql_literal("pg_class")) for api, schema in SNAPSHOT_SCHEMA.items())
    + " ELSE NULL END"
)
# 4.4 round 2 (G4): one parameterised query over the lean all-process scan table
# (source (i), build_core.fact_scan_all_process). serials counts DISTINCT serial_no
# over the whole station set, only for serial rows (serial_qty = 1, the dem rule:
# serialQty == 1 is a serial scan, > 1 is a MANUAL row kept separate). Unlabeled
# counts serial rows without a label; dropped counts rows whose qty is missing or
# not positive. The cutoff is the build-time table comment read in the SAME query
# (obj_description), never a max() scan of the table. The window is half-open and
# scan_time_vn is already Vietnam time in the table.
SQL_SCAN_ALL_SERIALS = (
    "SELECT count(DISTINCT NULLIF(serial_no, " + _sql_literal("") + ")) FILTER (WHERE serial_qty = 1) AS serials, "
    "count(*) FILTER (WHERE serial_qty = 1 AND (serial_no IS NULL OR serial_no = " + _sql_literal("") + ")) AS unlabeled, "
    "count(*) FILTER (WHERE serial_qty > 1) AS manual_rows, "
    "coalesce(sum(serial_qty) FILTER (WHERE serial_qty > 1), 0) AS manual_qty, "
    "count(*) FILTER (WHERE serial_qty IS NULL OR serial_qty <= 0) AS dropped_rows, "
    + _SCAN_ALL_CUTOFF_CASE + " AS cutoff, " + _SNAPSHOT_CASE + " AS snapshot "
    "FROM core.fact_scan_all_process WHERE factory = $1 AND workstation_code = ANY($2::text[]) "
    "AND scan_time_vn >= $3 AND scan_time_vn < $4"
)

# B09c2b1: nhap/xuat/ton theo ky INVENTORY da dong (fact_stock_period, 10 cot nhu /stock-closing-report). Mot dong =
# vat tu (ton gop moi don vi / noi nhu API). Nhieu ky cung thang la loi du lieu -> chi lay ky ket thuc muon nhat,
# cung cach chon voi SQL_CLOSED_PERIOD, de khong cong hai ky vao nhau. Ten vat tu: dim_material co the lap ma (dong
# DELETED doi ma) -> gop theo ma truoc khi noi, neu khong mot vat tu thanh nhieu dong. Ten lay tu dong khong DELETED,
# id moi nhat (khong max theo chu cai: max co luc ra ten cua dong da xoa, lech voi ten API tra).
SQL_STOCK_PERIOD = (
    "SELECT p.material_code, n.material_name, p.month_start_qty, p.gr_to_wh, p.except_gr, p.adj_increase, "
    "p.gi_to_line, p.except_gi, p.adj_decrease, p.current_qty, p.closing_qty, p.gap_qty, p.start_known "
    "FROM core.fact_stock_period p "
    "LEFT JOIN (SELECT material_code, (array_agg(material_name ORDER BY state IS DISTINCT FROM 'DELETED' DESC, "
    "material_id DESC))[1] AS material_name FROM core.dim_material "
    "WHERE factory = $1 AND material_name IS NOT NULL GROUP BY material_code) n ON n.material_code = p.material_code "
    "WHERE p.factory = $1 AND p.month = $2 AND p.end_utc = "
    "(SELECT max(end_utc) FROM core.fact_stock_period WHERE factory = $1 AND month = $2)"
)
STOCK_PERIOD_NUM = ("month_start_qty", "gr_to_wh", "except_gr", "adj_increase", "gi_to_line", "except_gi",
                    "adj_decrease", "current_qty", "closing_qty", "gap_qty")

# B09d1: loi THANH PHAM theo khoang ngay lich (tung thang lich da dong). Chi level='product' AND input_type='MANUAL':
# API /process-defect chi tra MANUAL (B04c) — K07..K10 cua check_api doi chieu dung dieu kien nay voi API. Gop theo
# (ngay, line, model, trieu chung) de lop tren tu nhom theo line / trieu chung / thang nhu voi ban ghi API.
# Ten trieu chung: dim_defect_symptom co the lap ma (dong DELETED) -> gop theo ma truoc khi noi, cung cach ten vat tu
# (FAC01 co 25 ma lap; max theo chu cai ra ten dong DELETED, vd AE00006).
SQL_DEFECT_RANGE = (
    "SELECT d.date, d.line_code, d.model_code, d.symptom_code, n.symptom_name, sum(d.qty) AS qty "
    "FROM core.facts_daily_defect d "
    "LEFT JOIN (SELECT symptom_code, (array_agg(symptom_name ORDER BY state IS DISTINCT FROM 'DELETED' DESC, "
    "symptom_id DESC))[1] AS symptom_name FROM core.dim_defect_symptom "
    "WHERE factory = $1 AND symptom_name IS NOT NULL GROUP BY symptom_code) n ON n.symptom_code = d.symptom_code "
    "WHERE d.factory = $1 AND d.level = 'product' AND d.input_type = 'MANUAL' AND d.date BETWEEN $2 AND $3 "
    "GROUP BY d.date, d.line_code, d.model_code, d.symptom_code, n.symptom_name"
)

# E46/E47 (M2): loi thanh pham theo tram, tu core.fact_defect (cot workstation_code,
# theo KG_DEFECT_PLACE o build_core). facts_daily_defect khong co cot tram nen
# khong loc tram duoc; bang goc moi co. Gop theo ngay x tram, muc product.
SQL_DEFECT_BY_STATION = (
    "SELECT d.date, d.workstation_code, d.process_code, d.line_code, sum(d.qty) AS qty "
    "FROM core.fact_defect d "
    "WHERE d.factory = $1 AND d.level = 'product' AND d.workstation_code = ANY($2::text[]) "
    "AND d.date BETWEEN $3 AND $4 "
    "GROUP BY d.date, d.workstation_code, d.process_code, d.line_code"
)

# B57: nha may da tung khai bao loi thanh pham tren MES chua. Cung dieu kien voi SQL_DEFECT_RANGE (product + MANUAL =
# dung cai API /process-defect tra). count = 0 -> ket qua API rong/0 la "chua khai bao", khong phai "khong co loi".
SQL_PRODUCT_DEFECT_SPAN = (
    "SELECT min(date) AS first_date, count(*) AS n FROM core.facts_daily_defect "
    "WHERE factory = $1 AND level = 'product' AND input_type = 'MANUAL'"
)

# B09d2: lenh SX theo khoang ngay ke hoach (plan_date) tu bang gop facts_daily_po. Moi trang thai lenh (API khong loc
# khi cau hoi khong co prodStatus; K01..K06 cua check_api doi chieu dung nhu vay). po_count = so lenh that cua nhom,
# lop tren phai CONG po_count, khong dem so dong gop. Loi = defect_qty cua lenh luc ban sao (luat: MES sua sau thi kho
# cap nhat dem sau). B09d4b: tact_sum / tact_po_count = tu / mau avgTactTime (chi lenh co tact > 0 huu han, core_98) —
# lop tren cong ca hai roi chia o nhom cuoi. Bang dung truoc B09d4b thieu hai cot -> UndefinedColumn -> DwUnavailable.
SQL_PO_RANGE = (
    "SELECT plan_date, line_code, model_code, sum(po_count) AS po_count, sum(plan_qty) AS plan_qty, "
    "sum(actual_qty) AS actual_qty, sum(defect_qty) AS defect_qty, sum(tact_sum) AS tact_sum, "
    "sum(tact_po_count) AS tact_po_count "
    "FROM core.facts_daily_po "
    "WHERE factory = $1 AND plan_date BETWEEN $2 AND $3 "
    "GROUP BY plan_date, line_code, model_code"
)

# B09d3: dung may / dung line theo khoang ngay lich tu bang gop facts_daily_loss. MOT scope moi lan doc ($4 =
# 'machine' | 'production'): cong machine voi production la cong hai thuoc do khac nhau (luat chu SP). Luat "ba quy
# tac cho dung may" (20/09): dong am / dai hon 24 gio (is_valid = false) KHONG vao bao cao -> rows/minutes chi cong
# dong hop le; dong khong hop le dem rieng (bad_*) de lop tren ghi chu so doan da loai. is_valid NULL coi la khong
# hop le (khong chung minh duoc thi khong cong).
# Ten may / cong doan: dim_equipment va dim_org co lap ma (dong DELETED/HIDDEN doi ma) -> moi bang con chon DUNG MOT
# dong moi ma (DISTINCT ON, uu tien RUNNING, id moi nhat) truoc khi noi, neu khong mot dong dung may bi nhan doi phut.
# Cong doan cua may: process_id cua may; may khong co trong dim_equipment -> cong doan cua tram (nhu API lay
# equipmentWorkStation.process khi may khong co trong danh muc RUNNING).
SQL_LOSS_RANGE = (
    "SELECT l.date, l.line_code, l.workstation_code, l.equipment_code, l.productivity, e.equipment_name, "
    "coalesce(ep.process_code, wp.process_code) AS process_code, "
    "sum(l.rows) FILTER (WHERE l.is_valid) AS rows, sum(l.minutes) FILTER (WHERE l.is_valid) AS minutes, "
    "sum(l.rows) FILTER (WHERE l.is_valid IS NOT TRUE) AS bad_rows, "
    "sum(l.minutes) FILTER (WHERE l.is_valid IS NOT TRUE) AS bad_minutes "
    "FROM core.facts_daily_loss l "
    "LEFT JOIN (SELECT DISTINCT ON (equipment_code) equipment_code, equipment_name, process_id "
    "FROM core.dim_equipment WHERE factory = $1 AND equipment_code IS NOT NULL "
    "ORDER BY equipment_code, state IS DISTINCT FROM 'RUNNING', equipment_id DESC NULLS LAST) e "
    "ON e.equipment_code = l.equipment_code "
    "LEFT JOIN (SELECT DISTINCT ON (process_id) process_id, process_code FROM core.dim_org "
    "WHERE factory = $1 AND process_id IS NOT NULL AND process_code IS NOT NULL "
    "ORDER BY process_id, process_state IS DISTINCT FROM 'RUNNING', workstation_id DESC NULLS LAST, process_code) ep "
    "ON ep.process_id = e.process_id "
    "LEFT JOIN (SELECT DISTINCT ON (workstation_code) workstation_code, process_code FROM core.dim_org "
    "WHERE factory = $1 AND workstation_code IS NOT NULL "
    "ORDER BY workstation_code, state IS DISTINCT FROM 'RUNNING', workstation_id DESC NULLS LAST, process_code) wp "
    "ON wp.workstation_code = l.workstation_code "
    "WHERE l.factory = $1 AND l.scope = $4 AND l.date BETWEEN $2 AND $3 "
    "GROUP BY l.date, l.line_code, l.workstation_code, l.equipment_code, l.productivity, e.equipment_name, "
    "coalesce(ep.process_code, wp.process_code)"
)

# B09d3: lich lam viec cho mau so availability. Chi doan is_valid (cung luat bao cao cua kho, K20 ghi chu); cot
# `minutes` nhu workTime cua API (fixed_minutes thuoc B08c/B09d4). Ca la MA ca cua kho (API dung ten) -> chi dung
# lam khoa khu trung (line, ngay, ca), khong mo nhom theo ca tren kho. Dem rieng doan khong hop le de ghi chu.
SQL_LOSS_CAL = (
    "SELECT process_code, line_code, date, shift, sum(minutes) FILTER (WHERE is_valid) AS minutes, "
    "count(*) FILTER (WHERE is_valid IS NOT TRUE) AS bad_rows "
    "FROM core.fact_work_calendar "
    "WHERE factory = $1 AND date BETWEEN $2 AND $3 AND process_code IS NOT NULL "
    "GROUP BY process_code, line_code, date, shift"
)

# 4.5 G2: one workday of the shift calendar for one (factory, line). The
# warehouse column is `factory`; the reader maps it to `factory_code`, the
# key name shift_frame.resolve_shift_frame expects. Only this key is read:
# factory, line_id and one date are bound parameters ($1/$2/$3), never
# interpolated from a question. Rows are returned unfiltered (including
# excluded/invalid segments) so the resolver, not the reader, decides
# which segments build a frame.
SQL_SHIFT_CALENDAR = (
    "SELECT factory, line_id, process_id, date, shift, fixed_start_at, fixed_end_at, "
    "fixed_is_valid, is_valid, excluded "
    "FROM core.fact_work_calendar "
    "WHERE factory = $1 AND line_id = $2 AND date = $3 "
    "ORDER BY shift, fixed_start_at NULLS LAST, fixed_end_at NULLS LAST"
)
LOSS_SCOPES = ("machine", "production")

# B09d4: OEE line x ngay tu bang gop facts_daily_line_oee (B08, tact lenh SX B08b). Chi tu / mau cong duoc, khong ty le:
# lop tren cong theo nhom roi moi chia. work_minutes NULL = line x ngay khong co lich (khong phai 0). Bang dung truoc
# B08b thieu ideal_minutes / no_tact_qty -> Postgres bao cot khong ton tai -> DwUnavailable -> API.
SQL_OEE_RANGE = (
    "SELECT date, line_code, work_minutes, line_loss_minutes, out_qty, defect_qty_manual, ideal_minutes, "
    "no_tact_qty FROM core.facts_daily_line_oee "
    "WHERE factory = $1 AND date BETWEEN $2 AND $3"
)
OEE_NUM_COLS = ("line_loss_minutes", "out_qty", "defect_qty_manual", "ideal_minutes", "no_tact_qty")

# Day coverage (GS E537): build-time cutoff comment on the per-factory fact_scan_all_process
# table (same CASE pattern as SQL_SCAN_ALL_SERIALS; no FROM is needed to read a comment).
SQL_DAY_CUTOFF = ("SELECT " + _SCAN_ALL_CUTOFF_CASE + " AS cutoff")
# MAX(day) fallback, one fixed query per fact table (same row filter as the reader of that table).
SQL_MAX_DEFECT_DAY = (
    "SELECT max(date) AS max_day FROM core.facts_daily_defect "
    "WHERE factory = $1 AND level = 'product' AND input_type = 'MANUAL'"
)
SQL_MAX_DEFECT_STATION_DAY = (
    "SELECT max(date) AS max_day FROM core.fact_defect WHERE factory = $1 AND level = 'product'"
)
SQL_MAX_PO_DAY = "SELECT max(plan_date) AS max_day FROM core.facts_daily_po WHERE factory = $1"
_DAY_MAX_SQL = {"defect": SQL_MAX_DEFECT_DAY, "defect_station": SQL_MAX_DEFECT_STATION_DAY,
               "po": SQL_MAX_PO_DAY}

ALL_SQL = (SQL_CLOSED_PERIOD, SQL_STOCK_MONTH, SQL_SNAPSHOT, SQL_STOCK_PERIOD, SQL_DEFECT_RANGE,
           SQL_DEFECT_BY_STATION,
           SQL_PRODUCT_DEFECT_SPAN, SQL_PO_RANGE, SQL_LOSS_RANGE, SQL_LOSS_CAL, SQL_SHIFT_CALENDAR, SQL_OEE_RANGE,
           SQL_KG_NODES, SQL_KG_EDGES, SQL_RAW_SERIALS, SQL_SCAN_ALL_SERIALS, SQL_DAY_CUTOFF,
           SQL_MAX_DEFECT_DAY, SQL_MAX_DEFECT_STATION_DAY, SQL_MAX_PO_DAY)

# Gio VN co dinh +7 (khong DST); 113 chay UTC nen "thang da qua chua" phai tinh theo gio nay, khong theo gio may.
# B64-2: mot nguon o gio_vn; giu ten VN_TZ vi nhieu module/test dung dw_reader.VN_TZ
VN_TZ = gio_vn.VN

_period_cache: Dict[Tuple[str, str], Tuple[float, Optional[Dict[str, Any]]]] = {}
# Ban sao kho chi doi mot lan moi dem -> 1 gio la du; khoa chi la ma nha may (it khoa, khong can tran)
SPAN_CACHE_S = 3600
_span_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
# Day marker cache, same 1-hour TTL as the span cache: (factory, table) -> (read time, marker).
_day_marker_cache: Dict[Tuple[str, str], Tuple[float, Optional[date]]] = {}


class DwUnavailable(Exception):
    """Kho khong doc duoc (ly do da che mat khau)."""


def enabled() -> bool:
    return str(os.getenv("DW_READ_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")


def _secrets() -> List[str]:
    out = []
    pw = os.getenv("DW_READER_PASSWORD") or ""
    if pw:
        out.append(pw)
    dsn = os.getenv("DW_READ_DSN") or ""
    if "://" in dsn:
        # Mat khau chua '@' khong ma hoa URL: tach theo '@' CUOI CUNG, neu khong chi che duoc mot mau dau (vd "p")
        # roi thay moi chu "p" trong thong bao bang *** ma phan con lai van lo.
        head = dsn.split("://", 1)[1].split("?", 1)[0]
        userinfo = head.rpartition("@")[0]
        pw_dsn = userinfo.partition(":")[2]
        if pw_dsn:
            out.append(pw_dsn)
    return out


def _scrub(text: str) -> str:
    """Bo moi dau vet mat khau khoi chuoi loi truoc khi dua ra ngoai."""
    s = str(text or "")
    for sec in _secrets():
        s = s.replace(sec, "***")
    # DSN dang user:pw@host lot vao thong bao loi cua driver; \S* tham lam -> khop toi '@' cuoi (pw chua '@')
    s = re.sub(r"(://[^:/@\s]*):\S*@", r"\1:***@", s)
    return s[:200]


def _semaphore() -> asyncio.Semaphore:
    """Semaphore cua vong lap dang chay. Semaphore gan vao vong lap dau tien phai cho; tao lai khi vong lap doi
    (test chay nhieu asyncio.run) de khong vo 'bound to a different event loop'. Backend chi co mot vong lap."""
    global _sem
    loop = asyncio.get_running_loop()
    if _sem is None or _sem[0] is not loop:
        _sem = (loop, asyncio.Semaphore(DW_MAX_CONCURRENT))
    return _sem[1]


async def _close(conn: Any) -> None:
    """Dong ket noi; close treo qua CLOSE_TIMEOUT_S (hoac bi huy giua chung) -> terminate de khong ro ket noi."""
    try:
        await asyncio.wait_for(conn.close(), CLOSE_TIMEOUT_S)
    except (Exception, asyncio.CancelledError) as e:  # noqa: BLE001
        try:
            conn.terminate()
        except Exception:  # noqa: BLE001
            pass
        if isinstance(e, asyncio.CancelledError):
            raise


async def _run(*queries: Tuple[str, Tuple[Any, ...]]) -> List[List[Any]]:
    """Mot ket noi cho cac cau hang so `queries` ((sql, tham so), ...), roi dong ket noi. Tra ket qua theo thu tu
    cau. Loi nao cung thanh DwUnavailable."""
    for sql, _args in queries:
        if sql not in ALL_SQL:
            raise DwUnavailable("cau SQL khong nam trong danh sach hang so")
    async with _ket_noi() as conn:
        out = []
        for sql, args in queries:
            out.append(await asyncio.wait_for(conn.fetch(sql, *args), COMMAND_TIMEOUT_S + 1))
        return out


@contextlib.asynccontextmanager
async def _ket_noi():
    """Mot ket noi sun_reader trong tran DW_MAX_CONCURRENT; ra khoi khoi (ke ca bi huy) thi dong ket noi roi tra
    luot. Loi trong khoi (driver, mang, qua gio) doi thanh DwUnavailable; DwUnavailable cua nguoi goi giu nguyen."""
    dsn = (os.getenv("DW_READ_DSN") or "").strip()
    if not dsn:
        raise DwUnavailable("DW_READ_DSN rong")
    try:
        timeout = float(os.getenv("DW_READ_TIMEOUT_S") or 3)
    except ValueError:
        timeout = 3.0
    kw: Dict[str, Any] = {
        "timeout": timeout,
        "command_timeout": COMMAND_TIMEOUT_S,
        "server_settings": {"statement_timeout": STATEMENT_TIMEOUT_MS, "application_name": APP_NAME},
    }
    pw = os.getenv("DW_READER_PASSWORD") or ""
    if pw:
        kw["password"] = pw
    sem = _semaphore()
    # Thoi gian cho luot + noi kho chung mot tran (timeout + 1) nhu truoc B10b3: cho luot khong duoc keo dai cau hoi.
    deadline = time.monotonic() + timeout + 1
    try:
        # Prod hien tai la Python 3.11 (Backend/Dockerfile:20 FROM python:3.11-slim; dong 3.12 o dong 4 da bi chu thich).
        # O 3.11, wait_for khong ro luot semaphore nhung co the nuot lenh huy va chay them mot luot co tran (timeout + 1).
        # Chi o 3.12+ wait_for moi dung asyncio.timeout -> huy dung luc acquire vua xong khong mat luot.
        # Chua kiem: luot them o 3.11 co thuc su xay ra voi duong _ket_noi nay hay khong, va hanh vi o 3.12+ chua chay tren prod.
        await asyncio.wait_for(sem.acquire(), timeout + 1)
    except (asyncio.TimeoutError, TimeoutError):
        raise DwUnavailable("qua thoi gian cho luot ket noi kho (toi da %d)" % DW_MAX_CONCURRENT) from None
    try:
        conn = None
        fail = None
        try:
            left = deadline - time.monotonic()
            if left <= 0:
                raise asyncio.TimeoutError()
            # timeout / command_timeout cua driver chi phu tung buoc; wait_for chan ca khi driver treo ngoai hai buoc
            conn = await asyncio.wait_for(asyncpg.connect(dsn, **kw), left)
            yield conn
        except (asyncio.TimeoutError, TimeoutError):
            fail = "qua thoi gian"
        except DwUnavailable:
            raise
        except Exception as e:  # noqa: BLE001 — moi loi driver/mang deu la "kho khong dung duoc"
            # B54s2: asyncpg tu phan tich DW_READ_DSN; mat khau chua ma hoa co '#', '?', '/', '@:' -> loi phan tich
            # in MANH mat khau (vd "invalid literal for int(): 'FkDw'") ma che theo gia tri day du khong bat duoc.
            # Loi luc noi (chua co conn) hoac loi khong phai cua may chu Postgres -> chi ten loai. Loi SQL cua may
            # chu sau khi da noi duoc thi giu thong diep (da che) de con dieu tra.
            if conn is not None and isinstance(e, asyncpg.PostgresError):
                fail = "%s: %s" % (type(e).__name__, _scrub(str(e)))
            else:
                fail = type(e).__name__
        finally:
            if conn is not None:
                await _close(conn)
        if fail is not None:
            # Nem NGOAI khoi except: loi goc (co the mang manh mat khau) khong nam trong __context__
            raise DwUnavailable(fail)
    finally:
        sem.release()


def fmt_vn(dt: Any) -> str:
    return dt.strftime("%d/%m/%Y %H:%M") if isinstance(dt, datetime) else str(dt or "")


async def closed_period(factory: str, month: str) -> Optional[Dict[str, Any]]:
    """Ky INVENTORY da dong cua (nha may, 'YYYY-MM'): {start_utc, end_utc, start_vn, end_vn} hoac None (ky mo /
    chua co trong kho). Cache 10 phut ca ket qua None: ky vua dong thi toi da 10 phut sau moi doc kho."""
    key = (str(factory), str(month))
    hit = _period_cache.get(key)
    if hit and time.monotonic() - hit[0] < PERIOD_CACHE_S:
        return hit[1]
    rows = (await _run((SQL_CLOSED_PERIOD, key)))[0]
    val = None
    if rows:
        r = rows[0]
        val = {"start_utc": r["start_utc"], "end_utc": r["end_utc"],
               "start_vn": r["start_vn"], "end_vn": r["end_vn"]}
    _period_cache.pop(key, None)
    while len(_period_cache) >= PERIOD_CACHE_MAX:
        _period_cache.pop(next(iter(_period_cache)))  # dict giu thu tu chen -> khoa dau la khoa cu nhat
    _period_cache[key] = (time.monotonic(), val)
    return val


async def product_defect_span(factory: str) -> Dict[str, Any]:
    """B57: {"first": ngay loi thanh pham MANUAL dau tien trong kho hoac None, "count": so dong} cua nha may.
    Cache 1 gio. Loi kho -> DwUnavailable (khong cache, lan sau doc lai)."""
    key = str(factory)
    hit = _span_cache.get(key)
    if hit and time.monotonic() - hit[0] < SPAN_CACHE_S:
        return hit[1]
    rows = (await _run((SQL_PRODUCT_DEFECT_SPAN, (key,))))[0]
    r = rows[0] if rows else None
    try:
        n = int(r["n"]) if r is not None and r["n"] is not None else 0
    except (TypeError, ValueError):
        raise DwUnavailable("count loi thanh pham khong doc duoc") from None
    val = {"first": r["first_date"] if r is not None else None, "count": n}
    _span_cache.pop(key, None)
    while len(_span_cache) >= PERIOD_CACHE_MAX:
        _span_cache.pop(next(iter(_span_cache)))
    _span_cache[key] = (time.monotonic(), val)
    return val


def _snapshot(comment: Any) -> str:
    m = re.search(r"_(\d{4})(\d{2})(\d{2})$", str(comment or ""))
    return "%s/%s" % (m.group(3), m.group(2)) if m else ""


async def stock_month(factory: str, month: str) -> Dict[str, Any]:
    """Ton cuoi ky (closing_qty) theo (vat tu, scope, don vi) cua ky da dong, kem ngay ban sao kho.

    Tra {"rows": [{material_code, material_name, scope, unit, closing_qty}], "snapshot": "dd/mm" hoac ""}.
    Ngay ban sao doc chung ket noi; khong co comment thi "" (so van dung, chi thieu ngay)."""
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    rows, snap = await _run((SQL_STOCK_MONTH, (str(factory), str(month))), (SQL_SNAPSHOT, (schema,)))
    out = []
    for r in rows:
        qty = _finite(r, "closing_qty", "closing_qty")
        out.append({"material_code": str(r["material_code"] or ""), "material_name": str(r["material_name"] or ""),
                    "scope": str(r["scope"] or ""), "unit": str(r["unit"] or ""), "closing_qty": qty})
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}


async def stock_period(factory: str, month: str) -> Dict[str, Any]:
    """B09c2b1: nhap/xuat/ton theo vat tu cua ky INVENTORY da dong (core.fact_stock_period), kem ngay ban sao kho.

    Tra {"rows": [{material_code, material_name, <10 cot STOCK_PERIOD_NUM: float>, start_known: bool}],
    "snapshot": "dd/mm" hoac ""}. numeric -> float o day de lop tren khong cham Decimal."""
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    rows, snap = await _run((SQL_STOCK_PERIOD, (str(factory), str(month))), (SQL_SNAPSHOT, (schema,)))
    out = []
    for r in rows:
        rec: Dict[str, Any] = {"material_code": str(r["material_code"] or ""),
                               "material_name": str(r["material_name"] or "")}
        for c in STOCK_PERIOD_NUM:
            rec[c] = _finite(r, c, c)
        # NULL = khong biet -> coi nhu khong co ton dau ky (an toan: cau tra loi se canh bao thay vi im lang)
        rec["start_known"] = r["start_known"] is True
        out.append(rec)
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}


# ------------------------------------------------------------------ B09d1: thang lich da dong
def _snapshot_date(comment: Any) -> Optional[date]:
    """Ngay ban sao (date) tu comment schema 'raw_*_YYYYMMDD'; khong co / ngay hong -> None (coi nhu khong biet)."""
    m = re.search(r"_(\d{4})(\d{2})(\d{2})$", str(comment or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def month_closed(month: str, now_vn: datetime, snap: Optional[date]) -> bool:
    """Thang lich M da dong (gio VN qua het M VA ban sao >= ngay 1 thang M+1) — luat o gio_vn.thang_dong (B64-8).
    Giu ten cu: cac module doc kho / data_freshness van goi qua dw_reader."""
    return gio_vn.thang_dong(month, now_vn, snap)


def months_between(frm: date, to: date) -> List[str]:
    """Moi thang 'YYYY-MM' ma khoang [frm, to] cham toi (ca hai dau)."""
    out = []
    y, m = frm.year, frm.month
    while (y, m) <= (to.year, to.month):
        out.append("%04d-%02d" % (y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


async def snapshot_date(factory: str) -> Optional[date]:
    """Ngay ban sao cua nha may (ma goc) doc tu COMMENT schema; ma la / khong comment -> None."""
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    if not schema:
        return None
    snap = (await _run((SQL_SNAPSHOT, (schema,))))[0]
    return _snapshot_date(snap[0][0] if snap else "")


async def calendar_month_closed(factory: str, month: str, now_vn: Optional[datetime] = None) -> bool:
    """Thang lich `month` ('YYYY-MM') cua nha may (ma goc) da dong chua — xem month_closed."""
    return month_closed(month, now_vn or gio_vn.bay_gio(), await snapshot_date(factory))


async def calendar_range_closed(factory: str, frm: date, to: date,
                                now_vn: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """Khoang ngay lich [frm, to] doc kho duoc khong: MOI thang trong khoang da dong (mot lan doc ngay ban sao).
    Vat sang thang mo -> None: ca khoang di API, khong ghep kho + API trong mot cau tra loi.
    Tra {start_vn, end_vn (date), months, snapshot 'dd/mm'} — cung khoa start_vn/end_vn voi ky INVENTORY de
    supply_service._read_dw dung chung."""
    if not isinstance(frm, date) or not isinstance(to, date) or frm > to:
        return None
    snap = await snapshot_date(factory)
    now = now_vn or gio_vn.bay_gio()
    months = months_between(frm, to)
    if not all(month_closed(m, now, snap) for m in months):
        return None
    return {"start_vn": frm, "end_vn": to, "months": months,
            "snapshot": "%02d/%02d" % (snap.day, snap.month) if snap else ""}


async def warehouse_day_marker(factory: str, table: str = "defect") -> Optional[date]:
    """Last calendar day (Vietnam date) the warehouse is known to cover for one fact table.

    Priority (GS E537), first available marker wins; MAX(day) is only a fallback:
      1. Snapshot date (schema comment 'raw_*_YYYYMMDD'): the dump taken on that date holds
         data through the end of the previous day, so the marker is snapshot minus one day
         (the same rule gio_vn.thang_dong uses: a month is closed only when the snapshot
         reaches the 1st of the next month).
      2. Build cutoff comment on the per-factory fact_scan_all_process table (same pattern
         as raw_serials/scan_all_serials): max(thoi_gian_vn) at load time; the marker is its
         Vietnam calendar date.
      3. MAX(day) of the fact table for `table` ('defect' -> facts_daily_defect, product +
         MANUAL, the same rows defect_range reads; 'defect_station' -> fact_defect, product;
         'po' -> facts_daily_po plan_date). Used only when no build marker exists: a month
         ending on a Sunday/holiday with no rows then reads as missing, which is safe (the
         caller falls back to the API) but slow.
    An unreadable marker (DwUnavailable) is unknown coverage, not proof of coverage: None,
    never cached. A computed result is cached for one hour per (factory, table); the
    warehouse is rebuilt at most nightly. Unknown table is a caller error (ValueError).
    """
    key = (str(factory), str(table))
    hit = _day_marker_cache.get(key)
    if hit and time.monotonic() - hit[0] < SPAN_CACHE_S:
        return hit[1]
    sql = _DAY_MAX_SQL.get(str(table))
    if sql is None:
        raise ValueError("warehouse_day_marker_unknown_table")
    try:
        snap = await snapshot_date(factory)
    except DwUnavailable:
        return None
    if snap is not None:
        marker: Optional[date] = snap - timedelta(days=1)
    else:
        try:
            rows = (await _run((SQL_DAY_CUTOFF, (str(factory),))))[0]
        except DwUnavailable:
            return None
        cutoff = _parse_cutoff(rows[0]["cutoff"]) if rows else None
        if cutoff is not None:
            marker = cutoff.astimezone(VN_TZ).date()
        else:
            try:
                rows = (await _run((sql, (str(factory),))))[0]
            except DwUnavailable:
                return None
            value = rows[0]["max_day"] if rows else None
            if isinstance(value, datetime):
                marker = value.date()
            elif isinstance(value, date):
                marker = value
            else:
                marker = None
    _day_marker_cache.pop(key, None)
    while len(_day_marker_cache) >= PERIOD_CACHE_MAX:
        _day_marker_cache.pop(next(iter(_day_marker_cache)))
    _day_marker_cache[key] = (time.monotonic(), marker)
    return marker


# ------------------------------------------------------------------ 4.5 G2: shift calendar + shift-frame filter
def _as_shift_timestamp(value: Any) -> Optional[datetime]:
    """Parse a timestamp value to a naive local datetime, or None. Aware
    values are stripped of tzinfo, the same rule shift_frame uses, so a
    frame and a fact row are compared on one axis."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value
    if isinstance(value, date):
        return datetime.combine(value, time(0, 0))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
        except ValueError:
            return None
        return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed
    return None


def rows_in_shift_frame(rows: Any, frame: Any, timestamp_key: str = "timestamp") -> List[Any]:
    """Keep only the rows whose timestamp falls in the half-open frame
    [start, end) returned by shift_frame.resolve_shift_frame.

    A row without a parseable timestamp is skipped, never guessed into
    the frame; input order is preserved and rows are not mutated. A
    frame that is not resolved (status other than "ok", missing or
    inverted bounds) raises ValueError instead of silently returning
    an empty, whole-day, or partial set of numbers."""
    if not isinstance(frame, dict) or frame.get("status") != "ok":
        raise ValueError("shift_frame_not_resolved")
    start = _as_shift_timestamp(frame.get("start"))
    end = _as_shift_timestamp(frame.get("end"))
    if start is None or end is None or end <= start:
        raise ValueError("shift_frame_bad_bounds")
    kept: List[Any] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        moment = _as_shift_timestamp(row.get(timestamp_key))
        if moment is not None and start <= moment < end:
            kept.append(row)
    return kept


async def shift_calendar(factory: str, line_id: Any, work_date: date) -> List[Dict[str, Any]]:
    """Shift-calendar rows for one (factory, line, work date).

    Returns rows with the column names shift_frame expects
    (factory_code, line_id, process_id, date, shift, fixed_start_at,
    fixed_end_at, fixed_is_valid, is_valid, excluded), in the SQL
    order (shift, then segment start). Invalid or excluded segments
    are kept: the resolver filters them. Bad keys raise DwUnavailable
    before any warehouse connection is taken, like other readers here."""
    factory_code = str(factory or "").strip()
    if not factory_code:
        raise DwUnavailable("shift_calendar_bad_factory")
    if isinstance(line_id, bool):
        raise DwUnavailable("shift_calendar_bad_line_id")
    if isinstance(line_id, int):
        line = line_id
    elif isinstance(line_id, str) and re.fullmatch(r"-?\d+", line_id.strip()):
        line = int(line_id.strip())
    else:
        raise DwUnavailable("shift_calendar_bad_line_id")
    if not isinstance(work_date, date) or isinstance(work_date, datetime):
        raise DwUnavailable("shift_calendar_bad_work_date")
    rows = (await _run((SQL_SHIFT_CALENDAR, (factory_code, line, work_date))))[0]
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({"factory_code": str(r["factory"] or ""), "line_id": r["line_id"],
                    "process_id": r["process_id"], "date": _iso(r["date"]),
                    "shift": str(r["shift"] or ""), "fixed_start_at": r["fixed_start_at"],
                    "fixed_end_at": r["fixed_end_at"], "fixed_is_valid": r["fixed_is_valid"],
                    "is_valid": r["is_valid"], "excluded": r["excluded"]})
    return out


async def defect_range(factory: str, frm: date, to: date) -> Dict[str, Any]:
    """B09d1: loi thanh pham MANUAL trong [frm, to] (ngay lich) tu facts_daily_defect, kem ngay ban sao.

    Tra {"rows": [{date 'YYYY-MM-DD', line_code, model_code, symptom_code, symptom_name, qty: float}],
    "snapshot": "dd/mm" hoac ""}. So khong doc duoc / NaN / Infinity -> DwUnavailable (nguoi goi ve API)."""
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    rows, snap = await _run((SQL_DEFECT_RANGE, (str(factory), frm, to)), (SQL_SNAPSHOT, (schema,)))
    out = []
    for r in rows:
        qty = _finite(r, "qty", "qty loi")
        d = r["date"]
        out.append({"date": d.isoformat() if isinstance(d, (date, datetime)) else str(d or ""),
                    "line_code": str(r["line_code"] or ""), "model_code": str(r["model_code"] or ""),
                    "symptom_code": str(r["symptom_code"] or ""), "symptom_name": str(r["symptom_name"] or ""),
                    "qty": qty})
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}


async def defects_by_station(factory: str, workstation_codes: Any, frm: date, to: date) -> Dict[str, Any]:
    """E46/E47 (M2): loi thanh pham (level 'product') theo tram trong [frm, to].

    Tra {"rows": [{date, workstation_code, process_code, line_code, qty}], "snapshot"}.
    A machine is resolved up to its parent station by the caller (the shared
    KG resolver), so this reader takes station codes only. An empty code list
    is a caller error (ValueError); unreadable numbers are DwUnavailable.
    """
    if isinstance(workstation_codes, (str, bytes)):
        raise ValueError("defects_by_station_bad_workstation_codes")
    codes = [str(code) for code in workstation_codes]
    if not codes:
        raise ValueError("defects_by_station_no_workstation_codes")
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    rows, snap = await _run((SQL_DEFECT_BY_STATION, (str(factory), codes, frm, to)), (SQL_SNAPSHOT, (schema,)))
    out = []
    for r in rows:
        d = r["date"]
        out.append({"date": d.isoformat() if isinstance(d, (date, datetime)) else str(d or ""),
                    "workstation_code": str(r["workstation_code"] or ""),
                    "process_code": str(r["process_code"] or ""), "line_code": str(r["line_code"] or ""),
                    "qty": _finite(r, "qty", "qty loi")})
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}


# ------------------------------------------------------------------ B11b1: hoi sau (nghi pham xep hang)
# hoi_sau.phan_tich la ham dong bo nhan run(sql, params) -> chay trong thread, moi cau nho vong lap chinh fetch tren
# CHUNG mot ket noi (asyncpg khong dung duoc tu thread khac). Chi chay SQL do hoi_sau sinh: 4 cau hang so + cau bang
# chung (walk nhung id nut / ngay da kiem, nen khong hang so) — kiem tien to + duoi co dinh, cam ';'.
HOI_SAU_SQL = frozenset((hs.sql_cham_diem("loi"), hs.sql_cham_diem("dung"), hs.sql_lich(), hs.sql_model_nut()))
HOI_SAU_BANG_CHUNG_DAU = "WITH wk1 AS (SELECT k FROM ((WITH RECURSIVE w(t, i, d) AS (SELECT "
_mau_d = date(2000, 1, 1)
# Duoi cau bang chung (sau walk) khong phu thuoc nut dau / ngay -> cat tu mot cau mau
HOI_SAU_BANG_CHUNG_DUOI = hs.sql_bang_chung("FAC01", [("line", 1)], _mau_d, _mau_d)[
    len("WITH wk1 AS (") + len(hs.sql_walk("FAC01", [("line", 1)], _mau_d, _mau_d, toi_da=hs.WALK_NUT_TOI_DA + 1)):]
# Thread cho ket qua tu vong lap lau hon wait_for cua cau mot chut: wait_for bao qua gio truoc, day chi la luoi an
# toan de thread khong treo mai khi vong lap da dung (vd test asyncio.run ket thuc giua chung)
HOI_SAU_CHO_THREAD_S = COMMAND_TIMEOUT_S + 2


class DwLineKhongRo(DwUnavailable):
    """line_code khong ra dung 1 nut line trong kg_node (0 hoac >= 2 id) — khong doan, tra danh sach cho nguoi goi."""

    def __init__(self, factory: str, line_code: str, ids: List[int]):
        self.ids = list(ids)
        super().__init__("line_code %r (%s): %d nut line trong kg_node %s"
                         % (line_code, factory, len(self.ids), self.ids))


def _sql_hoi_sau_ok(sql: Any) -> bool:
    if not isinstance(sql, str) or ";" in sql:
        return False
    if sql in HOI_SAU_SQL:
        return True
    return sql.startswith(HOI_SAU_BANG_CHUNG_DAU) and sql.endswith(HOI_SAU_BANG_CHUNG_DUOI)


def _ma_ok(v: Any) -> bool:
    return (isinstance(v, str) and 1 <= len(v) <= hs.MODEL_DAI_TOI_DA
            and not any(unicodedata.category(c) in ("Cc", "Cs") for c in v))


async def hoi_sau(factory_goc: str, chi_so: str, line_code: str, model: Optional[str], d0: date,
                  d1: date) -> Dict[str, Any]:
    """Nghi pham xep hang (hoi_sau.phan_tich) cua (nha may ma goc, 'loi'|'dung', line_code, model|None, [d0, d1])
    tren mot ket noi sun_reader. Tra dict cua phan_tich + line_code. Moi loi (dau vao, kho, qua gio) -> DwUnavailable;
    line_code ra 0 / >= 2 nut line -> DwLineKhongRo (con cua DwUnavailable, kem .ids)."""
    # Kiem dau vao truoc khi chiem luot ket noi; line_id 0 chi de qua kiem (id that doc tu kg_node ben duoi)
    try:
        hs.kiem(factory_goc, chi_so, 0, model, d0, d1)
    except hs.HoiSauError as e:
        raise DwUnavailable("dau vao hoi_sau: %s" % _scrub(str(e))) from None
    if not _ma_ok(line_code):
        raise DwUnavailable("dau vao hoi_sau: line_code la: %r" % (line_code,))
    loop = asyncio.get_running_loop()
    dong = threading.Event()
    cho: set = set()
    khoa = threading.Lock()

    def run(sql: str, params: List[Any]) -> List[Tuple[Any, ...]]:
        # Chay trong thread cua to_thread
        if not _sql_hoi_sau_ok(sql):
            raise DwUnavailable("cau SQL khong do hoi_sau sinh")

        async def _fetch():
            # Huy fut truoc khi vong lap kip tao task thi asyncio van chay buoc dau cua task roi moi huy (cancel di
            # qua call_soon_threadsafe, xep SAU buoc dau) -> kiem lai dong de cau khong ra toi ket noi dang dong
            if dong.is_set():
                raise DwUnavailable("ket noi hoi_sau da dong")
            return await asyncio.wait_for(conn.fetch(sql, *params), COMMAND_TIMEOUT_S + 1)

        # B11b1v3: kiem dong + gui cau + ghi vao cho trong CUNG mot khoa. Tach ra thi co ke: thread qua kiem dong, vong
        # lap dong (set + huy cho dang rong), roi thread moi gui cau -> cau chay tren ket noi dang/da dong, khong ai
        # huy. Ben dong set co TRUOC khi lay khoa, nen hoac cau da nam trong cho (bi huy), hoac thread thay dong.
        with khoa:
            if dong.is_set():
                raise DwUnavailable("ket noi hoi_sau da dong")
            fut = asyncio.run_coroutine_threadsafe(_fetch(), loop)
            cho.add(fut)
        try:
            return [tuple(r) for r in fut.result(HOI_SAU_CHO_THREAD_S)]
        except TimeoutError:
            fut.cancel()
            raise
        finally:
            with khoa:
                cho.discard(fut)

    async with _ket_noi() as conn:
        try:
            rows = await asyncio.wait_for(conn.fetch(hs.sql_line_nut(), factory_goc, line_code),
                                          COMMAND_TIMEOUT_S + 1)
            ids = sorted({int(r[0]) for r in rows})
            if len(ids) != 1:
                raise DwLineKhongRo(factory_goc, line_code, ids)
            out = await asyncio.to_thread(hs.phan_tich, factory_goc, chi_so, ids[0], model, d0, d1, run)
        finally:
            # Bi huy / loi: thread co the con cho mot cau -> huy cau do va chan cau moi truoc khi dong ket noi
            dong.set()
            with khoa:
                for f in list(cho):
                    f.cancel()
    out["line_code"] = line_code
    return out


# ------------------------------------------------------------------ B10b-2c: truy vet (nhan / lo)
# Cung khuon hoi_sau: tv.nguoc / tv.xuoi la ham dong bo nhan run(sql, params) -> chay trong thread, moi cau nho vong
# lap chinh fetch tren CHUNG mot ket noi. Moi cau truy_vet sinh deu la hang so (schema core co dinh, tran / id / ma
# di qua $n) -> danh sach trang khop NGUYEN VAN; cau khac (ke ca cung tien to) bi chan.
TRUY_VET_SQL = frozenset((
    tv.sql_tim_nhan("code"), tv.sql_tim_nhan("lot_no"), tv.sql_po_cua_nhan_sp(), tv.sql_po_cua_nhan_vt(),
    tv.sql_po_info(), tv.sql_po_dm(), tv.sql_nhan_vt_cua_po(), tv.sql_vat_tu_cua_po(), tv.sql_ncc_cua_vat_tu(),
    tv.sql_nhan_sp_cua_po()))
TRUY_VET_CHIEU = {("nguoc", "label_no"), ("xuoi", "label_no"), ("xuoi", "lot_no"), ("serial", "serial_no")}

# KHOAN-412 (7.5): the serial production-chain path has its OWN SQL whitelist, built only
# from app/dw/truy_vet_serial's SQL builders; the label/lot whitelist above stays untouched.
TRUY_VET_SERIAL_SQL = frozenset((
    tvse.sql_scans(), tvse.sql_po_core(), tvse.sql_equipment(), tvse.sql_calendar(),
    tvse.sql_workforce(), tvse.sql_po_count()))

# KHOAN-76 V4 (7.6): the same-lot path has its OWN SQL whitelist, built only
# from app/dw/truy_vet_lot's SQL builders; the serial-chain whitelist above stays untouched.
TRUY_VET_SAME_LOT_SQL = frozenset((
    tvlot.sql_lot_of(), tvlot.sql_serials_in_lot(), tvlot.sql_count_serials_in_lot()))


def _sql_truy_vet_ok(sql: Any) -> bool:
    return isinstance(sql, str) and ";" not in sql and sql in TRUY_VET_SQL


async def truy_vet(factory_goc: str, chieu: str, ma: str, ten: str = "label_no",
                   tran: int = tv.TRAN_MAC_DINH) -> Dict[str, Any]:
    """Ket qua tv.nguoc ('nguoc', label_no) / tv.xuoi ('xuoi', label_no | lot_no) cua (nha may ma goc, ma) tren mot
    ket noi sun_reader. Moi loi (dau vao, kho, qua gio, cau SQL ngoai danh sach) -> DwUnavailable."""
    if (chieu, ten) not in TRUY_VET_CHIEU:
        raise DwUnavailable("dau vao truy_vet: chieu / ten la: %r %r" % (chieu, ten))
    # Kiem dau vao truoc khi chiem luot ket noi (ma hong khong ton mot ket noi kho)
    try:
        tv.kiem(factory_goc, ma, ten, tran)
    except tv.TruyVetError as e:
        raise DwUnavailable("dau vao truy_vet: %s" % _scrub(str(e))) from None
    loop = asyncio.get_running_loop()
    dong = threading.Event()
    cho: set = set()
    khoa = threading.Lock()

    def run(sql: str, params: List[Any]) -> List[Tuple[Any, ...]]:
        if not _sql_truy_vet_ok(sql):
            raise DwUnavailable("cau SQL khong do truy_vet sinh")

        async def _fetch():
            if dong.is_set():
                raise DwUnavailable("ket noi truy_vet da dong")
            return await asyncio.wait_for(conn.fetch(sql, *params), COMMAND_TIMEOUT_S + 1)

        # Kiem dong + gui cau + ghi vao cho trong CUNG mot khoa (ly do: xem hoi_sau, B11b1v3)
        with khoa:
            if dong.is_set():
                raise DwUnavailable("ket noi truy_vet da dong")
            fut = asyncio.run_coroutine_threadsafe(_fetch(), loop)
            cho.add(fut)
        try:
            return [tuple(r) for r in fut.result(HOI_SAU_CHO_THREAD_S)]
        except TimeoutError:
            fut.cancel()
            raise
        finally:
            with khoa:
                cho.discard(fut)

    def _chay():
        if chieu == "nguoc":
            return tv.nguoc(factory_goc, ma, run, tran)
        if ten == "lot_no":
            return tv.xuoi(factory_goc, run, lot_no=ma, tran=tran)
        return tv.xuoi(factory_goc, run, label_no=ma, tran=tran)

    async with _ket_noi() as conn:
        try:
            out = await asyncio.to_thread(_chay)
        except tv.TruyVetError as e:
            raise DwUnavailable("truy_vet: %s" % _scrub(str(e))) from None
        finally:
            dong.set()
            with khoa:
                for f in list(cho):
                    f.cancel()
    return out


def _serial_trace_sql_ok(sql: Any) -> bool:
    return isinstance(sql, str) and ";" not in sql and sql in TRUY_VET_SERIAL_SQL


async def truy_vet_serial(factory_goc: str, ma: str) -> Dict[str, Any]:
    """KHOAN-412 (7.5): the production chain of one serial (app/dw/truy_vet_serial.serial_chain) on one
    sun_reader connection, under the serial path's own SQL whitelist. Any failure (bad input,
    warehouse, timeout, SQL outside the whitelist) -> DwUnavailable."""
    try:
        tv.kiem(factory_goc, ma, "serial_no")
    except tv.TruyVetError as e:
        raise DwUnavailable("truy_vet_serial input: %s" % _scrub(str(e))) from None
    loop = asyncio.get_running_loop()
    closed = threading.Event()
    pending: set = set()
    lock = threading.Lock()

    def run(sql: str, params: List[Any]) -> List[Tuple[Any, ...]]:
        if not _serial_trace_sql_ok(sql):
            raise DwUnavailable("SQL not built by truy_vet_serial")

        async def _fetch():
            if closed.is_set():
                raise DwUnavailable("truy_vet_serial connection closed")
            return await asyncio.wait_for(conn.fetch(sql, *params), COMMAND_TIMEOUT_S + 1)

        with lock:
            if closed.is_set():
                raise DwUnavailable("truy_vet_serial connection closed")
            fut = asyncio.run_coroutine_threadsafe(_fetch(), loop)
            pending.add(fut)
        try:
            return [tuple(r) for r in fut.result(HOI_SAU_CHO_THREAD_S)]
        except TimeoutError:
            fut.cancel()
            raise
        finally:
            with lock:
                pending.discard(fut)

    # E722: read the Factory Configuration day start once for the trace
    # (law C), through the same MES service the rest of the app uses. This
    # reader has no service or token of its own: any failure to obtain one
    # (or to read the configuration) leaves day_start as None, which is
    # the old behaviour, and no new MES call path is added beyond
    # dem_serial_service.factory_day_start itself.
    _day_start_tv = None
    from app.adapters import auth_plan as _auth_plan_tv
    try:
        from app.adapters import dem_serial_service as _dss_tv
        from app.adapters.oee_service import get_oee_service as _get_svc_tv

        _day_start_tv = await _dss_tv.factory_day_start(_get_svc_tv(), factory_goc)
    except _auth_plan_tv.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
        raise
    except Exception:  # noqa: BLE001 - auxiliary config read: failure keeps the old behaviour
        _day_start_tv = None
    async with _ket_noi() as conn:
        try:
            out = await asyncio.to_thread(tvse.serial_chain, factory_goc, run, ma, day_start=_day_start_tv)
        except (tv.TruyVetError, tvse.TruyVetSerialError) as e:
            raise DwUnavailable("truy_vet_serial: %s" % _scrub(str(e))) from None
        finally:
            closed.set()
            with lock:
                for f in list(pending):
                    f.cancel()
    return out


def _same_lot_sql_ok(sql: Any) -> bool:
    return isinstance(sql, str) and ";" not in sql and sql in TRUY_VET_SAME_LOT_SQL


def _same_lot(factory_goc: str, run: Any, ma: str, limit: int = tvlot.DEFAULT_LIMIT) -> Dict[str, Any]:
    """One serial -> the serials of its lot (sync, over the caller's run). No lot
    row at all means the serial has no product label in this factory ('not_found');
    a row with an empty lot means the serial has no lot ('no_lot'); a malformed lot
    is reported, never parsed ('malformed'). 'ok' carries the real total alongside
    the (possibly limit-cut) serial list."""
    rec = tvlot.lot_of(factory_goc, run, ma)
    if rec is None:
        return {"status": "not_found", "factory": factory_goc, "serial_no": ma}
    if not rec.get("lot_no"):
        return {"status": "no_lot", "factory": factory_goc, "serial_no": ma, "lot": rec}
    if not rec.get("well_formed"):
        return {"status": "malformed", "factory": factory_goc, "serial_no": ma, "lot": rec}
    model = rec.get("model_code")
    if not model:
        return {"status": "no_lot", "factory": factory_goc, "serial_no": ma, "lot": rec}
    data = tvlot.serials_in_lot(factory_goc, run, rec["lot_no"], model, limit)
    total = tvlot.count_serials_in_lot(factory_goc, run, rec["lot_no"], model)
    return {"status": "ok", "factory": factory_goc, "serial_no": ma, "lot": rec,
            "total": total, "serials": data["serials"], "notes": data["notes"],
            "limit": data["limit"], "count": data["count"]}


async def truy_vet_same_lot(factory_goc: str, ma: str, limit: int = tvlot.DEFAULT_LIMIT) -> Dict[str, Any]:
    """KHOAN-76 V4 (7.6): the serials of one serial's lot (app/dw/truy_vet_lot.lot_of
    -> serials_in_lot + count_serials_in_lot) on one sun_reader connection, under
    the same-lot path's own SQL whitelist, same connection / timeout / failure
    shape as truy_vet_serial (4.12). Any failure (bad input, warehouse, timeout,
    SQL outside the whitelist) -> DwUnavailable."""
    try:
        tv.kiem(factory_goc, ma, "serial_no")
    except tv.TruyVetError as e:
        raise DwUnavailable("truy_vet_same_lot input: %s" % _scrub(str(e))) from None
    loop = asyncio.get_running_loop()
    closed = threading.Event()
    pending: set = set()
    lock = threading.Lock()

    def run(sql: str, params: List[Any]) -> List[Tuple[Any, ...]]:
        if not _same_lot_sql_ok(sql):
            raise DwUnavailable("SQL not built by truy_vet_lot")

        async def _fetch():
            if closed.is_set():
                raise DwUnavailable("truy_vet_same_lot connection closed")
            return await asyncio.wait_for(conn.fetch(sql, *params), COMMAND_TIMEOUT_S + 1)

        with lock:
            if closed.is_set():
                raise DwUnavailable("truy_vet_same_lot connection closed")
            fut = asyncio.run_coroutine_threadsafe(_fetch(), loop)
            pending.add(fut)
        try:
            return [tuple(r) for r in fut.result(HOI_SAU_CHO_THREAD_S)]
        except TimeoutError:
            fut.cancel()
            raise
        finally:
            with lock:
                pending.discard(fut)

    async with _ket_noi() as conn:
        try:
            out = await asyncio.to_thread(_same_lot, factory_goc, run, ma, limit)
        except (tv.TruyVetError, tvse.TruyVetSerialError, tvlot.LotError) as e:
            raise DwUnavailable("truy_vet_same_lot: %s" % _scrub(str(e))) from None
        finally:
            closed.set()
            with lock:
                for f in list(pending):
                    f.cancel()
    return out


def _finite(r: Any, col: str, what: str) -> float:
    """So cot `col` cua dong kho; None -> 0. Khong doc duoc / NaN / Infinity -> DwUnavailable (nguoi goi ve API)."""
    try:
        v = float(r[col]) if r[col] is not None else 0.0
    except (TypeError, ValueError):
        raise DwUnavailable("%s khong doc duoc" % what) from None
    if not math.isfinite(v):
        raise DwUnavailable("%s khong huu han" % what)
    return v


async def po_range(factory: str, frm: date, to: date) -> Dict[str, Any]:
    """B09d2: lenh SX co plan_date trong [frm, to] (ngay lich) tu facts_daily_po, kem ngay ban sao.

    Tra {"rows": [{plan_date 'YYYY-MM-DD', line_code, model_code, po_count, plan_qty, actual_qty, defect_qty, tact_sum,
    tact_po_count: float}], "snapshot": "dd/mm" hoac ""}. Bat ky so nao khong doc duoc / NaN / Infinity -> DwUnavailable
    (ca cau ve API, khong tra nua so kho). B09d4b: tact_sum / tact_po_count NULL / am / mau > po_count / tu > 0 ma mau 0
    -> kho hong -> DwUnavailable; kho chua dung lai B09d4b (thieu cot) -> DwUnavailable kem log rieng."""
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    try:
        rows, snap = await _run((SQL_PO_RANGE, (str(factory), frm, to)), (SQL_SNAPSHOT, (schema,)))
    except DwUnavailable as e:
        if "UndefinedColumn" in str(e) or "tact_sum" in str(e) or "tact_po_count" in str(e):
            # Job dem chua dung lai bang sau B09d4b: cham mot nhip, khong phai loi ket noi
            logger.warning("[DW] lenh SX %s: kho chua dung lai B09d4b (thieu tact_sum / tact_po_count) -> duong API",
                           factory)
        raise
    out = []
    for r in rows:
        rec = {col: _finite(r, col, col) for col in ("po_count", "plan_qty", "actual_qty", "defect_qty")}
        for col in ("tact_sum", "tact_po_count"):
            # Bang dung luon coalesce 0 / count -> NULL hay am la kho hong, khong doan thanh 0
            if r[col] is None:
                raise DwUnavailable("%s NULL" % col)
            v = _finite(r, col, col)
            if v < 0:
                raise DwUnavailable("%s am" % col)
            rec[col] = v
        if rec["tact_po_count"] > rec["po_count"] or (rec["tact_sum"] > 0 and rec["tact_po_count"] == 0):
            raise DwUnavailable("tact_po_count khong khop po_count / tact_sum")
        d = r["plan_date"]
        rec["plan_date"] = d.isoformat() if isinstance(d, (date, datetime)) else str(d or "")
        rec["line_code"] = str(r["line_code"] or "")
        rec["model_code"] = str(r["model_code"] or "")
        out.append(rec)
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}


def _iso(d: Any) -> str:
    return d.isoformat() if isinstance(d, (date, datetime)) else str(d or "")


async def loss_range(factory: str, scope: str, frm: date, to: date) -> Dict[str, Any]:
    """B09d3: dung may (scope 'machine') hoac dung line ('production') trong [frm, to] tu facts_daily_loss, kem lich
    lam viec hop le cung khoang va ngay ban sao — mot ket noi.

    Tra {"rows": [{date, line_code, workstation_code, equipment_code, equipment_name, process_code, productive: bool,
    count: int, minutes: float}], "cal": [{process_code, line_code, date, shift, minutes}], "bad_rows", "bad_minutes",
    "cal_bad", "snapshot"}. Nhom chi co dong khong hop le khong vao "rows" (chi vao bad_*). So khong doc duoc / NaN /
    Infinity / phut hop le am (is_valid sai -> kho hong) -> DwUnavailable: ca cau ve API, khong tra nua so kho."""
    if scope not in LOSS_SCOPES:
        raise DwUnavailable("scope dung khong hop le: %r" % (scope,))
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    rows, cal, snap = await _run((SQL_LOSS_RANGE, (str(factory), frm, to, scope)),
                                 (SQL_LOSS_CAL, (str(factory), frm, to)), (SQL_SNAPSHOT, (schema,)))
    out: List[Dict[str, Any]] = []
    bad_rows, bad_minutes = 0, 0.0
    for r in rows:
        n = _finite(r, "rows", "so doan dung")
        m = _finite(r, "minutes", "phut dung")
        bad_rows += int(_finite(r, "bad_rows", "so doan dung khong hop le"))
        bad_minutes += _finite(r, "bad_minutes", "phut dung khong hop le")
        if n <= 0:
            continue
        if r["minutes"] is None:
            # Co doan hop le ma khong co phut: "khong doc duoc", khong phai 0 phut
            raise DwUnavailable("phut dung hop le NULL")
        if m < 0:
            # Dong hop le ma tong phut am: luat is_valid khong duoc ap -> khong tin so kho
            raise DwUnavailable("phut dung hop le am")
        out.append({"date": _iso(r["date"]), "line_code": str(r["line_code"] or ""),
                    "workstation_code": str(r["workstation_code"] or ""),
                    "equipment_code": str(r["equipment_code"] or ""),
                    "equipment_name": str(r["equipment_name"] or ""), "process_code": str(r["process_code"] or ""),
                    "productive": str(r["productivity"] or "").strip().upper() == "Y",
                    "count": int(n), "minutes": m})
    cal_out: List[Dict[str, Any]] = []
    cal_bad = 0
    for r in cal:
        cal_bad += int(_finite(r, "bad_rows", "so doan lich khong hop le"))
        if r["minutes"] is None:
            continue  # moi doan cua khoa deu khong hop le -> khong co gio lam, khong tao khoa 0 phut
        m = _finite(r, "minutes", "phut lich")
        if m < 0:
            # Mau so phai bi chan dung nhu tu so (phut dung am o tren): lich am lam availability > 100 %
            raise DwUnavailable("phut lich hop le am")
        cal_out.append({"process_code": str(r["process_code"] or ""), "line_code": str(r["line_code"] or ""),
                        "date": _iso(r["date"]), "shift": str(r["shift"] or ""), "minutes": m})
    return {"rows": out, "cal": cal_out, "bad_rows": bad_rows, "bad_minutes": bad_minutes, "cal_bad": cal_bad,
            "snapshot": _snapshot(snap[0][0] if snap else "")}


async def oee_range(factory: str, frm: date, to: date) -> Dict[str, Any]:
    """B09d4: OEE line x ngay trong [frm, to] (ngay lich) tu facts_daily_line_oee, kem ngay ban sao — mot ket noi.

    Tra {"rows": [{date, line_code, work_minutes: float | None, line_loss_minutes, out_qty, defect_qty_manual,
    ideal_minutes, no_tact_qty: float}], "snapshot"}. work_minutes NULL giu None (khong lich != 0 phut). Cot so khac
    NULL (bang dung luon coalesce 0 -> NULL la kho hong), khong doc duoc / NaN / Infinity / am -> DwUnavailable: ca cau
    ve API, khong tra nua so kho. Kho chua dung lai B08b (thieu cot) -> DwUnavailable kem log rieng."""
    schema = SNAPSHOT_SCHEMA.get(str(factory), "")
    try:
        rows, snap = await _run((SQL_OEE_RANGE, (str(factory), frm, to)), (SQL_SNAPSHOT, (schema,)))
    except DwUnavailable as e:
        if "UndefinedColumn" in str(e) or "ideal_minutes" in str(e) or "no_tact_qty" in str(e):
            # Job dem chua dung lai bang sau B08b: cham mot nhip, khong phai loi ket noi
            logger.warning("[DW] OEE %s: kho chua dung lai B08b (thieu ideal_minutes / no_tact_qty) -> duong API",
                           factory)
        raise
    out: List[Dict[str, Any]] = []
    for r in rows:
        rec: Dict[str, Any] = {"date": _iso(r["date"]), "line_code": str(r["line_code"] or "")}
        cols = (("work_minutes",) if r["work_minutes"] is not None else ()) + OEE_NUM_COLS
        for col in cols:
            if r[col] is None:
                raise DwUnavailable("%s NULL" % col)
            v = _finite(r, col, col)
            if v < 0:
                # Phut / san luong am: luat dung kho (is_valid, coalesce) khong duoc ap -> khong tin so kho
                raise DwUnavailable("%s am" % col)
            rec[col] = v
        rec.setdefault("work_minutes", None)
        out.append(rec)
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}


# ------------------------------------------------------------------ KG index (design 4.3 section 3)
CATALOG_TIMEOUT_S = 5
_kg_index_cache: Dict[Tuple[str, str, Tuple[str, ...]], Dict[str, Any]] = {}
_TEN_GOI_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "ten_goi.yaml")


def _kg_node_types_from_b() -> Tuple[str, ...]:
    """KG node types declared in B: every type in B, mapped through B kg.ten_loai_kg."""
    try:
        from app.dw import mo_hinh_mien as _mhm

        b = _mhm.nap_b()
        mapping = (b.get("kg") or {}).get("ten_loai_kg") or {}
        types = sorted({str(mapping.get(loai, loai)) for loai in (b.get("ten_loai") or {})})
    except Exception as e:  # noqa: BLE001 -- B unreadable means the index cannot be built
        raise DwUnavailable("kg node types unavailable") from e
    if not types:
        raise DwUnavailable("kg node types empty")
    return tuple(types)


def _kg_rels_from_b() -> Tuple[str, ...]:
    """Edge rels declared in B: every key of B kg.rel, in sorted order."""
    try:
        from app.dw import mo_hinh_mien as _mhm

        b = _mhm.nap_b()
        rels = (b.get("kg") or {}).get("rel") or {}
        out = sorted({str(rel).strip() for rel in rels if str(rel).strip()})
    except Exception as e:  # noqa: BLE001 -- B unreadable means the index cannot be built
        raise DwUnavailable("kg edge rels unavailable") from e
    if not out:
        raise DwUnavailable("kg edge rels empty")
    return tuple(out)


def _kg_aliases(factory: str, alias_path: Any = None) -> List[Dict[str, Any]]:
    """Checked alias entries for one factory from ten_goi.yaml (read-only)."""
    path = str(alias_path) if alias_path else _TEN_GOI_PATH
    try:
        from app.yaml_chat import YamlChatLoi, nap_chat

        with open(path, encoding="utf-8") as f:
            items = (nap_chat(f) or {}).get("ten_goi") or []
    except YamlChatLoi:
        # BAI58 policy (a): a syntax error or duplicate key in the alias
        # config must fail fast, never fall back to [] + a warning.
        raise
    except Exception as e:  # noqa: BLE001 -- a missing alias file is an addition, never a reason to lose the nodes
        logger.warning("kg aliases unavailable: %s", type(e).__name__)
        return []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if str(it.get("nha_may") or "").strip().upper() != factory:
            continue
        alias = str(it.get("ten_goi") or "").strip()
        code = str(it.get("ma") or "").strip()
        if not alias or not code:
            continue
        out.append({"alias": alias, "code": code, "type_label": str(it.get("loai") or "").strip(),
                    "name": str(it.get("ten_danh_muc") or "").strip(), "factory": factory})
    return out


def _kg_node(row: Any, aliases: Any = ()) -> Dict[str, Any]:
    node_type = str(row["node_type"] or "").strip()
    node_id = row["node_id"]
    if not node_type or isinstance(node_id, bool) or not isinstance(node_id, int):
        raise DwUnavailable("kg node row invalid")
    return {"node_type": node_type, "node_id": node_id, "code": str(row["code"] or ""),
            "name": str(row["name"] or ""), "state": str(row["state"] or ""),
            "aliases": list(aliases)}


def _kg_edge(row: Any, rels: Any = None) -> Dict[str, Any]:
    src_id, dst_id = row["src_id"], row["dst_id"]
    if isinstance(src_id, bool) or isinstance(dst_id, bool) or not isinstance(src_id, int) or not isinstance(dst_id, int):
        raise DwUnavailable("kg edge row invalid")
    rel = str(row["rel"] or "").strip()
    if not rel or (rels is not None and rel not in rels):
        raise DwUnavailable("kg edge rel undeclared")
    return {"src_type": str(row["src_type"] or ""), "src_id": src_id, "rel": rel,
            "dst_type": str(row["dst_type"] or ""), "dst_id": dst_id}


async def kg_index(factory: str, node_types: Any = None, *, alias_path: Any = None) -> Dict[str, Any]:
    """KG index for one factory: {factory, version, nodes, edges}.

    Nodes are (node_type, node_id, code, name, state, aliases) of the node
    types declared in B (or the explicit node_types given); aliases are the
    checked alias entries whose code matches the node, inside the node, and
    there is no separate top-level aliases list. Edges are every rel declared
    in B kg.rel, each edge keeping its rel. The cache key is (factory,
    version, node_types): the version is the full schema comment of the
    factory schema (the raw database name, for example raw_tms_20260918),
    read with the same SQL_SNAPSHOT every other reader uses. When the version
    changes, the index is reloaded; when the comment is empty, nothing is
    cached, so a later build is never hidden behind a stale index. A wider
    node_types request is never served from a narrower cached index.
    Warehouse errors become DwUnavailable, like every other reader here.
    The warehouse switch is checked first, before any cache lookup or
    connection: when reading is switched off this loader never connects,
    never serves a cached index, and every caller falls back instead.
    """
    if not enabled():
        raise DwUnavailable("warehouse reading switched off")
    from app.planner.factory_registry import api_code

    fac = api_code(factory)
    if fac not in SNAPSHOT_SCHEMA:
        raise DwUnavailable("kg index: unknown factory")
    if node_types is None:
        types = _kg_node_types_from_b()
    else:
        types = tuple(sorted({str(t).strip() for t in node_types if str(t).strip()}))
        if not types:
            raise DwUnavailable("kg index: types empty")
    snap = (await _run((SQL_SNAPSHOT, (SNAPSHOT_SCHEMA[fac],))))[0]
    version = str(snap[0][0] if snap else "")
    cache_key = (fac, version, types) if version else None
    if cache_key is not None:
        cached = _kg_index_cache.get(cache_key)
        if cached is not None:
            return cached
    rels = _kg_rels_from_b()
    results = await _run((SQL_KG_NODES, (fac, list(types))),
                         *[(SQL_KG_EDGES, (fac, rel)) for rel in rels])
    node_rows = results[0]
    edge_rows = [row for rows in results[1:] for row in rows]
    aliases_by_code: Dict[str, List[str]] = {}
    for entry in _kg_aliases(fac, alias_path):
        aliases = aliases_by_code.setdefault(entry["code"], [])
        if entry["alias"] not in aliases:
            aliases.append(entry["alias"])
    index = {"factory": fac, "version": version,
             "nodes": [_kg_node(r, aliases_by_code.get(str(r["code"] or ""), [])) for r in node_rows],
             "edges": [_kg_edge(r, rels) for r in edge_rows]}
    if cache_key is not None:
        _kg_index_cache[cache_key] = index
    return index


def _raw_count(row: Any, col: str) -> int:
    """A non-negative integer count from a raw_serials row; anything else is a broken warehouse."""
    try:
        value = row[col]
    except Exception as e:  # noqa: BLE001 -- any unreadable count is unavailability
        raise DwUnavailable("raw_serials_unreadable_%s" % col) from None
    if isinstance(value, bool):
        raise DwUnavailable("raw_serials_unreadable_%s" % col)
    if isinstance(value, int):
        count = value
    elif isinstance(value, float):
        if not math.isfinite(value) or value != int(value):
            raise DwUnavailable("raw_serials_unreadable_%s" % col)
        count = int(value)
    else:
        try:
            count = int(value)
        except (TypeError, ValueError):
            raise DwUnavailable("raw_serials_unreadable_%s" % col) from None
    if count < 0:
        raise DwUnavailable("raw_serials_negative_%s" % col)
    return count


def _parse_cutoff(comment: Any) -> Optional[datetime]:
    """Parse a parent-table comment of the form cutoff=<ISO 8601 timestamp with offset>.

    A missing comment, a comment in any other shape, a timestamp without an
    offset, or an unparsable timestamp all mean cutoff is None: the reader
    never falls back to scanning the view to fill it in.
    """
    if not isinstance(comment, str):
        return None
    match = re.fullmatch(r"cutoff=(\S+)", comment.strip())
    if match is None:
        return None
    try:
        value = datetime.fromisoformat(match.group(1))
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    return value


async def raw_serials(factory: str, equipment_ids: Any, t0: datetime, t1: datetime) -> Dict[str, Any]:
    """Distinct serial counts from the equipment warehouse (source (ii)) for one factory.

    Runs exactly one parameterised query (SQL_RAW_SERIALS) over core.thong_so
    in the half-open window [t0, t1): the total row is the DISTINCT count
    over the whole equipment set, by_equipment holds one DISTINCT count per
    equipment, and unlabeled counts the rows whose serial is NULL or empty
    (they never enter serials). The cutoff is the load-time parent-table
    comment parsed from the same query; None when the comment is missing or
    malformed. The snapshot is the core-schema comment in the same query, in the
    dd/mm form the other readers return, or the raw value when it is
    already in another readable form. Serial values are never logged.

    The warehouse switch is checked first, before any connection, like
    kg_index. An empty equipment list is a caller error (ValueError); an
    unknown factory or any unreadable or negative count is DwUnavailable.
    """
    if not enabled():
        raise DwUnavailable("warehouse_reading_switched_off")
    if isinstance(equipment_ids, (str, bytes)):
        raise ValueError("raw_serials_equipment_ids_must_be_list")
    try:
        ids = list(equipment_ids)
    except TypeError:
        raise ValueError("raw_serials_equipment_ids_must_be_list") from None
    if not ids:
        raise ValueError("raw_serials_no_equipment_ids")
    from app.planner.factory_registry import api_code

    fac = api_code(factory)
    if fac not in EQ_PARENT_SCHEMA:
        raise DwUnavailable("raw_serials_unknown_factory")
    rows = (await _run((SQL_RAW_SERIALS, (fac, ids, t0, t1))))[0]
    total_serials = None
    total_unlabeled = None
    total_cutoff = None
    total_snapshot = None
    by_equipment: Dict[int, int] = {}
    for row in rows:
        try:
            is_total = int(row["is_total"]) == 1
        except (KeyError, TypeError, ValueError):
            raise DwUnavailable("raw_serials_unreadable_is_total") from None
        serials = _raw_count(row, "serials")
        unlabeled = _raw_count(row, "unlabeled")
        if is_total:
            if total_serials is not None:
                raise DwUnavailable("raw_serials_duplicate_total_row")
            total_serials = serials
            total_unlabeled = unlabeled
            try:
                total_cutoff = row["cutoff"]
            except Exception:  # noqa: BLE001 -- a missing comment column reads as no cutoff
                total_cutoff = None
            # No fallback here: a missing snapshot column is a programming
            # error and must surface, while a genuinely empty comment
            # still reads as "" through _snapshot below.
            total_snapshot = row["snapshot"]
        else:
            equipment_id = row["equipment_id"]
            if isinstance(equipment_id, bool) or equipment_id is None:
                raise DwUnavailable("raw_serials_unreadable_equipment_id")
            try:
                equipment_id = int(equipment_id)
            except (TypeError, ValueError):
                raise DwUnavailable("raw_serials_unreadable_equipment_id") from None
            by_equipment[equipment_id] = serials
    if total_serials is None:
        raise DwUnavailable("raw_serials_no_total_row")
    snapshot = _snapshot(total_snapshot)
    if not snapshot and total_snapshot:
        snapshot = str(total_snapshot)
    return {"serials": total_serials, "by_equipment": by_equipment, "unlabeled": total_unlabeled,
            "cutoff": _parse_cutoff(total_cutoff), "snapshot": snapshot}



async def scan_all_serials(factory: str, workstation_codes: Any, t0: datetime, t1: datetime) -> Dict[str, Any]:
    """Distinct serial counts from the all-process scan table (source (i)) for one factory.

    Runs exactly one parameterised query (SQL_SCAN_ALL_SERIALS) over
    core.fact_scan_all_process in the half-open window [t0, t1): serials is the
    DISTINCT serial count over the whole station set for serial rows
    (serial_qty = 1), unlabeled counts serial rows without a label, manual
    rows (serial_qty > 1) are reported separately and never enter serials, and
    dropped_rows counts rows whose quantity is missing or not positive. The
    cutoff is the build-time table comment parsed from the same query; None
    when the comment is missing or malformed. Serial values are never logged.

    The warehouse switch is checked first, before any connection, like
    raw_serials. An empty station list is a caller error (ValueError); an
    unknown factory or any unreadable or negative count is DwUnavailable.
    """
    if not enabled():
        raise DwUnavailable("scan_all_serials_warehouse_off")
    if isinstance(workstation_codes, (str, bytes)):
        raise ValueError("scan_all_serials_bad_workstation_codes")
    try:
        codes = [str(code) for code in workstation_codes]
    except TypeError:
        raise ValueError("scan_all_serials_bad_workstation_codes") from None
    if not codes or any(not code.strip() for code in codes):
        raise ValueError("scan_all_serials_no_workstation_codes")
    from app.planner.factory_registry import api_code

    fac = api_code(factory)
    if fac not in SNAPSHOT_SCHEMA:
        raise DwUnavailable("scan_all_serials_unknown_factory")
    rows = (await _run((SQL_SCAN_ALL_SERIALS, (fac, codes, t0, t1))))[0]
    if len(rows) != 1:
        raise DwUnavailable("scan_all_serials_bad_row_count")
    row = rows[0]
    serials = _raw_count(row, "serials")
    unlabeled = _raw_count(row, "unlabeled")
    manual_rows = _raw_count(row, "manual_rows")
    dropped_rows = _raw_count(row, "dropped_rows")
    try:
        manual_qty = row["manual_qty"]
    except Exception:  # noqa: BLE001 -- an unreadable quantity is unavailability
        raise DwUnavailable("scan_all_serials_bad_manual_qty") from None
    if isinstance(manual_qty, bool) or not isinstance(manual_qty, (int, float)):
        try:
            manual_qty = float(manual_qty)
        except (TypeError, ValueError):
            raise DwUnavailable("scan_all_serials_bad_manual_qty") from None
    if not math.isfinite(float(manual_qty)) or float(manual_qty) < 0:
        raise DwUnavailable("scan_all_serials_negative_manual_qty")
    manual_qty = int(manual_qty) if float(manual_qty) == int(float(manual_qty)) else float(manual_qty)
    try:
        cutoff_raw = row["cutoff"]
    except Exception:  # noqa: BLE001 -- a missing comment column reads as no cutoff
        cutoff_raw = None
    snapshot = _snapshot(row["snapshot"])
    if not snapshot and row["snapshot"]:
        snapshot = str(row["snapshot"])
    return {"serials": serials, "unlabeled": unlabeled, "manual_rows": manual_rows,
            "manual_qty": manual_qty, "dropped_rows": dropped_rows,
            "cutoff": _parse_cutoff(cutoff_raw), "snapshot": snapshot}


async def lookup_catalog_element(factory: str, code: str, adapter: Any = None, *, timeout_s: float = CATALOG_TIMEOUT_S) -> Dict[str, Any]:
    """Look up one code in the MES catalogue for an element missing from the warehouse.

    Returns {found, available, source, code, name, reason}. No MES URL is called
    here: no shipped adapter offers a generic catalogue lookup by code. The MES
    report adapter only runs report plans, and the equipment master endpoint
    only covers equipment, so neither can answer for a line, bin, zone, shift,
    material or any other node type. Adding a guessed endpoint is out of scope,
    so with no adapter that implements lookup_code the result is available=False
    and the caller must use the law-6 catalogue sentence. When an adapter that
    does implement lookup_code is supplied, its answer is used with a short
    timeout, and any error or timeout is reported as unavailable, never as
    "not found", because an error is not evidence that the code is absent.
    """
    from app.planner.factory_registry import api_code

    fac = api_code(factory)
    code_str = str(code or "").strip()
    base = {"found": False, "available": False, "source": "unavailable", "code": code_str, "name": None}
    if not code_str:
        return dict(base, reason="empty_code")
    lookup = getattr(adapter, "lookup_code", None) if adapter is not None else None
    if not callable(lookup):
        return dict(base, reason="no_catalog_endpoint")
    try:
        result = lookup(fac, code_str)
        if asyncio.iscoroutine(result):
            result = await asyncio.wait_for(result, timeout_s)
    except Exception as e:  # noqa: BLE001 -- any adapter failure is unavailability, not absence
        return dict(base, reason=type(e).__name__)
    rows = result if isinstance(result, list) else [result]
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("code") or "").strip() == code_str:
            return {"found": True, "available": True, "source": "mes_api", "code": code_str,
                    "name": str(row.get("name") or ""), "reason": ""}
    return {"found": False, "available": True, "source": "mes_api", "code": code_str, "name": None, "reason": ""}


# One shared MES-catalogue fallback (M9 law, GS E796): the warehouse KG is
# last night's snapshot, so a node it misses may still exist in the live
# MES catalogue. Every not_found path calls this one function; no path
# invents its own lookup, endpoint or token route.
_CATALOG_FALLBACK_TYPES = ("work_station", "equipment_id", "line", "process")


async def catalog_fallback(factory: str, code: str, node_types: Any = None, *, timeout_s: float = CATALOG_TIMEOUT_S) -> Dict[str, Any]:
    """Look a KG-missing code up in the live MES catalogue, once per type.

    ``node_types`` is one catalogue type, several in try order, or None
    (the four KG node types, station and machine first). The lookup runs
    through the mes_catalog adapter bound to each type, so the B54
    service token travels on the adapter's existing headers and no new
    endpoint or token path is added. Matching is by exact code only,
    through lookup_catalog_element (short timeout per type, awaited, so
    the event loop is never blocked).

    Returns {found, available, source, code, name, node_type, reason}:
    found -> the code is in the catalogue under node_type (the matched
    type, in the same values as the KG node types); available and not
    found -> the catalogue answered and holds no such code; available
    False -> an error, a timeout, or no configured endpoint for any
    tried type, which is never evidence the code is absent.
    """
    from app.adapters import mes_catalog

    if isinstance(node_types, str):
        wanted = (node_types,)
    elif node_types is None:
        wanted = _CATALOG_FALLBACK_TYPES
    else:
        wanted = tuple(node_types)
    code_str = str(code or "").strip()
    base = {"found": False, "available": False, "source": "unavailable",
            "code": code_str, "name": None, "node_type": None}
    if not code_str:
        return dict(base, reason="empty_code")
    answered = False
    first_error = None
    for node_type in wanted:
        if not mes_catalog.has_endpoint(node_type):
            continue
        result = await lookup_catalog_element(
            factory, code_str, adapter=mes_catalog.adapter_for(node_type), timeout_s=timeout_s)
        if result.get("found"):
            return {"found": True, "available": True, "source": "mes_api",
                    "code": code_str, "name": result.get("name") or "",
                    "node_type": node_type, "reason": ""}
        if result.get("available"):
            answered = True
        elif first_error is None:
            first_error = str(result.get("reason") or "unavailable")
    if first_error is not None:
        return dict(base, reason=first_error)
    if answered:
        return dict(base, available=True, source="mes_api", reason="")
    return dict(base, reason="no_catalog_endpoint")

