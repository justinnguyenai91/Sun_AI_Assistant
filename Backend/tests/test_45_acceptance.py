# -*- coding: utf-8 -*-
"""4.5 ACCEPTANCE (independent, lane M3, MUSE-45-ACC) — design 4.5 section 1 invariants.

Written independently of the G1 suite (tests/test_45_shift_frame.py): different hand-made
calendars, different workday, different shift codes and hours. Every expectation is
written by hand from docs/kho-du-lieu-MES.md H59/H69/M6 and BACKLOG B70 (via
kem/thiet-ke-4.5.md section 1):
  - a workday runs 06:00 -> 06:00; a night shift crossing midnight belongs to the
    workday that starts at 06:00 that day, so \"night shift this morning\" is the night
    shift of YESTERDAY's workday (H69);
  - a specific-shift question is answered only inside the shift frame taken from the
    registered calendar of that line/factory/workday — never with whole-day numbers;
  - no calendar / no matching shift -> status no_calendar, no frame (the caller must
    say there is no shift calendar, never fall back to the whole day);
  - a vague shift (\"day shift\" on a three-shift calendar) -> ambiguous (ask again);
  - factory is part of the key: FAC01 and DJVN1 may share a line id;
  - questions without a shift are not shift questions; trace questions (\"lot ...,
    which shift?\") are not blocked as shift splits; comparison questions are.
Language coverage: every detection invariant has positive and negative cases in each
of vi / en / ko. Frame expectations pair each language's specific-shift phrase with
the hand-written selector that phrase denotes; expectations are never derived by
calling the code under test.

MUTATIONS FOR THE GRADER (at least 2 of the first 3 must turn this suite red):
  1. resolve_shift_frame drops the factory filter.
  2. resolve_shift_frame drops the frame filter and returns the whole workday
     (06:00 -> next 06:00) instead of the shift frame.
  3. the no_calendar block is removed (empty / unmatched calendar falls back to a
     whole-day or ok frame instead of status no_calendar with no frame).
  4. the line/process filter is dropped (decoy rows of another line merge in).
  5. excluded / invalid calendar rows are treated as usable.

Run (from Backend): python tests/test_45_acceptance.py — synchronous, no DB, no network.
"""
import ast
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import day_start  # noqa: E402
from app.planner import dau_hieu_ca, shift_frame  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, cond):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name)


def row(shift, start, end, **kw):
    base = {"factory_code": "FAC01", "line_id": 12, "process_id": 120,
            "date": "2026-11-03", "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": False}
    base.update(kw)
    return base


def resolve(rows, selector, **kw):
    args = {"work_date": "2026-11-03", "selector": selector,
            "factory_code": "FAC01", "line_id": 12}
    args.update(kw)
    return shift_frame.resolve_shift_frame(rows, **args)


# Hand-made three-shift calendar, workday 2026-11-03, FAC01 line 12.
# A1 is split around a break; A3 (night) crosses midnight.
CAL_A = [
    row("A1", "2026-11-03 06:00", "2026-11-03 10:00"),
    row("A1", "2026-11-03 10:15", "2026-11-03 14:30"),
    row("A2", "2026-11-03 14:30", "2026-11-03 22:30"),
    row("A3", "2026-11-03 22:30", "2026-11-04 02:00"),
    row("A3", "2026-11-04 02:15", "2026-11-04 06:00"),
]
# Hand-made two-shift calendar of the OTHER factory, same line id 12, other hours.
CAL_B = [
    row("B1", "2026-11-03 07:00", "2026-11-03 19:00", factory_code="DJVN1"),
    row("B2", "2026-11-03 19:00", "2026-11-04 05:30", factory_code="DJVN1"),
]
# ---- Invariant: a specific shift resolves to exactly its calendar frame ----
f = resolve(CAL_A, {"kind": "code", "value": "A2"})
check("code A2 frame is exact", f["status"] == "ok" and f["shift"] == "A2" and f["start"] == datetime(2026, 11, 3, 14, 30) and f["end"] == datetime(2026, 11, 3, 22, 30))
f = resolve(CAL_A, {"kind": "code", "value": "A1"})
check("code A1 merges the split segments around the break", f["status"] == "ok" and f["start"] == datetime(2026, 11, 3, 6, 0) and f["end"] == datetime(2026, 11, 3, 14, 30))
for ordinal, shift, start, end in (
        (1, "A1", datetime(2026, 11, 3, 6, 0), datetime(2026, 11, 3, 14, 30)),
        (2, "A2", datetime(2026, 11, 3, 14, 30), datetime(2026, 11, 3, 22, 30)),
        (3, "A3", datetime(2026, 11, 3, 22, 30), datetime(2026, 11, 4, 6, 0))):
    f = resolve(CAL_A, {"kind": "ordinal", "value": ordinal})
    check("ordinal %d frame" % ordinal, f["status"] == "ok" and f["shift"] == shift and f["start"] == start and f["end"] == end)
