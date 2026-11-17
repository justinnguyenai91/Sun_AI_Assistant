# -*- coding: utf-8 -*-
"""Role-based MES screen permission (work 4.10 (b)).

Reads the asking user's own permission tree from MES
(GET /api/rest/v1/user/email/{email}, factoryCode + factoryPks) and
turns it into the set of screens that user may read.

Only three fields are ever taken from the response body:
data.profile.code, data.profile.name and
data.profile.featureGroupPermission. Every other field (password,
email, phone, ...) is never assigned to a long-lived variable, never
returned, never logged and never handed to the LLM: parse_role_tree
reads those three fields and drops the body.

A screen is permitted when its node has READ permission (matched
case-insensitively; permissions are a list of strings or a list of
dicts with a code/name), its kind is not TAB, and its description
matches ^/pages/([A-Za-z0-9]+)$. Children of a dropped node are still
examined. The walk is bounded (32 levels) and stops on cycles.

One fetch per session is cached in-process, keyed by (factory,
hashed email, hashed header value): the raw email and the header
value are never stored. TTL is 8 hours, at most 1000 keys (the
oldest key is evicted). Failures are never cached, so the next call
retries. Nothing here ever falls back to "allow everything".

The fetch goes through the shared MES gateway (mes_gateway.request,
always GET) with the caller's headers exactly as given; this module
never opens its own HTTP client and never substitutes a service token.
One log line is written per fetch (failures included) naming the
factory, the HTTP status, the time, the role code, the node count,
the screen count and the skipped counts - never an email, a token
or a body.
"""
import hashlib
import httpx
import json
import logging
import os
import re
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Dict
from urllib.parse import quote

from app.adapters import auth_plan, mes_cau_hinh, mes_gateway
from app.adapters.auth_plan import LOI_KHAI_BAO
from app.dw import gio_vn
from app.planner.factory_registry import api_code

logger = logging.getLogger(__name__)

MAX_DEPTH = 32
CACHE_TTL_SECONDS = 8 * 3600
MAX_CACHE_ENTRIES = 1000

_PAGE_RE = re.compile(r"^/pages/([A-Za-z0-9]+)$")

_ROLE_CACHE = OrderedDict()


class RoleUnknown(Exception):
    """The asking user's role screens could not be established.

    reason is one of: no_user_email, no_factory, no_base_url,
    http_<status>, request_error, bad_body, no_profile,
    no_feature_tree.
    """

    def __init__(self, reason, detail=""):
        self.reason = reason
        super().__init__(reason if not detail else "%s: %s" % (reason, detail))


@dataclass
class RoleScreens:
    """The screens one role may read.

    screens maps a screen code to its display path ("A > B > C");
    skipped counts dropped nodes by reason (tab, no_read,
    bad_description, unknown_permissions_shape, too_deep, cycle,
    duplicate_screen, not_dict).
    """

    role_code: str = ""
    role_name: str = ""
    screens: Dict[str, str] = field(default_factory=dict)
    skipped: Counter = field(default_factory=Counter)


def _now():
    """Clock for cache expiry (a plain function so tests can fake it)."""
    return time.monotonic()


def clear_role_cache():
    """Drop every cached role fetch (tests and session resets)."""
    _ROLE_CACHE.clear()


def _has_read(permissions):
    """Return (has_read, shape_ok) for one node's permissions value.

    A list of strings or a list of dicts with a code/name counts as a
    known shape; anything else (a bare string, a number in the list, a
    dict with neither code nor name) is an unknown shape. READ is
    matched case-insensitively on the string or on the dict's code
    (falling back to its name).
    """
    if not isinstance(permissions, list):
        return False, False
    for item in permissions:
        if isinstance(item, str):
            if item.strip().upper() == "READ":
                return True, True
        elif isinstance(item, dict):
            if "code" not in item and "name" not in item:
                return False, False
            value = item.get("code") or item.get("name") or ""
            if str(value).strip().upper() == "READ":
                return True, True
        else:
            return False, False
    return False, True


