# -*- coding: utf-8 -*-
"""
HF5 port (GS E547): a model span that drops a READABLE day-part word must
ask back when reading the hour with that word would change its value.
On prod a span '7h' inside 'tu 7h toi den gio' was read as 07:00 (it is
19:00), and a span '7' inside 'from 7 in the evening until now' as 07:00.
The word is never re-read to infer AM/PM: a span that already carries the
word keeps its reading, a dropped morning word that leaves the value
unchanged keeps the bare reading, and a word that is also a range
separator in separator position ('tu 8h toi bay gio') keeps 08:00.
Korean evening (in config buoi_khong_doc) already asks back on prod and
keeps doing so; no E447 port here. Word lists live in config
(thoi_gian_ghep.yaml), not in code. Questions are written for the test.
Run: python tests/test_hf5_day_part_port.py (from Backend).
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


ASK = "ask:gio_la"
cases = [
    ("vi '7h toi' dropped -> ask", frame("tu 7h toi den gio", "7h"), ASK),
    ("vi '2h chieu' dropped -> ask", frame("tu 2h chieu toi gio", "2h"), ASK),
    ("en '7 in the evening' dropped -> ask", frame("from 7 in the evening until now", "7"), ASK),
    ("en '7 pm' dropped -> ask", frame("from 7 pm until now", "7"), ASK),
    ("vi span carries '7h toi' -> 19:00", frame("7h toi den gio", "7h toi"), ("19:00", "23:30")),
    ("en span carries '7 in the evening' -> 19:00",
     frame("from 7 in the evening until now", "7 in the evening"), ("19:00", "23:30")),
    ("ko span carries pm prefix -> 19:00",
     frame("\uc624\ud6c4 7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "\uc624\ud6c4 7\uc2dc"), ("19:00", "23:30")),
    ("vi no day-part word -> 07:00", frame("tu 7h den gio", "7h"), ("07:00", "23:30")),
    ("vi '7h sang' dropped, value unchanged -> 07:00", frame("tu 7h sang den gio", "7h"), ("07:00", "23:30")),
    ("vi 'tu 8h toi bay gio' separator -> 08:00", frame("tu 8h toi bay gio", "8h"), ("08:00", "23:30")),
    ("ko evening word dropped -> still ask (prod)",
     frame("\uc800\ub141 7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "7\uc2dc"), ASK),
    ("ko pm prefix dropped -> ask", frame("\uc624\ud6c4 7\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0", "7\uc2dc"), ASK),
    ("en '7 am' dropped, value unchanged -> 07:00", frame("from 7 am until now", "7"), ("07:00", "23:30")),
    ("vi '12h chieu' dropped, value unchanged -> 12:00", frame("tu 12h chieu den gio", "12h"), ("12:00", "23:30")),
    ("end hour separator before now-word -> 08:00",
     frame("tu 7h sang den 8h toi bay gio", "7h sang", "8h"), ("07:00", "08:00")),
]
for name, fr, want in cases:
    got = result(fr)
    check(name, got == want, got)

# The word lists live in config, not in code.
cfg = KT._cau_hinh_gio()
check("config readable lists have toi/chieu/pm/in the evening",
      "toi" in ((cfg.get("hau_buoi") or {}).get("pm") or [])
      and "chieu" in ((cfg.get("hau_buoi") or {}).get("pm") or [])
      and "pm" in ((cfg.get("hau") or {}).get("pm") or [])
      and "in the evening" in ((cfg.get("hau_buoi") or {}).get("pm") or []), cfg.get("hau_buoi"))
check("config dau_khoang_gio has toi (separator head)", "toi" in (cfg.get("dau_khoang_gio") or []), cfg.get("dau_khoang_gio"))

# Config-driven separator: without the word in dau_khoang_gio, the same
# phrase asks back; with it restored, it reads 08:00 again.
_real_cfg = KT._cau_hinh_gio()
_fake_cfg = dict(_real_cfg)
_fake_cfg["dau_khoang_gio"] = [w for w in (_real_cfg.get("dau_khoang_gio") or []) if w != "toi"]
_real_fn = KT._cau_hinh_gio
try:
    KT._cau_hinh_gio = lambda: _fake_cfg
    check("config-driven: without toi in dau_khoang_gio, 'tu 8h toi bay gio' asks back",
          result(frame("tu 8h toi bay gio", "8h")) == ASK, result(frame("tu 8h toi bay gio", "8h")))
finally:
    KT._cau_hinh_gio = _real_fn
check("config restored: 'tu 8h toi bay gio' reads 08:00 again",
      result(frame("tu 8h toi bay gio", "8h")) == ("08:00", "23:30"), result(frame("tu 8h toi bay gio", "8h")))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
