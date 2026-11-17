# -*- coding: utf-8 -*-
"""HOI_MAN_HINH flag for MES screen reads (KHOAN-49-MAN-HINH).

Expectations come from the task text, not from the product code: the flag
is off by default, so a screen read is refused as screen_disabled before
any MES call; when the flag is on, the same read goes through exactly like
test 72. The synthetic catalog and fake gateway below are hand-written,
modelled on test_72_read_client.py; the MES gateway is replaced by a fake
that records every call, so a blocked read must show zero calls.

Run: cd Backend && python tests/test_72_flag.py
(the file toggles the flag itself per case; the env value at start is
restored at the end).
"""
import asyncio
from collections import Counter
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.adapters import mes_gateway  # noqa: E402
from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import read_client as rc  # noqa: E402
from app.mes_screens.role_screens import RoleScreens  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


class FakeResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text
        self.url = None


class FakeGateway:
    def __init__(self):
        self.calls = []

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.calls.append({"method": method, "url": url,
                           "params": params, "headers": headers})
        return FakeResponse(200, json.dumps({"rows": [1, 2]}))


REAL_REQUEST = mes_gateway.request


def install(fake):
    mes_gateway.request = fake.request


def restore():
    mes_gateway.request = REAL_REQUEST


def make_param(name, calls, api_calls):
    return cat.Param(name, [cat.ParamKind("code", calls, 1)], False, api_calls)


def make_catalog():
    catalog = cat.Catalog()
    screen = cat.Screen("FAC01", "SCR1", "Menu", True, False)
    screen.apis = [
        cat.Api("GET", "/api/test/search", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("state", 100, 100)]),
    ]
    catalog.screens[("FAC01", "SCR1")] = screen
    return catalog


SYNTH = make_catalog()

FULL_ROLE = RoleScreens(role_code="R1", role_name="Role",
                        screens={"SCR1": "Menu"}, skipped=Counter())
HEADERS = {"Authorization": "Bearer USER-TOKEN-VALUE-123"}


def run(coro):
    return asyncio.run(coro)


def set_flag(value):
    if value is None:
        os.environ.pop("HOI_MAN_HINH", None)
    else:
        os.environ["HOI_MAN_HINH"] = value


def try_read(fake):
    try:
        result = run(rc.read_screen_api(
            "FAC01", "SCR1", "/api/test/search",
            {"factoryCode": "FAC01", "state": "A"},
            HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
        return None, result, len(fake.calls)
    except rc.ReadBlocked as exc:
        return exc.reason, None, len(fake.calls)

SAVED_FLAG = os.environ.get("HOI_MAN_HINH")
SAVED_BASES = os.environ.get("MES_FACTORY_BASE_URLS")
SAVED_PREFIX = os.environ.get("EXTERNAL_API_PREFIX")
os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(
    {"FAC01": "http://fac01.example.invalid"})
os.environ["EXTERNAL_API_PREFIX"] = ""
try:
    for value, want in [(None, False), ("0", False), ("", False),
                        ("no", False), ("1", True), ("true", True),
                        ("TRUE", True), ("yes", True), ("on", True)]:
        set_flag(value)
        check("flag value %r -> enabled=%s" % (value, want),
              rc.hoi_man_hinh_enabled() is want,
              "got=%r" % (rc.hoi_man_hinh_enabled(),))

    set_flag(None)
    check("flag unset by default -> disabled",
          rc.hoi_man_hinh_enabled() is False)

    fake = FakeGateway()
    install(fake)
    try:
        rc.reset_turn_calls()
        reason, _result, n_calls = try_read(fake)
    finally:
        restore()
    check("flag off: read refused as screen_disabled",
          reason == "screen_disabled", "reason=%r" % (reason,))
    check("flag off: zero MES calls", n_calls == 0, "calls=%d" % n_calls)

    fake = FakeGateway()
    install(fake)
    try:
        set_flag("1")
        rc.reset_turn_calls()
        reason, result, n_calls = try_read(fake)
        check("flag on: read is not blocked", reason is None,
              "reason=%r" % (reason,))
        check("flag on: exactly one gateway call", n_calls == 1,
              "calls=%d" % n_calls)
        if fake.calls:
            check("flag on: the one call is a GET to base + catalog path",
                  fake.calls[0]["method"] == "GET"
                  and fake.calls[0]["url"]
                  == "http://fac01.example.invalid/api/test/search",
                  repr(fake.calls))
            check("flag on: caller headers forwarded",
                  fake.calls[0]["headers"] is HEADERS, repr(fake.calls))
        check("flag on: result carries status/data/path",
              result is not None and result["status"] == 200
              and result["data"] == {"rows": [1, 2]}
              and result["path"] == "/api/test/search", repr(result))
        set_flag("0")
        reason, _result, n_calls = try_read(fake)
        check("flag toggled off mid-process: next read refused",
              reason == "screen_disabled", "reason=%r" % (reason,))
        check("flag toggled off: no further MES call", n_calls == 1,
              "calls=%d" % n_calls)
    finally:
        restore()
finally:
    if SAVED_FLAG is None:
        os.environ.pop("HOI_MAN_HINH", None)
    else:
        os.environ["HOI_MAN_HINH"] = SAVED_FLAG
    if SAVED_BASES is None:
        os.environ.pop("MES_FACTORY_BASE_URLS", None)
    else:
        os.environ["MES_FACTORY_BASE_URLS"] = SAVED_BASES
    if SAVED_PREFIX is None:
        os.environ.pop("EXTERNAL_API_PREFIX", None)
    else:
        os.environ["EXTERNAL_API_PREFIX"] = SAVED_PREFIX

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