def _walk(nodes, prefix, depth, seen, screens, skipped):
    """Collect permitted screens from one level of the tree.

    Every node is either recorded as a screen or counted once in
    skipped; children are examined even when their parent is dropped,
    except below the depth cap or on a cycle (where the subtree is
    not descended into).
    """
    if not isinstance(nodes, list):
        return
    for node in nodes:
        if not isinstance(node, dict):
            skipped["not_dict"] += 1
            continue
        if depth > MAX_DEPTH:
            skipped["too_deep"] += 1
            continue
        node_id = id(node)
        if node_id in seen:
            skipped["cycle"] += 1
            continue
        name = str(node.get("name") or node.get("code") or "").strip()
        path = (prefix + " > " + name) if prefix and name else (name or prefix)
        kind = str(node.get("kind") or "").strip().upper()
        if kind == "TAB":
            skipped["tab"] += 1
        else:
            has_read, shape_ok = _has_read(node.get("permissions"))
            if not shape_ok:
                skipped["unknown_permissions_shape"] += 1
            elif not has_read:
                skipped["no_read"] += 1
            else:
                match = _PAGE_RE.match(str(node.get("description") or ""))
                if match is None:
                    skipped["bad_description"] += 1
                elif match.group(1) in screens:
                    skipped["duplicate_screen"] += 1
                else:
                    screens[match.group(1)] = path
        children = node.get("subFeatures")
        if isinstance(children, list) and children:
            seen.add(node_id)
            _walk(children, path, depth + 1, seen, screens, skipped)
            seen.discard(node_id)


def parse_role_tree(body):
    """Parse a user-profile body into a RoleScreens.

    Only data.profile.code, data.profile.name and
    data.profile.featureGroupPermission are read; the body reference
    is dropped before returning. Raises RoleUnknown when the body
has no profile or no permission tree.
    """
    if not isinstance(body, dict):
        raise RoleUnknown("no_profile")
    data = body.get("data")
    profile = data.get("profile") if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        raise RoleUnknown("no_profile")
    role_code = str(profile.get("code") or "")
    role_name = str(profile.get("name") or "")
    tree = profile.get("featureGroupPermission")
    if not isinstance(tree, list):
        raise RoleUnknown("no_feature_tree")
    screens = {}
    skipped = Counter()
    _walk(tree, "", 0, set(), screens, skipped)
    body = None
    return RoleScreens(role_code=role_code, role_name=role_name,
                       screens=screens, skipped=skipped)


def _factory_params(factory):
    """Return (mes_code, params) for the user lookup of one factory.

    factoryCode is the MES API code (TMS -> FAC01, DJVN -> DJVN1);
    factoryPks comes from MES_FACTORY_DEFAULT_PARAMS for that factory
    (looked up by the factory key, then by the API code), defaulting
    to "<mes_code>-6", exactly as views_service builds it.
    """
    mes_code = api_code(factory)
    fdef = {}
    try:
        raw = json.loads(os.getenv("MES_FACTORY_DEFAULT_PARAMS") or "{}") or {}
        if isinstance(raw, dict):
            key = str(factory or "").strip().upper()
            fdef = raw.get(key) or raw.get(mes_code) or {}
    except ValueError:
        fdef = {}
    if not isinstance(fdef, dict):
        fdef = {}
    params = {"factoryCode": mes_code,
              "factoryPks": fdef.get("factoryPks") or ("%s-6" % mes_code)}
    return mes_code, params


def _cache_key(factory, email, headers):
    """Cache key: (factory, hashed email, hashed header value). No raw secret.

    The header value is read through auth_plan.doc_header - the only
    place that names the header - so two different askers never share
    a cache entry, and a call without a header never reuses a token
    user's cached role. The fingerprint is sha256 of the full header
    value, 16 chars, the same form as the gateway's own fingerprint.
    """
    token = auth_plan.doc_header(headers)
    return (str(factory).strip().upper(),
            hashlib.sha256(email.casefold().encode("utf-8")).hexdigest()[:16],
            hashlib.sha256(token.encode("utf-8")).hexdigest()[:16])


