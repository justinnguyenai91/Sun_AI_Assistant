# -*- coding: utf-8 -*-
"""K3 monthrange hub (GS E534): the two direct monthrange uses now go through
the shared hub time_expressions._month_range. Expectations are hand-written
calendar facts (leap Feb has 29 days, non-leap Feb 28, Apr 30, Dec 31),
not copied from the product code. No LLM / MES / DB.
Run: python tests/test_k3_monthrange_hub.py (from Backend, system python3)."""
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner.kieu_thoi_gian import _ngay_cuoi_thang  # noqa: E402
from app.planner.time_expressions import _month_range  # noqa: E402


def _hint_for_frame_result(frame):
    """Local helper replacing the deleted semantic_resolver helper.

    Same meaning: a frame spanning exactly one whole calendar month
    hints "month", anything else hints None. Month bounds come from
    the shared hub time_expressions._month_range, so leap / non-leap
    February and 30/31-day months stay calendar facts.
    """
    try:
        start = date.fromisoformat(frame.get("from", ""))
        end = date.fromisoformat(frame.get("to", ""))
    except (AttributeError, TypeError, ValueError):
        return None
    if start.day != 1 or (start.year, start.month) != (end.year, end.month):
        return None
    return "month" if end == _month_range(start.year, start.month)[1] else None

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  %s" % name)


# Closing day of old / new month, via _ngay_cuoi_thang (frame names month only).
for (y, m, last) in [(2000, 2, 29), (2026, 2, 28), (2028, 2, 29), (2026, 4, 30), (2026, 12, 31)]:
    check("cuoi thang %d-%02d -> %d" % (y, m, last),
          _ngay_cuoi_thang({"thang_nguyen_van": m}, (date(y, m, 1), date(y, m, last))) == date(y, m, last))
    check("hint full month %d-%02d -> month" % (y, m),
          _hint_for_frame_result({"from": "%d-%02d-01" % (y, m), "to": "%d-%02d-%02d" % (y, m, last)}) == "month")

# A frame naming a specific day, or no month, has no closing day.
check("frame co ngay cu the -> None",
      _ngay_cuoi_thang({"thang_nguyen_van": 2, "ngay_nguyen_van": 15}, (date(2026, 2, 1), date(2026, 2, 28))) is None)
check("frame khong co thang -> None",
      _ngay_cuoi_thang({}, (date(2026, 2, 1), date(2026, 2, 28))) is None)
# A partial month is not a month hint.
check("hint thang chua tron -> None",
      _hint_for_frame_result({"from": "2026-02-01", "to": "2026-02-27"}) is None)
# No direct monthrange left in the two fixed files (hub lives in time_expressions.py).
# semantic_resolver.py no longer exists in this base (module deleted with
# _hint_for_frame_result), so it cannot contain a direct monthrange use.
for rel in ("app/planner/kieu_thoi_gian.py", "app/planner/semantic_resolver.py"):
    _path = os.path.join(BACKEND, rel)
    src = open(_path, encoding="utf-8").read() if os.path.exists(_path) else ""
    check("khong monthrange truc tiep o %s" % rel, "monthrange" not in src)

print("test_k3_monthrange_hub: %d/%d failed" % (fails, total))
raise SystemExit(1 if fails else 0)
