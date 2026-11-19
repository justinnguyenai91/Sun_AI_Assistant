# -*- coding: utf-8 -*-
"""Shared day-part at range level (owner Q16, kho-du-lieu-MES.md).

Law, stated in words: an intraday hour range that carries an afternoon /
evening day-part on one end reads a bare hour (< 12) at the other end in
the same day-part, for the whole range: '7 to 8h toi' is 19:00-20:00, not
07:00-20:00. The day-part is taken from the other end's own ticket field
(gio_*_nguyen_van), never re-read from the question text. The shift holds
only when the shifted range still starts at or before its end on the same
day; when it would not ('9h to 2h chieu' would become 21:00-14:00), the
bare hour keeps its old reading. Both ends bare (the day-part word sits
only in the phrase, dropped by both spans) still asks back, and a range
ending at 'now' is unchanged.

The frames below are hand-written tickets (start span, end span, phrase)
calling doi_moc directly; expectations come from the law above, not from
the product code. Run: python tests/test_buoi_chung_khoang.py (from Backend).
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 10, 21)
NOW = datetime(2026, 10, 21, 23, 30, tzinfo=VN)
fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "-> %s" % (info,))


def frame(phrase, start_span, end_span=None):
    fr = {"kieu": "trong_ngay", "nguyen_van": phrase, "ngay": {"vi_tri": "nay"},
          "bat_dau": "gio", "gio_bat_dau_nguyen_van": start_span, "ket_thuc": "bay_gio"}
    if end_span is not None:
        fr["ket_thuc"], fr["gio_ket_thuc_nguyen_van"] = "gio", end_span
    return fr


def result(fr):
    r = KT.doi_moc(fr, DAY, NOW, "san_xuat")
    if isinstance(r, KT.HoiLai):
        return "ask:" + r.ly_do
    return (r.get("gio_tu"), r.get("gio_den"))


ASK = "ask:gio_la"
cases = [
    # The day-part sits on the end span; the bare start takes it.
    ("vi: bare start, evening end", frame("tu 7h den 8h toi nay", "7h", "8h toi"), ("19:00", "20:00")),
    ("vi: bare number start, afternoon end", frame("tu 2 den 4h chieu", "2", "4h chieu"), ("14:00", "16:00")),
    ("ko: bare start, PM suffix on end", frame("7\uc2dc\ubd80\ud130 9\uc2dc \uc624\ud6c4", "7\uc2dc", "9\uc2dc \uc624\ud6c4"), ("19:00", "21:00")),
    ("en: bare start, pm end", frame("7 to 9 pm", "7", "9 pm"), ("19:00", "21:00")),
    ("vi: bare start with minutes, evening end", frame("tu 7h30 den 8h toi", "7h30", "8h toi"), ("19:30", "20:00")),
    # The day-part sits on the start span; the bare end takes it.
    ("vi: evening start, bare end", frame("7h toi den 9h", "7h toi", "9h"), ("19:00", "21:00")),
    # Reverse: shifting the bare start would pass the end, so no shift.
    ("vi: bare start, afternoon end, shift would reverse", frame("tu 9h den 2h chieu", "9h", "2h chieu"), ("09:00", "14:00")),
    # Both ends carry their own day-part: nothing is shared or changed.
    ("vi: morning start, evening end", frame("tu 7h sang den 8h toi", "7h sang", "8h toi"), ("07:00", "20:00")),
    # Both spans bare, the day-part word only in the phrase: still asks back.
    ("vi: both spans bare, evening word in phrase only", frame("tu 7h den 8h toi", "7h", "8h"), ASK),
    # A range ending at 'now' keeps its old reading (CT-1211-04 shape).
    ("vi: evening start to now", frame("7h toi den gio", "7h toi"), ("19:00", "23:30")),
]
for name, fr, want in cases:
    got = result(fr)
    check(name, got == want, got)

print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
