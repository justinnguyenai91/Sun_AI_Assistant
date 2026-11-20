# -*- coding: utf-8 -*-
"""KHOAN-E828 (GS E825(3) + GS E826): the night shift on the REAL path.

Laws pinned here (hand-written expectations from the ticket, D = 2026-10-21):
  * working day 06:00 -> 06:00; at 02:00 the running night shift belongs to
    working day D; 'hom qua' = working day - 1.
  * the open-period cut limit for a shift is the shift's REAL calendar end
    (08:00 D+1 here), never the fixed 06:00; actuals are still cut at now.
  * a shift that has not started yet reports not-yet, with no numbers.
  * het_ca travels the shared frame path (khung_tu_args + dem_serial
    giai_khung) and ends at the running shift's segment end.
Fake calendar for line CA01: day shift 08:00-20:00, night shift
20:00 D -> 08:00 D+1 stored as TWO segments (split at 00:30). A second
calendar has the night shift 22:00 -> 07:00 (pins 'the real hour comes from
the calendar', not a fixed 08:00).
KHOAN-E836 (GS E825 q3): an un-numbered 'ca dem' frame now resolves
  against the calendar (one overnight chain -> its frame, more than one
  -> ask back, no calendar -> ca_chua_co_lich); see section E below.
  The current_shift -> het_ca composition inside kieu_thoi_gian (~:1814)
  is not edited (its 08:00 end is the real calendar chain end, GS E825
  q2); only its composed value on the standard calendar is pinned.
Run: cd Backend && python3 tests/test_e828_ca_dem_duong_that.py
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import shift_frame as SF  # noqa: E402
from app.planner import thoi_gian_ghep as TG  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402
from app.adapters import dem_serial_service as DSS  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.adapters import production_intraday as PI  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows  # noqa: E402
from app.adapters import auth_plan  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
D = date(2026, 10, 21)
D1 = D + timedelta(days=1)
DM = D - timedelta(days=1)
FAILS = []
TOTAL = [0]


def check(name, cond, extra=""):
    TOTAL[0] += 1
    if cond:
        print("  ok", name)
    else:
        FAILS.append(name)
        print("  SAI", name, "|", extra)


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


def seg(line, code, name, sd, sh, ed, eh, wd):
    a = datetime(sd.year, sd.month, sd.day, int(sh[:2]), int(sh[3:5]), tzinfo=VN)
    b = datetime(ed.year, ed.month, ed.day, int(eh[:2]), int(eh[3:5]), tzinfo=VN)
    return {"workDate": wd.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.astimezone(UTC).strftime("%H:%M:%S"),
            "endTime": b.astimezone(UTC).strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def items_std(d):
    d1 = d + timedelta(days=1)
    return [seg("CA01", "D001001", "SHIFT 1", d, "08:00", d, "20:00", d),
            seg("CA01", "D001002", "SHIFT 2", d, "20:00", d1, "00:30", d),
            seg("CA01", "D001002", "SHIFT 2", d1, "00:30", d1, "08:00", d)]


def items_7(d):
    d1 = d + timedelta(days=1)
    return [seg("CA01", "D001001", "SHIFT 1", d, "08:00", d, "22:00", d),
            seg("CA01", "D001002", "SHIFT 2", d, "22:00", d1, "07:00", d)]


CAL = {d: lich_ca.doan_tu_api(items_std(d), d) for d in (DM, D, D1, D1 + timedelta(days=1))}
CAL7 = {d: lich_ca.doan_tu_api(items_7(d), d) for d in (DM, D, D1)}
RAW = {d: items_std(d) for d in (DM, D, D1)}


def dw_rows(items_fn, days):
    rows = []
    for d in days:
        for it in items_fn(d):
            rows.append({"factory_code": "TMS", "line_id": "CA01", "process_id": "P-CA01",
                         "date": d.isoformat(), "shift": it["shift"]["name"],
                         "fixed_start_at": datetime.fromisoformat(it["startDateTime"].replace("Z", "+00:00")).replace(tzinfo=None) + timedelta(hours=7),
                         "fixed_end_at": datetime.fromisoformat(it["endDateTime"].replace("Z", "+00:00")).replace(tzinfo=None) + timedelta(hours=7),
                         "excluded": False})
    return rows


ROWS_DW = dw_rows(items_std, [DM - timedelta(days=1), DM, D, D1, D1 + timedelta(days=1)])
ROWS_DW7 = dw_rows(items_7, [DM, D, D1])


class Patch:
    def __init__(self, *pairs):
        self.pairs = pairs

    def __enter__(self):
        self.saved = [(o, n, getattr(o, n)) for o, n, _ in self.pairs]
        for o, n, v in self.pairs:
            setattr(o, n, v)

    def __exit__(self, *a):
        for o, n, old in self.saved:
            setattr(o, n, old)


# --------------------------------------------------------------- A: reconcile
print("== A: reconcile keeps a numbered shift frame (choice (ii)) ==")


def reconcile(tg, now):
    with Patch((gio_vn, "bay_gio", lambda *a, **k: now)):
        TS._khung_luot.set(None)
        TS._thoi_gian_luot.set(tg)
        plan = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {}}
        out = TS.reconcile_with_text(plan, "x", {})
        TS._thoi_gian_luot.set(None)
        return out.get("time_result") or {}, out.get("args") or {}


for label, tg in (
        ("vi ca 2 hom qua", {"kieu": "ca", "nguyen_van": "ca 2 hom qua", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "truoc"}}),
        ("en shift 2 yesterday", {"kieu": "ca", "nguyen_van": "shift 2 yesterday", "ca_nguyen_van": "shift 2", "ngay": {"vi_tri": "truoc"}}),
        ("ko shift 2 yesterday", {"kieu": "ca", "nguyen_van": "2\uC870 \uC5B4\uC81C", "ca_nguyen_van": "2\uC870", "ngay": {"vi_tri": "truoc"}})):
    tr, args = reconcile(tg, at(D, 22))
    check("A kept, no ask-back: " + label, "hoi_lai" not in tr and tr.get("nguon") == "ky_hieu", tr)
    check("A no D..D period written: " + label, "from" not in args and "to" not in args, args)
# GS E825 q3 / E836: an un-numbered night shift is kept like a numbered
# one (no ask-back, no D..D period): the MES-calendar owner resolves
# kind=night there. Tier 1 has no calendar, so nothing is resolved here.
for label, tg in (
        ("vi ca dem hom qua", {"kieu": "ca", "nguyen_van": "ca dem hom qua", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "truoc"}}),
        ("en night shift yesterday", {"kieu": "ca", "nguyen_van": "night shift yesterday", "ca_nguyen_van": "night shift", "ngay": {"vi_tri": "truoc"}}),
        ("ko night shift yesterday", {"kieu": "ca", "nguyen_van": "\uC57C\uAC04 \uC5B4\uC81C", "ca_nguyen_van": "\uC57C\uAC04", "ngay": {"vi_tri": "truoc"}})):
    tr, args = reconcile(tg, at(D, 22))
    check("A kept, no ask-back (q3): " + label,
          "hoi_lai" not in tr and tr.get("nguon") == "ky_hieu" and tr.get("do_chi_tiet") == "ca", tr)
    check("A no D..D period written (q3): " + label, "from" not in args and "to" not in args, args)
# Any other un-numbered name still asks back (known gap, GS E814).
tr, _a = reconcile({"kieu": "ca", "nguyen_van": "ca sang hom qua", "ca_nguyen_van": "ca sang", "ngay": {"vi_tri": "truoc"}}, at(D, 22))
check("A un-numbered day shift still asks ca_chua_co_lich",
      tr.get("hoi_lai") == "ca_chua_co_lich", tr)

# --------------------------------------------------------------- B: open cut
print("== B: _cut_open_period uses the calendar end, not fixed 06:00 ==")
REG = get_registry()
P_LICH = {"from": D.isoformat(), "to": D1.isoformat(), "gio_tu": "20:00", "gio_den": "08:00", "nguon": "lich"}
for label, now in (("23:00 D", at(D, 23)), ("02:00 D+1", at(D1, 2))):
    with Patch((gio_vn, "bay_gio", lambda *a, **k: now)):
        out = TS._cut_open_period(dict(P_LICH), {"entity": "production"}, None, REG)
    check("B calendar frame kept whole at " + label, out["to"] == D1.isoformat(), out)
P_LICH7 = {"from": D.isoformat(), "to": D1.isoformat(), "gio_tu": "22:00", "gio_den": "07:00", "nguon": "lich"}
with Patch((gio_vn, "bay_gio", lambda *a, **k: at(D1, 2))):
    out = TS._cut_open_period(dict(P_LICH7), {"entity": "production"}, None, REG)
check("B 07:00-line frame kept whole (real hour, not 08:00/06:00)", out["to"] == D1.isoformat(), out)
P_BARE = {"from": D.isoformat(), "to": D1.isoformat(), "gio_tu": "20:00", "gio_den": "08:00"}
with Patch((gio_vn, "bay_gio", lambda *a, **k: at(D, 23))):
    out = TS._cut_open_period(dict(P_BARE), {"entity": "production"}, None, REG)
check("B no-calendar period keeps the old E750 cut", out["to"] == D.isoformat(), out)

# ------------------------------------------------- gate frames (DW rows path)
print("== gate: night frame by working day (resolve_shift_frame) ==")


def night_frame(rows, work_day):
    return SF.resolve_shift_frame(rows, work_date=work_day.isoformat(),
                                  selector={"kind": "night"}, factory_code="TMS", line_id="CA01")


F = (datetime(2026, 10, 21, 20, 0), datetime(2026, 10, 22, 8, 0))
for label, wd in (("tonight at 22:00 D", D), ("tonight at 02:00 D+1", D), ("tonight at 14:00 D", D)):
    r = night_frame(ROWS_DW, wd)
    check("gate 'het ca dem nay' " + label, (r.get("start"), r.get("end")) == F, r)
check("gate tonight at 14:00 D: not started yet (start > now)",
      night_frame(ROWS_DW, D)["start"] > datetime(2026, 10, 21, 14, 0), night_frame(ROWS_DW, D))
FY = (datetime(2026, 10, 20, 20, 0), datetime(2026, 10, 21, 8, 0))
for label in ("at 22:00 D", "at 02:00 D+1", "at 14:00 D"):
    r = night_frame(ROWS_DW, DM)
    check("gate 'ca dem hom qua' " + label, (r.get("start"), r.get("end")) == FY, r)
for label, now, want_end in (("22:00 D", datetime(2026, 10, 21, 22, 0), datetime(2026, 10, 21, 22, 0)),
                             ("02:00 D+1", datetime(2026, 10, 22, 2, 0), datetime(2026, 10, 22, 2, 0))):
    r = night_frame(ROWS_DW, D)
    eff = min(r["end"], now)
    check("gate 'tu dau ca dem toi gio' " + label + ": actual end = now", (r["start"], eff) == (F[0], want_end), (r, eff))
r7 = night_frame(ROWS_DW7, D)
check("gate 22:00->07:00 line: night frame starts 22:00 D (counting end stays the next shift's start, reading law)",
      r7.get("start") == datetime(2026, 10, 21, 22, 0), r7)
het7 = SF.current_shift_frame(ROWS_DW7, factory="TMS", day=D, now=datetime(2026, 10, 22, 2, 0), mode="het")
check("gate 22:00->07:00 line: het_ca end is 07:00 D+1 from the calendar (not 08:00)",
      het7 is not None and het7["segment_end"] == datetime(2026, 10, 22, 7, 0), het7)

# ------------------------------------------------------- production_intraday
print("== production_intraday: dau_ca -> het_ca counts the running night shift ==")


class Mes:
    def __init__(self, lich, rows):
        self.lich, self.rows = lich, rows

    async def fetch(self, factory, path, params, token=None):
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            return _Rows(self.rows)
        return _Rows()


def prow(day, hhmm, qty=1):
    hh, mm = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN).astimezone(UTC)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": qty,
            "process": {"code": "P-CA01"}, "lineCode": "CA01"}


def run_pi(mes, now, window):
    svc = oee_service.get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    real_bay = gio_vn.bay_gio
    gio_vn.bay_gio = lambda x=None: now if x is None else real_bay(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            return asyncio.run(PI.run({"filters": {"factoryCode": "TMS"},
                                       "args": {"time_window": window}, "text": "x", "locale": "vi"}))
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = real_bay


WIN = {"start": "dau_ca", "end": "het_ca", "day": D.isoformat()}
try:
    out = run_pi(Mes(RAW[D], [prow(D, "19:00"), prow(D, "21:00"), prow(D, "23:30")]), at(D, 22), WIN)
    rows = out.get("rows") or []
    check("pi 22:00 D: frame 20:00-08:00, only the 21:00 scan counted (actuals cut at now)",
          bool(rows) and rows[0].get("total") == 1 and rows[0].get("start") == "20:00" and rows[0].get("end") == "08:00",
          (rows, out.get("chat_text")))
except Exception as e:
    check("pi 22:00 D: frame 20:00-08:00, only the 21:00 scan counted", False, repr(e))
try:
    out = run_pi(Mes(RAW[D], [prow(D, "19:00"), prow(D, "21:00"), prow(D1, "01:00")]), at(D1, 2), WIN)
    rows = out.get("rows") or []
    check("pi 02:00 D+1: frame 20:00 D-08:00 D+1, scans 21:00 + 01:00 counted",
          bool(rows) and rows[0].get("total") == 2 and rows[0].get("start") == "20:00" and rows[0].get("end") == "08:00",
          (rows, out.get("chat_text")))
except Exception as e:
    check("pi 02:00 D+1: frame 20:00 D-08:00 D+1, scans 21:00 + 01:00 counted", False, repr(e))

# ------------------------------------------------------------- dem_serial (C)
print("== C: het_ca on the dem_serial path ==")
check("C khung_tu_args passes het_ca through",
      TG.khung_tu_args({"time_window": {"start": "current_shift", "end": "het_ca", "day": D.isoformat()}})
      == {"bat_dau": "current_shift", "ket_thuc": "het_ca"},
      TG.khung_tu_args({"time_window": {"start": "current_shift", "end": "het_ca", "day": D.isoformat()}}))


class CalSvc:
    def __init__(self, lich):
        self._defaults = {"TMS": {"factoryPks": "TMS-6"}}
        self.lich = lich

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        return self.lich.get(ngay)

    async def factory_start_hour(self, routing, token=None):
        return None

    async def _fetch_all(self, routing, path, params, token=None):
        return []


def giai(bd, kt, svc, now):
    with Patch((gio_vn, "bay_gio", lambda *a, **k: now)):
        return asyncio.run(DSS.giai_khung(bd, kt, svc, "TMS", None))


for label, now in (("22:00 D", at(D, 22)), ("02:00 D+1", at(D1, 2))):
    try:
        out = giai("current_shift", "het_ca", CalSvc(CAL), now)
        check("C giai_khung current_shift->het_ca " + label + " = 20:00-08:00, no khung_hong",
              (out[0], out[1], out[2]) == (D, "20:00", "08:00"), out)
    except Exception as e:
        check("C giai_khung current_shift->het_ca " + label, False, repr(e))
try:
    out = giai("dau_ca", "het_ca", CalSvc(CAL), at(D, 22))
    check("C giai_khung dau_ca->het_ca = first shift 08:00-20:00", (out[0], out[1], out[2]) == (D, "08:00", "20:00"), out)
except Exception as e:
    check("C giai_khung dau_ca->het_ca = first shift 08:00-20:00", False, repr(e))
try:
    out = giai("current_shift", "het_ca", CalSvc(CAL7), at(D1, 2))
    check("C giai_khung 07:00-line at 02:00 = 22:00-07:00", (out[0], out[1], out[2]) == (D, "22:00", "07:00"), out)
except Exception as e:
    check("C giai_khung 07:00-line at 02:00 = 22:00-07:00", False, repr(e))
try:
    out = giai("2026-10-21T20:00:00+07:00", "het_ca", CalSvc(CAL), at(D, 22))
    check("C giai_khung ISO start -> het_ca = 20:00-08:00", (out[0], out[1], out[2]) == (D, "20:00", "08:00"), out)
except Exception as e:
    check("C giai_khung ISO start -> het_ca = 20:00-08:00", False, repr(e))
EMPTY = {d: lich_ca.doan_tu_api([], d) for d in (DM, D, D1)}
try:
    out = giai("current_shift", "het_ca", CalSvc(EMPTY), at(D, 22))
    check("C no calendar: old K1/default behaviour kept (06:00 frame, nguon mac_dinh)",
          (out[0], out[1], out[2]) == (D, "06:00", "06:00") and (out[3] or {}).get("nguon") == "mac_dinh", out)
except Exception as e:
    check("C no calendar: old K1/default behaviour kept (06:00 frame, nguon mac_dinh)", False, repr(e))


async def _one_machine(*_a, **_k):
    return {"ma": "M1", "ten": "M1", "process_id": "P1", "so_may": 1}


def scan_row(day, hhmm, qty=1):
    hh, mm = int(hhmm[:2]), int(hhmm[3:5])
    t = datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN).astimezone(UTC)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": qty,
            "process": "P1", "lineCode": "CA01"}


class ScanSvc(CalSvc):
    def __init__(self, lich, rows):
        super().__init__(lich)
        self.rows = rows

    async def _fetch_all(self, routing, path, params, token=None):
        return [dict(r) for r in self.rows]


try:
    svc = ScanSvc(CAL, [scan_row(D, "19:00"), scan_row(D, "21:00"), scan_row(D1, "01:00")])
    with Patch((oee_service, "get_oee_service", lambda: svc),
               (gio_vn, "bay_gio", lambda *a, **k: at(D1, 2)),
               (DSS, "kiem_ngay_args", lambda args: None), (DSS, "giai_may", _one_machine),
               (auth_plan, "token_nguoi_hoi", lambda: None)):
        out = asyncio.run(DSS.chay({"filters": {"factoryCode": "TMS"},
                                    "args": {"time_window": {"start": "current_shift", "end": "het_ca", "day": D.isoformat()}},
                                    "text": "x", "locale": "vi"}))
    rows = out.get("rows") or []
    check("C chay time_window het_ca at 02:00: 2 scans in 20:00 D-08:00 D+1, no thieu_khung",
          bool(rows) and rows[0].get("so_luot") == 2, (rows, out.get("chat_text")))
except Exception as e:
    check("C chay time_window het_ca at 02:00: 2 scans, no thieu_khung", False, repr(e))

# ------------------------------------------------------------------- D: ends
print("== D: het_ca end = segment end, not counting end ==")
fr = DSS.current_shift_start([CAL7[D], CAL7[D1]], D1, at(D1, 2))
check("D current_shift_start ket_thuc_dt = 07:00 (segment end), not 08:00 (next shift start)",
      fr is not None and fr.get("gio_tu") == "22:00" and fr.get("ket_thuc_dt") == at(D1, 7), fr and (fr.get("gio_tu"), fr.get("ket_thuc_dt")))
het = SF.current_shift_frame(
    [{"factory_code": "TMS", "line_id": "CA01", "process_id": "P", "date": "2026-10-21", "shift": "SHIFT 1",
      "fixed_start_at": datetime(2026, 10, 21, 8, 0), "fixed_end_at": datetime(2026, 10, 21, 20, 0), "excluded": False},
     {"factory_code": "TMS", "line_id": "CA01", "process_id": "P", "date": "2026-10-21", "shift": "SHIFT 2",
      "fixed_start_at": datetime(2026, 10, 21, 20, 0), "fixed_end_at": datetime(2026, 10, 22, 0, 30), "excluded": False},
     {"factory_code": "TMS", "line_id": "CA01", "process_id": "P", "date": "2026-10-21", "shift": "SHIFT 2",
      "fixed_start_at": datetime(2026, 10, 22, 0, 30), "fixed_end_at": datetime(2026, 10, 22, 8, 0), "excluded": False}],
    factory="TMS", day=D, now=datetime(2026, 10, 22, 2, 0), mode="het")
check("D mode het chains split segments both ways: 20:00 D - 08:00 D+1",
      het is not None and het["start"] == datetime(2026, 10, 21, 20, 0) and het["segment_end"] == datetime(2026, 10, 22, 8, 0), het)

# ------------------------------------------------- E: q3, calendar level
print("== E: un-numbered night shift resolves from the calendar (GS E825 q3 / E836) ==")


def items_2lines(d):
    d1 = d + timedelta(days=1)
    return items_std(d) + [seg("CA02", "D001002", "SHIFT 2", d, "20:00", d1, "00:30", d),
                           seg("CA02", "D001002", "SHIFT 2", d1, "00:30", d1, "08:00", d)]


CAL2 = {d: lich_ca.doan_tu_api(items_2lines(d), d) for d in (DM, D)}

# E1: today, still running -> frame cut at now (20:00-22:00, real hours).
try:
    m = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca dem", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "nay"}},
                   D, at(D, 22), "san_xuat", lich={D: CAL[D]})
    check("E q3 today 22:00: one night shift -> 20:00-22:00 (cut at now)",
          isinstance(m, dict) and (m.get("from"), m.get("to"), m.get("gio_tu"), m.get("gio_den"), m.get("nguon"), m.get("do_chi_tiet")) == (D.isoformat(), D.isoformat(), "20:00", "22:00", "lich", "ca"), m)
except Exception as e:
    check("E q3 today 22:00: one night shift -> 20:00-22:00 (cut at now)", False, repr(e))
# E2: yesterday, vi/en/ko, split calendar 20:00->08:00 -> full frame.
for label, tg in (
        ("vi ca dem hom qua", {"kieu": "ca", "nguyen_van": "ca dem hom qua", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "truoc"}}),
        ("en night shift yesterday", {"kieu": "ca", "nguyen_van": "night shift yesterday", "ca_nguyen_van": "night shift", "ngay": {"vi_tri": "truoc"}}),
        ("ko night shift yesterday", {"kieu": "ca", "nguyen_van": "\uC57C\uAC04 \uC5B4\uC81C", "ca_nguyen_van": "\uC57C\uAC04", "ngay": {"vi_tri": "truoc"}})):
    try:
        m = KT.doi_moc(tg, D, at(D, 22), "san_xuat", lich={DM: CAL[DM], D: CAL[D]})
        check("E q3 yesterday (split 20:00->08:00): " + label,
              isinstance(m, dict) and (m.get("from"), m.get("to"), m.get("gio_tu"), m.get("gio_den")) == (DM.isoformat(), D.isoformat(), "20:00", "08:00"), m)
    except Exception as e:
        check("E q3 yesterday (split 20:00->08:00): " + label, False, repr(e))
# E3: yesterday on the 22:00->07:00 calendar -> real hours, not 08:00.
try:
    m = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca dem hom qua", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "truoc"}},
                   D, at(D, 22), "san_xuat", lich={DM: CAL7[DM], D: CAL7[D]})
    check("E q3 yesterday (22:00->07:00): real hours 22:00-07:00",
          isinstance(m, dict) and (m.get("from"), m.get("to"), m.get("gio_tu"), m.get("gio_den")) == (DM.isoformat(), D.isoformat(), "22:00", "07:00"), m)
except Exception as e:
    check("E q3 yesterday (22:00->07:00): real hours 22:00-07:00", False, repr(e))
# E4: two lines each with a night shift -> ask back (never pick one).
try:
    m = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca dem hom qua", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "truoc"}},
                   D, at(D, 22), "san_xuat", lich={DM: CAL2[DM], D: CAL2[D]})
    check("E q3 two night shifts -> ask back ca_la",
          isinstance(m, KT.HoiLai) and m.ly_do == "ca_la", m)
except Exception as e:
    check("E q3 two night shifts -> ask back ca_la", False, repr(e))
# E5: yesterday has no calendar at all -> ca_chua_co_lich, never a day shift.
try:
    m = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca dem hom qua", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "truoc"}},
                   D, at(D, 22), "san_xuat", lich={D: CAL[D]})
    check("E q3 no calendar yesterday -> ca_chua_co_lich (no day numbers)",
          isinstance(m, KT.HoiLai) and m.ly_do == "ca_chua_co_lich", m)
except Exception as e:
    check("E q3 no calendar yesterday -> ca_chua_co_lich (no day numbers)", False, repr(e))
# E6: tonight's night shift has not started yet (14:00) -> ask back.
try:
    m = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca dem", "ca_nguyen_van": "ca dem", "ngay": {"vi_tri": "nay"}},
                   D, at(D, 14), "san_xuat", lich={D: CAL[D]})
    check("E q3 night shift not started yet -> chua_vao_ca",
          isinstance(m, KT.HoiLai) and m.ly_do == "chua_vao_ca", m)
except Exception as e:
    check("E q3 night shift not started yet -> chua_vao_ca", False, repr(e))
# E7: other un-numbered names keep the old ask-back.
for _nv in ("ca sang", "ca ngay"):
    try:
        m = KT.doi_moc({"kieu": "ca", "nguyen_van": _nv + " hom qua", "ca_nguyen_van": _nv, "ngay": {"vi_tri": "truoc"}},
                       D, at(D, 22), "san_xuat", lich={DM: CAL[DM], D: CAL[D]})
        check("E q3 other un-numbered name still asks ca_la: " + _nv,
              isinstance(m, KT.HoiLai) and m.ly_do == "ca_la", m)
    except Exception as e:
        check("E q3 other un-numbered name still asks ca_la: " + _nv, False, repr(e))

# ------------------------------------------------------------- :1814 pinned
print("== :1814 composition pinned (code unedited) ==")
try:
    m = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca", "ngay": {"vi_tri": "nay"},
                    "bat_dau": "current_shift", "ket_thuc": "het_ca"},
                   D1, at(D1, 2), "san_xuat", lich={D: CAL[D], D1: CAL[D1]})
    check("gap :1814 composition pinned (code unedited): current->het_ca = 20:00 D - 08:00 D+1",
          isinstance(m, dict) and (m.get("from"), m.get("to"), m.get("gio_tu"), m.get("gio_den")) == (D.isoformat(), D1.isoformat(), "20:00", "08:00"), m)
except Exception as e:
    check("gap :1814 composition pinned (code unedited)", False, repr(e))

print()
if FAILS:
    print("test_e828_ca_dem_duong_that HONG - %d loi / tong %d: %s" % (len(FAILS), TOTAL[0], FAILS))
    sys.exit(1)
print("test_e828_ca_dem_duong_that DAT - 0 loi / tong %d" % TOTAL[0])
