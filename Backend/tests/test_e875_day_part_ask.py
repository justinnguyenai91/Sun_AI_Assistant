# -*- coding: utf-8 -*-
"""E875B: a bare hour range plus a today day-part phrase at the end of the
question (Korean "H-H today morning/afternoon/evening") must ask back (ASK),
not lose the day-part silently (NONE on the root) and not read as a whole day
or as a wrong hour window. Controls pin the neighbouring behaviour that must
not change: today alone is a whole-day marker, a day-part alone is a whole-day
marker, a day-part fused with the hour window stays a window, yesterday plus
a day-part already asks back, the Vietnamese/English equivalents keep their
root behaviour, and anchor-bound day-parts (E326) stay as they were.
Run: python tests/test_e875_day_part_ask.py from Backend."""
import datetime as dt
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402
import b65_8f_corpus as C  # noqa: E402

H = dt.date(2026, 10, 18)
TOTAL = [0]
FAILS = []


def check(name, cond, got=None):
    TOTAL[0] += 1
    if not cond:
        FAILS.append(name)
        print("FAIL:", name, "->", repr(got)[:200])


def kind(q):
    return C.phan_loai(te, q, H).split()[0]


def ask_elements(q):
    return [x for x in te.hieu_thoi_gian(q, H) if x["loai"] == "hoi_lai"]


TODAY = "\uC624\uB298"
DAY_PARTS = ["\uC624\uC804", "\uC624\uD6C4", "\uC800\uB141"]
RANGES = ["7-9", "1-3", "10-11"]

# Main cases: hour range + today + day-part at the end -> ASK via exactly one
# ask-back element carrying key "today"; find() must stay None (no period).
for rng in RANGES:
    for part in DAY_PARTS:
        q = "%s %s %s" % (rng, TODAY, part)
        check(q + " is ASK", kind(q) == "ASK", C.phan_loai(te, q, H))
        els = ask_elements(q)
        check(q + " one ask-back element with key today",
              len(els) == 1 and els[0]["key"] == "today" and els[0]["text"] == TODAY + " " + part, els)
        check(q + " find is None", te.find(q, H) is None, te.find(q, H))

# Control: hour range + today without a day-part -> whole day (CA), unchanged.
for rng in RANGES:
    q = "%s %s" % (rng, TODAY)
    check(q + " is CA", kind(q) == "CA", C.phan_loai(te, q, H))

# Control: a day-part phrase alone -> whole day (CA), unchanged.
for part in DAY_PARTS:
    q = "%s %s" % (TODAY, part)
    check(q + " alone is CA", kind(q) == "CA", C.phan_loai(te, q, H))
check("this morning alone is CA", kind("this morning") == "CA", C.phan_loai(te, "this morning", H))

# Control: a day-part fused with the hour window -> window (WIN), unchanged.
check("vi day-part window is WIN", C.phan_loai(te, "s\u00e1ng 7-9 h\u00f4m nay", H).startswith("WIN 07-09"),
      C.phan_loai(te, "s\u00e1ng 7-9 h\u00f4m nay", H))
check("en day-part window is WIN", C.phan_loai(te, "morning 7-9 today", H).startswith("WIN 07-09"),
      C.phan_loai(te, "morning 7-9 today", H))

# Control: hour range + yesterday + day-part -> ASK, unchanged.
for part in DAY_PARTS:
    q = "7-9 \uC5B4\uC81C %s" % part
    check(q + " is ASK", kind(q) == "ASK", C.phan_loai(te, q, H))

# Control: Vietnamese/English equivalents keep their root behaviour.
check("vi range + today is CA", kind("7-9 h\u00f4m nay") == "CA", C.phan_loai(te, "7-9 h\u00f4m nay", H))
check("en range + today is CA", kind("7-9 today") == "CA", C.phan_loai(te, "7-9 today", H))

# Control: anchor-bound day-parts (E326) are unchanged: "since this morning"
# still asks back through its existing element and gains no key-today
# ask-back element; the Korean "today morning from" form still yields no
# element and no period, exactly as on the root.
check("since this morning is ASK", kind("since this morning") == "ASK",
      C.phan_loai(te, "since this morning", H))
check("since this morning has no key-today ask-back element",
      all(x["key"] != "today" for x in ask_elements("since this morning")),
      ask_elements("since this morning"))
q_anchor_ko = "7-9 %s \uC544\uCE68\uBD80\uD130" % TODAY
check("ko anchor form has no ask-back element", ask_elements(q_anchor_ko) == [], ask_elements(q_anchor_ko))
check("ko anchor form find is None", te.find(q_anchor_ko, H) is None, te.find(q_anchor_ko, H))

print("Passed: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(1 if FAILS else 0)
