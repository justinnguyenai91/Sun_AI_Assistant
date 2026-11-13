# -*- coding: utf-8 -*-
"""Work 4.10 (b): role-based screen permission (KHOAN-410B).

Tests app.mes_screens.role_screens (parse_role_tree, get_role_screens,
per-session cache) and the role gate in read_client.read_screen_api.

Expectations come from the task text, not from the product code: the
fake permission tree below is hand-written; the MES gateway is replaced
by a fake that records every call, so a blocked read must show zero
calls and a cached role fetch exactly one call. Secret sentinel strings
(password / email / phone) must never appear in a RoleScreens repr, in
any log line, or in any cache key.

Run: cd Backend && python tests/test_410b_role_screens.py
"""
import asyncio
import hashlib
import json
import logging
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.environ["HOI_MAN_HINH"] = "1"

from app.adapters import mes_gateway  # noqa: E402
from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import read_client as rc  # noqa: E402
from app.mes_screens import role_screens as rs  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def run(coro):
    return asyncio.run(coro)


class FakeResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text
        self.url = None


class FakeGateway:
    def __init__(self, status_code=200, body=None, exc=None):
        self.calls = []
        self.status_code = status_code
        self.body = body
        self.exc = exc

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.calls.append({"method": method, "url": url,
                           "params": params, "headers": headers})
        if self.exc is not None:
            raise self.exc
        text = self.body if isinstance(self.body, str) else json.dumps(self.body)
        return FakeResponse(self.status_code, text)


REAL_REQUEST = mes_gateway.request


def install(fake):
    mes_gateway.request = fake.request


def restore():
    mes_gateway.request = REAL_REQUEST


def node(name, kind, perms, desc, children=None):
    out = {"code": name.upper(), "name": name, "kind": kind,
           "permissions": perms, "description": desc}
    if children is not None:
        out["subFeatures"] = children
    return out


def fake_tree():
    return [
        node("Production", "MENU", ["READ"], "/pages/X1", [
            node("Detail", "MENU", ["READ"], "/pages/X1D"),
        ]),
        node("Quality", "MENU", ["write"], "/pages/X2", [
            node("Inspection", "MENU", ["READ"], "/pages/X2C"),
        ]),
        node("Reports", "TAB", ["READ"], "/pages/X3", [
            node("Daily", "MENU", ["READ"], "/pages/X3C"),
        ]),
        node("Weird", "MENU", ["READ"], "http://x/X4"),
        node("DictPerm", "MENU", [{"code": "read"}], "/pages/X5", [
            node("Sub", "MENU", [{"name": "READ"}], "/pages/X5S"),
        ]),
        node("BadPerm", "MENU", [123], "/pages/X6"),
        node("StrPerm", "MENU", "READ", "/pages/X7"),
        node("NoPerm", "MENU", [], "/pages/X8"),
    ]


def fake_body(tree=None, **extra_profile):
    profile = {"code": "ROLE1", "name": "Operator",
               "featureGroupPermission": fake_tree() if tree is None else tree}
    profile.update(extra_profile)
    return {"data": {"profile": profile}}


HEADERS = {"Authorization": "Bearer USER-TOKEN-410B"}
EMAIL = "user+tag@example.invalid"


def use_env(**kw):
    for key in ("MES_FACTORY_BASE_URLS", "MES_FACTORY_ROUTES",
                "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX",
                "MES_FACTORY_DEFAULT_PARAMS"):
        os.environ.pop(key, None)
    os.environ.update(kw)


# --- parse_role_tree: fake 3-level tree ------------------------------------
parsed = rs.parse_role_tree(fake_body())
check("parse: role code and name come from the profile",
      parsed.role_code == "ROLE1" and parsed.role_name == "Operator",
      repr(parsed))
check("parse: screens are exactly the READ non-TAB nodes with /pages/ code",
      parsed.screens == {
          "X1": "Production", "X1D": "Production > Detail",
          "X2C": "Quality > Inspection", "X3C": "Reports > Daily",
          "X5": "DictPerm", "X5S": "DictPerm > Sub"}, repr(parsed.screens))
check("parse: skipped counts match the tree",
      parsed.skipped == Counter({"no_read": 2, "tab": 1,
                                 "bad_description": 1,
                                 "unknown_permissions_shape": 2}),
      repr(parsed.skipped))
check("parse: child of a dropped parent is still considered",
      "X2C" in parsed.screens and "X3C" in parsed.screens,
      repr(parsed.screens))
