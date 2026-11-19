# -*- coding: utf-8 -*-
"""E736 (GS E736/E737/E739) — doan_tu_api keeps segments by registered
workDate; the planned-minutes paths keep the old numbers.

Hand-written expectations from the ticket (not copied from product code):
  (A) Night shift K2 (SHIFT 2) 20:00 D -> 08:00 D+1, registered workDate D,
      two segments 20:00 -> 00:30 D+1 and 00:30 -> 08:00 D+1. Segment 2 is
      tu 1110 -> den 1560 minutes from the 06:00 D anchor.
  (B) Shift K1 (SHIFT 1) 05:00 -> 13:00 on D, registered workDate D:
      tu -60 -> den 420 (a start in [00:00 D, 06:00 D) is legal at its
      real time).
  (c) Planned minutes (GS E736 temporary exception): the expected numbers
      are the REAL numbers measured on the root, not hand-guessed.
      Measured on root b0ad88ac5f5d by building the same fake items below
      and running, from Backend:
        python3 -c "lich_ca.phut_lam(lich_ca.doan_tu_api(A, D), at(D, 21))"
          -> da_qua 60.0, tong 270.0, ca_hien_tai 'SHIFT 2'
        python3 -c "lich_ca.nhip_ngay(lich_ca.doan_tu_api(A, D), at(D, 21))"
          -> {'CA01': {'da_qua': 60.0, 'tong_ngay': 270.0, 'trong_ca': True}}
        python3 -c "lich_ca.phut_lam(lich_ca.doan_tu_api(B, D), at(D, 9))"
          -> da_qua 0.0, tong 0.0, ca_hien_tai None
        python3 -c "lich_ca.nhip_ngay(lich_ca.doan_tu_api(B, D), at(D, 9))"
          -> {}
  (d) The dem_serial real path (fake service calendar -> _shift_rows_by_line
      -> shift_frame / current_shift_start) sees the full real times.
  (g) GS E739: the S2 line in _shift_rows_by_line (E711 merge branch) dates
      a dau_ca-only row by the entry's registered day, not by the start's
      calendar day; an entry without a registered day keeps the old rule.
  (h) GS E736 continuation: the real API back-dates the after-midnight
      segment of a night shift by one day, so its startDateTime reads
      00:30 on D while it really runs 00:30 -> 08:00 on D+1, right after
      the 20:00 -> 00:30 segment of the same shift. It must take the
      continuation position 1110, not a negative early start; a genuine
      05:00 start with no preceding segment keeps -60.

Run: python3 tests/test_e736_lich_ca_giu_doan.py (from Backend).
No network, no DB, 0$.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as DS  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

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


def rows_of(entry, line="CA01"):
    return DS._shift_rows_by_line(DS._calendar_entries(entry)).get(line) or []


# --------------------------------------------------------------- (a) night
A = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
     seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D)]
rA = lich_ca.doan_tu_api(A, D)
check("(a) both K2 segments kept, segment 2 tu/den = 1110/1560",
      [(x["tu"], x["den"]) for x in rA["doan"]] == [(840.0, 1110.0), (1110.0, 1560.0)],
      [(x["tu"], x["den"]) for x in rA["doan"]])
check("(a) segment 2 real start/end 00:30 D+1 -> 08:00 D+1",
      len(rA["doan"]) == 2 and rA["doan"][1]["bat_dau"] == at(D1, 0, 30).astimezone(UTC)
      and rA["doan"][1]["ket_thuc"] == at(D1, 8).astimezone(UTC), rA["doan"])
check("(a) total segment minutes = 720 (real)",
      sum(x["phut"] for x in rA["doan"]) == 720.0, rA["doan"])

# --------------------------------------------------------------- (b) early
B = [seg("CA01", "D001001", "SHIFT 1", D, "05:00", D, "13:00", D)]
rB = lich_ca.doan_tu_api(B, D)
check("(b) K1 segment kept with tu/den = -60/420",
      [(x["tu"], x["den"], x["phut"]) for x in rB["doan"]] == [(-60.0, 420.0, 480.0)],
      rB["doan"])
check("(b) K1 real start/end 05:00 D -> 13:00 D",
      len(rB["doan"]) == 1 and rB["doan"][0]["bat_dau"] == at(D, 5).astimezone(UTC)
      and rB["doan"][0]["ket_thuc"] == at(D, 13).astimezone(UTC), rB["doan"])

# --------------------------------------------------------------- (c) planned
# minutes keep the root numbers (GS E736 exception; measured, see docstring)
pl = lich_ca.phut_lam(rA, at(D, 21))
check("(c) A phut_lam 21:00 D = root numbers 60/270, SHIFT 2",
      (pl["da_qua"], pl["tong"], pl["ca_hien_tai"]) == (60.0, 270.0, "SHIFT 2"), pl)
nh = lich_ca.nhip_ngay(rA, at(D, 21))
check("(c) A nhip_ngay 21:00 D = root numbers 60/270 in shift",
      nh.get("CA01", {}).get("da_qua") == 60.0 and nh.get("CA01", {}).get("tong_ngay") == 270.0
      and nh.get("CA01", {}).get("trong_ca") is True, nh)
pl = lich_ca.phut_lam(rB, at(D, 9))
check("(c) B phut_lam 09:00 D = root numbers 0/0, no shift",
      (pl["da_qua"], pl["tong"], pl["ca_hien_tai"]) == (0.0, 0.0, None), pl)
nh = lich_ca.nhip_ngay(rB, at(D, 9))
check("(c) B nhip_ngay 09:00 D = root {}", nh == {}, nh)

# --------------------------------------------------------------- (d) dem_serial
rowsA = rows_of(rA)
check("(d) A one SHIFT 2 row 20:00 D -> 08:00 D+1 dated D",
      len(rowsA) == 1 and rowsA[0]["date"] == D.isoformat()
      and rowsA[0]["fixed_start_at"] == datetime(2026, 10, 21, 20, 0)
      and rowsA[0]["fixed_end_at"] == datetime(2026, 10, 22, 8, 0), rowsA)
m = DS.current_shift_start(rA, D, at(D1, 7))
check("(d) A current_shift 07:00 D+1 = SHIFT 2 from 20:00 D",
      (m.get("ten_ca"), m.get("gio_tu"), m.get("ngay")) == ("SHIFT 2", "20:00", D), m)
rowsB = rows_of(rB)
check("(d) B one SHIFT 1 row 05:00 -> 13:00 dated D (closed, real end)",
      len(rowsB) == 1 and rowsB[0]["date"] == D.isoformat()
      and rowsB[0]["fixed_start_at"] == datetime(2026, 10, 21, 5, 0)
      and rowsB[0]["fixed_end_at"] == datetime(2026, 10, 21, 13, 0), rowsB)
m = DS.current_shift_start(rB, D, at(D, 9))
check("(d) B current_shift 09:00 D = SHIFT 1 from 05:00",
      (m.get("ten_ca"), m.get("gio_tu")) == ("SHIFT 1", "05:00"), m)

# --------------------------------------------------------------- (e) broken
E = [seg("CA01", "D001001", "SHIFT 1", D, "08:00", D, "08:00", D)]
rE = lich_ca.doan_tu_api(E, D)
check("(e) degenerate segment (start == end) still dropped", rE["doan"] == [], rE["doan"])
OV = [seg("CA01", "D001001", "SHIFT 1", D, "08:00", D, "17:00", D),
      seg("CA01", "D001002", "SHIFT 2", D, "16:00", D, "20:00", D)]
rOV = lich_ca.doan_tu_api(OV, D)
check("(e) overlapping segments still drop the line", rOV["doan"] == [], rOV["doan"])

# --------------------------------------------------------------- (f) control
F = [seg("CA01", "D001001", "SHIFT 1", D, "06:00", D, "18:00", D),
     seg("CA01", "D001002", "SHIFT 2", D, "18:00", D1, "06:00", D)]
rF = lich_ca.doan_tu_api(F, D)
check("(f) control 06:00-18:00 / 18:00-06:00 unchanged",
      [(x["tu"], x["den"], x["phut"]) for x in rF["doan"]]
      == [(0.0, 720.0, 720.0), (720.0, 1440.0, 720.0)], rF["doan"])

# --------------------------------------------------------------- (g) E739
bd_g = at(D1, 0, 30).astimezone(UTC)
kt_g = at(D1, 8).astimezone(UTC)
entry_g = {"ngay_sx": D, "doan": [],
           "dau_ca_ngay_lich": [{"line": "L1", "ten_ca": "K3", "bat_dau": bd_g}],
           "ket_ca_ngay_lich": [{"line": "L1", "ten_ca": "K3", "bat_dau": bd_g, "ket_thuc": kt_g}]}
rg = DS._shift_rows_by_line([entry_g]).get("L1") or []
check("(g) dau_ca-only K3 row dated by registered day D, closed 00:30 -> 08:00 D+1",
      len(rg) == 1 and rg[0]["date"] == D.isoformat()
      and rg[0]["fixed_start_at"] == datetime(2026, 10, 22, 0, 30)
      and rg[0]["fixed_end_at"] == datetime(2026, 10, 22, 8, 0)
      and not rg[0].get("open_end"), rg)
entry_cu = {"doan": [],
            "dau_ca_ngay_lich": [{"line": "L1", "ten_ca": "K3", "bat_dau": bd_g}],
            "ket_ca_ngay_lich": [{"line": "L1", "ten_ca": "K3", "bat_dau": bd_g, "ket_thuc": kt_g}]}
rcu = DS._shift_rows_by_line([entry_cu]).get("L1") or []
check("(g) entry without a registered day keeps the old start-date rule (D+1)",
      len(rcu) == 1 and rcu[0]["date"] == D1.isoformat(), rcu)

# --------------------------------------------------------------- (h) E736
# continuation: the after-midnight segment back-dated by the API (its
# startDateTime reads 00:30 on D; it really runs 00:30 -> 08:00 on D+1,
# right after the 20:00 -> 00:30 segment of the same shift).
H = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
     seg("CA01", "D001002", "SHIFT 2", D, "00:30", D, "08:00", D)]
rH = lich_ca.doan_tu_api(H, D)
check("(h) back-dated continuation segment takes position 1110, not negative",
      [(x["tu"], x["den"]) for x in rH["doan"]] == [(840.0, 1110.0), (1110.0, 1560.0)],
      [(x["tu"], x["den"]) for x in rH["doan"]])
check("(h) continuation segment real start/end 00:30 D+1 -> 08:00 D+1",
      len(rH["doan"]) == 2 and rH["doan"][1]["bat_dau"] == at(D1, 0, 30).astimezone(UTC)
      and rH["doan"][1]["ket_thuc"] == at(D1, 8).astimezone(UTC), rH["doan"])
H2 = [seg("CA01", "D001001", "SHIFT 1", D, "05:00", D, "13:00", D)]
rH2 = lich_ca.doan_tu_api(H2, D)
check("(h) genuine 05:00 start with no preceding segment keeps -60",
      [(x["tu"], x["den"]) for x in rH2["doan"]] == [(-60.0, 420.0)], rH2["doan"])

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
