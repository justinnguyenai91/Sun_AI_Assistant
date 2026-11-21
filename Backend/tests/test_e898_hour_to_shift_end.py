# -*- coding: utf-8 -*-
"""KHOAN-E898 (GS E898): an hour -> het_ca frame reaches tier 4.

BAO-KHOANH-E897M2: 'tu 20h hom qua den het ca' (trong_ngay, bat_dau=gio,
ket_thuc=het_ca) always asked back het_ca_la: tier 1 has no shift calendar,
so doi_moc raises het_ca_la, and tool_selector._time_window_for_frame only
read the start hour from a doi_moc mark, which exists only when doi_moc
succeeds. The dau_ca -> het_ca counterpart already reached tier 4 with the
symbolic window {start: current_shift/dau_ca, end: het_ca, day}.

Fix pinned here (tool_selector only): when doi_moc asked back with exactly
het_ca_la, the start hour is read from the frame itself with the shared
kieu_thoi_gian reader and het_ca stays a symbol for tier 4 to resolve from
the MES calendar, like dau_ca -> het_ca. Any other ask-back reason, or an
unreadable hour/day, keeps the old ask-back.

Expectations are hand-written from the ticket (D = 2026-11-21, no MES/LLM).
Run: cd Backend && python3 tests/test_e898_hour_to_shift_end.py
"""
import copy
import io
import os
import sys
from datetime import date, datetime

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.planner import thoi_gian_ghep as TG  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

VN = gio_vn.VN
D = date(2026, 11, 21)
DM = D.fromordinal(D.toordinal() - 1)
FAILS = []
TOTAL = [0]


def check(name, cond, extra=""):
    TOTAL[0] += 1
    if cond:
        print("  ok", name)
    else:
        FAILS.append(name)
        print("  SAI", name, "|", extra)


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


def reconcile(tg, text):
    real = gio_vn.bay_gio
    gio_vn.bay_gio = lambda *a, **k: at(D, 10)
    try:
        TS._khung_luot.set(None)
        TS._thoi_gian_luot.set(tg)
        plan = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {}}
        out = TS.reconcile_with_text(plan, text, {})
        TS._thoi_gian_luot.set(None)
        return out.get("time_result") or {}, out.get("args") or {}
    finally:
        gio_vn.bay_gio = real


def hour_ticket(phrase, span):
    tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
                doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
    tk["thoi_gian"].update({"kieu": "trong_ngay", "nguyen_van": phrase,
                            "vi_tri": "truoc", "bat_dau": "gio",
                            "ket_thuc": "het_ca",
                            "gio_bat_dau_nguyen_van": span})
    return tk


WANT = {"start": "2026-11-20T20:00+07:00", "end": "het_ca", "day": "2026-11-20",
        "detail": "trong_ngay:gio-het_ca"}

# ------------------------------------------------- (a) real path, vi/en/ko
print("== (a) hour -> het_ca on the real path ==")
for label, text, phrase, span in (
        ("vi", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 20h h\u00f4m qua \u0111\u1ebfn h\u1ebft ca c\u1ee7a line CA01",
         "t\u1eeb 20h h\u00f4m qua \u0111\u1ebfn h\u1ebft ca", "20h"),
        ("en", "output from 8pm yesterday to end of shift for line CA01",
         "from 8pm yesterday to end of shift", "8pm"),
        ("ko", "\uc5b4\uc81c 20\uc2dc\ubd80\ud130 \uad50\ub300 \uc885\ub8cc\uae4c\uc9c0 CA01 \ub77c\uc778\uc758 \uc0dd\uc0b0\ub7c9",
         "\uc5b4\uc81c 20\uc2dc\ubd80\ud130 \uad50\ub300 \uc885\ub8cc\uae4c\uc9c0", "20\uc2dc")):
    tk = hour_ticket(phrase, span)
    kh = hieu_cau.kiem_khung(ta.to_legacy_obj(copy.deepcopy(tk), question=text), text, {})
    tg = (kh or {}).get("thoi_gian") if isinstance(kh, dict) else None
    check("A frame survives ticket -> kiem_khung: " + label,
          isinstance(tg, dict) and tg.get("kieu") == "trong_ngay"
          and tg.get("bat_dau") == "gio" and tg.get("ket_thuc") == "het_ca"
          and tg.get("gio_bat_dau_nguyen_van") == span
          and (tg.get("ngay") or {}).get("vi_tri") == "truoc", tg)
    if not isinstance(tg, dict):
        continue
    tr, args = reconcile(tg, text)
    check("A no more het_ca_la ask-back: " + label, "hoi_lai" not in tr, tr)
    check("A window start 2026-11-20T20:00+07:00 end het_ca: " + label,
          (args.get("time_window") or {}).get("start") == WANT["start"]
          and (args.get("time_window") or {}).get("end") == "het_ca"
          and (args.get("time_window") or {}).get("day") == "2026-11-20"
          and (args.get("time_window") or {}).get("detail") == WANT["detail"]
          and (args.get("from"), args.get("to")) == ("2026-11-20", "2026-11-20"), args)

# (a) control: a plain day range still resolves as before.
_tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
             doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"].update({"kieu": "khoang", "nguyen_van": "t\u1eeb 3/11 \u0111\u1ebfn 9/11",
                         "tu_nguyen_van": "3/11", "den_nguyen_van": "9/11"})
