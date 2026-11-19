# -*- coding: utf-8 -*-
"""E711 (GS E711/E712) — the dem_serial direct path must see the REAL end
of a night shift that crosses the 06:00 production-day boundary.

Hand-written expectations from the ticket (GS E711, E703, E694):
`doan` of a production day stays clipped to 06:00 -> 06:00, so a
20:00 -> 08:00 night shift loses its 08:00 end there; the real end is
carried separately (lich_ca key `ket_ca_ngay_lich`) and
dem_serial_service._shift_rows_by_line restores it on the shift row.
Then (a) at 07:30 the running shift is still the night shift started
20:00 the day before, and (b) at 09:00 on a no-calendar day the direct
K1 frame starts at 08:00, the same number as shift_frame (E703). A
night shift ending 05:00 (not crossing 06:00) is unchanged, the
production-day `doan` minutes are unchanged, and a segment with no
endDateTime stays open-ended (E694).

Run: python3 tests/test_e711_lich_ca_ca_dem.py (from Backend).
No network, no DB.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import lich_ca  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import shift_frame  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


PREV = date(2026, 11, 18)
DAY = date(2026, 11, 19)
CFG = ("06:00", "factory_config")


def at_vn(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def _utc(day, hhmm):
    return at_vn(day, hhmm).astimezone(UTC)


def raw_seg(line, code, name, start, end, day):
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def entries(segs):
    """The two calendar entries the direct dem_serial path reads: the
    previous day's calendar and today's (empty when today has none)."""
    return [lich_ca.doan_tu_api(segs, PREV), lich_ca.doan_tu_api(segs, DAY)]


def rows_of(segs):
    by_line = dss._shift_rows_by_line(entries(segs))
    return sorted(by_line.get("L1") or [], key=lambda r: r["fixed_start_at"])


NIGHT = [raw_seg("L1", "D001001", "SHIFT 1", "08:00", "20:00", PREV),
         raw_seg("L1", "D001002", "SHIFT 2", "20:00", "08:00", PREV)]

# ------------------------------------------------ ket_ca_ngay_lich: the
# real ends ride in their own key, matched to the dau_ca starts.
ket = {x["ten_ca"]: x for x in lich_ca.doan_tu_api(NIGHT, PREV).get("ket_ca_ngay_lich") or []}
check("ket SHIFT 1: ends 20:00 PREV (same day)",
      ket.get("SHIFT 1", {}).get("ket_thuc") == at_vn(PREV, "20:00").astimezone(UTC), ket)
check("ket SHIFT 2: ends 08:00 DAY (real end past the 06:00 boundary)",
      ket.get("SHIFT 2", {}).get("ket_thuc") == at_vn(DAY, "08:00").astimezone(UTC), ket)

# ------------------------------------------------ (a) 07:30 DAY: still
# inside the night shift 20:00 PREV -> 08:00 DAY.
rows = rows_of(NIGHT)
night = [r for r in rows if r["shift"] == "SHIFT 2"]
check("(a) row SHIFT 2 is closed 20:00 PREV -> 08:00 DAY, not open-ended",
      len(night) == 1 and night[0]["fixed_start_at"] == datetime(2026, 11, 18, 20, 0)
      and night[0]["fixed_end_at"] == datetime(2026, 11, 19, 8, 0)
      and not night[0].get("open_end"), rows)
m = dss.current_shift_start(entries(NIGHT), DAY, at_vn(DAY, "07:30"), CFG)
check("(a) 07:30 current_shift = night shift, starts 20:00 PREV",
      m.get("ten_ca") == "SHIFT 2" and m.get("bat_dau_dt") == at_vn(PREV, "20:00")
      and m.get("gio_tu") == "20:00" and m.get("nguon") == "lich" and not m.get("k1"), m)

# ------------------------------------------------ (b) 09:00 DAY, no
# calendar today: direct K1 starts 08:00, same as shift_frame (E703).
m = dss.current_shift_start(entries(NIGHT), DAY, at_vn(DAY, "09:00"), CFG)
check("(b) 09:00 direct K1 starts 08:00 (night end), not 06:00",
      m.get("k1") is True and m.get("gio_tu") == "08:00"
      and m.get("bat_dau_dt") == at_vn(DAY, "08:00"), m)
hand = [{"factory_code": "TMS", "line_id": "L1", "process_id": None,
         "date": PREV.isoformat(), "shift": "SHIFT 2",
         "fixed_start_at": datetime(2026, 11, 18, 20, 0),
         "fixed_end_at": datetime(2026, 11, 19, 8, 0), "excluded": False}]
f = shift_frame.current_shift_frame(hand, factory="TMS", day=DAY,
                                    now=datetime(2026, 11, 19, 9, 0), day_start=CFG)
check("(b) shift_frame on hand rows agrees: K1 start 08:00",
      f["start"] == datetime(2026, 11, 19, 8, 0) and f["level"] == "k1", f)

# ------------------------------------------------ (c) night shift ends
# 05:00 (does not cross 06:00): nothing changes.
EARLY = [raw_seg("L1", "D001001", "SHIFT 1", "08:00", "20:00", PREV),
         raw_seg("L1", "D001002", "SHIFT 2", "20:00", "05:00", PREV)]
rows = rows_of(EARLY)
night = [r for r in rows if r["shift"] == "SHIFT 2"]
check("(c) row SHIFT 2 still ends 05:00 DAY",
      len(night) == 1 and night[0]["fixed_end_at"] == datetime(2026, 11, 19, 5, 0), rows)
m = dss.current_shift_start(entries(EARLY), DAY, at_vn(DAY, "04:30"), CFG)
check("(c) 04:30 current_shift = night shift from 20:00 PREV",
      m.get("ten_ca") == "SHIFT 2" and m.get("bat_dau_dt") == at_vn(PREV, "20:00"), m)
m = dss.current_shift_start(entries(EARLY), DAY, at_vn(DAY, "09:00"), CFG)
check("(c) 09:00 K1 keeps 06:00 (05:00 end is before the configured hour)",
      m.get("k1") is True and m.get("gio_tu") == "06:00", m)

# ------------------------------------------------ (d) production-day
# `doan` minutes of PREV are exactly the hand-computed ones: SHIFT 1
# 08:00-17:00 = [120, 660) 540 phut; SHIFT 2 segment 20:00-23:00 =
# [840, 1020) 180 phut; the 23:00 -> 08:00 segment is kept at its real
# times [1020, 1560) 540 phut — E736: segment kept by workDate (GS E736).
SPLIT = [raw_seg("L1", "D001001", "SHIFT 1", "08:00", "17:00", PREV),
         raw_seg("L1", "D001002", "SHIFT 2", "20:00", "23:00", PREV),
         raw_seg("L1", "D001002", "SHIFT 2", "23:00", "08:00", PREV)]
doan = lich_ca.doan_tu_api(SPLIT, PREV)["doan"]
check("(d) doan/phut of the production day: E736 segment kept by workDate (GS E736)",
      [(x["ten_ca"], x["tu"], x["den"], x["phut"]) for x in doan]
      == [("SHIFT 1", 120.0, 660.0, 540.0), ("SHIFT 2", 840.0, 1020.0, 180.0),
          ("SHIFT 2", 1020.0, 1560.0, 540.0)], doan)
rows = rows_of(SPLIT)
night = [r for r in rows if r["shift"] == "SHIFT 2"]
check("(d) split night segments: clipped doan row restored to the real 08:00 end",
      len(night) == 1 and night[0]["fixed_start_at"] == datetime(2026, 11, 18, 20, 0)
      and night[0]["fixed_end_at"] == datetime(2026, 11, 19, 8, 0), rows)
m = dss.current_shift_start(entries(SPLIT), DAY, at_vn(DAY, "07:30"), CFG)
check("(d) split form: 07:30 current_shift = night shift from 20:00 PREV",
      m.get("ten_ca") == "SHIFT 2" and m.get("bat_dau_dt") == at_vn(PREV, "20:00"), m)

# ------------------------------------------------ (e) no endDateTime:
# open-ended as before (E694).
NOEND = [{"workDate": PREV.isoformat(), "state": "RUNNING",
          "process": {"code": "P-L1", "finalYn": "Y", "line": {"code": "L1"}},
          "shift": {"code": "D001002", "name": "SHIFT 2"},
          "startDateTime": _utc(PREV, "20:00").strftime("%Y-%m-%dT%H:%M:%S.000Z"),
          "startTime": "13:00:00"}]
ket = lich_ca.doan_tu_api(NOEND, PREV).get("ket_ca_ngay_lich") or []
check("(e) ket_thuc is None when the API gives no endDateTime",
      len(ket) == 1 and ket[0]["ket_thuc"] is None, ket)
rows = rows_of(NOEND)
check("(e) row SHIFT 2 stays open-ended (fixed_end_at None, open_end)",
      len(rows) == 1 and rows[0]["fixed_end_at"] is None and rows[0].get("open_end") is True, rows)
m = dss.current_shift_start(entries(NOEND), DAY, at_vn(DAY, "07:30"), CFG)
check("(e) 07:30 falls back to K1 06:00, as on the root (E694)",
      m.get("k1") is True and m.get("gio_tu") == "06:00", m)

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
