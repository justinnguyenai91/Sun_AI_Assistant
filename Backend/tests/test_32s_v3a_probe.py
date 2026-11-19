# -*- coding: utf-8 -*-
"""MUSE-R-32S-V3A probes: independent review of the S2 slice-A round-3 changes.

Scope under review (product code is NOT modified by this review):
  1. dem_serial_service._shift_rows_by_line: a calendar-day shift start with
     no later start on the same line builds no segment (the old guessed
     +12h end was removed).
  2. Factory-day-start caches moved to module-level weakref.WeakKeyDictionary
     (dem_serial_service.factory_day_start, oee_service.factory_start_hour).

Expectations are hand-written from the brief and from the documented
contracts in the product docstrings (a line with no usable calendar falls
back to a K1 frame; factory_start_hour returns None on any error; failures
are not cached). Fake calendars, fake services, fixed clocks; no network,
no DB. Run from Backend: ../.venv/bin/python tests/test_32s_v3a_probe.py
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
DAY = date(2026, 11, 2)
FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def _utc(day, hhmm):
    return at(day, hhmm).astimezone(UTC)


def seg(line, name, start, end, day=DAY):
    """One doan segment as doan_tu_api returns it (absolute UTC bounds)."""
    b = _utc(day, start)
    e = _utc(day, end)
    if e <= b:
        e += timedelta(days=1)
    return {"line": line, "ten_ca": name, "ca": name, "bat_dau": b, "ket_thuc": e}


def dau(line, name, start, day=DAY):
    """One dau_ca_ngay_lich entry: only a shift START is known, no end."""
    return {"line": line, "ten_ca": name, "ca": name, "bat_dau": _utc(day, start)}


def entry(doan=None, dau_ca=None):
    return {"ngay_sx": DAY, "doan": doan or [], "dau_ca_ngay_lich": dau_ca or [], "ghi_chu": []}


def scan(day, hhmm, line):
    t = _utc(day, hhmm)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": 1, "lineCode": line}


def line_windows_of(frame, now):
    """Caller wiring of dem_serial_service.chay: per-line windows from a frame."""
    out = {}
    for f in frame.get("per_line") or []:
        if isinstance(f, dict) and f.get("line") and isinstance(f.get("bat_dau_dt"), datetime):
            end = f.get("ket_thuc_dt") if isinstance(f.get("ket_thuc_dt"), datetime) else now
            out[str(f["line"])] = (f["bat_dau_dt"], min(end, now))
    return out or None


# ---------------------------------------------------------- 1. one-shift line
# A line whose ONLY shift that day is known by a single dau_ca start at 05:00
# (no segment end, no next shift start on that line).
SINGLE = entry(dau_ca=[dau("ONE1", "SHIFT 1", "05:00")])
NORMAL = entry(doan=[seg("NORM1", "SHIFT 1", "06:00", "18:00"),
                     seg("NORM1", "SHIFT 2", "18:00", "06:00")])

rows_by_line = dss._shift_rows_by_line([SINGLE])
check("guard: single start with no next start invents no segment (no guessed end)",
      all(r.get("fixed_end_at") is None for r in rows_by_line.get("ONE1") or []), rows_by_line)

frame = dss.current_shift_start([NORMAL, SINGLE], DAY, at(DAY, "10:00"), ("06:00", "factory_config"))
per_lines = {f.get("line") for f in frame.get("per_line") or []}
check("single-shift line still gets a per-line frame (K1 fallback contract)",
      "ONE1" in per_lines, frame.get("per_line"))

now10 = at(DAY, "10:00")
counted = dss.dem([scan(DAY, "05:30", "ONE1"), scan(DAY, "07:00", "NORM1")],
                  DAY, frame["gio_tu"], frame["gio_den"], line_windows_of(frame, now10))
check("single-shift line scan at 05:30 (after its 05:00 shift start) is counted",
      counted.get("so_luot") == 2, counted)

frame_text = dss.mo_ta_khung_sang(frame, "vi")
check("missing single-shift line is reported somewhere in the frame/answer",
      "ONE1" in frame_text or bool(frame.get("ghi_chu") or frame.get("thieu_line")),
      (frame_text, {k: frame.get(k) for k in ("ghi_chu", "thieu_line")}))

solo = dss.current_shift_start([SINGLE], DAY, at(DAY, "10:00"), ("06:00", "factory_config"))
check("solo single-shift line: per_line is not empty and names the line",
      bool(solo.get("per_line")) and solo["per_line"][0].get("line") == "ONE1", solo)

# A line with two dau_ca starts and no segments: at 20:30 its running shift
# is the 18:00 one; the 18:00 start has no later start, so it builds no row.
TWO_STARTS = entry(dau_ca=[dau("TWO1", "SHIFT 1", "06:00"), dau("TWO1", "SHIFT 2", "18:00")])
frame2 = dss.current_shift_start([TWO_STARTS], DAY, at(DAY, "20:30"), ("06:00", "factory_config"))
two_frames = [f for f in frame2.get("per_line") or [] if f.get("line") == "TWO1"]
check("last start of the day (18:00) is the running shift at 20:30",
      bool(two_frames) and two_frames[0].get("gio_tu") == "18:00" and two_frames[0].get("ten_ca") == "SHIFT 2",
      frame2.get("per_line"))

# Control: a line with ONE real segment (start AND end known) is unaffected.
SEG_ONLY = entry(doan=[seg("SEG1", "SHIFT 1", "06:00", "18:00")])
frame3 = dss.current_shift_start([SEG_ONLY], DAY, at(DAY, "10:00"), ("06:00", "factory_config"))
seg_frames = [f for f in frame3.get("per_line") or [] if f.get("line") == "SEG1"]
check("control: single real segment line keeps its 06:00 frame",
      bool(seg_frames) and seg_frames[0].get("gio_tu") == "06:00", frame3.get("per_line"))

# ------------------------------------------------- 2. weak-key cache TypeError
CFG_0700 = [{"code": "ST00000001", "paramValue": "07:00:00"}]
CFG_0800 = [{"code": "ST00000001", "paramValue": "08:00:00"}]


def bare_oee(fetch):
    """An OeeService without __init__ (no env/DB): only what factory_start_hour uses."""
    svc = oee_service.OeeService.__new__(oee_service.OeeService)
    svc._defaults = {}
    svc._fetch_all = fetch
    return svc


def ok_fetch(rows, counter):
    async def fetch(factory, path, params, token=None):
        counter[0] += 1
        return [dict(r) for r in rows]
    return fetch


class UnhashableOee(oee_service.OeeService):
    """Defining __eq__ without __hash__ makes instances unhashable: a
    WeakKeyDictionary cannot key them and raises TypeError."""
    def __eq__(self, other):
        return self is other


_unh_counter = [0]
_unh = UnhashableOee.__new__(UnhashableOee)
_unh._defaults = {}
_unh._fetch_all = ok_fetch(CFG_0700, _unh_counter)
try:
    got = asyncio.run(_unh.factory_start_hour("TMS"))
    check("oee factory_start_hour on an unhashable service returns the hour (or None), never raises",
          got == "07:00", got)
except Exception as e:
    check("oee factory_start_hour on an unhashable service returns the hour (or None), never raises",
          False, "%s: %s" % (type(e).__name__, e))


class SlottedSvc:
    """No __dict__ and no __weakref__ slot: instances cannot be weak-referenced."""
    __slots__ = ("calls",)

    def __init__(self):
        self.calls = 0

    async def _fetch_all(self, routing, path, params, token=None):
        self.calls += 1
        return [dict(r) for r in CFG_0700]


_slot = SlottedSvc()
try:
    first = asyncio.run(dss.factory_day_start(_slot, "TMS"))
    second = asyncio.run(dss.factory_day_start(_slot, "TMS"))
    check("dem_serial factory_day_start on a non-weakref-able service: no raise, hour read, no cache possible",
          first == ("07:00", "factory_config") and second == first and _slot.calls == 2,
          (first, second, _slot.calls))
except Exception as e:
    check("dem_serial factory_day_start on a non-weakref-able service: no raise, hour read, no cache possible",
          False, "%s: %s" % (type(e).__name__, e))


class UnhashableFake:
    def __eq__(self, other):
        return self is other

    async def factory_start_hour(self, routing, token=None):
        return "07:00"


try:
    got = asyncio.run(dss.factory_day_start(UnhashableFake(), "TMS"))
    check("dem_serial factory_day_start on an unhashable service: no raise, config hour returned",
          got == ("07:00", "factory_config"), got)
except Exception as e:
    check("dem_serial factory_day_start on an unhashable service: no raise, config hour returned",
          False, "%s: %s" % (type(e).__name__, e))

# ------------------------------------------------- 3. cache isolation
class HourSvc:
    """Plain service with its own factory_start_hour (identity eq/hash)."""
    def __init__(self, hour):
        self.hour = hour
        self.calls = 0

    async def factory_start_hour(self, routing, token=None):
        self.calls += 1
        return self.hour


_a, _b = HourSvc("07:00"), HourSvc("08:00")
a1 = asyncio.run(dss.factory_day_start(_a, "TMS"))
a2 = asyncio.run(dss.factory_day_start(_a, "TMS"))
b1 = asyncio.run(dss.factory_day_start(_b, "TMS"))
b2 = asyncio.run(dss.factory_day_start(_b, "TMS"))
check("dem_serial: two instances keep separate caches (07:00 vs 08:00, each read once)",
      a1 == a2 == ("07:00", "factory_config") and b1 == b2 == ("08:00", "factory_config")
      and _a.calls == 1 and _b.calls == 1, (a1, b1, _a.calls, _b.calls))

_ca, _cb = [0], [0]
_oa = bare_oee(ok_fetch(CFG_0700, _ca))
_ob = bare_oee(ok_fetch(CFG_0800, _cb))
oa1 = asyncio.run(_oa.factory_start_hour("TMS"))
oa2 = asyncio.run(_oa.factory_start_hour("TMS"))
ob1 = asyncio.run(_ob.factory_start_hour("TMS"))
check("oee: two instances keep separate caches (07:00 vs 08:00, each fetched once)",
      oa1 == oa2 == "07:00" and ob1 == "08:00" and _ca[0] == 1 and _cb[0] == 1,
      (oa1, ob1, _ca[0], _cb[0]))


class NamedSvc:
    """Value equality: two DISTINCT objects that compare equal and hash equal
    (e.g. a service keyed by factory name). WeakKeyDictionary is a dict, so
    equal keys alias the same cache entry: the second service reuses the
    first service's cached hour and its factory_start_hour is never read."""
    def __init__(self, name, hour):
        self.name, self.hour, self.calls = name, hour, 0

    def __eq__(self, other):
        return isinstance(other, NamedSvc) and other.name == self.name

    def __hash__(self):
        return hash(self.name)

    async def factory_start_hour(self, routing, token=None):
        self.calls += 1
        return self.hour


