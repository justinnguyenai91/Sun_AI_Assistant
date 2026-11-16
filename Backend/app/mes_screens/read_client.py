# -*- coding: utf-8 -*-
"""Read-only MES screen API client (work 7.2, slice A).

One entry point, read_screen_api, performs a single catalog-approved GET
through the shared MES gateway (app.adapters.mes_gateway.request), which
already enforces the per-turn auth plan (auth_plan.kiem_luot_mes), the
response cache, the concurrency cap and request-side secret scrubbing.
This module never opens its own HTTP client and never sends a method
other than GET: the function does not accept a method parameter at all.

A call is allowed only when the (factory, screen_code) pair is in the 7.1
catalog and the requested path_template matches an API of that screen
whose callable flag is True (method GET, no masked "{x}" segment left).
Anything else raises ReadBlocked with a machine-readable reason and the
gateway is never called.

Secret handling: the caller's headers (the asking user's token) are
passed to the gateway exactly as given; this module never substitutes a
service token. Log lines go through mes_gateway.log_an_toan, which keeps
only the URL without its query and the parameter NAMES, never values and
never headers.

Slice C adds the approved per-question limits: at most MAX_CALLS_PER_TURN
calls per turn (a ContextVar counter, reset where the screen flow starts;
the next call raises ReadBlocked "turn_call_limit" before the gateway),
a page-size cap at the one shared mes_cau_hinh.PAGE_SIZE, and one
structured log line for EVERY call (blocked ones and ones where the
gateway raises included) naming the
asker, the method, the path template, the HTTP status and the duration.
The gateway scrubs secrets on the request side only, so
the response body is passed through the existing mes_token.scrub_secrets
filter (with the turn's secret values from mes_token.bi_mat_luot) before
it is returned; no new filter is written here.
"""
import contextvars
import json
import logging
import os
import re
import time

from app.adapters import mes_cau_hinh, mes_gateway, mes_token
from app.dw import gio_vn
from app.mes_screens.catalog import load_catalog
from app.mes_screens.role_screens import RoleScreens  # noqa: F401  (gate type)

logger = logging.getLogger(__name__)

# Path segments that mark a write/action endpoint even when the catalog
# row claims GET. The catalog method column comes from observed traffic
# and cannot be trusted on its own: MES exposes action endpoints over GET
# (for example .../saveAll), so a read-only client must refuse any path
# whose segment names a mutation, whatever the catalog says. Matching is
# per path segment (split on "/"), then per word inside the segment
# (kebab-case, snake_case and camelCase boundaries), case-insensitively,
# so a read word that merely contains one of these as a substring (for
# example "address") is not blocked.
WRITE_PATH_TOKENS = frozenset({
    "create", "insert", "add", "update", "modify", "edit", "save",
    "delete", "remove", "upload", "import", "approve", "confirm",
    "cancel", "register", "execute",
})

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NON_WORD = re.compile(r"[^A-Za-z0-9]+")


class ReadBlocked(Exception):
    """The read was refused before any gateway call.

    reason is one of: unknown_screen, unknown_api, not_get, masked_path,
    write_path, unknown_param, no_base_url, turn_call_limit,
    screen_disabled, role_unknown, no_role_permission.
    """

    def __init__(self, reason, detail=""):
        self.reason = reason
        super().__init__(reason if not detail else "%s: %s" % (reason, detail))


def hoi_man_hinh_enabled():
    """Whether MES screen reads are enabled (flag HOI_MAN_HINH, default off).

    Same env-flag idiom as dw_reader DW_READ_ENABLED. The value is read
    at call time so one process can toggle it per question turn.
    """
    return str(os.getenv("HOI_MAN_HINH") or "").strip().lower() in ("1", "true", "yes", "on")


# --- Work 7.2 slice C: per-turn call limit, page-size cap, call log -----
MAX_CALLS_PER_TURN = 3
MAX_PAGE_SIZE = mes_cau_hinh.PAGE_SIZE
# Page-size parameter names, measured on the packaged catalog CSV (the
# tham_so column): "size" appears on 288 APIs and "limit" on 1;
# "pageSize" is the other spelling MES screens use. "page" is the page
# INDEX, not a size, and "pageName" is a screen label: neither is capped.
PAGE_SIZE_PARAMS = frozenset({"size", "pageSize", "limit"})

