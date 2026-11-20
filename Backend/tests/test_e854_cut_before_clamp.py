# -*- coding: utf-8 -*-
"""E854: the open-period cut runs BEFORE the range clamp in DecisionEngine.decide.

GS E854/E855: an open period of actual figures is cut at today first, then
the clamp anchors on the post-cut 'to'; range_clamped.applied_from /
applied_to are the final filters range actually sent to MES, while
requested_from keeps the ticket value. Month limits and the min_from rule
(first day of the month months-1 before 'to') are unchanged.
Cases (today pinned to 2026-11-20 10:00 VN through gio_vn.bay_gio, the
same pin style as test_1b_open_period_cut / test_e759b; loss_time limit
3 months via RANGE_LIMIT_MONTHS_JSON, read on every clamp call):
  a) open loss_time year 2026 -> cut to 2026-11-20, then clamp anchored
     on that 'to': from 2026-09-01; the cat_pham_vi note in vi/en/ko
     names 2026-11-20 and never the future 2026-12-31.
  b) open Q4/2026 loss_time -> cut only, no range_clamped.
  c) closed loss_time year 2025 -> clamp exactly as before.
  d) future loss_time year 2027 -> current behaviour kept (recorded on
     the root before the fix): no cut, clamp anchors on 2027-12-31.
  e) planned figures (production_schedule: ontology khung.thoi_gian_
     loai_so at app/config/ontology.yaml maps it to ke_hoach, whose
     truc_ngay_loai_so entry has cat_ky_mo false) -> no cut, full year.
  f) production (default 12 months) open year 2026 -> cut, no clamp.
  g) open loss_time month 2026-11-01..11-30, inside the limit after the
     cut -> cut only, no range_clamped, so no cat_pham_vi note.
0 LLM / MES / DB. Run: python3 tests/test_e854_cut_before_clamp.py (from Backend).
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.dw import gio_vn  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

_REAL_BAY_GIO = gio_vn.bay_gio
_REAL_ENV = os.environ.get("RANGE_LIMIT_MONTHS_JSON")
gio_vn.bay_gio = lambda now=None: dt.datetime(2026, 11, 20, 10, 0, tzinfo=gio_vn.VN)
os.environ["RANGE_LIMIT_MONTHS_JSON"] = '{"loss_time": 3}'

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(entity, frm, to):
    plan = DecisionEngine().decide({"entity": entity, "intent": "statistic",
                                     "params": {"from": frm, "to": to}})
    f = plan.get("filters") or {}
    return (f.get("from"), f.get("to")), plan.get("range_clamped")


try:
    # a) open year, loss_time: cut first, clamp anchored on the cut 'to'.
    rng, rc = run("loss_time", "2026-01-01", "2026-12-31")
    check("a filters", rng == ("2026-09-01", "2026-11-20"), rng)
    check("a range_clamped final", rc == {"requested_from": "2026-01-01", "applied_from": "2026-09-01", "months": 3, "applied_to": "2026-11-20"}, rc)
    for loc in ("vi", "en", "ko"):
        note = ktl.cau("cat_pham_vi", loc, thang=rc["months"], tu=rc["applied_from"], den=rc["applied_to"], yeu_cau=rc["requested_from"])
        check("a note %s names cut to" % loc, "2026-11-20" in note and "2026-12-31" not in note, note)
    # b) open quarter, loss_time: cut only.
    rng, rc = run("loss_time", "2026-10-01", "2026-12-31")
    check("b filters", rng == ("2026-10-01", "2026-11-20"), rng)
    check("b no range_clamped", rc is None, rc)
    # c) closed year, loss_time: clamp as before.
    rng, rc = run("loss_time", "2025-01-01", "2025-12-31")
    check("c filters", rng == ("2025-10-01", "2025-12-31"), rng)
    check("c range_clamped", rc == {"requested_from": "2025-01-01", "applied_from": "2025-10-01", "months": 3, "applied_to": "2025-12-31"}, rc)
    # d) future year, actual figures: behaviour recorded on the root.
    rng, rc = run("loss_time", "2027-01-01", "2027-12-31")
    check("d filters (root behaviour)", rng == ("2027-10-01", "2027-12-31"), rng)
    check("d range_clamped (root behaviour)", rc == {"requested_from": "2027-01-01", "applied_from": "2027-10-01", "months": 3, "applied_to": "2027-12-31"}, rc)
    # e) planned figures, full open year: no cut, no clamp.
    rng, rc = run("production_schedule", "2026-01-01", "2026-12-31")
    check("e filters full period", rng == ("2026-01-01", "2026-12-31"), rng)
    check("e no range_clamped", rc is None, rc)
    # f) production, default 12 months, open year: cut, no clamp.
    rng, rc = run("production", "2026-01-01", "2026-12-31")
    check("f filters", rng == ("2026-01-01", "2026-11-20"), rng)
    check("f no range_clamped", rc is None, rc)
    # g) open month inside the limit after the cut: cut only.
    rng, rc = run("loss_time", "2026-11-01", "2026-11-30")
    check("g filters", rng == ("2026-11-01", "2026-11-20"), rng)
    check("g no range_clamped", rc is None, rc)
finally:
    gio_vn.bay_gio = _REAL_BAY_GIO
    if _REAL_ENV is None:
        os.environ.pop("RANGE_LIMIT_MONTHS_JSON", None)
    else:
        os.environ["RANGE_LIMIT_MONTHS_JSON"] = _REAL_ENV

print("HONG - %d loi / %d ca: %s" % (len(LOI), CA[0], LOI) if LOI else "DAT - 0 loi / %d ca" % CA[0])
sys.exit(1 if LOI else 0)
