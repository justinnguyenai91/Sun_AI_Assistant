# -*- coding: utf-8 -*-
"""Work 7.2 slices A+B: tests for app.mes_screens.read_client.

Slice B expectations come from the task text: the gateway receives the
full factory URL (per-factory base from the env map, matched through the
API code, falling back to EXTERNAL_API_BASE_URL, then the catalog path
as observed from the server root, never EXTERNAL_API_PREFIX: screen
paths do not share one root, /api/rest/v1, /api/rest/bom, /api/...); a factory with no base
is blocked as no_base_url with zero gateway calls; the returned path
stays the catalog path_template. The mes_catalog case pins the shared
helper to the catalogue adapter's pre-refactor URL shape: base + prefix
+ the yaml path /operation/line/search-v2.

Expectations come from the task text, not from the product code: the
write-token list and the block reasons restate the task, the synthetic
catalog below is hand-written, and the one real-catalog fixture
(DJVN1 / BI02050101 / factory-configuration search, whose parameters
factoryCode, factoryPks and state are all required candidates) was read
straight from the packaged CSV. The MES gateway is replaced by a fake
that records every call, so a blocked read must show zero calls and an
allowed read exactly one GET with the caller's own headers.

Run: cd Backend && python tests/test_72_read_client.py
"""
import base64
from collections import Counter
import asyncio
import inspect
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
# Screen reads are gated by HOI_MAN_HINH (default off); this suite tests the enabled path.
os.environ["HOI_MAN_HINH"] = "1"

from app.adapters import mes_catalog as mc  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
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

    def json(self):
        return json.loads(self.text)


class FakeGateway:
    def __init__(self, status_code=200, body=None):
        self.calls = []
        self.status_code = status_code
        self.body = {"rows": [1, 2]} if body is None else body

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.calls.append({"method": method, "url": url,
                           "params": params, "headers": headers})
        text = self.body if isinstance(self.body, str) else json.dumps(self.body)
        return FakeResponse(self.status_code, text)


REAL_REQUEST = mes_gateway.request


def install(fake):
    mes_gateway.request = fake.request


def restore():
    mes_gateway.request = REAL_REQUEST


ENV_KEYS = ("MES_FACTORY_BASE_URLS", "MES_FACTORY_ROUTES",
            "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX")


def use_env(**kw):
    for key in list(os.environ):
        if key in ENV_KEYS or key.startswith("MES_FACTORY_BASE_URL_"):
            del os.environ[key]
    os.environ.update(kw)


def use_two_factory_env(prefix=""):
    use_env(MES_FACTORY_BASE_URLS=json.dumps(
        {"FAC01": "http://fac01.example.invalid",
         "DJVN1": "http://djvn1.example.invalid"}),
        EXTERNAL_API_PREFIX=prefix)


def make_param(name, calls, api_calls):
    return cat.Param(name, [cat.ParamKind("code", calls, 1)], False, api_calls)


def make_catalog():
    catalog = cat.Catalog()
    screen = cat.Screen("FAC01", "SCR1", "Menu", True, False)
    screen.apis = [
        cat.Api("GET", "/api/test/search", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("from", 50, 100),
                 make_param("state", 100, 100)]),
        cat.Api("POST", "/api/test/submit", 10, 2, []),
        cat.Api("GET", "/api/test/{x}/detail", 10, 2, []),
        cat.Api("GET", "/api/test/saveAll", 10, 2, [make_param("id", 10, 10)]),
        cat.Api("GET", "/api/test/Delete/item", 10, 2, []),
        cat.Api("GET", "/api/test/bulk-delete", 10, 2, []),
        cat.Api("GET", "/api/test/address/search", 10, 2, []),
        cat.Api("GET", "/api/test/{x}/update", 10, 2, []),
    ]
    catalog.screens[("FAC01", "SCR1")] = screen
    screen2 = cat.Screen("DJVN1", "SCR1", "Menu", True, False)
    screen2.apis = [
        cat.Api("GET", "/api/test/search", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("state", 100, 100)]),
    ]
    catalog.screens[("DJVN1", "SCR1")] = screen2
    return catalog


