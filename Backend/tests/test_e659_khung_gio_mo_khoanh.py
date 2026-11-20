# -*- coding: utf-8 -*-
"""E659 open-ended morning frame (KHOAN-E659-KHUNG-GIO-MO-KHOANH-V1, GS E659).
A ring-fencing suite only: it pins what the code DOES today, it fixes nothing.

Scope: an open frame from a named start to "now" ("from this morning to now",
"tu dau ca toi gio", "7h toi den gio"), in vi/en/ko, at five pinned VN marks
(09:00, 15:00, 00:30, 20:30, 02:00 on 2026-11-16). Each case is measured on every layer:
ticket -> to_legacy_obj -> kiem_khung -> tool_selector (reconcile_with_text
and _rule_tool_params: args from/to, time_window, time_result) -> tool params,
plus the time engine directly with the registered shift calendar (doi_moc
with lich), without a calendar (doi_moc, lich=None), and with the asked day
missing from the calendar. The clock is pinned (gio_vn.bay_gio/hom_nay + CLOCK, same idiom
as test_b98_hour_range_spans.py:41-45). 0 LLM / 0 MES / 0 DB / 0 docker.

Registered calendar (same fixture shape as test_32r_v4.py:66-92): line CA01,
SHIFT 1 08:00-17:00, SHIFT 2 20:00-05:00 (next day), 15-17 Nov 2026.

Two divergences, and where each stands after KHOAN-E662-DAU-CA-THEO-LICH-V1:
DO-1 (OPEN, CAN-S2): the tool_selector layer calls doi_moc WITHOUT the calendar
(tool_selector.py reconcile: doi_moc(tg, bay_gio.date(), bay_gio, loai_so)),
so dau_ca / current_shift resolve to the 06:00 default (nguon mac_dinh)
instead of the calendar 08:00 (09:00/15:00) or 20:00 previous day
(current_shift at 00:30). No calendar reaches reconcile (see XONG.txt):
the chain cases below pin the 06:00 default, and the engine cases pin the
calendar window. Downstream adapters re-resolve the symbolic time_window
with the MES calendar, so the counted window is calendar-correct.
DO-2 (RESOLVED by the ticket): the ticket already distinguishes the two
meanings (Backend/app/config/ontology.yaml:1404: current_shift is the start
of the shift running now, dau_ca the start of today's first shift; examples
1709-1721 map "tu dau ca" to current_shift and "tu sang" to dau_ca). The
"shift start" chain cases below therefore carry bat_dau current_shift and
keep a window at 00:30 / 02:00 (20:00 the previous day); the "morning"
cases keep dau_ca and ask back chua_vao_ca at night.
E671 (GS E668 (2)/E671): when the asked day is missing from the calendar and
the previous day's night shift has already ended, current_shift no longer
borrows it: shift_frame reports khong_co_ca and the engine asks back
chua_vao_ca instead of falling back per line to the 06:00 default
(nguon mac_dinh) — the 24.5-hour window is gone
(docs/kho-du-lieu-MES.md:149 H69). At 02:00/04:59 the night shift is still
running, so PREV 20:00 stays; see "engine current_shift no calendar day
ended" below.


Roots shared with older suites (no new case opened for the shared root
itself, only the clocked full-chain measurement is new):
- "tu sang" dau_ca vi/en/ko: test_e138h2_day_so_far.py:56-58 (day_so_far
  dict only, no clock, no tool params).
- "Tu 6h sang toi gio" / "sang gio" dau_ca at night: test_32r_v4.py:358-378
  (00:09 chua_vao_ca; this suite measures 00:30 through the ticket chain).
- "tu sang toi gio" -> dau_ca anchor: test_thoi_gian_ghep.py:32-36,61-63
  (parser anchor only, no doi_moc window, no ticket chain).

Run: python3 tests/test_e659_khung_gio_mo_khoanh.py  (from Backend).
"""
import copy
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

VN = gio_vn.VN
REF = date(2026, 11, 16)
DAY = "2026-11-16"
PREV = "2026-11-15"

