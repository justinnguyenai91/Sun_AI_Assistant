# -*- coding: utf-8 -*-
"""E904: dem_serial_service reads current_day_start() for rang_sang.

Expectations are hand-written from the ticket (de-bai.md), never copied
from product code: unset -> rang_sang keeps the old 06:00 results
(probed at 05:59/06:00/06:30) in moc_tu_sang, current_shift_start
(calendar path and loi_lich path) and _k1_frame; set '07:00' ->
rang_sang True at 06:30, False at 07:00 at all three places; set
'07:30' -> 07:29 True, 07:30 False (incl. _k1_frame, minute counts);
an explicit day_start ('06:00', 'factory_config') beats a '07:00'
context value. (B) gio_tu fallback / default_day_start() is unchanged
per GS E906 (day_start.py has no is_set; CAN-S2 asks for it).
Run from Backend: python3 tests/test_e904_dem_serial_day_start.py
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.ai import day_start, lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
DAY = date(2026, 11, 20)
fails = 0
n = 0


def check(name, cond, detail=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI  " + name + ("  -> %r" % (detail,) if detail else ""))


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def _utc(day, hhmm):
    return at(day, hhmm).astimezone(UTC)


def raw_seg(start, end):
    a, b = _utc(DAY, start), _utc(DAY, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": DAY.isoformat(), "state": "RUNNING",
            "process": {"code": "P-L1", "finalYn": "Y", "line": {"code": "L1"}},
            "shift": {"code": "D001001", "name": "SHIFT 1"},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


CAL = [lich_ca.doan_tu_api([raw_seg("06:00", "14:00"), raw_seg("14:00", "22:00")], DAY)]


def cal_rang(hhmm, day_start=None):
    return dss.current_shift_start(CAL, DAY, at(DAY, hhmm), day_start).get("rang_sang")


# ---------------------------------------------------------------- default (unset)
check("default moc 05:59 rang_sang True", dss.moc_tu_sang(None, DAY, at(DAY, "05:59")).get("rang_sang") is True)
check("default moc 06:00 rang_sang False", dss.moc_tu_sang(None, DAY, at(DAY, "06:00")).get("rang_sang") is False)
check("default moc 06:30 rang_sang False", dss.moc_tu_sang(None, DAY, at(DAY, "06:30")).get("rang_sang") is False)
check("default css loi 05:59 True", dss.current_shift_start(None, DAY, at(DAY, "05:59")).get("rang_sang") is True)
check("default css loi 06:00 False", dss.current_shift_start(None, DAY, at(DAY, "06:00")).get("rang_sang") is False)
check("default css loi 06:30 False", dss.current_shift_start(None, DAY, at(DAY, "06:30")).get("rang_sang") is False)
check("default k1 06:00 at 05:59 True", dss._k1_frame("", at(DAY, "05:59"), ("06:00", "factory_config")).get("rang_sang") is True)
check("default k1 06:00 at 06:00 False", dss._k1_frame("", at(DAY, "06:00"), ("06:00", "factory_config")).get("rang_sang") is False)
check("default css calendar 06:30 False", cal_rang("06:30") is False)

# ---------------------------------------------------------------- set '07:00'
_tok = day_start.set_day_start("07:00")
try:
    check("07:00 moc 06:30 True", dss.moc_tu_sang(None, DAY, at(DAY, "06:30")).get("rang_sang") is True)
    check("07:00 moc 07:00 False", dss.moc_tu_sang(None, DAY, at(DAY, "07:00")).get("rang_sang") is False)
    check("07:00 css loi 06:30 True", dss.current_shift_start(None, DAY, at(DAY, "06:30")).get("rang_sang") is True)
    check("07:00 css loi 07:00 False", dss.current_shift_start(None, DAY, at(DAY, "07:00")).get("rang_sang") is False)
    check("07:00 css calendar 06:30 True", cal_rang("06:30") is True)
    check("07:00 css calendar 07:00 False", cal_rang("07:00") is False)
    check("explicit 06:00 beats ctx 07:00 (k1 06:30 False)", dss._k1_frame("", at(DAY, "06:30"), ("06:00", "factory_config")).get("rang_sang") is False)
    check("explicit 06:00 beats ctx 07:00 (css loi 06:30 False)", dss.current_shift_start(None, DAY, at(DAY, "06:30"), ("06:00", "factory_config")).get("rang_sang") is False)
    check("explicit 06:00 beats ctx 07:00 (css cal 06:30 False)", cal_rang("06:30", ("06:00", "factory_config")) is False)
finally:
    day_start.reset(_tok)

# ---------------------------------------------------------------- set '07:30'
_tok = day_start.set_day_start("07:30")
try:
    check("07:30 moc 07:29 True", dss.moc_tu_sang(None, DAY, at(DAY, "07:29")).get("rang_sang") is True)
    check("07:30 moc 07:30 False", dss.moc_tu_sang(None, DAY, at(DAY, "07:30")).get("rang_sang") is False)
    check("07:30 k1 explicit 07:29 True", dss._k1_frame("", at(DAY, "07:29"), ("07:30", "factory_config")).get("rang_sang") is True)
    check("07:30 k1 explicit 07:30 False", dss._k1_frame("", at(DAY, "07:30"), ("07:30", "factory_config")).get("rang_sang") is False)
    check("07:30 css loi 07:29 True", dss.current_shift_start(None, DAY, at(DAY, "07:29")).get("rang_sang") is True)
    check("07:30 css loi 07:30 False", dss.current_shift_start(None, DAY, at(DAY, "07:30")).get("rang_sang") is False)
finally:
    day_start.reset(_tok)
check("reset restores default: moc 06:30 False", dss.moc_tu_sang(None, DAY, at(DAY, "06:30")).get("rang_sang") is False)

print("Passed: %d/%d" % (n - fails, n))
sys.exit(1 if fails else 0)
