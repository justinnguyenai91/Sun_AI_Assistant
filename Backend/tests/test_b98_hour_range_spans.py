# -*- coding: utf-8 -*-
"""B98 hour-range spans (KHOAN-KHUNG-GIO-CAP-V3, GS E352): an hour span of a
ticket time frame counts as stated when it is a substring of the frame's
own nguyen_van and that nguyen_van itself occurs in the question.

The LLM returns both hour marks (gio_bat_dau/ket_thuc_nguyen_van), but the
question often glues them into one token ('8h-10h', '8\uc2dc\ubd80\ud130'):
the drop in tool_selector._drop_fabricated_ticket_spans checked each mark
as a contiguous token run, so '8h' / '8\uc2dc' looked fabricated and the
turn asked back instead of counting. A mark that is NOT inside the stated
frame text ('9h') is still fabricated and must ask back with its own
verbatim text (E296 anti-fabrication stays intact).

0 LLM / 0 MES: planner-only imports, fixed reference date.
The clock is pinned (gio_vn.bay_gio/hom_nay + CLOCK): the ten original
cases run at 15:00, cases 1-6 ask back tuong_lai and case 7 chua_vao_ca
at 00:30, and the window cases also run at 09:00 and 23:30.
Run: python3 tests/test_b98_hour_range_spans.py
"""
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.kieu_thoi_gian import HoiLai, _doi_trong_ngay  # noqa: E402

REF = date(2026, 11, 16)
DAY = "2026-11-16"

# Pinned clock: every path under test reads the time from here. The rule
# path (_rule_tool_params -> doi_moc) reads gio_vn.bay_gio() live, so the
# module function is replaced (same idiom as
# test_31a_empty_hour_mark.py:28-29 and test_1b_time_frame_place.py:53-54);
# the direct engine call below reads CLOCK["now"] explicitly. An explicit
# argument still wins, so other callers of gio_vn.bay_gio(now) are
# unaffected. All three marks (00:30, 09:00, 23:30) fall on REF, so the
# reference date and day never change with the clock.
CLOCK = {"now": datetime(2026, 11, 16, 15, 0, tzinfo=gio_vn.VN)}
_REAL_BAY_GIO = gio_vn.bay_gio
_REAL_HOM_NAY = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: CLOCK["now"] if now is None else _REAL_BAY_GIO(now)
gio_vn.hom_nay = lambda now=None: CLOCK["now"].date() if now is None else _REAL_HOM_NAY(now)


def _set_clock(hhmm):
    CLOCK["now"] = datetime(REF.year, REF.month, REF.day,
                            int(hhmm[:2]), int(hhmm[3:]), tzinfo=gio_vn.VN)


fails = 0
total = 0


def _tg(nguyen_van, start, end, bat_dau="gio", ket_thuc="gio"):
    return {"kieu": "trong_ngay", "nguyen_van": nguyen_van, "vi_tri": "nay",
            "ngay": {"vi_tri": "nay"}, "bat_dau": bat_dau,
            "gio_bat_dau_nguyen_van": start, "ket_thuc": ket_thuc,
            "gio_ket_thuc_nguyen_van": end}


def _frame(tg, may):
    return {"doi_tuong": [{"nguyen_van": may, "loai": "may"}], "thoi_gian": tg}


def _run(question, tg, may):
    # Returns (rule-path result, direct drop result). The rule path loses
    # the ticket frame (its rule plan carries no khung; select() restores
    # the original frame), so the frame-kept check reads the direct drop
    # result, and the window reads the input frame through the time engine.
    fr = _frame(tg, may)
    plan = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": {"factory": "TMS", "equipment": "EOLE 1"}, "missing": [],
            "khung": fr}
    ts._khung_luot.set(fr)
    rp = ts._rule_tool_params(plan, question, {})
    res = {"args": {"factory": "TMS", "equipment": "EOLE 1",
                    "from": DAY, "to": DAY,
                    "time_window": {"from": DAY + " 08:00", "to": DAY + " 10:00"}},
           "missing": []}
    drop = ts._drop_fabricated_ticket_spans(res, plan, question, {})
    return rp, drop


