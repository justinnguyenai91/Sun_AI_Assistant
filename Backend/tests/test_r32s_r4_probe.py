# -*- coding: utf-8 -*-
"""MUSE-R-32S-R4C probe (review of the 661ced03 fix): factory_day_start must
let declaration errors surface.

Hand-written expectations from the brief (question 3):
- A fake service whose factory_start_hour raises any class in
  auth_plan.LOI_KHAI_BAO -> factory_day_start re-raises it, never returns
  the default hour.
- factory_start_hour raises an ordinary error -> factory_day_start returns
  (default_day_start(), 'mac_dinh') and does NOT cache the failure: a
  second call reads the service again.
- factory_start_hour returns an hour -> ('HH:MM', 'factory_config'), and
  the successful value IS cached: a second call does not re-read.
- The same three behaviours on the _fetch_all branch (service without
  factory_start_hour), with rows carrying code ST00000001.
The token object must reach the inner call unchanged (identity check).
Fake services, no network, no DB. Run from Backend:
    python3 tests/test_r32s_r4_probe.py
"""
import asyncio
import io
import os
import sys

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import auth_plan  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402

FAILS = []
COUNT = [0]
TOKEN = object()


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


class HourService:
    """Service WITH factory_start_hour: behaviour set by `mode`."""

    def __init__(self, mode, exc=None):
        self.mode = mode
        self.exc = exc
        self.calls = 0
        self.seen_tokens = []

    async def factory_start_hour(self, routing, token=None):
        self.calls += 1
        self.seen_tokens.append(token)
        if self.mode == "raise":
            raise self.exc
        return "07:30"


class FetchService:
    """Service with ONLY _fetch_all (no factory_start_hour)."""

    _defaults = {}

    def __init__(self, mode, exc=None):
        self.mode = mode
        self.exc = exc
        self.calls = 0
        self.seen_tokens = []

    async def _fetch_all(self, routing, path, params, token=None):
        self.calls += 1
        self.seen_tokens.append(token)
        if self.mode == "raise":
            raise self.exc
        return [{"code": "ST00000001", "paramValue": "05:45:00"}]


def make_exc(cls):
    try:
        return cls()
    except TypeError:
        return cls("probe")


def run(coro):
    return asyncio.run(coro)


def raises_loi(svc):
    try:
        run(dss.factory_day_start(svc, "TMS", TOKEN))
    except auth_plan.LOI_KHAI_BAO:
        return True
    except Exception:
        return False
    return False


DEFAULT = dss.default_day_start()

# --- Branch 1: service implements factory_start_hour -----------------------
for cls in auth_plan.LOI_KHAI_BAO:
    svc = HourService("raise", make_exc(cls))
    check("hour-branch: %s from factory_start_hour propagates (no default hour)" % cls.__name__,
          raises_loi(svc) and svc.calls == 1, (svc.calls,))
    check("hour-branch: %s failure is not cached (second call re-reads and re-raises)" % cls.__name__,
          raises_loi(svc) and svc.calls == 2, (svc.calls,))

svc = HourService("raise", ValueError("ordinary failure"))
got1 = run(dss.factory_day_start(svc, "TMS", TOKEN))
got2 = run(dss.factory_day_start(svc, "TMS", TOKEN))
check("hour-branch: ordinary error -> (default_day_start(), 'mac_dinh')",
      got1 == (DEFAULT, "mac_dinh") and got2 == (DEFAULT, "mac_dinh"), (got1, got2))
check("hour-branch: ordinary failure is not cached (service read twice)",
      svc.calls == 2, svc.calls)
check("hour-branch: token reaches factory_start_hour unchanged",
      svc.seen_tokens == [TOKEN, TOKEN], svc.seen_tokens)

svc = HourService("ok")
got1 = run(dss.factory_day_start(svc, "TMS", TOKEN))
got2 = run(dss.factory_day_start(svc, "TMS", TOKEN))
check("hour-branch: config hour -> ('07:30', 'factory_config')",
      got1 == ("07:30", "factory_config") and got2 == ("07:30", "factory_config"), (got1, got2))
check("hour-branch: successful value is cached (service read once)",
      svc.calls == 1, svc.calls)

# --- Branch 2: service only has _fetch_all ---------------------------------
for cls in auth_plan.LOI_KHAI_BAO:
    svc = FetchService("raise", make_exc(cls))
    check("fetch-branch: %s from _fetch_all propagates (no default hour)" % cls.__name__,
          raises_loi(svc) and svc.calls == 1, (svc.calls,))

svc = FetchService("raise", RuntimeError("ordinary failure"))
got1 = run(dss.factory_day_start(svc, "TMS", TOKEN))
got2 = run(dss.factory_day_start(svc, "TMS", TOKEN))
check("fetch-branch: ordinary error -> (default_day_start(), 'mac_dinh')",
      got1 == (DEFAULT, "mac_dinh") and got2 == (DEFAULT, "mac_dinh"), (got1, got2))
check("fetch-branch: ordinary failure is not cached (service read twice)",
      svc.calls == 2, svc.calls)
check("fetch-branch: token reaches _fetch_all unchanged",
      svc.seen_tokens == [TOKEN, TOKEN], svc.seen_tokens)

svc = FetchService("ok")
got1 = run(dss.factory_day_start(svc, "TMS", TOKEN))
got2 = run(dss.factory_day_start(svc, "TMS", TOKEN))
check("fetch-branch: ST00000001 rows -> ('05:45', 'factory_config')",
      got1 == ("05:45", "factory_config") and got2 == ("05:45", "factory_config"), (got1, got2))
check("fetch-branch: successful value is cached (service read once)",
      svc.calls == 1, svc.calls)

print("TONG: %d ca, SAI: %d" % (COUNT[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