f = resolve(CAL_A, {"kind": "night"})
check("night frame crosses midnight and ends 06:00 next day", f["status"] == "ok" and f["shift"] == "A3" and f["start"] == datetime(2026, 11, 3, 22, 30) and f["end"] == datetime(2026, 11, 4, 6, 0))
check("night frame is not the whole workday", f["start"] != datetime(2026, 11, 3, 6, 0) and (f["end"] - f["start"]).total_seconds() == 7.5 * 3600)
f = resolve(CAL_B, {"kind": "day"}, factory_code="DJVN1")
check("day on a two-shift calendar", f["status"] == "ok" and f["shift"] == "B1" and f["start"] == datetime(2026, 11, 3, 7, 0) and f["end"] == datetime(2026, 11, 3, 19, 0))
f = resolve(CAL_B, {"kind": "night"}, factory_code="DJVN1")
check("night is derived from this calendar (19:00 start), not fixed hours", f["status"] == "ok" and f["shift"] == "B2" and f["start"] == datetime(2026, 11, 3, 19, 0) and f["end"] == datetime(2026, 11, 4, 5, 30))

# H69: the night shift ending this morning belongs to yesterday's workday.
CAL_PREV = [row("P3", "2026-11-02 22:30", "2026-11-03 06:00", date="2026-11-02")]
f = resolve(CAL_PREV, {"kind": "night"}, work_date="2026-11-02")
check("H69 night of yesterday workday ends 06:00 this morning", f["status"] == "ok" and f["end"] == datetime(2026, 11, 3, 6, 0))
f = resolve(CAL_PREV, {"kind": "night"}, work_date="2026-11-03")
check("H69 the same rows are not today's calendar", f["status"] == "no_calendar" and f["start"] is None)

# ---- Invariant: factory is part of the key (same line id at both factories) ----
MIXED = CAL_A + CAL_B
f = resolve(MIXED, {"kind": "night"}, factory_code="FAC01")
check("mixed rows: FAC01 night is its own frame", f["status"] == "ok" and f["shift"] == "A3" and f["start"] == datetime(2026, 11, 3, 22, 30))
f = resolve(MIXED, {"kind": "night"}, factory_code="DJVN1")
check("mixed rows: DJVN1 night is its own frame", f["status"] == "ok" and f["shift"] == "B2" and f["start"] == datetime(2026, 11, 3, 19, 0))
f = resolve(MIXED, {"kind": "code", "value": "B2"}, factory_code="FAC01")
check("a shift code of the other factory does not resolve here", f["status"] == "no_calendar")
f = resolve(MIXED, {"kind": "night"}, factory_code="FAC99")
check("unknown factory -> no_calendar", f["status"] == "no_calendar" and f["start"] is None and f["end"] is None)

