# -*- coding: utf-8 -*-
"""E910 (GS E909(1) + E910): the future-hour hint closes at THIS TURN's
production-day start, not at a hard-coded hour.

app._cau_ky_tuong_lai used to read the shared default _GIO_MAC_DINH
('06:00') from kieu_thoi_gian, with a comment claiming the path receives
no Factory Configuration day start. Since E904 every /analyze turn sets
day_start for the turn, so the hint now reads
app.ai.day_start.current_day_start() at call time (the (hour, minute)
int pair; the display string is zero-padded from that pair) and compares
(hour, minute) int pairs, never 'HH:MM' strings (GS E910).

Cases (hand-written from the brief; today fixed at 2026-11-21, tickets
shaped like test_e889_closed_hour_hint._hint / test_e201_future_hour):
- unset: the sentence is the root sentence byte for byte ('... den 06:00
  sang nay'); an hour before 06:00 keeps the old open hint.
- set_day_start('07:00'): 19:00 closes at 07:00 in vi/en/ko; 06:30 (before
  the boundary) keeps the old open hint; 07:00 itself closes.
- set_day_start('07:30'): 07:15 stays open, 07:30 closes at 07:30; the
  same 07:30 hour against boundaries 07:00 / 07:30 / 08:00 closes /
  closes / stays open.
- set_day_start('7:30') (no leading zero, accepted by
  day_start.parse_day_start): 07:30 still closes and the hint renders
  '07:30' -- the case a string comparison would get wrong.
- an unpadded hour '7:30' never reaches the comparison AS '7:30':
  future_period._hhmm (future_period.py:20, its regex requires a
  two-digit hour) rejects the raw field (future_period.py:55), and the
  frame-text fallback (future_period.py:66) returns the _gio_khung
  reading, which normalizes to '07:30' before _hhmm sees it. A ticket
  whose ONLY hour source is the raw '7:30' field (no frame start text)
  yields future_start None and the generic period sentence. Both proven
  below by calling future_start directly.
- reset(token) restores 06:00.
- e2e through POST /analyze on the test_e163_b1_replay harness (like
  test_e201_future_hour) with dem_serial_service.factory_day_start faked
  to ('07:00', 'factory_config'): chat_text names '07:00 sang nay'.
No LLM / MES / DB. Run: python3 tests/test_e910_day_end_hint.py (from Backend).
"""
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)

import _groq_keys_fallback  # noqa: E402

_groq_keys_fallback.install_if_missing()

import test_e163_b1_replay as base  # noqa: E402

import app.app as appmod  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.ai import day_start  # noqa: E402
from app.planner.future_period import future_start  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 21)
LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _hint(locale, hour, phrase):
    plan = {"kind": "data", "tool": "san_luong",
            "khung": {"thoi_gian": {"kieu": "trong_ngay", "bat_dau": "gio",
                                    "gio_bat_dau_nguyen_van": phrase, "nguyen_van": phrase}},
            "time_result": {"hoi_lai": "tuong_lai", "gio_tu": hour,
                            "do_chi_tiet": "trong_ngay:gio",
                            "from": DAY.isoformat(), "to": DAY.isoformat(), "phrase": phrase},
            "args": {"from": DAY.isoformat(), "to": DAY.isoformat()}}
    return appmod._cau_ky_tuong_lai(locale=locale, today=DAY.isoformat(), tool_plan=plan, text=phrase)


_PHRASE = {"vi": "từ %s hôm nay", "en": "from %s today", "ko": "\uc624\ub298 %s\ubd80\ud130"}


def _closed(loc, hour, end):
    if loc == "vi":
        return "từ %s hôm qua đến %s sáng nay" % (hour, end)
    if loc == "en":
        return "from %s yesterday to %s this morning" % (hour, end)
    return "\uc5b4\uc81c %s\ubd80\ud130 \uc624\ub298 %s\uae4c\uc9c0" % (hour, end)


def _open(loc, hour):
    if loc == "vi":
        return ("Khung giờ từ %s hôm nay chưa tới nên chưa có dữ liệu thực tế. "
                "Bạn có thể xem *từ %s hôm qua*." % (hour, hour))
    if loc == "en":
        return ("The window from %s today has not started yet, so there is no actual data. "
                "You can look at *from %s yesterday* instead." % (hour, hour))
    return ("\uc624\ub298 %s\ubd80\ud130\uc758 \uc2dc\uac04\ub300\ub294 \uc544\uc9c1 \uc624\uc9c0 "
            "\uc54a\uc544 \uc2e4\uc81c \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4. "
            "*\uc5b4\uc81c %s\ubd80\ud130*\uc758 \ub370\uc774\ud130\ub97c \ubcf4\uc2e4 \uc218 "
            "\uc788\uc2b5\ub2c8\ub2e4." % (hour, hour))


