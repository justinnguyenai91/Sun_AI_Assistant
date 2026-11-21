# -*- coding: utf-8 -*-
"""E900 (GS E898 plan A, from BAO-KHOANH-E899M3): a het_ca answer states
the real window it ran on.

Root behaviour: tier 4 resolves het_ca to real hours (production_intraday
rows[0]{day,start,end}; dem_serial rows[0]{ngay,gio_tu,gio_den}) but the
end DATE was dropped (dem_serial _het[1] discarded; production row has no
end date), and app.py _ke_pi / _ke_ds copied only the run day into
filters, so _khung_tu_ke_hoach could never state the real window on the
paths that actually run (the E889 gate read time_result keys no caller
passes).

Fix pinned here:
(1) adapters return gio_tu / gio_den / ngay_den on the run result when the
    window end is het_ca (production row gains the trio; dem_serial
    giai_khung keeps the chain-end date and chay rows carry it);
(2) app _ke_pi / _ke_ds copy the trio into filters when
    time_window.end == het_ca (dem_serial also via ket_thuc);
(3) _khung_tu_ke_hoach gates on the full trio and calls
    dong_khoang_het_ca(from, gio_tu, ngay_den, gio_den) - the end date is
    the adapter's, never computed in app.

(a) dau_ca->het_ca (fake calendar 06:00-18:00) and 20:00->het_ca (fake
    calendar 20:00 -> 04:00 next day): the frame line states
    'tu 20:00 20/11/2026 den 04:00 21/11/2026' in vi/en/ko (via the
    khoang_het_ca key), and a 3/11-9/11 day range keeps its old line.
(a2) with window.end=het_ca and adapter hours present, the answer frame
    is never left without the range line (vi/en/ko checked).
(b) unchanged: day range, hour->hour, hour->now, adapter without hours
    -> day-only frame line; non-het_ca adapter rows gain no new keys.
(c) the end date comes from the adapter: a plan whose ngay_den is the
    SAME day (adapter-resolved) renders that day, not from+1.
Mutations: removing app step 2 makes the source pins red; computing +1
in app instead of taking ngay_den makes (c) red.
Fake MES/calendar only, no LLM / MES / DB. The groq_keys module is
stubbed in memory only because the snapshot lacks it.
Run: python3 tests/test_e900_shift_end_hours_shown.py (from Backend).
"""
import asyncio
import io
import json
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e900", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://127.0.0.1:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-e900", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
_stub = types.ModuleType("app.ai.groq_keys")
_stub.has_keys = lambda: False
_stub.chat_async = None
_stub.soonest_wait = lambda: 0.0
_stub.keys_overview = lambda: []
sys.modules.setdefault("app.ai.groq_keys", _stub)

import app.app as appmod  # noqa: E402
from app.adapters import auth_plan, oee_service  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
D0 = date(2026, 11, 20)
D1 = date(2026, 11, 21)
CA = [0]
LOI = []


def check(name, cond, extra=""):
    CA[0] += 1
    if cond:
        print("  ok", name)
    else:
        LOI.append(name)
        print("  SAI", name, "|", extra)


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def _utc(day, hhmm):
    return at(day, hhmm).astimezone(UTC)


def raw_seg(line, code, name, start, end, day):
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def day_segs(day, line="CA01"):
    # Hand-written fake calendar: shift 1 06:00-18:00, night shift 20:00-04:00 next day.
    return [raw_seg(line, "D001001", "SHIFT 1", "06:00", "18:00", day),
            raw_seg(line, "D001002", "SHIFT 2", "20:00", "04:00", day)]


CAL_ALL = []
_d = D0 - timedelta(days=2)
while _d <= D1 + timedelta(days=1):
    CAL_ALL += day_segs(_d)
    _d += timedelta(days=1)
ENTRIES = {}
_d = D0 - timedelta(days=2)
while _d <= D1 + timedelta(days=1):
    ENTRIES[_d] = lich_ca.doan_tu_api(day_segs(_d), _d)
    _d += timedelta(days=1)