def _window(tg):
    return _doi_trong_ngay(tg, REF, CLOCK["now"], None, True)


def _case(name, problems):
    global fails, total
    total += 1
    if problems:
        fails += 1
        print("SAI " + name + " -> " + "; ".join(problems))
    else:
        print("DAT " + name)


def _kept_problems(rp, drop):
    problems = []
    if not isinstance(rp, dict) or rp.get("tool") != "dem_serial":
        problems.append("tool is not dem_serial: %r" % (rp,))
        return problems
    if (rp.get("args") or {}).get("equipment") != "EOLE 1":
        problems.append("equipment dropped: %r" % (rp.get("args"),))
    tr = rp.get("time_result") or {}
    if tr.get("hoi_lai"):
        problems.append("rule path asks back: %r" % (tr,))
    dtr = (drop or {}).get("time_result") or {}
    if dtr.get("hoi_lai"):
        problems.append("drop asks back: %r" % (dtr,))
    # An unchanged drop returns its input, which carries no khung: the frame
    # lives in the plan, so only a khung the drop itself built is checked.
    dk = (drop or {}).get("khung")
    if isinstance(dk, dict) and "thoi_gian" not in dk:
        problems.append("drop removed thoi_gian from frame")
    return problems


def _window_case(name, question, tg, may, gio_tu, gio_den, now=None):
    if now is not None:
        _set_clock(now)
    rp, drop = _run(question, tg, may)
    problems = _kept_problems(rp, drop)
    try:
        w = _window(tg)
    except HoiLai as e:
        problems.append("engine asks back %r, expected window" % (e.ly_do,))
    else:
        if not isinstance(w, dict) or w.get("from") != DAY or w.get("to") != DAY \
                or w.get("gio_tu") != gio_tu or w.get("gio_den") != gio_den:
            problems.append("window is %r, expected %s %s-%s" % (w, DAY, gio_tu, gio_den))
    _case(name, problems)


def _engine_case(name, question, tg, may, ly_do, now=None):
    if now is not None:
        _set_clock(now)
    # The drop must let the marks through (no khong_ro from the drop), and
    # the time engine itself asks back: reconcile turns the engine's
    # HoiLai into the rule-path time_result with the engine's own reason.
    rp, drop = _run(question, tg, may)
    problems = []
    if not isinstance(rp, dict) or rp.get("tool") != "dem_serial":
        problems.append("tool is not dem_serial: %r" % (rp,))
    elif (rp.get("args") or {}).get("equipment") != "EOLE 1":
        problems.append("equipment dropped: %r" % (rp.get("args"),))
    tr = (rp or {}).get("time_result") or {}
    if tr.get("hoi_lai") != ly_do:
        problems.append("rule path asks back %r, expected %r" % (tr.get("hoi_lai"), ly_do))
    dtr = (drop or {}).get("time_result") or {}
    if dtr.get("hoi_lai"):
        problems.append("drop asks back: %r" % (dtr,))
    dk = (drop or {}).get("khung")
    if isinstance(dk, dict) and "thoi_gian" not in dk:
        problems.append("drop removed thoi_gian from frame")
    try:
        w = _window(tg)
    except HoiLai as e:
        if e.ly_do != ly_do:
            problems.append("engine asks back %r, expected %r" % (e.ly_do, ly_do))
    else:
        problems.append("engine returns window %r, expected ask-back %r" % (w, ly_do))
    _case(name, problems)


