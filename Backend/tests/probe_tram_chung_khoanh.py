# -*- coding: utf-8 -*-
"""KHOAN-TRAM-CHUNG-KHOANH-V1 (M4, KHOANH, $0) — probe: where does a bare
type word ('o tram' / 'at the station' / station) go?

0 LLM: hand tickets through the production path (to_legacy_obj + kiem_khung
+ tool_selector.select), same scaffolding as tests/test_dem1_generic_object.py.
Run: python tests/probe_tram_chung_khoanh.py (from Backend).
"""
import asyncio
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kk  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402

CTX = {"factory_code": "TMS"}
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    print(("PASS " if cond else "SAI  ") + name + ("" if got is None else " -> %r" % (got,)))
    if not cond:
        fails += 1


def _ticket(doi_tuong=None, tool="dem_serial", tham_chieu="khong"):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["so_serial"],
            "doi_tuong": doi_tuong or [], "tham_chieu": tham_chieu, "thieu": []}


def _run(ticket, cau, ctx):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    return legacy, _kk(legacy, cau, dict(ctx))


def _plan_select(ticket, cau, ctx):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    kh = _kk(legacy, cau, dict(ctx))
    luot = {"obj": copy.deepcopy(legacy), "loi": None}
    if kh:
        luot["khung"] = kh
    _old_enabled = ts.ENABLED
    _old_khung = ts.khung_luot()
    ts.ENABLED = True
    ts._khung_luot.set(kh)
    try:
        return asyncio.run(ts.select(cau, dict(ctx), luot=luot))
    finally:
        ts.ENABLED = _old_enabled
        ts._khung_luot.set(_old_khung)


def _wide(plan, tool="dem_serial"):
    a = (plan or {}).get("args") or {}
    return (bool(plan) and plan.get("kind") == "data" and plan.get("tool") == tool
            and a.get("factory") == "TMS"
            and not any(a.get(k) for k in ("equipment", "line", "process", "model", "code", "stock"))
            and not (plan.get("missing") or []))


def _show(name, legacy, kh, plan):
    print("  %s | khung_doi_tuong=%r | legacy=%r | plan=%r"
          % (name, None if kh is None else kh.get("doi_tuong"),
             (legacy.get("loai_cau"), legacy.get("missing")),
             None if not plan else (plan.get("kind"), plan.get("tool"),
                                    plan.get("missing"), plan.get("args"))))


def _case(name, cau, ticket, assert_wide=None, assert_clarify_may=False,
          assert_data_no_missing=False):
    legacy, kh = _run(ticket, cau, CTX)
    plan = _plan_select(ticket, cau, CTX)
    _show(name, legacy, kh, plan)
    if assert_wide is True:
        check(name + ": plan data factory-wide", _wide(plan), plan)
        check(name + ": ticket stays du_lieu", legacy.get("loai_cau") == "du_lieu", legacy.get("loai_cau"))
    if assert_clarify_may:
        check(name + ": khung None (rewritten hoi_lai)", kh is None, kh)
        check(name + ": legacy hoi_lai [doi_tuong]",
              legacy.get("loai_cau") == "hoi_lai" and legacy.get("missing") == ["doi_tuong"], legacy)
        # 1B-G2: a decidable clarify becomes a data plan missing the key
        # (test_dem1_generic_object.py only asserts missing == ["may"]).
        check(name + ": plan data missing [may]",
              bool(plan) and plan.get("kind") == "data" and plan.get("missing") == ["may"], plan)
    if assert_data_no_missing:
        check(name + ": plan data, no missing",
              bool(plan) and plan.get("kind") == "data" and not (plan.get("missing") or []), plan)


# A. DO reproduction: LLM dropped the bare type word (doi_tuong=[], thieu=[]).
_case("A1 vi tram dropped", "Đếm số serial đã quét ở trạm hôm nay TMS", _ticket(), assert_wide=True)
_case("A2 en station dropped", "How many serials were scanned at the station today in TMS", _ticket(), assert_wide=True)
_case("A3 ko station dropped",
      "\uc624\ub298 TMS \uc2a4\ud14c\uc774\uc158\uc5d0\uc11c \uc2a4\uce94\ud55c \uc2dc\ub9ac\uc5bc\uc740 \uba87 \uac1c\uc608\uc694?",
      _ticket(), assert_wide=True)
# A1b. Same question as a follow-up (tham_chieu=cau_truoc): reported only.
_case("A1b vi tram dropped follow-up", "Đếm số serial đã quét ở trạm hôm nay TMS",
      _ticket(tham_chieu="cau_truoc"))

# B. Contrast: LLM kept the bare type word.
_case("B1 vi tram kept", "Đếm số serial đã quét ở trạm hôm nay TMS",
      _ticket(doi_tuong=[{"nguyen_van": "trạm", "loai": "tram"}]), assert_clarify_may=True)
_case("B2 en station kept", "How many serials were scanned at the station today in TMS",
      _ticket(doi_tuong=[{"nguyen_van": "station", "loai": "tram"}]), assert_clarify_may=True)
_case("B3 ko station kept",
      "\uc624\ub298 TMS \uc2a4\ud14c\uc774\uc158\uc5d0\uc11c \uc2a4\uce94\ud55c \uc2dc\ub9ac\uc5bc\uc740 \uba87 \uac1c\uc608\uc694?",
      _ticket(doi_tuong=[{"nguyen_van": "\uc2a4\ud14c\uc774\uc158", "loai": "tram"}]), assert_data_no_missing=True)
# C. Controls: no type word at all.
_case("C1 vi no type word", "đếm serial hôm nay TMS", _ticket(), assert_wide=True)
_case("C2 en no type word", "how many serials were scanned today in TMS", _ticket(), assert_wide=True)
_case("C3 ko no type word",
      "\uc624\ub298 TMS\uc5d0\uc11c \uc2a4\uce94\ud55c \uc2dc\ub9ac\uc5bc\uc740 \uba87 \uac1c\uc608\uc694?",
      _ticket(), assert_wide=True)
# D. Named controls.
_case("D1 vi tram 3", "Đếm số serial đã quét ở trạm 3 hôm nay TMS",
      _ticket(doi_tuong=[{"nguyen_van": "trạm 3", "loai": "tram"}]))
_case("D2 vi machine code", "Đếm số serial đã quét ở máy TMS-022-0001 hôm nay TMS",
      _ticket(doi_tuong=[{"nguyen_van": "TMS-022-0001", "loai": "may"}]))
# E. Bare 'kho': tool requires no object of that kind -> E484 (a).
_case("E1 vi kho dropped", "Đếm số serial đã quét ở kho hôm nay TMS", _ticket())
_case("E2 vi kho kept", "Đếm số serial đã quét ở kho hôm nay TMS",
      _ticket(doi_tuong=[{"nguyen_van": "kho", "loai": "kho"}]))

print("PROBE DONE fails=%d total=%d" % (fails, total))
sys.exit(0 if fails == 0 else 1)

