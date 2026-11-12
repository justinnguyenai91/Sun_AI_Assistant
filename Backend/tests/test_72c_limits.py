# -*- coding: utf-8 -*-
"""Work 7.2 slice C: per-turn MES call limit, page-size cap, call log.

Expectations come from the task text, not from the product code: at most
3 MES calls per question turn through the screen flow, the 4th call is
blocked before the gateway with its own reason; the page size is capped
at 500 (the shared convention the task cites); every call, blocked ones
included, leaves exactly one structured log line naming the asker, the
method, the path template, the HTTP status and the duration, and never
a parameter value, a header or a token. The synthetic catalog below is
hand-written; the page-size parameter names (size / limit as measured
on the packaged CSV, plus pageSize) are stated in the task survey. The
gateway is replaced by a recording fake.

Run: cd Backend && python tests/test_72c_limits.py
"""
import asyncio
import json
import logging
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

import httpx  # noqa: E402

from app.adapters import mes_gateway  # noqa: E402
from app.adapters import oee_service, supply_service, wh_service  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import read_client as rc  # noqa: E402
from app.mes_screens import screen_plan as sp  # noqa: E402
from app.usage import meter  # noqa: E402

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
    def __init__(self, status_code=200):
        self.calls = []
        self.status_code = status_code

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.calls.append({"method": method, "url": url,
                           "params": dict(params or {}), "headers": headers})
        await asyncio.sleep(0)
        return FakeResponse(self.status_code, json.dumps({"rows": [1]}))


REAL_REQUEST = mes_gateway.request


def install(fake):
    mes_gateway.request = fake.request


def restore():
    mes_gateway.request = REAL_REQUEST


def make_param(name):
    return cat.Param(name, [cat.ParamKind("code", 100, 1)], False, 100)


def make_catalog():
    catalog = cat.Catalog()
    screen = cat.Screen("FAC01", "SCR1", "Menu", True, False)
    screen.apis = [
        cat.Api("GET", "/api/test/search", 100, 5,
                [make_param(n) for n in
                 ("factoryCode", "state", "size", "page", "limit")]),
        cat.Api("GET", "/api/test/other", 50, 5,
                [make_param(n) for n in ("factoryCode", "size")]),
    ]
    catalog.screens[("FAC01", "SCR1")] = screen
    return catalog


SYNTH = make_catalog()
HEADERS = {"Authorization": "Bearer FAKE-TOKEN-72C-VALUE"}
os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(
    {"FAC01": "http://fac01.example.invalid"})


def run(coro):
    return asyncio.run(coro)


async def one_call(params=None, path="/api/test/search"):
    return await rc.read_screen_api("FAC01", "SCR1", path,
                                    params or {"factoryCode": "FAC01"},
                                    HEADERS, catalog=SYNTH)


async def call_n(n, params=None):
    out = []
    for _ in range(n):
        out.append(await one_call(params))
    return out


# --- shared page-size constant -------------------------------------------
check("the shared page-size constant is 500",
      mes_gateway.PAGE_SIZE == 500, repr(mes_gateway.PAGE_SIZE))
check("the three services use the one shared constant",
      oee_service.PAGE_SIZE == mes_gateway.PAGE_SIZE
      and supply_service.PAGE_SIZE == mes_gateway.PAGE_SIZE
      and wh_service.PAGE_SIZE == mes_gateway.PAGE_SIZE)
check("the read client cap is the shared constant",
      rc.MAX_PAGE_SIZE == mes_gateway.PAGE_SIZE, repr(rc.MAX_PAGE_SIZE))

# --- per-turn counter: 3 pass, the 4th is blocked -------------------------
fake = FakeGateway()
install(fake)
try:
    async def three_then_fourth():
        rc.reset_turn_calls()
        await call_n(3)
        try:
            await one_call()
        except rc.ReadBlocked as exc:
            return exc.reason
        return None

    reason = run(three_then_fourth())
    check("3 calls in one turn reach the gateway 3 times",
          len(fake.calls) == 3, "calls=%d" % len(fake.calls))
    check("the 4th call is blocked with the limit reason",
          reason == "turn_call_limit", "reason=%r" % (reason,))
    check("the blocked 4th call never reached the gateway",
          len(fake.calls) == 3, "calls=%d" % len(fake.calls))
    rc.reset_turn_calls()
    run(one_call())
    check("a new turn counts from 0 again", len(fake.calls) == 4,
          "calls=%d" % len(fake.calls))