_text = "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 3/11 \u0111\u1ebfn 9/11 c\u1ee7a line CA01"
_kh = hieu_cau.kiem_khung(ta.to_legacy_obj(copy.deepcopy(_tk), question=_text), _text, {})
_tg = (_kh or {}).get("thoi_gian") if isinstance(_kh, dict) else None
_tr, _args = reconcile(_tg, _text) if isinstance(_tg, dict) else ({}, {})
check("A control day range 3/11..9/11 still resolves",
      "hoi_lai" not in _tr and (_args.get("from"), _args.get("to")) == ("2026-11-03", "2026-11-09"), (_tr, _args))
check("A control day range writes no time_window", "time_window" not in _args, _args)


# ------------------------------------------------- (b) unchanged shapes
print("== (b) unchanged windows ==")
_tr, _args = reconcile({"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca h\u00f4m qua t\u1edbi h\u1ebft ca",
                        "ngay": {"vi_tri": "truoc"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"}, "x")
check("B dau_ca -> het_ca keeps its symbolic window",
      "hoi_lai" not in _tr and _args.get("time_window") == {
          "start": "dau_ca", "end": "het_ca", "day": "2026-11-20",
          "detail": "trong_ngay:dau_ca-het_ca",
          "phrase": "t\u1eeb \u0111\u1ea7u ca h\u00f4m qua t\u1edbi h\u1ebft ca"}, _args)
_tr, _args = reconcile({"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 7h t\u1edbi gi\u1edd",
                        "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "bay_gio",
                        "gio_bat_dau_nguyen_van": "7h"}, "x")
check("B gio -> bay_gio unchanged",
      "hoi_lai" not in _tr and _args.get("time_window") == {
          "start": "2026-11-21T07:00+07:00", "end": "bay_gio", "day": "2026-11-21",
          "detail": "trong_ngay:gio", "phrase": "t\u1eeb 7h t\u1edbi gi\u1edd"}, _args)
_tr, _args = reconcile({"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 7h \u0111\u1ebfn 9h",
                        "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "gio",
                        "gio_bat_dau_nguyen_van": "7h", "gio_ket_thuc_nguyen_van": "9h"}, "x")
check("B gio -> gio unchanged",
      "hoi_lai" not in _tr and _args.get("time_window") == {
          "start": "2026-11-21T07:00+07:00", "end": "2026-11-21T09:00+07:00",
          "day": "2026-11-21", "detail": "trong_ngay:gio",
          "phrase": "t\u1eeb 7h \u0111\u1ebfn 9h"}, _args)

# ------------------------------------------------- (c) ask-back kept
print("== (c) ask-back kept ==")
_tr, _args = reconcile({"kieu": "trong_ngay", "nguyen_van": "t\u1eeb l\u00fac \u0111\u00f3 \u0111\u1ebfn h\u1ebft ca",
                        "ngay": {"vi_tri": "truoc"}, "bat_dau": "gio", "ket_thuc": "het_ca",
                        "gio_bat_dau_nguyen_van": "l\u00fac \u0111\u00f3"}, "x")
check("C unreadable start hour still asks gio_la",
      _tr.get("hoi_lai") == "gio_la", _tr)
check("C unreadable start hour writes no window", "time_window" not in _args, _args)
_tr, _args = reconcile({"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ng\u00e0y l\u00e0m vi\u1ec7c h\u00f4m qua t\u1edbi h\u1ebft ca",
                        "ngay": {"vi_tri": "truoc"}, "bat_dau": "dau_ngay_lam_viec",
                        "ket_thuc": "het_ca"}, "x")
check("C het_ca without a gio start still asks ket_thuc_la",
      _tr.get("hoi_lai") == "ket_thuc_la", _tr)
check("C het_ca without a gio start writes no window", "time_window" not in _args, _args)
_tg = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 20h h\u00f4m qua \u0111\u1ebfn h\u1ebft ca",
       "ngay": {"vi_tri": "truoc"}, "bat_dau": "gio", "ket_thuc": "het_ca",
       "gio_bat_dau_nguyen_van": "20h"}


def _win(reason):
    try:
        return TS._time_window_for_frame(_tg, None, D, reason)
    except TypeError:
        return None


check("C window helper opens only for het_ca_la",
      _win("het_ca_la") is not None
      and (_win("het_ca_la") or {}).get("start") == WANT["start"],
      _win("het_ca_la"))
check("C window helper stays closed for another reason",
      _win("gio_la") is None)
check("C window helper stays closed with no reason",
      TS._time_window_for_frame(_tg, None, D) is None)

# ------------------------------------------------- (e) GS E898 comparison
print("== (e) new window travels to tier 4 like dau_ca -> het_ca ==")
_new = {"start": "2026-11-20T20:00+07:00", "end": "het_ca", "day": "2026-11-20"}
_old = {"start": "dau_ca", "end": "het_ca", "day": "2026-11-20"}
check("E new window reaches tier 4 with a resolved start and het_ca end",
      TG.khung_tu_args({"time_window": _new}) == {"bat_dau": "2026-11-20T20:00+07:00", "ket_thuc": "het_ca"},
      TG.khung_tu_args({"time_window": _new}))
check("E dau_ca window reaches tier 4 with het_ca end (control)",
      TG.khung_tu_args({"time_window": _old}) == {"bat_dau": "dau_ca", "ket_thuc": "het_ca"},
      TG.khung_tu_args({"time_window": _old}))

print()
passed = TOTAL[0] - len(FAILS)
if FAILS:
    print("test_e898_hour_to_shift_end HONG - %d loi / tong %d: %s" % (len(FAILS), TOTAL[0], FAILS))
    print("Passed: %d/%d" % (passed, TOTAL[0]))
    sys.exit(1)
print("Passed: %d/%d" % (passed, TOTAL[0]))