CLOCK = {"now": datetime(2026, 11, 16, 15, 0, tzinfo=VN)}
_REAL_BAY_GIO = gio_vn.bay_gio
_REAL_HOM_NAY = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: CLOCK["now"] if now is None else _REAL_BAY_GIO(now)
gio_vn.hom_nay = lambda now=None: CLOCK["now"].date() if now is None else _REAL_HOM_NAY(now)


def _set_clock(hhmm):
    CLOCK["now"] = datetime(REF.year, REF.month, REF.day,
                            int(hhmm[:2]), int(hhmm[3:]), tzinfo=VN)


def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def _seg(line, shift_code, shift_name, start, end, day):
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": shift_code, "name": shift_name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def _lich(days=(date(2026, 11, 15), date(2026, 11, 16), date(2026, 11, 17))):
    out = {}
    for day in days:
        out[day] = lich_ca.doan_tu_api([_seg("CA01", "D001001", "SHIFT 1", "08:00", "17:00", day),
                                        _seg("CA01", "D001002", "SHIFT 2", "20:00", "05:00", day)], day)
    return out


LICH = _lich()
# Same calendar with the asked day (2026-11-16) missing: the line has a
# calendar on the neighbouring days but none for the day asked.
LICH_NO_DAY = _lich(days=(date(2026, 11, 15), date(2026, 11, 17)))

fails = 0
total = 0


def _case(name, problems):
    global fails, total
    total += 1
    if problems:
        fails += 1
        print("SAI " + name + " -> " + "; ".join(problems))
    else:
        print("DAT " + name)

# Machine phrase per question language (same as test_b98: MAY_VI / MAY).
MAY = {"vi": "m\u00e1y EOLE 1", "en": "machine EOLE 1", "ko": "EOLE 1"}


def _tg(nv, bd=None, kt="bay_gio", vi_tri="nay", gbd=None):
    t = {"kieu": "trong_ngay", "nguyen_van": nv, "ket_thuc": kt}
    if vi_tri:
        t["vi_tri"] = vi_tri
    if bd:
        t["bat_dau"] = bd
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    return t


def _leg_tg(nv, bd=None, gbd=None):
    t = {"kieu": "trong_ngay", "nguyen_van": nv, "ket_thuc": "bay_gio",
         "ngay": {"vi_tri": "nay"}}
    if bd:
        t["bat_dau"] = bd
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    return t


def _chain(question, tg, lang):
    leg = ta.to_legacy_obj({"loai_cau": "du_lieu", "cong_cu": "dem_serial",
                            "chi_so": ["serial_count"],
                            "doi_tuong": [{"nguyen_van": MAY[lang], "loai": "may"}],
                            "thoi_gian": copy.deepcopy(tg)})
    kh = kiem_khung(copy.deepcopy(leg), question, {}) or {}
    plan = {"kind": "data", "tool": "dem_serial",
            "args": dict(leg.get("args") or {}), "khung": kh}
    ts._khung_luot.set(kh)
    ts._thoi_gian_luot.set(None)
    try:
        rec = ts.reconcile_with_text(copy.deepcopy(plan), question, {})
        rule = ts._rule_tool_params(copy.deepcopy(plan), question, {})
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)
    return leg, kh, rec, rule


def _check_out(problems, hhmm, tag, out, want, lang):
    if not isinstance(out, dict) or out.get("tool") != "dem_serial":
        problems.append("%s %s tool is not dem_serial: %r" % (hhmm, tag, out))
        return
    args = out.get("args") or {}
    tr = out.get("time_result") or {}
    if args.get("equipment") != MAY[lang]:
        problems.append("%s %s equipment %r" % (hhmm, tag, args.get("equipment")))
    if want[0] == "win":
        _, frm, to, gtu, gden, nguon = want
        if (args.get("from"), args.get("to")) != (frm, to):
            problems.append("%s %s args from/to %r/%r, expected %s/%s"
                            % (hhmm, tag, args.get("from"), args.get("to"), frm, to))
        got = (tr.get("from"), tr.get("to"), tr.get("gio_tu"), tr.get("gio_den"), tr.get("nguon"))
        if got != (frm, to, gtu, gden, nguon):
            problems.append("%s %s time_result %r, expected %s %s-%s %s"
                            % (hhmm, tag, got, frm, gtu, gden, nguon))
    else:
        if tr.get("hoi_lai") != want[1]:
            problems.append("%s %s time_result %r, expected hoi_lai %s"
                            % (hhmm, tag, tr, want[1]))
        if "from" in args or "to" in args:
            problems.append("%s %s ask-back still carries from/to: %r" % (hhmm, tag, args))


