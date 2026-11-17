# -*- coding: utf-8 -*-
"""KO-CCCC — unsupported-tool reply ('cccc') uses the question language.

The reply names the unsupported item (ten) and what Sun can show instead
(goi_y). Both come from ontology chua_co_cong_cu as (vi, en, ko) triples:
a Korean question must get the Korean name and suggestion, with no Latin
words except machine codes (CA01, OEE) and the fixed template words
(Sun, MES). A missing ko text falls back to English, never to empty.

Run: python tests/test_ko_unsupported_reply.py (from Backend).
"""
import os
import re
import sys
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner import domain_registry as DR  # noqa: E402
from app.planner.tool_selector import tra_loi_chua_co_cong_cu as f  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# (question, locale, key, name fragment, suggestion fragment)
CASES = [
    ("bao nhiêu serial", "vi", "dem_serial", "\u0111\u1ebfm s\u1ed1 serial", "s\u1ea3n l\u01b0\u1ee3ng ghi nh\u1eadn theo line"),
    ("how many serials today", "en", "dem_serial", "counting serial numbers", "recorded output per line"),
    ("\uc624\ub298 \uc2dc\ub9ac\uc5bc \uba87 \uac1c", "ko", "dem_serial", "\uc2dc\ub9ac\uc5bc \uac1c\uc218 \uc138\uae30", "\uae30\ub85d \uc0dd\uc0b0\ub7c9"),
    ("d\u1eebng m\u00e1y t\u1eeb 13h \u0111\u1ebfn 15h h\u00f4m qua", "vi", "khung_gio", "l\u1ecdc theo khung gi\u1edd", "s\u1ed1 li\u1ec7u theo ng\u00e0y"),
    ("output of line CA01 from 8:00 - 17:30 today", "en", "khung_gio", "filtering by a time window", "figures per day"),
    ("\uc624\ub298 8:00 - 17:30 CA01 \ub77c\uc778 \uc0dd\uc0b0\ub7c9", "ko", "khung_gio", "\ud558\ub8e8 \uc911 \uc2dc\uac04\ub300\ubcc4 \ud544\ud130", "\uc77c\uc790\ubcc4 \ub610\ub294 \uad50\ub300\ubcc4 \uc218\uce58"),
    ("th\u00f4ng s\u1ed1 m\u00e1y \u00e9p 3 h\u00f4m nay", "vi", "thong_so_may", "th\u00f4ng s\u1ed1 v\u1eadn h\u00e0nh", "th\u1eddi gian d\u1eebng m\u00e1y"),
    ("machine parameters of press 3", "en", "thong_so_may", "machine operating parameters", "downtime, OEE"),
    ("\uc624\ub298 machine parameters \uc54c\ub824\uc918", "ko", "thong_so_may", "\uc124\ube44 \uc6b4\uc804 \ud30c\ub77c\ubbf8\ud130", "\uac00\ub3d9 \uc911\ub2e8 \uc2dc\uac04"),
]

ALLOWED_LATIN = {"Sun", "MES", "CA01", "OEE"}

for q, loc, key, ten, goi_y in CASES:
    r = f(q, loc)
    check("%s %s -> key %s" % (loc, key, r and r[0]), r is not None and r[0] == key)
    if r:
        check("%s %s: name in reply" % (loc, key), ten in r[1])
        check("%s %s: suggestion in reply" % (loc, key), goi_y in r[1])
    if loc == "ko" and r:
        latin = {w for w in re.findall(r"[A-Za-z]{3,}", r[1])} - ALLOWED_LATIN
        check("ko %s: no Latin outside allowed codes (%s)" % (key, sorted(latin)), not latin)


# Fallback: an entry without the ko suggestion (as from a temporary yaml
# copy missing goi_y_ko) falls back to English instead of replying empty;
# same for a missing ko name.
BASE_ENTRY = {
    "khoa": "thong_so_may", "ten_vi": "th\u00f4ng s\u1ed1 v\u1eadn h\u00e0nh c\u1ee7a m\u00e1y",
    "ten_en": "machine operating parameters", "ten_ko": "\uc124\ube44 \uc6b4\uc804 \ud30c\ub77c\ubbf8\ud130",
    "goi_y_vi": "th\u1eddi gian d\u1eebng m\u00e1y, OEE ho\u1eb7c l\u1ecbch b\u1ea3o tr\u00ec c\u1ee7a m\u00e1y / line \u0111\u00f3",
    "goi_y_en": "downtime, OEE or the maintenance schedule of that machine / line",
    "goi_y_ko": "\ud574\ub2f9 \uc124\ube44 / \ub77c\uc778\uc758 \uac00\ub3d9 \uc911\ub2e8 \uc2dc\uac04, OEE \ub610\ub294 \uc815\ube44 \uc77c\uc815",
}
no_goi_y_ko = dict(BASE_ENTRY)
del no_goi_y_ko["goi_y_ko"]
with mock.patch.object(DR, "chua_co_cong_cu", return_value=no_goi_y_ko):
    r = f("machine parameters of press 3", "ko")
    check("fallback no goi_y_ko -> English suggestion, not empty",
          bool(r) and "downtime, OEE" in r[1] and "\ud655\uc778 \uac00\ub2a5\ud55c \ud56d\ubaa9:" in r[1])
no_ten_ko = dict(BASE_ENTRY)
del no_ten_ko["ten_ko"]
with mock.patch.object(DR, "chua_co_cong_cu", return_value=no_ten_ko):
    r = f("machine parameters of press 3", "ko")
    check("fallback no ten_ko -> English name, not empty",
          bool(r) and "machine operating parameters" in r[1])

if __name__ == "__main__":
    print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
