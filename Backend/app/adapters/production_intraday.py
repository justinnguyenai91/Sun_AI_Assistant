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
  * group_by accepts line / model / process / work_station; anything
    else asks back with zero scan calls. process and work_station come
    from the flat row fields of the same endpoint (B08d fixture).

Numbers in the answer are only reprints of sum_window results.
"""
import logging
import math
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.ai import khung_tra_loi as ktl
from app.ai import lich_ca
from app.dw import gio_vn

from . import auth_plan, dem_serial_service as dss
from .errors import MesAuthError, la_loi_token
from .oee_service import SCAN_PATH, get_oee_service
from app.planner.shift_frame import current_shift_frame

logger = logging.getLogger(__name__)

VN = gio_vn.VN
PRODUCTION_DAY_START_HOUR = 6
ALLOWED_GROUP_BY = ("line", "model", "process", "work_station")


def _num(value: Any) -> Optional[float]:
    """Numeric value or None (bool and unreadable values are skipped)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        # Always a float: int.is_integer() only exists from Python 3.12 and the image runs 3.11.
        return float(value) if math.isfinite(value) else None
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


def _norm_dim(dim: str) -> str:
    """Canonical dimension name: the ticket layer spells process as
    processType (tool_selector._DIMENSION_ALIASES); the adapter spells
    it process, like oee_service."""
    lowered = str(dim).strip().lower()
    return "process" if lowered == "processtype" else lowered


def _flat(value: Any) -> str:
    """A flat row field: a plain name string, or a nested object carrying
    a code / name (other MES endpoints nest workStation)."""
    if isinstance(value, dict):
        value = value.get("code") or value.get("name") or "?"
    text = str(value).strip() if value is not None else ""
    return text if text else "?"


def _group_key(row: Dict[str, Any], dim: str) -> str:
    if dim == "model":
        return _flat(row.get("modelCode") or row.get("model"))
    if dim == "process":
        return _flat(row.get("process"))
    if dim == "work_station":
        return _flat(row.get("workstation") or row.get("workStation"))
    return _flat(row.get("lineCode"))


def sum_window(rows: Any, t0: Any, t1: Any, group_by: Any) -> Dict[str, Any]:
    """Pure sum over [t0, t1) by productionTime. t0/t1 are Vietnam-time
    datetimes (naive values are read as Vietnam time). Rows with an
    unreadable time or quantity are skipped, never counted as zero."""
    start = _time_vn(t0)
    end = _time_vn(t1)
    dims = [_norm_dim(g) for g in (group_by or []) if str(g).strip()]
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


def _calendar_rows(items: Any, day: date, factory: str) -> List[Dict[str, Any]]:
    """Raw /work-calendar/search segments for calendar day `day` as
    warehouse-style shift_frame rows. The converted production-day `doan`
    must not be used here: it drops a shift starting before the 06:00
    production-day boundary (for example 05:00-14:00), while dau_ca
    still takes that shift as the first shift of the day, so pairing
    dau_ca with a `doan` end would mix two different shifts. The raw
    absolute startDateTime / endDateTime of the same segment give the
    true end. An end before its start is read as the next day
    (overnight shift written with same-day clock times); a segment whose
    end equals its start is degenerate (DJVN 'SHIFT 1 -' on 02/11) and is
    dropped, so its line falls back to the K1 rule. E201: a segment with
    no line code is kept as a FACTORY-level row (line_id None) instead of
    being dropped — it opens the factory shift for lines without their
    own calendar. The reply records are unwrapped by the ONE shared
    unwrapper (lich_ca._cac_doan_tho, the same one the dau_ca path reads
    through doan_tu_api): summary records carrying their segments in
    'workCalendarSummaryItem', flat segment records and a {'data': [...]}
    body all yield the same segment list here, so this path and the
    dau_ca path can no longer read the same reply differently."""
    rows: List[Dict[str, Any]] = []
    for item in lich_ca._cac_doan_tho(items):
        if not isinstance(item, dict):
            continue
        if str(item.get("state") or "").strip().upper() == "DELETED":
            continue
        proc = item.get("process") if isinstance(item.get("process"), dict) else {}
        line = proc.get("line") if isinstance(proc.get("line"), dict) else {}
        line_code = str(line.get("code") or "").strip() or None
        if str(proc.get("finalYn") or "").strip().upper() != "Y":
            continue
        work_date = str(item.get("workDate") or "").strip()
        if work_date and work_date != day.isoformat():
            continue
        start = _time_vn(item.get("startDateTime"))
        end = _time_vn(item.get("endDateTime"))
        if start is None or end is None:
            continue
        if not work_date and start.date() != day:
            continue
        if end == start:
            continue  # degenerate segment: dropped (K1 fallback applies)
        if end < start:
            end = end + timedelta(days=1)
        shift = item.get("shift") if isinstance(item.get("shift"), dict) else {}
        rows.append({"factory_code": factory, "line_id": line_code,
                     "process_id": str(proc.get("code") or "").strip() or None,
                     "date": day.isoformat(), "shift": str(shift.get("name") or shift.get("code") or ""),
                     "fixed_start_at": start.replace(tzinfo=None), "fixed_end_at": end.replace(tzinfo=None),
                     "excluded": False, "open_end": False})
    return rows