def unit_part():
    check("unset anchor is (6, 0)", day_start.current_day_start() == (6, 0),
          day_start.current_day_start())
    for loc in ("vi", "en", "ko"):
        note = _hint(loc, "19:00", _PHRASE[loc] % "19:00")
        check("unset %s 19:00 closes at 06:00" % loc,
              bool(note) and _closed(loc, "19:00", "06:00") in note, note)
        note = _hint(loc, "05:00", _PHRASE[loc] % "05:00")
        check("unset %s 05:00 keeps the old open hint" % loc, note == _open(loc, "05:00"), note)
    note = _hint("vi", "19:00", _PHRASE["vi"] % "19:00")
    check("unset vi exact brief example", bool(note) and "*từ 19:00 hôm qua đến 06:00 sáng nay*" in note, note)
    tok = day_start.set_day_start("07:00")
    try:
        check("set 07:00 anchor is (7, 0)", day_start.current_day_start() == (7, 0))
        for loc in ("vi", "en", "ko"):
            note = _hint(loc, "19:00", _PHRASE[loc] % "19:00")
            check("07:00 %s 19:00 closes at 07:00" % loc,
                  bool(note) and _closed(loc, "19:00", "07:00") in note, note)
            note = _hint(loc, "06:30", _PHRASE[loc] % "06:30")
            check("07:00 %s 06:30 before boundary keeps open hint" % loc,
                  note == _open(loc, "06:30"), note)
        note = _hint("vi", "07:00", _PHRASE["vi"] % "07:00")
        check("07:00 vi 07:00 itself closes", bool(note) and _closed("vi", "07:00", "07:00") in note, note)
    finally:
        day_start.reset(tok)
    tok = day_start.set_day_start("07:30")
    try:
        note = _hint("vi", "07:15", _PHRASE["vi"] % "07:15")
        check("07:30 vi 07:15 stays open", note == _open("vi", "07:15"), note)
        note = _hint("vi", "07:30", _PHRASE["vi"] % "07:30")
        check("07:30 vi 07:30 closes at 07:30", bool(note) and _closed("vi", "07:30", "07:30") in note, note)
    finally:
        day_start.reset(tok)
    for end, want_closed in (("07:00", True), ("07:30", True), ("08:00", False)):
        tok = day_start.set_day_start(end)
        try:
            note = _hint("vi", "07:30", _PHRASE["vi"] % "07:30")
            if want_closed:
                check("hour 07:30 vs boundary %s closes" % end,
                      bool(note) and _closed("vi", "07:30", end) in note, note)
            else:
                check("hour 07:30 vs boundary %s stays open" % end,
                      note == _open("vi", "07:30"), note)
        finally:
            day_start.reset(tok)
    tok = day_start.set_day_start("7:30")
    try:
        check("'7:30' parses to (7, 30)", day_start.current_day_start() == (7, 30),
              day_start.current_day_start())
        note = _hint("vi", "07:30", _PHRASE["vi"] % "07:30")
        check("'7:30' boundary: 07:30 closes, rendered 07:30",
              bool(note) and _closed("vi", "07:30", "07:30") in note, note)
        note = _hint("vi", "07:15", _PHRASE["vi"] % "07:15")
        check("'7:30' boundary: 07:15 stays open", note == _open("vi", "07:15"), note)
    finally:
        day_start.reset(tok)
    plan = {"kind": "data", "tool": "san_luong",
            "khung": {"thoi_gian": {"kieu": "trong_ngay", "bat_dau": "gio",
                                    "gio_bat_dau_nguyen_van": "7:30", "nguyen_van": "từ 7:30 hôm nay"}},
            "time_result": {"hoi_lai": "tuong_lai", "gio_tu": "7:30",
                            "do_chi_tiet": "trong_ngay:gio",
                            "from": DAY.isoformat(), "to": DAY.isoformat(), "phrase": "từ 7:30 hôm nay"},
            "args": {"from": DAY.isoformat(), "to": DAY.isoformat()}}
    check("'7:30' frame text: future_start normalizes to 07:30",
          future_start(plan, DAY.isoformat()) == ("07:30", DAY.isoformat()),
          future_start(plan, DAY.isoformat()))
    note = appmod._cau_ky_tuong_lai(locale="vi", today=DAY.isoformat(), tool_plan=plan, text="từ 7:30 hôm nay")
    check("'7:30' frame text: hint uses the normalized 07:30 (closes at 06:00)",
          bool(note) and _closed("vi", "07:30", "06:00") in note, note)
    plan2 = {"kind": "data", "tool": "san_luong",
             "khung": {"thoi_gian": {"kieu": "trong_ngay", "bat_dau": "gio",
                                     "gio_bat_dau_nguyen_van": "", "nguyen_van": ""}},
             "time_result": {"hoi_lai": "tuong_lai", "gio_tu": "7:30",
                             "do_chi_tiet": "trong_ngay:gio",
                             "from": DAY.isoformat(), "to": DAY.isoformat(), "phrase": ""},
             "args": {"from": DAY.isoformat(), "to": DAY.isoformat()}}
    check("'7:30' raw field only: future_start is None (rejected by _hhmm)",
          future_start(plan2, DAY.isoformat()) is None, future_start(plan2, DAY.isoformat()))
    note = appmod._cau_ky_tuong_lai(locale="vi", today=DAY.isoformat(), tool_plan=plan2, text="")
    check("'7:30' raw field only: generic period sentence, no hour hint",
          bool(note) and "Kỳ 21/11/2026" in note and "sáng nay" not in note, note)
    check("after resets anchor is (6, 0)", day_start.current_day_start() == (6, 0))
    note = _hint("vi", "19:00", _PHRASE["vi"] % "19:00")
    check("after resets hint closes at 06:00 again",
          bool(note) and _closed("vi", "19:00", "06:00") in note, note)



