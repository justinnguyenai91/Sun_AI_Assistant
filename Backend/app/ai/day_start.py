"""Production-day start for one enquiry turn (E902).

The single clock anchor every production-day reader consults: the
factory's day-start time as an (hour, minute) pair, held in a
context variable so one turn sets it once and every reader in that
turn sees the same value, while concurrent turns (asyncio tasks)
keep their own value. No I/O, no MES call, stdlib only.

The value is set from the one source of truth, the ('HH:MM', source)
pair of dem_serial_service.factory_day_start, by the caller that owns
the turn (a later round wires it in app.py); until then every reader
sees the default (6, 0) and behaves exactly as before. is_set() tells
whether a value was explicitly set in this context: an explicit
'06:00' counts as set, the unset default does not, and a malformed
value leaves it unset.
"""
import logging
import threading
import time
import weakref
from contextvars import ContextVar, Token
from typing import Any, Dict, Optional, Tuple

from app.dw import gio_vn

logger = logging.getLogger(__name__)

DEFAULT_DAY_START: Tuple[int, int] = (6, 0)

# E928: the one shared memo for Factory Configuration day starts. It
# replaces the two permanent per-service caches
# (dem_serial_service._FACTORY_DAY_START_CACHE and
# oee_service._FACTORY_START_HOUR_CACHE): a factory that changes its start
# hour is picked up after the TTL instead of only after a restart, and two
# turns for one factory on one day share a single configuration read.
# Only a real configuration value is stored; errors and the default are
# never cached, so a failed read is retried on the next turn.
# The memo is keyed by the service object as well as (factory, workday):
# a fresh service (a fresh fake in tests, a re-created service) must never
# inherit another service's configuration — the old per-service caches had
# exactly that isolation, and the shift-gate and declaration-error tests pin
# it (a raising service must raise, not read a stale memo). In production
# the OEE service is a process singleton, so turns still share one read.
FACTORY_DAY_START_TTL_SECONDS = 600

# Injectable clocks (module attributes, patched by tests so no test sleeps):
# _MONOTONIC supplies the TTL clock, _TODAY supplies the workday key. The
# workday comes from the one shared VN clock (app.dw.gio_vn): no hand-rolled
# +7 offset lives here, and tests fake the clock by patching gio_vn.bay_gio.
_MONOTONIC = time.monotonic
_TODAY = lambda: gio_vn.hom_nay()  # noqa: E731 - one-line callable, patched by tests

_FACTORY_DAY_START_MEMO: "weakref.WeakKeyDictionary[Any, Dict[Tuple[str, str], Tuple[Tuple[str, str], float]]]" = (
    weakref.WeakKeyDictionary()
)
_FACTORY_DAY_START_MEMO_LOCK = threading.Lock()


def _now_monotonic() -> float:
    return _MONOTONIC()


def _factory_day_start_key(factory) -> Tuple[str, str]:
    # One factory has two spellings in this codebase: the routing key
    # ('TMS') and the MES API code the shift gate passes ('FAC01'). Both
    # name the same factory and the same configuration, so the memo key
    # uses the API code; without this the gate's read and the data path's
    # read miss each other and one turn pays twice (E722 (i)).
    raw = str(factory or "").strip().upper()
    try:
        from app.planner.factory_registry import api_code as _api_code_key

        raw = _api_code_key(raw) or raw
    except Exception:  # noqa: BLE001 - registry unavailable: the raw code is the key
        pass
    return (raw, _TODAY().isoformat())


def _memo_for(svc):
    try:
        return _FACTORY_DAY_START_MEMO.get(svc)
    except TypeError:  # not weak-referenceable / not hashable: no memo
        return None


def get_cached_factory_day_start(svc, factory) -> Optional[Tuple[str, str]]:
    """The memoized (hour, source) pair for this service, factory and
    workday, or None on a miss or after the TTL. Expired entries are
    dropped."""
    key = _factory_day_start_key(factory)
    with _FACTORY_DAY_START_MEMO_LOCK:
        per_svc = _memo_for(svc)
        if not per_svc:
            return None
        entry = per_svc.get(key)
        if entry is None:
            return None
        pair, expires = entry
        if _now_monotonic() >= expires:
            del per_svc[key]
            return None
        return pair


def set_cached_factory_day_start(svc, factory, pair) -> None:
    """Memoize a real (hour, source) pair for this service, factory and
    workday."""
    if pair is None:
        return
    key = _factory_day_start_key(factory)
    with _FACTORY_DAY_START_MEMO_LOCK:
        try:
            per_svc = _FACTORY_DAY_START_MEMO.setdefault(svc, {})
        except TypeError:  # not weak-referenceable / not hashable: no memo
            return
        per_svc[key] = (pair, _now_monotonic() + FACTORY_DAY_START_TTL_SECONDS)


def clear_cached_factory_day_starts() -> None:
    """Drop every memoized factory day start (tests, and only tests)."""
    with _FACTORY_DAY_START_MEMO_LOCK:
        _FACTORY_DAY_START_MEMO.clear()

_DAY_START: ContextVar[Optional[Tuple[int, int]]] = ContextVar("day_start", default=None)


def parse_day_start(value) -> Optional[Tuple[int, int]]:
    """'HH:MM' -> (hour, minute), else None. No exception, no logging."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    hour, minute = int(parts[0]), int(parts[1])
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    return hour, minute


def current_day_start() -> Tuple[int, int]:
    """The day-start (hour, minute) of this turn; (6, 0) when unset."""
    return _DAY_START.get() or DEFAULT_DAY_START


def is_set() -> bool:
    """True only when set_day_start() ran in this context and was not reset.

    Determined by whether a value was explicitly set, never by comparing
    the value with DEFAULT_DAY_START: an explicit '06:00' is set, while
    the unset default (6, 0) is not. A malformed value leaves it unset.
    """
    return _DAY_START.get() is not None


def set_day_start(value) -> Token:
    """Set the day-start of this turn from 'HH:MM'; returns the reset token.

    A malformed value keeps the default (6, 0), leaves is_set() False,
    and logs exactly one warning naming only the failure kind, never
    the offending value.
    """
    parsed = parse_day_start(value)
    if parsed is None:
        logger.warning("day_start_invalid_format")
        return _DAY_START.set(None)
    return _DAY_START.set(parsed)


def reset(token: Token) -> None:
    """Restore the day-start to the value before set_day_start(token)."""
    _DAY_START.reset(token)
