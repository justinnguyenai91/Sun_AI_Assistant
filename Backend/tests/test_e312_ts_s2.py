# -*- coding: utf-8 -*-
"""E312-TS-S2-FIX - reconcile takes the period from the ticket frame result.

GS E574: every frame in this file is built by the real conversion --
ticket_adapter.to_legacy_obj on an LLM-shaped ticket, then
hieu_cau.kiem_khung on that legacy obj (TS-S3); no frame dict is
written by hand, so a change in the conversion or the checker is seen
here.

Sections:
  A. Frame states with no stated period: khong_co -> inherit the saved
     period when one exists (A2/A4); with none, a period-optional entity
     defaults to today read from the VN clock (GS E576, A5: KH01-A008,
     hang_dang_ve), inventory keeps its own no-period current-snapshot
     default (A6), and a period-required entity leaves the period empty
     so the gate asks back (A1); khong_ro -> ask back (A3).
  B. A frame that states a period is resolved by doi_moc and its result
     (time_result) is assigned to args, for entities the figure-kind table
     classifies AND for entities it does not (material_coverage,
     material_demand): closed month, last month, the latest-with-data
     marking, text invariance, and the ask-back guard for a future
     period. Actual figures cut the open current month at today (B6);
     the forward-looking supply entities keep the full open period
     (GS E580, B3), replayed at the KH02 clock 2026-09-17 in section C.

Clock pinned to 2026-11-04 (a Wednesday) through gio_vn.
Run: python tests/test_e312_ts_s2.py
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.dw import gio_vn  # noqa: E402

_NOW = datetime(2026, 11, 4, 10, 0, tzinfo=gio_vn.VN)
gio_vn.bay_gio = lambda now=None: _NOW  # noqa: E731
gio_vn.hom_nay = lambda now=None: _NOW.date()  # noqa: E731

from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

LOI = []
TONG = [0]


def check(label, cond, detail=""):
    TONG[0] += 1
    if not cond:
        LOI.append("%s: %s" % (label, detail))


def run(ticket, text, ctx=None):
    """(from, to, time_result) of reconcile for one real-converted ticket."""
    obj = ta.to_legacy_obj(ticket)
    khung = kiem_khung(obj, text, ctx or {}) or {}
    tool = ts.tool_by_name(str(ticket.get("cong_cu") or "")) or {}
    plan = {"kind": "data", "tool": ticket.get("cong_cu"),
            "entity": tool.get("entity"), "args": {}, "khung": khung}
    ts._khung_luot.set(khung)
    ts._thoi_gian_luot.set(None)
    try:
        p = ts.reconcile_with_text(plan, text, ctx or {})
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)
    a = p.get("args") or {}
    return a.get("from"), a.get("to"), p.get("time_result")


def tk(tool, tg, chi_so=None):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": chi_so or ["x"],
            "thoi_gian": tg}


SAVED = {"last_time_from": "2026-10-01", "last_time_to": "2026-10-31"}
KHONG_CO = {"kieu": "khong_co"}
THANG9 = {"kieu": "ngay_ten", "nguyen_van": "thang 9", "thang_nguyen_van": "thang 9"}

# ---------------------------------------------------------------- A: no period stated
f, t, tr = run(tk("san_luong", KHONG_CO), "san luong cua nha may")
check("A1 khong_co no ctx", (f, t) == (None, None) and (tr or {}).get("kieu") == "khong_co", repr((f, t, tr)))

f, t, tr = run(tk("san_luong", KHONG_CO), "san luong cua nha may", SAVED)
check("A2 khong_co inherits saved", (f, t) == ("2026-10-01", "2026-10-31"), repr((f, t, tr)))

f, t, tr = run(tk("san_luong", {"kieu": "khong_ro", "nguyen_van": "mot thoi gian nao do"}), "san luong mot thoi gian nao do")
check("A3 khong_ro asks back", (f, t) == (None, None) and (tr or {}).get("hoi_lai") == "khong_ro", repr((f, t, tr)))

f, t, tr = run(tk("hang_dang_ve", KHONG_CO), "hang dang ve", SAVED)
check("A4 khong_co inbound inherits saved", (f, t) == ("2026-10-01", "2026-10-31"), repr((f, t, tr)))

f, t, tr = run(tk("hang_dang_ve", KHONG_CO), "hang dang ve")
check("A5 khong_co inbound defaults to today (KH01-A008)", (f, t) == ("2026-11-04", "2026-11-04")
      and (tr or {}).get("nguon") == "hieu_la_hom_nay" and (tr or {}).get("from") == "2026-11-04", repr((f, t, tr)))

f, t, tr = run(tk("ton_kho", KHONG_CO), "ton kho vat tu")
check("A6 khong_co inventory keeps its no-period default", (f, t) == (None, None), repr((f, t, tr)))

# ---------------------------------------------------------------- B: stated period assigned from the frame result
f, t, tr = run(tk("can_doi_vat_tu", THANG9, ["coverage"]), "voi hang dang ve thi thang 9 co du vat tu khong")
check("B1 coverage month 9", (f, t) == ("2026-09-01", "2026-09-30")
      and (tr or {}).get("do_chi_tiet") == "ngay_ten" and (tr or {}).get("nguon") == "khung", repr((f, t, tr)))

f, t, tr = run(tk("can_doi_vat_tu", {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}, ["coverage"]),
               "can doi vat tu thang truoc")
check("B2 coverage last month", (f, t) == ("2026-10-01", "2026-10-31"), repr((f, t, tr)))

f, t, tr = run(tk("can_doi_vat_tu", {"kieu": "ky_lich", "nguyen_van": "this month", "don_vi": "thang", "vi_tri": "nay"}, ["coverage"]),
               "material coverage this month")
check("B3 coverage open month full (GS E580)", (f, t) == ("2026-11-01", "2026-11-30"), repr((f, t, tr)))

f, t, tr = run(tk("nhu_cau", THANG9, ["demand_qty"]), "nhu cau vat tu thang 9")
check("B4 demand month 9", (f, t) == ("2026-09-01", "2026-09-30"), repr((f, t, tr)))

f, t, tr = run(tk("san_luong", THANG9, ["actual_production_qty"]), "san luong thang 9")
check("B5 production month 9", (f, t) == ("2026-09-01", "2026-09-30"), repr((f, t, tr)))

f, t, tr = run(tk("san_luong", {"kieu": "ky_lich", "nguyen_van": "this month", "don_vi": "thang", "vi_tri": "nay"}, ["actual_production_qty"]),
               "production this month")
check("B6 production open month cut", (f, t) == ("2026-11-01", "2026-11-04"), repr((f, t, tr)))

f, t, tr = run(tk("san_luong", {"kieu": "latest_day_with_data", "nguyen_van": "gan nhat"}, ["actual_production_qty"]),
               "san luong gan nhat")
check("B7 latest marking kept", (f, t) == ("2026-08-06", "2026-11-04")
      and (tr or {}).get("do_chi_tiet") == "latest_day_with_data", repr((f, t, tr)))

# Both wordings carry the ticket's stated span (kiem_khung anchors the
# frame period in the sentence, as in production); the rest of the
# wording differs, so a raw-text period reader would still diverge.
f1, t1, _ = run(tk("can_doi_vat_tu", THANG9, ["coverage"]), "kiem tra vat tu thang 9")
f2, t2, _ = run(tk("can_doi_vat_tu", THANG9, ["coverage"]), "vat tu thang 9 thi sao, thang 5 chua can")
check("B8 text never overrides the frame", (f1, t1) == (f2, t2) == ("2026-09-01", "2026-09-30"), repr(((f1, t1), (f2, t2))))

f, t, tr = run(tk("can_doi_vat_tu", {"kieu": "ky_lich", "nguyen_van": "thang sau",
                                     "don_vi": "thang", "vi_tri": "sau"}, ["coverage"]),
               "can doi vat tu thang sau")
# E300 (GS E585(2), approved in the KHOAN-E312-TS-KY-TUONG-LAI brief): the
# old pin froze the ask-back for a stated whole future period; the new law
# keeps the period -- coverage is a planning figure kind, so the whole
# span is assigned with no ask-back mark (see section E).
check("B9 future period kept in full (GS E585)", (f, t) == ("2026-12-01", "2026-12-31")
      and not (tr or {}).get("hoi_lai") and (tr or {}).get("nguon") == "ky_tuong_lai", repr((f, t, tr)))

# ---------------------------------------------------------------- C: S2 replay at the 2026-09-17 clock
_NOW2 = datetime(2026, 9, 17, 10, 0, tzinfo=gio_vn.VN)
_KEEP_NOW = (gio_vn.bay_gio, gio_vn.hom_nay)
gio_vn.bay_gio = lambda now=None: _NOW2  # noqa: E731
gio_vn.hom_nay = lambda now=None: _NOW2.date()  # noqa: E731
try:
    f, t, tr = run(tk("can_doi_vat_tu", THANG9, ["coverage"]), "voi hang dang ve thi thang 9 co du vat tu khong")
    check("C1 coverage Sep full at 2026-09-17 (KH02-A010)", (f, t) == ("2026-09-01", "2026-09-30"), repr((f, t, tr)))
    f, t, tr = run(tk("nhu_cau", THANG9, ["demand_qty"]), "nhu cau vat tu thang 9")
    check("C2 demand Sep full at 2026-09-17 (KH02-A014)", (f, t) == ("2026-09-01", "2026-09-30"), repr((f, t, tr)))
    f, t, tr = run(tk("hang_dang_ve", KHONG_CO), "hang dang ve")
    check("C3 inbound khong_co today at 2026-09-17 (KH01-A008)", (f, t) == ("2026-09-17", "2026-09-17"), repr((f, t, tr)))
finally:
    gio_vn.bay_gio, gio_vn.hom_nay = _KEEP_NOW

# ---------------------------------------------------------------- D: FIX3 (GS E582) classification lives in config, not in code names
# D1: material_demand is now in the figure-kind table as ke_hoach, so an
# open month keeps its full span (coverage is covered by B3/C1).
f, t, tr = run(tk("nhu_cau", {"kieu": "ky_lich", "nguyen_van": "this month", "don_vi": "thang", "vi_tri": "nay"}, ["demand_qty"]),
               "material demand this month")
check("D1 demand open month full (table ke_hoach)", (f, t) == ("2026-11-01", "2026-11-30"), repr((f, t, tr)))

# D2: warehouse_query is not in the figure-kind table, so the fallback
# resolves it on the warehouse axis: an open month is cut at today.
f, t, tr = run(tk("tra_kho", {"kieu": "ky_lich", "nguyen_van": "this month", "don_vi": "thang", "vi_tri": "nay"}),
               "warehouse lookup this month")
check("D2 unclassified entity falls back to kho (open month cut)", (f, t) == ("2026-11-01", "2026-11-04"), repr((f, t, tr)))

# D3: inventory khong_co keeps its no-period snapshot default (A6 shape,
# replayed here as the FIX3 config-driven exception).
f, t, tr = run(tk("ton_kho", KHONG_CO), "ton kho vat tu")
check("D3 inventory khong_co keeps no period (snapshot default)", (f, t) == (None, None), repr((f, t, tr)))

# D4: source check -- the fallback branches in tool_selector.py must not
# name any entity; classification comes from the ontology table and the
# entity config entry only.
_src = open(os.path.join(os.path.dirname(__file__), "..", "app", "planner", "tool_selector.py"), encoding="utf-8").read()
check("D4a no material_coverage name in tool_selector", "material_coverage" not in _src)
check("D4b no material_demand name in tool_selector", "material_demand" not in _src)
check("D4c no quoted inventory name in tool_selector", "'inventory'" not in _src and '"inventory"' not in _src)

# D5: config check -- the table and the snapshot flag carry the rules.
import yaml as _yaml  # noqa: E402
_ont = _yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "app", "config", "ontology.yaml"), encoding="utf-8"))
_tbl = ((_ont.get("khung") or {}).get("thoi_gian_loai_so") or {})
check("D5a table material_coverage is ke_hoach", _tbl.get("material_coverage") == "ke_hoach", repr(_tbl.get("material_coverage")))
check("D5b table material_demand is ke_hoach", _tbl.get("material_demand") == "ke_hoach", repr(_tbl.get("material_demand")))
_inv = ((_ont.get("entities") or {}).get("inventory") or {})
check("D5c inventory default_period is snapshot", _inv.get("default_period") == "snapshot", repr(_inv.get("default_period")))

# ---------------------------------------------------------------- E: future calendar period (GS E585(2)/E586)
# A whole future period stated on the ticket is kept, never asked back:
# actual figures keep the span in args and the "tuong_lai" mark so
# app._cau_ky_tuong_lai answers with the fixed not-yet sentence; planning
# tools run the whole span with no mark and no not-yet sentence. A future
# HoiLai without a span (an hour still ahead today) keeps the old shape.
import os as _os  # noqa: E402

for _k, _v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
               ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    _os.environ.setdefault(_k, _v)
try:
    from app import app as _appmod  # noqa: E402
except Exception:  # noqa: BLE001 - package machine without the LLM key module: the _cau checks below are skipped, the reconcile checks still run
    _appmod = None
    print("NOTE section E: app module unavailable here, _cau_ky_tuong_lai checks skipped")


def plan_of(ticket, text, ctx=None):
    obj = ta.to_legacy_obj(ticket)
    khung = kiem_khung(obj, text, ctx or {}) or {}
    tool = ts.tool_by_name(str(ticket.get("cong_cu") or "")) or {}
    plan = {"kind": "data", "tool": ticket.get("cong_cu"),
            "entity": tool.get("entity"), "args": {}, "khung": khung}
    ts._khung_luot.set(khung)
    ts._thoi_gian_luot.set(None)
    try:
        return ts.reconcile_with_text(plan, text, ctx or {})
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)


_THANG_SAU = {"kieu": "ky_lich", "nguyen_van": "thang sau", "don_vi": "thang", "vi_tri": "sau"}
_DEC = ("2026-12-01", "2026-12-31")

for _lbl, _tg, _txt, _loc in (
        ("E1 vi next month", dict(_THANG_SAU, nguyen_van="th\u00e1ng sau"), "s\u1ea3n l\u01b0\u1ee3ng th\u00e1ng sau", "vi"),
        ("E2 en next month", dict(_THANG_SAU, nguyen_van="next month"), "production next month", "en"),
        ("E3 ko next month", dict(_THANG_SAU, nguyen_van="\ub2e4\uc74c \ub2ec"), "\ub2e4\uc74c \ub2ec \uc0dd\uc0b0\ub7c9", "ko")):
    _p = plan_of(tk("san_luong", _tg, ["actual_production_qty"]), _txt)
    _a = _p.get("args") or {}
    _tr = _p.get("time_result") or {}
    check(_lbl + " keeps the whole span", (_a.get("from"), _a.get("to")) == _DEC, repr((_a, _tr)))
    check(_lbl + " mark carries the span", _tr.get("hoi_lai") == "tuong_lai"
          and (_tr.get("from"), _tr.get("to")) == _DEC, repr(_tr))
    check(_lbl + " fixed not-yet sentence", _appmod is None or bool(_appmod._cau_ky_tuong_lai(locale=_loc, today="2026-11-04", tool_plan=_p)))

_p = plan_of(tk("lich_san_xuat", dict(_THANG_SAU, nguyen_van="th\u00e1ng sau")), "l\u1ecbch s\u1ea3n xu\u1ea5t th\u00e1ng sau")
_a = _p.get("args") or {}
_tr = _p.get("time_result") or {}
check("E4 schedule next month keeps the whole span", (_a.get("from"), _a.get("to")) == _DEC, repr((_a, _tr)))
check("E4 schedule next month has no ask-back mark", not _tr.get("hoi_lai") and _tr.get("nguon") == "ky_tuong_lai", repr(_tr))
check("E4 schedule next month has no not-yet sentence",
      _appmod is None or _appmod._cau_ky_tuong_lai(locale="vi", today="2026-11-04", tool_plan=_p) is None)

_p = plan_of(tk("lich_san_xuat", {"kieu": "ky_lich", "nguyen_van": "tu\u1ea7n sau", "don_vi": "tuan", "vi_tri": "sau"}),
             "k\u1ebf ho\u1ea1ch s\u1ea3n xu\u1ea5t tu\u1ea7n sau")
_a = _p.get("args") or {}
_tr = _p.get("time_result") or {}
check("E5 production plan next week keeps the whole week (GS E586)",
      (_a.get("from"), _a.get("to")) == ("2026-11-09", "2026-11-15"), repr((_a, _tr)))
check("E5 production plan next week runs, no mark, no not-yet sentence",
      not _tr.get("hoi_lai") and (_appmod is None or _appmod._cau_ky_tuong_lai(locale="vi", today="2026-11-04", tool_plan=_p) is None), repr(_tr))

_p = plan_of(tk("hang_dang_ve", dict(_THANG_SAU, nguyen_van="th\u00e1ng sau")), "h\u00e0ng \u0111ang v\u1ec1 th\u00e1ng sau")
_a = _p.get("args") or {}
_tr = _p.get("time_result") or {}
check("E6 inbound next month keeps the whole span, no mark",
      (_a.get("from"), _a.get("to")) == _DEC and not _tr.get("hoi_lai"), repr((_a, _tr)))

_TG_20H = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 20h h\u00f4m nay", "ngay": {"vi_tri": "nay"},
           "bat_dau": "gio", "gio_bat_dau_nguyen_van": "20h", "ket_thuc": "bay_gio", "gio_ket_thuc_nguyen_van": ""}
f, t, tr = run(tk("san_luong", _TG_20H, ["actual_production_qty"]), "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 20h h\u00f4m nay")
check("E7 hour still ahead today keeps the old ask-back shape",
      (f, t) == (None, None) and tr == {"hoi_lai": "tuong_lai", "nguyen_van": "t\u1eeb 20h h\u00f4m nay",
                                         "phrase": "t\u1eeb 20h h\u00f4m nay"}, repr((f, t, tr)))

# ---------------------------------------------------------------- report
if LOI:
    print("HONG — %d loi / %d ca" % (len(LOI), TONG[0]))
    for l in LOI:
        print("SAI", l)
    sys.exit(1)
print("DAT — 0 loi / %d ca" % TONG[0])
