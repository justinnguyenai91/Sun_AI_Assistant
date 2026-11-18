# -*- coding: utf-8 -*-
"""Follow-up grouping dimensions (E312).

Pure helper: merge the dimensions of the table currently on screen
with the dimensions of the follow-up ticket, according to the
ticket's dims_mode field. The meaning comes from the ticket only;
this module never reads the user question and never guesses from
any input string.

Modes (GS E601 approved names):
  'add'     keep the screen dimensions, then append the ticket
            dimensions that are not already present, at most 2 total.
  'replace' keep the ticket dimensions verbatim (current behaviour).
  ''        no mode stated: same as 'replace' (current behaviour).

Time dimensions follow the existing rules: this module adds none
and invents no month/date dimension; a time dimension only survives
when it is already on the screen or in the ticket.

Wiring is NOT done here (tool_selector.py / app.py are held by M3,
see CAN-S2 in XONG.txt): the caller is expected to call
merge_follow_up_dims() at tool_selector:2976 when the turn is a
follow-up and the mode is 'add'.
"""

_MODES = ("add", "replace")


def _as_dim_list(dims):
    """Normalise one dimension value to a deduped list of names."""
    if dims is None:
        return []
    if isinstance(dims, str):
        dims = [dims]
    if not isinstance(dims, (list, tuple)):
        return []
    out = []
    for dim in dims:
        if not isinstance(dim, str):
            continue
        name = dim.strip()
        if name and name not in out:
            out.append(name)
    return out


def read_dims_mode(khung_or_ticket):
    """Read dims_mode from a frame or ticket dict.

    Returns 'add', 'replace', or '' when the field is missing,
    empty, or holds any other value. Only the dict field is read.
    """
    if not isinstance(khung_or_ticket, dict):
        return ""
    value = khung_or_ticket.get("dims_mode")
    if value is None:
        nested = khung_or_ticket.get("khung")
        if isinstance(nested, dict):
            value = nested.get("dims_mode")
    if not isinstance(value, str):
        return ""
    mode = value.strip().lower()
    return mode if mode in _MODES else ""


# Alias kept for the Vietnamese spelling used in the brief (doc = read).
doc_dims_mode = read_dims_mode


def merge_follow_up_dims(ticket_dims, screen_dims, allowed, mode):
    """Merge ticket dimensions with screen dimensions.

    ticket_dims: dimensions of the follow-up ticket.
    screen_dims: dimensions of the table currently on screen.
    allowed: dimensions allowed for this tool; a dimension not in
        this list is dropped in 'add' mode.
    mode: 'add', 'replace', or '' (see module docstring).

    'replace' / '': the ticket dimensions are returned verbatim,
    exactly as today, with no allowed-list filtering and no cap
    applied here (the caller still caps at 2 downstream).
    """
    ticket = _as_dim_list(ticket_dims)
    if not isinstance(mode, str) or mode.strip().lower() != "add":
        return list(ticket)
    allowed_set = set(_as_dim_list(allowed))
    screen = [dim for dim in _as_dim_list(screen_dims) if dim in allowed_set]
    merged = list(screen)
    for dim in ticket:
        if dim in allowed_set and dim not in merged:
            merged.append(dim)
    return merged[:2]
