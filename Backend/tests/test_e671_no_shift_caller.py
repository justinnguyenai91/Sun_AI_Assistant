# -*- coding: utf-8 -*-
"""E671 (GS E668 (2)): the two current_shift callers must ask back when no
shift is running, instead of counting the K1 06:00 default.

Source: shift_frame reports 'khong_co_ca' when a calendar exists for the
asked day or the previous day but no shift is running now (the previous
day's night shift has ended and today has none). Both callers must surface
that as HoiLai('chua_vao_ca') with no counting: dem_serial_service
.current_shift_start and the production_intraday current_shift window.

Expectations are hand-written from the brief (de-bai.md) and the owner laws
(GS E668 (2) + 4.5 + H69), never copied from product code. The ask-back
sentence is pinned in vi/en/ko from khung_tra_loi 'hoi_ky_chua_vao_ca'
(the brief quotes the vi text; en/ko are the same entry). NOTE: a bare
dss HoiLai('chua_vao_ca') does NOT render that sentence today — its
ds_chua_vao_ca template needs den/tu/nguon, so e.text() leaks placeholders
(see CAN-S2.txt); this suite pins the reason + no-counting and the sentence
in three languages, not the rendering. No LLM, no MES, no DB, no docker.
Run from Backend: python3 tests/test_e671_no_shift_caller.py
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import auth_plan  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
PREV = date(2026, 11, 15)
DAY = date(2026, 11, 16)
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
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(UTC)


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


def night_segs(day, line="CA01"):
    return [raw_seg(line, "D001001", "SHIFT 1", "08:00", "17:00", day),
            raw_seg(line, "D001002", "SHIFT 2", "20:00", "05:00", day)]


# Previous day only: SHIFT 1 08:00-17:00, SHIFT 2 20:00-05:00. The asked
# day carries an empty entry only.
LICH_PREV_ONLY = [lich_ca.doan_tu_api(night_segs(PREV), PREV),
                  lich_ca.doan_tu_api([], DAY)]


# --- (a) current_shift_start: ended night shift -> ask back, no numbers ---
def expect_ask(name, lich, hhmm):
    try:
        got = dss.current_shift_start(lich, DAY, at(DAY, hhmm))
    except dss.HoiLai as e:
        check(name, e.ly_do == "chua_vao_ca", (type(e).__name__, e.ly_do))
        return
    except Exception as e:  # noqa: BLE001 - any other error is a failure
        check(name, False, repr(e))
        return
    check(name, False, got)


for _hhmm in ("09:00", "15:00", "20:30", "05:01", "05:00"):
    expect_ask("a ended night shift, asked %s: HoiLai chua_vao_ca" % _hhmm,
               LICH_PREV_ONLY, _hhmm)


def expect_frame(name, lich, hhmm, gio_tu, nguon):
    try:
        got = dss.current_shift_start(lich, DAY, at(DAY, hhmm))
    except Exception as e:  # noqa: BLE001
        check(name, False, repr(e))
        return
    check(name, (got.get("gio_tu"), got.get("nguon"), got.get("chua_vao_ca"),
                 got.get("ngay")) == (gio_tu, nguon, False, PREV), got)


for _hhmm in ("02:00", "04:59"):
    expect_frame("a night shift still running, asked %s: PREV 20:00 lich" % _hhmm,
                 LICH_PREV_ONLY, _hhmm, "20:00", "lich")

# --- (c) no calendar on either day -> K1 06:00, unchanged ---
try:
    _m = dss.current_shift_start([], DAY, at(DAY, "09:00"))
    check("c no calendar at all: K1 06:00 mac_dinh",
          (_m.get("gio_tu"), _m.get("nguon"), _m.get("chua_vao_ca"))
          == ("06:00", "mac_dinh", False), _m)
except Exception as e:  # noqa: BLE001
    check("c no calendar at all: K1 06:00 mac_dinh", False, repr(e))
try:
    _m = dss.current_shift_start([lich_ca.doan_tu_api([], PREV),
                                  lich_ca.doan_tu_api([], DAY)],
                                 DAY, at(DAY, "09:00"))
    check("c empty entries both days: K1 06:00 mac_dinh",
          (_m.get("gio_tu"), _m.get("nguon"), _m.get("chua_vao_ca"))
          == ("06:00", "mac_dinh", False), _m)
except Exception as e:  # noqa: BLE001
    check("c empty entries both days: K1 06:00 mac_dinh", False, repr(e))
try:
    _m = dss.current_shift_start([], DAY, at(DAY, "09:00"), ("06:00", "factory_config"))
    check("c no calendar, configured day start: K1 06:00 factory_config",
          (_m.get("gio_tu"), _m.get("nguon")) == ("06:00", "factory_config"), _m)
except Exception as e:  # noqa: BLE001
    check("c no calendar, configured day start: K1 06:00 factory_config", False, repr(e))


# --- (d) one line has today's calendar, the other does not: as before ---
MIXED = [lich_ca.doan_tu_api(night_segs(PREV, "CA01") + night_segs(PREV, "CA02"), PREV),
         lich_ca.doan_tu_api(night_segs(DAY, "CA02"), DAY)]
try:
    _m = dss.current_shift_start(MIXED, DAY, at(DAY, "09:00"))
    _pl = {f.get("line"): (f.get("gio_tu"), f.get("nguon")) for f in _m.get("per_line", [])}
    check("d mixed lines 09:00: CA01 K1 06:00, CA02 lich 08:00",
          _pl == {"CA01": ("06:00", "mac_dinh"), "CA02": ("08:00", "lich")}, _m)
except Exception as e:  # noqa: BLE001
    check("d mixed lines 09:00: CA01 K1 06:00, CA02 lich 08:00", False, repr(e))
try:
    _m = dss.current_shift_start(MIXED, DAY, at(DAY, "02:00"))
    _pl = {f.get("line"): (f.get("gio_tu"), f.get("nguon")) for f in _m.get("per_line", [])}
    check("d mixed lines 02:00: both lines PREV 20:00 lich",
          _pl == {"CA01": ("20:00", "lich"), "CA02": ("20:00", "lich")}, _m)
except Exception as e:  # noqa: BLE001
    check("d mixed lines 02:00: both lines PREV 20:00 lich", False, repr(e))


# --- ask-back sentence in three languages (brief-quoted vi text) ---
_WANT = {
    "vi": "H\u00f4m nay ch\u01b0a v\u00e0o ca \u2014 b\u1ea1n mu\u1ed1n xem ca h\u00f4m qua kh\u00f4ng?",
    "en": "Today's shift has not started yet \u2014 do you want yesterday's shift instead?",
    "ko": "\uc624\ub298 \uad50\ub300\uac00 \uc544\uc9c1 \uc2dc\uc791\ub418\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4 \u2014 \uc5b4\uc81c \uad50\ub300\ub97c \ubcf4\uc2dc\uaca0\uc2b5\ub2c8\uae4c?",
}
for _lg, _want in _WANT.items():
    _got = ktl.cau("hoi_ky_chua_vao_ca", _lg)
    check("ask-back sentence in %s" % _lg, _got == _want, _got)


# --- (b) production_intraday with a fake service and a fake calendar ---
REAL_BAY = gio_vn.bay_gio


class Mes:
    def __init__(self, lich, rows):
        self.lich, self.rows = lich, rows
        self.scan_params = None

    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            self.scan_params = dict(params or {})
            return _Rows(self.rows)
        return _Rows()


async def run_pi(mes, window, now):
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                return "ok", await pi.run({"filters": {"factoryCode": "TMS"},
                                           "args": {"time_window": window},
                                           "text": "x", "locale": "vi"}), ""
            except Exception as e:  # noqa: BLE001
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


def pscan(day, hhmm, qty, line="CA01"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9",
            "serialQty": qty, "finalYn": "Y", "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "actualDate": day.isoformat()}


CAL_PREV_ONLY = night_segs(PREV)
SCANS = [pscan(PREV, "21:00", 2), pscan(DAY, "01:00", 3),
         pscan(DAY, "07:00", 4), pscan(DAY, "10:00", 5)]
WIN = {"start": "current_shift", "end": "bay_gio", "day": DAY.isoformat()}

for _hhmm in ("09:00", "15:00", "20:30", "05:01"):
    _mes = Mes(CAL_PREV_ONLY, SCANS)
    _kind, _res, _why = asyncio.run(run_pi(_mes, WIN, at(DAY, _hhmm)))
    check("b intraday ended night shift, asked %s: HoiLai chua_vao_ca, no scan" % _hhmm,
          _kind == "raise" and _why == "chua_vao_ca" and _mes.scan_params is None,
          (_kind, _res, _why, _mes.scan_params))

_mes = Mes(CAL_PREV_ONLY, SCANS)
_kind, _res, _why = asyncio.run(run_pi(_mes, {"start": "current_shift", "end": "het_ca",
                                              "day": DAY.isoformat()}, at(DAY, "09:00")))
check("b intraday ended night shift, het_ca end: HoiLai chua_vao_ca, no scan",
      _kind == "raise" and _why == "chua_vao_ca" and _mes.scan_params is None,
      (_kind, _res, _why, _mes.scan_params))

for _hhmm, _total in (("02:00", 5), ("04:59", 5)):
    _kind, _res, _why = asyncio.run(run_pi(Mes(CAL_PREV_ONLY, SCANS), WIN, at(DAY, _hhmm)))
    check("b intraday night shift running, asked %s: window from PREV 20:00, total %d" % (_hhmm, _total),
          _kind == "ok" and _res["rows"] and _res["rows"][0]["total"] == _total
          and _res["rows"][0]["start"] == "20:00" and _res["rows"][0]["day"] == PREV.isoformat(),
          (_kind, _why, str(_res)[:200]))

print(("DAT" if not FAILS else "HONG") + " - %d loi / %d ca" % (len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)

