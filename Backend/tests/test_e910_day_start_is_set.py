# -*- coding: utf-8 -*-
"""E910: day_start.is_set() + the (B) dem_serial fallbacks use it.

Expectations are hand-written from the ticket (de-bai.md), never copied
from product code: unset -> is_set() False and every (B) fallback keeps
the original 06:00 hour (probed at 05:59/06:00/06:30 for rang_sang);
set '07:00' -> is_set() True and gio_tu '07:00' at all three (B) places;
set '06:00' explicitly -> is_set() True, gio_tu '06:00' and the source
unchanged (an explicit 06:00 is set, the unset default is not);
set 'abc' -> is_set() False with exactly one warning and the default
(6, 0); reset -> is_set() False; two asyncio tasks keep different
is_set() values.
Run from Backend: python3 tests/test_e910_day_start_is_set.py
"""
import asyncio
import io
import logging
import os
import sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.ai import day_start  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
DAY = date(2026, 11, 20)
fails = 0
n = 0


def check(name, cond, detail=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI  " + name + ("  -> %r" % (detail,) if detail else ""))


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


# ---------------------------------------------------------------- is_set, unset
check("unset is_set() False", day_start.is_set() is False)
check("unset current_day_start() is (6, 0)", day_start.current_day_start() == (6, 0))

# ---------------------------------------------------------------- set '07:00'
_tok = day_start.set_day_start("07:00")
try:
    check("set '07:00' is_set() True", day_start.is_set() is True)
    check("set '07:00' current is (7, 0)", day_start.current_day_start() == (7, 0))
finally:
    day_start.reset(_tok)
check("reset is_set() False", day_start.is_set() is False)
check("reset current is (6, 0)", day_start.current_day_start() == (6, 0))

# ---------------------------------------------------------------- set '06:00' explicitly
_tok = day_start.set_day_start("06:00")
try:
    check("explicit '06:00' is_set() True", day_start.is_set() is True)
    check("explicit '06:00' current is (6, 0)", day_start.current_day_start() == (6, 0))
finally:
    day_start.reset(_tok)
check("reset after '06:00' is_set() False", day_start.is_set() is False)

# ---------------------------------------------------------------- malformed 'abc'


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


_cap = _Capture()
_log = logging.getLogger("app.ai.day_start")
_log.addHandler(_cap)
_log.setLevel(logging.WARNING)
try:
    _before = len(_cap.records)
    _tok = day_start.set_day_start("abc")
    try:
        check("'abc' is_set() False", day_start.is_set() is False)
        check("'abc' keeps the default (6, 0)", day_start.current_day_start() == (6, 0))
        check("'abc' logs exactly one warning", len(_cap.records) - _before == 1)
        check("warning names only the failure kind, not the value",
              all("abc" not in r.getMessage() for r in _cap.records[_before:]))
    finally:
        day_start.reset(_tok)
    check("reset after 'abc' is_set() False", day_start.is_set() is False)
finally:
    _log.removeHandler(_cap)

# ---------------------------------------------------------------- asyncio isolation


async def _task(value, out, key):
    token = day_start.set_day_start(value)
    try:
        await asyncio.sleep(0)
        out[key] = (day_start.is_set(), day_start.current_day_start())
        await asyncio.sleep(0)
        out[key + "_again"] = (day_start.is_set(), day_start.current_day_start())
    finally:
        day_start.reset(token)


async def _run_both():
    out = {}
    await asyncio.gather(_task("07:00", out, "a"), _task("08:30", out, "b"))
    return out


_seen = asyncio.run(_run_both())
check("two asyncio tasks keep different day starts",
      _seen == {"a": (True, (7, 0)), "a_again": (True, (7, 0)),
                "b": (True, (8, 30)), "b_again": (True, (8, 30))}, _seen)
check("is_set() False after both tasks", day_start.is_set() is False)

# ---------------------------------------------------------------- (B) place 1: moc_tu_sang
check("unset moc gio_tu 06:00", dss.moc_tu_sang(None, DAY, at(DAY, "06:30")).get("gio_tu") == "06:00")
check("unset moc nguon loi_lich", dss.moc_tu_sang(None, DAY, at(DAY, "06:30")).get("nguon") == "loi_lich")
check("unset moc 05:59 rang_sang True", dss.moc_tu_sang(None, DAY, at(DAY, "05:59")).get("rang_sang") is True)
check("unset moc 06:00 rang_sang False", dss.moc_tu_sang(None, DAY, at(DAY, "06:00")).get("rang_sang") is False)
check("unset moc 06:30 rang_sang False", dss.moc_tu_sang(None, DAY, at(DAY, "06:30")).get("rang_sang") is False)
_tok = day_start.set_day_start("07:00")
try:
    _m = dss.moc_tu_sang(None, DAY, at(DAY, "06:30"))
    check("07:00 moc gio_tu 07:00", _m.get("gio_tu") == "07:00", _m)
    check("07:00 moc nguon still loi_lich", _m.get("nguon") == "loi_lich", _m)
finally:
    day_start.reset(_tok)
_tok = day_start.set_day_start("06:00")
try:
    _m = dss.moc_tu_sang(None, DAY, at(DAY, "06:30"))
    check("explicit 06:00 moc gio_tu 06:00", _m.get("gio_tu") == "06:00", _m)
    check("explicit 06:00 moc nguon still loi_lich", _m.get("nguon") == "loi_lich", _m)
finally:
    day_start.reset(_tok)

# ---------------------------------------------------------------- (B) place 2: current_shift_start, loi_lich
check("unset css loi gio_tu 06:00", dss.current_shift_start(None, DAY, at(DAY, "06:30")).get("gio_tu") == "06:00")
check("unset css loi nguon loi_lich", dss.current_shift_start(None, DAY, at(DAY, "06:30")).get("nguon") == "loi_lich")
check("unset css loi 05:59 rang_sang True", dss.current_shift_start(None, DAY, at(DAY, "05:59")).get("rang_sang") is True)
check("unset css loi 06:00 rang_sang False", dss.current_shift_start(None, DAY, at(DAY, "06:00")).get("rang_sang") is False)
check("unset css loi 06:30 rang_sang False", dss.current_shift_start(None, DAY, at(DAY, "06:30")).get("rang_sang") is False)
_tok = day_start.set_day_start("07:00")
try:
    _m = dss.current_shift_start(None, DAY, at(DAY, "06:30"))
    check("07:00 css loi gio_tu 07:00", _m.get("gio_tu") == "07:00", _m)
    check("07:00 css loi nguon still loi_lich", _m.get("nguon") == "loi_lich", _m)
finally:
    day_start.reset(_tok)
_tok = day_start.set_day_start("06:00")
try:
    _m = dss.current_shift_start(None, DAY, at(DAY, "06:30"))
    check("explicit 06:00 css loi gio_tu 06:00", _m.get("gio_tu") == "06:00", _m)
    check("explicit 06:00 css loi nguon still loi_lich", _m.get("nguon") == "loi_lich", _m)
finally:
    day_start.reset(_tok)


# ---------------------------------------------------------------- (B) place 3: giai_khung, factory config unreadable


class _Svc:
    async def lich_hom_nay(self, routing, ngay, token, bao_loi=False):
        return {}


async def _raising(svc, routing, token=None):
    raise RuntimeError("config unreadable")


def _giai(value):
    _orig_factory = dss.factory_day_start
    _orig_now = gio_vn.bay_gio
    dss.factory_day_start = _raising
    gio_vn.bay_gio = lambda: at(DAY, "12:30")
    try:
        if value is None:
            return asyncio.run(dss.giai_khung("dau_ca", "bay_gio", _Svc(), "TMS", None))
        _tok = day_start.set_day_start(value)
        try:
            return asyncio.run(dss.giai_khung("dau_ca", "bay_gio", _Svc(), "TMS", None))
        finally:
            day_start.reset(_tok)
    finally:
        dss.factory_day_start = _orig_factory
        gio_vn.bay_gio = _orig_now


_ngay, _tu, _den, _ks = _giai(None)
check("unset giai_khung gio_tu 06:00", _tu == "06:00", (_tu, _ks))
check("unset giai_khung nguon mac_dinh", _ks.get("nguon") == "mac_dinh", _ks)
_ngay, _tu, _den, _ks = _giai("07:00")
check("07:00 giai_khung gio_tu 07:00", _tu == "07:00", (_tu, _ks))
check("07:00 giai_khung nguon still mac_dinh", _ks.get("nguon") == "mac_dinh", _ks)
_ngay, _tu, _den, _ks = _giai("06:00")
check("explicit 06:00 giai_khung gio_tu 06:00", _tu == "06:00", (_tu, _ks))
check("explicit 06:00 giai_khung nguon still mac_dinh", _ks.get("nguon") == "mac_dinh", _ks)

print("Passed: %d/%d" % (n - fails, n))
sys.exit(1 if fails else 0)