# E738 T: the cache is keyed by the service OBJECT in a WeakKeyDictionary
# (dem_serial_service.py:374-376, 412-418), so two objects that compare equal
# and hash equal alias the same entry by dict semantics; the old expectation
# (identity isolation) contradicts that intentional keying (S2 slice-A round-3
# move to module-level WeakKeyDictionary; squash base 9e5cddd, no separable
# commit/date, as in E734). Production OeeService defines no __eq__ (identity
# equality) and runs as the get_oee_service() singleton (oee_service.py:1532-
# 1536), so no cross-factory leak: different factories are separate inner
# routing keys. The two fakes differ only in the hour they return, same
# routing "TMS", same token None -- not a factory/token difference (no U).
_n1, _n2 = NamedSvc("TMS", "07:00"), NamedSvc("TMS", "08:00")
n1 = asyncio.run(dss.factory_day_start(_n1, "TMS"))
n2 = asyncio.run(dss.factory_day_start(_n2, "TMS"))
check("dem_serial: two distinct but equal services share one cache entry",
      n1 == ("07:00", "factory_config") and n2 == ("07:00", "factory_config")
      and _n1.calls == 1 and _n2.calls == 0,
      (n1, n2, _n1.calls, _n2.calls))

# ------------------------------------------------- 4. failures are not cached
class FlakyHourSvc:
    """factory_start_hour raises on the first call, then returns an hour."""
    def __init__(self):
        self.calls = 0

    async def factory_start_hour(self, routing, token=None):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("fake first-read failure")
        return "07:00"


