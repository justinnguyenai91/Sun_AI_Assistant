# -*- coding: utf-8 -*-
"""KHOAN-SHIFT-1NGUON-V1 acceptance: one shift frame, one source sentence.

Production session dbb3690b (E288, 16/11): in ONE session, the same factory,
the same 06:00 start and the same total were answered twice with two
different frame sources:
  turn 1 (window start 'dau_ca'):        "... (MES shift calendar - SHIFT 1) ..."
  turn 3 (window start 'current_shift'): "... (shift 1 - SHIFT 1, no shift
      calendar, day-start hour from the factory configuration) ..."
One of the two source sentences is false: the calendar either exists or it
does not. GS-QUYET E201 (2): ONE shift_frame function for every path.

Root cause pinned by this test (see docs/phien/DE-SHIFT-1NGUON.md): the two
turns read the SAME /work-calendar/search reply through two different
readers. The real MES reply wraps its segments in summary records
('workCalendarSummaryItem' lists - the shape app/adapters/oee_service.py
_load and app/ai/lich_ca.py _cac_doan_tho are written against). The 'dau_ca'
turn goes through OeeService.lich_hom_nay -> lich_ca.doan_tu_api, which
unwraps the summary records, so it sees the calendar. The 'current_shift'
turn in production_intraday reads the raw reply itself
(production_intraday._calendar_rows) and expects FLAT segment records:
every wrapped record fails its finalYn check, all rows are dropped,
current_shift_frame falls back to the K1 factory-configuration frame -
which here also starts at 06:00, so the start and the total agree and only
the source sentence betrays the divergence.

Expectations are hand-written from the brief: with a calendar present, both
turns must name the calendar as the source; with no calendar at all, both
must name the factory configuration. Fake MES, fixed clock, no network.
Run from Backend: python3 tests/test_shift_single_source.py
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("HIEU_CAU_THOI_GIAN", "bat")

from app.adapters import auth_plan  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
DAY = date(2026, 11, 2)
NOW = datetime(DAY.year, DAY.month, DAY.day, 19, 41, tzinfo=VN)
FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(UTC)


def seg(line, code, name, start, end, day):
    """One flat calendar segment, the shape inside a summary record."""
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


# Hand-written calendar: shift 1 06:00-18:00, shift 2 18:00-06:00, one line.
SEGS = [seg("CA01", "D001001", "SHIFT 1", "06:00", "18:00", DAY),
        seg("CA01", "D001002", "SHIFT 2", "18:00", "06:00", DAY)]
# The real /work-calendar/search reply shape: summary records wrapping the
# segments (the shape oee_service._load reads for the same endpoint).
WRAPPED = [{"workCalendarSummaryItem": SEGS}]
CFG = [{"code": "ST00000001", "paramValue": "06:00:00"}]


def pscan(day, hhmm, qty, line="CA01"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty,
            "finalYn": "Y", "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z")}


# 05:30 is before the day's first shift and must never be counted; the three
# later scans total 10 from 06:00 and 2 from 18:00.
SCANS = [pscan(DAY, "05:30", 50), pscan(DAY, "06:30", 5), pscan(DAY, "12:00", 3), pscan(DAY, "19:00", 2)]


class Mes:
    """Fake MES service: one calendar reply shape for every caller."""

    def __init__(self, cal_items, scans=None, fail_cal=False):
        self.cal_items = cal_items
        self.scans = SCANS if scans is None else scans
        self.fail_cal = fail_cal

    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            if self.fail_cal:
                raise RuntimeError("fake MES calendar failure")
            return _Rows(self.cal_items)
        if path == SCAN_PATH:
            return _Rows(self.scans)
        if path == "/factory-configuration/search":
            return _Rows(CFG)
        return _Rows()


REAL_BAY = gio_vn.bay_gio


async def run_turn(mes, start_symbol, now=NOW, day=DAY):
    """One production turn of the session: production_intraday with the
    tier-1 symbolic window the planner builds for that turn's phrasing."""
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            window = {"start": start_symbol, "end": "bay_gio", "day": day.isoformat()}
            return await pi.run({"filters": {"factoryCode": "TMS"},
                                 "args": {"time_window": window}, "text": "x", "locale": "vi"})
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


