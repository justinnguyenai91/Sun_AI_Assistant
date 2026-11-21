"""4.5 (B70 part 2) — resolve a named shift to its calendar frame for one workday.

Pure functions, stdlib only, no I/O. The caller loads rows of the warehouse table
fact_work_calendar for one (factory, line, work date) and passes them in as dicts
with the warehouse column names: factory_code, line_id, process_id, date, shift,
fixed_start_at, fixed_end_at, fixed_is_valid, is_valid, excluded.

Rules (docs/kho-du-lieu-MES.md H59/H69/M6, BACKLOG B70):
  - The frame comes from the registered calendar only. Fixed shift hours are
    never invented here: day/night is derived from the frame found in the
    calendar itself (night = crosses midnight or starts at/after 18:00 that day).
  - A shift belongs to the workday of its registered calendar date
    (SP 02/11 H59 'Nhieu line', GS E728): a frame registered for date D
    starting before 06:00 D is valid at its real start, never trimmed.
    A frame ending after 06:00 D+1 keeps its real calendar end
    (GS E722(2)/E694), never trimmed to 06:00. A frame of D starting
    outside [00:00 D, 06:00 D+1) contradicts its registered date and is
    ambiguous, never trimmed.
  - Excluded rows do not build a frame. Rows flagged invalid still do
    (owner law, 31/10): an invalid segment is still a shift segment — its
    start still opens the shift; invalid only drops its minutes from
    minute totals, which are counted in other layers.
  - Reading assignment (owner law, 31/10): a reading belongs to the
    nearest shift whose start is <= the reading time, on the same line,
    looking back at most one calendar day; if there is no such shift it
    belongs to the first shift of the reading's own day. The counting
    frame of a shift is therefore [its start, the next shift's start).
  - Factory is part of the key: two factories can share a line id.
  - No matching calendar -> status "no_calendar"; the caller must say there is
    no shift calendar and must not fall back to whole-day numbers.
"""
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.ai.day_start import current_day_start, parse_day_start

WORKDAY_START = time(6, 0)
NIGHT_START_HOUR = 18


def _resolve_day_start(day_start=None) -> Tuple[int, int]:
    """Production-day start (hour, minute) for the safety bound (E902).

    An explicit `day_start` wins over the turn's context value. It may
    be the ('HH:MM', source) pair the other day-start readers use, an
    (hour, minute) pair of ints, an 'HH:MM' string, or a time. An
    explicit value that cannot be read falls back to the turn's
    day_start context, (6, 0) when the turn set none. WORKDAY_START
    stays the (6, 0) default for import compatibility.
    """
    if day_start is not None:
        parsed = None
        if isinstance(day_start, time):
            parsed = (day_start.hour, day_start.minute)
        elif isinstance(day_start, str):
            parsed = parse_day_start(day_start)
        elif isinstance(day_start, (list, tuple)) and len(day_start) == 2:
            first, second = day_start
            if isinstance(first, str):
                parsed = parse_day_start(first)
            elif isinstance(first, int) and not isinstance(first, bool) \
                    and isinstance(second, int) and not isinstance(second, bool) \
                    and 0 <= first <= 23 and 0 <= second <= 59:
                parsed = (first, second)
        if parsed is not None:
            return parsed
    return current_day_start()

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
    """A calendar segment builds a frame unless it is excluded.

    Owner law (31/10): a segment flagged invalid (is_valid or
    fixed_is_valid false, but not excluded) is still a shift segment —
    its start still opens the shift and its span still belongs to the
    shift; invalid only drops the segment's minutes from minute totals,
    which are counted elsewhere. A segment still needs a parseable,
    forward start/end pair to define a boundary."""
    if row.get("excluded") is True:
        return False
    start = _as_datetime(row.get("fixed_start_at"))
    end = _as_datetime(row.get("fixed_end_at"))
    return start is not None and end is not None and end > start


def _is_night(start: datetime, end: datetime) -> bool:
    return end.date() > start.date() or start.hour >= NIGHT_START_HOUR