# Decoys of another line / process must not widen the frame.
decoy_line = CAL_A + [row("A2", "2026-11-03 12:00", "2026-11-03 14:30", line_id=99)]
f = resolve(decoy_line, {"kind": "code", "value": "A2"})
check("decoy row of another line does not widen the frame", f["status"] == "ok" and f["start"] == datetime(2026, 11, 3, 14, 30))
decoy_proc = CAL_A + [row("A2", "2026-11-03 13:00", "2026-11-03 14:30", process_id=999)]
f = resolve(decoy_proc, {"kind": "code", "value": "A2"}, process_id=120)
check("decoy row of another process does not widen the frame", f["status"] == "ok" and f["start"] == datetime(2026, 11, 3, 14, 30))
# ---- Invariant: no calendar / no matching shift -> no_calendar, never a frame ----
for name, rows, selector in (
        ("empty calendar", [], {"kind": "night"}),
        ("no rows argument", None, {"kind": "night"}),
        ("calendar of another workday only", CAL_PREV, {"kind": "night"}),
        ("unknown shift code", CAL_A, {"kind": "code", "value": "ZZ9"}),
        ("ordinal beyond the calendar", CAL_A, {"kind": "ordinal", "value": 5}),
        ("night requested, only a day shift registered", [CAL_A[0]], {"kind": "night"})):
    f = resolve(rows, selector)
    check("no_calendar: " + name, f["status"] == "no_calendar" and f["start"] is None and f["end"] is None and f["shift"] is None)
excluded_night = [dict(r, excluded=True) if r["shift"] == "A3" else r for r in CAL_A]
f = resolve(excluded_night, {"kind": "night"})
check("excluded segments do not build a frame", f["status"] == "no_calendar")
invalid_day = [dict(r, is_valid=False) if r["shift"] == "B1" else r for r in CAL_B]
f = resolve(invalid_day, {"kind": "day"}, factory_code="DJVN1")
check("is_valid=False segments still build a frame (owner law 31/10: invalid drops minutes, not the shift)",
      f["status"] == "ok" and f["shift"] == "B1" and f["start"] == datetime(2026, 11, 3, 7, 0) and f["end"] == datetime(2026, 11, 3, 19, 0))
invalid_fixed = [dict(r, fixed_is_valid=False) if r["shift"] == "B2" else r for r in CAL_B]
f = resolve(invalid_fixed, {"kind": "night"}, factory_code="DJVN1")
check("fixed_is_valid=False segments still build a frame (owner law 31/10)",
      f["status"] == "ok" and f["shift"] == "B2" and f["start"] == datetime(2026, 11, 3, 19, 0) and f["end"] == datetime(2026, 11, 4, 5, 30))

# ---- Invariant: vague shift / bad input -> ambiguous (ask again, never guess) ----
f = resolve(CAL_A, {"kind": "day"})
check("day is ambiguous on a three-shift calendar", f["status"] == "ambiguous" and f["start"] is None)
f = resolve(CAL_A, {"kind": "night"}, work_date="2026-13-40")
check("invalid work date -> ambiguous", f["status"] == "ambiguous" and f["start"] is None)
f = resolve(CAL_A, {"kind": "night"}, work_date=None)
check("missing work date -> ambiguous", f["status"] == "ambiguous")
f = resolve(CAL_A, {"kind": "ordinal", "value": "x"})
check("non-numeric ordinal -> ambiguous", f["status"] == "ambiguous")
f = resolve(CAL_A, {"kind": "something_else"})
check("unknown selector kind -> ambiguous", f["status"] == "ambiguous")
# SP 02/11 H59 dong 141 + GS E728: a frame registered for date D starting
# before 06:00 D belongs to D and is valid at its real start, not ambiguous.
early = [row("E1", "2026-11-03 05:45", "2026-11-03 13:00")]
f = resolve(early, {"kind": "code", "value": "E1"})
check("frame starting before 06:00 is ok at its real start 05:45", f["status"] == "ok" and f["shift"] == "E1" and f["start"] == datetime(2026, 11, 3, 5, 45) and f["end"] == datetime(2026, 11, 3, 13, 0))
# GS E726: a frame ending after next 06:00 keeps its real calendar end.
# H59: the frame comes from the registered calendar and the night shift
# belongs to the workday of its start; E722(2): only the start must lie
# in [06:00, next 06:00), the end is never trimmed to 06:00. E703: the
# next day's K1 starts at max(config, this shift's end), so no overlap.
late = [row("L1", "2026-11-03 22:00", "2026-11-04 06:15")]
f = resolve(late, {"kind": "code", "value": "L1"})
check("frame ending after next 06:00 keeps its real end 06:15",
      f["status"] == "ok" and f["shift"] == "L1" and f["start"] == datetime(2026, 11, 3, 22, 0) and f["end"] == datetime(2026, 11, 4, 6, 15))

