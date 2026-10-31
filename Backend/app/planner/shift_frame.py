"""4.5 (B70 part 2) — resolve a named shift to its calendar frame for one workday.

Pure functions, stdlib only, no I/O. The caller loads rows of the warehouse table
fact_work_calendar for one (factory, line, work date) and passes them in as dicts
with the warehouse column names: factory_code, line_id, process_id, date, shift,
fixed_start_at, fixed_end_at, fixed_is_valid, is_valid, excluded.

Rules (docs/kho-du-lieu-MES.md H59/H69/M6, BACKLOG B70):
  - The frame comes from the registered calendar only. Fixed shift hours are
    never invented here: day/night is derived from the frame found in the
    calendar itself (night = crosses midnight or starts at/after 18:00 that day).
  - A workday runs 06:00 -> 06:00. A frame outside that window is ambiguous,
    never trimmed.
  - Rows flagged invalid or excluded do not build a frame.
  - Factory is part of the key: two factories can share a line id.
  - No matching calendar -> status "no_calendar"; the caller must say there is
    no shift calendar and must not fall back to whole-day numbers.
"""
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

WORKDAY_START = time(6, 0)
NIGHT_START_HOUR = 18

# Language markers live in the shared vocabulary source
# (app/config/ontology.yaml, khung.tu_khoa_ca) -- the one place the BAI 59
# ratchet allows language keyword lists. This module stays pure (stdlib
# only, no I/O): the caller loads the markers from the ontology and passes
# them in. Plain markers are matched against diacritic-stripped lowercase
# text; raw markers against the original text (Korean has no diacritics).


def _marker_list(markers, key: str):
    values = markers.get(key) if isinstance(markers, dict) else None
    return tuple(str(v) for v in values) if isinstance(values, (list, tuple)) else ()


def night_named_in_morning(plain_text: str, raw_text: str, markers=None) -> bool:
    """True when a night-shift question was asked in the morning about the
    night that has just ended: a morning marker is present and no explicit
    past-day marker already anchors the question to the previous day.
    markers is the ontology khung.tu_khoa_ca mapping (keys sang_plain,
    sang_raw, qua_khu_plain, qua_khu_raw), loaded by the caller."""
    morning = any(m in plain_text for m in _marker_list(markers, "sang_plain")) or any(m in raw_text for m in _marker_list(markers, "sang_raw"))
    if not morning:
        return False
    past = any(m in plain_text for m in _marker_list(markers, "qua_khu_plain")) or any(m in raw_text for m in _marker_list(markers, "qua_khu_raw"))
    return not past
STATUS_OK = "ok"
STATUS_NO_CALENDAR = "no_calendar"
STATUS_AMBIGUOUS = "ambiguous"


def _as_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _as_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _row_usable(row: Dict[str, Any]) -> bool:
    if row.get("excluded") is True:
        return False
    if row.get("is_valid") is False or row.get("fixed_is_valid") is False:
        return False
    return _as_datetime(row.get("fixed_start_at")) is not None and _as_datetime(row.get("fixed_end_at")) is not None


def _is_night(start: datetime, end: datetime) -> bool:
    return end.date() > start.date() or start.hour >= NIGHT_START_HOUR


def resolve_shift_frame(rows, *, work_date, selector, factory_code=None, line_id=None, process_id=None):
    """Resolve one shift frame from calendar rows.

    selector: {"kind": "code", "value": "<shift code>"} |
              {"kind": "ordinal", "value": 1|2|3} (by start time in the workday) |
              {"kind": "day"} | {"kind": "night"}
    Returns {"status", "shift", "start", "end"}; start/end are naive local
    datetimes when status is "ok", else None.
    """
    day = _as_date(work_date)
    if day is None or not isinstance(selector, dict):
        return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
    window_start = datetime.combine(day, WORKDAY_START)
    window_end = window_start + timedelta(days=1)
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows or []:
        if not isinstance(row, dict) or not _row_usable(row):
            continue
        if _as_date(row.get("date")) != day:
            continue
        if factory_code is not None and row.get("factory_code") != factory_code:
            continue
        if line_id is not None and row.get("line_id") is not None and row.get("line_id") != line_id:
            continue
        if process_id is not None and row.get("process_id") is not None and row.get("process_id") != process_id:
            continue
        shift = str(row.get("shift") or "").strip()
        if not shift:
            continue
        groups.setdefault(shift, []).append(row)
    if not groups:
        return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
    frames = []
    for shift, members in groups.items():
        start = min(_as_datetime(r.get("fixed_start_at")) for r in members)
        end = max(_as_datetime(r.get("fixed_end_at")) for r in members)
        if end <= start or start < window_start or end > window_end:
            return {"status": STATUS_AMBIGUOUS, "shift": shift, "start": None, "end": None}
        frames.append({"status": STATUS_OK, "shift": shift, "start": start, "end": end})
    frames.sort(key=lambda f: (f["start"], f["shift"]))
    kind = selector.get("kind")
    if kind == "code":
        wanted = str(selector.get("value") or "").strip()
        for frame in frames:
            if frame["shift"] == wanted:
                return frame
        return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
    if kind == "ordinal":
        try:
            index = int(selector.get("value"))
        except (TypeError, ValueError):
            return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
        if 1 <= index <= len(frames):
            return frames[index - 1]
        return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
    if kind in ("day", "night"):
        matches = [f for f in frames if _is_night(f["start"], f["end"]) == (kind == "night")]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
        return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
    return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}

