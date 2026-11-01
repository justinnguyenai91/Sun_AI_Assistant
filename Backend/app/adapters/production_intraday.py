# -*- coding: utf-8 -*-
"""Intraday production output (3.2-R layer 4): output from the start of the
shift up to now, from live MES data only (no warehouse: the day is open).

Sources (design kem/thiet-ke-3.2R-sang-gio.md section 4):
  * shift start: /work-calendar/search through OeeService.lich_hom_nay,
    resolved by dem_serial_service.giai_khung (the single window resolver;
    no second resolver is written here). Calendar failure falls back to
    06:00 inside that resolver, and the answer says so.
  * actual output: /production-result/details/search with
    displayType=actual, finalYn=Y, reflect=Y, the asker's token.
    Rows are filtered by productionTime (MES UTC, converted to Vietnam
    time by dem_serial_service._gio_vn) in the half-open window
    [start, now). serialQty is summed, including MANUAL rows with
    serialQty > 1. Final filtering is done by the MES parameters in
    run(); sum_window itself only filters by time, so it stays the
    same definition as OeeService._load over a production day.
  * plan: a whole-day figure only; never split by hour, never a
    within-day attainment rate (Q-R2).
  * group_by accepts line / model only; anything else asks back with
    zero scan calls.

Numbers in the answer are only reprints of sum_window results.
"""
import logging
import math
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.ai import khung_tra_loi as ktl
from app.dw import gio_vn

from . import auth_plan, dem_serial_service as dss
from .errors import MesAuthError, la_loi_token
from .oee_service import SCAN_PATH, get_oee_service

logger = logging.getLogger(__name__)

VN = gio_vn.VN
PRODUCTION_DAY_START_HOUR = 6
ALLOWED_GROUP_BY = ("line", "model")