async def _shift_rows_day(svc: Any, routing: str, day: date) -> Tuple[bool, List[Dict[str, Any]]]:
    """(calendar_error, rows) for one calendar day from the raw
    /work-calendar/search reply, with the asker's token read from
    the declaration here (never passed in). A token declaration error
    propagates; any other calendar failure is an error, not an empty
    day, so the caller does not silently fall back to another day's
    shift. E201: the day's segments come back as shift_frame rows so
    the single frame resolver can read them."""
    from app.planner.factory_registry import api_code

    fac_api = api_code(routing)
    fdef = (getattr(svc, "_defaults", {}) or {}).get(routing) or {}
    params = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
              "from": day.isoformat(), "to": day.isoformat()}
    try:
        items = await svc._fetch_all(routing, "/work-calendar/search", params, auth_plan.token_nguoi_hoi())
    except auth_plan.LOI_KHAI_BAO:
        raise
    except MesAuthError:
        # Token / permission errors propagate: run() lets MesAuthError
        # through to the app auth answer, exactly like the scan path.
        raise
    except Exception:
        return True, []
    return False, _calendar_rows(items, day, routing)


def _sum_per_line(rows: Any, windows: Dict[str, Tuple[datetime, datetime, str]],
                  default_window: Optional[Tuple[datetime, datetime, str]], now: datetime,
                  group_by: Any) -> Dict[str, Any]:
    """Sum like sum_window, but each row is counted in the window of ITS
    line (row 'lineCode'); rows of a line without a window use
    default_window (the K1 window). A running window is capped at `now`;
    a finished one keeps its own end."""
    dims = [_norm_dim(g) for g in (group_by or []) if str(g).strip()]
    total = 0.0
    groups: Dict[str, float] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        moment = _time_vn(row.get("productionTime"))
        if moment is None:
            continue
        win = windows.get(str(row.get("lineCode") or "").strip(), default_window)
        if win is None:
            continue
        start, end = win[0], win[1]
        if start > now:
            continue
        if end > now:
            end = now
        if not (start <= moment < end):
            continue
        qty = _num(row.get("serialQty"))
        if qty is None:
            continue
        total += qty
        if dims:
            key = " / ".join(_group_key(row, dim) for dim in dims)
            groups[key] = groups.get(key, 0.0) + qty
    return {"total": _whole(total), "groups": {k: _whole(v) for k, v in groups.items()}}