finally:
    restore()

# --- the screen flow entry point resets the counter -----------------------
fake = FakeGateway()
install(fake)
try:
    async def plan_resets():
        rc.reset_turn_calls()
        await call_n(3)
        sp.plan_screen_read("zzz no such screen", "FAC01", catalog=SYNTH)
        await one_call()

    run(plan_resets())
    check("plan_screen_read starts a new turn (counter reset)",
          len(fake.calls) == 4, "calls=%d" % len(fake.calls))
finally:
    restore()

# --- parallel turns do not share the counter ------------------------------
fake = FakeGateway()
install(fake)
try:
    async def worker():
        rc.reset_turn_calls()
        return await call_n(3)

    async def both():
        return await asyncio.gather(worker(), worker())

    results = run(both())
    check("two parallel turns each get their own 3 calls",
          len(results) == 2 and len(fake.calls) == 6,
          "calls=%d" % len(fake.calls))
finally:
    restore()

# --- page-size cap ----------------------------------------------------------
for params, want_size, want_capped in [
    ({"factoryCode": "FAC01", "size": 10000}, 500, ["size"]),
    ({"factoryCode": "FAC01", "size": 100}, 100, []),
    ({"factoryCode": "FAC01", "limit": 9999}, 500, ["limit"]),
]:
    fake = FakeGateway()
    install(fake)
    try:
        rc.reset_turn_calls()
        result = run(one_call(params))
    finally:
        restore()
    got = fake.calls[0]["params"] if fake.calls else {}
    key = "size" if "size" in params else "limit"
    check("page size %r is capped at the gateway as %r" % (params.get(key), want_size),
          got.get(key) == want_size, "gateway params=%r" % (got,))
    check("the cap is noted in the result for %r" % (params,),
          result.get("page_size_capped") == want_capped, repr(result))

fake = FakeGateway()
install(fake)
try:
    rc.reset_turn_calls()
    run(one_call({"factoryCode": "FAC01", "page": 2}))
finally:
    restore()
check("no page-size parameter is invented when none was sent",
      len(fake.calls) == 1 and "size" not in fake.calls[0]["params"]
      and "limit" not in fake.calls[0]["params"],
      repr(fake.calls))
check("the page index parameter is not treated as a page size",
      bool(fake.calls) and fake.calls[0]["params"].get("page") == 2, repr(fake.calls))

# --- the call log -----------------------------------------------------------
meter.start_request(user_name="asker01")
records = []


class _Capture(logging.Handler):
    def emit(self, record):
        records.append(record.getMessage())


handler = _Capture()
root = logging.getLogger()
old_level = root.level
root.addHandler(handler)
root.setLevel(logging.DEBUG)
fake = FakeGateway(status_code=200)
install(fake)
try:
    async def three_plus_blocked():
        rc.reset_turn_calls()
        await call_n(3, {"factoryCode": "SECRET-PARAM-VALUE-72C", "size": 10})
        try:
            await one_call({"factoryCode": "SECRET-PARAM-VALUE-72C"})
        except rc.ReadBlocked:
            pass

    run(three_plus_blocked())
finally:
    root.removeHandler(handler)
    root.setLevel(old_level)
    restore()
call_lines = [line for line in records if "MES screen call" in line]
check("exactly one log line per call, blocked call included",
      len(call_lines) == 4, "lines=%r" % (call_lines,))
if call_lines:
    first = call_lines[0]
    check("the log line names the asker", "asker01" in first, first)
    check("the log line names the method", "GET" in first, first)
    check("the log line names the path template",
          "/api/test/search" in first, first)
    check("the log line names the HTTP status", "status=200" in first, first)
    check("the log line carries a timestamp",
          re.search(r"time=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", first) is not None, first)
    check("the log line carries a duration",
          re.search(r"duration_ms=\d+", first) is not None, first)
if len(call_lines) == 4:
    blocked_line = call_lines[3]
    check("the blocked line says blocked with the limit reason",
          "blocked" in blocked_line and "turn_call_limit" in blocked_line,
          blocked_line)
    check("the blocked line has an empty HTTP status",
          "status= " in blocked_line, blocked_line)