def _collect_frames(rows, factory_code=None, line_id=None, process_id=None):
    """Group usable segments into one frame per (calendar date, shift code).

    Returns {date: [frame, ...]}, frames sorted by (start, shift). Each
    frame carries its own segment bounds under "start"/"end" and its
    calendar date under "date"; counting bounds are derived separately
    by _counting_bounds. Rows of any date are collected: the resolver
    needs the neighbouring days to find the next shift's start."""
    groups: Dict[Any, List[Dict[str, Any]]] = {}
    for row in rows or []:
        if not isinstance(row, dict) or not _row_usable(row):
            continue
        day = _as_date(row.get("date"))
        if day is None:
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
        groups.setdefault((day, shift), []).append(row)
    by_date: Dict[Any, List[Dict[str, Any]]] = {}
    for (day, shift), members in groups.items():
        frame = {"shift": shift,
                 "start": min(_as_datetime(r.get("fixed_start_at")) for r in members),
                 "end": max(_as_datetime(r.get("fixed_end_at")) for r in members),
                 "date": day}
        by_date.setdefault(day, []).append(frame)
    for frames in by_date.values():
        frames.sort(key=lambda f: (f["start"], f["shift"]))
    return by_date


def _day_flag(by_date, rows, day, explicit):
    """Whether one calendar date has a shift calendar, as far as the
    caller can know: the explicit argument wins; otherwise a date with
    frames has one, a date whose rows were supplied but built no frame
    has none, and a date that was never supplied stays unknown (None)."""
    if explicit is not None:
        return bool(explicit)
    if by_date.get(day):
        return True
    for row in rows or []:
        if isinstance(row, dict) and _as_date(row.get("date")) == day:
            return False
    return None


def _counting_bounds(by_date, rows, frame, prev_day_has_calendar=None, next_day_has_calendar=None,
                     next_day_k1_start=None):
    """Counting bounds of one frame under the reading-assignment law.

    The frame counts readings in [its start, the next shift's start) on
    the same line, so a gap between two shifts belongs to the earlier
    one and the tail after the last shift belongs to the last one. Two
    edges need the neighbouring day's calendar state:
      - the day's first shift, when the previous day has NO calendar,
        also counts the readings of its own date before its start (they
        fall back to it), so its lower bound is 00:00 of its own date.
        Readings of the previous date never belong to it: from their own
        date the look-back reaches the day before that, not this shift.
      - the last known shift, when the next day has NO calendar, keeps
        counting the next day's readings (from that day it is the
        nearest previous shift), so its upper bound is 00:00 two days
        after its own date; the day after that looks back only one day
        and no longer reaches it.
    When a neighbouring day was never loaded (flag unknown), the frame
    keeps its own segment bounds — nothing is invented.

    Law C (GS E715): when the next day has a K1 frame (the caller passes
    its start as next_day_k1_start; None means no K1, the default and the
    old behaviour), the last known shift stops at its own segment end
    instead of stretching over the K1 window, so the tail is not counted
    twice. The cap is min(the bound above, the frame's own end); a frame
    whose own end is unknown (open end) keeps the bound above. When a
    later shift exists the frame is not the last one and the next shift's
    start stays the bound, K1 or not."""
    day = frame["date"]
    start, end = frame["start"], frame["end"]
    day_frames = by_date.get(day) or []
    if day_frames and frame["start"] == day_frames[0]["start"] and frame["shift"] == day_frames[0]["shift"]:
        if _day_flag(by_date, rows, day - timedelta(days=1), prev_day_has_calendar) is False:
            start = datetime.combine(day, time(0, 0))
    later = [f["start"] for frames in by_date.values() for f in frames if f["start"] > frame["start"]]
    if later:
        end = min(later)
    elif _day_flag(by_date, rows, day + timedelta(days=1), next_day_has_calendar) is False:
        end = datetime.combine(day + timedelta(days=2), time(0, 0))
    if not later and _as_datetime(next_day_k1_start) is not None and frame["end"] is not None:
        # Law C (GS E715): the next day has a K1 frame, so this last shift
        # stops at its own end instead of stretching over the K1 window.
        end = min(end, frame["end"])
    return start, end