check("parse: dict permissions count as READ case-insensitively",
      "X5" in parsed.screens and "X5S" in parsed.screens,
      repr(parsed.screens))

# --- secrets never leak ------------------------------------------------------
SECRET_PW = "SECRET-PW-410B-VALUE"
SECRET_PHONE = "SECRET-PHONE-410B-VALUE"
SECRET_EMAIL = "secret-user-410b@example.invalid"
secret_body = fake_body(password=SECRET_PW, email=SECRET_EMAIL,
                        phone=SECRET_PHONE)
secret_parsed = rs.parse_role_tree(secret_body)
blob = repr(secret_parsed)
for label, secret in (("password", SECRET_PW), ("email", SECRET_EMAIL),
                      ("phone", SECRET_PHONE)):
    check("secret %s is not in the RoleScreens repr" % label,
          secret not in blob, blob[:200])

# --- depth cap and cycle -----------------------------------------------------
deep = node("L00", "MENU", ["READ"], "/pages/D00")
cursor = deep
for i in range(1, 40):
    child = node("L%02d" % i, "MENU", ["READ"], "/pages/D%02d" % i)
    cursor["subFeatures"] = [child]
    cursor = child
deep_parsed = rs.parse_role_tree(fake_body(tree=[deep]))
check("a 40-level chain terminates and keeps only the first 33 levels",
      len(deep_parsed.screens) == 33 and "too_deep" in deep_parsed.skipped,
      "screens=%d skipped=%r" % (len(deep_parsed.screens), deep_parsed.skipped))
cyclic = node("Loop", "MENU", ["READ"], "/pages/CYC")
cyclic["subFeatures"] = [cyclic]
cyc_parsed = rs.parse_role_tree(fake_body(tree=[cyclic]))
check("a self-referencing node terminates with one screen",
      cyc_parsed.screens == {"CYC": "Loop"}, repr(cyc_parsed.screens))

# --- get_role_screens: call shape -------------------------------------------
use_env(MES_FACTORY_BASE_URLS=json.dumps(
    {"FAC01": "http://fac01.example.invalid",
     "DJVN1": "http://djvn1.example.invalid"}),
    EXTERNAL_API_PREFIX="")
rs.clear_role_cache()
fake = FakeGateway(body=fake_body())
install(fake)
try:
    got = run(rs.get_role_screens("TMS", EMAIL, HEADERS))
finally:
    restore()
check("TMS fetch returns the parsed role screens",
      got.screens == parsed.screens and got.role_code == "ROLE1", repr(got))
check("the fetch is exactly one GET", len(fake.calls) == 1
      and fake.calls[0]["method"] == "GET", repr(fake.calls))
if fake.calls:
    call = fake.calls[0]
    check("the email in the path is quoted",
          call["url"] == "http://fac01.example.invalid/api/rest/v1/user/email/"
          "user%2Btag%40example.invalid", repr(call))
    check("TMS sends factoryCode FAC01 and default factoryPks FAC01-6",
          call["params"] == {"factoryCode": "FAC01", "factoryPks": "FAC01-6"},
          repr(call))
    check("the caller headers object is forwarded unchanged",
          call["headers"] is HEADERS, repr(call))

rs.clear_role_cache()
use_env(MES_FACTORY_BASE_URLS=json.dumps(
    {"FAC01": "http://fac01.example.invalid",
     "DJVN1": "http://djvn1.example.invalid"}),
    MES_FACTORY_DEFAULT_PARAMS=json.dumps({"DJVN": {"factoryPks": "DJVN1-13"}}),
    EXTERNAL_API_PREFIX="")
fake = FakeGateway(body=fake_body())
install(fake)
try:
    run(rs.get_role_screens("DJVN", EMAIL, HEADERS))
finally:
    restore()
check("DJVN sends factoryCode DJVN1 and factoryPks from the env defaults",
      len(fake.calls) == 1 and fake.calls[0]["params"]
      == {"factoryCode": "DJVN1", "factoryPks": "DJVN1-13"}, repr(fake.calls))
if fake.calls:
    check("DJVN uses its own base URL",
          fake.calls[0]["url"].startswith("http://djvn1.example.invalid/"),
          repr(fake.calls))

for bad_email in ("", "no-at-sign"):
    rs.clear_role_cache()
    fake = FakeGateway(body=fake_body())
    install(fake)
    try:
        try:
            run(rs.get_role_screens("TMS", bad_email, HEADERS))
            raised = None
        except rs.RoleUnknown as exc:
            raised = exc.reason
    finally:
        restore()
    check("email %r raises RoleUnknown no_user_email without a call" % bad_email,
          raised == "no_user_email" and len(fake.calls) == 0,
          "raised=%r calls=%d" % (raised, len(fake.calls)))

