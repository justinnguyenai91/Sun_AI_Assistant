# -*- coding: utf-8 -*-
"""E989 (GS E989): loss_count is a declared count metric (dung_may in
tools.yaml), so a chart of a table carrying it must draw it; it must not
sit in the chart value-column skip set with the technical code/count
columns. Expectations are hand-written from the brief:
  a) rows grouped by date / by line carrying loss_count, chart asked
     without a type in vi/en/ko -> line on the date axis, bar on the
     line axis, with loss_count as the value column;
  b) every column the brief keeps in the skip set still never becomes a
     value column: alone it yields no chart, and next to a production
     quantity only the quantity is drawn;
  c) a table without loss_count yields exactly the spec it yielded
     before this change (hand-written expected dicts).
0 LLM / MES / DB. Run: python3 tests/test_e989_chart_loss_count.py
(from Backend). Last line: Passed: <passed>/<total>.
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import chart_spec as cs  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


_TEXT = {"vi": "ve bieu do", "en": "draw a chart", "ko": "chart please"}

# a) loss_count is drawn: date axis -> line, line axis -> bar, vi/en/ko.
for _lang, _txt in _TEXT.items():
    _rows_date = [{"date": "2026-09-01", "loss_count": 3},
                  {"date": "2026-09-02", "loss_count": 5}]
    _spec = cs._build_chart_spec(_rows_date, _txt, ctype="default")
    check("a loss_count %s date -> line" % _lang,
          _spec == {"type": "line", "x": "date", "y": ["loss_count"],
                    "value_type": "number"}, _spec)
    _rows_line = [{"lineCode": "CA01", "loss_count": 3},
                  {"lineCode": "MO01", "loss_count": 5}]
    _spec = cs._build_chart_spec(_rows_line, _txt, ctype="default")
    check("a loss_count %s line -> bar" % _lang,
          _spec == {"type": "bar", "x": "lineCode", "y": ["loss_count"],
                    "value_type": "number"}, _spec)

# b) Columns kept in the skip set (named in the brief) are never drawn.
_KEPT_SKIP = ["orderCount", "version", "work_days", "so_dong",
              "productionStatusCount", "processTypeCount",
              "avgTactTime", "tactTime", "ideal_minutes"]
for _col in _KEPT_SKIP:
    _rows = [{"lineCode": "CA01", _col: 7, "actual_production_qty": 120},
             {"lineCode": "MO01", _col: 9, "actual_production_qty": 140}]
    _spec = cs._build_chart_spec(_rows, _TEXT["en"], ctype="default")
    check("b %s skipped next to quantity" % _col,
          _spec is not None and _spec["y"] == ["actual_production_qty"], _spec)
    _rows_only = [{"lineCode": "CA01", _col: 7}, {"lineCode": "MO01", _col: 9}]
    _spec = cs._build_chart_spec(_rows_only, _TEXT["en"], ctype="default")
    check("b %s alone yields no chart" % _col, _spec is None, _spec)

# c) No loss_count in the table -> the spec is exactly the pre-change one.
_spec = cs._build_chart_spec(
    [{"date": "2026-09-01", "actual_production_qty": 120},
     {"date": "2026-09-02", "actual_production_qty": 140}],
    _TEXT["vi"], ctype="default")
check("c date quantity spec unchanged",
      _spec == {"type": "line", "x": "date",
                "y": ["actual_production_qty"], "value_type": "number"}, _spec)
_spec = cs._build_chart_spec(
    [{"date": "2026-09-01", "loss_minutes": 45, "downtime_hours": 1},
     {"date": "2026-09-02", "loss_minutes": 30, "downtime_hours": 2}],
    _TEXT["en"], ctype="default")
check("c loss_minutes/downtime_hours spec unchanged",
      _spec == {"type": "line", "x": "date",
                "y": ["loss_minutes", "downtime_hours"],
                "value_type": "number"}, _spec)
_spec = cs._build_chart_spec(
    [{"lineCode": "CA01", "actual_production_qty": 120},
     {"lineCode": "MO01", "actual_production_qty": 140}],
    _TEXT["ko"], ctype="default")
check("c line quantity spec unchanged",
      _spec == {"type": "bar", "x": "lineCode",
                "y": ["actual_production_qty"], "value_type": "number"}, _spec)

print("Passed: %d/%d" % (COUNT[0] - len(ERRORS), COUNT[0]))
sys.exit(1 if ERRORS else 0)