def _num(value: Any) -> Optional[float]:
    """Numeric value or None (bool and unreadable values are skipped)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            parsed = float(value.strip())
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def _whole(value: float) -> Any:
    return int(value) if float(value).is_integer() else value


def _fmt(value: Any) -> str:
    """Plain digits, no thousands separator (the acceptance parser strips
    separators, so a formatted total would change its value)."""
    num = _num(value)
    if num is None:
        return "0"
    return str(int(num)) if num.is_integer() else ("%g" % num)


def _time_vn(value: Any) -> Optional[datetime]:
    """productionTime (or a datetime) converted to Vietnam time."""
    if isinstance(value, datetime):
        return value.astimezone(VN) if value.tzinfo is not None else value.replace(tzinfo=VN)
    if isinstance(value, str):
        return dss._gio_vn(value)
    return None


def _group_key(row: Dict[str, Any], dim: str) -> str:
    if dim == "model":
        raw = row.get("modelCode") or row.get("model") or "?"
    else:
        raw = row.get("lineCode") or "?"
    text = str(raw).strip()
    return text if text else "?"


def sum_window(rows: Any, t0: Any, t1: Any, group_by: Any) -> Dict[str, Any]:
    """Pure sum over [t0, t1) by productionTime. t0/t1 are Vietnam-time
    datetimes (naive values are read as Vietnam time). Rows with an
    unreadable time or quantity are skipped, never counted as zero."""
    start = _time_vn(t0)
    end = _time_vn(t1)
    dims = [str(g).strip().lower() for g in (group_by or []) if str(g).strip()]
    total = 0.0
    groups: Dict[str, float] = {}
    if start is None or end is None:
        return {"total": 0, "groups": {}}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        moment = _time_vn(row.get("productionTime"))
        if moment is None or not (start <= moment < end):
            continue
        qty = _num(row.get("serialQty"))
        if qty is None:
            continue
        total += qty
        if dims:
            key = " / ".join(_group_key(row, dim) for dim in dims)
            groups[key] = groups.get(key, 0.0) + qty
    return {"total": _whole(total), "groups": {k: _whole(v) for k, v in groups.items()}}


def _parse_day(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


async def _shift_end(svc: Any, routing: str, token: Any, day: date) -> datetime:
    """End of the earliest shift of `day` from the work calendar, for an
    end symbol of het_ca (giai_khung only understands bay_gio / ISO).
    The resolved ISO end is then handed back to giai_khung, so the
    start and the window checks still go through that one resolver."""
    try:
        lich = await svc.lich_hom_nay(routing, day, token, bao_loi=True)
    except auth_plan.LOI_KHAI_BAO:
        raise
    except Exception:
        lich = None
    segments = lich.get("doan") if isinstance(lich, dict) else None
    if isinstance(lich, dict) and lich.get("_loi"):
        segments = None
    candidates: List[Tuple[datetime, datetime]] = []
    for seg in segments if isinstance(segments, list) else []:
        if not isinstance(seg, dict):
            continue
        start = _time_vn(seg.get("bat_dau"))
        end = _time_vn(seg.get("ket_thuc"))
        if start is not None and end is not None and start.date() == day:
            candidates.append((start, end))
    if not candidates:
        raise dss.HoiLai("khung_hong", x="het_ca")
    return min(candidates, key=lambda pair: pair[0])[1]


async def run(plan: Dict[str, Any]) -> Dict[str, Any]:
    """plan {'filters': {'factoryCode': routing}, 'args': {'time_window':
    {...}, 'group_by': [...]}, 'locale'} -> {'chat_text', 'rows'}.
    HoiLai / KhongThay are raised exactly like dem_serial_service;
    a token declaration error propagates; other MES failures return
    an error answer with no numbers."""
    from app.planner.factory_registry import api_code

    filters = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    locale = plan.get("locale") or "vi"
    routing = str(filters.get("factoryCode") or "").strip().upper()
    if not routing:
        raise dss.HoiLai("thieu_nha_may")
    raw_group = args.get("group_by")
    if raw_group is None:
        raw_group = plan.get("group_by")
    if isinstance(raw_group, str):
        raw_group = [raw_group]
    dims = [str(g).strip().lower() for g in (raw_group or []) if str(g).strip()]
    if any(dim not in ALLOWED_GROUP_BY for dim in dims):
        raise dss.HoiLai("pi_chi_line_model")
    window = args.get("time_window")
    if not isinstance(window, dict) or not window.get("start"):
        raise dss.HoiLai("thieu_khung")
    token = auth_plan.token_nguoi_hoi()
    svc = get_oee_service()
    now = gio_vn.bay_gio()
    start = str(window.get("start")).strip()
    end = window.get("end")
    if isinstance(end, str) and end.strip().lower() == "het_ca":
        day = _parse_day(window.get("day")) or now.date()
        end = _shift_end(svc, routing, token, day).isoformat()
    if start.lower() == "dau_ca":
        day = _parse_day(window.get("day"))
        if day is not None and day != now.date():
            raise dss.HoiLai("khung_nhieu_ngay")
    ngay, gio_tu, gio_den, khung_sang = await dss.giai_khung(
        start, end if end not in (None, "") else "bay_gio", svc, routing, token)
    t0 = datetime(ngay.year, ngay.month, ngay.day, int(gio_tu[:2]), int(gio_tu[3:5]), tzinfo=VN)
    t1 = datetime(ngay.year, ngay.month, ngay.day, int(gio_den[:2]), int(gio_den[3:5]), tzinfo=VN)
    fac_api = api_code(routing)
    fdef = (getattr(svc, "_defaults", {}) or {}).get(routing) or {}
    from_day = ngay - timedelta(days=1) if int(gio_tu[:2]) < PRODUCTION_DAY_START_HOUR else ngay
    params = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
              "from": from_day.isoformat(), "to": ngay.isoformat(),
              "displayType": "actual", "finalYn": "Y", "reflect": "Y", "state": "RUNNING"}
    try:
        items = await svc._fetch_all(routing, SCAN_PATH, params, token)
    except auth_plan.LOI_KHAI_BAO:
        raise
    except MesAuthError as exc:
        if la_loi_token(exc):
            raise
        return {"chat_text": ktl.cau("ds_khong_quyen", locale), "rows": []}
    except Exception as exc:  # noqa: BLE001 - MES 5xx / network: error answer, no numbers
        logger.warning("[ProductionIntraday] MES error %s", type(exc).__name__)
        return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
    result = sum_window(items, t0, t1, dims)
    total = result["total"]
    if khung_sang is not None and khung_sang.get("nguon") == "lich":
        ten = khung_sang.get("ten_ca") or ""
        head = ktl.cau("pi_window_calendar", locale, tu=gio_tu, den=gio_den,
                      ca=" \u2014 %s" % ten if ten else "", tong=_fmt(total))
    elif khung_sang is not None:
        head = ktl.cau("pi_window_calendar_error", locale, tu=gio_tu, den=gio_den, tong=_fmt(total))
    else:
        head = ktl.cau("pi_window", locale, tu=gio_tu, den=gio_den, tong=_fmt(total))
    lines = [head]
    if result["groups"]:
        lines.append(", ".join("%s: %s" % (key, _fmt(val)) for key, val in result["groups"].items()))
    end_is_now = (isinstance(end, str) and end.strip().lower() == "bay_gio") or t1.strftime("%H:%M") == now.strftime("%H:%M")
    if end_is_now:
        lines.append(ktl.cau("pi_window_running", locale, lay=now.strftime("%H:%M")))
    if getattr(items, "truncated", 0):
        lines.append(ktl.cau("pi_window_truncated", locale))
    return {"chat_text": "\n".join(lines),
            "rows": [{"factory": routing, "day": ngay.isoformat(), "start": gio_tu, "end": gio_den,
                      "total": total, "groups": result["groups"]}]}