def source_of(chat_text):
    """The frame source an answer names, read off its own source sentence
    (the user-facing statement this package is about)."""
    t = chat_text or ""
    if "theo lịch ca MES" in t:
        return "lich"
    if "cấu hình nhà máy" in t:
        return "factory_config"
    if "không đọc được lịch ca" in t:
        return "loi_lich"
    if "mặc định" in t:
        return "mac_dinh"
    return "?"


def two_turns(cal_items):
    mes = Mes(cal_items)
    turn1 = asyncio.run(run_turn(mes, "dau_ca"))
    turn3 = asyncio.run(run_turn(mes, "current_shift"))
    return turn1, turn3


# ------------------------------------------------- diagnostic (not a check)
_diag = lich_ca.doan_tu_api(WRAPPED, DAY)
print("diagnostic: lich_ca.doan_tu_api(wrapped) dau_ca entries:", len(_diag.get("dau_ca_ngay_lich") or []),
      "| production_intraday._calendar_rows(wrapped):", len(pi._calendar_rows(WRAPPED, DAY, "TMS")))

# ------------------------------------------- A: calendar present, wrapped
# The production shape. Both turns must name the calendar; on the root the
# current_shift turn names the factory configuration instead (RED here).
t1, t3 = two_turns(WRAPPED)
check("A turn1 (dau_ca, wrapped calendar): source is the MES calendar",
      source_of(t1.get("chat_text")) == "lich", t1.get("chat_text"))
check("A turn3 (current_shift, wrapped calendar): source is the MES calendar",
      source_of(t3.get("chat_text")) == "lich", t3.get("chat_text"))
check("A both turns name the SAME source",
      source_of(t1.get("chat_text")) == source_of(t3.get("chat_text")),
      (source_of(t1.get("chat_text")), source_of(t3.get("chat_text"))))
# V2A correction (flagged in CAN-S2): the V1 wording of this check asserted
# that turn 3 also starts 06:00 with total 10. That was the root coincidence
# itself (the K1 fallback window covers the whole day and the config hour
# coincides with shift 1), not the semantics: at 19:41 the running shift is
# SHIFT 2 from 18:00, exactly as the flat control case C below asserts for
# the same calendar. With the wrapper read, A must equal C.
check("A turn1 starts 06:00 total 10; turn3 (running shift) starts 18:00 total 2, as in C",
      (t1.get("rows") or [{}])[0].get("start") == "06:00" and (t1.get("rows") or [{}])[0].get("total") == 10
      and (t3.get("rows") or [{}])[0].get("start") == "18:00" and (t3.get("rows") or [{}])[0].get("total") == 2,
      (t1.get("rows"), t3.get("rows")))

# ---------------------------------------------- B: no calendar at all
# Negative case: with truly no calendar, both turns must agree on the
# factory-configuration source (this already holds on the root).
t1, t3 = two_turns([])
check("B turn1 (dau_ca, no calendar): source is the factory configuration",
      source_of(t1.get("chat_text")) == "factory_config", t1.get("chat_text"))
check("B turn3 (current_shift, no calendar): source is the factory configuration",
      source_of(t3.get("chat_text")) == "factory_config", t3.get("chat_text"))
check("B both turns start 06:00 with the same total 10",
      (t1.get("rows") or [{}])[0].get("start") == "06:00" and (t3.get("rows") or [{}])[0].get("start") == "06:00"
      and (t1.get("rows") or [{}])[0].get("total") == 10 and (t3.get("rows") or [{}])[0].get("total") == 10,
      (t1.get("rows"), t3.get("rows")))

# ------------------------------------------- C: calendar present, flat
# Control: with the flat record shape the existing tests use, both turns
# already name the calendar - so the divergence in A is the record shape,
# not the window symbol. The windows differ by design (first shift of the
# day vs the running shift), only the source must agree.
t1, t3 = two_turns(SEGS)
check("C turn1 (dau_ca, flat calendar): source is the MES calendar, 06:00, total 10",
      source_of(t1.get("chat_text")) == "lich" and (t1.get("rows") or [{}])[0].get("start") == "06:00"
      and (t1.get("rows") or [{}])[0].get("total") == 10, (t1.get("chat_text"), t1.get("rows")))
