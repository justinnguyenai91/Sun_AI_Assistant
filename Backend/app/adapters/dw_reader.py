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
import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import asyncpg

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
SNAPSHOT_SCHEMA = {"FAC01": "core_tms", "DJVN1": "core_djvn"}

ALL_SQL = (SQL_CLOSED_PERIOD, SQL_STOCK_MONTH, SQL_SNAPSHOT)

_period_cache: Dict[Tuple[str, str], Tuple[float, Optional[Dict[str, Any]]]] = {}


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
        # Python >= 3.12: wait_for dung asyncio.timeout -> huy dung luc acquire vua xong khong mat luot
        await asyncio.wait_for(sem.acquire(), timeout + 1)
    except (asyncio.TimeoutError, TimeoutError):
        raise DwUnavailable("qua thoi gian cho luot ket noi kho (toi da %d)" % DW_MAX_CONCURRENT) from None
    try:
        conn = None
        try:
            left = deadline - time.monotonic()
            if left <= 0:
                raise asyncio.TimeoutError()
            # timeout / command_timeout cua driver chi phu tung buoc; wait_for chan ca khi driver treo ngoai hai buoc
            conn = await asyncio.wait_for(asyncpg.connect(dsn, **kw), left)
            out = []
            for sql, args in queries:
                out.append(await asyncio.wait_for(conn.fetch(sql, *args), COMMAND_TIMEOUT_S + 1))
            return out
        except (asyncio.TimeoutError, TimeoutError):
            raise DwUnavailable("qua thoi gian") from None
        except Exception as e:  # noqa: BLE001 — moi loi driver/mang deu la "kho khong dung duoc"
            raise DwUnavailable("%s: %s" % (type(e).__name__, _scrub(str(e)))) from None
        finally:
            if conn is not None:
                await _close(conn)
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
        try:
            qty = float(r["closing_qty"]) if r["closing_qty"] is not None else 0.0
        except (TypeError, ValueError):
            raise DwUnavailable("closing_qty khong doc duoc") from None
        out.append({"material_code": str(r["material_code"] or ""), "material_name": str(r["material_name"] or ""),
                    "scope": str(r["scope"] or ""), "unit": str(r["unit"] or ""), "closing_qty": qty})
    return {"rows": out, "snapshot": _snapshot(snap[0][0] if snap else "")}