def _response_body(resp):
    """Parse a gateway response into a dict body, or raise RoleUnknown."""
    if isinstance(resp, dict):
        return resp
    text = getattr(resp, "text", "") or ""
    try:
        parsed = json.loads(text)
    except ValueError:
        raise RoleUnknown("bad_body")
    if not isinstance(parsed, dict):
        raise RoleUnknown("bad_body")
    return parsed


def _log_fetch(factory, status, started, role_code, nodes, screens, skipped,
               error=None):
    """One structured log line for one role fetch, failures included.

    Names only the factory, the HTTP status, the time, the role code,
    the node and screen counts and the skipped counts. No email, no
    token, no body ever reaches this line.
    """
    line = ("role screens factory=%s status=%s time=%s role=%s "
            "nodes=%d screens=%d skipped=%s duration_ms=%d" % (
                factory, status, gio_vn.bay_gio().isoformat(), role_code,
                nodes, screens, dict(skipped),
                int((time.monotonic() - started) * 1000)))
    if error is not None:
        line += " error=%s" % error
    logger.info(line)


async def get_role_screens(factory, user_email, headers):
    """Fetch (or reuse the cached) RoleScreens for one asking user.

    Calls GET /api/rest/v1/user/email/{quoted email} through the
    shared MES gateway with the caller's headers exactly as given.
    An empty email, or one without "@", raises RoleUnknown
    ("no_user_email") without any gateway call. A non-200 status, a
    network error, or a body without a profile or a permission tree
    raises RoleUnknown and is never cached, so the next call retries.
    """
    started = time.monotonic()
    factory_key = str(factory or "").strip()
    email = str(user_email or "").strip()
    status = ""
    try:
        if not email or "@" not in email:
            raise RoleUnknown("no_user_email")
        if not factory_key:
            raise RoleUnknown("no_factory")
        key = _cache_key(factory_key, email, headers)
        hit = _ROLE_CACHE.get(key)
        if hit is not None:
            expiry, cached = hit
            if _now() < expiry:
                _ROLE_CACHE.move_to_end(key)
                return cached
            del _ROLE_CACHE[key]
        mes_code, params = _factory_params(factory_key)
        url = mes_cau_hinh.factory_absolute_url(
            os.environ, mes_code,
            "/api/rest/v1/user/email/" + quote(email, safe=""), api_code)
        if not url:
            raise RoleUnknown("no_base_url")
        resp = await mes_gateway.request("GET", url, params=params,
                                         headers=headers)
        status = getattr(resp, "status_code", "")
        if status != 200:
            raise RoleUnknown("http_%s" % status)
        result = parse_role_tree(_response_body(resp))
        _ROLE_CACHE[key] = (_now() + CACHE_TTL_SECONDS, result)
        while len(_ROLE_CACHE) > MAX_CACHE_ENTRIES:
            _ROLE_CACHE.popitem(last=False)
        _log_fetch(factory_key, status, started, result.role_code,
                   len(result.screens) + sum(result.skipped.values()),
                   len(result.screens), result.skipped)
        return result
    except RoleUnknown as exc:
        _log_fetch(factory_key, status, started, "", 0, 0, {},
                   error=exc.reason)
        raise
    except LOI_KHAI_BAO:
        # BAI 54 v5b (R4/R6): a declaration error surfaces unchanged, never
        # as a role lookup failure. R6 allows only a bare re-raise here.
        raise
    except (OSError, httpx.RequestError):
        _log_fetch(factory_key, status, started, "", 0, 0, {},
                   error="request_error")
        raise RoleUnknown("request_error")
