# -*- coding: utf-8 -*-
"""3.1a (GS E192): an hour is read with its day-part word, never without it.

A day-part word the hour parser cannot read (config buoi_khong_doc: dem, trua,
Korean evening / night words) next to the hour was dropped by the shared hour
reader, so '10h dem' became 10:00 in the deterministic range fallback and a
model span '10h' inside '10h dem' became 10:00. Now the turn asks back.
A readable day-part word the span dropped is NOT re-read to infer AM/PM:
the turn asks back instead ('7h' inside '7h tối', '7' before 'in the evening',
a Korean evening prefix before the hour). A dropped morning word that leaves
the hour unchanged ('7h sang' is 07:00, a Korean morning prefix before 9 is
09:00) keeps the bare reading. Only a day-part word that is also a range-separator head, in separator
position, stays a bare hour: 'tu 8h toi bay gio' with span '8h' stays 08:00,
because the word there is 'until', not evening. Readable variants kept in the
span keep their reading: '2h chieu' 14:00, '7 pm' 19:00, Korean PM prefix + 7
= 19:00. Questions are written for the test (E54).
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
    ("12h trua, span dropped the word (E447: noon reads 12:00)", frame("từ 12h trưa tới giờ", "12h"), ("12:00", "23:30")),
    ("Korean evening word before the hour", frame("저녁 7시부터 지금까지", "7시"), ASK),
    ("Korean night word before the hour", frame("밤 10시부터 지금까지", "10시"), ASK),
    ("English 'at night' after the hour", frame("from 10 at night until now", "10"), ASK),
    ("7h tối whole span -> 19:00", frame("7h tối đến giờ", "7h tối"), ("19:00", "23:30")),
    ("2h chieu -> 14:00", frame("tu 2h chieu toi gio", "2h chieu"), ("14:00", "23:30")),
    ("7 pm -> 19:00", frame("from 7 pm until now", "7 pm"), ("19:00", "23:30")),
    ("Korean PM prefix -> 19:00", frame("오후 7시부터 지금까지", "오후 7시"), ("19:00", "23:30")),
    ("7h toi dropped, 'den gio' follows -> ask", frame("tu 7h toi den gio", "7h"), ASK),
    ("7h tối dropped -> ask", frame("từ 7h tối đến giờ", "7h"), ASK),
    ("2h chieu dropped -> ask", frame("tu 2h chieu toi gio", "2h"), ASK),
    ("7h sang dropped -> 07:00, am keeps the bare value", frame("tu 7h sang den gio", "7h"), ("07:00", "23:30")),
    ("7 in the evening dropped -> ask", frame("from 7 in the evening until now", "7"), ASK),
    ("7 pm dropped -> ask", frame("from 7 pm until now", "7"), ASK),
    ("Korean pm prefix dropped -> ask", frame("\uc624\ud6c4 7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "7\uc2dc"), ASK),
    ("Korean am prefix dropped -> 07:00, am keeps the bare value", frame("\uc624\uc804 7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "7\uc2dc"), ("07:00", "23:30")),
    ("span keeps 'in the evening' -> 19:00", frame("from 7 in the evening until now", "7 in the evening"), ("19:00", "23:30")),
    ("span keeps jeonyeok -> 19:00", frame("\uc800\ub141 7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "\uc800\ub141 7\uc2dc"), ("19:00", "23:30")),
    ("no day-part word, 'tu 7h den gio' -> 07:00", frame("tu 7h den gio", "7h"), ("07:00", "23:30")),
    ("end hour 9h toi dropped -> ask", frame("tu 2h chieu den 9h toi", "2h chieu", "9h"), ASK),
    ("12h sang dropped -> ask, 00:00 vs 12:00", frame("tu 12h sang den gio", "12h"), ASK),
    ("12h chieu dropped -> 12:00, pm keeps the bare value", frame("tu 12h chieu den gio", "12h"), ("12:00", "23:30")),
    ("Korean am range, start span keeps buteo -> 09:00-11:00", frame("\uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0", "9\uc2dc\ubd80\ud130", "11\uc2dc"), ("09:00", "11:00")),
    ("unaccented 'toi' = until: span 8h stays 08:00", frame("tu 8h toi bay gio", "8h"), ("08:00", "23:30")),
    ("8h without any day-part word -> 08:00", frame("tu 8h toi bay gio", "8h"), ("08:00", "23:30")),
    ("end hour next to dem -> ask back", frame("tu 8h toi 11h dem", "8h toi", "11h"), ASK),
    ("end hour 9h toi whole span -> 21:00", frame("tu 2h chieu den 9h toi", "2h chieu", "9h toi"), ("14:00", "21:00")),
    ("end hour range-head before now-word -> 08:00", frame("tu 7h sang den 8h toi bay gio", "7h sang", "8h"), ("07:00", "08:00")),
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
rng_ko = KT.hour_range_in_text("\uc800\ub141 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0")
check("range Korean evening 7-9 reads, start span keeps the word (E447)",
      isinstance(rng_ko, dict) and rng_ko.get("gio_bat_dau_nguyen_van") == "\uc800\ub141 7\uc2dc", rng_ko)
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
check("config buoi_khong_doc has dem/night, not trua/evening (E447)",
      all(w in words for w in ("đêm", "dem", "\ubc24")) and "trưa" not in words and "trua" not in words
      and "\uc800\ub141" not in words, words)
check("config buoi_trua_12 has trua/noon (E447)",
      all(w in (KT._cau_hinh_gio().get("buoi_trua_12") or []) for w in ("trưa", "trua", "noon", "\uc815\uc624")))
pm_truoc = (KT._cau_hinh_gio().get("truoc") or {}).get("pm") or []
pm_hau = (KT._cau_hinh_gio().get("hau_buoi") or {}).get("pm") or []
check("config readable pm lists have jeonyeok (E447)",
      "\uc800\ub141" in pm_truoc and "\uc800\ub141" in pm_hau)

# Part 5: the separator-head branch reads dau_khoang_gio from config, not
# from a hardcoded word. With the word removed from dau_khoang_gio, the
# same phrase must ask back: the word is then only a day-part word.
_real_cfg = KT._cau_hinh_gio()
_fake_cfg = dict(_real_cfg)
_fake_cfg["dau_khoang_gio"] = [w for w in (_real_cfg.get("dau_khoang_gio") or []) if w != "toi"]
_orig_cau_hinh_gio = KT._cau_hinh_gio
KT._cau_hinh_gio = lambda: _fake_cfg
try:
    check("config-driven: without the word in dau_khoang_gio, 'tu 8h toi bay gio' asks back",
          result(frame("tu 8h toi bay gio", "8h")) == ASK, result(frame("tu 8h toi bay gio", "8h")))
finally:
    KT._cau_hinh_gio = _orig_cau_hinh_gio
check("config restored: 'tu 8h toi bay gio' reads 08:00 again",
      result(frame("tu 8h toi bay gio", "8h")) == ("08:00", "23:30"), result(frame("tu 8h toi bay gio", "8h")))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