# ---- Invariant: numbers count only inside [start, end), never the whole day ----
# Hand-counted production instants around the A2 frame (14:30-22:30).
INSTANTS_A2 = [datetime(2026, 11, 3, 6, 0), datetime(2026, 11, 3, 14, 29),
               datetime(2026, 11, 3, 14, 30), datetime(2026, 11, 3, 18, 0),
               datetime(2026, 11, 3, 22, 29), datetime(2026, 11, 3, 22, 30),
               datetime(2026, 11, 4, 5, 59)]
f = resolve(CAL_A, {"kind": "code", "value": "A2"})
inside = [t for t in INSTANTS_A2 if f["start"] <= t < f["end"]]
check("half-open count inside A2 is the hand-counted 3, not the whole-day 7", len(inside) == 3 and len(INSTANTS_A2) == 7)
INSTANTS_A3 = [datetime(2026, 11, 3, 22, 29), datetime(2026, 11, 3, 22, 30),
               datetime(2026, 11, 3, 23, 59), datetime(2026, 11, 4, 0, 0),
               datetime(2026, 11, 4, 5, 59), datetime(2026, 11, 4, 6, 0)]
f = resolve(CAL_A, {"kind": "night"})
inside = [t for t in INSTANTS_A3 if f["start"] <= t < f["end"]]
check("half-open count inside the night frame across midnight is 4", len(inside) == 4)