check("C turn3 (current_shift, flat calendar): source is the MES calendar, 18:00, total 2",
      source_of(t3.get("chat_text")) == "lich" and (t3.get("rows") or [{}])[0].get("start") == "18:00"
      and (t3.get("rows") or [{}])[0].get("total") == 2, (t3.get("chat_text"), t3.get("rows")))

# ------------------------------------------- D: wrapped but EMPTY calendar
# A summary record whose segment list is empty is an empty calendar (K1
# semantics, DE-SHIFT-1NGUON section 3.4): both turns fall back to the
# factory configuration, exactly like the no-record case B. It must NOT be
# read as a calendar error.
t1, t3 = two_turns([{"workCalendarSummaryItem": []}])
check("D turn1 (dau_ca, wrapped-empty calendar): source is the factory configuration",
      source_of(t1.get("chat_text")) == "factory_config", t1.get("chat_text"))
check("D turn3 (current_shift, wrapped-empty calendar): source is the factory configuration, 06:00, total 10",
      source_of(t3.get("chat_text")) == "factory_config"
      and (t3.get("rows") or [{}])[0].get("start") == "06:00" and (t3.get("rows") or [{}])[0].get("total") == 10,
      (t3.get("chat_text"), t3.get("rows")))

# ------------------------------------------- E: calendar read ERROR
# A failed calendar read is 'loi_lich' on both turns; it must not be
# silently turned into an empty calendar (which would name the factory
# configuration or the default instead).
_mes_err = Mes(WRAPPED, fail_cal=True)
t1 = asyncio.run(run_turn(_mes_err, "dau_ca"))
t3 = asyncio.run(run_turn(_mes_err, "current_shift"))
check("E turn1 (dau_ca, calendar error): source is loi_lich",
      source_of(t1.get("chat_text")) == "loi_lich", t1.get("chat_text"))
check("E turn3 (current_shift, calendar error): source is loi_lich",
      source_of(t3.get("chat_text")) == "loi_lich", t3.get("chat_text"))

# ------------------------------------------- F: overnight shift at 02:00
# At 02:00 on the next calendar day the running shift is the previous
# day's SHIFT 2 (18:00-06:00) from the wrapped reply: the window starts
# 18:00 of the previous day, names the calendar, and counts the 19:00
# scan (2) plus the 01:00 scan (4); the day-time scans are outside it.
_next = DAY + timedelta(days=1)
_now2 = datetime(_next.year, _next.month, _next.day, 2, 0, tzinfo=VN)
_mes_f = Mes(WRAPPED, scans=SCANS + [pscan(_next, "01:00", 4)])
t3 = asyncio.run(run_turn(_mes_f, "current_shift", now=_now2, day=_next))
check("F current_shift at 02:00 (wrapped calendar): source is the MES calendar, start 18:00, total 6",
      source_of(t3.get("chat_text")) == "lich"
      and (t3.get("rows") or [{}])[0].get("start") == "18:00" and (t3.get("rows") or [{}])[0].get("total") == 6,
      (t3.get("chat_text"), t3.get("rows")))

# ------------------------------------------- G: line without its own calendar
# The wrapped reply carries CA01's own shifts plus a factory-level SHIFT 2
# (no line code). CA02 has no calendar of its own, so it runs on the
# factory frame (E201): its 19:00 scan (3) counts from 18:00, its 12:00
# scan (100) does not. On the K1 fallback (06:00) the total would be 105.
_fac_seg = seg("", "D001002", "SHIFT 2", "18:00", "06:00", DAY)
_mes_g = Mes([{"workCalendarSummaryItem": SEGS + [_fac_seg]}],
             scans=[pscan(DAY, "19:00", 2), pscan(DAY, "19:00", 3, line="CA02"),
                    pscan(DAY, "12:00", 100, line="CA02")])
t3 = asyncio.run(run_turn(_mes_g, "current_shift"))
check("G current_shift (wrapped, CA02 has no calendar): factory frame 18:00, source is the MES calendar, total 5",
      source_of(t3.get("chat_text")) == "lich"
      and (t3.get("rows") or [{}])[0].get("start") == "18:00" and (t3.get("rows") or [{}])[0].get("total") == 5,
      (t3.get("chat_text"), t3.get("rows")))

print("%s - %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)
