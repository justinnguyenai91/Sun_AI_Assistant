# -*- coding: utf-8 -*-
"""Plan one screen read: pick the API and fill its parameters (work 4.11).

Pure function of (screen span, catalog, factory, provided values): no
I/O, no fuzzy match, no guessing, no time parsing. The input `screen`
is the verbatim screen span from the selector ticket (see
screen_lookup); the input `provided` holds only values the ticket
already resolved (period, factory, model, line, material code, ...).

A missing parameter is never filled with a default. The only values
filled without asking are approved constants from the catalog "hang"
column, and nothing else: a constant is filled only for a parameter of
the chosen API, only with its approved value, and a provided value
never overrides it. Only the period is ever asked for (kind "ask",
reason "missing_params", with the parameter name and its value kind,
so layer C can ask through the existing clarify payload): the other
nearly-always-sent parameters are UI filters the front end sends
(model, line, PO, material code, ...), and call counts cannot prove
they are required (see catalog.Param). The period of an API is its
most-called date group: a (XFrom, XTo) pair, the (from, to) pair, or
(month,) alone; when another date group wins (for example the expiry
window of a stock report) the ticket cannot fill it and it is never
asked. A missing period is asked when part of it is provided, or when
no other parameter of the API was provided; when an entity filter was
provided (for example a material code) the question is already
bounded and the period is not asked.

API choice, from catalog data only: a write path is never chosen, and
a non-GET API is never chosen, never asked from, and never blocks the
screen's GET API. A shared reference lookup is excluded: an API with
no period parameter, no pagination, whose nearly-always-sent
parameters (>=95% of calls) are all within factoryCode, factoryPks
and state (for example a partner or material code search). A masked
API must also take a period at some factory of that screen: a masked
path hides its identity, so only a period proves it is a list rather
than a detail endpoint; an unmasked API ranks on its own. Among the
remaining GET APIs of the screen, the data API is the one that has
the most calls for that screen across its factories. An exact tie is
asked as "pick_api"
instead of guessed. When the top API itself is blocked (masked, not
a GET, a write path), the screen is checked against it first for a
missing period (ask wins over blocked), and otherwise blocked with
its reason ("data_api_masked" when the data API is still masked,
"not_get" when it is not a GET, "write_path" for a mutation path).
"""
from typing import NamedTuple

from app.mes_screens.read_client import write_path_token
from app.mes_screens.screen_lookup import find_screens


class PlanResult(NamedTuple):
    """The outcome of planning one screen read.

    kind is "ready", "ask" or "blocked"; reason names the outcome
    ("ok", "missing_params", "pick_api", "ambiguous_screen",
    "unknown_screen", "data_api_masked", "not_get", "write_path",
    "no_callable_api"). api is the chosen path template (None when no
    API was chosen). params_used holds only parameters of the chosen
    API, constants first. missing lists {"name", "kind"} for period
    parameters still missing. candidates lists API paths (pick_api),
    screens (ambiguous_screen), or role screens to suggest when the
    screen is unknown (unknown_screen). fields lists the chosen API's
    parameter names.
    """

    kind: str
    reason: str
    factory: str
    screen_code: str
    api: str
    params_used: dict
    missing: list
    candidates: list
    fields: list


# Parameters that only scope a call to a factory or filter by state:
# when the nearly-always-sent parameters of an API hold nothing but
# these, the API is a shared reference lookup, not a data API.
_LOOKUP_SCOPE = frozenset({"factoryCode", "factoryPks", "state"})


def _period_names(api):
    """Period parameters of one API row: from/to, or month, if present."""
    names = {param.name for param in api.params}
    out = []
    if "from" in names:
        out.append("from")
    if "to" in names:
        out.append("to")
    if "month" in names:
        out.append("month")
    return out


def _is_lookup(api):
    """True when the API is a shared reference lookup, not a data API.

    A lookup takes no period and no pagination, and the parameters it
    is nearly always called with (>=95% of calls, the catalog's
    required_candidate) are only factory scope and the state flag.
    """
    if _period_names(api):
        return False
    if any(param.name in ("page", "size") for param in api.params):
        return False
    usual = {param.name for param in api.params
             if param.required_candidate}
    return bool(usual) and usual <= _LOOKUP_SCOPE


