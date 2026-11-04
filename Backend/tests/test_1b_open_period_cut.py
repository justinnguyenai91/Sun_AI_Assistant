# -*- coding: utf-8 -*-
"""1B gate F step 1: an open period of actual figures ends today on the plain find path too (H67, owner 18/10).

Found 04/11 in the replay of real turns: "Production by line this month" -> prod 11-01..11-04, 1B 11-01..11-30.
The LLM frame had no thoi_gian, so the selector fell back to time_expressions.find, which reads the whole
month; doi_moc (frame path) already cut at today. One rule for both paths, from ontology cat_ky_mo.
Zero Groq / MES / DB / Redis: reconcile_with_text only, today pinned to 2026-11-04.
Cases:
  C1..C4 actual figures (production / defect / inventory), this month / this week -> to = today
  K1..K2 planned figures (production schedule) -> full period kept
  P1..P2 closed periods (last month, a named past month) -> unchanged
  F1 future-only period untouched
  M  mutation: _cut_open_period returns its input -> C1 goes red
Run: python tests/test_1b_open_period_cut.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

TODAY = dt.date(2026, 11, 4)
gio_vn.hom_nay = lambda now=None: TODAY
gio_vn.bay_gio = lambda now=None: dt.datetime(2026, 11, 4, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=7)))

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def period(tool, text):
    plan = {"kind": "data", "tool": tool, "args": {}}
    out = ts.reconcile_with_text(plan, text, {})
    a = out.get("args") or {}
    return a.get("from"), a.get("to")


CASES = [
    ("C1", "san_luong", "Production by line this month", ("2026-11-01", "2026-11-04")),
    ("C2", "san_luong", "Thống kê sản lượng tháng này theo line", ("2026-11-01", "2026-11-04")),
    ("C3", "loi", "Top 5 lỗi tuần này", ("2026-11-02", "2026-11-04")),
    ("C4", "nhap_kho", "nhập kho tháng này", ("2026-11-01", "2026-11-04")),
    ("K1", "lich_san_xuat", "lịch sản xuất tháng này", ("2026-11-01", "2026-11-30")),
    ("K2", "lich_san_xuat", "lịch sản xuất tuần này", ("2026-11-02", "2026-11-08")),
    ("P1", "san_luong", "sản lượng tháng trước", ("2026-10-01", "2026-10-31")),
    ("P2", "loi", "lỗi tháng 8", ("2026-08-01", "2026-08-31")),
    ("F1", "san_luong", "sản lượng tháng sau", ("2026-12-01", "2026-12-31")),
]

for name, tool, text, want in CASES:
    got = period(tool, text)
    check(name, got == want, "%s -> %s, want %s" % (text, got, want))

_real = ts._cut_open_period
ts._cut_open_period = lambda p, *a, **k: p
check("M", period("san_luong", "Production by line this month")[1] != "2026-11-04", "mutation not caught")
ts._cut_open_period = _real

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
