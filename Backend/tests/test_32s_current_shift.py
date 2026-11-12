# -*- coding: utf-8 -*-
"""MUSE-32S acceptance: "shift start" means the start of the CURRENTLY RUNNING shift.

Owner law (02/11): at 20:30 the running shift is shift 2 (18:00-06:00), so
"since the start of the shift" is [18:00, now), not [06:00, now). At 02:00 the
running shift started yesterday at 18:00. Sentences that name no shift
("since this morning") keep the first-shift-of-the-day reading, byte for byte.

Expectations are hand-written from the task brief and the real TMS/DJVN
calendar of 02/11 (shift 1 06:00-18:00, shift 2 18:00-06:00 next day), never
copied from product code. Fake calendar, fixed clocks, no network, no DB.
Run from Backend: .venv/bin/python tests/test_32s_current_shift.py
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
from app.planner import hieu_cau, kieu_thoi_gian as kt  # noqa: E402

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


def std_segs(day, line="CA01"):
    return [raw_seg(line, "D001001", "SHIFT 1", "06:00", "18:00", day),
            raw_seg(line, "D001002", "SHIFT 2", "18:00", "06:00", day)]


def two_line_segs(day):
    return std_segs(day, "CA01") + [raw_seg("LI02", "D001001", "SHIFT 1", "07:00", "19:00", day),
                                    raw_seg("LI02", "D001002", "SHIFT 2", "19:00", "07:00", day)]


def entries(segs_fn, first=PREV, last=date(2026, 11, 4)):
    out, d = {}, first
    while d <= last:
        out[d] = lich_ca.doan_tu_api(segs_fn(d), d)
        d += timedelta(days=1)
    return out


LICH = entries(std_segs)
LICH_2L = entries(two_line_segs)


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def frame(bat_dau, ket_thuc="bay_gio", nguyen_van=""):
    return {"kieu": "trong_ngay", "nguyen_van": nguyen_van,
            "ngay": {"vi_tri": "nay"}, "bat_dau": bat_dau, "ket_thuc": ket_thuc}


# ---------------------------------------------------------------- frame layer
fb = kt.deterministic_fallback_frame(["từ đầu ca đến giờ sản lượng", "tu dau ca den gio san luong"])
check("fallback: shift-start phrase emits current_shift", isinstance(fb, dict) and fb.get("bat_dau") == "current_shift", fb)
fb = kt.deterministic_fallback_frame(["từ sáng tới giờ sản lượng", "tu sang toi gio san luong"])
check("fallback: morning phrase still emits dau_ca", isinstance(fb, dict) and fb.get("bat_dau") == "dau_ca", fb)

RAW_VI = frame("current_shift", nguyen_van="từ đầu ca đến giờ")
out = hieu_cau.kiem_khung_thoi_gian(RAW_VI, "từ đầu ca đến giờ sản lượng")
check("ticket vi: current_shift frame + shift phrase stays current_shift", out.get("bat_dau") == "current_shift", out)
out = hieu_cau.kiem_khung_thoi_gian(frame("current_shift", nguyen_van="since the start of the shift"),
                                     "output since the start of the shift")
check("ticket en: 'since the start of the shift' stays current_shift", out.get("bat_dau") == "current_shift", out)
out = hieu_cau.kiem_khung_thoi_gian(frame("current_shift", nguyen_van="교대 시작부터 지금까지"),
                                     "교대 시작부터 지금까지 생산량")
check("ticket ko: shift-start phrase stays current_shift", out.get("bat_dau") == "current_shift", out)
out = hieu_cau.kiem_khung_thoi_gian(frame("dau_ca", nguyen_van="sáng giờ"), "sáng giờ sản lượng")
check("post-LLM guard: 'sang gio' frame stays dau_ca", out.get("bat_dau") == "dau_ca", out)
# ---------------------------------------------------------------- doi_moc layer
def doi(f, hom_nay, bay_gio, lich):
    return kt.doi_moc(f, hom_nay, bay_gio, "san_xuat", lich=lich)


r = doi(frame("current_shift", nguyen_van="từ đầu ca đến giờ"), DAY, at(DAY, "20:30"), LICH)
check("doi_moc 20:30: window starts 18:00 today", isinstance(r, dict) and r.get("from") == "2026-11-02" and r.get("to") == "2026-11-02" and r.get("gio_tu") == "18:00" and r.get("gio_den") == "20:30", r)
r = doi(frame("current_shift", nguyen_van="từ đầu ca đến giờ"), NEXT, at(NEXT, "02:00"), LICH)
check("doi_moc 02:00: starts yesterday 18:00, no multi-day ask-back", isinstance(r, dict) and r.get("from") == "2026-11-02" and r.get("to") == "2026-11-03" and r.get("gio_tu") == "18:00" and r.get("gio_den") == "02:00", getattr(r, "ly_do", r))
r = doi(frame("current_shift", nguyen_van="từ đầu ca đến giờ"), DAY, at(DAY, "10:00"), LICH)
check("doi_moc 10:00: running shift is shift 1, start 06:00", isinstance(r, dict) and r.get("gio_tu") == "06:00" and r.get("from") == "2026-11-02", r)
r = doi(frame("dau_ca", nguyen_van="sáng giờ"), DAY, at(DAY, "20:30"), LICH)
check("doi_moc guard: dau_ca at 20:30 still starts 06:00", isinstance(r, dict) and r.get("gio_tu") == "06:00" and r.get("gio_den") == "20:30", r)
r = doi(frame("current_shift", "het_ca", "từ đầu ca đến hết ca"), DAY, at(DAY, "20:30"), LICH)
check("doi_moc het_ca 20:30: [18:00 today, 06:00 tomorrow)", isinstance(r, dict) and r.get("from") == "2026-11-02" and r.get("to") == "2026-11-03" and r.get("gio_tu") == "18:00" and r.get("gio_den") == "06:00", getattr(r, "ly_do", r))
r = doi(frame("current_shift", nguyen_van="từ đầu ca đến giờ"), DAY, at(DAY, "18:30"), LICH_2L)
# MUSE-32S round 2 (owner 02/11): no shared earliest start — each line keeps its own running-shift frame.
_lf = {f.get("line"): f.get("gio_tu") for f in r.get("line_frames", [])} if isinstance(r, dict) else {}
check("doi_moc two lines 18:30: per-line frames CA01 18:00 / LI02 07:00", _lf == {"CA01": "18:00", "LI02": "07:00"}, r)
r = doi(frame("current_shift", nguyen_van="từ đầu ca đến giờ"), DAY, at(DAY, "20:30"), {DAY: {"_loi": "mes"}})
check("doi_moc calendar error: 06:00 default, calendar source kept", isinstance(r, dict) and r.get("gio_tu") == "06:00", getattr(r, "ly_do", r))


# ---------------------------------------------------------------- dem_serial layer
class CalSvc:
    def __init__(self, lich, loi=False):
        self._defaults = {"TMS": {"factoryPks": "TMS-6"}}
        self.lich = lich
        self.loi = loi
        self.calls = []

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        self.calls.append(ngay)
        if self.loi:
            return {"_loi": "mes"}
        return self.lich.get(ngay)


def giai(bd, kt_, svc, now):
    with Patch((gio_vn, "bay_gio", lambda *a, **k: now)):
        return asyncio.run(dss.giai_khung(bd, kt_, svc, "TMS", None))


try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvc(LICH), at(DAY, "20:30"))
    check("serial frame 20:30: 18:00 + SHIFT 2 from calendar", (ngay, gio_tu, gio_den) == (DAY, "18:00", "20:30") and khung.get("ten_ca") == "SHIFT 2" and khung.get("nguon") == "lich", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("serial frame 20:30: 18:00 + SHIFT 2 from calendar", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvc(LICH), at(NEXT, "02:00"))
    check("serial frame 02:00: yesterday 18:00, no not-in-shift ask-back", (ngay, gio_tu, gio_den) == (DAY, "18:00", "02:00") and khung.get("ten_ca") == "SHIFT 2", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("serial frame 02:00: yesterday 18:00, no not-in-shift ask-back", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("dau_ca", "bay_gio", CalSvc(LICH), at(DAY, "20:30"))
    check("serial guard: dau_ca at 20:30 unchanged (06:00, SHIFT 1)", (ngay, gio_tu, gio_den) == (DAY, "06:00", "20:30") and khung.get("ten_ca") == "SHIFT 1", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("serial guard: dau_ca at 20:30 unchanged (06:00, SHIFT 1)", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvc(LICH, loi=True), at(DAY, "20:30"))
    check("serial calendar error: 06:00 with calendar-error source", (ngay, gio_tu) == (DAY, "06:00") and khung.get("nguon") == "loi_lich", (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("serial calendar error: 06:00 with calendar-error source", False, repr(e))
# ---------------------------------------------------------------- dem_serial chay(): args path (flag-off B99 route)
async def _one_machine(*_a, **_k):
    return {"ma": "M1", "ten": "M1", "process_id": "P1", "so_may": 1}


def scan_row(day, hhmm, qty=1):
    t = _utc(day, hhmm)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": qty, "process": "P1", "lineCode": "CA01"}


class ScanSvc(CalSvc):
    def __init__(self, lich, rows):
        super().__init__(lich)
        self.rows = rows
        self.scan_params = None

    async def _fetch_all(self, routing, path, params, token=None):
        self.scan_params = dict(params)
        return [dict(r) for r in self.rows]


def chay_serial(svc, now, text):
    with Patch((oee_service, "get_oee_service", lambda: svc), (gio_vn, "bay_gio", lambda *a, **k: now),
               (dss, "kiem_ngay_args", lambda args: None), (dss, "giai_may", _one_machine),
               (auth_plan, "token_nguoi_hoi", lambda: None)):
        return asyncio.run(dss.chay({"filters": {"factoryCode": "TMS"},
                                     "args": {"bat_dau": "current_shift", "ket_thuc": "bay_gio"},
                                     "text": text, "locale": "vi"}))


ROWS_SER = [scan_row(DAY, "17:00"), scan_row(DAY, "19:00"), scan_row(DAY, "20:00")]
try:
    out = chay_serial(ScanSvc(LICH, ROWS_SER), at(DAY, "20:30"), "may M1 tu dau ca den gio")
    rows = out.get("rows") or []
    check("serial count 20:30: only scans after 18:00 counted", rows and rows[0].get("so_luot") == 2, (rows, out.get("chat_text")))
    check("serial answer 20:30 names 18:00 and SHIFT 2", "18:00" in out.get("chat_text", "") and "SHIFT 2" in out.get("chat_text", ""), out.get("chat_text"))
except Exception as e:
    check("serial count 20:30: only scans after 18:00 counted", False, repr(e))
    check("serial answer 20:30 names 18:00 and SHIFT 2", False, repr(e))
ROWS_SER2 = [scan_row(DAY, "17:00"), scan_row(DAY, "19:00"), scan_row(NEXT, "01:00")]
try:
    out = chay_serial(ScanSvc(LICH, ROWS_SER2), at(NEXT, "02:00"), "may M1 tu dau ca den gio")
    rows = out.get("rows") or []
    check("serial count 02:00: window starts yesterday 18:00", rows and rows[0].get("so_luot") == 2 and "18:00" in out.get("chat_text", ""), (rows, out.get("chat_text")))
except Exception as e:
    check("serial count 02:00: window starts yesterday 18:00", False, repr(e))
# ---------------------------------------------------------------- production_intraday layer
REAL_BAY = gio_vn.bay_gio


class Mes:
    def __init__(self, lich, rows, loi_lich=False):
        self.lich, self.rows, self.loi_lich = lich, rows, loi_lich
        self.scan_params = None

    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            if self.loi_lich:
                raise RuntimeError("fake calendar failure")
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
                return "ok", await pi.run({"filters": {"factoryCode": "TMS"}, "args": {"time_window": window}, "text": "x", "locale": "vi"}), ""
            except Exception as e:
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


def pscan(day, hhmm, qty, line="CA01"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty, "finalYn": "Y", "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}


CAL_ALL = std_segs(PREV) + std_segs(DAY) + std_segs(NEXT)
WIN = {"start": "current_shift", "end": "bay_gio", "day": DAY.isoformat()}
kind, res, why = asyncio.run(run_pi(Mes(CAL_ALL, [pscan(DAY, "17:00", 5), pscan(DAY, "18:30", 3), pscan(DAY, "20:00", 4), pscan(DAY, "20:30", 100)]), WIN, at(DAY, "20:30")))
check("output 20:30: total is scans in [18:00, 20:30) only", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 7, (kind, why, str(res)[:200]))
check("output 20:30: answer names 18:00 and SHIFT 2, row start 18:00", kind == "ok" and "18:00" in res["chat_text"] and "SHIFT 2" in res["chat_text"] and res["rows"][0]["start"] == "18:00", str(res)[:300])
kind, res, why = asyncio.run(run_pi(Mes(CAL_ALL, [pscan(DAY, "17:00", 5), pscan(DAY, "19:00", 2), pscan(NEXT, "01:00", 3), pscan(NEXT, "03:00", 50)]), {"start": "current_shift", "end": "bay_gio", "day": NEXT.isoformat()}, at(NEXT, "02:00")))
check("output 02:00: window [yesterday 18:00, 02:00), no ask-back", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5 and res["rows"][0]["day"] == DAY.isoformat() and res["rows"][0]["start"] == "18:00", (kind, why, str(res)[:200]))
kind, res, why = asyncio.run(run_pi(Mes(CAL_ALL, [pscan(DAY, "05:00", 9), pscan(DAY, "07:00", 2), pscan(DAY, "09:00", 1)]), WIN, at(DAY, "10:00")))
check("output 10:00: running shift 1, window from 06:00", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 3 and res["rows"][0]["start"] == "06:00", (kind, why, str(res)[:200]))
kind, res, why = asyncio.run(run_pi(Mes(CAL_ALL, [pscan(DAY, "19:00", 2), pscan(DAY, "21:00", 50), pscan(NEXT, "05:00", 60)]), {"start": "current_shift", "end": "het_ca", "day": DAY.isoformat()}, at(DAY, "20:30")))
check("output het_ca 20:30: [18:00, 06:00 next day) capped at now", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 2 and "18:00" in res["chat_text"] and "06:00" in res["chat_text"], (kind, why, str(res)[:200]))
CAL_2L = two_line_segs(PREV) + two_line_segs(DAY) + two_line_segs(NEXT)
kind, res, why = asyncio.run(run_pi(Mes(CAL_2L, [pscan(DAY, "06:30", 9), pscan(DAY, "07:30", 4), pscan(DAY, "08:00", 2, "LI02"), pscan(DAY, "18:15", 3)]), WIN, at(DAY, "18:30")))
# MUSE-32S round 2 (owner 02/11): per-line frames — the CA01 scan at 07:30 is before CA01's running
# shift (18:00) and must NOT count, while LI02's 08:00 scan counts from LI02's own 07:00 start.
check("output two lines 18:30: per-line frames, total = sum of lines", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5, (kind, why, str(res)[:200]))
check("output two lines 18:30: answer names both shift starts 18:00 and 07:00", kind == "ok" and "18:00" in res["chat_text"] and "07:00" in res["chat_text"], str(res)[:300])
mes = Mes(CAL_ALL, [pscan(DAY, "07:00", 2), pscan(DAY, "19:00", 3)], loi_lich=True)
kind, res, why = asyncio.run(run_pi(mes, WIN, at(DAY, "20:30")))
check("output calendar error: 06:00 default with calendar-error note", kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5 and res["rows"][0]["start"] == "06:00" and "không đọc được lịch ca" in res["chat_text"], (kind, why, str(res)[:300]))

# ================================================================ round 2 (owner law 02/11 21:0x)
# Per-line running shifts; no calendar -> K1 from Factory Configuration.


def split_line_segs(day):
    return [raw_seg("LA01", "D001001", "SHIFT 1", "05:00", "17:00", day),
            raw_seg("LA01", "D001002", "SHIFT 2", "17:00", "05:00", day),
            raw_seg("LB01", "D001001", "SHIFT 1", "06:00", "18:00", day),
            raw_seg("LB01", "D001002", "SHIFT 2", "18:00", "06:00", day)]


CAL_SPLIT = split_line_segs(PREV) + split_line_segs(DAY) + split_line_segs(NEXT)
kind, res, why = asyncio.run(run_pi(Mes(CAL_SPLIT, [pscan(DAY, "04:30", 10, "LA01"), pscan(DAY, "05:30", 2, "LA01"),
                                                    pscan(DAY, "05:30", 10, "LB01"), pscan(DAY, "06:30", 3, "LB01"),
                                                    pscan(DAY, "09:00", 1, "LA01")]), WIN, at(DAY, "10:00")))
check("r2 output split lines 10:00: each line from its own start (05:00 / 06:00), total 6",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 6, (kind, why, str(res)[:200]))
check("r2 output split lines 10:00: answer names both starts 05:00 and 06:00",
      kind == "ok" and "05:00" in res["chat_text"] and "06:00" in res["chat_text"], str(res)[:300])
try:
    _m = dss.current_shift_start(entries(split_line_segs), DAY, at(DAY, "10:00"))
    _pl = {f.get("line"): f.get("gio_tu") for f in _m.get("per_line", [])}
    check("r2 resolver per-line frames: LA01 05:00 / LB01 06:00", _pl == {"LA01": "05:00", "LB01": "06:00"}, _m)
except Exception as e:
    check("r2 resolver per-line frames: LA01 05:00 / LB01 06:00", False, repr(e))
# line with no calendar of its own -> K1 from the production-day start (06:00 here)
kind, res, why = asyncio.run(run_pi(Mes(CAL_ALL, [pscan(DAY, "05:00", 9, "NL01"), pscan(DAY, "07:00", 2, "NL01"),
                                                  pscan(DAY, "10:00", 7), pscan(DAY, "19:00", 3)]), WIN, at(DAY, "22:00")))
check("r2 output line without calendar 22:00: K1 06:00 for that line, total 5",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5, (kind, why, str(res)[:200]))
check("r2 output line without calendar 22:00: answer names the K1 start 06:00",
      kind == "ok" and "06:00" in res["chat_text"], str(res)[:300])
# whole factory without calendar at 18:30 -> K1 06:00, never clock-based shift 2
kind, res, why = asyncio.run(run_pi(Mes([], [pscan(DAY, "05:00", 9), pscan(DAY, "07:00", 2), pscan(DAY, "17:00", 3)]), WIN, at(DAY, "18:30")))
check("r2 output no calendar 18:30: K1 window [06:00, 18:30), total 5",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5 and res["rows"][0]["start"] == "06:00", (kind, why, str(res)[:200]))
check("r2 output no calendar 18:30: answer names SHIFT 1 (K1)", kind == "ok" and "SHIFT 1" in res["chat_text"], str(res)[:300])
try:
    r = doi(frame("current_shift", nguyen_van="từ đầu ca đến giờ"), NEXT, at(NEXT, "02:00"), {})
    check("r2 doi_moc no calendar 02:00: K1 starts yesterday 06:00",
          isinstance(r, dict) and r.get("from") == "2026-11-02" and r.get("gio_tu") == "06:00" and r.get("gio_den") == "02:00", r)
except Exception as e:
    check("r2 doi_moc no calendar 02:00: K1 starts yesterday 06:00", False, repr(e))

# segment with start == end is dropped; that line falls back to K1
def degenerate_seg(line, day, hhmm="06:00"):
    t = _utc(day, hhmm)
    s = t.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": "D001001", "name": "SHIFT 1 -"},
            "startDateTime": s, "endDateTime": s,
            "startTime": t.strftime("%H:%M:%S"), "endTime": t.strftime("%H:%M:%S"), "workTime": 0}


CAL_DEGEN = CAL_ALL + [degenerate_seg("DJ01", d) for d in (PREV, DAY, NEXT)]
kind, res, why = asyncio.run(run_pi(Mes(CAL_DEGEN, [pscan(DAY, "05:30", 9, "DJ01"), pscan(DAY, "07:00", 2, "DJ01"),
                                                    pscan(DAY, "10:00", 7), pscan(DAY, "19:00", 3)]), WIN, at(DAY, "22:00")))
check("r2 output start==end segment dropped: line falls to K1 06:00, total 5",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5, (kind, why, str(res)[:200]))
try:
    _m = dss.current_shift_start(entries(lambda d: [degenerate_seg("DJ01", d)]), DAY, at(DAY, "22:00"))
    check("r2 resolver start==end segment dropped: DJ01 K1 06:00 SHIFT 1",
          _m.get("gio_tu") == "06:00" and _m.get("ten_ca") == "SHIFT 1" and _m.get("k1") is True, _m)
except Exception as e:
    check("r2 resolver start==end segment dropped: DJ01 K1 06:00 SHIFT 1", False, repr(e))
# Factory Configuration through the fake MES
class MesCfg(Mes):
    def __init__(self, lich, rows, cfg=None, cfg_loi=False):
        super().__init__(lich, rows)
        self.cfg, self.cfg_loi, self.cfg_calls = cfg, cfg_loi, 0

    async def fetch(self, factory, path, params, token=None):
        if path == "/factory-configuration/search":
            self.cfg_calls += 1
            if self.cfg_loi:
                raise RuntimeError("fake factory configuration failure")
            return _Rows(self.cfg or [])
        return await super().fetch(factory, path, params, token)


async def run_pi_fac(mes, window, now, fac):
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                return "ok", await pi.run({"filters": {"factoryCode": fac}, "args": {"time_window": window}, "text": "x", "locale": "vi"}), ""
            except Exception as e:
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY


mes = MesCfg([], [pscan(DAY, "05:00", 9), pscan(DAY, "07:00", 2), pscan(DAY, "17:00", 3)], cfg_loi=True)
kind, res, why = asyncio.run(run_pi_fac(mes, WIN, at(DAY, "18:30"), "DJVN"))
check("r2 output factory config error: yaml default 06:00 K1, total 5, answer says default",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5 and res["rows"][0]["start"] == "06:00"
      and "SHIFT 1" in res["chat_text"] and "mặc định" in res["chat_text"], (kind, why, str(res)[:300]))
mes = MesCfg([], [pscan(DAY, "06:30", 9), pscan(DAY, "07:30", 2), pscan(DAY, "12:00", 3)],
             cfg=[{"code": "ST00000001", "paramValue": "07:00:00"}, {"code": "ST99999999", "paramValue": "03:00:00"}])
kind, res, why = asyncio.run(run_pi_fac(mes, WIN, at(DAY, "18:30"), "DJVN"))
check("r2 output factory config 07:00: K1 starts 07:00 (not hardcoded), total 5",
      kind == "ok" and res["rows"] and res["rows"][0]["total"] == 5 and res["rows"][0]["start"] == "07:00"
      and "SHIFT 1" in res["chat_text"], (kind, why, str(res)[:300]))
check("r2 factory configuration read once for the factory", mes.cfg_calls == 1, mes.cfg_calls)

# serial frame layer with a factory-configuration-aware fake service
class CalSvcCfg(CalSvc):
    def __init__(self, lich, hour=None, cfg_loi=False):
        super().__init__(lich)
        self.hour, self.cfg_loi, self.cfg_calls = hour, cfg_loi, 0

    async def factory_start_hour(self, routing, token=None):
        self.cfg_calls += 1
        if self.cfg_loi:
            raise RuntimeError("fake factory configuration failure")
        return self.hour


try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvcCfg({}, hour="07:00"), at(DAY, "18:30"))
    check("r2 serial frame factory config 07:00: K1 07:00 SHIFT 1, factory_config source",
          (ngay, gio_tu, gio_den) == (DAY, "07:00", "18:30") and khung.get("ten_ca") == "SHIFT 1" and khung.get("nguon") == "factory_config",
          (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("r2 serial frame factory config 07:00: K1 07:00 SHIFT 1, factory_config source", False, repr(e))
try:
    ngay, gio_tu, gio_den, khung = giai("current_shift", "bay_gio", CalSvcCfg({}, cfg_loi=True), at(DAY, "22:00"))
    check("r2 serial frame factory config error: yaml default 06:00 K1 SHIFT 1",
          (ngay, gio_tu) == (DAY, "06:00") and khung.get("ten_ca") == "SHIFT 1" and khung.get("nguon") == "mac_dinh",
          (ngay, gio_tu, gio_den, khung))
except Exception as e:
    check("r2 serial frame factory config error: yaml default 06:00 K1 SHIFT 1", False, repr(e))
_svc_cache = CalSvcCfg({}, hour="07:00")
try:
    giai("current_shift", "bay_gio", _svc_cache, at(DAY, "18:30"))
    giai("current_shift", "bay_gio", _svc_cache, at(DAY, "18:30"))
    check("r2 factory configuration cached per factory (read once)", _svc_cache.cfg_calls == 1, _svc_cache.cfg_calls)
except Exception as e:
    check("r2 factory configuration cached per factory (read once)", False, repr(e))
# serial counting is per line: CA01 counts from 18:00, LI02 from 07:00
ROWS_PL = [scan_row(DAY, "07:30"), scan_row(DAY, "18:15"),
           dict(scan_row(DAY, "08:00"), lineCode="LI02"), dict(scan_row(DAY, "06:30"), lineCode="LI02")]
try:
    out = chay_serial(ScanSvc(LICH_2L, ROWS_PL), at(DAY, "18:30"), "may M1 tu dau ca den gio")
    rows = out.get("rows") or []
    check("r2 serial count per line 18:30: CA01 from 18:00 + LI02 from 07:00 = 2 scans",
          rows and rows[0].get("so_luot") == 2, (rows, out.get("chat_text")))
except Exception as e:
    check("r2 serial count per line 18:30: CA01 from 18:00 + LI02 from 07:00 = 2 scans", False, repr(e))

print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)