# --- cache: one fetch per session, token in the key, TTL, no error cache ----
use_env(MES_FACTORY_BASE_URLS=json.dumps(
    {"FAC01": "http://fac01.example.invalid"}), EXTERNAL_API_PREFIX="")
HEADERS2 = {"Authorization": "Bearer OTHER-TOKEN-410B"}
clock = [1000.0]
real_now = rs._now
rs._now = lambda: clock[0]
try:
    rs.clear_role_cache()
    fake = FakeGateway(body=fake_body())
    install(fake)
    try:
        run(rs.get_role_screens("TMS", EMAIL, HEADERS))
        run(rs.get_role_screens("TMS", EMAIL, HEADERS))
    finally:
        restore()
    check("two calls with the same factory/email/token hit the gateway once",
          len(fake.calls) == 1, "calls=%d" % len(fake.calls))
    fake = FakeGateway(body=fake_body())
    install(fake)
    try:
        run(rs.get_role_screens("TMS", EMAIL, HEADERS2))
    finally:
        restore()
    check("a different token does not reuse the cached role",
          len(fake.calls) == 1, "calls=%d" % len(fake.calls))
    check("the cache holds two entries (one per token)",
          len(rs._ROLE_CACHE) == 2, "keys=%r" % (list(rs._ROLE_CACHE),))
    key_blob = repr(list(rs._ROLE_CACHE.keys()))
    check("no raw email appears in any cache key",
          EMAIL not in key_blob and "user+tag" not in key_blob, key_blob)
    want_email_fp = hashlib.sha256(EMAIL.casefold().encode()).hexdigest()[:16]
    want_token_fp = hashlib.sha256(
        HEADERS["Authorization"].encode()).hexdigest()[:16]
    check("cache keys are the hashed email/token fingerprints",
          any(k[1] == want_email_fp and k[2] == want_token_fp
              for k in rs._ROLE_CACHE.keys()), key_blob)
    clock[0] += rs.CACHE_TTL_SECONDS + 1
    fake = FakeGateway(body=fake_body())
    install(fake)
    try:
        run(rs.get_role_screens("TMS", EMAIL, HEADERS))
    finally:
        restore()
    check("after the TTL the role is fetched again",
          len(fake.calls) == 1, "calls=%d" % len(fake.calls))
    for label, fake in (("401", FakeGateway(status_code=401, body={"data": {}})),
                        ("network", FakeGateway(exc=ConnectionError("down"))),
                        ("no profile", FakeGateway(body={"data": {}})),
                        ("no tree", FakeGateway(body={"data": {"profile":
                            {"code": "R", "name": "N"}}}))):
        rs.clear_role_cache()
        install(fake)
        try:
            try:
                run(rs.get_role_screens("TMS", EMAIL, HEADERS))
                raised = None
            except rs.RoleUnknown as exc:
                raised = exc.reason
            first_calls = len(fake.calls)
            try:
                run(rs.get_role_screens("TMS", EMAIL, HEADERS))
                raised2 = None
            except rs.RoleUnknown as exc:
                raised2 = exc.reason
        finally:
            restore()
        check("%s raises RoleUnknown and is not cached" % label,
              raised is not None and raised2 is not None
              and len(fake.calls) == first_calls + 1 and len(rs._ROLE_CACHE) == 0,
              "raised=%r/%r calls=%d cache=%d"
              % (raised, raised2, len(fake.calls), len(rs._ROLE_CACHE)))
finally:
    rs._now = real_now

# --- cache cap: oldest entry is evicted --------------------------------------
rs.clear_role_cache()
old_max = rs.MAX_CACHE_ENTRIES
rs.MAX_CACHE_ENTRIES = 3
try:
    fake = FakeGateway(body=fake_body())
    install(fake)
    try:
        for i in range(4):
            run(rs.get_role_screens("TMS", "user%d@example.invalid" % i, HEADERS))
    finally:
        restore()
    check("the cache never holds more than the cap",
          len(rs._ROLE_CACHE) == 3, "keys=%r" % (list(rs._ROLE_CACHE),))
    before = len(fake.calls)
    install(fake)
    try:
        run(rs.get_role_screens("TMS", "user0@example.invalid", HEADERS))
    finally:
        restore()
    check("the oldest entry was evicted and is fetched again",
          len(fake.calls) == before + 1, "calls=%d" % len(fake.calls))
