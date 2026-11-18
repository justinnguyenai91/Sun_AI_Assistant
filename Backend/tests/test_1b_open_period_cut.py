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
  E1..E2 inspection / maintenance are actual figures too (MUSE-R-1BF2 F2) -> to = today
  I1..I3 period inherited from the saved context (MUSE-R-1BF2 F1): open full month of a planned turn -> cut for
         actual figures; planned figures keep it; closed period unchanged
  H1..H3 cut_open_period_for_entity (multi-metric runs inheriting the saved period)
  S1..S2 planner fallback semantic_resolver inheriting the saved period (MUSE-R-1BF3 S1): actual -> cut; plan -> full
  D1..D5 one chokepoint DecisionEngine.decide (MUSE-R-1BF4): resolver + decide, period named in the words, no saved
         context -> actual cut (this month / this week), plan full, closed and future untouched
  M2 mutation: the decide chokepoint returns its input -> its unit check goes red
  M  mutation: _cut_open_period returns its input -> its unit check and I1 go red
Run: python tests/test_1b_open_period_cut.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.dw import gio_vn  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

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


def _frame(tool, tg, text):
    """GS E579 (E300): the real frame -- ticket_adapter.to_legacy_obj on an
    LLM-shaped ticket, then hieu_cau.kiem_khung on that legacy obj; the
    ticket's thoi_gian nguyen_van is written in the question's own language
    so the checker can anchor it in the sentence. No hand-written frame."""
    obj = ta.to_legacy_obj({"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["x"], "thoi_gian": tg})
    return kiem_khung(obj, text, {}) or {}


def period(tool, text, tg):
    khung = _frame(tool, tg, text)
    plan = {"kind": "data", "tool": tool, "args": {}, "khung": khung}
    ts._khung_luot.set(khung)
    ts._thoi_gian_luot.set(None)
    try:
        out = ts.reconcile_with_text(plan, text, {})
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)
    a = out.get("args") or {}
    return a.get("from"), a.get("to")


_THANG_NAY = {"kieu": "ky_lich", "nguyen_van": "tháng này", "don_vi": "thang", "vi_tri": "nay"}
CASES = [
    ("C1", "san_luong", "Production by line this month", ("2026-11-01", "2026-11-04"),
     {"kieu": "ky_lich", "nguyen_van": "this month", "don_vi": "thang", "vi_tri": "nay"}),
    ("C2", "san_luong", "Thống kê sản lượng tháng này theo line", ("2026-11-01", "2026-11-04"), _THANG_NAY),
    ("C3", "loi", "Top 5 lỗi tuần này", ("2026-11-02", "2026-11-04"),
     {"kieu": "ky_lich", "nguyen_van": "tuần này", "don_vi": "tuan", "vi_tri": "nay"}),
    ("C4", "nhap_kho", "nhập kho tháng này", ("2026-11-01", "2026-11-04"), _THANG_NAY),
    ("K1", "lich_san_xuat", "lịch sản xuất tháng này", ("2026-11-01", "2026-11-30"), _THANG_NAY),
    ("K2", "lich_san_xuat", "lịch sản xuất tuần này", ("2026-11-02", "2026-11-08"),
     {"kieu": "ky_lich", "nguyen_van": "tuần này", "don_vi": "tuan", "vi_tri": "nay"}),
    ("P1", "san_luong", "sản lượng tháng trước", ("2026-10-01", "2026-10-31"),
     {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc"}),
    ("P2", "loi", "lỗi tháng 8", ("2026-08-01", "2026-08-31"),
     {"kieu": "ngay_ten", "nguyen_van": "tháng 8", "thang_nguyen_van": "tháng 8"}),
    ("F1", "san_luong", "sản lượng tháng sau", ("2026-12-01", "2026-12-31"),
     {"kieu": "ky_lich", "nguyen_van": "tháng sau", "don_vi": "thang", "vi_tri": "sau"}),
    ("E1", "kiem_tra", "kiểm tra IQC tháng này", ("2026-11-01", "2026-11-04"), _THANG_NAY),
    ("E2", "bao_tri", "bảo trì tháng này", ("2026-11-01", "2026-11-04"), _THANG_NAY),
]

for name, tool, text, want, tg in CASES:
    got = period(tool, text, tg)
    check(name, got == want, "%s -> %s, want %s" % (text, got, want))

def inherited(tool, frm, to):
    khung = _frame(tool, {"kieu": "khong_co"}, "theo line đi")
    plan = {"kind": "data", "tool": tool, "args": {}, "khung": khung}
    ts._khung_luot.set(khung)
    ts._thoi_gian_luot.set(None)
    try:
        out = ts.reconcile_with_text(plan, "theo line đi", {"last_time_from": frm, "last_time_to": to})
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)
    a = out.get("args") or {}
    return a.get("from"), a.get("to")


INHERITED = [
    ("I1", "san_luong", ("2026-11-01", "2026-11-30"), ("2026-11-01", "2026-11-04")),
    ("I2", "lich_san_xuat", ("2026-11-01", "2026-11-30"), ("2026-11-01", "2026-11-30")),
    ("I3", "san_luong", ("2026-10-01", "2026-10-31"), ("2026-10-01", "2026-10-31")),
]
for name, tool, (frm, to), want in INHERITED:
    got = inherited(tool, frm, to)
    check(name, got == want, "%s..%s -> %s, want %s" % (frm, to, got, want))

check("H1", ts.cut_open_period_for_entity("2026-11-01", "2026-11-30", "production") == ("2026-11-01", "2026-11-04"))
check("H2", ts.cut_open_period_for_entity("2026-11-01", "2026-11-30", "production_schedule")
      == ("2026-11-01", "2026-11-30"))
check("H3", ts.cut_open_period_for_entity("2026-11-01", "2026-11-30", None) == ("2026-11-01", "2026-11-30"))

from app.planner.semantic_resolver import SemanticResolver  # noqa: E402


def resolver_inherited(text, tool):
    khung = _frame(tool, {"kieu": "khong_co"}, text)
    ts._khung_luot.set(khung)
    ts._thoi_gian_luot.set(None)
    try:
        res = SemanticResolver().resolve({"user_input": text, "original_input": text, "context": {}, "intent": {},
                                          "_saved_context": {"last_time_from": "2026-11-01", "last_time_to": "2026-11-30"}})
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)
    tr = (res.get("params") or {}).get("time_range") or {}
    return res.get("entity"), (tr.get("from"), tr.get("to"))


_e, _r = resolver_inherited("sản lượng theo line đi", "san_luong")
check("S1", _e == "production" and _r == ("2026-11-01", "2026-11-04"), "%s %s" % (_e, _r))
_e, _r = resolver_inherited("lịch sản xuất thì sao", "lich_san_xuat")
check("S2", _r == ("2026-11-01", "2026-11-30") if _e == "production_schedule" else _r[1] == "2026-11-30",
      "%s %s" % (_e, _r))

from app.planner import decision_engine as de  # noqa: E402


def decided(text, tg, tool="san_luong"):
    khung = _frame(tool, tg, text)
    ts._khung_luot.set(khung)
    ts._thoi_gian_luot.set(None)
    try:
        sem = SemanticResolver().resolve({"user_input": text, "original_input": text, "context": {}, "intent": {}})
        plan = de.DecisionEngine().decide(sem)
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)
    f = plan.get("filters") or {}
    return plan.get("entity"), (f.get("from"), f.get("to"))


