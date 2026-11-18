# -*- coding: utf-8 -*-
"""Answer one screen question through the MES screen APIs (work 4.11).

One entry point, answer_screen_question, runs the five steps of design
4.8 section 3 and returns a structured result (a plain dict, never
user-facing text; wording the answer is layer C's job):

  a. get_role_screens for the asking user (first use; cached per
     session inside role_screens). RoleUnknown -> {"kind": "blocked",
     "reason": "role_unknown"}.
  b. find_screens only within the role's screens. A screen that is in
     the catalog but not in the role -> {"kind": "blocked", "reason":
     "no_permission"} (the API name is never revealed). A screen that
     is not in the catalog at all -> {"kind": "ask", "reason":
     "unknown_screen"} with the role's screens as suggestions.
  c. plan_screen_read. A missing required parameter -> {"kind": "ask",
     "reason": "missing_params"} with the parameter name and kind; a
     blocked plan -> {"kind": "blocked", "reason": <reason>} with the
     "unapplied" names when a provided value could not be applied
     (a period the API cannot take -> "period_not_supported", any
     other filter -> "filter_not_supported"); no MES call is made
     for a blocked plan, so no number is ever returned unfiltered.
  d. read_screen_api (or the injected `mes` stub in tests). The 3-calls-
     per-turn counter is reset at the start of every question, so one
     question never inherits the previous turn's count. An MES error or
     ReadBlocked -> {"kind": "blocked"} with no numbers. Only GET is
     ever used: read_screen_api takes no method at all. A declaration
     error (LOI_KHAI_BAO) is never swallowed: it propagates, as in R4.
  e. {"kind": "ready", "screen", "api", "params_used", "rows",
     "total", "unapplied": []} plus evidence {"api", "params_used",
     "fields"} for the VI SAO questions. Numbers come from the data,
     never recomputed:
     total is the data's own total when it has one, else the row count.

The caller's headers (the asking user's own token) are forwarded
unchanged to MES; this module never substitutes a service token and
never logs a header, a token or a parameter value. The HOI_MAN_HINH
flag stays off in production; this module does not read it itself,
read_screen_api enforces it on the real path.

`mes` (tests only) replaces read_screen_api with a callable of the
same shape: mes(factory, screen_code, path_template, params, headers,
*, catalog=None, role_screens=None), sync or async, returning a dict
like read_screen_api's ({"status", "data", "path", ...}) or raw data.
`get_role` (tests only) replaces get_role_screens with a RoleScreens
object or a callable returning one (sync or async).
"""
# No reflection module here: awaitable checks use the collections.abc
# ABC instead (BAI 54 bans reflection on this path).
from collections.abc import Awaitable

from app.adapters.auth_plan import LOI_KHAI_BAO
from app.mes_screens.catalog import load_catalog
from app.mes_screens.read_client import (
    ReadBlocked,
    read_screen_api,
    reset_turn_calls,
)
from app.mes_screens.role_screens import RoleScreens, RoleUnknown, get_role_screens
from app.mes_screens.screen_lookup import find_screens
from app.mes_screens.screen_plan import plan_screen_read

_default_catalog = None


def _catalog_or_default(catalog):
    global _default_catalog
    if catalog is not None:
        return catalog
    if _default_catalog is None:
        _default_catalog = load_catalog()
    return _default_catalog


def screen_display_name(catalog, factory, code):
    """Short menu name of one screen in the catalog, or None when unknown.

    The catalog stores the full menu path; the last segment is the
    screen's own name (what the user writes). Layer C uses it to name
    the screen in fixed sentences and in the source note; the code
    itself is always shown next to the name.
    """
    if not code:
        return None
    cat = _catalog_or_default(catalog)
    found = cat.get(str(factory or "").strip(), str(code).strip())
    if found is None:
        return None
    name = str(getattr(found, "menu_en", "") or "").strip()
    if not name:
        return None
    return name.split(">")[-1].strip() or None


def _blocked(reason, screen=None, factory="", detail="", unapplied=None):
    out = {"kind": "blocked", "reason": reason, "screen": screen,
           "factory": factory, "mes_calls": 0,
           "unapplied": list(unapplied or [])}
    if detail:
        out["detail"] = detail
    return out


async def _resolve_role(factory, user_email, headers, get_role):
    """Return the RoleScreens for this turn, or None when unknown."""
    if get_role is None:
        return await get_role_screens(factory, user_email, headers)
    if isinstance(get_role, RoleScreens):
        return get_role
    result = get_role(factory, user_email, headers)
    if isinstance(result, Awaitable):
        result = await result
    return result