finally:
    rs.MAX_CACHE_ENTRIES = old_max
    rs.clear_role_cache()

# --- one log line per fetch, no secrets in it --------------------------------
records = []


class _Capture(logging.Handler):
    def emit(self, record):
        records.append(record.getMessage())


handler = _Capture()
root = logging.getLogger()
old_level = root.level
root.addHandler(handler)
root.setLevel(logging.DEBUG)
rs.clear_role_cache()
fake = FakeGateway(body=secret_body)
install(fake)
try:
    run(rs.get_role_screens("TMS", SECRET_EMAIL, HEADERS))
    run(rs.get_role_screens("TMS", SECRET_EMAIL, HEADERS))
finally:
    root.removeHandler(handler)
    root.setLevel(old_level)
    restore()
role_lines = [line for line in records if line.startswith("role screens ")]
check("exactly one log line for the fetch (the cached call logs nothing)",
      len(role_lines) == 1, "lines=%r" % (role_lines,))
log_blob = "\n".join(records)
for label, secret in (("password", SECRET_PW), ("email", SECRET_EMAIL),
                      ("phone", SECRET_PHONE),
                      ("token", "USER-TOKEN-410B")):
    check("secret %s is not in any log line" % label,
          secret not in log_blob, log_blob[:300])
if role_lines:
    line = role_lines[0]
    check("the log line names factory, status, time, role, node/screen counts",
          "factory=TMS" in line and "status=200" in line
          and "role=ROLE1" in line and "screens=6" in line
          and "time=" in line, line)

# --- read_screen_api role gate ------------------------------------------------
import inspect  # noqa: E402

sig = inspect.signature(rc.read_screen_api)
param = sig.parameters.get("role_screens")
check("role_screens is a required keyword-only parameter",
      param is not None and param.kind == inspect.Parameter.KEYWORD_ONLY
      and param.default is inspect.Parameter.empty, repr(sig.parameters))


def make_param(name):
    return cat.Param(name, [cat.ParamKind("code", 100, 1)], False, 100)


def make_catalog():
    catalog = cat.Catalog()
    screen = cat.Screen("FAC01", "SCR1", "Menu", True, False)
    screen.apis = [cat.Api("GET", "/api/test/search", 100, 5,
                           [make_param("factoryCode"), make_param("state")])]
    catalog.screens[("FAC01", "SCR1")] = screen
    return catalog


SYNTH = make_catalog()
ROLE_FULL = rs.RoleScreens("R1", "Operator", {"SCR1": "Menu",
                                               "NOPE": "Menu"}, Counter())
ROLE_EMPTY = rs.RoleScreens("R1", "Operator", {}, Counter())
use_env(MES_FACTORY_BASE_URLS=json.dumps(
    {"FAC01": "http://fac01.example.invalid"}), EXTERNAL_API_PREFIX="")


def try_read(screen_code, role, flag="1"):
    os.environ["HOI_MAN_HINH"] = flag
    fake = FakeGateway(body={"rows": [1]})
    install(fake)
    try:
        rc.reset_turn_calls()
        result = run(rc.read_screen_api(
            "FAC01", screen_code, "/api/test/search",
            {"factoryCode": "FAC01", "state": "A"}, HEADERS,
            catalog=SYNTH, role_screens=role))
        return None, result, len(fake.calls)
    except rc.ReadBlocked as exc:
        return exc.reason, None, len(fake.calls)
    finally:
        restore()


reason, _res, n = try_read("SCR1", None, flag="0")
check("flag off: screen_disabled wins over a missing role",
      reason == "screen_disabled" and n == 0, "reason=%r calls=%d" % (reason, n))
reason, _res, n = try_read("SCR1", None)
check("flag on with no role: role_unknown, gateway not called",
      reason == "role_unknown" and n == 0, "reason=%r calls=%d" % (reason, n))
reason, _res, n = try_read("SCR1", ROLE_EMPTY)
check("screen outside the role: no_role_permission, gateway not called",
      reason == "no_role_permission" and n == 0, "reason=%r calls=%d" % (reason, n))
reason, result, n = try_read("SCR1", ROLE_FULL)
check("screen inside the role: the read goes through exactly once",
      reason is None and n == 1 and result is not None
      and result["status"] == 200, "reason=%r calls=%d" % (reason, n))
reason, _res, n = try_read("NOPE", ROLE_FULL)
check("role gate runs before the catalog check (unknown_screen after role)",
      reason == "unknown_screen" and n == 0, "reason=%r calls=%d" % (reason, n))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