blob = "\n".join(records)
check("no parameter value reaches the log",
      "SECRET-PARAM-VALUE-72C" not in blob, blob[:300])
check("no token value reaches the log",
      "FAKE-TOKEN-72C-VALUE" not in blob, blob[:300])
check("no header reaches the call log lines",
      "Authorization" not in "\n".join(call_lines), "\n".join(call_lines)[:300])

# --- a gateway network error still leaves exactly one log line -------------
FAKE_VALUE = "FAKE-PARAM-VALUE-72C-TIMEOUT"


class FailingGateway:
    def __init__(self):
        self.calls = []

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.calls.append({"method": method, "url": url,
                           "params": dict(params or {}), "headers": headers})
        await asyncio.sleep(0)
        raise httpx.ReadTimeout("timed out waiting for %s" % FAKE_VALUE)


err_records = []


class _ErrCapture(logging.Handler):
    def emit(self, record):
        err_records.append(record.getMessage())


err_handler = _ErrCapture()
err_root = logging.getLogger()
err_old_level = err_root.level
err_root.addHandler(err_handler)
err_root.setLevel(logging.DEBUG)
failing = FailingGateway()
mes_gateway.request = failing.request
try:
    async def failing_call():
        rc.reset_turn_calls()
        try:
            await one_call({"factoryCode": FAKE_VALUE})
        except httpx.ReadTimeout as exc:
            return type(exc).__name__, rc.turn_calls()
        return None, rc.turn_calls()

    raised_name, count_after_error = run(failing_call())
finally:
    err_root.removeHandler(err_handler)
    err_root.setLevel(err_old_level)
    restore()
err_lines = [line for line in err_records if "MES screen call" in line]
check("the failing gateway was reached exactly once",
      len(failing.calls) == 1, "calls=%d" % len(failing.calls))
check("the network exception still reaches the caller unchanged",
      raised_name == "ReadTimeout", "raised=%r" % (raised_name,))
check("the turn counter increased for the failed call",
      count_after_error == 1, "count=%r" % (count_after_error,))
check("exactly one log line for the failed gateway call",
      len(err_lines) == 1, "lines=%r" % (err_lines,))
if err_lines:
    err_line = err_lines[0]
    check("the error log line names the exception class",
          "error=ReadTimeout" in err_line, err_line)
    check("the error log line has an empty HTTP status",
          "status= " in err_line, err_line)
check("the exception message (with a parameter value) stays out of the log",
      FAKE_VALUE not in "\n".join(err_lines), "\n".join(err_lines)[:300])

# --- capping never mutates the caller's params dict --------------------------
fake = FakeGateway()
install(fake)
try:
    rc.reset_turn_calls()
    caller_params = {"factoryCode": "FAC01", "size": 10000}
    run(one_call(caller_params))
finally:
    restore()
check("the caller's params dict is unchanged after capping",
      caller_params == {"factoryCode": "FAC01", "size": 10000},
      repr(caller_params))
check("the gateway still receives the capped page size",
      bool(fake.calls) and fake.calls[0]["params"].get("size") == 500,
      repr(fake.calls))
try:
    cap_source = {"size": 10000, "page": 2}
    capped_params, capped_names = rc._cap_page_size(cap_source)
    cap_copy_ok = (cap_source == {"size": 10000, "page": 2}
                   and capped_params == {"size": 500, "page": 2}
                   and capped_names == ["size"]
                   and capped_params is not cap_source)
except Exception:
    cap_copy_ok = False
check("_cap_page_size copies before capping and leaves its input unchanged",
      cap_copy_ok)

# --- the answer sentence for the limit --------------------------------------
texts = {loc: ktl.cau("screen_call_limit", loc) for loc in ("vi", "en", "ko")}
check("the limit sentence exists in vi/en/ko and names the limit of 3",
      all("3" in t for t in texts.values()), repr(texts))
check("the limit sentence differs per language",
      len(set(texts.values())) == 3, repr(texts))
check("the vi sentence says the reading stopped because of the limit",
      "giới hạn" in texts["vi"] and "dừng" in texts["vi"], texts["vi"])
check("the en sentence says the reading stopped because of the limit",
      "limit" in texts["en"].lower() and "stop" in texts["en"].lower(),
      texts["en"])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