def pscan(day, hhmm, qty, line="CA01"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty,
            "finalYn": "Y", "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "actualDate": day.isoformat()}


class Mes:
    def __init__(self, lich, rows):
        self.lich, self.rows = lich, rows

    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            return _Rows(self.rows)
        return _Rows()


REAL_BAY = gio_vn.bay_gio


def run_pi(mes, window, now, locale="vi"):
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            return asyncio.run(pi.run({"filters": {"factoryCode": "TMS"},
                                       "args": {"time_window": window}, "text": "x", "locale": locale}))
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


# ------------------------------------------------------------ (1) production adapter
res = run_pi(Mes(CAL_ALL, [pscan(D0, "07:00", 2), pscan(D0, "19:00", 50)]),
             {"start": "dau_ca", "end": "het_ca", "day": D0.isoformat()}, at(D1, "12:00"))
_r = (res.get("rows") or [{}])[0]
check("a pi dau_ca->het_ca row carries 06:00/18:00 same-day trio, count unchanged",
      _r.get("gio_tu") == "06:00" and _r.get("gio_den") == "18:00" and _r.get("ngay_den") == D0.isoformat()
      and _r.get("total") == 2, _r)
res = run_pi(Mes(CAL_ALL, [pscan(D0, "19:00", 50), pscan(D0, "21:00", 3), pscan(D1, "01:00", 4), pscan(D1, "03:00", 50)]),
             {"start": "2026-11-20T20:00+07:00", "end": "het_ca", "day": D0.isoformat()}, at(D1, "02:00"))
_r = (res.get("rows") or [{}])[0]
check("a pi 20:00->het_ca row carries 20:00/04:00 with adapter end date D+1, count unchanged",
      _r.get("gio_tu") == "20:00" and _r.get("gio_den") == "04:00" and _r.get("ngay_den") == D1.isoformat()
      and _r.get("total") == 7, _r)
res = run_pi(Mes(CAL_ALL, [pscan(D0, "07:00", 2)]),
             {"start": "current_shift", "end": "bay_gio", "day": D0.isoformat()}, at(D0, "10:00"))
_r = (res.get("rows") or [{}])[0]
check("b pi hour->now row gains no het_ca keys", "ngay_den" not in _r and "gio_tu" not in _r, _r)
res = run_pi(Mes(CAL_ALL, [pscan(D0, "07:00", 2), pscan(D0, "10:00", 50)]),
             {"start": "2026-11-20T06:00+07:00", "end": "2026-11-20T09:00+07:00", "day": D0.isoformat()}, at(D1, "12:00"))
_r = (res.get("rows") or [{}])[0]
check("b pi hour->hour row gains no het_ca keys", "ngay_den" not in _r and "gio_tu" not in _r, _r)


# ------------------------------------------------------------ (1) dem_serial adapter
class Patch:
    def __init__(self, *items):
        self.items, self.saved = items, []

    def __enter__(self):
        for obj, name, value in self.items:
            self.saved.append((obj, name, getattr(obj, name)))
            setattr(obj, name, value)

    def __exit__(self, *exc):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)


class CalSvc:
    def __init__(self, lich, rows):
        self._defaults = {"TMS": {"factoryPks": "TMS-6"}}
        self.lich, self.rows = lich, rows

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        return self.lich.get(ngay)

    async def _fetch_all(self, routing, path, params, token=None):
        return [dict(r) for r in self.rows]


async def _one_machine(*_a, **_k):
    return {"ma": "M1", "ten": "M1", "process_id": "P1", "so_may": 1}


def scan_row(day, hhmm, qty=1):
    t = _utc(day, hhmm)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": qty, "process": "P1", "lineCode": "CA01"}


def chay_serial(svc, now, args):
    with Patch((oee_service, "get_oee_service", lambda: svc), (gio_vn, "bay_gio", lambda *a, **k: now),
               (dss, "kiem_ngay_args", lambda a: None), (dss, "giai_may", _one_machine),
               (auth_plan, "token_nguoi_hoi", lambda: None)):
        return asyncio.run(dss.chay({"filters": {"factoryCode": "TMS"}, "args": args,
                                     "text": "may M1", "locale": "vi"}))


out = chay_serial(CalSvc(ENTRIES, [scan_row(D0, "19:00"), scan_row(D0, "21:00"), scan_row(D1, "03:00")]),
                  at(D1, "12:00"), {"bat_dau": "2026-11-20T20:00+07:00", "ket_thuc": "het_ca"})
_r = (out.get("rows") or [{}])[0]
check("a ds 20:00->het_ca row carries 20:00/04:00 + ngay_den D+1, count unchanged",
      _r.get("gio_tu") == "20:00" and _r.get("gio_den") == "04:00" and _r.get("ngay_den") == D1.isoformat()
      and _r.get("so_luot") == 2 and out.get("ngay_den") == D1.isoformat(), (out.get("rows"), out.get("chat_text")))
out = chay_serial(CalSvc(ENTRIES, [scan_row(D0, "07:00"), scan_row(D0, "19:00")]),
                  at(D0, "12:00"), {"bat_dau": "dau_ca", "ket_thuc": "het_ca"})