def resolve_shift_frame(rows, *, work_date, selector, factory_code=None, line_id=None, process_id=None,
                        prev_day_has_calendar=None, next_day_has_calendar=None, next_day_k1_start=None,
                        day_start=None):
    """Resolve one shift frame from calendar rows.

    selector: {"kind": "code", "value": "<shift code>"} |
              {"kind": "ordinal", "value": 1|2|3} (by start time in the workday) |
              {"kind": "day"} | {"kind": "night"}
    Returns {"status", "shift", "start", "end"}; start/end are the
    counting bounds (see _counting_bounds) as naive local datetimes when
    status is "ok", else None. Rows may span neighbouring dates so the
    next shift's start can be found; prev_day_has_calendar /
    next_day_has_calendar state the neighbouring days' calendar state
    when the caller loaded them separately."""
    day = _as_date(work_date)
    if day is None or not isinstance(selector, dict):
        return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
    # E902: resolve the explicit day_start first: the midnight bound
    # below reuses the name `day_start`, so it must not shadow the
    # parameter. The safety bound is the next day's day start, not the
    # fixed WORKDAY_START (6, 0): an explicit day_start wins, else the
    # turn's day_start context, (6, 0) when the turn set none.
    _ds_hour, _ds_minute = _resolve_day_start(day_start)
    day_start = datetime.combine(day, time(0, 0))
    safety_end = datetime.combine(day + timedelta(days=1), time(_ds_hour, _ds_minute))
    by_date = _collect_frames(rows, factory_code, line_id, process_id)
    frames = by_date.get(day) or []
    if not frames:
        return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
    for frame in frames:
        # SP 02/11 H59 'Nhieu line' (GS E728): the shift belongs to the
        # workday of its registered calendar date (frame["date"]), not to
        # the day-start window, so a frame of D starting before the day
        # start of D is valid at its real start. The safety bound
        # [00:00 D, day-start D+1) only rejects a frame whose start
        # contradicts its registered date. GS E722(2)/E694: an end past
        # the day start of D+1 keeps the real calendar end (never
        # trimmed to the day start); a broken frame (end <= start)
        # stays ambiguous.
        if frame["end"] <= frame["start"] or frame["start"] < day_start or frame["start"] >= safety_end:
            return {"status": STATUS_AMBIGUOUS, "shift": frame["shift"], "start": None, "end": None}
    kind = selector.get("kind")
    selected = None
    if kind == "code":
        wanted = str(selector.get("value") or "").strip()
        for frame in frames:
            if frame["shift"] == wanted:
                selected = frame
                break
        if selected is None:
            return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
    elif kind == "ordinal":
        try:
            index = int(selector.get("value"))
        except (TypeError, ValueError):
            return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
        if not 1 <= index <= len(frames):
            return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
        selected = frames[index - 1]
    elif kind in ("day", "night"):
        matches = [f for f in frames if _is_night(f["start"], f["end"]) == (kind == "night")]
        if not matches:
            return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None}
        if len(matches) > 1:
            return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
        selected = matches[0]
    else:
        return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None}
    start, end = _counting_bounds(by_date, rows, selected, prev_day_has_calendar, next_day_has_calendar,
                                  next_day_k1_start=next_day_k1_start)
    return {"status": STATUS_OK, "shift": selected["shift"], "start": start, "end": end}


def shift_at(rows, moment, *, factory_code=None, line_id=None, process_id=None, next_day_k1_start=None):
    """Assign one reading time to its shift (owner law, 31/10).

    The reading belongs to the nearest shift of the same line whose
    start is <= the reading time, looking back at most one calendar day
    from the reading's own date; when no shift has started yet in that
    horizon it belongs to the first shift of the reading's own day.
    Returns {"status", "shift", "start", "end", "work_date"}: start/end
    are the assigned shift's counting bounds and work_date its calendar
    date as ISO text. No calendar in the horizon -> "no_calendar"."""
    when = _as_datetime(moment)
    if when is None:
        return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None, "work_date": None}
    by_date = _collect_frames(rows, factory_code, line_id, process_id)
    day = when.date()
    horizon = {day, day - timedelta(days=1)}
    candidates = [f for d, frames in by_date.items() if d in horizon for f in frames if f["start"] <= when]
    if candidates:
        latest = max(f["start"] for f in candidates)
        top = [f for f in candidates if f["start"] == latest]
        if len({f["shift"] for f in top}) > 1:
            return {"status": STATUS_AMBIGUOUS, "shift": None, "start": None, "end": None, "work_date": None}
        chosen = top[0]
    else:
        today_frames = by_date.get(day) or []
        if not today_frames:
            return {"status": STATUS_NO_CALENDAR, "shift": None, "start": None, "end": None, "work_date": None}
        chosen = today_frames[0]
    start, end = _counting_bounds(by_date, rows, chosen, next_day_k1_start=next_day_k1_start)
    return {"status": STATUS_OK, "shift": chosen["shift"], "start": start, "end": end,
            "work_date": chosen["date"].isoformat()}