def _screen_path_calls(catalog, code, path):
    """Total calls of one path template for one screen, all factories."""
    total = 0
    for (_fac, c), scr in catalog.screens.items():
        if c != code:
            continue
        for api in scr.apis:
            if api.path_template == path:
                total += api.calls
    return total


def _screen_path_has_period(catalog, code, path):
    """True when some factory row of this screen+path takes a period."""
    for (_fac, c), scr in catalog.screens.items():
        if c != code:
            continue
        for api in scr.apis:
            if api.path_template == path and _period_names(api):
                return True
    return False


def _rank_apis(screen, catalog):
    """The screen's GET data-API candidates, best first.

    Non-GET APIs, write paths and shared lookups never rank. A masked
    API must also take a period (from/to/month) at some factory of
    this screen: a masked path hides its identity, so only a period
    proves it is a list rather than a detail endpoint; an unmasked
    API ranks on its own. Among the rest, the most-called path
    template for this screen across its factories wins. The ranking
    includes masked APIs: the top one drives the blocked reason when
    it cannot be called.
    """
    cands = []
    seen = set()
    for api in screen.apis:
        if api.method != "GET":
            continue
        if write_path_token(api.path_template) is not None:
            continue
        if _is_lookup(api):
            continue
        if (api.blocked_reason is not None
                and not _screen_path_has_period(
                    catalog, screen.screen_code, api.path_template)):
            continue
        if api.path_template in seen:
            continue
        seen.add(api.path_template)
        cands.append(api)
    cands.sort(key=lambda a: -_screen_path_calls(
        catalog, screen.screen_code, a.path_template))
    return cands


def _choose_api(screen, catalog):
    """Pick the screen's data API.

    Returns (chosen, pick_candidates, fallback): chosen is the
    top-ranked callable API; pick_candidates lists the APIs to ask
    about when the top rank is an exact tie; fallback is the top-ranked
    API when that API itself is blocked (used only for the
    missing/blocked checks below), or the screen's most-called API
    when no API ranks at all.
    """
    ranked = _rank_apis(screen, catalog)
    if ranked:
        top = ranked[0]
        top_calls = _screen_path_calls(catalog, screen.screen_code,
                                       top.path_template)
        tied = [api for api in ranked
                if _screen_path_calls(catalog, screen.screen_code,
                                      api.path_template) == top_calls]
        if len(tied) > 1:
            return None, [api.path_template for api in tied], None
        if top.blocked_reason is None:
            return top, None, None
        # The primary API is blocked (masked): the screen's own data
        # cannot be read. Secondary callable lookups do not answer the
        # screen's question, so fall back to the primary API for the
        # missing/blocked checks below instead of using one of them.
        return None, None, top
    if not screen.apis:
        return None, None, None
    # No ranked API (no list-shaped GET that is not a lookup): fall
    # back to the screen's most-called API for the blocked reason. A
    # callable fallback here is a lookup, which cannot answer the
    # screen's question, so it is blocked, never chosen.
    return None, None, max(screen.apis, key=lambda a: a.calls)


def _fill_params(api, provided):
    """Fill the chosen API's parameters from provided values + constants.

    Only parameters of this API are kept. Approved constants from the
    hang column win over a provided value of the same name; nothing else
    is ever filled in.
    """
    provided = dict(provided or {})
    params_used = {}
    for param in api.params:
        if param.name in provided:
            params_used[param.name] = provided[param.name]
    for name, value in (api.constant or {}).items():
        if any(p.name == name for p in api.params):
            params_used[name] = value
    return params_used


def _param_kind(api, name):
    for param in api.params:
        if param.name == name:
            return param.kinds[0].kind if param.kinds else ""
    return ""