def _rows_and_total(data, fallback_fields):
    """Split MES data into (rows, total, fields) without recomputing."""
    if isinstance(data, dict) and "rows" in data:
        rows = data.get("rows") or []
        if not isinstance(rows, list):
            rows = [rows]
        total = data.get("total")
        if total is None:
            total = len(rows)
    elif isinstance(data, list):
        rows = data
        total = len(rows)
    elif data is None:
        rows = []
        total = 0
    else:
        rows = [data]
        total = 1
    fields = []
    for row in rows:
        if isinstance(row, dict):
            for key in row:
                if key not in fields:
                    fields.append(key)
    if not fields:
        fields = list(fallback_fields)
    return rows, total, sorted(fields)


async def answer_screen_question(screen_ref, factory, user_email, params,
                                 headers, *, catalog=None, mes=None,
                                 get_role=None):
    """Answer one screen question; see the module docstring (steps a-e)."""
    # (d) Start of a new question turn: the 3-calls-per-turn counter goes
    # back to 0, so this question never inherits the previous turn's MES
    # calls (GS E180).
    reset_turn_calls()
    cat = _catalog_or_default(catalog)
    factory_key = str(factory or "").strip()
    provided = dict(params or {})
    if factory_key and "factoryCode" not in provided:
        provided["factoryCode"] = factory_key
    # (a) Role screens for the asking user. A declaration error
    # (LOI_KHAI_BAO) propagates, as in R4. Any other role error (for
    # example an MES failure inside the role lookup) is blocked as
    # role_error with no numbers, never a crash outward.
    try:
        role = await _resolve_role(factory_key, user_email, headers,
                                   get_role)
    except LOI_KHAI_BAO:
        raise
    except RoleUnknown as exc:
        return _blocked("role_unknown", None, factory_key, exc.reason)
    except Exception as exc:
        return _blocked("role_error", None, factory_key,
                        type(exc).__name__)
    if role is None:
        return _blocked("role_unknown", None, factory_key)
    # (b) + (c) Lookup only within the role's screens, then plan.
    allowed = set(role.screens)
    plan = plan_screen_read(screen_ref, cat, factory_key or None, provided,
                            allowed_codes=allowed)
    if plan.kind == "ask" and plan.reason == "unknown_screen":
        found = find_screens(screen_ref, cat,
                             factory=factory_key or None)
        if found:
            # In the catalog, but the role may not read it: never reveal
            # the API name.
            return _blocked("no_permission", found[0][1].screen_code,
                            factory_key)
        # Not in the catalog at all: fall through to the ask branch
        # below, which returns the role's screens as suggestions.
    if plan.kind == "ask":
        return {
            "kind": "ask", "reason": plan.reason,
            "screen": plan.screen_code or None, "factory": plan.factory,
            "api": plan.api, "params_used": plan.params_used,
            "missing": plan.missing,
            "missing_names": [m["name"] for m in plan.missing],
            "candidates": plan.candidates, "mes_calls": 0,
            "unapplied": list(plan.unapplied),
        }
    if plan.kind == "blocked":
        # The blocked plan keeps the chosen API and its parameters so
        # layer C can explain the block (which API, which names were
        # unapplied); the API name is never revealed when the user has
        # no permission; that case returns above, not here.
        out = _blocked(plan.reason, plan.screen_code or None,
                       plan.factory, unapplied=plan.unapplied)
        out["api"] = plan.api
        out["params_used"] = plan.params_used
        return out
    # (d) Read the screen API (exactly one MES call per question).
    try:
        if mes is not None:
            result = mes(plan.factory, plan.screen_code, plan.api,
                         plan.params_used, headers, catalog=cat,
                         role_screens=role)
            if isinstance(result, Awaitable):
                result = await result
        else:
            result = await read_screen_api(
                plan.factory, plan.screen_code, plan.api,
                plan.params_used, headers, catalog=cat, role_screens=role)
    except LOI_KHAI_BAO:
        raise
    except ReadBlocked as exc:
        return _blocked(exc.reason, plan.screen_code, plan.factory)
    except Exception as exc:
        # MES error (network, bad body, ...): blocked, no numbers. Only
        # the exception class is kept; the message may hold a URL.
        return _blocked("mes_error", plan.screen_code, plan.factory,
                        type(exc).__name__)
    if isinstance(result, dict) and "data" in result:
        data = result["data"]
    else:
        data = result
    # (e) Numbers come from the data, never recomputed.
    rows, total, fields = _rows_and_total(data, plan.fields)
    return {
        "kind": "ready", "reason": "ok",
        "screen": plan.screen_code, "factory": plan.factory,
        "api": plan.api, "params_used": plan.params_used,
        "rows": rows, "total": total, "fields": fields, "mes_calls": 1,
        "unapplied": list(plan.unapplied),
        "evidence": {"api": plan.api, "params_used": plan.params_used,
                     "fields": fields},
    }