# ------------------------------------------------------------------ E201: one current-shift frame
# Every path that asks "which shift is running / started today" resolves
# through current_shift_frame, so the frame and its source sentence can no
# longer disagree between callers. Source order, once, for all paths:
#   per-line calendar -> factory-level calendar -> K1 factory_config
#   -> default. A calendar read failure (rows None) is loi_lich, never
#   silently an empty calendar. Selection still uses shift_at /
# resolve_shift_frame above; only the bounds are read off the resolved
# frame itself (segment start, counting end capped at the next shift start
# on the same scope, raw segment end kept separately for het_ca).
SOURCE_CALENDAR = "lich"
SOURCE_FACTORY_CONFIG = "factory_config"
SOURCE_DEFAULT = "mac_dinh"
SOURCE_CALENDAR_ERROR = "loi_lich"
SOURCE_NO_SHIFT = "khong_co_ca"
DEFAULT_DAY_START = "06:00"
SHIFT_1_NAME = "SHIFT 1"


def _is_factory_row(row):
    """A row with no line (line_id None / '') is a factory-level row: it
    applies to every line that has no calendar of its own."""
    return isinstance(row, dict) and row.get("line_id") in (None, "")


def _scope_rows(rows, factory):
    """Rows of this factory: rows that carry a factory_code must match it;
    rows without one (built by the dem_serial path) are kept."""
    if not isinstance(rows, (list, tuple)):
        return []
    return [r for r in rows if isinstance(r, dict)
            and (r.get("factory_code") is None or factory is None
                 or r.get("factory_code") == factory)]


def _last_shift_end(rows, prev_day, line_id=None):
    """End of the last shift of `prev_day` in one scope (GS E703): the
    frame with the latest start that day, at its own segment end. Scope
    order is line -> factory: a named line's own rows win, factory-level
    rows are its fallback; with no line named, factory-level rows win
    over the pooled rows. None when the scope has no frame that day --
    in particular a last shift whose calendar end is missing builds no
    frame here (_collect_frames needs a start/end pair), so the caller
    keeps the configured hour (GS E694)."""
    if not rows:
        return None

    def _end(scope_rows):
        frames = _collect_frames(scope_rows).get(prev_day) or []
        return frames[-1]["end"] if frames else None

    if line_id:
        end = _end([r for r in rows if isinstance(r, dict) and r.get("line_id") == line_id])
        if end is not None:
            return end
        return _end([r for r in rows if _is_factory_row(r)])
    end = _end([r for r in rows if _is_factory_row(r)])
    if end is not None:
        return end
    return _end([r for r in rows if isinstance(r, dict)])


def k1_frame_start(day_start, day, now, rows=None, line_id=None):
    """The one K1 start (GS E703): the production-day start hour from
    the factory configuration, pushed later when the last shift of the
    previous calendar day in the same scope (line -> factory) ended
    after it, so a K1 window never re-counts the tail of yesterday's
    night shift (a 20:00-08:00 shift makes the next no-calendar day
    count from 08:00, not from 06:00). A previous day with no calendar,
    or whose last shift ended at or before the configured hour, keeps
    the configured hour. `now` before the configured start belongs to
    the previous production day, whose own previous day supplies the
    shift end. Every K1 caller resolves its start here. Returns a naive
    datetime."""
    hour = day_start[0] if isinstance(day_start, (list, tuple)) and len(day_start) == 2 else None
    hour = str(hour or "").strip()
    try:
        hh, mm = int(hour[:2]), int(hour[3:5])
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError
    except (ValueError, TypeError):
        hh, mm = 6, 0
    start = datetime(day.year, day.month, day.day, hh, mm)
    if now < start:
        start -= timedelta(days=1)
    prev_end = _last_shift_end(rows, start.date() - timedelta(days=1), line_id)
    if prev_end is not None and prev_end > start:
        start = prev_end
    return start


