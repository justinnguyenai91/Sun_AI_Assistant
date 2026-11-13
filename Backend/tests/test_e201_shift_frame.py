# -*- coding: utf-8 -*-
"""E201 (GS E201 + E208): one shift-frame resolver for every path.

The production bug: in one TMS session 'sang gio san luong' said the frame
came from the MES shift calendar (SHIFT 1) while 'tu dau ca toi gio' said
there was no calendar and the day started from the factory configuration.
Root cause: production_intraday current_shift resolved per LINE only, so a
factory-level calendar (SHIFT 1, no per-line segment) fell through to K1,
while the dau_ca / dem_serial path saw the factory-level calendar.

Expectations are hand-written from the ticket (de-bai.md) and the owner laws
they cite, never copied from product code. Fake MES calendar + fake scan
rows, fixed clocks, no network, no DB.
Run from Backend: python3 tests/test_e201_shift_frame.py
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("HIEU_CAU_THOI_GIAN", "bat")

from app.ai import lich_ca  # noqa: E402
from app.adapters import auth_plan, oee_service  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import shift_frame  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
PREV = date(2026, 11, 1)
DAY = date(2026, 11, 2)
NEXT = date(2026, 11, 3)
FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


class Patch:
    def __init__(self, *items):
        self.items = items
        self.saved = []

    def __enter__(self):
        for obj, name, value in self.items:
            self.saved.append((obj, name, getattr(obj, name)))
            setattr(obj, name, value)

    def __exit__(self, *exc):
        for obj, name, value in reversed(self.saved):
            setattr(obj, name, value)


def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(UTC)


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def raw_seg(line, code, name, start, end, day):
    """One MES /work-calendar/search segment. line=None = factory-level
    segment: the process carries no line code at all."""
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    proc = {"code": "P-FAC", "finalYn": "Y"}
    if line is not None:
        proc["line"] = {"code": line}
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": proc,
            "shift": {"code": code, "name": name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def fac_segs(day):
    return [raw_seg(None, "D001001", "SHIFT 1", "06:00", "18:00", day)]


def fac_night_segs(day):
    return [raw_seg(None, "D001001", "SHIFT 1", "06:00", "18:00", day),
            raw_seg(None, "D001002", "SHIFT 2", "22:00", "06:00", day)]


def row(shift, start, end, line_id=None, day=DAY, factory_code="TMS"):
    return {"factory_code": factory_code, "line_id": line_id, "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}


def entries_fac(segs_fn, first=PREV, last=NEXT):
    out, d = {}, first
    while d <= last:
        out[d] = lich_ca.doan_tu_api(segs_fn(d), d)
        d += timedelta(days=1)
    return out


class _Missing(dict):
    """Sentinel when the resolver does not exist yet (base): every lookup
    yields another _Missing, every comparison is False, so each unit check
    reports SAI instead of crashing the file."""
    def __getitem__(self, k):
        return _Missing()

    def get(self, k, d=None):
        return _Missing()


def call_frame(*a, **k):
    try:
        return shift_frame.current_shift_frame(*a, **k)
    except AttributeError:
        return _Missing()


# ---------------------------------------------------------------- pure resolver
# Factory-level calendar only (SHIFT 1, no per-line segment): the running
# shift is the factory shift, not K1.
FAC_ROWS = [row("SHIFT 1", "2026-11-02 06:00", "2026-11-02 18:00", line_id=None),
            row("SHIFT 1", "2026-11-01 06:00", "2026-11-01 18:00", line_id=None, day=PREV)]
f = call_frame(FAC_ROWS, factory="TMS", day=DAY, now=at(DAY, "10:00"))
check("U1 factory-only calendar: start 06:00 SHIFT 1 source lich",
      f["start"] == datetime(2026, 11, 2, 6, 0) and f["end"] == datetime(2026, 11, 2, 18, 0)
      and f["name"] == "SHIFT 1" and f["source"] == "lich" and f["level"] == "factory", f)
check("U1 factory-only calendar: no per-line frame", f["per_line"] == {}, f)

# Per-line beats factory-level for the same line.
MIX_ROWS = [row("SHIFT 1", "2026-11-02 07:00", "2026-11-02 19:00", line_id="CA01"),
            row("SHIFT 1", "2026-11-02 06:00", "2026-11-02 18:00", line_id=None)]
f = call_frame(MIX_ROWS, factory="TMS", day=DAY, now=at(DAY, "10:00"))
check("U2 line beats factory: CA01 keeps its own 07:00 start",
      f["per_line"].get("CA01", {}).get("start") == datetime(2026, 11, 2, 7, 0)
      and f["per_line"]["CA01"]["level"] == "line" and f["start"] == datetime(2026, 11, 2, 7, 0), f)

# Two lines keep their own starts even with a factory frame present; the
# top frame is the earliest.
TWO_ROWS = [row("SHIFT 1", "2026-11-02 06:00", "2026-11-02 18:00", line_id="CA01"),
            row("SHIFT 1", "2026-11-02 07:00", "2026-11-02 19:00", line_id="LI02"),
            row("SHIFT 1", "2026-11-02 06:00", "2026-11-02 18:00", line_id=None)]
f = call_frame(TWO_ROWS, factory="TMS", day=DAY, now=at(DAY, "10:00"))
check("U3 two lines: per-line starts kept, top is earliest 06:00",
      f["per_line"].get("CA01", {}).get("start") == datetime(2026, 11, 2, 6, 0)
      and f["per_line"].get("LI02", {}).get("start") == datetime(2026, 11, 2, 7, 0)
      and f["start"] == datetime(2026, 11, 2, 6, 0) and f["source"] == "lich", f)

# Empty calendar -> K1 from the factory configuration, then the default.
f = call_frame([], factory="TMS", day=DAY, now=at(DAY, "10:00"),
                                    day_start=("07:00", "factory_config"))
check("U4 empty calendar: K1 07:00 SHIFT 1 source factory_config",
      f["start"] == datetime(2026, 11, 2, 7, 0) and f["name"] == "SHIFT 1"
      and f["source"] == "factory_config", f)
f = call_frame([], factory="TMS", day=DAY, now=at(DAY, "10:00"))
check("U5 empty calendar, no config: default 06:00 source mac_dinh",
      f["start"] == datetime(2026, 11, 2, 6, 0) and f["source"] == "mac_dinh", f)

# Calendar read failure (rows None) -> default hour, calendar-error source.
f = call_frame(None, factory="TMS", day=DAY, now=at(DAY, "10:00"),
                                    day_start=("07:00", "factory_config"))
check("U6 calendar error: 07:00 default hour, source loi_lich",
      f["start"] == datetime(2026, 11, 2, 7, 0) and f["source"] == "loi_lich", f)

# Overnight shift 22:00-06:00 at 02:00: started yesterday, ends 06:00 today.
NIGHT_ROWS = [row("SHIFT 1", "2026-11-02 06:00", "2026-11-02 18:00", line_id="CA01"),
              row("SHIFT 2", "2026-11-02 18:00", "2026-11-03 06:00", line_id="CA01"),
              row("SHIFT 1", "2026-11-03 06:00", "2026-11-03 18:00", line_id="CA01", day=NEXT)]
f = call_frame(NIGHT_ROWS, factory="TMS", day=NEXT, now=at(NEXT, "02:00"))
check("U7 overnight 02:00: running shift started yesterday 18:00 SHIFT 2",
      f["start"] == datetime(2026, 11, 2, 18, 0) and f["end"] == datetime(2026, 11, 3, 6, 0)
      and f["name"] == "SHIFT 2" and f["source"] == "lich", f)

# First shift of the day (dau_ca) vs running shift at 20:30.
f = call_frame(NIGHT_ROWS, factory="TMS", day=DAY, now=at(DAY, "20:30"), mode="first")
check("U8 first mode 20:30: dau_ca is still 06:00 SHIFT 1",
      f["start"] == datetime(2026, 11, 2, 6, 0) and f["name"] == "SHIFT 1", f)
f = call_frame(NIGHT_ROWS, factory="TMS", day=DAY, now=at(DAY, "20:30"))
check("U8 current mode 20:30: running shift is 18:00 SHIFT 2 (not 06:00)",
      f["start"] == datetime(2026, 11, 2, 18, 0) and f["name"] == "SHIFT 2", f)


# ---------------------------------------------------------------- het mode
# het_ca: the shift containing now wins; with none containing, the earliest
# shift of the day wins (its raw end, not the next shift's start).
HET_ROWS = [row("SHIFT 1", "2026-10-21 06:00", "2026-10-21 14:00", line_id="L1", day=date(2026, 10, 21)),
            row("SHIFT 2", "2026-10-21 15:00", "2026-10-21 22:00", line_id="L1", day=date(2026, 10, 21))]
f = call_frame(HET_ROWS, factory="TMS", day=date(2026, 10, 21),
                                    now=at(date(2026, 10, 21), "23:00"), mode="het")
check("U9 het 23:00: earliest shift wins, raw end 14:00",
      f is not None and f["start"] == datetime(2026, 10, 21, 6, 0)
      and f["segment_end"] == datetime(2026, 10, 21, 14, 0), f)
f = call_frame(HET_ROWS, factory="TMS", day=date(2026, 10, 21),
                                    now=at(date(2026, 10, 21), "16:00"), mode="het")
check("U9 het 16:00: containing shift 15:00 wins, raw end 22:00",
      f is not None and f["start"] == datetime(2026, 10, 21, 15, 0)
      and f["segment_end"] == datetime(2026, 10, 21, 22, 0), f)
PREV_NIGHT = [row("SHIFT 2", "2026-11-01 22:00", "2026-11-02 06:00", line_id="L1", day=PREV)]
f = call_frame(PREV_NIGHT, factory="TMS", day=DAY, now=at(DAY, "02:00"), mode="het")
check("U9 het empty day, prev night running: yesterday 22:00",
      f is not None and f["start"] == datetime(2026, 11, 1, 22, 0), f)
PREV_DONE = [row("SHIFT 1", "2026-11-01 06:00", "2026-11-01 14:00", line_id="L1", day=PREV)]
f = call_frame(PREV_DONE, factory="TMS", day=DAY, now=at(DAY, "10:00"), mode="het")
check("U9 het empty day, prev shift finished: no frame (ask-back, never K1)", f is None, f)

# ---------------------------------------------------------------- production_intraday
REAL_BAY = gio_vn.bay_gio


class Mes:
    def __init__(self, lich, rows, loi_lich=False):
        self.lich, self.rows, self.loi_lich = lich, rows, loi_lich

    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            if self.loi_lich:
                raise RuntimeError("fake calendar failure")
            return _Rows(self.lich)
        if path == SCAN_PATH:
            return _Rows(self.rows)
        return _Rows()


class MesCfg(Mes):
    def __init__(self, lich, rows, cfg=None):
        super().__init__(lich, rows)
        self.cfg = cfg or []

    async def fetch(self, factory, path, params, token=None):
        if path == "/factory-configuration/search":
            return _Rows(self.cfg)
        return await super().fetch(factory, path, params, token)


async def run_pi(mes, window, now):
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                return "ok", await pi.run({"filters": {"factoryCode": "TMS"},
                                            "args": {"time_window": window}, "text": "x", "locale": "vi"}), ""
            except Exception as e:
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


def pscan(day, hhmm, qty, line="CA01"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty,
            "finalYn": "Y", "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}


FAC_CAL = fac_segs(PREV) + fac_segs(DAY) + fac_segs(NEXT)
WIN_CS = {"start": "current_shift", "end": "bay_gio", "day": DAY.isoformat()}
WIN_DC = {"start": "dau_ca", "end": "bay_gio", "day": DAY.isoformat()}
WIN_HET = {"start": "dau_ca", "end": "het_ca", "day": DAY.isoformat()}
SCANS_10 = [pscan(DAY, "05:00", 9), pscan(DAY, "07:00", 2), pscan(DAY, "09:00", 1)]

kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, SCANS_10), WIN_CS, at(DAY, "10:00")))
check("P1 pi current_shift factory calendar: total counts from 06:00 only",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 3
      and res["rows"][0]["start"] == "06:00", (kind, why, str(res)[:200]))
check("P1 pi current_shift factory calendar: answer says calendar SHIFT 1",
      kind == "ok" and "theo lịch ca MES" in res["chat_text"] and "SHIFT 1" in res["chat_text"],
      str(res)[:300] if kind == "ok" else why)
kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, SCANS_10), WIN_DC, at(DAY, "10:00")))
check("P2 pi dau_ca factory calendar: same 06:00 start and calendar sentence",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 3
      and res["rows"][0]["start"] == "06:00" and "theo lịch ca MES" in res["chat_text"],
      (kind, why, str(res)[:300]))
# het_ca is asked after the shift ends: at 19:00 the [06:00, 18:00) shift
# is whole, so the 17:00 scan counts and the 19:00 scan stays out.
kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, [pscan(DAY, "07:00", 2), pscan(DAY, "17:00", 3),
                                                   pscan(DAY, "19:00", 50)]), WIN_HET, at(DAY, "19:00")))
check("P3 pi het_ca factory calendar: [06:00, 18:00), total 5, calendar sentence",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5
      and res["rows"][0]["start"] == "06:00" and res["rows"][0]["end"] == "18:00"
      and "theo lịch ca MES" in res["chat_text"], (kind, why, str(res)[:300]))
# A scan line with no calendar of its own falls back to the factory frame
# (06:00-18:00), not to the K1 whole-day window: the 19:00 scan stays out.
kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, [pscan(DAY, "05:00", 9, "NL01"), pscan(DAY, "07:00", 2, "NL01"),
                                                   pscan(DAY, "10:00", 7, "NL01"), pscan(DAY, "19:00", 3)]),
                               WIN_CS, at(DAY, "22:00")))
check("P4 pi unknown line + factory calendar: factory frame 06:00, total 9 (19:00 out)",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 9
      and res["rows"][0]["start"] == "06:00" and "theo lịch ca MES" in res["chat_text"],
      (kind, why, str(res)[:300]))
# Empty calendar: K1 from the factory configuration (07:00 here).
kind, res, why = asyncio.run(run_pi(MesCfg([], SCANS_10, cfg=[{"code": "ST00000001", "paramValue": "07:00:00"}]),
                               WIN_CS, at(DAY, "10:00")))
check("P5 pi empty calendar: K1 07:00 from factory config, total 3",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 3
      and res["rows"][0]["start"] == "07:00" and "cấu hình nhà máy" in res["chat_text"],
      (kind, why, str(res)[:300]))
kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, SCANS_10, loi_lich=True), WIN_CS, at(DAY, "10:00")))
check("P6 pi calendar error: 06:00 default, calendar-error sentence",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 3
      and res["rows"][0]["start"] == "06:00" and "không đọc được lịch ca" in res["chat_text"],
      (kind, why, str(res)[:300]))
# Factory night shift 22:00-06:00 at 02:00.
FAC_NIGHT = fac_night_segs(PREV) + fac_night_segs(DAY) + fac_night_segs(NEXT)
kind, res, why = asyncio.run(run_pi(Mes(FAC_NIGHT, [pscan(DAY, "23:00", 2), pscan(NEXT, "01:00", 3),
                                                     pscan(NEXT, "03:00", 50)]),
                               {"start": "current_shift", "end": "bay_gio", "day": NEXT.isoformat()},
                               at(NEXT, "02:00")))
check("P7 pi factory night 02:00: [22:00 yesterday, 02:00), total 5, SHIFT 2",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5
      and res["rows"][0]["start"] == "22:00" and res["rows"][0]["day"] == DAY.isoformat()
      and "SHIFT 2" in res["chat_text"], (kind, why, str(res)[:300]))


# ---------------------------------------------------------------- dem_serial
LICH_FAC = entries_fac(fac_segs)
LICH_FAC_NIGHT = entries_fac(fac_night_segs)
# A calendar read that ANSWERS but has no segment (empty calendar), as
# opposed to a failed read (None / {"_loi": ...}).
EMPTY_ENTRY = {"doan": [], "dau_ca_ngay_lich": [], "ghi_chu": ["không có bản ghi lịch ca"]}
EMPTY_LICH = {PREV: dict(EMPTY_ENTRY), DAY: dict(EMPTY_ENTRY), NEXT: dict(EMPTY_ENTRY)}


class CalSvc:
    def __init__(self, lich, loi=False):
        self._defaults = {"TMS": {"factoryPks": "TMS-6"}}
        self.lich = lich
        self.loi = loi

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        if self.loi:
            return {"_loi": "mes"}
        return self.lich.get(ngay)


class CalSvcCfg(CalSvc):
    def __init__(self, lich, hour=None, cfg_loi=False):
        super().__init__(lich)
        self.hour, self.cfg_loi, self.cfg_calls = hour, cfg_loi, 0

    async def factory_start_hour(self, routing, token=None):
        self.cfg_calls += 1
        if self.cfg_loi:
            raise RuntimeError("fake factory configuration failure")
        return self.hour


def giai(bd, kt_, svc, now):
    with Patch((gio_vn, "bay_gio", lambda *a, **k: now)):
        return asyncio.run(dss.giai_khung(bd, kt_, svc, "TMS", None))


try:
    ngay, gio_tu, gio_den, khung = giai("dau_ca", "bay_gio", CalSvc(LICH_FAC), at(DAY, "10:00"))
    check("D1 dss dau_ca factory calendar: 06:00 SHIFT 1 source lich",
          (ngay, gio_tu, gio_den) == (DAY, "06:00", "10:00") and khung.get("ten_ca") == "SHIFT 1"
          and khung.get("nguon") == "lich", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("D1 dss dau_ca factory calendar: 06:00 SHIFT 1 source lich", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvc(LICH_FAC), at(DAY, "10:00"))
    check("D2 dss current_shift factory calendar: 06:00 SHIFT 1 source lich",
          (ngay, gio_tu, gio_den) == (DAY, "06:00", "10:00") and khung.get("ten_ca") == "SHIFT 1"
          and khung.get("nguon") == "lich", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("D2 dss current_shift factory calendar: 06:00 SHIFT 1 source lich", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvc(LICH_FAC_NIGHT), at(NEXT, "02:00"))
    check("D3 dss current_shift factory night 02:00: yesterday 22:00 SHIFT 2",
          (ngay, gio_tu, gio_den) == (DAY, "22:00", "02:00") and khung.get("ten_ca") == "SHIFT 2"
          and khung.get("nguon") == "lich", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("D3 dss current_shift factory night 02:00: yesterday 22:00 SHIFT 2", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("dau_ca", "bay_gio", CalSvcCfg(EMPTY_LICH, hour="07:00"), at(DAY, "10:00"))
    check("D4 dss dau_ca empty calendar: K1 07:00 SHIFT 1 source factory_config",
          (ngay, gio_tu, gio_den) == (DAY, "07:00", "10:00") and khung.get("ten_ca") == "SHIFT 1"
          and khung.get("nguon") == "factory_config", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("D4 dss dau_ca empty calendar: K1 07:00 SHIFT 1 source factory_config", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("dau_ca", "bay_gio", CalSvc({}, loi=True), at(DAY, "10:00"))
    check("D5 dss dau_ca calendar error: 06:00 source loi_lich",
          (ngay, gio_tu) == (DAY, "06:00") and khung.get("nguon") == "loi_lich", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("D5 dss dau_ca calendar error: 06:00 source loi_lich", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvcCfg({}, hour="07:00"), at(DAY, "10:00"))
    check("D6 dss current_shift empty calendar: K1 07:00 source factory_config",
          (ngay, gio_tu) == (DAY, "07:00") and khung.get("nguon") == "factory_config", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("D6 dss current_shift empty calendar: K1 07:00 source factory_config", False, repr(e))


# ---------------------------------------------------------------- end to end
# Same session, same factory MES, same clock: L1 'sang gio san luong tms'
# (production_intraday, dau_ca) and L3 'tu dau ca toi gio' (dem_serial,
# current_shift) must name the same frame source and the same start.
async def _one_machine(*_a, **_k):
    return {"ma": "M1", "ten": "M1", "process_id": "P1", "so_may": 1}


def scan_row(day, hhmm, qty=1):
    t = _utc(day, hhmm)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": qty,
            "process": "P1", "lineCode": "CA01"}


class ScanSvc(CalSvc):
    def __init__(self, lich, rows):
        super().__init__(lich)
        self.rows = rows

    async def _fetch_all(self, routing, path, params, token=None):
        return [dict(r) for r in self.rows]


def chay_serial(svc, now, text):
    with Patch((oee_service, "get_oee_service", lambda: svc), (gio_vn, "bay_gio", lambda *a, **k: now),
               (dss, "kiem_ngay_args", lambda args: None), (dss, "giai_may", _one_machine),
               (auth_plan, "token_nguoi_hoi", lambda: None)):
        return asyncio.run(dss.chay({"filters": {"factoryCode": "TMS"},
                                     "args": {"bat_dau": "current_shift", "ket_thuc": "bay_gio"},
                                     "text": text, "locale": "vi"}))


try:
    kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, SCANS_10), WIN_DC, at(DAY, "10:00")))
    out = chay_serial(ScanSvc(LICH_FAC, [scan_row(DAY, "07:00"), scan_row(DAY, "09:00")]),
                      at(DAY, "10:00"), "may M1 tu dau ca den gio")
    rows = out.get("rows") or []
    check("E1 e2e factory calendar: L1 counts 3 from 06:00, L3 counts 2 scans from 06:00",
          kind == "ok" and res["rows"] and res["rows"][0]["total"] == 3
          and rows and rows[0].get("so_luot") == 2, (kind, why, str(res)[:200], out))
    # The two answers use their own sentence keys (pi: "theo lịch ca MES",
    # dem_serial: "theo lịch MES"), but both must name the calendar, 06:00
    # and SHIFT 1 — that agreement is the ticket's bug.
    check("E1 e2e factory calendar: both answers say calendar SHIFT 1 from 06:00",
          kind == "ok" and "theo lịch ca MES" in res["chat_text"] and "06:00" in res["chat_text"]
          and "SHIFT 1" in res["chat_text"] and "theo lịch MES" in out.get("chat_text", "")
          and "06:00" in out.get("chat_text", "") and "SHIFT 1" in out.get("chat_text", ""),
          (str(res)[:300], out.get("chat_text", "")[:300]))
except Exception as e:
    check("E1 e2e factory calendar: L1 counts 3 from 06:00, L3 counts 2 scans from 06:00", False, repr(e))
    check("E1 e2e factory calendar: both answers say calendar SHIFT 1 from 06:00", False, repr(e))
try:
    kind, res, why = asyncio.run(run_pi(MesCfg([], SCANS_10, cfg=[{"code": "ST00000001", "paramValue": "07:00:00"}]),
                                   WIN_CS, at(DAY, "10:00")))
    ngay, gio_tu, gio_den, khung = giai("dau_ca", "bay_gio", CalSvcCfg(EMPTY_LICH, hour="07:00"), at(DAY, "10:00"))
    mo_ta = dss.mo_ta_khung_sang(khung, "vi")
    check("E2 e2e empty calendar: both say factory config 07:00",
          kind == "ok" and res["rows"] and res["rows"][0]["start"] == "07:00"
          and "cấu hình nhà máy" in res["chat_text"] and gio_tu == "07:00"
          and khung.get("nguon") == "factory_config" and "cấu hình nhà máy" in mo_ta,
          (kind, why, str(res)[:200], gio_tu, khung, mo_ta))
except Exception as e:
    check("E2 e2e empty calendar: both say factory config 07:00", False, repr(e))
try:
    kind, res, why = asyncio.run(run_pi(Mes(FAC_CAL, SCANS_10, loi_lich=True), WIN_CS, at(DAY, "10:00")))
    ngay, gio_tu, gio_den, khung = giai("dau_ca", "bay_gio", CalSvc({}, loi=True), at(DAY, "10:00"))
    mo_ta = dss.mo_ta_khung_sang(khung, "vi")
    check("E3 e2e calendar error: both say the calendar could not be read, 06:00",
          kind == "ok" and res["rows"] and res["rows"][0]["start"] == "06:00"
          and "không đọc được lịch ca" in res["chat_text"] and gio_tu == "06:00"
          and khung.get("nguon") == "loi_lich" and "không lấy được lịch MES" in mo_ta,
          (kind, why, str(res)[:200], gio_tu, khung, mo_ta))
except Exception as e:
    check("E3 e2e calendar error: both say the calendar could not be read, 06:00", False, repr(e))

print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)