async def _run_impl(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Inner run (see run for the error contract). plan {'filters':
    {'factoryCode': routing}, 'args': {'time_window': {...},
    'group_by': [...]}, 'locale'} -> {'chat_text', 'rows'}.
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
    dims = [_norm_dim(g) for g in (raw_group or []) if str(g).strip()]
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
    # E201: one calendar load (the window day + the previous day) and one
    # frame resolution for every shift-window question, through
    # planner.shift_frame.current_shift_frame. The frame's source drives
    # the sentence; no caller picks a source by path. On a calendar error
    # the frame resolution is skipped and the legacy single-window paths
    # below run unchanged (calendar-error answer).
    line_windows = None
    line_default = None
    frame_source = None
    frame_top_win = None
    frame_cur = None
    shift = None
    day = _parse_day(window.get("day")) or now.date()
    end_is_het = isinstance(end, str) and end.strip().lower() == "het_ca"
    _end_date_pi = None  # E900: real end date of a het_ca window, per branch below
    if start.lower() == "current_shift" or end_is_het:
        _err, _rows_today = await _shift_rows_day(svc, routing, day)
        _err_prev, _rows_prev = await _shift_rows_day(svc, routing, day - timedelta(days=1))
        _cal_error = _err or _err_prev
        _rows = None if _cal_error else _rows_today + _rows_prev
        _day_start = None
        if _rows is None or not _rows:
            _day_start = await dss.factory_day_start(svc, routing, token)
        if start.lower() == "current_shift" and not _cal_error:
            # The old per-line rule read the running shift at `now`; for a
            # past window day it read the day's last shift, and for a future
            # day its first shift — the frame call below is given the same
            # reading moment / mode so the counts do not move.
            if day < now.date():
                _moment = datetime(day.year, day.month, day.day, 23, 59, tzinfo=None)
                _mode = "current"
            elif day > now.date():
                _moment = now.replace(tzinfo=None)
                _mode = "first"
            else:
                _moment = now.replace(tzinfo=None)
                _mode = "current"
            _frame = current_shift_frame(_rows, factory=routing, day=day, now=_moment,
                                         day_start=_day_start, mode=_mode)
            if _frame["source"] != "lich":
                _day_start = _day_start or await dss.factory_day_start(svc, routing, token)
                _frame = current_shift_frame(_rows, factory=routing, day=day, now=_moment,
                                             day_start=_day_start, mode=_mode)
            if _frame["source"] == "khong_co_ca":
                # GS E668 (2) + 4.5 + H69 + E673: a calendar exists but no
                # shift is running now (the previous day's shift has ended
                # and today has none), so there is no running shift to count
                # from. Ask back instead of counting the K1 default window.
                # The reason is the new key, not 'chua_vao_ca': its ds_
                # template needs den/tu/nguon, so rendering it through
                # e.text() would leak placeholders to the user.
                raise dss.HoiLai("no_shift_running")
            # An open-ended frame has no end; a running window is capped at
            # now by the sum itself, so now stands in for it here. The
            # frame datetimes are naive; the windows here are Vietnam-time
            # aware, as the old per-line tuples were.
            line_windows = {ln: (f["start"].replace(tzinfo=VN),
                                 f["end"].replace(tzinfo=VN) if f["end"] is not None else now,
                                 f["name"])
                            for ln, f in _frame["per_line"].items()}
            _k1 = dss._k1_frame("", now, _day_start or await dss.factory_day_start(svc, routing, token), rows=_rows)
            line_default = (_k1["bat_dau_dt"], _k1["ket_thuc_dt"], dss.SHIFT_1_NAME)
            frame_source = _frame["source"]
            frame_cur = _frame
            # The frame's top window (earliest per-line frame, else the
            # factory frame): the displayed frame when no line has its own
            # calendar — a factory-only calendar still opens a shift.
            if _frame["source"] == "lich":
                frame_top_win = (_frame["start"].replace(tzinfo=VN),
                                 _frame["end"].replace(tzinfo=VN) if _frame["end"] is not None else now,
                                 _frame["name"])
        if end_is_het:
            if _cal_error:
                # Calendar call failed (MES 5xx / network): same error
                # answer as the scan path, with no numbers. Token and
                # permission errors propagate instead (see _shift_rows_day).
                return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
            _het = current_shift_frame(_rows, factory=routing, day=day,
                                       now=now.replace(tzinfo=None), mode="het")
            if _het is None:
                # Empty calendar: a dau_ca start asks back (ca_chua_co_lich);
                # a current_shift start counts its K1 window in the
                # per-line branch below instead.
                if start.lower() != "current_shift":
                    raise dss.HoiLai("ca_chua_co_lich")
            elif start.lower() != "current_shift":
                # A current_shift + het_ca end counts per line (max ends
                # in the branch below), so only a dau_ca start takes the
                # single resolved shift here.
                shift = (_het["start"].replace(tzinfo=VN), _het["segment_end"].replace(tzinfo=VN), _het["name"])
                end = shift[1].isoformat()
    overnight = shift is not None and shift[0].date() != shift[1].date()
    if shift is not None and start.lower() in ("dau_ca", "current_shift"):
        # One resolved-shift path for every shift, same-day and
        # overnight alike: the start comes from the resolved shift,
        # never from today's calendar, so a past day's full shift is
        # a finished shift, not a multi-day window. The sum is capped
        # at now while the shift still runs; a past shift is whole
        # and gets no "still running" note (t1 < now, see below).
        if now < shift[0]:
            raise dss.chua_vao_ca({"gio_tu": shift[0].strftime("%H:%M"),
                                    "gio_den": now.strftime("%H:%M"),
                                    "nguon": "lich", "ten_ca": shift[2],
                                    "ngay": shift[0].date(), "rang_sang": False})
        ngay = shift[0].date()
        gio_tu = shift[0].strftime("%H:%M")
        t0 = shift[0]
        khung_sang = {"nguon": "lich", "ten_ca": shift[2]}
        gio_den = shift[1].strftime("%H:%M")
        if end_is_het:
            _end_date_pi = shift[1].date().isoformat()
        t1 = min(shift[1], now)
    # E201: the old single-window current_shift branch is gone — it read
    # the same day + previous-day fetch as the per-line resolution above,
    # so whenever the per-line resolution ran, the single window agreed
    # with it; when the fetch fails, the shared resolver below answers
    # with the 06:00 default and the calendar-error note, as before.
    elif line_windows is not None:
        # Per-line current_shift window: every line counts from its own
        # running shift start; lines without a calendar use the K1 window
        # (line_default). The fetch window spans the earliest start to the
        # latest end; the sum itself is per line (_sum_per_line).
        _all = list(line_windows.values()) + ([line_default] if line_default else []) \
            + ([frame_top_win] if frame_top_win else [])
        t0 = min(w[0] for w in _all)
        # Displayed frame: the earliest CALENDAR line when any line has a
        # calendar; with a factory-only calendar the factory frame is the
        # frame (its lines are filled in after the scan fetch below); with
        # no calendar at all the K1 window is the frame.
        _cal = list(line_windows.values())
        _earliest = min(_cal, key=lambda w: w[0]) if _cal else (frame_top_win or line_default)
        ngay = _earliest[0].date()
        gio_tu = _earliest[0].strftime("%H:%M")
        if isinstance(end, str) and end.strip().lower() == "het_ca":
            t1 = max(w[1] for w in _all)
            _end_w = max(w[1] for w in _cal) if _cal else (frame_top_win or line_default)[1]
            gio_den = _end_w.strftime("%H:%M")
            _end_date_pi = _end_w.date().isoformat()
        else:
            t1 = now
            gio_den = now.strftime("%H:%M")
        khung_sang = {"nguon": frame_source, "ten_ca": _earliest[2]}
    elif overnight:
        # Layer-4 shift-boundary window: giai_khung is a single
        # calendar-day resolver and must not be changed for its other
        # callers, so a shift crossing midnight is resolved here.
        # The sum is capped at now while the shift still runs (future
        # output does not exist yet); the answer still names the
        # shift end, and the scan range covers both calendar days.
        # (A dau_ca start never reaches this branch: the branch
        # above handles it for every shift.)
        parsed_start = dss._doc_dt_vn(start)
        if parsed_start is None:
            raise dss.HoiLai("khung_hong", x=str(start)[:40])
        ngay = parsed_start.date()
        gio_tu = parsed_start.strftime("%H:%M")
        t0 = parsed_start
        khung_sang = None
        gio_den = shift[1].strftime("%H:%M")
        if end_is_het:
            _end_date_pi = shift[1].date().isoformat()
        t1 = min(shift[1], now)
    else:
        # No resolved shift here (end is bay_gio or an ISO time):
        # a dau_ca / current_shift start on a past day is still a multi-day ask-back.
        if start.lower() in ("dau_ca", "current_shift"):
            day = _parse_day(window.get("day"))
            if day is not None and day != now.date():
                raise dss.HoiLai("khung_nhieu_ngay")
        ngay, gio_tu, gio_den, khung_sang = await dss.giai_khung(
            start, end if end not in (None, "") else "bay_gio", svc, routing, token)
        if end_is_het:
            _raw_end_date_pi = khung_sang.get("ngay_den") if isinstance(khung_sang, dict) else None
            _raw_end_dt_pi = khung_sang.get("ket_thuc_dt") if isinstance(khung_sang, dict) else None
            if _raw_end_date_pi:
                _end_date_pi = str(_raw_end_date_pi)[:10]
            elif isinstance(_raw_end_dt_pi, datetime):
                _end_date_pi = _raw_end_dt_pi.date().isoformat()
            else:
                _end_date_pi = (ngay + timedelta(days=1) if gio_den < gio_tu else ngay).isoformat()
        t0 = datetime(ngay.year, ngay.month, ngay.day, int(gio_tu[:2]), int(gio_tu[3:5]), tzinfo=VN)
        t1 = datetime(ngay.year, ngay.month, ngay.day, int(gio_den[:2]), int(gio_den[3:5]), tzinfo=VN)
    fac_api = api_code(routing)
    fdef = (getattr(svc, "_defaults", {}) or {}).get(routing) or {}
    # Always ask MES from the previous day: its from/to filter is not the scan's own time
    # (DJVN 02/11: 1108 scans at 06:xx today came back only with from = yesterday).
    # The window itself is cut by productionTime in sum_window, so the extra day only widens the fetch.
    from_day = ngay - timedelta(days=1)
    params = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
              "from": from_day.isoformat(), "to": t1.date().isoformat(),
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
    if line_windows is not None:
        # E201: a scan line with no calendar of its own falls back to the
        # factory frame (the factory-level step of the source order), not
        # straight to the K1 window — a line the calendar never names still
        # runs on the factory shift.
        if frame_cur is not None and frame_cur.get("factory") is not None:
            _ff = frame_cur["factory"]
            _factory_win = (_ff["start"].replace(tzinfo=VN),
                            _ff["end"].replace(tzinfo=VN) if _ff["end"] is not None else now,
                            _ff["name"])
            for _ln in sorted({str(r.get("lineCode") or "").strip() for r in items if isinstance(r, dict)}):
                if _ln and _ln not in line_windows:
                    line_windows[_ln] = _factory_win
        result = _sum_per_line(items, line_windows, line_default, now, dims)
    else:
        result = sum_window(items, t0, t1, dims)
    total = result["total"]
    if khung_sang is not None and khung_sang.get("nguon") == "lich":
        ten = khung_sang.get("ten_ca") or ""
        head = ktl.cau("pi_window_calendar", locale, tu=gio_tu, den=gio_den,
                      ca=" \u2014 %s" % ten if ten else "", tong=_fmt(total))
    elif khung_sang is not None and khung_sang.get("nguon") == dss.SOURCE_FACTORY_CONFIG:
        head = ktl.cau("pi_window_no_calendar", locale, tu=gio_tu, den=gio_den, tong=_fmt(total))
    elif khung_sang is not None and line_windows is not None:
        head = ktl.cau("pi_window_no_calendar_default", locale, tu=gio_tu, den=gio_den, tong=_fmt(total))
    elif khung_sang is not None:
        head = ktl.cau("pi_window_calendar_error", locale, tu=gio_tu, den=gio_den, tong=_fmt(total))
    else:
        head = ktl.cau("pi_window", locale, tu=gio_tu, den=gio_den, tong=_fmt(total))
    lines = [head]
    if line_windows:
        _starts = {w[0].strftime("%H:%M") for w in line_windows.values()}
        if len(_starts) > 1:
            _detail = ", ".join("%s %s" % (ln, line_windows[ln][0].strftime("%H:%M")) for ln in sorted(line_windows))
            lines.append(ktl.cau("pi_line_starts", locale, chi_tiet=_detail))
    if line_windows is not None and line_default:
        _unknown = sorted({str(r.get("lineCode") or "").strip() for r in items if isinstance(r, dict)} - set(line_windows) - {""})
        if _unknown:
            lines.append(ktl.cau("pi_line_starts", locale, chi_tiet=", ".join(
                "%s %s" % (ln, line_default[0].strftime("%H:%M")) for ln in _unknown)))
    if result["groups"]:
        lines.append(", ".join("%s: %s" % (key, _fmt(val)) for key, val in result["groups"].items()))
    end_is_now = (isinstance(end, str) and end.strip().lower() == "bay_gio") or t1.strftime("%H:%M") == now.strftime("%H:%M")
    if end_is_now:
        lines.append(ktl.cau("pi_window_running", locale, lay=now.strftime("%H:%M")))
    if getattr(items, "truncated", 0):
        lines.append(ktl.cau("pi_window_truncated", locale))
    return {"chat_text": "\n".join(lines),
            "rows": [{"factory": routing, "day": ngay.isoformat(), "start": gio_tu, "end": gio_den,
                      **({"gio_tu": gio_tu, "gio_den": gio_den, "ngay_den": _end_date_pi}
                         if end_is_het and _end_date_pi else {}),
                      "total": total, "groups": result["groups"],
                      # GS E441: names the group column when response_blocks spreads groups into rows.
                      "group_by": list(dims)}]}


async def run(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Public entry for production_intraday. HoiLai / KhongThay, a
    token declaration error and MesAuthError propagate exactly like
    dem_serial_service (the /analyze branch turns the first two into
    answers and the token errors into auth handling). Any other
    unforeseen error returns the MES error answer with no numbers
    instead of leaking an exception to /analyze."""
    try:
        return await _run_impl(plan)
    except (dss.HoiLai, dss.KhongThay):
        raise
    except auth_plan.LOI_KHAI_BAO:
        raise
    except MesAuthError:
        raise
    except Exception as exc:  # noqa: BLE001 - safety net for unforeseen errors only
        logger.warning("[ProductionIntraday] unexpected error %s", type(exc).__name__)
        locale = plan.get("locale") if isinstance(plan, dict) else "vi"
        return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
