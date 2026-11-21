# -*- coding: utf-8 -*-
"""E902: one production-day start per enquiry turn, from context.

Expectations are hand-written from the ticket (de-bai.md), never copied
from product code: unset -> every reader keeps the old 06:00 results
(probed at 05:59/06:00/06:30); set '07:00' -> ngay_sx_cua(20/11 06:30)
is 19/11, ky_con_chay_sx(19/11) is True, moc_ngay_sx(20/11) is 00:00Z,
shift_frame safety_end is 07:00, scan_count window is 07:00-07:00;
'07:30' moves lich_ca/shift_frame/scan_count by the minute; 'abc' /
'25:00' keep the default with one warning; reset restores the default;
two asyncio tasks keep different day starts.
Run from Backend: python3 tests/test_e902_day_start_ctx.py
"""
import asyncio
import io
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import scan_count_service as scs  # noqa: E402
from app.ai import day_start, lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import shift_frame  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
D19 = date(2026, 11, 19)
D20 = date(2026, 11, 20)
D21 = date(2026, 11, 21)

fails = 0
n = 0


def check(name, cond, detail=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI  " + name + ("  -> %r" % (detail,) if detail else ""))


def at_vn(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def _utc(day, hhmm):
    return at_vn(day, hhmm).astimezone(UTC)


def raw_seg(day, start, end, minutes):
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-L1", "finalYn": "Y", "line": {"code": "L1"}},
            "shift": {"code": "D001001", "name": "SHIFT 1"},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": minutes}


def frame_row(start, end, day=D20):
    return {"factory_code": "TMS", "line_id": None, "process_id": None,
            "date": day.isoformat(), "shift": "SHIFT 1",
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


# ---------------------------------------------------------------- default (unset)
check("default current_day_start is (6, 0)", day_start.current_day_start() == (6, 0))
check("default moc_ngay_sx(20/11) is 23:00Z 19/11",
      lich_ca.moc_ngay_sx(D20) == datetime(2026, 11, 19, 23, 0, tzinfo=UTC))
check("default ngay_sx_cua 05:59 is 19/11", lich_ca.ngay_sx_cua(at_vn(D20, "05:59")) == D19)
check("default ngay_sx_cua 06:00 is 20/11", lich_ca.ngay_sx_cua(at_vn(D20, "06:00")) == D20)
check("default ngay_sx_cua 06:30 is 20/11", lich_ca.ngay_sx_cua(at_vn(D20, "06:30")) == D20)
check("default ky_con_chay_sx(19/11, 20/11 06:30) is False",
      lich_ca.ky_con_chay_sx(D19, at_vn(D20, "06:30")) is False)
_late = frame_row("2026-11-21 06:30", "2026-11-21 14:30")
check("default safety_end 06:00: frame starting 06:30 next day is ambiguous",
      shift_frame.resolve_shift_frame([_late], work_date=D20,
                                      selector={"kind": "code", "value": "SHIFT 1"})["status"] == "ambiguous")
check("default production_day_window is 06:00-06:00",
      scs.production_day_window(D20) == (at_vn(D20, "06:00"), at_vn(D21, "06:00")))
check("default _period_from_args day is 06:00-06:00",
      scs._period_from_args({"day": "2026-11-20"}) == (at_vn(D20, "06:00"), at_vn(D21, "06:00")))

# ---------------------------------------------------------------- set '07:00'
_tok = day_start.set_day_start("07:00")
try:
    check("07:00 ngay_sx_cua(20/11 06:30) is 19/11", lich_ca.ngay_sx_cua(at_vn(D20, "06:30")) == D19)
    check("07:00 ky_con_chay_sx(19/11, 20/11 06:30) is True",
          lich_ca.ky_con_chay_sx(D19, at_vn(D20, "06:30")) is True)
    check("07:00 moc_ngay_sx(20/11) is 00:00Z 20/11",
          lich_ca.moc_ngay_sx(D20) == datetime(2026, 11, 20, 0, 0, tzinfo=UTC))
    check("07:00 ngay_sx_cua 06:59 is 19/11", lich_ca.ngay_sx_cua(at_vn(D20, "06:59")) == D19)
    check("07:00 ngay_sx_cua 07:00 is 20/11", lich_ca.ngay_sx_cua(at_vn(D20, "07:00")) == D20)
    _f = shift_frame.resolve_shift_frame([_late], work_date=D20,
                                         selector={"kind": "code", "value": "SHIFT 1"})
    check("07:00 safety_end 07:00: frame starting 06:30 next day is ok",
          _f["status"] == "ok" and _f["start"] == datetime(2026, 11, 21, 6, 30), _f)
    _f2 = shift_frame.resolve_shift_frame([_late], work_date=D20,
                                          selector={"kind": "code", "value": "SHIFT 1"},
                                          day_start=("06:00", "mac_dinh"))
    check("explicit day_start 06:00 beats context 07:00 (ambiguous again)",
          _f2["status"] == "ambiguous", _f2)
    check("07:00 production_day_window is 07:00-07:00",
          scs.production_day_window(D20, 7) == (at_vn(D20, "07:00"), at_vn(D21, "07:00")))
    check("07:00 _period_from_args day is 07:00-07:00 (fallback)",
          scs._period_from_args({"day": "2026-11-20"}) == (at_vn(D20, "07:00"), at_vn(D21, "07:00")))
    check("explicit args day_start_hour 5 beats context 07:00",
          scs._period_from_args({"day": "2026-11-20", "day_start_hour": 5})
          == (at_vn(D20, "05:00"), at_vn(D21, "05:00")))
finally:
    day_start.reset(_tok)
check("reset after 07:00 restores (6, 0)", day_start.current_day_start() == (6, 0))

# ---------------------------------------------------------------- set '07:30'
_tok = day_start.set_day_start("07:30")
try:
    check("07:30 ngay_sx_cua 07:15 is 19/11", lich_ca.ngay_sx_cua(at_vn(D20, "07:15")) == D19)
    check("07:30 ngay_sx_cua 07:29 is 19/11", lich_ca.ngay_sx_cua(at_vn(D20, "07:29")) == D19)
    check("07:30 ngay_sx_cua 07:30 is 20/11", lich_ca.ngay_sx_cua(at_vn(D20, "07:30")) == D20)
    check("07:30 moc_ngay_sx(20/11) is 00:30Z 20/11",
          lich_ca.moc_ngay_sx(D20) == datetime(2026, 11, 20, 0, 30, tzinfo=UTC))
    _late30 = frame_row("2026-11-21 07:15", "2026-11-21 14:30")
    check("07:30 safety_end 07:30: frame starting 07:15 next day is ok",
          shift_frame.resolve_shift_frame([_late30], work_date=D20,
                                          selector={"kind": "code", "value": "SHIFT 1"})["status"] == "ok")
    check("07:30 production_day_window(7, 30) is 07:30-07:30",
          scs.production_day_window(D20, 7, 30) == (at_vn(D20, "07:30"), at_vn(D21, "07:30")))
    check("07:30 _period_from_args day is 07:30-07:30 (fallback keeps minutes)",
          scs._period_from_args({"day": "2026-11-20"}) == (at_vn(D20, "07:30"), at_vn(D21, "07:30")))
    _segs = [raw_seg(D20, "06:00", "07:00", 60), raw_seg(D20, "07:30", "15:30", 480)]
    _out = lich_ca.doan_tu_api(_segs, D20)
    check("07:30 doan_tu_api moc is 00:30Z 20/11",
          _out["moc"] == datetime(2026, 11, 20, 0, 30, tzinfo=UTC), _out.get("moc"))
    check("07:30 doan_tu_api segments sit at -90 and 0 minutes from the anchor",
          [d["tu"] for d in _out["doan"]] == [-90.0, 0.0], _out["doan"])
finally:
    day_start.reset(_tok)


# ---------------------------------------------------------------- invalid + reset
check("parse_day_start('07:30') is (7, 30)", day_start.parse_day_start("07:30") == (7, 30))
check("parse_day_start('25:00') is None", day_start.parse_day_start("25:00") is None)
check("parse_day_start('abc') is None", day_start.parse_day_start("abc") is None)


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
    day_start.set_day_start("abc")
    check("'abc' keeps the default (6, 0)", day_start.current_day_start() == (6, 0))
    check("'abc' logs exactly one warning", len(_cap.records) - _before == 1)
    _before = len(_cap.records)
    day_start.set_day_start("25:00")
    check("'25:00' keeps the default (6, 0)", day_start.current_day_start() == (6, 0))
    check("'25:00' logs exactly one warning", len(_cap.records) - _before == 1)
    check("warning names only the failure kind, not the value",
          all("abc" not in r.getMessage() and "25:00" not in r.getMessage()
              for r in _cap.records))
finally:
    _log.removeHandler(_cap)

# ---------------------------------------------------------------- asyncio isolation


async def _task(value, out, key):
    token = day_start.set_day_start(value)
    try:
        await asyncio.sleep(0)
        out[key] = day_start.current_day_start()
        await asyncio.sleep(0)
        out[key + "_again"] = day_start.current_day_start()
    finally:
        day_start.reset(token)


async def _run_both():
    out = {}
    await asyncio.gather(_task("07:00", out, "a"), _task("08:30", out, "b"))
    return out


_seen = asyncio.run(_run_both())
check("two asyncio tasks keep different day starts",
      _seen == {"a": (7, 0), "a_again": (7, 0), "b": (8, 30), "b_again": (8, 30)}, _seen)
check("day start is back to the default after both tasks",
      day_start.current_day_start() == (6, 0))

# ---------------------------------------------------------------- scan_count minute plumbing


def _counted(serials, cutoff):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": cutoff, "snapshot": "x"}


def _dw_of(value):
    async def _fn(a, b):
        return value
    return _fn


def _api_of(value):
    async def _fn(a, b):
        return {"serials": value, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0}
    return _fn


_NODE = {"node_type": "line", "code": "L1", "has_machine": True, "stations_without_machine": ["WS2"]}
_T0 = at_vn(D20, "07:30")
_T1 = at_vn(D21, "07:30")
_out = asyncio.run(scs.count_scans("FAC01", _NODE, ["WS1", "WS2"], [10], _T0, _T1,
                                  day_start_hour=7, day_start_minute=30,
                                  source1_dw=_dw_of(_counted(10, _T1)),
                                  source2_dw=_dw_of(_counted(8, _T1)),
                                  source1_api=_api_of(9), source2_api=_api_of(7)))
check("count_scans keeps the 07:30 axis (hour and minute)",
      _out.get("axis_start_hour") == 7 and _out.get("axis_start_minute") == 30, _out)
check("count_scans still counts both sources over the 07:30 window",
      (_out.get("source1") or {}).get("serials") == 10
      and (_out.get("source2") or {}).get("serials") == 8, _out)
try:
    scs.production_day_window(D20, 7, 60)
    check("minute 60 raises ValueError", False)
except ValueError:
    check("minute 60 raises ValueError", True)

print("Passed: %d/%d" % (n - fails, n))
sys.exit(1 if fails else 0)

