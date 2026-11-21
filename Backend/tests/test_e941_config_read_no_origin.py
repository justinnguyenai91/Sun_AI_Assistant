# -*- coding: utf-8 -*-
"""E941 — a Factory Configuration read must not mark the MES API origin.

The day-start Factory Configuration read (GET /factory-configuration/search)
is auxiliary: it only supplies the day-start hour, it is not the data the
answer is built from. When a turn reads warehouse data and that config, the
source block must say only "kho"; when a turn reads real MES data, the source
must still say "mes_api"; when a turn reads only the config, no origin at all.

Covers both _fetch_all branches: cache-miss (the gateway must be called with
cacheable=False, because the gateway marks ORIGIN_API only for cacheable
reads) and cache-hit (this module's own mark_origin call).

Run:  python tests/test_e941_config_read_no_origin.py   (from Backend).
No real Groq / MES / warehouse / Redis / DB call: mes_gateway.request is faked.
"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.setdefault("EXTERNAL_API_BASE_URL", "http://mes.test:9080")
os.environ.setdefault("EXTERNAL_API_PREFIX", "/api/rest/v1")
os.environ.setdefault("EXTERNAL_API_TOKEN", "svc-test-token-e941")
os.environ.setdefault("MES_FACTORY_BASE_URLS", json.dumps({"TMS": "http://mes.test:9080"}))

from app.adapters import auth_plan, data_notes, mes_gateway  # noqa: E402
from app.adapters import oee_service as oe  # noqa: E402
from app.adapters.dem_serial_service import FACTORY_CONFIG_PATH  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


CONFIG_ROWS = {"data": {"content": [{"code": "ST00000001", "paramValue": "07:00:00"}], "totalPages": 1}}
DATA_ROWS = {"data": [{"actualDate": "2026-11-01", "lineCode": "L1", "serialQty": 10}]}

CALLS = []
REAL_REQUEST = mes_gateway.request


async def fake_request(method, url, *, params=None, headers=None, timeout=60, cacheable=True, **kw):
    # Mirror the real gateway contract (mes_gateway.py): every response marks
    # the fetch time, but the API origin only for cacheable reads.
    import time as _time
    CALLS.append({"url": url, "cacheable": cacheable})
    data_notes.mark_fetch(_time.time())
    if cacheable:
        data_notes.mark_origin(data_notes.ORIGIN_API)
    if url.endswith(FACTORY_CONFIG_PATH):
        body = CONFIG_ROWS
    else:
        body = DATA_ROWS
    return mes_gateway.CachedResponse(200, json.dumps(body), url=url)


def origins():
    return data_notes.snapshot()["origins"]


async def main():
    mes_gateway.request = fake_request
    _khai = auth_plan.dich_vu("kiem_thu")
    _khai.__enter__()
    try:
        svc = oe.OeeService()
        params = {"factoryCode": "TMS", "factoryPks": "TMS-6"}

        # (a) warehouse read + config read: miss then hit -> origin only "kho".
        data_notes.begin()
        data_notes.mark_origin(data_notes.ORIGIN_KHO, "01/11")
        CALLS.clear()
        rows = await svc._fetch_all("TMS", FACTORY_CONFIG_PATH, params)
        check("(a) config miss returns the config row", len(rows) == 1)
        check("(a) config miss: origin stays kho", origins() == [data_notes.ORIGIN_KHO])
        check("(a) config miss: gateway called uncacheable", len(CALLS) == 1 and CALLS[0]["cacheable"] is False)
        rows = await svc._fetch_all("TMS", FACTORY_CONFIG_PATH, params)
        check("(a) config hit returns the config row", len(rows) == 1)
        check("(a) config hit: origin stays kho", origins() == [data_notes.ORIGIN_KHO])
        check("(a) config hit: no second gateway call", len(CALLS) == 1)

        # (b) real MES data read: miss then hit -> origin "mes_api".
        svc._cache.clear()
        data_notes.begin()
        CALLS.clear()
        rows = await svc._fetch_all("TMS", oe.SCAN_PATH, {"from": "2026-11-01", "to": "2026-11-01"})
        check("(b) data miss returns data rows", len(rows) == 1)
        check("(b) data miss: origin is mes_api", origins() == [data_notes.ORIGIN_API])
        check("(b) data miss: gateway called cacheable", len(CALLS) == 1 and CALLS[0]["cacheable"] is True)
        rows = await svc._fetch_all("TMS", oe.SCAN_PATH, {"from": "2026-11-01", "to": "2026-11-01"})
        check("(b) data hit: origin stays mes_api", origins() == [data_notes.ORIGIN_API])
        # Same turn state cleared, data served from the _fetch_all cache only:
        # the cache-hit mark in _fetch_all is what records the API origin here.
        data_notes.begin()
        rows = await svc._fetch_all("TMS", oe.SCAN_PATH, {"from": "2026-11-01", "to": "2026-11-01"})
        check("(b) data hit in a new turn: origin is mes_api", origins() == [data_notes.ORIGIN_API])

        # (c) config read only, then asked again: no origin at all.
        svc._cache.clear()
        data_notes.begin()
        CALLS.clear()
        await svc._fetch_all("TMS", FACTORY_CONFIG_PATH, params)
        check("(c) config-only miss: no origin", origins() == [])
        await svc._fetch_all("TMS", FACTORY_CONFIG_PATH, params)
        check("(c) config-only hit: no origin", origins() == [])
    finally:
        _khai.__exit__(None, None, None)
        mes_gateway.request = REAL_REQUEST


asyncio.run(main())
print("Passed: %d/%d" % (total - fails, total))
if fails:
    print("HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1)
print("DAT — 0 loi")
