# -*- coding: utf-8 -*-
"""4.5 G3 — specific shift questions wired to their calendar frame.

Rows below are hand-written fixtures (factory/line/shift/start/end), not
copied from product tables. Expectations come from the design contract in
kem/thiet-ke-4.5.md: a resolved frame replaces the day period in the
query plan, an unresolved frame keeps the B70a block with a specific note,
and non-shift questions never touch the calendar loader.

Run: python tests/test_45_g3_shift_gate.py (from Backend). No Groq / MES / DB.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-g3", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokG3-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://g3:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402

fails = []
total = [0]


def check(name, cond):
    total[0] += 1
    if not cond:
        fails.append(name)
        print("SAI:", name)


def row(factory, line, date, shift, start, end, **kw):
    out = {"factory_code": factory, "line_id": line, "process_id": None, "date": date, "shift": shift,
           "fixed_start_at": start, "fixed_end_at": end, "fixed_is_valid": True, "is_valid": True,
           "excluded": False}
    out.update(kw)
    return out


DAY = "2026-10-29"
ROWS = [
    row("FAC01", "MO01", DAY, "D1", "2026-10-29 06:00", "2026-10-29 14:00"),
    row("FAC01", "MO01", DAY, "D2", "2026-10-29 14:00", "2026-10-29 22:00"),
    row("FAC01", "MO01", DAY, "N1", "2026-10-29 22:00", "2026-10-30 06:00"),
    row("DJVN1", "MO01", DAY, "N1", "2026-10-29 22:00", "2026-10-30 06:00"),
]
Q_NIGHT = "sản lượng ca đêm ngày 29/10/2026 line MO01"
PLAN = {"kind": "data", "args": {}}


def test_selector():
    check("S1 vi night", appmod.shift_selector_for_question(Q_NIGHT) == {"kind": "night"})
    check("S2 en night", appmod.shift_selector_for_question("night shift output of line MO01 on 29/10/2026") == {"kind": "night"})
    check("S3 ko night", appmod.shift_selector_for_question("어제 야간 MO01 생산량") == {"kind": "night"})
    check("S4 ordinal", appmod.shift_selector_for_question("sản lượng ca 2 ngày 29/10/2026 line MO01") == {"kind": "ordinal", "value": 2})
    check("S5 day", appmod.shift_selector_for_question("sản lượng ca ngày 29/10/2026 line MO01") == {"kind": "day"})
    check("S6 code", appmod.shift_selector_for_question("sản lượng ca A ngày 29/10/2026 line MO01") == {"kind": "code", "value": "A"})
    check("S7 this shift -> none", appmod.shift_selector_for_question("sản lượng ca này ngày 29/10/2026 line MO01") is None)
    check("S8 no shift -> none", appmod.shift_selector_for_question("sản lượng ngày 29/10/2026 line MO01") is None)
    check("S9 bad input -> none", appmod.shift_selector_for_question(None) is None and appmod.shift_selector_for_question(5) is None)


def test_resolve_ok_and_apply():
    seen = []

    def loader(factory, line, work_date):
        seen.append((factory, line, work_date))
        return ROWS

    res = appmod.resolve_shift_for_question(Q_NIGHT, tool_plan=dict(PLAN, args={}), saved_ctx={}, factory_code="TMS", rows_loader=loader)
    check("R1 status ok", res["status"] == "ok")
    check("R2 loader gets warehouse factory code", seen == [("FAC01", "MO01", DAY)])
    check("R3 night frame crosses midnight", res["frame"] == {"shift": "N1", "start": "2026-10-29T22:00:00", "end": "2026-10-30T06:00:00", "work_date": DAY})
    plan = {"kind": "data", "args": {}}
    check("R4 apply changes plan", appmod.apply_shift_frame_to_tool_plan(plan, res) is True)
    check("R5 plan dates cover frame dates only", (plan["args"]["from"], plan["args"]["to"]) == ("2026-10-29", "2026-10-30"))
    check("R6 plan carries exact timestamps", plan["shift_frame"]["start"] == "2026-10-29T22:00:00" and plan["shift_frame"]["end"] == "2026-10-30T06:00:00")
    check("R7 frame note vi", "ca N1" in appmod.shift_frame_note(res, "vi") and "22:00 29/10/2026" in appmod.shift_frame_note(res, "vi"))
    check("R8 frame note en", "shift N1" in appmod.shift_frame_note(res, "en"))
    check("R9 frame note ko", "N1" in appmod.shift_frame_note(res, "ko"))
    check("R10 ordinal 3 resolves to night frame (frames ordered by start)", appmod.resolve_shift_for_question("sản lượng ca 3 ngày 29/10/2026 line MO01", factory_code="TMS", rows_loader=lambda f, l, d: ROWS)["frame"]["shift"] == "N1")
    check("R10b ordinal 2 resolves to the 14:00 frame", appmod.resolve_shift_for_question("sản lượng ca 2 ngày 29/10/2026 line MO01", factory_code="TMS", rows_loader=lambda f, l, d: ROWS)["frame"]["shift"] == "D2")
    bad = {"kind": "data", "args": {}}
    check("R11 apply refuses non-ok", appmod.apply_shift_frame_to_tool_plan(bad, {"status": "no_calendar"}) is False and bad["args"] == {})

def test_unresolved():
    res = appmod.resolve_shift_for_question(Q_NIGHT, factory_code="TMS", rows_loader=lambda f, l, d: [])
    check("U1 empty calendar -> no_calendar", res["status"] == "no_calendar" and res["loader_used"] is True)
    check("U2 no-calendar note vi", "Không có lịch ca" in appmod.shift_frame_note(res, "vi") and "MO01" in appmod.shift_frame_note(res, "vi") and "29/10/2026" in appmod.shift_frame_note(res, "vi"))
    check("U3 no-calendar note en", "no shift calendar" in appmod.shift_frame_note(res, "en"))
    check("U4 no-calendar note ko", "교대 일정이 없어" in appmod.shift_frame_note(res, "ko"))
    check("U5 apply refuses no_calendar", appmod.apply_shift_frame_to_tool_plan({"kind": "data", "args": {}}, res) is False)
    day_rows = [r for r in ROWS if r["shift"] in ("D1", "D2")]
    res_day = appmod.resolve_shift_for_question("sản lượng ca ngày 29/10/2026 line MO01", factory_code="TMS", rows_loader=lambda f, l, d: day_rows)
    check("U6 two day frames -> ambiguous", res_day["status"] == "ambiguous")
    check("U7 ambiguous note vi", "mơ hồ" in appmod.shift_frame_note(res_day, "vi"))
    res_none = appmod.resolve_shift_for_question(Q_NIGHT, factory_code="TMS")
    check("U8 merged branch: G2 reader present but warehouse unreachable -> ambiguous, loader used", res_none["status"] == "ambiguous" and res_none["loader_used"] is True)
    check("U9 old gate still blocks without a loader", appmod._ly_do_chan_ca(Q_NIGHT, dict(PLAN, args={}), {}) == "ca_chua_tach")
    def boom(factory, line, work_date):
        raise RuntimeError("warehouse down")
    res_boom = appmod.resolve_shift_for_question(Q_NIGHT, factory_code="TMS", rows_loader=boom)
    check("U10 loader failure -> ambiguous, not no_calendar", res_boom["status"] == "ambiguous" and res_boom["loader_used"] is True)


def test_never_touches_loader():
    calls = []
    loader = lambda f, l, d: calls.append((f, l, d)) or ROWS
    check("N1 non-shift -> not_applicable", appmod.resolve_shift_for_question("sản lượng ngày 29/10/2026 line MO01", factory_code="TMS", rows_loader=loader)["status"] == "not_applicable")
    check("N2 split-by-shift -> not_applicable", appmod.resolve_shift_for_question("sản lượng theo ca tháng 9 line MO01", factory_code="TMS", rows_loader=loader)["status"] == "not_applicable")
    check("N3 multi-day period -> ambiguous without loader", appmod.resolve_shift_for_question("sản lượng ca đêm từ 29/10/2026 đến 30/10/2026 line MO01", factory_code="TMS", rows_loader=loader)["status"] == "ambiguous")
    check("N4 no loader call at all", calls == [])
    check("N5 trace question keeps old gate pass", appmod._ly_do_chan_ca("lô LOT9 chạy máy nào, ca nào?", {"kind": "data", "args": {}}, {}) is None)
    check("N6 factory from saved context", appmod.resolve_shift_for_question(Q_NIGHT, saved_ctx={"factory_code": "TMS"}, rows_loader=lambda f, l, d: ROWS)["status"] == "ok")


def test_night_morning_rule_and_mutation():
    from datetime import timedelta
    from app.planner import time_expressions as te
    today = te.today_vn()
    yesterday = (today - timedelta(days=1)).isoformat()
    rows = [row("FAC01", "MO01", yesterday, "N1", yesterday + " 22:00", today.isoformat() + " 06:00")]
    res = appmod.resolve_shift_for_question("sản lượng ca đêm sáng nay line MO01", factory_code="TMS", rows_loader=lambda f, l, d: rows)
    check("M1 night named in the morning belongs to yesterday workday", res["work_date"] == yesterday and res["status"] == "ok")
    real_loader = appmod.load_shift_calendar_rows
    try:
        appmod.load_shift_calendar_rows = lambda f, l, d: []
        check("M2 default loader is consulted when G2 lands", appmod.resolve_shift_for_question(Q_NIGHT, factory_code="TMS")["status"] == "no_calendar")
    finally:
        appmod.load_shift_calendar_rows = real_loader
    mutated = appmod.resolve_shift_for_question
    try:
        appmod.resolve_shift_for_question = lambda *a, **k: {"status": "ok"}
        check("M3 mutation: empty resolution must not pass", appmod.apply_shift_frame_to_tool_plan({"kind": "data", "args": {}}, {"status": "ok"}) is False)
    finally:
        appmod.resolve_shift_for_question = mutated


test_selector()
test_resolve_ok_and_apply()
test_unresolved()
test_never_touches_loader()
test_night_morning_rule_and_mutation()
print("DAT — 0 loi / %d/%d ca dung" % (total[0], total[0]) if not fails else "CO LOI — %d loi / %d/%d ca dung: %s" % (len(fails), total[0] - len(fails), total[0], fails))
sys.exit(1 if fails else 0)
