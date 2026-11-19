# -*- coding: utf-8 -*-
"""KHOAN-DANHMUC-GUARD-V1: the LLM's danh_muc tool is kept (GS E243 1B.5).

A catalogue question whose wording carries a present-tense marker
("dang co" / "now") stays on danh_muc with no period, and the bare
follow-up stays on danh_muc too. A figures plan with a real period is
unaffected and stays on san_luong (E674 (c): the raw-text period case
below was dropped; the ticket-path equivalent is
test_e312_ts_s2.py::B5/B6 -- san_luong + a real khung gives from/to). 

All fixtures are hand-written for this test: hand-made questions and
frames. No sentence or figure comes from the real chat fixture.
Run: python tests/test_danh_muc_tool_kept.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


_NO_TG = {"kieu": "khong_co", "nguyen_van": ""}


def _plan(tool, chi=None, follow=False, objs=None):
    return {"kind": "data", "tool": tool, "entity": "catalogue" if tool == "danh_muc" else "production",
            "args": {"factory": "TMS"},
            "khung": {"thoi_gian": _NO_TG, "chi_so": chi or [], "doi_tuong": objs or [],
                      "tham_chieu_cau_truoc": follow}}


def _kept(result):
    args = result.get("args") or {}
    return result.get("tool") == "danh_muc" and "from" not in args and "to" not in args


check("DM kept tool vi present tense catalogue",
      _kept(ts.reconcile_with_text(_plan("danh_muc"), "cho mình xin tên danh mục máy đang có của DJVN đi", {})))
check("DM kept tool vi present tense catalogue TMS",
      _kept(ts.reconcile_with_text(_plan("danh_muc"), "máy đang có ở TMS", {})))
check("DM kept tool en present tense catalogue",
      _kept(ts.reconcile_with_text(_plan("danh_muc"), "list the machines we have now at DJVN", {})))
check("DM kept tool ko present tense catalogue",
      _kept(ts.reconcile_with_text(_plan("danh_muc"), "지금 있는 설비 목록 알려줘", {})))
check("DM kept tool bare follow-up after catalogue",
      _kept(ts.reconcile_with_text(
          _plan("danh_muc", follow=True), "danh sách máy móc ấy",
          {"factory_code": "TMS", "last_entity": "production",
           "last_time_from": "2026-11-13", "last_time_to": "2026-11-13"})))

# E674 (c): the figures case below was dropped -- it only tests the
# raw-text period-reading path (hand plan, khung khong_co, text
# 'san luong hom nay theo line'); reconcile (E312) reads the period
# only from khung.thoi_gian, never from text. Ticket-path equivalent:
# test_e312_ts_s2.py::B5 (san_luong + THANG9 frame -> 2026-09-01..30)
# and B6 (ky_lich this month -> 2026-11-01..04).

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