def law_c_k1_start(day_start, rows, frame_day, *, next_day_has_calendar=None,
                   factory_code=None, line_id=None, process_id=None):
    """Law C wiring (GS E719): the K1 start of the day after `frame_day`,
    or None when law C does not apply there.

    Law C applies only when the day after `frame_day` has NO calendar
    (the caller's explicit flag wins; otherwise the rows decide, the
    _day_flag rule) and a Factory Configuration day start was actually
    read: `day_start` must be the (hour, source) pair whose source is
    factory_config, the same pair dem_serial_service.current_shift_start
    receives from factory_day_start. No factory configuration (None, or
    a default-sourced pair) -> None, and the caller passes no K1, so the
    owner law of 31/10 keeps its bounds. The start itself comes from
    k1_frame_start for the next day (the E703 max rule applies: the last
    shift of `frame_day` ending after the configured hour pushes the K1
    start to that end); it is evaluated at the end of the next day, a
    moment at or after any configured start, so the result never rolls
    back to the previous production day. Exported for the production
    callers of resolve_shift_frame / shift_at (the app shift gate and
    the serial trace) so this decision lives once, here, next to
    _counting_bounds."""
    if not (isinstance(day_start, (list, tuple)) and len(day_start) == 2
            and day_start[1] == SOURCE_FACTORY_CONFIG):
        return None
    base = _as_date(frame_day)
    if base is None:
        return None
    nxt = base + timedelta(days=1)
    by_date = _collect_frames(rows, factory_code, line_id, process_id)
    if _day_flag(by_date, rows, nxt, next_day_has_calendar) is not False:
        return None
    return k1_frame_start(day_start, nxt, datetime.combine(nxt, time(23, 59)),
                          rows=rows, line_id=line_id)


def _k1_result(day_start, day, now, source, rows=None, line_id=None):
    """K1 frame (owner law 02/11): one SHIFT 1 for the whole production day,
    starting at the production-day start hour (GS E703: or at the end of
    yesterday's last shift in the same scope, when that is later -- see
    k1_frame_start). `source` is loi_lich for a failed calendar read,
    else the day_start source (factory_config) or mac_dinh. At 02:00 the
    day started yesterday at the same hour."""
    hour, src = (day_start if isinstance(day_start, (list, tuple)) and len(day_start) == 2
                 else (None, None))
    hour = str(hour or "").strip()
    try:
        hh, mm = int(hour[:2]), int(hour[3:5])
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError
    except (ValueError, TypeError):
        hour, src, hh, mm = DEFAULT_DAY_START, SOURCE_DEFAULT, 6, 0
    if src not in (SOURCE_FACTORY_CONFIG, SOURCE_DEFAULT, SOURCE_CALENDAR_ERROR):
        src = SOURCE_DEFAULT
    if source is not None:
        src = source
    start = k1_frame_start(day_start, day, now, rows=rows, line_id=line_id)
    return {"start": start, "end": start + timedelta(days=1), "segment_end": start + timedelta(days=1),
            "name": SHIFT_1_NAME, "source": src, "level": "k1", "per_line": {}, "factory": None}


def _day_start_moment(day_start, day):
    """The production-day start of `day` as a datetime: the day_start hour
    passed in (factory configuration), else DEFAULT_DAY_START. Parsed the
    same way as _k1_result; an unreadable hour falls back to the default."""
    hour = day_start[0] if isinstance(day_start, (list, tuple)) and len(day_start) == 2 else None
    hour = str(hour or "").strip()
    try:
        hh, mm = int(hour[:2]), int(hour[3:5])
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError
    except (ValueError, TypeError):
        hh, mm = 6, 0
    return datetime(day.year, day.month, day.day, hh, mm)