def _ask_case(name, question, tg, may, phrase, now=None):
    if now is not None:
        _set_clock(now)
    rp, drop = _run(question, tg, may)
    problems = []
    if not isinstance(rp, dict) or rp.get("tool") != "dem_serial":
        problems.append("tool is not dem_serial: %r" % (rp,))
    tr = (rp or {}).get("time_result") or {}
    if tr.get("hoi_lai") != "khong_ro" or tr.get("nguyen_van") != phrase \
            or tr.get("phrase") != phrase:
        problems.append("rule time_result is %r, expected ask-back %r" % (tr, phrase))
    dtr = (drop or {}).get("time_result") or {}
    if dtr.get("hoi_lai") != "khong_ro" or dtr.get("nguyen_van") != phrase \
            or dtr.get("phrase") != phrase:
        problems.append("drop time_result is %r, expected ask-back %r" % (dtr, phrase))
    if "from" in (rp.get("args") or {}) or "to" in (rp.get("args") or {}):
        problems.append("rule dates kept: %r" % (rp.get("args"),))
    if "from" in ((drop or {}).get("args") or {}) or "to" in ((drop or {}).get("args") or {}):
        problems.append("drop dates kept: %r" % (drop.get("args"),))
    dk = (drop or {}).get("khung")
    if isinstance(dk, dict) and "thoi_gian" in dk:
        problems.append("drop kept thoi_gian in frame")
    _case(name, problems)


MAY_VI = "m\u00e1y EOLE 1"
MAY = "EOLE 1"

# The pinned clock starts at 15:00; the ten cases below keep that mark.
_set_clock("15:00")

# (1-2) The two ticket phrases from PHIEU-THO-B98-HOILAI (GS E352): the LLM
# is right on both, the window is 08:00-10:00 today, dem_serial must not
# ask back.
_window_case("vi ticket 8h-10h",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h-10h h\u00f4m nay",
              _tg("8h-10h h\u00f4m nay", "8h", "10h"), MAY_VI, "08:00", "10:00")
