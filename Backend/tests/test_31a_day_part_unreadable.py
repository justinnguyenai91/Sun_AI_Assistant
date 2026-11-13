# -*- coding: utf-8 -*-
"""3.1a (GS E192): an hour is read with its day-part word, never without it.

A day-part word the hour parser cannot read (config buoi_khong_doc: dem, trua,
Korean evening / night words) next to the hour was dropped by the shared hour
reader, so '10h dem' became 10:00 in the deterministic range fallback and a
model span '10h' inside '10h dem' became 10:00. Now the turn asks back.
A readable day-part word is NOT re-read from the phrase: unaccented 'toi' is both
'toi' (evening) and 'toi' (until), so 'tu 8h toi bay gio' with span '8h' stays 08:00.
Readable variants keep their reading: '2h chieu' 14:00, '7 pm' 19:00, Korean
PM prefix + 7 = 19:00. Questions are written for the test (E54).
Run: python tests/test_31a_day_part_unreadable.py (from Backend).
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 12)
NOW = datetime(2026, 11, 12, 23, 30, tzinfo=VN)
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


# Part 1: model frames through doi_moc (asked at 23:30).
ASK = "ask:gio_la"
cases = [
    ("10h dem whole span", frame("tu 10h dem den gio", "10h dem"), ASK),
    ("10h dem, span dropped the word", frame("tu 10h dem den gio", "10h"), ASK),
    ("10h đêm accented, span dropped the word", frame("từ 10h đêm đến giờ", "10h"), ASK),
    ("2h dem (= 02:00 or 14:00?) span dropped the word", frame("tu 2h dem toi gio", "2h"), ASK),
    ("12h trua, span dropped the word", frame("từ 12h trưa tới giờ", "12h"), ASK),
    ("Korean evening word before the hour", frame("저녁 7시부터 지금까지", "7시"), ASK),
    ("Korean night word before the hour", frame("밤 10시부터 지금까지", "10시"), ASK),
    ("English 'at night' after the hour", frame("from 10 at night until now", "10"), ASK),
    ("7h tối whole span -> 19:00", frame("7h tối đến giờ", "7h tối"), ("19:00", "23:30")),
    ("2h chieu -> 14:00", frame("tu 2h chieu toi gio", "2h chieu"), ("14:00", "23:30")),
    ("7 pm -> 19:00", frame("from 7 pm until now", "7 pm"), ("19:00", "23:30")),
    ("Korean PM prefix -> 19:00", frame("오후 7시부터 지금까지", "오후 7시"), ("19:00", "23:30")),
    ("unaccented 'toi' = until: span 8h stays 08:00", frame("tu 8h toi bay gio", "8h"), ("08:00", "23:30")),
    ("8h without any day-part word -> 08:00", frame("tu 8h toi bay gio", "8h"), ("08:00", "23:30")),
    ("end hour next to dem -> ask back", frame("tu 8h toi 11h dem", "8h toi", "11h"), ASK),
    ("end hour 9h toi whole span -> 21:00", frame("tu 2h chieu den 9h toi", "2h chieu", "9h toi"), ("14:00", "21:00")),
    ("span not found in phrase keeps its own reading", frame("since lunch", "13:00"), ("13:00", "23:30")),
]
for name, fr, want in cases:
    got = result(fr)
    check(name, got == want, got)

# Part 2: deterministic range fallback never pairs hours around an unreadable one.
check("range '10h dem den 2h sang' -> None (ask back)", KT.hour_range_in_text("từ 10h đêm đến 2h sáng") is None,
      KT.hour_range_in_text("từ 10h đêm đến 2h sáng"))
check("range '8h, 10h dem den 2h' -> None (no 8h-2h pairing)",
      KT.hour_range_in_text("tu 8h, 10h dem den 2h") is None, KT.hour_range_in_text("tu 8h, 10h dem den 2h"))
check("range Korean evening 7-9 -> None", KT.hour_range_in_text("저녁 7시부터 9시까지") is None)
rng = KT.hour_range_in_text("từ 2h chiều đến 5h chiều")
check("range 2h chieu - 5h chieu still read",
      isinstance(rng, dict) and rng.get("gio_bat_dau_nguyen_van") == "2h chiều"
      and rng.get("gio_ket_thuc_nguyen_van") == "5h chiều", rng)

# Part 3: an hour next to an unreadable day-part word is still clock evidence,
# so the caller asks back instead of falling through to a whole-day frame.
check("has_clock_hour('tu 10h dem toi gio')", KT.has_clock_hour(["tu 10h dem toi gio"]))
check("has_clock_hour('12h trua')", KT.has_clock_hour(["san luong tu 12h trua"]))
check("has_clock_hour('저녁 7시부터')", KT.has_clock_hour(["저녁 7시부터 생산량"]))
check("no clock hour in 'dem serial may 1'", not KT.has_clock_hour(["dem serial may 1"]))

# Part 4: the word list lives in config, not in code.
words = KT._cau_hinh_gio().get("buoi_khong_doc") or []
check("config buoi_khong_doc has dem/trua/Korean evening+night",
      all(w in words for w in ("đêm", "dem", "trưa", "trua", "저녁", "밤")), words)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