def _raw_frame(by_date, shift, day):
    for frame in by_date.get(day) or []:
        if frame["shift"] == shift:
            return frame
    return None


def _frame_bounds(by_date, rows, frame):
    """(start, counting end, raw segment end) of one resolved frame.
    The counting end is the next shift's start on the same scope (the
    reading-assignment law), else the segment's own end."""
    _start, end = _counting_bounds(by_date, rows, frame)
    later = [f["start"] for frames in by_date.values() for f in frames if f["start"] > frame["start"]]
    return frame["start"], (end if later else frame["end"]), frame["end"]


def _open_start(rows, moment, resolved_start):
    """Latest open-ended calendar start (a start with no known end, from
    dau_ca_ngay_lich) at or before `moment`, looking back at most one
    calendar day, when it is later than the shift already resolved (the
    resolved start here is shift_at's counting start, as in
    dem_serial_service._with_open_start). None when there is none."""
    horizon = {moment.date(), moment.date() - timedelta(days=1)}
    opens = [r for r in rows if r.get("open_end") and isinstance(r.get("fixed_start_at"), datetime)
             and r["fixed_start_at"] <= moment and r["fixed_start_at"].date() in horizon]
    if not opens:
        return None
    best = max(opens, key=lambda r: r["fixed_start_at"])
    if resolved_start is not None and resolved_start >= best["fixed_start_at"]:
        return None
    return best



def _resolve_scope(rows, day, moment, mode, day_start=None):
    """One scope's frame (one line's rows, or the factory-level rows) as
    {start, end, segment_end, name}, or None. mode 'current' assigns the
    reading time with shift_at; mode 'first' takes the day's first shift
    with resolve_shift_frame (ordinal 1). E668: in mode 'current' a
    previous-day shift whose segment has already ended resolves to None
    (no shift running now), never to the ended shift."""
    if mode == "first":
        resolved = resolve_shift_frame(rows, work_date=day, selector={"kind": "ordinal", "value": 1})
        if resolved.get("status") != "ok" or resolved.get("shift") is None:
            return None
        by_date = _collect_frames(rows)
        frame = _raw_frame(by_date, resolved["shift"], day)
        if frame is None:
            return None
        start, end, seg_end = _frame_bounds(by_date, rows, frame)
        opened = _open_start(rows, moment, None)
        if opened is not None and opened["fixed_start_at"].date() == day \
                and opened["fixed_start_at"] < start:
            return {"start": opened["fixed_start_at"], "end": None, "segment_end": None,
                    "name": opened.get("shift") or ""}
        return {"start": start, "end": end, "segment_end": seg_end, "name": resolved["shift"]}
    by_date = _collect_frames(rows)
    today_has_calendar = bool(by_date.get(day) or [])
    resolved = shift_at(rows, moment)
    if resolved.get("status") != "ok" or resolved.get("start") is None:
        opened = _open_start(rows, moment, None)
        if opened is None:
            return None
        if opened["fixed_start_at"].date() < day and not today_has_calendar \
                and moment >= _day_start_moment(day_start, day):
            # GS E694 choice C: an open-ended shift of the previous day has
            # no calendar end, so it stops at today's day start; past that,
            # today has no calendar and the caller falls back to K1.
            return None
        return {"start": opened["fixed_start_at"], "end": None, "segment_end": None,
                "name": opened.get("shift") or ""}
    frame = _raw_frame(by_date, resolved["shift"], _as_date(resolved.get("work_date")))
    if frame is None:
        return None
    start, end, seg_end = _frame_bounds(by_date, rows, frame)
    opened = _open_start(rows, moment, resolved["start"])
    if opened is not None:
        if opened["fixed_start_at"].date() < day and not today_has_calendar \
                and moment >= _day_start_moment(day_start, day):
            return None
        return {"start": opened["fixed_start_at"], "end": None, "segment_end": None,
                "name": opened.get("shift") or ""}
    # E668 (GS E668 (2), owner laws 4.5 + H69): the reading-assignment law
    # (shift_at) names the nearest shift that started at or before
    # `moment`, looking back one day — but a *running* shift is different
    # from an assigned reading. When the resolved shift belongs to the
    # previous day and its segment has already ended, no shift is running
    # now and no shift of the asked day has started yet, so this scope
    # resolves to nothing instead of stretching the previous night's shift
    # over a 24.5-hour window. A previous-day shift still running at
    # `moment` (segment end after `moment`) keeps resolving to it, and a
    # shift of the asked day that already ended keeps its counting frame
    # (4.5 (4)): only a previous-day resolution can reach this branch,
    # because a shift of the asked day starting at or before `moment`
    # would have been picked by shift_at instead.
    if (_as_date(resolved.get("work_date")) is not None
            and _as_date(resolved.get("work_date")) < day
            and frame["end"] is not None and frame["end"] <= moment):
        return None
    if frame["date"] < day and not today_has_calendar:
        # GS E694 choice C: the last shift of the previous day ends at its
        # own calendar end (its fixed_end_at), not at a next shift's start --
        # there is no next shift when today has no calendar. Once that end
        # has passed, no shift of this scope is running today: return None
        # so current_shift_frame falls back to today's K1 frame.
        counting_end = seg_end if seg_end is not None else _day_start_moment(day_start, day)
        if moment >= counting_end:
            return None
        end = counting_end
    return {"start": start, "end": end, "segment_end": seg_end, "name": resolved["shift"]}


