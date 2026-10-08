# -*- coding: utf-8 -*-
"""B10s1: chay cau SQL tu do da qua cong tra_kho_guard tren kho sun_core (role sun_reader). Chua noi chat/LLM (B10s2).

  * Cau phai qua tra_kho_guard.kiem_sql: chi doc core.*, loc nha may bang $1, LIMIT boc ngoai.
  * Dung lai dw_reader._ket_noi(): tran DW_MAX_CONCURRENT, timeout ket noi, close treo -> terminate, loi da che mat
    khau. KHONG them cau nay vao dw_reader.ALL_SQL (danh sach hang so cua duong cu giu nguyen nghia).
  * Giao dich READ ONLY + SET LOCAL statement_timeout: role sun_reader da chi doc, day la lop thu hai doc lap.
  * Loi tra ve chi gom ly do da che (dw_reader._scrub), khong DSN / mat khau / duong dan noi bo.
"""
from __future__ import annotations

import asyncio
import datetime
import decimal
import math
from typing import Any, Dict, List

from app.adapters import dw_reader
from app.adapters import tra_kho_guard as guard

STATEMENT_TIMEOUT = "5s"
# Hang so, khong ghep chuoi: dat lai trong giao dich de khong phu thuoc server_settings cua _ket_noi
SQL_TIMEOUT = "SET LOCAL statement_timeout = '%s'" % STATEMENT_TIMEOUT


def _gia_tri(v: Any) -> Any:
    """Gia tri JSON duoc. Decimal giu dang chuoi chinh xac (so lieu tu kho, khong lam tron qua float); NaN/Inf
    cua cot numeric/float -> None (khong de gia tri khong huu han lot vao so sanh/hien thi)."""
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, decimal.Decimal):
        return str(v) if v.is_finite() else None
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, datetime.timedelta):
        return v.total_seconds()
    return str(v)


def _loi(ly_do: str) -> Dict[str, Any]:
    return {"ok": False, "ly_do": dw_reader._scrub(ly_do)}


async def chay(sql: str, factory: str) -> Dict[str, Any]:
    """Chay cau SQL tu do (chi doc) cho mot nha may. Tra {"ok": True, "cot", "dong", "so_dong", "bang",
    "co_the_bi_cat", "gioi_han"} hoac {"ok": False, "ly_do"}. Khong bao gio nem loi kho ra ngoai."""
    if factory not in guard.NHA_MAY:
        # Thieu/ sai ma nha may thi hoi lai o tang tren, khong bao gio tu lui ve FAC01
        return _loi("ma nha may khong hop le")
    kq = guard.kiem_sql(sql)
    if not kq.ok:
        return _loi("cau SQL bi tu choi: " + kq.ly_do)
    if not dw_reader.enabled():
        return _loi("kho dang tat (DW_READ_ENABLED)")
    try:
        async with dw_reader._ket_noi() as conn:
            async with conn.transaction(readonly=True):
                await conn.execute(SQL_TIMEOUT)
                stmt = await conn.prepare(kq.sql)
                cot = [a.name for a in stmt.get_attributes()]
                rows = await asyncio.wait_for(stmt.fetch(factory), dw_reader.COMMAND_TIMEOUT_S + 1)
    except dw_reader.DwUnavailable as e:
        return _loi("kho khong doc duoc: %s" % e)
    dong: List[List[Any]] = [[_gia_tri(v) for v in r.values()] for r in rows]
    return {
        "ok": True,
        "cot": cot,
        "dong": dong,
        "so_dong": len(dong),
        "bang": ["%s.%s" % (guard.SCHEMA, b) for b in kq.bang],
        "co_the_bi_cat": len(dong) >= guard.GIOI_HAN_DONG,
        "gioi_han": guard.GIOI_HAN_DONG,
    }
