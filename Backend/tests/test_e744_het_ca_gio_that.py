# -*- coding: utf-8 -*-
"""E744 (GS E744, GS E726) - het_ca / doi_ca take the REAL hours from the
segments kept by registered workDate (the entry of day D), never inferred
from the 06:00 mark or a fixed hour.

Hand-written expectations from the ticket (not copied from product code):
  (A) Night shift K2 (SHIFT 2) registered workDate D, two segments
      20:00 D -> 00:30 D+1 and 00:30 D+1 -> 08:00 D+1 (both kept by
      doan_tu_api in the SAME entry of day D, GS E736).
  (a) _het_ca_gio from the segment starting 20:00 follows the chain of
      that shift and returns the LAST segment's end: 08:00 on D+1.
      _het_ca_gio has no "now" argument, so nothing is capped: asked at
      21:00 D (still inside the shift) the real end is still 08:00 D+1.
      (The cap ket_hieu = min(end, now) lives in _doi_ca, pinned by (b2).)
  (b) 'ca 2 hom qua' asked at 10:00 D+1 through doi_moc: 20:00 D ->
      08:00 D+1. The second segment starts on calendar day D+1 but
      belongs to workDate D, so it must not be filtered out.
  (b2) Same shift asked at 21:00 D (still running): ket_hieu = now.
  (c) (B) K1 (SHIFT 1) 05:00 -> 13:00 D, single segment: het_ca 13:00,
      doi_ca 05:00 -> 13:00, dau_ca -> het_ca 05:00 -> 13:00.
  (d) Day shift 06:00 -> 18:00 plus night shift 18:00 -> 00:00 and
      00:00 -> 06:00 D+1: night het_ca = 06:00 D+1, the day shift is
      unchanged (06:00 -> 18:00, chains do not cross shifts).
  (e) Two lines with the same shift name but different hours: chains
      never merge across lines. _doi_ca keeps the current selection
      (earliest-starting candidate, kieu_thoi_gian._doi_ca) so it
      returns that line's own chain.
  (e2) Cross-line trap: line CA01 has ONLY 20:00 -> 00:30 D+1 in the
      entry of day D and line CA02 has ONLY 00:30 -> 08:00 D+1, same
      shift and shift name. The two segments join exactly in time, so
      a chain that ignored the line would run 20:00 -> 08:00; the real
      end for CA01 is 00:30 D+1, for both _het_ca_gio and _doi_ca.
  (e3) Line CA02 has its own two linked segments 20:00 -> 00:30 ->
      08:00 and line CA01 has one segment 00:30 -> 06:00, same shift.
      CA01 sorts first in the entry, so a chain that ignored the line
      would take CA01's 06:00 first; the real end for CA02 is 08:00.
  (f) Broken calendar / no segment: HoiLai / None exactly as before.
  (g)-(l) GS E747: _doi_trong_ngay accepts the chain end on D+1 for a
      shift frame only (H59: the shift belongs to its workDate D).
  (g) Night K2 'tu dau ca toi het ca' asked 21:00 D (dau_ca branch, not
      current_shift, so the end is not capped at now): D 20:00 -> D+1 08:00.
  (h) 'tu 21 gio toi het ca' on a night shift starting 21:00, asked
      22:00 D: 21:00 D -> 08:00 D+1 (order compared as (day, hour)).
  (i) Day shift 06:00 -> 18:00: unchanged, from == to, on both paths.
  (j) Chain end on D+2 (broken calendar) -> HoiLai het_ca_la, both paths.
  (k) Named hours 'tu 20 gio toi 7 gio' (not a shift): old behaviour
      exactly (khung_dao).
  (l) Empty calendar: HoiLai het_ca_la as before, on both paths.
  (m) GS E750 through the REAL reconcile_with_text path (V5): the
      resolved night-K2 mark (D 20:00 -> D+1 06:00, from the real
      doi_moc on the fake calendar) reaches args uncut at 23:00 D,
      02:00 D+1 and 05:59 D+1. reconcile has no calendar argument, so
      the mark is bridged in by stubbing kieu_thoi_gian.doi_moc, the
      exact function reconcile imports at call time; reconcile itself
      and _cut_open_period are the real code.
  (n) Control for (m): the same mark WITHOUT gio_tu/gio_den is still
      cut to the working day D at 02:00 D+1.

Run: python3 tests/test_e744_het_ca_gio_that.py (from Backend).
No network, no DB, 0$.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


D = date(2026, 10, 21)
D1 = D + timedelta(days=1)


def seg(line, code, name, start_day, start_hhmm, end_day, end_hhmm, work_day):
    a = datetime(start_day.year, start_day.month, start_day.day,
                 int(start_hhmm[:2]), int(start_hhmm[3:5]), tzinfo=VN)
    b = datetime(end_day.year, end_day.month, end_day.day,
                 int(end_hhmm[:2]), int(end_hhmm[3:5]), tzinfo=VN)
    return {"workDate": work_day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.astimezone(UTC).strftime("%H:%M:%S"),
            "endTime": b.astimezone(UTC).strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


def la_hoi_lai(r, ly_do=None):
    return type(r).__name__ == "HoiLai" and (ly_do is None or getattr(r, "ly_do", None) == ly_do)


def ca_frame(so, vi_tri):
    return {"kieu": "ca", "nguyen_van": "ca %d" % so, "ca_nguyen_van": "ca %d" % so,
            "ngay": {"vi_tri": vi_tri}}

# --------------------------------------------------------------- (a) + (b)
A = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
     seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D)]
entryA = lich_ca.doan_tu_api(A, D)
check("(a) precondition: both K2 segments kept in the entry of day D",
      len(entryA["doan"]) == 2, entryA["doan"])
check("(a) het_ca from 20:00 follows the chain to 08:00 D+1",
      KT._het_ca_gio(entryA, D, "20:00") == ("08:00", D1),
      KT._het_ca_gio(entryA, D, "20:00"))
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: entryA})
check("(b) ca 2 hom qua at 10:00 D+1 -> 20:00 D to 08:00 D+1",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "20:00", "08:00"), r)
r = KT.doi_moc(ca_frame(2, "nay"), D, at(D, 21), "san_xuat", lich={D: entryA})
check("(b2) ca 2 today at 21:00 (still running) -> ket_hieu = now 21:00",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "20:00", "21:00"), r)

# --------------------------------------------------------------- (c) K1
B = [seg("CA01", "D001001", "SHIFT 1", D, "05:00", D, "13:00", D)]
entryB = lich_ca.doan_tu_api(B, D)
check("(c) het_ca from 05:00 -> 13:00 same day",
      KT._het_ca_gio(entryB, D, "05:00") == ("13:00", D),
      KT._het_ca_gio(entryB, D, "05:00"))
r = KT.doi_moc(ca_frame(1, "nay"), D, at(D, 14), "san_xuat", lich={D: entryB})
check("(c) doi ca 1 -> 05:00 to 13:00",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "05:00", "13:00"), r)
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"},
               D, at(D, 14), "san_xuat", lich={D: entryB})
check("(c) dau_ca -> het_ca -> 05:00 to 13:00",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "05:00", "13:00"), r)


# --------------------------------------------------------------- (d) day + night
DD = [seg("CA01", "D001001", "SHIFT 1", D, "06:00", D, "18:00", D),
      seg("CA01", "D001002", "SHIFT 2", D, "18:00", D1, "00:00", D),
      seg("CA01", "D001002", "SHIFT 2", D1, "00:00", D1, "06:00", D)]
entryD = lich_ca.doan_tu_api(DD, D)
check("(d) het_ca from 18:00 follows the night chain to 06:00 D+1",
      KT._het_ca_gio(entryD, D, "18:00") == ("06:00", D1),
      KT._het_ca_gio(entryD, D, "18:00"))
check("(d) het_ca from 06:00 stays 18:00 (day shift does not chain into night)",
      KT._het_ca_gio(entryD, D, "06:00") == ("18:00", D),
      KT._het_ca_gio(entryD, D, "06:00"))
r = KT.doi_moc(ca_frame(1, "nay"), D, at(D, 19), "san_xuat", lich={D: entryD})
check("(d) doi ca 1 -> 06:00 to 18:00 unchanged",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "06:00", "18:00"), r)
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 7), "san_xuat", lich={D: entryD})
check("(d) doi ca 2 hom qua -> 18:00 D to 06:00 D+1",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "18:00", "06:00"), r)

# --------------------------------------------------------------- (e) two lines
E = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
     seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D),
     seg("CA02", "D001002", "SHIFT 2", D, "18:00", D, "22:00", D)]
entryE = lich_ca.doan_tu_api(E, D)
check("(e) het_ca from 20:00 uses the CA01 chain only -> 08:00 D+1",
      KT._het_ca_gio(entryE, D, "20:00") == ("08:00", D1),
      KT._het_ca_gio(entryE, D, "20:00"))
check("(e) het_ca from 18:00 uses the CA02 segment only -> 22:00 D",
      KT._het_ca_gio(entryE, D, "18:00") == ("22:00", D),
      KT._het_ca_gio(entryE, D, "18:00"))
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: entryE})
check("(e) doi ca 2 keeps the earliest line's own chain 18:00 -> 22:00, no cross-line merge",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "18:00", "22:00"), r)

# --------------------------------------------------------------- (e2) cross-line trap
E2 = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
      seg("CA02", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D)]
entryE2 = lich_ca.doan_tu_api(E2, D)
check("(e2) precondition: both cross-line segments kept in the entry of day D",
      len(entryE2["doan"]) == 2, entryE2["doan"])
check("(e2) het_ca from 20:00 on CA01 stops at its own end 00:30 D+1, no chain into CA02",
      KT._het_ca_gio(entryE2, D, "20:00") == ("00:30", D1),
      KT._het_ca_gio(entryE2, D, "20:00"))
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: entryE2})
check("(e2) doi ca 2 hom qua picks CA01 -> 20:00 to 00:30, not 08:00 of CA02",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "20:00", "00:30"), r)

# --------------------------------------------------------------- (e3) own chain wins
E3 = [seg("CA02", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
      seg("CA02", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D),
      seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "06:00", D)]
entryE3 = lich_ca.doan_tu_api(E3, D)
check("(e3) precondition: all three segments kept in the entry of day D",
      len(entryE3["doan"]) == 3, entryE3["doan"])
check("(e3) het_ca from 20:00 on CA02 follows its own chain to 08:00 D+1, not 06:00 of CA01",
      KT._het_ca_gio(entryE3, D, "20:00") == ("08:00", D1),
      KT._het_ca_gio(entryE3, D, "20:00"))
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: entryE3})
check("(e3) doi ca 2 hom qua picks CA02 -> 20:00 to 08:00, not 06:00 of CA01",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "20:00", "08:00"), r)

# --------------------------------------------------------------- (f) broken
check("(f) het_ca with no segment -> None",
      KT._het_ca_gio({"doan": []}, D, "20:00") is None
      and KT._het_ca_gio(lich_ca.doan_tu_api([], D), D, "20:00") is None
      and KT._het_ca_gio({"doan": "hong"}, D, "20:00") is None, None)
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: {"doan": []}})
check("(f) doi ca with an empty entry -> HoiLai ca_la", la_hoi_lai(r, "ca_la"), r)
r = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat")
check("(f) doi ca with no calendar -> HoiLai", la_hoi_lai(r), r)
try:
    KT._doi_trong_ngay({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca",
                        "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"},
                       D, at(D, 10), {D: {"doan": [], "dau_ca_ngay_lich": []}}, True)
    check("(f) dau_ca -> het_ca with an empty entry -> HoiLai het_ca_la", False)
except KT.HoiLai as e:
    check("(f) dau_ca -> het_ca with an empty entry -> HoiLai het_ca_la",
          e.ly_do == "het_ca_la", e.ly_do)

# --------------------------------------------------------------- (g)-(l) E747
D2 = D + timedelta(days=2)
H = [seg("CA01", "D001002", "SHIFT 2", D, "21:00", D1, "00:30", D),
     seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D)]
entryH = lich_ca.doan_tu_api(H, D)
check("(h) precondition: het_ca from 21:00 follows the chain to 08:00 D+1",
      KT._het_ca_gio(entryH, D, "21:00") == ("08:00", D1),
      KT._het_ca_gio(entryH, D, "21:00"))

# (g) dau_ca branch (not current_shift): the end is the real chain end.
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"},
               D, at(D, 21), "san_xuat", lich={D: entryA})
check("(g) dau_ca -> het_ca night K2 at 21:00 D -> from D to D+1, 20:00 -> 08:00",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "20:00", "08:00"), r)

# (h) gio branch: 21:00 D -> 08:00 D+1, no khung_dao.
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 21 gio toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "het_ca",
                "gio_bat_dau_nguyen_van": "21 gio"},
               D, at(D, 22), "san_xuat", lich={D: entryH})
check("(h) 21:00 -> het_ca night shift -> 21:00 D to 08:00 D+1",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "21:00", "08:00"), r)

# (i) Day shift: unchanged, from == to, on both het_ca paths.
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"},
               D, at(D, 19), "san_xuat", lich={D: entryD})
check("(i) dau_ca -> het_ca day shift -> 06:00 to 18:00, from == to == D",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "06:00", "18:00"), r)
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 6 gio sang toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "het_ca",
                "gio_bat_dau_nguyen_van": "6 gio sang"},
               D, at(D, 19), "san_xuat", lich={D: entryD})
check("(i) 06:00 -> het_ca day shift -> 06:00 to 18:00, from == to == D",
      isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den"))
      == (D.isoformat(), D.isoformat(), "06:00", "18:00"), r)

# (j) Broken calendar: one segment runs 20:00 D -> 08:00 D+2. The API
# builder (doan_tu_api) normalizes every segment end into the work day
# plus its spill, so a D+2 end can only arrive on a hand-made entry in
# the internal segment format — the guard must still reject it.
_segJ = {"line": "CA01", "ca": "D001002", "ten_ca": "SHIFT 2",
         "bat_dau": at(D, 20), "ket_thuc": at(D2, 8)}
entryJ = {"doan": [_segJ], "moc": at(D, 6), "dau_ca_ngay_lich": [_segJ]}
check("(j) precondition: chain end of the D+2 segment is 08:00 D+2",
      KT._het_ca_gio(entryJ, D, "20:00") == ("08:00", D2),
      KT._het_ca_gio(entryJ, D, "20:00"))
from app.adapters.dem_serial_service import moc_tu_sang as _moc_tu_sang  # noqa: E402
check("(j) precondition: first shift start of the fake entry is 20:00 from the calendar",
      _moc_tu_sang(entryJ, D, at(D, 21))["gio_tu"] == "20:00",
      _moc_tu_sang(entryJ, D, at(D, 21)))
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"},
               D, at(D, 21), "san_xuat", lich={D: entryJ})
check("(j) dau_ca -> het_ca ending D+2 -> HoiLai het_ca_la", la_hoi_lai(r, "het_ca_la"), r)
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 20 gio toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "het_ca",
                "gio_bat_dau_nguyen_van": "20 gio"},
               D, at(D, 21), "san_xuat", lich={D: entryJ})
check("(j) 20:00 -> het_ca ending D+2 -> HoiLai het_ca_la", la_hoi_lai(r, "het_ca_la"), r)

# (k) Named hours, not a shift frame: old behaviour exactly.
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 20 gio toi 7 gio",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "gio",
                "gio_bat_dau_nguyen_van": "20 gio", "gio_ket_thuc_nguyen_van": "7 gio"},
               D, at(D, 22), "san_xuat", lich={D: entryA})
check("(k) 20:00 -> 07:00 named hours (not a shift) -> HoiLai khung_dao as before",
      la_hoi_lai(r, "khung_dao"), r)

# (l) Empty calendar: ask-back as before, on both het_ca paths.
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"},
               D, at(D, 21), "san_xuat", lich={})
check("(l) dau_ca -> het_ca with no calendar entry -> HoiLai het_ca_la",
      la_hoi_lai(r, "het_ca_la"), r)
r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 21 gio toi het ca",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "het_ca",
                "gio_bat_dau_nguyen_van": "21 gio"},
               D, at(D, 22), "san_xuat", lich={D: {"doan": [], "dau_ca_ngay_lich": []}})
check("(l) 21:00 -> het_ca with an empty entry -> HoiLai het_ca_la",
      la_hoi_lai(r, "het_ca_la"), r)


# --------------------------------------------------------------- E750 cut
# GS E750: _cut_open_period cuts at the current WORKING day (H59 06:00 ->
# 06:00), and a period carrying resolved hours whose end is at or before
# 06:00 on the day after the working day is kept whole. Expectations are
# hand-written from the ticket; the clock is pinned through gio_vn.
from app.planner import tool_selector as TS  # noqa: E402
from app.planner.domain_registry import get_registry as _get_reg  # noqa: E402

_REG = _get_reg()
_PLAN_SX = {"entity": "production"}


def _cut(period, plan=None):
    return TS._cut_open_period(dict(period), plan or _PLAN_SX, None, _REG)


_REAL_BAY = gio_vn.bay_gio
try:
    # (E750-a) Night K2 whose fake calendar ends 06:00 D+1: the resolved
    # mark (real doi_moc path) is D 20:00 -> D+1 06:00.
    NA = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
          seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "06:00", D)]
    entryNA = lich_ca.doan_tu_api(NA, D)
    mark = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: entryNA})
    check("(E750-a) precondition: resolved night mark is D 20:00 -> D+1 06:00",
          isinstance(mark, dict) and (mark["from"], mark["to"], mark.get("gio_tu"), mark.get("gio_den"))
          == (D.isoformat(), D1.isoformat(), "20:00", "06:00"), mark)
    _per_a = {"from": mark["from"], "to": mark["to"], "gio_tu": mark["gio_tu"], "gio_den": mark["gio_den"]}
    for _day, _hh, _mm in ((D, 23, 0), (D1, 2, 0), (D1, 5, 59)):
        gio_vn.bay_gio = lambda now=None, _d=_day, _h=_hh, _m=_mm: at(_d, _h, _m)
        _out = _cut(_per_a)
        check("(E750-a) night frame ending 06:00 D+1 kept at %s %02d:%02d" % (_day, _hh, _mm),
              (_out.get("from"), _out.get("to"), _out.get("gio_tu"), _out.get("gio_den"))
              == (D.isoformat(), D1.isoformat(), "20:00", "06:00"), _out)
    # (E750-b) No-hour open period (this month): cut to the working day.
    _per_b = {"from": "2026-10-01", "to": "2026-10-31"}
    gio_vn.bay_gio = lambda now=None: at(D, 10)
    _out = _cut(_per_b)
    check("(E750-b) this month at 10:00 D -> to = D", _out.get("to") == D.isoformat(), _out)
    gio_vn.bay_gio = lambda now=None: at(D1, 2)
    _out = _cut(_per_b)
    check("(E750-b) this month at 02:00 D+1 -> to = D (working day), not D+1",
          _out.get("to") == D.isoformat(), _out)
    # (E750-c) A range ending on calendar today D+1, asked at 02:00 D+1:
    # it must not hand out the whole calendar day D+1; it cuts to D.
    gio_vn.bay_gio = lambda now=None: at(D1, 2)
    _out = _cut({"from": "2026-10-15", "to": D1.isoformat()})
    check("(E750-c) range to calendar today at 02:00 D+1 -> to = D, not D+1",
          _out.get("to") == D.isoformat(), _out)
    # (E750-d) Hours carried but the end is AFTER 06:00 D+1 of the current
    # working day (the real K2 of section (a): 20:00 -> 08:00 D+1): the
    # old cut still applies, to the working day.
    _per_d = {"from": D.isoformat(), "to": D1.isoformat(), "gio_tu": "20:00", "gio_den": "08:00"}
    gio_vn.bay_gio = lambda now=None: at(D, 23)
    _out = _cut(_per_d)
    check("(E750-d) frame ending 08:00 D+1 at 23:00 D -> cut to D",
          (_out.get("from"), _out.get("to")) == (D.isoformat(), D.isoformat()), _out)
    gio_vn.bay_gio = lambda now=None: at(D1, 2)
    _out = _cut(_per_d)
    check("(E750-d) frame ending 08:00 D+1 at 02:00 D+1 -> cut to D",
          (_out.get("from"), _out.get("to")) == (D.isoformat(), D.isoformat()), _out)
    # (E750-e) Planned figures are never cut (cat_ky_mo off), hours or not.
    gio_vn.bay_gio = lambda now=None: at(D1, 2)
    _out = _cut(_per_b, {"entity": "production_schedule"})
    check("(E750-e) planned figures keep the full month at 02:00 D+1",
          _out.get("to") == "2026-10-31", _out)
finally:
    gio_vn.bay_gio = _REAL_BAY


# --------------------------------------------------------------- E750 via reconcile (m)/(n)
# GS E750 / V5: the kept-hours law through the REAL reconcile_with_text.
# V4 called _cut_open_period directly, so dropping gio_tu/gio_den at the
# reconcile call site (tool_selector.py, the _cut = _cut_open_period call
# spreading **{k: ... for k in ("gio_tu", "gio_den") ...}) stayed green:
# no case went through that call. reconcile_with_text takes no calendar,
# so the resolved mark is bridged in by stubbing kieu_thoi_gian.doi_moc
# -- the exact function reconcile imports at call time -- with the mark
# the REAL doi_moc returns for the night K2 on the fake calendar below
# (segments 20:00 D -> 00:30 D+1 and 00:30 D+1 -> 06:00 D+1, workDate D).
# Reconcile itself, _cut_open_period and the pinned VN clock are real.
# No network, no LLM, no MES.
_NB = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
       seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "06:00", D)]
_entryNB = lich_ca.doan_tu_api(_NB, D)
_markNB = KT.doi_moc(ca_frame(2, "truoc"), D1, at(D1, 10), "san_xuat", lich={D: _entryNB})
check("(m) precondition: real doi_moc on the fake calendar gives D 20:00 -> D+1 06:00",
      isinstance(_markNB, dict) and (_markNB.get("from"), _markNB.get("to"),
      _markNB.get("gio_tu"), _markNB.get("gio_den"))
      == (D.isoformat(), D1.isoformat(), "20:00", "06:00"), _markNB)

_HOLDER = {}
_REAL_DOI_MOC = KT.doi_moc


def _reconcile_nb(now):
    KT.doi_moc = lambda tg, hn, bg, ls, lich=None: dict(_HOLDER["mark"])
    gio_vn.bay_gio = lambda now=None, _n=now: _n
    TS._khung_luot.set(None)
    TS._thoi_gian_luot.set(ca_frame(2, "truoc"))
    _plan = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {}}
    return TS.reconcile_with_text(_plan, "production of shift 2 yesterday", {}).get("args") or {}


try:
    _HOLDER["mark"] = _markNB
    for _now in (at(D, 23), at(D1, 2), at(D1, 5, 59)):
        _args = _reconcile_nb(_now)
        check("(m) reconcile keeps D..D+1 for the 06:00-ended night frame at %s" % _now.strftime("%d %H:%M"),
              (_args.get("from"), _args.get("to")) == (D.isoformat(), D1.isoformat()), _args)
    # (n) Control: the same resolved mark WITHOUT hours is still cut to
    # the working day (at 02:00 D+1 the working day is still D).
    _HOLDER["mark"] = {k: v for k, v in _markNB.items() if k not in ("gio_tu", "gio_den")}
    _args = _reconcile_nb(at(D1, 2))
    check("(n) reconcile cuts the no-hours mark to the working day D at 02:00 D+1",
          (_args.get("from"), _args.get("to")) == (D.isoformat(), D.isoformat()), _args)
finally:
    KT.doi_moc = _REAL_DOI_MOC
    gio_vn.bay_gio = _REAL_BAY
    TS._thoi_gian_luot.set(None)
    TS._khung_luot.set(None)


print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)