def _resolve_het(rows, day, moment):
    """The het_ca shift on merged rows (the old _shift_window rule): the
    shift containing `moment` wins; with none containing, the earliest
    shift of `day` wins; with no segment that day, a previous-day shift
    still running at `moment` wins; else None (the caller asks back,
    never a K1 frame). Raw segment bounds, not counting bounds."""
    usable = []
    for r in rows:
        if not _row_usable(r):
            continue
        start, end = _as_datetime(r.get("fixed_start_at")), _as_datetime(r.get("fixed_end_at"))
        usable.append((start, end, str(r.get("shift") or ""), _as_date(r.get("date")), r))

    def _chain(chosen):
        # GS E828 (D): one shift may be stored as several contiguous raw
        # segments (a night shift split at midnight). het_ca means the
        # shift's REAL frame, so walk the same shift's segments on the
        # same line in both directions while they touch exactly; the raw
        # bounds of a single segment are not the shift's bounds.
        start, end = chosen[0], chosen[1]
        line = str(chosen[4].get("line_id") or "")
        for _ in range(len(usable)):
            nxt = [u for u in usable if u[2] == chosen[2] and u[0] == end
                   and str(u[4].get("line_id") or "") == line and u[1] > end]
            if not nxt:
                break
            end = min(u[1] for u in nxt)
        for _ in range(len(usable)):
            prv = [u for u in usable if u[2] == chosen[2] and u[1] == start
                   and str(u[4].get("line_id") or "") == line and u[0] < start]
            if not prv:
                break
            start = max(u[0] for u in prv)
        return start, end

    day_rows = [u for u in usable if u[3] == day]
    if day_rows:
        containing = [u for u in day_rows if u[0] <= moment < u[1]]
        chosen = min(containing or day_rows, key=lambda u: (u[0], u[2]))
        start, end = _chain(chosen)
        return {"start": start, "end": end, "segment_end": end, "name": chosen[2],
                "level": "factory" if _is_factory_row(chosen[4]) else "line"}
    prev_rows = [u for u in usable if u[3] == day - timedelta(days=1)]
    containing = [u for u in prev_rows if u[0] <= moment < u[1]]
    if not containing:
        return None
    chosen = min(containing, key=lambda u: (u[0], u[2]))
    start, end = _chain(chosen)
    return {"start": start, "end": end, "segment_end": end, "name": chosen[2],
            "level": "factory" if _is_factory_row(chosen[4]) else "line"}



