# -*- coding: utf-8 -*-
"""Find catalog screens from a verbatim screen span (work 4.11, slice B).

The input `screen` is the verbatim screen span from the selector ticket
(the 'screen' argument of the selector ticket, a passage the LLM copied
word for word). It is NOT the user's raw sentence: this module never
receives the full question, never parses a date, a period or a material
code out of text, and never guesses. There is no time parsing anywhere
in app/mes_screens.

Matching is straightforward, with no I/O, no fuzzy match and no guessing:

- the span stripped of surrounding whitespace equals a screen code
  (compared case-insensitively, codes are ASCII alphanumerics), or
- the span with collapsed whitespace equals a screen's full English menu
  label (compared case-insensitively), or
- the span with collapsed whitespace equals the last segment of a
  screen's full English menu label (the part after the last '>',
  compared case-insensitively). Only a whole segment matches: a part
  of it, or a middle segment of the path, matches nothing.
- a screen code appears as a whole token inside the span (tokens are
  split on non-alphanumerics). This last rule exists so a span that
  carries extra words around the copied code still resolves to that one
  screen; the extra words are never read for anything else.

find_screens returns every matching (factory, Screen) pair, sorted by
(factory, screen code), so the caller can see ambiguity instead of
silently picking one. `factory` restricts the search to one factory.
`allowed_codes` restricts it to a set of screen codes (the role's
screens); a screen outside that set is simply not returned.
"""
import re

_TOKEN_SPLIT = re.compile(r"[^A-Za-z0-9]+")
_WHITESPACE = re.compile(r"\s+")


def _norm_text(text):
    """Collapse whitespace and casefold, for menu-label comparison."""
    return _WHITESPACE.sub(" ", str(text or "").strip()).casefold()


def _tokens(text):
    """Whole alphanumeric tokens of a span, upper-cased."""
    return [t.upper() for t in _TOKEN_SPLIT.split(str(text or "")) if t]


def _last_menu_segment(menu_en):
    """Last '>' segment of a menu path, normalised; '' when empty."""
    return _norm_text(str(menu_en or "").split(">")[-1])


def find_screens(screen, catalog, factory=None, allowed_codes=None):
    """Return [(factory, Screen)] matching the verbatim span `screen`.

    The result is sorted by (factory, screen code) and holds at most one
    entry per (factory, screen code). An empty or blank span matches
    nothing. When several screens match, all of them are returned; the
    caller (screen_plan) asks the user instead of guessing.
    """
    span = str(screen or "").strip()
    if not span:
        return []
    factory_key = str(factory).strip() if factory else None
    allowed = None
    if allowed_codes is not None:
        allowed = {str(c).strip().upper() for c in allowed_codes}
    span_code = span.upper()
    span_label = _norm_text(span)
    span_tokens = set(_tokens(span))
    found = {}
    for (fac, code), scr in catalog.screens.items():
        if factory_key is not None and fac != factory_key:
            continue
        if allowed is not None and code.upper() not in allowed:
            continue
        menu_label = _norm_text(scr.menu_en)
        last_label = _last_menu_segment(scr.menu_en)
        if code.upper() == span_code:
            found[(fac, code)] = scr
        elif menu_label and menu_label == span_label:
            found[(fac, code)] = scr
        elif last_label and last_label == span_label:
            found[(fac, code)] = scr
        elif code.upper() in span_tokens:
            found[(fac, code)] = scr
    return [(fac, found[(fac, code)])
            for (fac, code) in sorted(found)]