HEADERS = {"Authorization": "Bearer USER-TOKEN-VALUE-123"}


def run(coro):
    return asyncio.run(coro)


def blocked_reason(factory, screen_code, path, params, catalog):
    fake = FakeGateway()
    install(fake)
    try:
        run(rc.read_screen_api(factory, screen_code, path, params, HEADERS,
                               catalog=catalog, role_screens=FULL_ROLE))
    except rc.ReadBlocked as exc:
        return exc.reason, len(fake.calls)
    finally:
        restore()
    return None, len(fake.calls)


SYNTH = make_catalog()

FULL_ROLE = RoleScreens(role_code="R1", role_name="Role",
                        screens={"SCR1": "Menu", "BI02050101": "Menu",
                                 "NO_SUCH_SCREEN": "Menu"}, skipped=Counter())
use_two_factory_env()

sig_params = list(inspect.signature(rc.read_screen_api).parameters)
check("signature has no method parameter", "method" not in sig_params,
      "params=%r" % (sig_params,))
check("signature matches the task contract",
      sig_params == ["factory", "screen_code", "path_template", "params",
                     "headers", "catalog", "role_screens"], "params=%r" % (sig_params,))

fake = FakeGateway()
install(fake)
try:
    result = run(rc.read_screen_api(
        "FAC01", "SCR1", "/api/test/search",
        {"factoryCode": "FAC01", "from": "2026-01-01", "state": "A"},
        HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("allowed read calls the gateway exactly once", len(fake.calls) == 1,
      "calls=%r" % (fake.calls,))
if fake.calls:
    call = fake.calls[0]
    check("the one call is a GET", call["method"] == "GET", repr(call))
    check("the one call uses the full factory URL (base + catalog path)",
          call["url"] == "http://fac01.example.invalid/api/test/search", repr(call))
    check("params are forwarded unchanged",
          call["params"] == {"factoryCode": "FAC01", "from": "2026-01-01", "state": "A"},
          repr(call))
    check("the caller's own headers object is forwarded (user token, no service token)",
          call["headers"] is HEADERS, repr(call))
check("result carries status/data/path/missing_required",
      result["status"] == 200 and result["data"] == {"rows": [1, 2]}
      and result["path"] == "/api/test/search" and result["missing_required"] == [],
      repr(result))

fake = FakeGateway()
install(fake)
try:
    result = run(rc.read_screen_api("FAC01", "SCR1", "/api/test/search",
                                    {"factoryCode": "FAC01"}, HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("missing required_candidate still calls the gateway", len(fake.calls) == 1)
check("missing_required lists the unsent candidates in catalog order",
      result["missing_required"] == ["state"], repr(result))

fake = FakeGateway()
install(fake)
try:
    result = run(rc.read_screen_api("FAC01", "SCR1", "/api/test/address/search",
                                    {}, HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("segment 'address' (substring 'add') is not a write path",
      len(fake.calls) == 1 and result["status"] == 200, repr(fake.calls))

for name, factory, screen_code, path, params, reason in [
    ("unknown_screen", "NOPE", "SCR1", "/api/test/search", {}, "unknown_screen"),
    ("unknown_api", "FAC01", "SCR1", "/api/test/not-listed", {}, "unknown_api"),
    ("not_get", "FAC01", "SCR1", "/api/test/submit", {}, "not_get"),
    ("masked_path", "FAC01", "SCR1", "/api/test/{x}/detail", {}, "masked_path"),
    ("write_path saveAll", "FAC01", "SCR1", "/api/test/saveAll", {"id": "1"}, "write_path"),
    ("write_path Delete", "FAC01", "SCR1", "/api/test/Delete/item", {}, "write_path"),
    ("write_path bulk-delete", "FAC01", "SCR1", "/api/test/bulk-delete", {}, "write_path"),
    ("write_path beats masked_path", "FAC01", "SCR1", "/api/test/{x}/update", {}, "write_path"),
    ("unknown_param", "FAC01", "SCR1", "/api/test/search",
     {"factoryCode": "FAC01", "bogusParam": "x"}, "unknown_param"),
]:
    got, n_calls = blocked_reason(factory, screen_code, path, params, SYNTH)
    check("blocked: %s" % name, got == reason, "reason=%r" % (got,))
    check("blocked: %s made no gateway call" % name, n_calls == 0,
          "calls=%d" % n_calls)


# --- Slice B: full factory URL -------------------------------------------
fake = FakeGateway()
install(fake)
try:
    result = run(rc.read_screen_api("DJVN1", "SCR1", "/api/test/search",
                                    {"factoryCode": "DJVN1"}, HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("second factory gets its own base URL",
      len(fake.calls) == 1
      and fake.calls[0]["url"] == "http://djvn1.example.invalid/api/test/search",
      repr(fake.calls))
check("result path stays the path_template (no host in the answer)",
      result["path"] == "/api/test/search", repr(result))

use_env(MES_FACTORY_BASE_URLS=json.dumps(
    {"TMS": "http://tms.example.invalid", "DJVN": "http://djvn.example.invalid"}),
    EXTERNAL_API_PREFIX="")
for factory, want in (("FAC01", "http://tms.example.invalid/api/test/search"),
                      ("DJVN1", "http://djvn.example.invalid/api/test/search")):
    fake = FakeGateway()
    install(fake)
    try:
        run(rc.read_screen_api(factory, "SCR1", "/api/test/search",
                               {"factoryCode": factory}, HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
    finally:
        restore()
    check("base map keyed by routing key matches through api_code: %s" % factory,
          len(fake.calls) == 1 and fake.calls[0]["url"] == want, repr(fake.calls))

use_env(EXTERNAL_API_BASE_URL="http://fallback.example.invalid", EXTERNAL_API_PREFIX="")
fake = FakeGateway()
install(fake)
try:
    run(rc.read_screen_api("FAC01", "SCR1", "/api/test/search",
                           {"factoryCode": "FAC01"}, HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("no per-factory base falls back to EXTERNAL_API_BASE_URL",
      len(fake.calls) == 1
      and fake.calls[0]["url"] == "http://fallback.example.invalid/api/test/search",
      repr(fake.calls))

use_env()
got, n_calls = blocked_reason("FAC01", "SCR1", "/api/test/search",
                              {"factoryCode": "FAC01"}, SYNTH)
check("no base URL anywhere is blocked as no_base_url",
      got == "no_base_url", "reason=%r" % (got,))
check("no_base_url made no gateway call", n_calls == 0, "calls=%d" % n_calls)

use_two_factory_env(prefix="/api/rest/v1")
fake = FakeGateway()
install(fake)
try:
    run(rc.read_screen_api("FAC01", "SCR1", "/api/test/search",
                           {"factoryCode": "FAC01"}, HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("screen path outside the prefix root is used as-is, prefix never added",
      len(fake.calls) == 1
      and fake.calls[0]["url"] == "http://fac01.example.invalid/api/test/search",
      repr(fake.calls))

use_env(MES_FACTORY_BASE_URLS=json.dumps({"FAC01": "http://fac01.example.invalid"}),
        EXTERNAL_API_PREFIX="/api/rest/v1")
fake = FakeGateway(body={"data": [{"code": "LN1", "name": "Line One"}]})
install(fake)
real_headers = ss.SupplyService._headers
ss.SupplyService._headers = lambda self, path: {"Authorization": "Bearer t"}
try:
    found = run(mc.lookup_code("FAC01", "LN1", "line"))
finally:
    ss.SupplyService._headers = real_headers
    restore()
check("mes_catalog after the shared-helper refactor returns the same row",
      found == {"code": "LN1", "name": "Line One"}, repr(found))
check("mes_catalog URL is unchanged: base + prefix + yaml path",
      len(fake.calls) == 1 and fake.calls[0]["url"]
      == "http://fac01.example.invalid/api/rest/v1/operation/line/search-v2",
      repr(fake.calls))
use_two_factory_env()

fake = FakeGateway(status_code=503, body={"statusCode": "MES_DOWN"})
install(fake)
try:
    result = run(rc.read_screen_api("FAC01", "SCR1", "/api/test/search",
                                    {"factoryCode": "F", "state": "A"},
                                    HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    restore()
check("non-200 status is returned as the gateway reported it",
      result["status"] == 503 and result["data"] == {"statusCode": "MES_DOWN"},
      repr(result))

# Built at run time so no JWT-shaped literal sits in the repo (Tools/kiem_bi_mat.py).
jwt = ".".join(base64.urlsafe_b64encode(part.encode()).decode().rstrip("=")
               for part in ('{"alg":"HS256","typ":"JWT"}', '{"sub":"1"}', "fake-signature"))
fake = FakeGateway(body={"note": "token is " + jwt,
                         "echo": "Bearer USER-TOKEN-VALUE-123",
                         "rows": [{"v": 1}]})
install(fake)
records = []


class _Capture(logging.Handler):
    def emit(self, record):
        records.append(record.getMessage())


handler = _Capture()
root = logging.getLogger()
old_level = root.level
root.addHandler(handler)
root.setLevel(logging.DEBUG)
try:
    result = run(rc.read_screen_api("FAC01", "SCR1", "/api/test/search",
                                    {"factoryCode": "SECRET-PARAM-VALUE", "state": "A"},
                                    HEADERS, catalog=SYNTH, role_screens=FULL_ROLE))
finally:
    root.removeHandler(handler)
    root.setLevel(old_level)
    restore()
blob = json.dumps(result, ensure_ascii=False)
check("token-shaped strings in the body are masked in the result",
      jwt not in blob and "USER-TOKEN-VALUE-123" not in blob, blob[:200])
log_blob = "\n".join(records)
check("no token and no parameter value reaches the log",
      "USER-TOKEN-VALUE-123" not in log_blob and "SECRET-PARAM-VALUE" not in log_blob,
      log_blob[:300])
check("the log line names the parameters without values (log_an_toan)",
      "factoryCode" in log_blob, log_blob[:300])

real = cat.load_catalog()
use_env(MES_FACTORY_BASE_URLS=json.dumps({"DJVN1": "http://djvn1.example.invalid"}),
        EXTERNAL_API_PREFIX="/api/rest/v1")
fake = FakeGateway()
install(fake)
try:
    result = run(rc.read_screen_api(
        "DJVN1", "BI02050101", "/api/rest/v1/factory-configuration/search",
        {"factoryCode": "DJVN1"}, HEADERS, catalog=real, role_screens=FULL_ROLE))
finally:
    restore()
check("real callable API: exactly one GET to the full factory URL, base + catalog path",
      len(fake.calls) == 1 and fake.calls[0]["method"] == "GET"
      and fake.calls[0]["url"]
      == "http://djvn1.example.invalid/api/rest/v1/factory-configuration/search",
      repr(fake.calls))
check("real callable API: result path stays the catalog path_template",
      result["path"] == "/api/rest/v1/factory-configuration/search", repr(result))
check("real callable API: missing_required from the CSV candidates",
      result["missing_required"] == ["factoryPks", "state"], repr(result))

got, n_calls = blocked_reason("DJVN1", "NO_SUCH_SCREEN",
                              "/api/rest/v1/factory-configuration/search", {}, real)
check("real catalog: unknown screen blocked with no gateway call",
      got == "unknown_screen" and n_calls == 0, "reason=%r calls=%d" % (got, n_calls))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