_TURN_CALLS = contextvars.ContextVar("sun_screen_turn_calls", default=0)


def reset_turn_calls():
    """Start a new question turn: the screen-call counter goes back to 0.

    Called where the screen flow starts (screen_plan.plan_screen_read).
    The counter is a ContextVar, so parallel turns (asyncio tasks) each
    keep their own count.
    """
    _TURN_CALLS.set(0)


def turn_calls():
    """How many screen MES calls the current turn has already made."""
    return _TURN_CALLS.get()


def _asker_name():
    """The asking user's name from the turn context that already exists:
    the usage meter's current request (user_name / user_id). No new
    source is created; an unset context logs an empty name."""
    try:
        from app.usage import meter
        ctx = meter.current_request() or {}
    except Exception:
        return ""
    return str(ctx.get("user_name") or ctx.get("user_id") or "")


def _log_call(path_template, params, status, started, blocked_reason=None,
              error_name=None):
    """One structured log line for one screen MES call (slice C rule c).

    Names the asker, the method (always GET here), the path TEMPLATE
    (through log_an_toan: no query, parameter NAMES only, never values),
    the HTTP status (empty when blocked before the gateway or when the
    gateway raised), the wall time and the duration. For a raised call
    only the exception CLASS name is added (error=<class>): the exception
    message is never logged, because it can contain the URL with its
    query. Headers, tokens and the response body never reach this line.
    """
    line = "MES screen call asker=%s method=GET %s status=%s time=%s duration_ms=%d" % (
        _asker_name(),
        mes_gateway.log_an_toan(url=path_template, params=params),
        "" if status is None else status,
        gio_vn.bay_gio().isoformat(),
        int((time.monotonic() - started) * 1000),
    )
    if blocked_reason is not None:
        line += " blocked=%s" % blocked_reason
    if error_name is not None:
        line += " error=%s" % error_name
    logger.info(line)


def _cap_page_size(params):
    """Cap page-size parameters at MAX_PAGE_SIZE, on a copy.

    Returns (capped_params, capped_names): a NEW dict with the capped
    values and the names that were capped. The caller's dict is never
    mutated. A parameter that is absent is never added (the plan stays
    the single place that fills parameters); a non-numeric value is
    left as sent.
    """
    capped_params = dict(params or {})
    capped = []
    for name in sorted(PAGE_SIZE_PARAMS):
        if name not in capped_params:
            continue
        try:
            value = float(capped_params[name])
        except (TypeError, ValueError):
            continue
        if value > MAX_PAGE_SIZE:
            capped_params[name] = MAX_PAGE_SIZE
            capped.append(name)
    return capped_params, capped


def _segment_words(segment):
    words = []
    for part in _NON_WORD.split(segment):
        if part:
            words.extend(w.lower() for w in _CAMEL_BOUNDARY.sub(" ", part).split())
    return words


def write_path_token(path_template):
    """Return the write token found in a path, or None when it is a read path."""
    for segment in str(path_template).split("/"):
        for word in _segment_words(segment):
            if word in WRITE_PATH_TOKENS:
                return word
    return None


_default_catalog = None


def _catalog_or_default(catalog):
    global _default_catalog
    if catalog is not None:
        return catalog
    if _default_catalog is None:
        _default_catalog = load_catalog()
    return _default_catalog


def _parse_body(resp):
    text = getattr(resp, "text", "") or ""
    try:
        return json.loads(text)
    except ValueError:
        return text