_r = (out.get("rows") or [{}])[0]
check("a ds dau_ca->het_ca row carries 06:00/18:00 + ngay_den same day",
      _r.get("gio_tu") == "06:00" and _r.get("gio_den") == "18:00" and _r.get("ngay_den") == D0.isoformat()
      and _r.get("so_luot") == 1, (out.get("rows"), out.get("chat_text")))
out = chay_serial(CalSvc(ENTRIES, [scan_row(D0, "07:00")]),
                  at(D0, "12:00"), {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"})
_r = (out.get("rows") or [{}])[0]
check("b ds dau_ca->now row gains no ngay_den", "ngay_den" not in _r and "ngay_den" not in out, out.get("rows"))


# ------------------------------------------------------------ (2)+(3) app frame line
def khung_loc(entity, filters, locale, args=None):
    plan = {"entity": entity, "filters": filters}
    if args:
        plan["args"] = args
    return appmod._khung_tu_ke_hoach(plan, locale)


_F_HET = {"factoryCode": "TMS", "from": D0.isoformat(), "to": D0.isoformat(),
          "gio_tu": "20:00", "gio_den": "04:00", "ngay_den": D1.isoformat()}
for _loc in ("vi", "en", "ko"):
    _kh = khung_loc("production", dict(_F_HET), _loc,
                    args={"time_window": {"start": "2026-11-20T20:00+07:00", "end": "het_ca", "day": D0.isoformat()}})
    check("a/a2 %s frame states the real het_ca window, not numbers alone" % _loc,
          bool(_kh) and "20:00 20/11/2026" in _kh and "04:00 21/11/2026" in _kh and len(_kh.splitlines()) >= 2, _kh)
_kh = khung_loc("production", {"factoryCode": "TMS", "from": D0.isoformat(), "to": D0.isoformat(),
                               "gio_tu": "06:00", "gio_den": "18:00", "ngay_den": D0.isoformat()}, "vi",
                args={"time_window": {"start": "dau_ca", "end": "het_ca", "day": D0.isoformat()}})
check("a frame states dau_ca->het_ca 06:00-18:00 same day",
      bool(_kh) and "06:00 20/11/2026" in _kh and "18:00 20/11/2026" in _kh, _kh)
_kh = khung_loc("production", {"factoryCode": "TMS", "from": "2026-11-03", "to": "2026-11-09"}, "vi")
check("b day-range frame unchanged (dates only, no hour line)",
      bool(_kh) and "03/11/2026" in _kh and "09/11/2026" in _kh and "20:00" not in _kh and "04:00" not in _kh, _kh)
_kh = khung_loc("production", {"factoryCode": "TMS", "from": D0.isoformat(), "to": D0.isoformat()}, "vi",
                args={"time_window": {"start": "2026-11-20T20:00+07:00", "end": "het_ca", "day": D0.isoformat()}})
check("b het_ca window but adapter returned no hours -> day-only frame",
      bool(_kh) and "20:00" not in _kh and "04:00" not in _kh, _kh)
_kh = khung_loc("serial_count", {"factoryCode": "TMS", "from": D0.isoformat(), "to": D0.isoformat(),
                                 "gio_tu": "20:00", "gio_den": "04:00", "ngay_den": D0.isoformat()}, "vi",
                args={"time_window": {"start": "2026-11-20T20:00+07:00", "end": "het_ca", "day": D0.isoformat()}})
check("c end date is the adapter ngay_den (same day kept, never +1 in app)",
      bool(_kh) and "04:00 20/11/2026" in _kh and "21/11/2026" not in _kh, _kh)

# ------------------------------------------------------------ (2) source pins for step 2
_SRC = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
check("step2 pi copies gio_tu/gio_den/ngay_den from the adapter row on het_ca",
      '"ngay_den": str(_end_date_pi)[:10]' in _SRC and '"gio_tu": str(_start_pi)[:5]' in _SRC
      and '_tw_pi.get("end")' in _SRC, "")
check("step2 ds copies gio_tu/gio_den/ngay_den from the adapter row on het_ca",
      '"ngay_den": str(_end_date_ds)[:10]' in _SRC and '"gio_tu": str(_start_ds)[:5]' in _SRC, "")
check("khung gate reads ngay_den and passes it as the end date (no fs.to on the new path)",
      'dong_khoang_het_ca(fs.get("from"), _gt, _end_date, _gd, locale)' in _SRC, "")

print("Passed: %d/%d" % (CA[0] - len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
