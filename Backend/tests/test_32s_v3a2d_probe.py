# -*- coding: utf-8 -*-
"""MUSE-R-32S-V3A2D probe: open-ended shift start from yesterday evening.

Hand-written expectation from the brief: a line whose only known shift
start is an open (dau_ca_ngay_lich) start at 22:00 YESTERDAY, with no later
start on that line, must still be the running shift when asked at 00:30
TODAY: the resolved start is yesterday 22:00 and the end stays unknown
(None) -- no guessed end, no fallback frame. Entry construction follows
tests/test_32s_v3a_probe.py. Fake calendar, fixed clock; no network, no DB.
Run from Backend: python3 tests/test_32s_v3a2d_probe.py
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
DAY = date(2026, 11, 2)
YESTERDAY = DAY - timedelta(days=1)
FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def dau(line, name, start, day):
    """One dau_ca_ngay_lich entry: only a shift START is known, no end."""
    return {"line": line, "ten_ca": name, "ca": name,
            "bat_dau": at(day, start).astimezone(UTC)}


def entry(day, dau_ca=None):
    return {"ngay_sx": day, "doan": [], "dau_ca_ngay_lich": dau_ca or [], "ghi_chu": []}


YEST_ENTRY = entry(YESTERDAY, dau_ca=[dau("NIGHT1", "SHIFT 3", "22:00", YESTERDAY)])
TODAY_ENTRY = entry(DAY)
NOW = at(DAY, "00:30")

rows = dss._shift_rows_by_line([YEST_ENTRY, TODAY_ENTRY])
check("guard: yesterday 22:00 open start builds an open-ended row (end None)",
      any(r.get("fixed_start_at") == at(YESTERDAY, "22:00").replace(tzinfo=None)
          and r.get("fixed_end_at") is None and r.get("open_end") is True
          for r in rows.get("NIGHT1") or []), rows)

frame = dss.current_shift_start([YEST_ENTRY, TODAY_ENTRY], DAY, NOW,
                                ("06:00", "factory_config"))
per_line = {f.get("line"): f for f in frame.get("per_line") or [] if isinstance(f, dict)}
line_frame = per_line.get("NIGHT1") or {}
check("line NIGHT1 gets a per-line frame at 00:30 today", bool(line_frame), frame)
check("running shift start is yesterday 22:00 (not today, not a fallback hour)",
      line_frame.get("bat_dau_dt") == at(YESTERDAY, "22:00"), line_frame)
check("running shift end stays unknown (ket_thuc_dt is None)",
      line_frame.get("ket_thuc_dt") is None, line_frame)
check("frame source is the calendar (nguon == lich)",
      line_frame.get("nguon") == "lich", line_frame)
check("top-level frame agrees: start yesterday 22:00, end None",
      frame.get("bat_dau_dt") == at(YESTERDAY, "22:00") and frame.get("ket_thuc_dt") is None,
      frame)

print("%s \u2014 %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT[0]))
if FAILS:
    print("failed:", FAILS)
sys.exit(1 if FAILS else 0)