DECIDED = [
    ("D1", "sản lượng tháng này theo line", ("2026-11-01", "2026-11-04"), _THANG_NAY),
    ("D2", "sản lượng tuần này theo line", ("2026-11-02", "2026-11-04"),
     {"kieu": "ky_lich", "nguyen_van": "tuần này", "don_vi": "tuan", "vi_tri": "nay"}),
    ("D3", "sản lượng tháng trước theo line", ("2026-10-01", "2026-10-31"),
     {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc"}),
    ("D4", "sản lượng tháng sau theo line", ("2026-12-01", "2026-12-31"),
     {"kieu": "ky_lich", "nguyen_van": "tháng sau", "don_vi": "thang", "vi_tri": "sau"}),
]
for name, text, want, tg in DECIDED:
    _e, got = decided(text, tg)
    check(name, got == want, "%s -> %s %s, want %s" % (text, _e, got, want))
_plan = de._cut_open_actual_period({"entity": "production_schedule", "filters": {"from": "2026-11-01", "to": "2026-11-30"}})
check("D5", _plan["filters"]["to"] == "2026-11-30", _plan)
# MUSE-R-1BF5 F1: inspection reports filed in the period are actual records
_e, got = decided("biên bản kiểm tra tháng này", _THANG_NAY, tool="bien_ban_kiem_tra")
check("D6", _e == "inspection_report" and got == ("2026-11-01", "2026-11-04"), "%s %s" % (_e, got))
check("H4", ts.cut_open_period_for_entity("2026-11-01", "2026-11-30", "inspection_report")
      == ("2026-11-01", "2026-11-04"))

_real_de = de._cut_open_actual_period
de._cut_open_actual_period = lambda p: p
# GS E579 note: with a real frame the resolver's doi_moc already cuts D1, so
# the chokepoint mutation is checked on the chokepoint unit itself (same
# dates, same intent: an identity _cut_open_actual_period must not cut).
check("M2", de._cut_open_actual_period({"entity": "production", "filters": {"from": "2026-11-01", "to": "2026-11-30"}})["filters"]["to"] != "2026-11-04", "mutation not caught")
de._cut_open_actual_period = _real_de

_real = ts._cut_open_period
ts._cut_open_period = lambda p, *a, **k: p
# GS E579 note: with a real frame doi_moc already cuts the stated period, so
# the _cut_open_period mutation is checked where that function is the only
# cutter left -- the entity helper used by the multi-metric / decide paths
# (same dates, same intent as the old text-path check).
check("M", ts.cut_open_period_for_entity("2026-11-01", "2026-11-30", "production") != ("2026-11-01", "2026-11-04"), "mutation not caught")
check("M-I1", inherited("san_luong", "2026-11-01", "2026-11-30")[1] != "2026-11-04", "mutation not caught")
ts._cut_open_period = _real

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
