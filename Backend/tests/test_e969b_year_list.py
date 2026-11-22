# -*- coding: utf-8 -*-
"""E969B - year lists: 'nam A va B' must not drop the second year (H34, GS E97x).

Rule (S2 decision C1): consecutive years form ONE linked span covering both
('2025 va 2026' -> 2025-01-01..2026-12-31); non-consecutive years stay two
split parts ('2023 va 2025', '2025 va 2027', '2024 so voi 2026').
Out of scope, recorded as current state: 'nam 2025 va nam 2027' keeps two
anchors (C2); '2023 and 2025' with no year word stays [] (C3); Korean years
that already carry their own mark each stay two anchors, same as C2.

Run: python tests/test_e969b_year_list.py (from Backend). 0 LLM, 0 MES.
Today is fixed to 2026-11-21. Last line: 'Passed: <pass>/<total>'.
"""
import io
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

HOM_NAY = date(2026, 11, 21)

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:240])


def hs(q):
    return te.hieu_thoi_gian(q, HOM_NAY)


def f(q):
    return te.find(q, HOM_NAY)


def _sig(els):
    return [(x.get("key"), x.get("loai"), x.get("nhom"), x.get("from"), x.get("to"))
            for x in els]


def _roi_years(els):
    return [x for x in els if x.get("key") == "year" and x.get("nhom") == "roi"]


def _lien(els):
    return [x for x in els if x.get("nhom") == "lien"]


# ============================================================================ A. list cases
# Non-linked years -> two split parts, find() -> None.
for q, y1, y2 in (("nam 2023 va 2025", "2023-01-01", "2025-01-01"),
                  ("nam 2024 so voi 2026", "2024-01-01", "2026-01-01"),
                  ("sản lượng năm 2025 và 2027", "2025-01-01", "2027-01-01")):
    els = hs(q)
    roi = _roi_years(els)
    check("split years -> 2 roi + find None: " + q,
          len(els) == 2 and len(roi) == 2
          and [x.get("from") for x in roi] == [y1, y2] and f(q) is None, _sig(els))

# Linked years -> one linked span covering both, find() -> the span.
for q in ("nam 2025 va 2026", "nam 2025, 2026", "year 2025 and 2026",
          "sản lượng năm 2025 và 2026", "sản lượng năm 2025, 2026"):
    els = hs(q)
    lien = _lien(els)
    got = f(q)
    check("linked years -> 1 lien 2025-01-01..2026-12-31 + find span: " + q,
          len(els) == 1 and len(lien) == 1 and lien[0].get("from") == "2025-01-01"
          and lien[0].get("to") == "2026-12-31" and got is not None
          and got.get("from") == "2025-01-01" and got.get("to") == "2026-12-31",
          (_sig(els), got))

# C2: second year with its own 'nam' keeps two anchors (unchanged).
els = hs("nam 2025 va nam 2027")
check("C2 explicit second marker keeps 2 anchors",
      len(els) == 2 and all(x.get("key") == "year" and x.get("loai") == "moc" for x in els)
      and [x.get("from") for x in els] == ["2025-01-01", "2027-01-01"], _sig(els))

# C3: no year word at all stays [] (current state, not pinned as correct).
check("C3 no year word stays empty", hs("2023 and 2025") == [] and f("2023 and 2025") is None,
      _sig(hs("2023 and 2025")))

# Korean years with their own mark each stay two anchors (same as C2).
for q, y1, y2 in (("2023년과 2025년", "2023-01-01", "2025-01-01"),
                  ("2025년과 2026년", "2025-01-01", "2026-01-01")):
    els = hs(q)
    check("ko explicit marks keep 2 year anchors: " + q,
          len(els) == 2 and all(x.get("key") == "year" for x in els)
          and [x.get("from") for x in els] == [y1, y2], _sig(els))

# Quarter / month lists are unchanged (reference behaviour).
for q in ("Q1 va Q3 2026", "thang 3 va thang 7"):
    els = hs(q)
    check("quarter/month list stays 2 roi + find None: " + q,
          len(els) == 2 and all(x.get("nhom") == "roi" for x in els) and f(q) is None,
          _sig(els))

# ============================================================================ B. guards
check("bare year alone is not read", hs("2023") == [], _sig(hs("2023")))
check("bare years without a year anchor are not read",
      hs("line 2025 va 2026 cai") == [], _sig(hs("line 2025 va 2026 cai")))
check("C2 guard: 'nam 2025 va nam 2027' unchanged",
      len(hs("nam 2025 va nam 2027")) == 2
      and all(x.get("loai") == "moc" for x in hs("nam 2025 va nam 2027")),
      _sig(hs("nam 2025 va nam 2027")))
els = hs("nam 2025 va 2026-01-05")
check("bare year followed by a date is not read as a year",
      [x.get("from") for x in els if x.get("key") == "year"] == ["2025-01-01"], _sig(els))

# ============================================================================ C. kiem_ky on answers
KY2 = [(date(2023, 1, 1), date(2023, 12, 31)), (date(2025, 1, 1), date(2025, 12, 31))]
KY1 = [(date(2023, 1, 1), date(2023, 12, 31))]
KYQ = [(date(2026, 1, 1), date(2026, 3, 31)), (date(2026, 7, 1), date(2026, 9, 30))]


def _loai(text, ky):
    return [x["loai"] for x in kiem_so.kiem_ky(text, ky, today=HOM_NAY)]


check("answer naming both run years -> no flag",
      _loai("Nam 2023: 10; nam 2025: 20", KY2) == [], _loai("Nam 2023: 10; nam 2025: 20", KY2))
check("answer naming a year outside the run years -> ngoai_ky",
      _loai("nam 2024: 20", KY2) == ["ngoai_ky"], _loai("nam 2024: 20", KY2))
check("answer with a bare second year, both run -> no flag",
      _loai("San luong nam 2023 va 2025: 10", KY2) == [],
      _loai("San luong nam 2023 va 2025: 10", KY2))
check("answer with a bare non-linked second year outside the run years -> ngoai_ky",
      _loai("San luong nam 2023 va 2026: 10", KY2) == ["ngoai_ky"],
      _loai("San luong nam 2023 va 2026: 10", KY2))
check("answer with a linked year span outside the run years -> ngoai_ky",
      _loai("San luong nam 2023 va 2024: 10", KY2) == ["ngoai_ky"],
      _loai("San luong nam 2023 va 2024: 10", KY2))
check("unclear period without from/to is skipped, real label still flagged",
      _loai("nam 2024: 20; thang 13 nam 2026", KY2) == ["ngoai_ky"],
      _loai("nam 2024: 20; thang 13 nam 2026", KY2))
check("GS E974: only 2023 ran, answer names 2025 -> ngoai_ky",
      _loai("nam 2025: 20", KY1) == ["ngoai_ky"], _loai("nam 2025: 20", KY1))
check("GS E974 bare form: only 2023 ran, answer lists 2023 va 2025 -> ngoai_ky",
      _loai("San luong nam 2023 va 2025: 10", KY1) == ["ngoai_ky"],
      _loai("San luong nam 2023 va 2025: 10", KY1))
check("Q1 va Q3 ran, answer names Q3 -> no new flag from split-part reading",
      _loai("Q3/2026", KYQ) == [], _loai("Q3/2026", KYQ))

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)