def _menu_parts(menu_en):
    """Split a catalog menu path into stripped segments."""
    return [p.strip() for p in str(menu_en or "").split(">") if p.strip()]


def _viewable_entry(factory_key, code, role_path, screen):
    """One joined list entry: name is the last menu segment, group the first.

    A missing menu_en leaves name None, so layer C shows the code plus the
    role path instead of inventing a name.
    """
    parts = _menu_parts(getattr(screen, "menu_en", "") or "")
    return {"code": code, "name": parts[-1] if parts else None,
            "group": parts[0] if parts else "",
            "role_path": str(role_path or "").strip(),
            "factory": factory_key}


async def list_viewable_screens(factory, user_email, headers, *,
                                catalog=None, get_role=None):
    """List the MES screens the asking user may view, joined with the catalog.

    Only the role's own screens are listed, joined with the catalog on
    (factory, code): a role code with no catalog screen (a GROUP node such
    as /pages/PROD) is dropped, never expanded to the whole catalog. The
    role fetch uses the caller's headers unchanged (the asking user's own
    token); no MES data API is read, so mes_calls is always 0, and no screen
    list is ever logged with the email. RoleUnknown / a role error / no role
    -> {"kind": "blocked", ...}; an empty role, or a role whose codes all
    fall outside the catalog, -> {"kind": "empty", ...}. Entries are sorted
    by (group, name or code, code).
    """
    cat = _catalog_or_default(catalog)
    factory_key = str(factory or "").strip()
    try:
        role = await _resolve_role(factory_key, user_email, headers,
                                   get_role)
    except LOI_KHAI_BAO:
        raise
    except RoleUnknown as exc:
        return _blocked("role_unknown", None, factory_key, exc.reason)
    except Exception as exc:
        return _blocked("role_error", None, factory_key,
                        type(exc).__name__)
    if role is None:
        return _blocked("role_unknown", None, factory_key)
    screens = []
    seen = set()
    for code, role_path in (role.screens or {}).items():
        key = str(code or "").strip()
        if not key or key.upper() in seen:
            continue
        found = cat.get(factory_key, key) or cat.get(factory_key, key.upper())
        if found is None:
            continue
        seen.add(key.upper())
        screens.append(_viewable_entry(factory_key, key, role_path, found))
    if not screens:
        reason = "no_screens" if not role.screens else "no_catalog_match"
        return {"kind": "empty", "reason": reason, "factory": factory_key,
                "screens": [], "mes_calls": 0}
    screens.sort(key=lambda e: (e["group"].casefold(),
                                 (e["name"] or e["code"]).casefold(),
                                 e["code"]))
    return {"kind": "ready", "reason": "ok", "factory": factory_key,
            "screens": screens, "mes_calls": 0}


async def check_one_screen(screen_ref, factory, user_email, headers, *,
                           catalog=None, get_role=None):
    """Answer whether the asking user may view one named screen.

    The screen is resolved in the catalog first (find_screens on the
    verbatim span): a span matching nothing -> {"kind": "ask", "reason":
    "unknown_screen"}; a catalog screen outside the role -> ready with
    allowed False; a role screen -> ready with allowed True. No MES data
    API is read (mes_calls is always 0). Role failures map like the list.
    """
    cat = _catalog_or_default(catalog)
    factory_key = str(factory or "").strip()
    ref = str(screen_ref or "").strip()
    try:
        role = await _resolve_role(factory_key, user_email, headers,
                                   get_role)
    except LOI_KHAI_BAO:
        raise
    except RoleUnknown as exc:
        return _blocked("role_unknown", None, factory_key, exc.reason)
    except Exception as exc:
        return _blocked("role_error", None, factory_key,
                        type(exc).__name__)
    if role is None:
        return _blocked("role_unknown", None, factory_key)
    found = find_screens(ref, cat, factory=factory_key or None) if ref else []
    if not found:
        return {"kind": "ask", "reason": "unknown_screen",
                "factory": factory_key, "screen": ref or None,
                "allowed": False, "mes_calls": 0}
    fac, screen = found[0]
    code = str(screen.screen_code)
    allowed = code.upper() in {str(c).strip().upper()
                                for c in (role.screens or {})}
    role_path = ""
    if allowed:
        for key, value in (role.screens or {}).items():
            if str(key).strip().upper() == code.upper():
                role_path = value
                break
    entry = _viewable_entry(fac, code, role_path, screen)
    return {"kind": "ready", "reason": "allowed" if allowed else "not_allowed",
            "factory": fac, "screen": code, "allowed": allowed,
            "entry": entry, "mes_calls": 0}