_window_case("ko ticket 8si-10si",
              "\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \uc9c0\ub09c \uc2dc\ub9ac\uc5bc \uac1c\uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
              _tg("\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "8\uc2dc", "10\uc2dc"), MAY, "08:00", "10:00")

# (3-4) Controls that already passed on the base: the marks stand alone as
# tokens, so the drop never mistook them for fabricated spans.
_window_case("en separate 8:00-10:00",
              "How many serials passed machine EOLE 1 from 8:00 to 10:00 today",
              _tg("from 8:00 to 10:00 today", "8:00", "10:00"), "machine EOLE 1", "08:00", "10:00")
_window_case("vi separate 8 gio-10 gio",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
              _tg("t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8 gi\u1edd", "10 gi\u1edd"), MAY_VI, "08:00", "10:00")

# (5-6) Compact ranges: the start mark carries minutes and is glued to the
# end mark by one token.
_window_case("vi compact 8h30-10h",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h30-10h h\u00f4m nay",
              _tg("8h30-10h h\u00f4m nay", "8h30", "10h"), MAY_VI, "08:30", "10:00")
_window_case("ko compact 8si 30bun-10si",
              "\uc624\ub298 8\uc2dc 30\ubd84\ubd80\ud130 10\uc2dc\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \uc9c0\ub09c \uc2dc\ub9ac\uc5bc \uac1c\uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
              _tg("\uc624\ub298 8\uc2dc 30\ubd84\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "8\uc2dc 30\ubd84", "10\uc2dc"), MAY, "08:30", "10:00")

# (7) Start mark only: keep the old behaviour, window runs to now (15:00
# in this fixed clock).
_window_case("vi start only 8h to now",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay",
              _tg("t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay", "8h", "", ket_thuc="bay_gio"), MAY_VI, "08:00", "15:00")

# (8-9) The drop must let these through so the time engine itself asks
# back with its own reason, instead of the drop asking back khong_ro.
_engine_case("vi reversed 10h-8h",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 10h-8h h\u00f4m nay",
              _tg("10h-8h h\u00f4m nay", "10h", "8h"), MAY_VI, "khung_dao")
_engine_case("vi end hour 25h",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h-25h h\u00f4m nay",
              _tg("8h-25h h\u00f4m nay", "8h", "25h"), MAY_VI, "gio_la")

# (10) Fabricated end mark: '9h' is inside neither the question nor the
# stated frame text '8h-10h hom nay', so it still asks back with '9h'.
_ask_case("vi fabricated end 9h",
           "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h-10h h\u00f4m nay",
           _tg("8h-10h h\u00f4m nay", "8h", "9h"), MAY_VI, "9h")

# (11-17) At 00:30 VN the 08:00-10:00 window has not started yet: cases
# 1-6 ask back tuong_lai through both the rule path and the engine, and
# case 7 (start hour to now) keeps chua_vao_ca per GS E371 —
# kieu_thoi_gian.py:1160 is not touched, so the 32R R5 owner sentences
# keep the same reason.
_engine_case("00:30 vi ticket 8h-10h -> tuong_lai",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h-10h h\u00f4m nay",
              _tg("8h-10h h\u00f4m nay", "8h", "10h"), MAY_VI, "tuong_lai", now="00:30")
_engine_case("00:30 ko ticket 8si-10si -> tuong_lai",
              "\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \uc9c0\ub09c \uc2dc\ub9ac\uc5bc \uac1c\uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
              _tg("\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "8\uc2dc", "10\uc2dc"), MAY, "tuong_lai", now="00:30")
_engine_case("00:30 en separate 8:00-10:00 -> tuong_lai",
              "How many serials passed machine EOLE 1 from 8:00 to 10:00 today",
              _tg("from 8:00 to 10:00 today", "8:00", "10:00"), "machine EOLE 1", "tuong_lai", now="00:30")
_engine_case("00:30 vi separate 8 gio-10 gio -> tuong_lai",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
              _tg("t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8 gi\u1edd", "10 gi\u1edd"), MAY_VI, "tuong_lai", now="00:30")
_engine_case("00:30 vi compact 8h30-10h -> tuong_lai",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h30-10h h\u00f4m nay",
              _tg("8h30-10h h\u00f4m nay", "8h30", "10h"), MAY_VI, "tuong_lai", now="00:30")
_engine_case("00:30 ko compact 8si 30bun-10si -> tuong_lai",
              "\uc624\ub298 8\uc2dc 30\ubd84\ubd80\ud130 10\uc2dc\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \uc9c0\ub09c \uc2dc\ub9ac\uc5bc \uac1c\uc218\ub97c \uc138\uc5b4 \uc8fc\uc138\uc694",
              _tg("\uc624\ub298 8\uc2dc 30\ubd84\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "8\uc2dc 30\ubd84", "10\uc2dc"), MAY, "tuong_lai", now="00:30")
_engine_case("00:30 vi start only 8h to now -> chua_vao_ca",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay",
              _tg("t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay", "8h", "", ket_thuc="bay_gio"), MAY_VI, "chua_vao_ca", now="00:30")

# (18-19) At 09:00 the window is already running: the same window, and
# the start-only window ends at now.
_window_case("09:00 vi ticket 8h-10h",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h-10h h\u00f4m nay",
              _tg("8h-10h h\u00f4m nay", "8h", "10h"), MAY_VI, "08:00", "10:00", now="09:00")
_window_case("09:00 vi start only 8h to now",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay",
              _tg("t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay", "8h", "", ket_thuc="bay_gio"), MAY_VI, "08:00", "09:00", now="09:00")

# (20-21) At 23:30 the window is past: the same window, and the
# start-only window ends at now.
_window_case("23:30 vi ticket 8h-10h",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 8h-10h h\u00f4m nay",
              _tg("8h-10h h\u00f4m nay", "8h", "10h"), MAY_VI, "08:00", "10:00", now="23:30")
_window_case("23:30 vi start only 8h to now",
              "\u0110\u1ebfm s\u1ed1 serial qua m\u00e1y EOLE 1 t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay",
              _tg("t\u1eeb 8h \u0111\u1ebfn b\u00e2y gi\u1edd h\u00f4m nay", "8h", "", ket_thuc="bay_gio"), MAY_VI, "08:00", "23:30", now="23:30")

print(("DAT" if fails == 0 else "HONG") + " - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
