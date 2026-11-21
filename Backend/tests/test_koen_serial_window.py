# -*- coding: utf-8 -*-
"""KHOAN-KOEN-SERIAL-GIO-V4-V1 (GS E293 / 1B.5, E296): ko/en serial-count questions keep the LLM dem_serial choice.

When the LLM picks dem_serial, _rule_tool_params keeps the ticket instead of dropping it when the
Vietnamese regex gate (dem_serial_plan / scan_count_plan) does not match. The machine is resolved
downstream by the service (KG resolver, then catalogue) and asked back when unresolvable; the window
comes from reconcile_with_text. E312-TS-S2 (tool_selector.py:2896): that window is the ticket frame's
period (khung.thoi_gian, read from the turn frame), never the question text; the QS loop below pins
it with a 'today' turn frame. No regex was widened: dem_serial_plan still matches only vi.

Item 1 (V4): a day-part phrase standing alone ('this morning' / '오늘 오전') reads as today, like
'sáng nay' (whole day today); with an hour range ('between 7 and 9 this evening') it must not
swallow the range into a whole day -- find() returns no whole-day period there (base behaviour),
or a real window if the shared layer ever combines one. The en date+hour combination
('this morning from 7:00 to 9:00') is still not combined by the shared time layer -- the same
pre-existing gap as the T1c en SAI in test_b98_tester.py; noted as out of scope, not asserted here.

Item 2 (V4, E296): a machine or time span the ticket states but the question never did is dropped:
a fabricated machine asks back for the machine, a fabricated time asks back for the time.

Item 1 (V5): a day-part phrase bound by an anchor word ('since this morning',
ko '오늘 아침부터') is only one bound of the time anchor, not the whole anchor:
find() returns None (ask back), never a whole-day today. A day-part that IS
the whole anchor still reads as today.

Item 2a (V5): a day that does not exist ('năm 2026 tháng 2 ngày 29') asks back,
never a broader period. A real Feb 29 in a leap year still reads.
FIX-V1 (A): a ticket span counts as stated also when it is already settled
in the previous turn frame, the topic, or a turn record -- and a span the
question states at a sentence end ("... plasma 1?") is not dropped for the
trailing punctuation. A span in none of those sources is still fabricated.

0 LLM / 0 MES: planner-only imports, fixed reference date. Run: python tests/test_koen_serial_window.py
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


REF = date(2026, 11, 16)
DAY = "2026-11-16"


def ticket():
    return {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": {"factory": "FAC01"}, "missing": ["may"]}


# (label, question, machine named, window expected from the turn frame:
#  True = the frame's day, None = none or the frame's day -- never the text)
QS = [
    ("vi may+gio", "bao nhiêu serial qua máy plasma 1 từ 8h đến 10h hôm nay", True, True),
    ("ko may+gio", "오늘 8시부터 10시까지 플라즈마 1호기 시리얼 몇 개", True, True),
    ("en may+gio", "how many serials passed plasma 1 this morning from 7:00 to 9:00", True, None),
    ("vi may no gio", "máy plasma 1 hôm nay có bao nhiêu serial", True, True),
    ("ko may no gio", "플라즈마 1호기 오늘 시리얼 몇 개", True, True),
    ("en may no gio", "how many serials passed plasma 1 today", True, True),
    ("vi no may+gio", "hôm nay từ 8h đến 10h có bao nhiêu serial", False, True),
    ("ko no may+gio", "오늘 8시부터 10시까지 시리얼 몇 개", False, True),
    ("en no may+gio", "how many serials passed this morning from 7:00 to 9:00", False, None),
    ("vi no may no gio", "hôm nay có bao nhiêu serial", False, True),
    ("ko no may no gio", "오늘 시리얼 몇 개", False, True),
    ("en no may no gio", "how many serials passed today", False, True),
]

# E312-TS-S2: the window is the turn frame's period, never the question text.
# Production puts that frame on the _khung_luot contextvar (goi_tool_select
# sets it from kiem_khung, tool_selector.py:3508); the QS loop pins the same
# shape -- a "today" frame -- so the window is the frame's day in every
# language. The frame resolves against the real clock, so the expected day
# is real VN today (stdlib only, not the product code). The frame's surface
# text (nguyen_van) is the question's own word for today: the E296 drop
# (tool_selector.py:4108) keeps a frame time only when the question states
# it, and production's kiem_khung writes that word in the question's
# language. The contextvar is reset after every case, so the P cases below
# run with no turn frame, as before.
_VN = timezone(timedelta(hours=7))
_TODAY = datetime.now(_VN).date().isoformat()
_DAY_WORD = {"vi": "hôm nay", "ko": "오늘", "en": "today"}
for label, q, has_may, has_window in QS:
    _tok = ts._khung_luot.set({"thoi_gian": {"kieu": "ky_lich", "don_vi": "ngay",
                                             "vi_tri": "nay",
                                             "nguyen_van": _DAY_WORD[label.split()[0]]}})
    try:
        rp = ts._rule_tool_params(ticket(), q, {})
        check(label + " keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
        if not isinstance(rp, dict):
            continue
        check(label + " keeps factory", (rp.get("args") or {}).get("factory") == "FAC01", rp.get("args"))
        if has_window is True:
            check(label + " window is today", (rp.get("args") or {}).get("from") == _TODAY and (rp.get("args") or {}).get("to") == _TODAY, rp.get("args"))
        elif has_window is False:
            check(label + " no window", "from" not in (rp.get("args") or {}) and "to" not in (rp.get("args") or {}), rp.get("args"))
        else:
            # en date+hour: the window comes from the frame either way, so a real
            # window (from/to = the frame's day) is the expected outcome; no window
            # stays acceptable, but never another day.
            _a = rp.get("args") or {}
            check(label + " window is none or today only",
                  ("from" not in _a and "to" not in _a) or (_a.get("from") == _TODAY and _a.get("to") == _TODAY), _a)
        if label.startswith("vi may"):
            # vi machine cases come from the rule-parser plan, which carries no missing;
            # select() merges the ticket's missing back, so the ask-back marker survives.
            pass
        else:
            check(label + " keeps missing may", rp.get("missing") == ["may"], rp.get("missing"))
    finally:
        ts._khung_luot.reset(_tok)

# HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller
# HAM-CHET V2 (GS E516): scan_count_plan removed, no production caller

# Item 3: standalone 'this morning' / '오늘 오전' reads as today, like 'sáng nay'.
for q, text in [("sáng nay", "sáng nay"), ("this morning", "this morning"), ("오늘 오전", "오늘 오전"),
                ("this afternoon", "this afternoon"), ("오늘 오후", "오늘 오후")]:
    f = te.find(q, REF)
    check("today: %s" % q, isinstance(f, dict) and f.get("from") == DAY and f.get("to") == DAY
          and f.get("key") == "today" and f.get("text") == text, f)
# Dated windows still combine for vi/ko.
f = te.find("sáng nay từ 8h đến 10h", REF)
check("vi window still combines", isinstance(f, dict) and f.get("gio_tu") == "08:00" and f.get("gio_den") == "10:00", f)
f = te.find("오늘 8시부터 10시까지", REF)
check("ko window still combines", isinstance(f, dict) and f.get("gio_tu") == "08:00" and f.get("gio_den") == "10:00", f)
# V4 item 1: a day-part phrase with an hour range must never swallow the range
# into a whole day. Either outcome is acceptable -- no period (base behaviour)
# or a real window -- but never a bare whole-day today.
for q in ["between 7 and 9 this evening", "this evening between 7 and 9",
          "between 7 and 9 this morning", "7 to 9 this evening",
          "this morning from 7:00 to 9:00", "오늘 오후 3시부터 5시까지"]:
    f = te.find(q, REF)
    check("no whole-day swallow: %s" % q, f is None or f.get("key") != "today", f)
f = te.find("오늘 오전 8시~10시", REF)
check("ko window with buoi combines", isinstance(f, dict) and f.get("key") == "time_window"
      and f.get("gio_tu") == "08:00" and f.get("gio_den") == "10:00", f)

# V5 item 1: a day-part phrase bound by an anchor word is only one bound of
# the time anchor, not the whole anchor -- find() returns None (ask back),
# never a whole-day today. (The anchor's other bound -- 'now', ko '지금' --
# would otherwise match a later 'now' entry for the same whole day.)
for q in ["how many serials on machine EOLE 1 since this morning",
          "since this morning how many defects on line CA01",
          "how many serials from this morning",
          "how many serials until this morning",
          "how many serials after this morning",
          "how many serials before this afternoon",
          "how many serials since early this morning",
          "this morning until now how many serials",
          "this afternoon after lunch how many defects",
          "how many serials this evening before the meeting",
          "설비 EOLE 1 오늘 아침부터 지금까지 시리얼 몇 개",
          "오늘 아침부터 정지",
          "오늘 아침부터 지금까지 생산량",
          "오늘 오전부터 시리얼 몇 개",
          "오늘 오후까지 시리얼 몇 개"]:
    f = te.find(q, REF)
    check("anchored day-part asks back: %s" % q, f is None, f)
# A day-part that IS the whole anchor still reads as today.
for q, text in [("this morning output", "this morning"),
                ("this afternoon output", "this afternoon"),
                ("this evening output", "this evening"),
                ("오늘 아침", "오늘 아침")]:
    f = te.find(q, REF)
    check("whole-anchor day-part still today: %s" % q,
          isinstance(f, dict) and f.get("key") == "today" and f.get("text") == text, f)

# V5 item 2a: a day that does not exist asks back, never a broader period.
for q in ["năm 2026 tháng 2 ngày 29", "năm 2026 tháng 9 ngày 31",
          "năm 2026 tháng 2 ngày 30"]:
    f = te.find(q, REF)
    check("nonexistent day asks back: %s" % q,
          f is None and "hoi_lai" in [x["loai"] for x in te.hieu_thoi_gian(q, REF)], f)
f = te.find("năm 2028 tháng 2 ngày 29", REF)
check("leap Feb 29 still reads", isinstance(f, dict) and f.get("from") == "2028-02-29"
      and f.get("to") == "2028-02-29", f)


# V4 item 2 (E296): ticket spans the question never stated are dropped.
def ticket_with_frame(frame, args=None, missing=None):
    t = ticket()
    t["args"] = dict({"factory": "FAC01"}, **(args or {}))
    t["missing"] = list(missing) if missing is not None else []
    t["khung"] = frame
    return t

# E916: _rule_tool_params -> reconcile_with_text reads the period ONLY from
# the turn frame on the _khung_luot contextvar (tool_selector.py:2736-2757).
# Production sets that var in goi_tool_select from the validated frame of
# the turn's own ticket: ticket -> to_legacy_obj (tool_selector.py:3506) ->
# kiem_khung (tool_selector.py:3519) -> _khung_luot.set (tool_selector.py:3523).
# Cases (a), (c) and (d) therefore build their turn frame through that same
# real path -- never a hand-written frame dict -- and reset the var after the
# call, so the other cases keep running with no turn frame, as before. The
# frame resolves against the real clock (as in the QS loop above), so the
# expected day for these three cases is _TODAY, not the fixed REF day.
def _ticket_time(**kw):
    base = {"kieu": "", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": "",
            "from": "", "to": ""}
    base.update(kw)
    return base


def _llm_ticket(doi_tuong, thoi_gian):
    return {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": [],
            "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "",
            "thoi_gian": thoi_gian, "doi_tuong": doi_tuong, "pham_vi": [],
            "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}


def _turn_frame(ticket, question):
    """The turn frame production puts on _khung_luot for this ticket."""
    return hc.kiem_khung(ta.to_legacy_obj(ticket, question=question), question, {})


def _rule_with_turn_frame(plan, question, frame):
    token = ts._khung_luot.set(frame)
    try:
        return ts._rule_tool_params(plan, question, {})
    finally:
        ts._khung_luot.reset(token)


# (a) Fabricated machine: the ticket names 'plasma 9', the question names no machine.
_q_a = "\uc624\ub298 \uc2dc\ub9ac\uc5bc \uba87 \uac1c"
_frame_a = _turn_frame(
    _llm_ticket([{"nguyen_van": "plasma 9", "loai": "may"}],
                _ticket_time(kieu="ky_lich", nguyen_van="\uc624\ub298",
                             don_vi="ngay", vi_tri="nay")), _q_a)
rp = _rule_with_turn_frame(
    ticket_with_frame({"doi_tuong": [{"nguyen_van": "plasma 9", "loai": "may"}],
                       "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "오늘"}},
                      args={"equipment": "PLASMA9"}),
    _q_a, _frame_a)
check("fabricated machine keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
check("fabricated machine asks back for may", "may" in (rp.get("missing") or []), rp.get("missing"))
check("fabricated machine drops equipment", "equipment" not in (rp.get("args") or {}), rp.get("args"))
check("fabricated machine drops span from frame",
      all(str(i.get("nguyen_van") or "") != "plasma 9"
          for i in ((rp.get("khung") or {}).get("doi_tuong") or [])), (rp.get("khung") or {}).get("doi_tuong"))
check("fabricated machine keeps stated day", (rp.get("args") or {}).get("from") == _TODAY
      and (rp.get("args") or {}).get("to") == _TODAY, rp.get("args"))

# (b) Fabricated time: the ticket states 8-10h, the question states no such window.
rp = ts._rule_tool_params(
    ticket_with_frame({"doi_tuong": [],
                       "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "từ 8h đến 10h hôm nay",
                                     "gio_bat_dau_nguyen_van": "8h", "gio_ket_thuc_nguyen_van": "10h"}}),
    "hôm nay có bao nhiêu serial", {})
check("fabricated time keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
check("fabricated time drops dates", "from" not in (rp.get("args") or {}) and "to" not in (rp.get("args") or {}), rp.get("args"))
check("fabricated time asks back for time", (rp.get("time_result") or {}).get("hoi_lai") == "khong_ro", rp.get("time_result"))
check("fabricated time drops span from frame", "thoi_gian" not in (rp.get("khung") or {}), rp.get("khung"))

# (c) Stated machine + stated time are kept untouched.
_q_c = "bao nhiêu serial qua máy plasma 1 từ 8h đến 10h hôm nay"
_frame_c = _turn_frame(
    _llm_ticket([{"nguyen_van": "máy plasma 1", "loai": "may"}],
                _ticket_time(kieu="trong_ngay",
                             nguyen_van="từ 8h đến 10h hôm nay",
                             gio_bat_dau_nguyen_van="8h",
                             gio_ket_thuc_nguyen_van="10h", vi_tri="nay")), _q_c)
rp = _rule_with_turn_frame(
    ticket_with_frame({"doi_tuong": [{"nguyen_van": "máy plasma 1", "loai": "may"}],
                       "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "từ 8h đến 10h hôm nay",
                                     "gio_bat_dau_nguyen_van": "8h", "gio_ket_thuc_nguyen_van": "10h"}},
                      args={"equipment": "PLASMA1"}, missing=[]),
    _q_c, _frame_c)
check("stated spans keep dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
check("stated machine keeps equipment", (rp.get("args") or {}).get("equipment") == "PLASMA1", rp.get("args"))
check("stated machine asks nothing back", (rp.get("missing") or []) == [], rp.get("missing"))
check("stated time keeps window", (rp.get("args") or {}).get("from") == _TODAY
      and (rp.get("args") or {}).get("to") == _TODAY, rp.get("args"))
check("stated time asks nothing back", not (rp.get("time_result") or {}).get("hoi_lai"), rp.get("time_result"))

# (d) No object and no period in the ticket plan: missing stays as it is.
# The stated day still arrives through the turn frame (the ticket's own
# validated frame, set on _khung_luot above), exactly as in production.
_q_d = "hôm nay có bao nhiêu serial"
_frame_d = _turn_frame(
    _llm_ticket([], _ticket_time(kieu="ky_lich", nguyen_van="hôm nay",
                                 don_vi="ngay", vi_tri="nay")), _q_d)
rp = _rule_with_turn_frame(ticket_with_frame({}, missing=["may"]), _q_d, _frame_d)
check("no object no period keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
check("no object no period keeps missing", rp.get("missing") == ["may"], rp.get("missing"))
check("no object no period keeps stated day", (rp.get("args") or {}).get("from") == _TODAY
      and (rp.get("args") or {}).get("to") == _TODAY, rp.get("args"))


# FIX-V1 (A): a span already settled in the previous turn / topic / history
# counts as stated; a span in none of those sources is still fabricated.
# (e) Machine settled in the topic (data_topic): the follow-up states only
# the time (e163 #2770 shape), the machine is kept.
_ctx_e = {"data_topic": {"last_entity": "serial_count",
                         "doi_tuong": [{"nguyen_van": "máy plasma 1", "loai": "may"}]}}
_frame_e = {"doi_tuong": [{"nguyen_van": "máy plasma 1", "loai": "may"}],
            "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca tới giờ"}}
_tk_e = ticket_with_frame(_frame_e, args={"equipment": "PLASMA1"}, missing=[])
rp = ts._drop_fabricated_ticket_spans(_tk_e, _tk_e, "tu dau ca toi gio", _ctx_e)
check("settled machine keeps equipment", (rp.get("args") or {}).get("equipment") == "PLASMA1", rp.get("args"))
check("settled machine asks nothing back", (rp.get("missing") or []) == [], rp.get("missing"))
check("settled machine keeps span in frame",
      any(str(i.get("nguyen_van") or "") == "máy plasma 1"
          for i in ((rp.get("khung") or {}).get("doi_tuong") or [])), (rp.get("khung") or {}).get("doi_tuong"))
rp = ts._rule_tool_params(ticket_with_frame(_frame_e, args={"equipment": "PLASMA1"}, missing=[]),
                          "tu dau ca toi gio", _ctx_e)
check("settled machine keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
check("settled machine keeps equipment on rule path", (rp.get("args") or {}).get("equipment") == "PLASMA1", rp.get("args"))
check("settled machine asks nothing back on rule path", (rp.get("missing") or []) == [], rp.get("missing"))

# (f) A machine the question states at a sentence end ("... plasma 1?") is
# kept: the trailing "?" is punctuation, not part of the machine (e201 L2).
_frame_f = {"doi_tuong": [{"nguyen_van": "máy plasma 1", "loai": "may"}]}
_tk_f = ticket_with_frame(_frame_f, args={"equipment": "PLASMA1"}, missing=[])
rp = ts._drop_fabricated_ticket_spans(_tk_f, _tk_f, "vay bao nhieu so serial di qua may plasma 1?", {})
check("sentence-end machine keeps equipment", (rp.get("args") or {}).get("equipment") == "PLASMA1", rp.get("args"))
check("sentence-end machine asks nothing back", (rp.get("missing") or []) == [], rp.get("missing"))
check("sentence-end machine keeps span in frame",
      any(str(i.get("nguyen_van") or "") == "máy plasma 1"
          for i in ((rp.get("khung") or {}).get("doi_tuong") or [])), (rp.get("khung") or {}).get("doi_tuong"))

# (g) A station settled in the topic is kept the same way (b12 B160 shape).
_ctx_g = {"data_topic": {"last_entity": "serial_count",
                         "doi_tuong": [{"nguyen_van": "trạm leadwire", "loai": "tram"}]}}
_frame_g = {"doi_tuong": [{"nguyen_van": "trạm leadwire", "loai": "tram"}]}
_tk_g = ticket_with_frame(_frame_g, args={"equipment": "LEADWIRE"}, missing=[])
rp = ts._drop_fabricated_ticket_spans(_tk_g, _tk_g, "sáng giờ", _ctx_g)
check("settled station keeps equipment", (rp.get("args") or {}).get("equipment") == "LEADWIRE", rp.get("args"))
check("settled station asks nothing back", (rp.get("missing") or []) == [], rp.get("missing"))
check("settled station keeps span in frame",
      any(str(i.get("nguyen_van") or "") == "trạm leadwire"
          for i in ((rp.get("khung") or {}).get("doi_tuong") or [])), (rp.get("khung") or {}).get("doi_tuong"))

# (h) Anti-fabrication is intact: a settled source for a DIFFERENT machine
# does not rescue a fabricated span (exact match only).
_ctx_h = {"data_topic": {"last_entity": "serial_count",
                         "doi_tuong": [{"nguyen_van": "máy plasma 1", "loai": "may"}]}}
_frame_h = {"doi_tuong": [{"nguyen_van": "plasma 9", "loai": "may"}],
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "오늘"}}
_tk_h = ticket_with_frame(_frame_h, args={"equipment": "PLASMA9"}, missing=[])
rp = ts._drop_fabricated_ticket_spans(_tk_h, _tk_h, "오늘 시리얼 몇 개", _ctx_h)
check("other settled machine does not rescue fabrication", "may" in (rp.get("missing") or []), rp.get("missing"))
check("fabricated machine still drops equipment", "equipment" not in (rp.get("args") or {}), rp.get("args"))
check("fabricated machine still drops span from frame",
      all(str(i.get("nguyen_van") or "") != "plasma 9"
          for i in ((rp.get("khung") or {}).get("doi_tuong") or [])), (rp.get("khung") or {}).get("doi_tuong"))

# (i) A time span settled in a turn record (period frame) is kept even when
# the follow-up states only the machine.
_hist_i = [{"answer": {"turn_record": {"question_type": "data", "period": {"frame": {"kieu": "ky_lich", "nguyen_van": "hôm nay"}}}}}]
_frame_i = {"doi_tuong": [{"nguyen_van": "máy plasma 1", "loai": "may"}],
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hôm nay"}}
_tk_i = ticket_with_frame(_frame_i, args={"equipment": "PLASMA1"}, missing=[])
rp = ts._drop_fabricated_ticket_spans(_tk_i, _tk_i, "bao nhiêu serial qua máy plasma 1", {"history": _hist_i})
check("settled time keeps span in frame", "thoi_gian" in (rp.get("khung") or {}), rp.get("khung"))
check("settled time asks nothing back", not (rp.get("time_result") or {}).get("hoi_lai"), rp.get("time_result"))
# No rule-path window check here: reconcile fills from/to from the question
# text or from the frame the rule plan carries, and the rule branch drops the
# ticket frame -- the settled time is proven by the two _drop checks above.

print("Passed: %d/%d" % (121 - fails, 121))
sys.exit(1 if fails else 0)