# shift_frame stays a pure stdlib module (design section 2, layer 2), except
# the one E902 anchor import: app.ai.day_start, which itself is pinned to
# its stdlib imports, so the frame layer stays I/O-free (no MES call, no
# file/DB, no os/sys import). KHOAN-E982 V2 (GS E988, B64-2): day_start may
# also import app.dw.gio_vn (the one shared VN clock, a product law) and
# app.planner.factory_registry (api_code for the E928/E722(i) memo key);
# no other app.* import is allowed there.
tree = ast.parse(open(shift_frame.__file__, encoding="utf-8").read())
imports = sorted({(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} |
                 {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names})
full_imports = sorted({n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} |
                      {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names})
day_tree = ast.parse(open(day_start.__file__, encoding="utf-8").read())
day_imports = sorted({(n.module or "").split(".")[0] for n in ast.walk(day_tree) if isinstance(n, ast.ImportFrom)} |
                     {a.name.split(".")[0] for n in ast.walk(day_tree) if isinstance(n, ast.Import) for a in n.names})
full_day_imports = sorted({(n.module, a.name) for n in ast.walk(day_tree) if isinstance(n, ast.ImportFrom) and n.module for a in n.names} |
                          {(a.name, "") for n in ast.walk(day_tree) if isinstance(n, ast.Import) for a in n.names})
check("shift_frame imports stdlib only",
      set(imports) <= {"datetime", "typing", "app"}
      and {m for m in full_imports if m == "app" or m.startswith("app.")} == {"app.ai.day_start"}
      and set(day_imports) <= {"logging", "contextvars", "typing", "threading", "time", "weakref", "app"}
      and {(m, n) for (m, n) in full_day_imports if m == "app" or m.startswith("app.")} == {("app.dw", "gio_vn"), ("app.planner.factory_registry", "api_code")}, )
# ---- Language layer: each invariant, positive and negative, in vi / en / ko ----
SPECIFIC = [
    ("vi night", "sản lượng ca đêm hôm qua line MO01"),
    ("vi day", "sản lượng ca ngày hôm nay"),
    ("vi ordinal", "ca 2 line MO01 hôm nay sản lượng bao nhiêu"),
    ("vi morning", "ca sáng hôm nay line MO01"),
    ("en night", "output of the night shift yesterday"),
    ("en day", "day shift output today"),
    ("en ordinal", "shift 2 output today on line MO01"),
    ("ko night", "어제 야간 생산량"),
    ("ko day", "오늘 주간 생산량"),
    ("ko night crew", "오늘 야간조 생산량"),
]
for name, text in SPECIFIC:
    check("specific shift detected: " + name, dau_hieu_ca.loai_ca(text) == dau_hieu_ca.CA_CU_THE)
    check("specific shift is not a trace question: " + name, dau_hieu_ca.hoi_ca_truy_vet(text) is False)

PLAIN = [
    ("vi plain", "sản lượng line MO01 hôm qua"),
    ("vi ca-hai means both", "cả hai nhà máy hôm qua sản lượng bao nhiêu"),
    ("vi cac is not ca", "các line hôm qua sản lượng"),
    ("en plain", "output of line MO01 yesterday"),
    ("en shift as verb 1", "shift the plan to next week"),
    ("en shift as verb 2", "shift by 2 days the delivery plan"),
    ("ko plain", "어제 라인 생산량"),
    ("ko jugan means weekly 1", "주간 보고 생산량"),
    ("ko jugan means weekly 2", "2주간 생산량"),
]
for name, text in PLAIN:
    check("no shift detected (question without a shift stays unchanged): " + name, dau_hieu_ca.loai_ca(text) is None)

SPLIT = [
    ("vi by shift", "sản lượng theo ca hôm qua"),
    ("en by shift", "output by shift yesterday"),
    ("ko by shift", "어제 교대별 생산량"),
]
for name, text in SPLIT:
    check("split-by-shift detected: " + name, dau_hieu_ca.loai_ca(text) == dau_hieu_ca.CHIA_THEO_CA)

TRACE = [
    ("vi lot", "lô LOT9 chạy máy nào, ca nào?"),
    ("en lot", "which shift did lot LOT9 run on?"),
    ("en serial", "serial SN123 was produced on which shift?"),
    ("ko lot", "로트 LOT9 어느 교대에서 생산됐나요?"),
]
for name, text in TRACE:
    check("trace question is not blocked as a shift split: " + name, dau_hieu_ca.hoi_ca_truy_vet(text) is True)

COMPARISON = [
    ("vi comparison", "ca nào sản lượng cao nhất hôm qua"),
    ("en comparison", "which shift had the most output yesterday"),
    ("ko comparison", "어느 교대가 생산량이 가장 많았나요"),
]
for name, text in COMPARISON:
    check("comparison is not exempted as trace: " + name, dau_hieu_ca.hoi_ca_truy_vet(text) is False and dau_hieu_ca.loai_ca(text) == dau_hieu_ca.CHIA_THEO_CA)

check("non-string input has no shift", dau_hieu_ca.loai_ca(None) is None and dau_hieu_ca.loai_ca(123) is None)
check("non-string input is not trace", dau_hieu_ca.hoi_ca_truy_vet(None) is False)

# Pairing: each language's specific-shift phrase denotes the hand-written selector
# below; the frame for that selector is the hand-written one (never whole-day).
PAIRING = [
    ("vi night phrase -> night frame", "sản lượng ca đêm hôm qua line MO01", {"kind": "night"}, CAL_A, "FAC01", datetime(2026, 11, 3, 22, 30), datetime(2026, 11, 4, 6, 0)),
    ("en day phrase -> day frame", "day shift output today", {"kind": "day"}, CAL_B, "DJVN1", datetime(2026, 11, 3, 7, 0), datetime(2026, 11, 3, 19, 0)),
    ("ko night phrase -> night frame", "어제 야간 생산량", {"kind": "night"}, CAL_B, "DJVN1", datetime(2026, 11, 3, 19, 0), datetime(2026, 11, 4, 5, 30)),
    ("vi ordinal phrase -> ordinal frame", "ca 2 line MO01 hôm nay sản lượng bao nhiêu", {"kind": "ordinal", "value": 2}, CAL_A, "FAC01", datetime(2026, 11, 3, 14, 30), datetime(2026, 11, 3, 22, 30)),
]
for name, text, selector, rows, factory, start, end in PAIRING:
    check("pairing phrase is a specific shift: " + name, dau_hieu_ca.loai_ca(text) == dau_hieu_ca.CA_CU_THE)
    f = resolve(rows, selector, factory_code=factory)
    check("pairing frame is exact: " + name, f["status"] == "ok" and f["start"] == start and f["end"] == end)

print(("CO LOI — %d loi / %d/%d ca dung" % (len(FAILS), COUNT[0] - len(FAILS), COUNT[0])) if FAILS else ("DAT — 0 loi / %d/%d ca dung" % (COUNT[0], COUNT[0])))
sys.exit(1 if FAILS else 0)