def current_shift_frame(rows, *, factory, day, now, day_start=None, mode="current"):
    """The single current-shift frame for one factory and day.

    rows: warehouse-style calendar rows (factory_code, line_id, process_id,
    date, shift, fixed_start_at, fixed_end_at, excluded; line_id None/''
    = factory-level), spanning `day` and the previous day, or None when
    the calendar read itself failed. day_start: (hour 'HH:MM', source)
    from the factory configuration, or None for the 06:00 default.
    mode: 'current' (shift running at `now`), 'first' (day's first shift),
    'het' (the het_ca shift, merged rows).
    Returns {start, end, segment_end, name, source, level, per_line,
    factory}: source is 'lich' when any calendar frame was used,
    'factory_config' / 'mac_dinh' for the K1 fallback, 'loi_lich' for a
    failed read; per_line maps each line with a calendar to its frame
    (level 'line', or 'factory' when it falls back to the factory frame);
    factory is the factory-level frame or None. 'het' returns None when
    no shift resolves (the caller asks back) and per_line is {} there.
    'khong_co_ca' (E668) when a calendar exists but no shift is running
    now: start/end/segment_end/name are None and per_line is {} there."""
    moment = _as_datetime(now)
    work_day = _as_date(day)
    if moment is None:
        # Callers pass the Vietnam moment (gio_vn); never fall back to the host clock (B61 / B64-2).
        raise ValueError("current_shift_frame needs a datetime or ISO 'now', got %r" % (now,))
    if work_day is None:
        work_day = moment.date()
    if mode == "het":
        if rows is None:
            return None
        found = _resolve_het(_scope_rows(rows, factory), work_day, moment)
        if found is None:
            return None
        found.update({"source": SOURCE_CALENDAR, "per_line": {}, "factory": None})
        return found
    if rows is None:
        return _k1_result(day_start, work_day, moment, SOURCE_CALENDAR_ERROR)
    scoped = _scope_rows(rows, factory)
    factory_rows = [r for r in scoped if _is_factory_row(r)]
    factory_frame = _resolve_scope(factory_rows, work_day, moment, mode, day_start=day_start)
    if factory_frame is not None:
        factory_frame["level"] = "factory"
    per_line = {}
    for line in sorted({r.get("line_id") for r in scoped if not _is_factory_row(r)}, key=str):
        scope = [r for r in scoped if r.get("line_id") == line]
        frame = _resolve_scope(scope, work_day, moment, mode, day_start=day_start)
        if frame is None and factory_frame is not None:
            frame = dict(factory_frame)
        elif frame is not None:
            frame["level"] = "line"
        if frame is not None:
            per_line[line] = frame
    if per_line:
        top = min(per_line.values(), key=lambda f: (f["start"], f["name"]))
        return {"start": top["start"], "end": top["end"], "segment_end": top["segment_end"],
                "name": top["name"], "source": SOURCE_CALENDAR, "level": top["level"],
                "per_line": per_line, "factory": factory_frame}
    if factory_frame is not None:
        return {"start": factory_frame["start"], "end": factory_frame["end"],
                "segment_end": factory_frame["segment_end"], "name": factory_frame["name"],
                "source": SOURCE_CALENDAR, "level": "factory", "per_line": {},
                "factory": factory_frame}
    # E668 (GS E668 (2)): in mode 'current' only, a calendar exists for
    # the asked day or the previous day but no scope has a shift running
    # now — the previous day's shift has ended and the asked day has
    # none — so there is no running shift. Report that explicitly
    # instead of falling back to the K1 default frame: K1 applies only
    # when neither day has a calendar at all. Mode 'first' keeps the K1
    # fallback (GS: unchanged). The shape stays the same (callers index
    # the dict directly), with empty bounds.
    _by_date = _collect_frames(scoped)
    if mode == "current" and (_by_date.get(work_day)
                              or _by_date.get(work_day - timedelta(days=1))):
        return {"start": None, "end": None, "segment_end": None, "name": None,
                "source": SOURCE_NO_SHIFT, "level": None, "per_line": {}, "factory": None}
    src = day_start[1] if isinstance(day_start, (list, tuple)) and len(day_start) == 2 else None
    return _k1_result(day_start, work_day, moment, src or SOURCE_DEFAULT, rows=scoped)