def _chain_case(name, question, tg, lang, exp_leg, exp):
    problems = []
    for hhmm, want in exp.items():
        _set_clock(hhmm)
        leg, kh, rec, rule = _chain(question, tg, lang)
        leg_tg = (leg.get("khung") or {}).get("thoi_gian") or {}
        kiem_tg = (kh.get("thoi_gian") or {})
        if leg_tg != exp_leg:
            problems.append("%s ticket->legacy %r != %r" % (hhmm, leg_tg, exp_leg))
        if kiem_tg != exp_leg:
            problems.append("%s kiem_khung %r != %r" % (hhmm, kiem_tg, exp_leg))
        _check_out(problems, hhmm, "rec", rec, want, lang)
        _check_out(problems, hhmm, "rule", rule, want, lang)
    _case(name, problems)


# Expected chain windows (tool_selector WITHOUT the calendar: dau_ca and
# current_shift resolve to the 06:00 default, nguon mac_dinh -- DO-1, open).
WIN_DAU_CA = {"09:00": ("win", DAY, DAY, "06:00", "09:00", "mac_dinh"),
              "15:00": ("win", DAY, DAY, "06:00", "15:00", "mac_dinh"),
              "00:30": ("ask", "chua_vao_ca"),
              "20:30": ("win", DAY, DAY, "06:00", "20:30", "mac_dinh"),
              "02:00": ("ask", "chua_vao_ca")}
WIN_7H = {"09:00": ("win", DAY, DAY, "07:00", "09:00", "khung"),
          "15:00": ("win", DAY, DAY, "07:00", "15:00", "khung"),
          "00:30": ("ask", "chua_vao_ca"),
          "20:30": ("win", DAY, DAY, "07:00", "20:30", "khung"),
          "02:00": ("ask", "chua_vao_ca")}
WIN_SHIFT = {"09:00": ("win", DAY, DAY, "06:00", "09:00", "mac_dinh"),
             "15:00": ("win", DAY, DAY, "06:00", "15:00", "mac_dinh"),
             "00:30": ("win", PREV, DAY, "06:00", "00:30", "mac_dinh"),
             "20:30": ("win", DAY, DAY, "06:00", "20:30", "mac_dinh"),
             "02:00": ("win", PREV, DAY, "06:00", "02:00", "mac_dinh")}


# --- Chain cases: ticket -> legacy -> kiem_khung -> tool_selector ---
# (1-3) "from this morning to now": the ticket states dau_ca.
_chain_case("morning vi",
            "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb s\u00e1ng t\u1edbi gi\u1edd",
            _tg("t\u1eeb s\u00e1ng t\u1edbi gi\u1edd", "dau_ca"), "vi",
            _leg_tg("t\u1eeb s\u00e1ng t\u1edbi gi\u1edd", "dau_ca"), WIN_DAU_CA)
_chain_case("morning en",
            "How many serials passed machine EOLE 1 from this morning to now",
            _tg("from this morning to now", "dau_ca"), "en",
            _leg_tg("from this morning to now", "dau_ca"), WIN_DAU_CA)
