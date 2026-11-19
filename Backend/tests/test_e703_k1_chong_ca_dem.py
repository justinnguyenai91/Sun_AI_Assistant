# -*- coding: utf-8 -*-
"""E703 (GS E703 + E699 P) — a no-calendar day's K1 frame must not overlap
 yesterday's night shift.

Hand-written expectations from the ticket and the laws it cites (GS E703,
GS E694): on a day with no shift calendar the K1 frame starts at
max(factory-configuration hour, end of the last shift of the previous day
in the same scope, line -> factory). The S2 scenario: yesterday's calendar
20:00-08:00 counted until 08:00, so a 09:00 count on the no-calendar day
starting K1 at 06:00 would count 06:00-08:00 twice. Previous day with no
calendar, or with no shift ending after the configured hour, keeps the
configured hour; a previous-day calendar whose last shift has no end
keeps it too (E694); a calendar read failure is unchanged.

Run: python3 tests/test_e703_k1_chong_ca_dem.py (from Backend).
No network, no DB.
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("HIEU_CAU_THOI_GIAN", "bat")

from app.ai import lich_ca  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import shift_frame  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


PREV = date(2026, 11, 18)
DAY = date(2026, 11, 19)
CFG = ("06:00", "factory_config")


def row(shift, start, end, line_id="L1", day=PREV):
    return {"factory_code": "TMS", "line_id": line_id, "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m)


def at_vn(day, hhmm):
    return at(day, hhmm).replace(tzinfo=VN)


def frame(rows, day, hhmm, **kw):
    kw.setdefault("day_start", CFG)
    return shift_frame.current_shift_frame(rows, factory="TMS", day=day,
                                           now=at(day, hhmm), **kw)


# ------------------------------------------------ (a) today no calendar,
# yesterday night shift 20:00-08:00: the 09:00 K1 frame starts at 08:00.
CAL_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
            row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00")]
f = frame(CAL_PREV, DAY, "09:00")
check("(a) 09:00 K1 starts 08:00 (end of yesterday's night shift), not 06:00",
      f["name"] == "SHIFT 1" and f["start"] == datetime(2026, 11, 19, 8, 0)
      and f["source"] == "factory_config" and f["level"] == "k1", f)
f = frame(CAL_PREV, DAY, "20:30")
check("(a) 20:30 K1 still starts 08:00",
      f["start"] == datetime(2026, 11, 19, 8, 0) and f["level"] == "k1", f)

# ------------------------------------------------ (b) yesterday has no
# night shift (day shift 08:00-17:00): K1 keeps the configured 06:00.
DAY_ONLY = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 17:00")]
f = frame(DAY_ONLY, DAY, "09:00")
check("(b) yesterday day shift only: K1 starts 06:00",
      f["start"] == datetime(2026, 11, 19, 6, 0) and f["level"] == "k1", f)

# ------------------------------------------------ (c) yesterday has no
# calendar at all: K1 keeps 06:00.
f = frame([], DAY, "09:00")
check("(c) no calendar at all: K1 starts 06:00",
      f["start"] == datetime(2026, 11, 19, 6, 0) and f["source"] == "factory_config", f)

# ------------------------------------------------ (d) 07:30 still belongs
# to yesterday's night shift (GS E694 unchanged).
f = frame(CAL_PREV, DAY, "07:30")
check("(d) 07:30: still yesterday's SHIFT 2 (20:00-08:00), source lich",
      f["name"] == "SHIFT 2" and f["start"] == datetime(2026, 11, 18, 20, 0)
      and f["end"] == datetime(2026, 11, 19, 8, 0) and f["source"] == "lich", f)

# ------------------------------------------------ (e) a line with its own
# calendar today is unchanged; scopes do not leak into each other.
WITH_TODAY = CAL_PREV + [row("SHIFT 1", "2026-11-19 08:00", "2026-11-19 20:00", day=DAY)]
f = frame(WITH_TODAY, DAY, "09:00")
check("(e) line with today's calendar: keeps its 08:00 calendar frame",
      f["per_line"].get("L1", {}).get("start") == datetime(2026, 11, 19, 8, 0)
      and f["source"] == "lich", f)
TWO_SCOPES = [row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00", line_id="L1"),
              row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 07:00", line_id="L2")]
check("(e) scope L1: K1 start is L1's own night end 08:00",
      shift_frame.k1_frame_start(CFG, DAY, at(DAY, "09:00"), rows=TWO_SCOPES, line_id="L1")
      == datetime(2026, 11, 19, 8, 0))
check("(e) scope L2: K1 start is L2's own night end 07:00 (no leak from L1)",
      shift_frame.k1_frame_start(CFG, DAY, at(DAY, "09:00"), rows=TWO_SCOPES, line_id="L2")
      == datetime(2026, 11, 19, 7, 0))
FAC_SCOPE = [row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00", line_id="L1"),
             row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 07:30", line_id=None)]
check("(e) line without yesterday rows falls back to the factory scope end 07:30",
      shift_frame.k1_frame_start(CFG, DAY, at(DAY, "09:00"), rows=FAC_SCOPE, line_id="L9")
      == datetime(2026, 11, 19, 7, 30))

# ------------------------------------------------ (h) yesterday's night
# shift ended 05:00, before the configured hour: K1 keeps 06:00.
EARLY_END = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
             row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 05:00")]
f = frame(EARLY_END, DAY, "09:00")
check("(h) night shift ended 05:00 < 06:00: K1 starts 06:00",
      f["start"] == datetime(2026, 11, 19, 6, 0) and f["level"] == "k1", f)

# ------------------------------------------------ previous day's last
# shift has no calendar end (open-ended): configured hour kept (E694);
# calendar read failure unchanged.
OPEN_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
             {"factory_code": "TMS", "line_id": "L1", "process_id": None,
              "date": PREV.isoformat(), "shift": "SHIFT 2",
              "fixed_start_at": datetime(2026, 11, 18, 20, 0),
              "fixed_end_at": None, "open_end": True,
              "is_valid": True, "fixed_is_valid": True, "excluded": False}]
f = frame(OPEN_PREV, DAY, "09:00")
check("open-ended last shift yesterday: K1 keeps 06:00 (E694)",
      f["start"] == datetime(2026, 11, 19, 6, 0) and f["source"] == "factory_config", f)
f = shift_frame.current_shift_frame(None, factory="TMS", day=DAY, now=at(DAY, "10:00"),
                                    day_start=("07:00", "factory_config"))
check("calendar read failure: K1 07:00 with source loi_lich, as before",
      f["start"] == datetime(2026, 11, 19, 7, 0) and f["source"] == "loi_lich", f)

# ------------------------------------------------ (f) the dem_serial and
# production_intraday paths give the same K1 start as shift_frame in (a).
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


PREV_SEGS = [raw_seg("L1", "D001001", "SHIFT 1", "08:00", "20:00", PREV),
             raw_seg("L1", "D001002", "SHIFT 2", "20:00", "08:00", PREV)]
# dem_serial entries in the shape current_shift_start consumes (doan
# segments carrying absolute start/end datetimes, as _shift_rows_by_line
# documents). NOTE (CAN-S2): entries built by lich_ca.doan_tu_api lose
# the overnight segment's end -- `doan` is bounded by the 06:00
# production day, so SHIFT 2 survives only as a dau_ca start and the
# row comes out open-ended; the live dem_serial path therefore cannot
# see the 08:00 end until that is fixed outside this ticket's files.
entries = [{"doan": [{"line": "L1", "ten_ca": "SHIFT 1",
                      "bat_dau": at_vn(PREV, "08:00"), "ket_thuc": at_vn(PREV, "20:00")},
                     {"line": "L1", "ten_ca": "SHIFT 2",
                      "bat_dau": at_vn(PREV, "20:00"), "ket_thuc": at_vn(DAY, "08:00")}]},
           {"doan": []}]
m = dss.current_shift_start(entries, DAY, at_vn(DAY, "09:00"), CFG)
check("(f) dem_serial current_shift_start 09:00: K1 start 08:00, same as shift_frame",
      m.get("gio_tu") == "08:00" and m.get("bat_dau_dt") == at_vn(DAY, "08:00")
      and m.get("k1") is True, m)


class MesCfg:
    def __init__(self, lich, rows, cfg=None):
        self.lich, self.rows, self.cfg = lich, rows, cfg or []

    async def fetch(self, factory, path, params, token=None):
        if path == "/factory-configuration/search":
            return _Rows(self.cfg)
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            return _Rows(self.rows)
        return _Rows()


REAL_BAY = gio_vn.bay_gio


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
            except Exception as e:  # noqa: BLE001 - reported as a failed check below
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


def pscan(day, hhmm, qty, line="L1"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty,
            "finalYn": "Y", "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}


# Scans at 06:30 and 07:30 fall in the overlap (already counted by the
# night shift); only the 08:30 scan belongs to the K1 window [08:00, 09:00).
kind, res, why = asyncio.run(run_pi(
    MesCfg(PREV_SEGS, [pscan(DAY, "06:30", 4), pscan(DAY, "07:30", 2), pscan(DAY, "08:30", 3)],
           cfg=[{"code": "ST00000001", "paramValue": "06:00:00"}]),
    {"start": "current_shift", "end": "bay_gio", "day": DAY.isoformat()}, at_vn(DAY, "09:00")))
check("(f) production_intraday 09:00: K1 window starts 08:00, total 3 (overlap scans out)",
      kind == "ok" and res.get("rows") and res["rows"][0]["total"] == 3
      and res["rows"][0]["start"] == "08:00", (kind, why, str(res)[:300]))

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