def _date_groups(api):
    """Date groups of an API: (XFrom, XTo) pairs, (from, to), (month,)."""
    names = {param.name for param in api.params}
    groups = {}
    for name in names:
        if name.endswith("From") and name[:-4] + "To" in names:
            groups[name[:-4]] = (name, name[:-4] + "To")
    if "from" in names and "to" in names:
        groups[""] = ("from", "to")
    if "month" in names:
        groups["month"] = ("month",)
    return groups


def _askable_period(api):
    """The API's period: its most-called date group, if it is askable.

    Only (from, to) and (month,) can be filled from the ticket and
    asked of the user. When another date group wins (for example the
    expiry window of a stock report), the period is not askable: the
    ticket cannot fill it and the user cannot be asked for it.
    """
    groups = _date_groups(api)
    if not groups:
        return []
    best = None
    best_calls = -1
    for prefix, names in groups.items():
        calls = sum(next(param.total_calls for param in api.params
                         if param.name == name)
                    for name in names)
        if calls > best_calls or (calls == best_calls
                                  and prefix in ("", "month")):
            best_calls = calls
            best = names
    if best in (("from", "to"), ("month",)):
        return list(best)
    return []


def _missing_period(api, params_used, provided):
    """Period parameters still missing and worth asking for.

    A missing period is asked when part of it is already filled, or
    when the ticket provided no other parameter of the API. When an
    entity filter was provided (a material code, a PO, ...), the
    question is already bounded and the period is not asked.
    """
    period = _askable_period(api)
    missing = [name for name in period if name not in params_used]
    if not missing:
        return []
    if any(name in params_used for name in period):
        return [{"name": name, "kind": _param_kind(api, name)}
                for name in missing]
    names = {param.name for param in api.params}
    provided = provided or {}
    if any(key in names and key != "factoryCode" and key not in period
           for key in provided):
        return []
    return [{"name": name, "kind": _param_kind(api, name)}
            for name in missing]


def _blocked_reason(api):
    """The blocked reason for a non-callable API."""
    if write_path_token(api.path_template) is not None:
        return "write_path"
    if api.blocked_reason == "masked_path":
        return "data_api_masked"
    if api.blocked_reason is not None:
        return api.blocked_reason
    return "no_callable_api"


def plan_screen_read(screen, catalog, factory=None, provided=None, *,
                     allowed_codes=None):
    """Plan one screen read; see the module docstring for the rules."""
    matches = find_screens(screen, catalog, factory=factory,
                           allowed_codes=allowed_codes)
    if not matches:
        # Unknown screen: ask, with the role's screens as suggestions
        # when the role is known (no fuzzy match, so the full list is
        # the suggestion set; the service turns this into
        # no_permission when the screen is in the catalog).
        candidates = sorted(allowed_codes) if allowed_codes is not None \
            else []
        return PlanResult("ask", "unknown_screen",
                          str(factory or ""), "", None, {}, [],
                          candidates, [])
    if len(matches) > 1:
        return PlanResult(
            "ask", "ambiguous_screen", str(factory or ""), "", None, {},
            [], ["%s/%s" % (fac, scr.screen_code)
                 for fac, scr in matches], [])
    fac, scr = matches[0]
    chosen, pick, fallback = _choose_api(scr, catalog)
    if pick is not None:
        return PlanResult("ask", "pick_api", fac, scr.screen_code, None,
                          {}, [], pick, [])
    api = chosen if chosen is not None else fallback
    if api is None:
        return PlanResult("blocked", "no_callable_api", fac,
                          scr.screen_code, None, {}, [], [], [])
    params_used = _fill_params(api, provided)
    missing = _missing_period(api, params_used, provided)
    fields = [p.name for p in api.params]
    if missing:
        return PlanResult("ask", "missing_params", fac, scr.screen_code,
                          api.path_template, params_used, missing, [],
                          fields)
    if chosen is None:
        return PlanResult("blocked", _blocked_reason(api), fac,
                          scr.screen_code, api.path_template, params_used,
                          [], [], fields)
    return PlanResult("ready", "ok", fac, scr.screen_code,
                      api.path_template, params_used, [], [], fields)