_chain_case("morning ko",
            "\uc624\ub298 \uc544\uce68\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
            _tg("\uc624\ub298 \uc544\uce68\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "dau_ca"), "ko",
            _leg_tg("\uc624\ub298 \uc544\uce68\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "dau_ca"), WIN_DAU_CA)
# (4-6) "from the start of the shift to now": the ticket states current_shift
# (ontology.yaml:1404, examples 1709-1721: "dau ca" is the running shift).
_chain_case("shift vi",
            "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd",
            _tg("t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd", "current_shift"), "vi",
            _leg_tg("t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd", "current_shift"), WIN_SHIFT)
_chain_case("shift en",
            "How many serials passed machine EOLE 1 from the start of the shift to now",
            _tg("from the start of the shift to now", "current_shift"), "en",
            _leg_tg("from the start of the shift to now", "current_shift"), WIN_SHIFT)
_chain_case("shift ko",
            "\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
            _tg("\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "current_shift"), "ko",
            _leg_tg("\uad50\ub300 \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "current_shift"), WIN_SHIFT)
# (7-9) "from 7 to now": the ticket states an hour mark.
_chain_case("7h vi",
            "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 7h t\u1edbi \u0111\u1ebfn gi\u1edd",
            _tg("7h t\u1edbi \u0111\u1ebfn gi\u1edd", "gio", gbd="7h"), "vi",
            _leg_tg("7h t\u1edbi \u0111\u1ebfn gi\u1edd", "gio", "7h"), WIN_7H)
_chain_case("7h en",
            "How many serials passed machine EOLE 1 from 7:00 to now",
            _tg("from 7:00 to now", "gio", gbd="7:00"), "en",
            _leg_tg("from 7:00 to now", "gio", "7:00"), WIN_7H)
_chain_case("7h ko",
            "7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
            _tg("7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "gio", gbd="7\uc2dc"), "ko",
            _leg_tg("7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "gio", "7\uc2dc"), WIN_7H)
# (10) Bare morning phrase, no start mark: the adapter canonicalises it
# to dau_ca (ticket_adapter._morning_start), it is NOT dau_ngay_lam_viec.
_chain_case("bare morning vi",
            "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 s\u00e1ng nay",
            _tg("s\u00e1ng nay", None), "vi",
            _leg_tg("s\u00e1ng nay", "dau_ca"), WIN_DAU_CA)
# (11) Contrast control: the explicit "current shift" phrase also carries
# bat_dau current_shift and keeps a window at 00:30 / 02:00.
_chain_case("current_shift vi",
            "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 ca hi\u1ec7n t\u1ea1i",
            _tg("ca hi\u1ec7n t\u1ea1i", "current_shift"), "vi",
            _leg_tg("ca hi\u1ec7n t\u1ea1i", "current_shift"), WIN_SHIFT)


# --- Engine cases: the same frames through doi_moc WITH the calendar ---
def _engine_case(name, frame, exp, lich=LICH):
    problems = []
    for hhmm, want in exp.items():
        bg = datetime(REF.year, REF.month, REF.day,
                      int(hhmm[:2]), int(hhmm[3:]), tzinfo=VN)
        try:
            r = KT.doi_moc(copy.deepcopy(frame), REF, bg, "san_xuat", lich=lich)
        except KT.HoiLai as e:
            r = ("ask", e.ly_do)
        if isinstance(r, KT.HoiLai):
            r = ("ask", r.ly_do)
        if want[0] == "win":
            _, frm, to, gtu, gden, nguon = want
            got = (r.get("from"), r.get("to"), r.get("gio_tu"), r.get("gio_den"), r.get("nguon")) if isinstance(r, dict) else r
            if got != (frm, to, gtu, gden, nguon):
                problems.append("%s window %r, expected %s %s-%s %s" % (hhmm, r, frm, gtu, gden, nguon))
        elif r != ("ask", want[1]):
            problems.append("%s expected ask %s, got %r" % (hhmm, want[1], r))
    _case(name, problems)


def _frame(nv, bd, gbd=None):
    t = {"kieu": "trong_ngay", "nguyen_van": nv, "ngay": {"vi_tri": "nay"},
         "bat_dau": bd, "ket_thuc": "bay_gio"}
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    return t


ENG_DAU_CA = {"09:00": ("win", DAY, DAY, "08:00", "09:00", "lich"),
              "15:00": ("win", DAY, DAY, "08:00", "15:00", "lich"),
              "00:30": ("ask", "chua_vao_ca"),
              "20:30": ("win", DAY, DAY, "08:00", "20:30", "lich"),
              "02:00": ("ask", "chua_vao_ca")}
ENG_SHIFT = {"09:00": ("win", DAY, DAY, "08:00", "09:00", "lich"),
             "15:00": ("win", DAY, DAY, "08:00", "15:00", "lich"),
             "00:30": ("win", PREV, DAY, "20:00", "00:30", "lich"),
             "20:30": ("win", DAY, DAY, "20:00", "20:30", "lich"),
             "02:00": ("win", PREV, DAY, "20:00", "02:00", "lich")}
ENG_7H = {"09:00": ("win", DAY, DAY, "07:00", "09:00", "khung"),
          "15:00": ("win", DAY, DAY, "07:00", "15:00", "khung"),
          "00:30": ("ask", "chua_vao_ca"),
          "20:30": ("win", DAY, DAY, "07:00", "20:30", "khung"),
          "02:00": ("ask", "chua_vao_ca")}
ENG_DAY_START = {"09:00": ("win", DAY, DAY, "06:00", "09:00", "mac_dinh"),
                 "15:00": ("win", DAY, DAY, "06:00", "15:00", "mac_dinh"),
                 "00:30": ("ask", "chua_vao_ca"),
                 "20:30": ("win", DAY, DAY, "06:00", "20:30", "mac_dinh"),
                 "02:00": ("ask", "chua_vao_ca")}

_engine_case("engine dau_ca", _frame("t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd", "dau_ca"), ENG_DAU_CA)
_engine_case("engine current_shift", _frame("ca hi\u1ec7n t\u1ea1i", "current_shift"), ENG_SHIFT)
_engine_case("engine 7h", _frame("7h t\u1edbi \u0111\u1ebfn gi\u1edd", "gio", "7h"), ENG_7H)
_engine_case("engine dau_ngay_lam_viec", _frame("s\u00e1ng nay", "dau_ngay_lam_viec"), ENG_DAY_START)
# No calendar at all (lich=None): the engine falls back to the current
# default (06:00) for both starts -- the same values the chain pins, which
# is the DO-1 divergence (reconcile has no calendar to pass).
_engine_case("engine dau_ca no calendar", _frame("t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd", "dau_ca"), WIN_DAU_CA, lich=None)
_engine_case("engine current_shift no calendar", _frame("ca hi\u1ec7n t\u1ea1i", "current_shift"), WIN_SHIFT, lich=None)
# Asked day missing from the calendar: dau_ca reads only that day's entry,
# so it falls back to the default; at night the running shift is still
# yesterday's SHIFT 2, so current_shift keeps 20:00 the previous day.
_engine_case("engine dau_ca no calendar day", _frame("t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd", "dau_ca"), WIN_DAU_CA, lich=LICH_NO_DAY)
_engine_case("engine current_shift no calendar day at night", _frame("ca hi\u1ec7n t\u1ea1i", "current_shift"),
             {"00:30": ("win", PREV, DAY, "20:00", "00:30", "lich"),
              "02:00": ("win", PREV, DAY, "20:00", "02:00", "lich")}, lich=LICH_NO_DAY)
# E671 (GS E668 (2)/E671): the asked day is missing from the calendar and
# the previous night shift (20:00-05:00) has already ended at 09:00/15:00/
# 20:30 and at 05:01, so there is no running shift: the engine asks back
# chua_vao_ca instead of falling back to the 06:00 default
# (docs/kho-du-lieu-MES.md:149 H69: a shift question whose shift has not
# started / has already passed asks back instead of guessing a window).
# At 02:00/04:59 the night shift is still running, so PREV 20:00 stays.
# The with-today-calendar behaviour is unchanged and stays pinned by
# "engine current_shift" (ENG_SHIFT) above.
_engine_case("engine current_shift no calendar day ended", _frame("ca hi\u1ec7n t\u1ea1i", "current_shift"),
             {"09:00": ("ask", "chua_vao_ca"),
              "15:00": ("ask", "chua_vao_ca"),
              "20:30": ("ask", "chua_vao_ca"),
              "02:00": ("win", PREV, DAY, "20:00", "02:00", "lich"),
              "04:59": ("win", PREV, DAY, "20:00", "04:59", "lich"),
              "05:01": ("ask", "chua_vao_ca")}, lich=LICH_NO_DAY)
# Control for the E671 ask-back above: with the full calendar, at 10:30 a
# shift IS running (SHIFT 1 08:00-17:00), so current_shift still returns
# its window and does not ask back.
_engine_case("engine current_shift running shift control", _frame("ca hi\u1ec7n t\u1ea1i", "current_shift"),
             {"10:30": ("win", DAY, DAY, "08:00", "10:30", "lich")})

print(("DAT" if fails == 0 else "HONG") + " - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
