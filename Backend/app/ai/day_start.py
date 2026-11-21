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
from contextvars import ContextVar, Token
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_DAY_START: Tuple[int, int] = (6, 0)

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