TIME = {"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "nay", "bat_dau": "gio",
        "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}


def e2e_part():
    svc = base.get_oee_service()
    D, thuc_the, gio_vn = base.D, base.thuc_the, base.gio_vn
    real_chay = D.chay

    async def spy_chay(plan):
        base.ENV["plans"].append(plan)
        return await real_chay(plan)

    async def fake_factory_day_start(svc_, routing, token=None):
        return ("07:00", "factory_config")

    saved = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
             thuc_the.nha_may_co_quyen, gio_vn.bay_gio, _dss.factory_day_start)
    real_now = gio_vn.bay_gio
    svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay = base.fetch, base.calendar_for, base.cong_doan, spy_chay
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = base.nap, base.co_quyen
    gio_vn.bay_gio = lambda now=None: base.ENV["now"] if now is None else real_now(now)
    _dss.factory_day_start = fake_factory_day_start
    if hasattr(_dss, "_FACTORY_DAY_START_CACHE"):
        _dss._FACTORY_DAY_START_CACHE.clear()
    ctx = base.appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        plans = {}
        base.fs.install(lambda q: plans.get(q))
        question = "san luong tms tu 7h toi den gio"
        base.ENV["now"] = datetime(2026, 11, 13, 11, 58, tzinfo=VN)
        base.ENV["fetch"], base.ENV["calendar"], base.ENV["plans"] = [], [], []
        plans[question] = base.ticket(TIME, cong_cu="san_luong", doi_tuong=[])
        code, b = base.ask(base.TestClient(base.appmod.app, raise_server_exceptions=False),
                           question, None, "e910e2e")
        txt = str(b.get("chat_text") or "")
        check("e2e 200", code == 200, code)
        check("e2e chat_text closes at the factory 07:00",
              "19:00" in txt and "07:00 sáng nay" in txt, txt[:260])
        check("e2e chat_text does not close at 06:00", "06:00 sáng nay" not in txt, txt[:260])
        check("e2e anchor reset after the turn", day_start.current_day_start() == (6, 0),
              day_start.current_day_start())
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
         thuc_the.nha_may_co_quyen, gio_vn.bay_gio, _dss.factory_day_start) = saved


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    base.install()
    try:
        unit_part()
        e2e_part()
    finally:
        base.restore()
    print("Passed: %d/%d" % (CA[0] - len(LOI), CA[0]))
    sys.exit(1 if LOI else 0)

