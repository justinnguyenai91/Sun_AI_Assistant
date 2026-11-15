# -*- coding: utf-8 -*-
"""KHOAN-Q13-NGAY-NGHI-V1: a single day the factory work calendar marks as a
non-working day answers as a non-working day, not as "no data".
Law (de-bai, S2 15/11): day status comes from /work-calendar/search
segments of that factory only, never from the weekday. Holiday only when
(a) the week fetch succeeds, (b) the asked day has 0 segments and (c) at
least one OTHER day in the same Mon-Sun week has segments. A whole empty
week, a MES error or a permission error never claims a holiday. A holiday
with production rows still answers with the figures. Multi-day periods
never ask the calendar. Expectations are hand-written from the brief and
the S2 survey (FAC01 holidays 31/08-02/09; DJVN Sundays usually still
work, e.g. 12 segments), never copied from product code. Fake calendar,
fixed clocks, no network, no DB. Run from Backend: python tests/test_q13_ngay_nghi.py
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import auth_plan, oee_service  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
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


def raw_seg(day, line="CA01", code="D001001", name="SHIFT 1", start="06:00", end="18:00", final="Y", state="RUNNING"):
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": state,
            "process": {"code": "P-" + line, "finalYn": final, "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def week_segs(days):
    out = []
    for d, n in sorted(days.items()):
        for i in range(n):
            out.append(raw_seg(d, code="D001%03d" % (i + 1), name="SHIFT %d" % (i + 1), start="%02d:00" % (6 + i), end="%02d:00" % (7 + i)))
    return out


MON = date(2026, 8, 31)
TUE = date(2026, 9, 1)
WED = date(2026, 9, 2)
SUN = date(2026, 9, 6)
PREV_SUN = date(2026, 8, 30)

# ---------------------------------------------------------------- pure day_status
check("pure: holiday Mon 31/08 (0 segs, Tue-Fri have segs)", lich_ca.day_status(week_segs({TUE: 2, WED: 2, date(2026, 9, 3): 2, date(2026, 9, 4): 2}), MON) == "holiday")
check("pure: working day with segments", lich_ca.day_status(week_segs({MON: 2, TUE: 2}), MON) == "working")
check("pure: DJVN Sunday with 12 segments is working, not a holiday", lich_ca.day_status(week_segs({SUN: 12, TUE: 2}), SUN) == "working")
check("pure: whole week empty is unknown, not a holiday", lich_ca.day_status([], WED) == "unknown")
# raw_seg treats equal clock times as an overnight shift (+1 day), so a truly
# degenerate segment (endDateTime == startDateTime, the DJVN 'SHIFT 1 -' case)
# is built by hand.
_degen = raw_seg(MON)
_degen["endDateTime"] = _degen["startDateTime"]
_degen["endTime"] = _degen["startTime"]
_degen["workTime"] = 0
check("pure: only junk segments on the asked day still a holiday", lich_ca.day_status([raw_seg(MON, final="N"), raw_seg(MON, state="DELETED"), _degen] + week_segs({TUE: 2}), MON) == "holiday")
check("pure: segments only on the previous Sunday are outside this week", lich_ca.day_status(week_segs({PREV_SUN: 2}), MON) == "unknown")
check("pure: Sunday asked, previous Sunday segments do not count", lich_ca.day_status(week_segs({PREV_SUN: 2}), SUN) == "unknown")
check("pure: None segments is unknown", lich_ca.day_status(None, MON) == "unknown")
check("pure: unreadable day is unknown", lich_ca.day_status(week_segs({TUE: 2}), "not-a-day") == "unknown")

# ---------------------------------------------------------------- oee day_status


class WeekFetch:
    """Fake _fetch_all: answers /work-calendar/search from the stored week
    segments filtered by the requested from/to, and counts every call."""

    def __init__(self, segs, error=None):
        self.segs = segs
        self.error = error
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((path, dict(params or {})))
        if self.error is not None:
            raise self.error
        if path == "/work-calendar/search":
            frm, to = str(params.get("from") or "")[:10], str(params.get("to") or "")[:10]
            # Same day rule as the product code: workDate, else start date.
            return _Rows([s for s in self.segs if frm <= str(lich_ca._segment_day(s) or "")[:10] <= to])
        return _Rows()


def run_day_status(fake, day, factory="TMS"):
    svc = get_oee_service()
    saved = svc._fetch_all
    svc._fetch_all = fake.fetch
    try:
        # V2 R5: the week fetch reads the asker's token from the
        # declaration, so the fake run declares one like a real question.
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            return asyncio.run(oee_service.OeeService.day_status(svc, factory, day))
    finally:
        svc._fetch_all = saved


fake = WeekFetch(week_segs({TUE: 2, WED: 2}))
check("oee: holiday in one week fetch (Mon-Sun)", run_day_status(fake, MON) == "holiday" and len(fake.calls) == 1 and fake.calls[0][1].get("from") == "2026-08-31" and fake.calls[0][1].get("to") == "2026-09-06", fake.calls)
fake = WeekFetch(week_segs({SUN: 12, TUE: 2}))
check("oee: DJVN Sunday with 12 segments is working", run_day_status(fake, SUN) == "working", fake.calls)
fake = WeekFetch([])
check("oee: whole week empty is unknown", run_day_status(fake, WED) == "unknown")
fake = WeekFetch(week_segs({TUE: 2}), error=MesAuthError("/work-calendar/search", "forbidden", status=403))
check("oee: MesAuthError is unknown, not a holiday", run_day_status(fake, MON) == "unknown")
fake = WeekFetch(week_segs({TUE: 2}), error=RuntimeError("fake MES 500"))
check("oee: MES error is unknown, not a holiday", run_day_status(fake, MON) == "unknown")
try:
    fake = WeekFetch(week_segs({TUE: 2}), error=auth_plan.ChuaKhaiNguoiHoi())
    run_day_status(fake, MON)
    check("oee: declaration error propagates (never becomes a holiday)", False, "no raise")
except auth_plan.LOI_KHAI_BAO:
    check("oee: declaration error propagates (never becomes a holiday)", True)


def _seg_no_workdate(day):
    seg = raw_seg(day)
    seg.pop("workDate", None)
    return seg


_svc_cache = get_oee_service()
_svc_cache._cache.clear()
fake = WeekFetch([_seg_no_workdate(TUE), _seg_no_workdate(WED)])
check("oee: segments without workDate still prove the week via start date (L3)", run_day_status(fake, MON) == "holiday")


def _warmed_rows(day_txt):
    for _k, _v in list(_svc_cache._cache.items()):
        if '"from": "%s"' % day_txt in _k[2] and '"to": "%s"' % day_txt in _k[2]:
            return list(_v[1])
    return None


_rows_tue = _warmed_rows("2026-09-01")
check("oee: segment without workDate is warmed into the single-day cache (L3)",
      _rows_tue is not None and len(_rows_tue) == 1 and _rows_tue[0].get("workDate") is None, _rows_tue)

# ---------------------------------------------------------------- production_intraday
import json  # noqa: E402

from app.adapters import mes_gateway  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402

THU = date(2026, 9, 3)
FRI = date(2026, 9, 4)
REAL_BAY = gio_vn.bay_gio


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def pscan(day, hhmm, qty, line="CA01"):
    t = _utc(day, hhmm)
    return {"factoryCode": "TMS", "lineCode": line, "modelCode": "M9", "serialQty": qty,
            "finalYn": "Y", "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": day.isoformat()}


class Gateway:
    """Fake mes_gateway.request: answers calendar/scan from stored rows and
    counts every real gateway call, so the _fetch_all cache is exercised."""

    def __init__(self, segs, rows, error=None, status=None):
        self.segs, self.rows, self.error, self.status = segs, rows, error, status
        self.calls = []

    async def request(self, method, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if self.error is not None and url.endswith("/work-calendar/search"):
            raise self.error
        if self.status is not None and url.endswith("/work-calendar/search"):
            return mes_gateway.CachedResponse(self.status, "{}")
        if url.endswith("/work-calendar/search"):
            frm, to = str(params.get("from") or "")[:10], str(params.get("to") or "")[:10]
            out = [s for s in self.segs if frm <= str(s.get("workDate") or "")[:10] <= to]
        elif url.endswith(SCAN_PATH):
            out = list(self.rows)
        else:
            out = []
        return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": out, "totalPages": 1, "totalElements": len(out)}}))


def run_pi_case(gw, day, now):
    svc = get_oee_service()
    svc._cache.clear()
    saved_req = mes_gateway.request
    mes_gateway.request = gw.request
    gio_vn.bay_gio = lambda x=None: now if x is None else REAL_BAY(x)
    try:
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                out = asyncio.run(pi.run({"filters": {"factoryCode": "TMS"}, "args": {"time_window": {"start": "current_shift", "end": "bay_gio", "day": day.isoformat()}}, "text": "san luong hom nay", "locale": "vi"}))
                return "ok", out, ""
            except Exception as e:
                return "raise", type(e).__name__, getattr(e, "ly_do", "")
    finally:
        mes_gateway.request = saved_req
        gio_vn.bay_gio = REAL_BAY


def mes_calls(gw):
    return [c for c in gw.calls if c[0].endswith("/work-calendar/search") or c[0].endswith(SCAN_PATH)]


HOL_SEGS = week_segs({TUE: 2, WED: 2, THU: 2, FRI: 2})
gw = Gateway(HOL_SEGS, [])
kind, res, why = run_pi_case(gw, MON, at(MON, "10:00"))
txt = res.get("chat_text", "") if kind == "ok" else why
check("pi: holiday Monday answers as a non-working day", kind == "ok" and "ngày nghỉ" in txt and "không có sản xuất" in txt and "2026-08-31" in txt and "TMS" in txt, (kind, txt))
check("pi: holiday Monday uses at most 3 calendar+scan MES calls", len(mes_calls(gw)) <= 3, mes_calls(gw))
gw = Gateway(week_segs({SUN: 12, TUE: 2}), [])
kind, res, why = run_pi_case(gw, SUN, at(SUN, "10:00"))
txt = res.get("chat_text", "") if kind == "ok" else why
check("pi: DJVN Sunday with 12 segments keeps the old answer", kind == "ok" and "ngày nghỉ" not in txt and "0" in txt, (kind, txt))
check("pi: DJVN Sunday uses at most 3 calendar+scan MES calls", len(mes_calls(gw)) <= 3, mes_calls(gw))
gw = Gateway([], [])
kind, res, why = run_pi_case(gw, WED, at(WED, "10:00"))
txt = res.get("chat_text", "") if kind == "ok" else why
check("pi: whole empty week keeps the old answer", kind == "ok" and "ngày nghỉ" not in txt, (kind, txt))
gw = Gateway(HOL_SEGS, [pscan(MON, "08:00", 5)])
kind, res, why = run_pi_case(gw, MON, at(MON, "10:00"))
txt = res.get("chat_text", "") if kind == "ok" else why
check("pi: holiday with production rows still answers the figures", kind == "ok" and "ngày nghỉ" not in txt and (res.get("rows") or [{}])[0].get("total") == 5, (kind, txt, res.get("rows")))
gw = Gateway(HOL_SEGS, [], error=RuntimeError("fake MES 500"))
kind, res, why = run_pi_case(gw, MON, at(MON, "10:00"))
txt = res.get("chat_text", "") if kind == "ok" else why
check("pi: calendar MES error never claims a holiday", kind == "ok" and "ngày nghỉ" not in txt and txt != "", (kind, txt))
gw = Gateway(HOL_SEGS, [], status=403)
kind, res, why = run_pi_case(gw, MON, at(MON, "10:00"))
check("pi: calendar permission error propagates as MesAuthError", kind == "raise" and res == "MesAuthError", (kind, res, why))

# ---------------------------------------------------------------- app empty answer
# app.settings requires these at import time (same dummy values as the _b93* tests).
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-api-sun-q13", "RATE_LIMIT": "100000",
               "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "DW_READ_ENABLED": "0",
               "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"}.items():
    os.environ.setdefault(_k, _v)

# groq_keys.py is a local keys file, absent from this snapshot: stub it so
# `from app.ai import groq_keys` (via call_llm_online) can import. No LLM
# call is made by the checks below.
import types as _types  # noqa: E402

_stub_groq = _types.ModuleType("app.ai.groq_keys")
_stub_groq.has_keys = lambda: False


async def _stub_chat_async(*a, **k):
    raise RuntimeError("no LLM in test")


_stub_groq.chat_async = _stub_chat_async
sys.modules.setdefault("app.ai.groq_keys", _stub_groq)

from app import app as app_mod  # noqa: E402


class FakeDayStatus:
    def __init__(self, status, error=None):
        self.status, self.error, self.calls = status, error, []

    async def day_status(self, factory, day, token=None):
        self.calls.append((factory, day))
        if self.error is not None:
            raise self.error
        return self.status


def run_holiday_check(fake, plan):
    saved = oee_service.get_oee_service
    oee_service.get_oee_service = lambda: fake
    try:
        return asyncio.run(app_mod._holiday_check_for_empty(plan))
    finally:
        oee_service.get_oee_service = saved


def empty_plan(frm, to, factory="FAC01"):
    return {"entity": "production", "filters": {"factoryCode": factory, "from": frm, "to": to}}


fake = FakeDayStatus("holiday")
check("app: single-day holiday is found", run_holiday_check(fake, empty_plan("2026-08-31", "2026-08-31")) == "holiday" and fake.calls == [("FAC01", date(2026, 8, 31))], fake.calls)
fake = FakeDayStatus("working")
check("app: working day is not a holiday", run_holiday_check(fake, empty_plan("2026-08-31", "2026-08-31")) is None)
fake = FakeDayStatus("holiday")
check("app: multi-day period never asks the calendar", run_holiday_check(fake, empty_plan("2026-08-31", "2026-09-02")) is None and fake.calls == [], fake.calls)
fake = FakeDayStatus("holiday")
check("app: no factory never asks the calendar", run_holiday_check(fake, empty_plan("2026-08-31", "2026-08-31", factory="")) is None and fake.calls == [], fake.calls)
fake = FakeDayStatus("holiday")
check("app: future day keeps the old answer (no calendar ask)", run_holiday_check(fake, empty_plan("2027-01-05", "2027-01-05")) is None and fake.calls == [], fake.calls)
fake = FakeDayStatus("holiday", error=auth_plan.ChuaKhaiNguoiHoi())
try:
    run_holiday_check(fake, empty_plan("2026-08-31", "2026-08-31"))
    check("app: declaration error propagates, never claims a holiday (V2 R4)", False, "no raise")
except auth_plan.LOI_KHAI_BAO:
    check("app: declaration error propagates, never claims a holiday (V2 R4)", True)
note_plan = empty_plan("2026-08-31", "2026-08-31")
note_plan["_empty_note"] = {"ma": "x"}
fake = FakeDayStatus("holiday")
check("app: adapter note wins, calendar is not asked", run_holiday_check(fake, note_plan) is None and fake.calls == [], fake.calls)

NOTE_PLAN = dict(empty_plan("2026-08-31", "2026-08-31"), _empty_note={"ma": "non_working_day", "factory": "TMS", "day": "2026-08-31"})
check("core: vi holiday sentence names factory and day", "ngày nghỉ" in app_mod._empty_result_core(NOTE_PLAN, "vi") and "TMS" in app_mod._empty_result_core(NOTE_PLAN, "vi") and "2026-08-31" in app_mod._empty_result_core(NOTE_PLAN, "vi"), app_mod._empty_result_core(NOTE_PLAN, "vi"))
check("core: en holiday sentence", "non-working day" in app_mod._empty_result_core(NOTE_PLAN, "en"), app_mod._empty_result_core(NOTE_PLAN, "en"))
check("core: ko holiday sentence", "휴무일" in app_mod._empty_result_core(NOTE_PLAN, "ko"), app_mod._empty_result_core(NOTE_PLAN, "ko"))
check("core: without the note the old answer stays", "ngày nghỉ" not in app_mod._empty_result_core(empty_plan("2026-08-31", "2026-08-31"), "vi") and "Chưa có" in app_mod._empty_result_core(empty_plan("2026-08-31", "2026-08-31"), "vi"), app_mod._empty_result_core(empty_plan("2026-08-31", "2026-08-31"), "vi"))

print("Q13: %d/%d DAT" % (COUNT[0] - len(FAILS), COUNT[0]))
if FAILS:
    print("SAI:", FAILS)
    sys.exit(1)