async def read_screen_api(factory, screen_code, path_template, params, headers, *, catalog=None, role_screens):
    """Call one whitelisted screen API with GET and return its body.

    Returns {"status", "data", "path", "missing_required"}. A non-200
    status is returned as the gateway reported it, never swallowed.
    missing_required lists catalog parameters flagged required_candidate
    that were not sent; a missing candidate never blocks the call (it is
    only a candidate, slice 7.3 asks the user instead).

    Raises ReadBlocked (gateway not called) for a screen or API outside
    the catalog, a non-callable API, a write path, a parameter name
    the catalog does not list for this API, or no_base_url when the
    factory has no base URL, or turn_call_limit when the turn already
    used its MAX_CALLS_PER_TURN calls. When the HOI_MAN_HINH flag is off
    the read is refused as screen_disabled before anything else, so no
    MES call is made. When the flag is on, the caller's role screens
    (role_screens, a RoleScreens or None, keyword-only and required)
    are checked next, before the catalog: None refuses the read as
    role_unknown, and a screen_code outside role_screens.screens
    refuses it as no_role_permission. The check order is
    screen_disabled, role_unknown, no_role_permission, then the
    catalog reasons (unknown_screen, unknown_api, ...). Page-size parameters above
    MAX_PAGE_SIZE are capped before the gateway call and the capped
    names are returned in page_size_capped. Every call, blocked ones
    and ones where the gateway raises (for example a network error after
    its retries) included, writes exactly one structured log line
    (_log_call); a raised call is logged with an empty status and
    error=<exception class name> and the exception is re-raised
    unchanged. The gateway is called with the full URL
    built by mes_cau_hinh.factory_absolute_url (factory base + the
    catalog path as observed from the server root, no API prefix);
    the returned "path" stays the catalog path_template, so no host
    leaks into the answer. The write-path scan runs
    before the catalog flags so the reason names the write risk even
    when the row is also not_get or masked_path.
    """
    started = time.monotonic()
    params = dict(params or {})
    try:
        if not hoi_man_hinh_enabled():
            raise ReadBlocked("screen_disabled", "HOI_MAN_HINH is off")
        if role_screens is None:
            raise ReadBlocked("role_unknown", "no role screens for this turn")
        if screen_code not in role_screens.screens:
            raise ReadBlocked("no_role_permission", str(screen_code))
        cat = _catalog_or_default(catalog)
        screen = cat.get(factory, screen_code)
        if screen is None:
            raise ReadBlocked("unknown_screen", "%s/%s" % (factory, screen_code))
        api = None
        for candidate in screen.apis:
            if candidate.path_template == path_template:
                api = candidate
                break
        if api is None:
            raise ReadBlocked("unknown_api", str(path_template))
        token = write_path_token(path_template)
        if token is not None:
            raise ReadBlocked("write_path", "%s in %s" % (token, path_template))
        if api.blocked_reason is not None:
            raise ReadBlocked(api.blocked_reason, str(path_template))
        allowed = {p.name for p in api.params}
        for name in params:
            if name not in allowed:
                raise ReadBlocked("unknown_param", str(name))
        missing = [p.name for p in api.params
                   if p.required_candidate and p.name not in params]
        from app.planner.factory_registry import api_code

        url = mes_cau_hinh.factory_absolute_url(os.environ, api_code(factory), path_template, api_code)
        if not url:
            raise ReadBlocked("no_base_url", str(factory))
        params, capped = _cap_page_size(params)
        count = _TURN_CALLS.get() + 1
        _TURN_CALLS.set(count)
        if count > MAX_CALLS_PER_TURN:
            raise ReadBlocked("turn_call_limit",
                              "turn already used %d MES calls" % MAX_CALLS_PER_TURN)
        resp = await mes_gateway.request("GET", url, params=params, headers=headers)
    except ReadBlocked as exc:
        _log_call(path_template, params, None, started, blocked_reason=exc.reason)
        raise
    except Exception as exc:
        # The gateway call may already have gone out to MES (the gateway
        # re-raises network errors after its retries), so this path owes
        # the log its one line too: empty status, the exception class
        # name only, never its message. The exception is re-raised
        # unchanged; the return behaviour does not change.
        _log_call(path_template, params, None, started,
                  error_name=type(exc).__name__)
        raise
    _log_call(path_template, params, resp.status_code, started)
    data = mes_token.scrub_secrets(_parse_body(resp), mes_token.bi_mat_luot(headers))
    return {
        "status": resp.status_code,
        "data": data,
        "path": path_template,
        "missing_required": missing,
        "page_size_capped": capped,
    }
