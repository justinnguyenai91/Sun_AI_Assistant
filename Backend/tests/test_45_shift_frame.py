# -*- coding: utf-8 -*-
"""4.5 acceptance (lead package G1) — shift frame resolution from the registered calendar.

Expectations are hand-written from docs/kho-du-lieu-MES.md H59/H69/M6 and BACKLOG B70,
not copied from product code: a workday is 06:00 -> 06:00, a shift frame is built from
the calendar segments of that line/factory/workday, a night shift may cross midnight,
a line without a calendar yields no frame (never a whole-day frame), and rows of the
other factory (same line id) never match.

Run: python tests/test_45_shift_frame.py (from Backend). No network, no DB.
"""
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import dau_hieu_ca, shift_frame  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, cond):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name)


def row(shift, start, end, **kw):
    base = {"factory_code": "FAC01", "line_id": 7, "process_id": 70,
            "date": "2026-10-29", "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}
    base.update(kw)
    return base


# Three-shift calendar for workday 2026-10-29 (segments split around breaks).
CAL3 = [
    row("D001001", "2026-10-29 06:00", "2026-10-29 10:00"),
    row("D001001", "2026-10-29 10:30", "2026-10-29 14:00"),
    row("D001002", "2026-10-29 14:00", "2026-10-29 22:00"),
    row("D001003", "2026-10-29 22:00", "2026-10-30 02:00"),
    row("D001003", "2026-10-30 02:30", "2026-10-30 06:00"),
]
# Two-shift calendar: one day shift, one night shift.
CAL2 = [
    row("D001001", "2026-10-29 06:00", "2026-10-29 18:00"),
    row("D001003", "2026-10-29 18:00", "2026-10-30 06:00"),
]

f = shift_frame.resolve_shift_frame(CAL3, work_date="2026-10-29", selector={"kind": "code", "value": "D001001"}, factory_code="FAC01", line_id=7)
check("code frame merges segments around the break", f["status"] == "ok" and f["start"] == datetime(2026, 10, 29, 6, 0) and f["end"] == datetime(2026, 10, 29, 14, 0))
f = shift_frame.resolve_shift_frame(CAL3, work_date="2026-10-29", selector={"kind": "ordinal", "value": 3}, factory_code="FAC01", line_id=7)
check("ordinal 3 is the night shift crossing midnight", f["status"] == "ok" and f["shift"] == "D001003" and f["start"] == datetime(2026, 10, 29, 22, 0) and f["end"] == datetime(2026, 10, 30, 6, 0))
f = shift_frame.resolve_shift_frame(CAL3, work_date="2026-10-29", selector={"kind": "ordinal", "value": 2}, factory_code="FAC01", line_id=7)
check("ordinal 2 frame", f["status"] == "ok" and f["start"] == datetime(2026, 10, 29, 14, 0) and f["end"] == datetime(2026, 10, 29, 22, 0))
f = shift_frame.resolve_shift_frame(CAL2, work_date="2026-10-29", selector={"kind": "night"}, factory_code="FAC01", line_id=7)
check("night on a two-shift calendar", f["status"] == "ok" and f["shift"] == "D001003" and f["end"] == datetime(2026, 10, 30, 6, 0))
f = shift_frame.resolve_shift_frame(CAL2, work_date="2026-10-29", selector={"kind": "day"}, factory_code="FAC01", line_id=7)
check("day on a two-shift calendar", f["status"] == "ok" and f["shift"] == "D001001")
f = shift_frame.resolve_shift_frame(CAL3, work_date="2026-10-29", selector={"kind": "day"}, factory_code="FAC01", line_id=7)
check("day is ambiguous on a three-shift calendar (ask again, never guess)", f["status"] == "ambiguous")

f = shift_frame.resolve_shift_frame([], work_date="2026-10-29", selector={"kind": "night"}, factory_code="FAC01", line_id=7)
check("no calendar rows -> no_calendar, never a whole-day frame", f["status"] == "no_calendar" and f["start"] is None)
f = shift_frame.resolve_shift_frame(CAL3, work_date="2026-10-28", selector={"kind": "night"}, factory_code="FAC01", line_id=7)
check("calendar of another workday -> no_calendar", f["status"] == "no_calendar")
other_factory = [dict(r, factory_code="DJVN1") for r in CAL3]
f = shift_frame.resolve_shift_frame(other_factory, work_date="2026-10-29", selector={"kind": "night"}, factory_code="FAC01", line_id=7)
check("same line id at the other factory -> no_calendar for FAC01", f["status"] == "no_calendar")
f = shift_frame.resolve_shift_frame(other_factory, work_date="2026-10-29", selector={"kind": "night"}, factory_code="DJVN1", line_id=7)
check("the other factory resolves its own calendar", f["status"] == "ok" and f["shift"] == "D001003")
excluded_night = [dict(r, excluded=True) if r["shift"] == "D001003" else r for r in CAL3]
f = shift_frame.resolve_shift_frame(excluded_night, work_date="2026-10-29", selector={"kind": "night"}, factory_code="FAC01", line_id=7)
check("excluded segments do not build a frame", f["status"] == "no_calendar")
invalid_day = [dict(r, fixed_is_valid=False) if r["shift"] == "D001001" else r for r in CAL2]
f = shift_frame.resolve_shift_frame(invalid_day, work_date="2026-10-29", selector={"kind": "day"}, factory_code="FAC01", line_id=7)
check("invalid segments still build a frame (owner law 31/10: only excluded segments leave the calendar)",
      f["status"] == "ok" and f["shift"] == "D001001" and f["start"] == datetime(2026, 10, 29, 6, 0) and f["end"] == datetime(2026, 10, 29, 18, 0))
# SP 02/11 21:0x, docs/kho-du-lieu-MES.md H59 'Nhieu line' line 141
# ('line ca 05:00 tinh tu 05:00'), GS E728/E729: the shift belongs to
# its registered day, and the safety window is [00:00 D, 06:00 D+1),
# so a frame of D starting 05:00 is valid at its real start. End 13:00:
# the only frame, no later shift, next day not loaded, so
# _counting_bounds keeps its own segment end.
early = [row("D001001", "2026-10-29 05:00", "2026-10-29 13:00")]
f = shift_frame.resolve_shift_frame(early, work_date="2026-10-29", selector={"kind": "code", "value": "D001001"}, factory_code="FAC01", line_id=7)
check("frame starting 05:00 is ok at its real start 05:00, ends 13:00",
      f["status"] == "ok" and f["shift"] == "D001001" and f["start"] == datetime(2026, 10, 29, 5, 0) and f["end"] == datetime(2026, 10, 29, 13, 0))
f = shift_frame.resolve_shift_frame(CAL3, work_date="2026-10-29", selector={"kind": "ordinal", "value": 4}, factory_code="FAC01", line_id=7)
check("ordinal beyond the calendar -> no_calendar", f["status"] == "no_calendar")

# Shift detection in the three languages stays with the existing B70a layer.
for text in ("san luong ca dem hom qua", "output of the night shift yesterday", "어제 야간 생산량"):
    check("shift question detected: " + text, dau_hieu_ca.loai_ca(text) == dau_hieu_ca.CA_CU_THE)
check("trace question is not a shift split", dau_hieu_ca.hoi_ca_truy_vet("lo LOT9 chay may nao, ca nao?"))
check("plain question has no shift", dau_hieu_ca.loai_ca("san luong line MO01 hom qua") is None)

print(("CO LOI — %d loi / %d/%d ca dung" % (len(FAILS), COUNT[0] - len(FAILS), COUNT[0])) if FAILS else ("DAT — 0 loi / %d/%d ca dung" % (COUNT[0], COUNT[0])))
sys.exit(1 if FAILS else 0)

