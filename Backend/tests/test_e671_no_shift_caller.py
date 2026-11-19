# -*- coding: utf-8 -*-
"""E671 (GS E668 (2) + E673): the two current_shift callers must ask back when no
shift is running, instead of counting the K1 06:00 default.

Source: shift_frame reports 'khong_co_ca' when a calendar exists for the
asked day or the previous day but no shift is running now (the previous
day's night shift has ended and today has none). dem_serial_service
.current_shift_start still signals that internally as HoiLai('chua_vao_ca')
(the engine converts it to the time ask-back); the callers that render
through e.text() raise HoiLai('no_shift_running') instead, so the user
sees the ask-back question, not placeholders: production_intraday and
dem_serial_service.giai_khung.

Expectations are hand-written from the brief (de-bai.md) and the owner laws
(GS E668 (2) + 4.5 + H69 + E673), never copied from product code. The ask-back
sentence is pinned in vi/en/ko from khung_tra_loi 'hoi_ky_chua_vao_ca'
(the brief quotes the vi text; en/ko are the same entry), and sections (e)
and (f) pin the rendered chat_text itself in three languages on both paths
(dss through e.text, engine through doi_moc -> ontology -> khung_tra_loi),
with no unfilled '%(' placeholder. No LLM, no MES, no DB, no docker.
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
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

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
    check("b intraday ended night shift, asked %s: HoiLai no_shift_running, no scan" % _hhmm,
          _kind == "raise" and _why == "no_shift_running" and _mes.scan_params is None,
          (_kind, _res, _why, _mes.scan_params))

_mes = Mes(CAL_PREV_ONLY, SCANS)
_kind, _res, _why = asyncio.run(run_pi(_mes, {"start": "current_shift", "end": "het_ca",
                                              "day": DAY.isoformat()}, at(DAY, "09:00")))
check("b intraday ended night shift, het_ca end: HoiLai no_shift_running, no scan",
      _kind == "raise" and _why == "no_shift_running" and _mes.scan_params is None,
      (_kind, _res, _why, _mes.scan_params))

for _hhmm, _total in (("02:00", 5), ("04:59", 5)):
    _kind, _res, _why = asyncio.run(run_pi(Mes(CAL_PREV_ONLY, SCANS), WIN, at(DAY, _hhmm)))
    check("b intraday night shift running, asked %s: window from PREV 20:00, total %d" % (_hhmm, _total),
          _kind == "ok" and _res["rows"] and _res["rows"][0]["total"] == _total
          and _res["rows"][0]["start"] == "20:00" and _res["rows"][0]["day"] == PREV.isoformat(),
          (_kind, _why, str(_res)[:200]))

# --- (e) dss path: the raised exception renders as the ask-back question ---
# production_intraday raises HoiLai('no_shift_running'); app.py renders it
# with e.text(locale). The text must be exactly the hoi_ky_chua_vao_ca
# sentence in vi/en/ko, with no unfilled '%(' placeholder.
async def _run_pi_exc(mes, window, now):
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = mes.fetch
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                await pi.run({"filters": {"factoryCode": "TMS"},
                              "args": {"time_window": window},
                              "text": "x", "locale": "vi"})
            except Exception as e:  # noqa: BLE001
                return e
    finally:
        svc._fetch_all = saved
        gio_vn.bay_gio = REAL_BAY
    return None


_e = asyncio.run(_run_pi_exc(Mes(CAL_PREV_ONLY, SCANS), WIN, at(DAY, "09:00")))
check("e dss intraday 09:00: HoiLai no_shift_running, missing khung_gio",
      isinstance(_e, dss.HoiLai) and _e.ly_do == "no_shift_running" and _e.missing == "khung_gio",
      (getattr(_e, "ly_do", None), getattr(_e, "missing", None)))
if isinstance(_e, dss.HoiLai):
    for _lg, _want in _WANT.items():
        try:
            _txt = _e.text(_lg)
        except Exception as _exc:  # noqa: BLE001 - a missing ds_ template must fail the case, not crash the suite
            check("e dss chat_text in %s is the ask-back question" % _lg, False, repr(_exc))
            continue
        check("e dss chat_text in %s is the ask-back question" % _lg,
              _txt == _want and "%(" not in _txt, _txt)


# --- (f) engine path: doi_moc asks back with ly_do chua_vao_ca ---
# The ontology table thoi_gian_hoi_lai maps that reason to
# hoi_ky_chua_vao_ca (the same question app._hoi_ky renders), so the user
# sees the question, not a placeholder or khong_ro.
LICH_ENG = {PREV: lich_ca.doan_tu_api(night_segs(PREV), PREV)}


def _eng_frame():
    return {"kieu": "trong_ngay", "nguyen_van": "current shift",
            "ngay": {"vi_tri": "nay"}, "bat_dau": "current_shift", "ket_thuc": "bay_gio"}


for _hhmm in ("09:00", "15:00", "20:30", "05:01"):
    _r = KT.doi_moc(_eng_frame(), DAY, at(DAY, _hhmm), "san_xuat", lich=LICH_ENG)
    _ok = (isinstance(_r, KT.HoiLai) and _r.ly_do == "chua_vao_ca"
           and isinstance(_r.khung_sang, dict) and _r.khung_sang.get("chua_vao_ca") is True)
    check("f engine current_shift no calendar day, asked %s: ask chua_vao_ca" % _hhmm,
          _ok, repr(_r)[:200])

_ont_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app", "config", "ontology.yaml"))
with open(_ont_path, "r", encoding="utf-8") as _f_ont:
    _doc_ont = nap_chat(_f_ont)
_ma = ((_doc_ont.get("khung") or {}).get("thoi_gian_hoi_lai") or {}).get("chua_vao_ca")
check("f engine ontology maps chua_vao_ca to hoi_ky_chua_vao_ca", _ma == "hoi_ky_chua_vao_ca", _ma)
if _ma == "hoi_ky_chua_vao_ca":
    for _lg, _want in _WANT.items():
        _txt = ktl.cau(_ma, _lg)
        check("f engine chat_text in %s is the ask-back question" % _lg,
              _txt == _want and "%(" not in _txt, _txt)


# --- (g) dem_serial path: dss.giai_khung converts the same signal ---
class _SvcLich:
    def __init__(self, lich_by_day):
        self._lich = lich_by_day

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=False):
        return self._lich.get(ngay) or lich_ca.doan_tu_api([], ngay)

    async def factory_start_hour(self, routing, token=None):
        return "06:00"


async def _run_giai_khung(now):
    _svc = _SvcLich({PREV: lich_ca.doan_tu_api(night_segs(PREV), PREV),
                     DAY: lich_ca.doan_tu_api([], DAY)})
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        return await dss.giai_khung("current_shift", "bay_gio", _svc, "TMS", None)
    finally:
        gio_vn.bay_gio = REAL_BAY


try:
    _gk = asyncio.run(_run_giai_khung(at(DAY, "09:00")))
    check("g dss giai_khung 09:00: HoiLai no_shift_running", False, _gk)
except dss.HoiLai as _e2:
    check("g dss giai_khung 09:00: HoiLai no_shift_running, missing khung_gio",
          _e2.ly_do == "no_shift_running" and _e2.missing == "khung_gio",
          (_e2.ly_do, _e2.missing))
    try:
        _txt2 = _e2.text("vi")
    except Exception as _exc2:  # noqa: BLE001 - a missing ds_ template must fail the case, not crash the suite
        check("g dss giai_khung chat_text vi is the ask-back question", False, repr(_exc2))
    else:
        check("g dss giai_khung chat_text vi is the ask-back question",
              _txt2 == _WANT["vi"] and "%(" not in _txt2, _txt2)
except Exception as _e2:  # noqa: BLE001
    check("g dss giai_khung 09:00: HoiLai no_shift_running", False, repr(_e2))

print(("DAT" if not FAILS else "HONG") + " - %d loi / %d ca" % (len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)