_flaky = FlakyHourSvc()
f1 = asyncio.run(dss.factory_day_start(_flaky, "TMS"))
f2 = asyncio.run(dss.factory_day_start(_flaky, "TMS"))
check("dem_serial: a failed factory_start_hour is retried, not cached (default, then 07:00 config)",
      f1 == (dss.default_day_start(), "mac_dinh") and f2 == ("07:00", "factory_config") and _flaky.calls == 2,
      (f1, f2, _flaky.calls))


def flaky_fetch(counter):
    async def fetch(factory, path, params, token=None):
        counter[0] += 1
        if counter[0] == 1:
            raise RuntimeError("fake first-read failure")
        return [dict(r) for r in CFG_0700]
    return fetch


_fc = [0]
_fo = bare_oee(flaky_fetch(_fc))
e1 = asyncio.run(_fo.factory_start_hour("TMS"))
e2 = asyncio.run(_fo.factory_start_hour("TMS"))
e3 = asyncio.run(_fo.factory_start_hour("TMS"))
check("oee: a failed read returns None, is retried, and the success is then cached",
      e1 is None and e2 == "07:00" and e3 == "07:00" and _fc[0] == 2, (e1, e2, e3, _fc[0]))

_mc = [0]


async def _missing_then_found(factory, path, params, token=None):
    _mc[0] += 1
    if _mc[0] == 1:
        return []  # configuration row missing on the first read
    return [dict(r) for r in CFG_0700]


_mo = bare_oee(_missing_then_found)
m1 = asyncio.run(_mo.factory_start_hour("TMS"))
m2 = asyncio.run(_mo.factory_start_hour("TMS"))
check("oee: a missing configuration row (None) is not cached either",
      m1 is None and m2 == "07:00" and _mc[0] == 2, (m1, m2, _mc[0]))

# Both layers stacked, as in production: dem_serial over a real OeeService
# whose first configuration read fails.
_sc = [0]
_stacked = bare_oee(flaky_fetch(_sc))
s1 = asyncio.run(dss.factory_day_start(_stacked, "TMS"))
s2 = asyncio.run(dss.factory_day_start(_stacked, "TMS"))
check("stacked dem_serial+oee: first failure falls back to default, retry reaches 07:00 config",
      s1 == (dss.default_day_start(), "mac_dinh") and s2 == ("07:00", "factory_config") and _sc[0] == 2,
      (s1, s2, _sc[0]))

print("%s - %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)
