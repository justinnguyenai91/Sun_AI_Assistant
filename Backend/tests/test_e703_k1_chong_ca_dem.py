# -*- coding: utf-8 -*-
"""E703 (GS E703 + E699 P) — a no-calendar day's K1 frame must not overlap
 yesterday's night shift.

Hand-written expectations from the ticket and the laws it cites (GS E703,
GS E694): the K1 *start* itself (k1_frame_start, pure) is still
max(factory-configuration hour, end of the last shift of the previous day
in the same scope, line -> factory). The S2 scenario: yesterday's calendar
20:00-08:00 counted until 08:00, so a 09:00 count on the no-calendar day
starting K1 at 06:00 would count 06:00-08:00 twice. But the E671 law
(E671 ed575e08 / GS E668(2), GS E837-E838 (S2 E836-V2)) replaces the old
K1 pins on every no-shift-running call: when a calendar exists for the
previous day (or the day) but no shift is running now, there is no K1
fallback — current_shift_frame reports the 'khong_co_ca' frame, the
dem_serial path raises HoiLai('chua_vao_ca') and the intraday path
raises HoiLai('no_shift_running'). A day with no calendar at all, or a
calendar read failure, keeps the configured hour (E694); a previous-day
calendar whose last shift has no end keeps it too (E694).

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

from app.ai import khung_tra_loi as ktl  # noqa: E402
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


def check_hoi_lai(name, fn, ly_do):
    """Expect fn() to raise dss.HoiLai with exactly `ly_do` (E671 ed575e08
    / GS E668(2), GS E837-E838 (S2 E836-V2)). Any other raise, or a
    normal return, fails the case; nothing is swallowed."""
    COUNT[0] += 1
    try:
        got = fn()
    except dss.HoiLai as e:
        if e.ly_do != ly_do:
            FAILS.append(name)
            print("SAI:", name, "->", "HoiLai ly_do=%r, expected %r" % (e.ly_do, ly_do))
        return
    except Exception as e:  # noqa: BLE001 - any other raise is a failure, reported not swallowed
        FAILS.append(name)
        print("SAI:", name, "->", "raised %s instead of HoiLai(%r)" % (type(e).__name__, ly_do))
        return
    FAILS.append(name)
    print("SAI:", name, "->", "returned %r instead of HoiLai(%r)" % (got, ly_do))


def check_khong_co_ca(name, f):
    """Expect a current_shift_frame result to be the 'khong_co_ca' frame
    (E671 ed575e08 / GS E668(2)): no running shift, no K1 fallback."""
    check(name, f["start"] is None and f["end"] is None and f["name"] is None
          and f["source"] == shift_frame.SOURCE_NO_SHIFT and f["level"] is None, f)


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
# yesterday night shift 20:00-08:00. OLD K1 pins were '09:00 K1 starts
# 08:00 (end of yesterday's night shift)' and '20:30 K1 still starts
# 08:00'. E671 ed575e08 / GS E668(2), GS E837-E838 (S2 E836-V2): a
# calendar exists for the previous day but no shift is running now, so
# there is no K1 fallback — the frame reports 'khong_co_ca'.
CAL_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
            row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 08:00")]
check_khong_co_ca("(a) 09:00 no shift running: khong_co_ca frame, no K1 08:00",
                    frame(CAL_PREV, DAY, "09:00"))
check_khong_co_ca("(a) 20:30 no shift running: khong_co_ca frame, no K1 08:00",
                    frame(CAL_PREV, DAY, "20:30"))

# ------------------------------------------------ (b) yesterday has no
# night shift (day shift 08:00-17:00). OLD K1 pin was 'K1 starts 06:00'.
# E671 ed575e08 / GS E668(2), GS E837-E838 (S2 E836-V2): a calendar
# exists for the previous day but no shift is running at 09:00, so the
# frame reports 'khong_co_ca', no K1 fallback.
DAY_ONLY = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 17:00")]
check_khong_co_ca("(b) yesterday day shift only, 09:00: khong_co_ca frame, no K1 06:00",
                    frame(DAY_ONLY, DAY, "09:00"))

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
# shift ended 05:00, before the configured hour. OLD K1 pin was 'K1
# starts 06:00'. E671 ed575e08 / GS E668(2), GS E837-E838 (S2 E836-V2):
# a calendar exists for the previous day but no shift is running at
# 09:00, so the frame reports 'khong_co_ca', no K1 fallback.
EARLY_END = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
             row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 05:00")]
check_khong_co_ca("(h) night shift ended 05:00 < 06:00, 09:00: khong_co_ca frame, no K1 06:00",
                    frame(EARLY_END, DAY, "09:00"))

# ------------------------------------------------ previous day's last
# shift has no calendar end (open-ended): configured hour kept (E694);
# calendar read failure unchanged.
OPEN_PREV = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
             {"factory_code": "TMS", "line_id": "L1", "process_id": None,
              "date": PREV.isoformat(), "shift": "SHIFT 2",
              "fixed_start_at": datetime(2026, 11, 18, 20, 0),
              "fixed_end_at": None, "open_end": True,
              "is_valid": True, "fixed_is_valid": True, "excluded": False}]
# OLD K1 pin was 'open-ended last shift yesterday: K1 keeps 06:00
# (E694)'. E671 ed575e08 / GS E668(2), GS E837-E838 (S2 E836-V2): a
# calendar exists for the previous day but no shift is running at 09:00
# (the open-ended last shift does not count as running here), so the
# frame reports 'khong_co_ca', no K1 fallback. (E694 still governs the
# K1 *start* value itself, used by k1_frame_start.)
check_khong_co_ca("open-ended last shift yesterday, 09:00: khong_co_ca frame, no K1 06:00",
                    frame(OPEN_PREV, DAY, "09:00"))
f = shift_frame.current_shift_frame(None, factory="TMS", day=DAY, now=at(DAY, "10:00"),
                                    day_start=("07:00", "factory_config"))
check("calendar read failure: K1 07:00 with source loi_lich, as before",
      f["start"] == datetime(2026, 11, 19, 7, 0) and f["source"] == "loi_lich", f)

# ------------------------------------------------ (f) the dem_serial and
# production_intraday paths on the no-shift-running day. OLD pins gave
# them the same K1 start as shift_frame in (a) (08:00). E671 ed575e08 /
# GS E668(2), GS E837-E838 (S2 E836-V2): no shift is running at 09:00,
# so both ask back instead of counting a K1 window.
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
# OLD K1 pin was 'dem_serial current_shift_start 09:00: K1 start 08:00,
# same as shift_frame'. E671 ed575e08 / GS E668(2), GS E837-E838
# (S2 E836-V2): no shift is running at 09:00, so the direct path asks
# back instead of a K1 frame.
check_hoi_lai("(f) dem_serial current_shift_start 09:00: raises HoiLai chua_vao_ca, no K1 08:00",
              lambda: dss.current_shift_start(entries, DAY, at_vn(DAY, "09:00"), CFG),
              "chua_vao_ca")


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
            except dss.HoiLai as e:
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
            except Exception as e:  # noqa: BLE001 - any other raise is a different failure
                return "raise-other", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


def pscan(day, hhmm, qty, line="L1"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty,
            "finalYn": "Y", "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}


# OLD pin was 'production_intraday 09:00: K1 window starts 08:00, total 3
# (overlap scans out)'. E671 ed575e08 / GS E668(2), GS E837-E838
# (S2 E836-V2): no shift is running at 09:00, so the intraday path asks
# back (HoiLai 'no_shift_running') instead of counting a K1 window —
# the scans are never counted. The ask-back question itself is checked
# through the real khung_tra_loi function, not a hand-copied string.
kind, res, why = asyncio.run(run_pi(
    MesCfg(PREV_SEGS, [pscan(DAY, "06:30", 4), pscan(DAY, "07:30", 2), pscan(DAY, "08:30", 3)],
           cfg=[{"code": "ST00000001", "paramValue": "06:00:00"}]),
    {"start": "current_shift", "end": "bay_gio", "day": DAY.isoformat()}, at_vn(DAY, "09:00")))
check("(f) production_intraday 09:00: raises HoiLai no_shift_running, no K1 count",
      kind == "raise" and res == "HoiLai" and why == "no_shift_running", (kind, res, why))
check("(f) ask-back question is the real ds_no_shift_running text (khung_tra_loi)",
      dss.HoiLai("no_shift_running").text("vi") == ktl.cau("ds_no_shift_running", "vi"))

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
