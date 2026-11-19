# -*- coding: utf-8 -*-
"""Score parsing of result lines with em dash or hyphen (GS E695(1)).

run_all.py _SCORE_RES accepts both "DAT \u2014 0 loi" (em dash U+2014) and
"DAT - 0 loi" (hyphen) between the verdict word and the error count.
Calls _score and _verdict directly; runs no child suite.

Run: python tests/test_e695_run_all_score_dash.py (from Backend).
Last line "DAT \u2014 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import run_all as ra  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


EM = "\u2014"
OK0 = "0 l\u1ed7i"

# _score: em dash (old behaviour, must keep working)
check("score em-dash DAT -> 0 loi", ra._score("DAT %s 0 loi" % EM) == OK0)
check("score em-dash HONG -> 2 loi", ra._score("HONG %s 2 loi" % EM) == "2 l\u1ed7i")
# _score: hyphen (the fix)
check("score hyphen DAT -> 0 loi", ra._score("DAT - 0 loi") == OK0)
check("score hyphen DAT with count -> 0 loi", ra._score("DAT - 0 loi / 18 ca") == OK0)
check("score hyphen CO LOI -> 3 loi", ra._score("CO LOI - 3 loi") == "3 l\u1ed7i")
check("score hyphen HONG -> 2 loi", ra._score("HONG - 2 loi") == "2 l\u1ed7i")
# _score: junk lines stay "?" as before
check("score DATA - 0 loi -> ?", ra._score("DATA - 0 loi") == "?")
check("score DAT-0 loi -> ?", ra._score("DAT-0 loi") == "?")
check("score xx loi -> ?", ra._score("xx loi") == "?")
# _score: ratio a/b unchanged
check("score ratio 5/5 kept", ra._score("5/5 ca dung") == "5/5")
# _verdict: DAT with either dash is OK, error counts with rc 0 are HONG
check("verdict em-dash DAT rc 0 -> OK", ra._verdict(0, "DAT %s 0 loi" % EM, False, False) == (True, OK0))
check("verdict hyphen DAT rc 0 -> OK", ra._verdict(0, "DAT - 0 loi / 18 ca", False, False) == (True, OK0))
check("verdict hyphen CO LOI rc 0 -> HONG 3 loi",
      ra._verdict(0, "CO LOI - 3 loi", False, False) == (False, "3 l\u1ed7i"))
check("verdict em-dash HONG rc 0 -> HONG 2 loi",
      ra._verdict(0, "HONG %s 2 loi" % EM, False, False) == (False, "2 l\u1ed7i"))
# _verdict: late / SAI lines unchanged
check("verdict late -> QUA GIO", ra._verdict(0, "DAT %s 0 loi" % EM, True, False) == (False, "QUA GIO"))
check("verdict SAI line -> 1 SAI",
      ra._verdict(0, "DAT %s 0 loi\nSAI some_case" % EM, False, False) == (False, "1 SAI"))
# _score / _verdict: last line wins (B05p)
check("score last line wins", ra._score("5/5 ca dung\nCO LOI - 2 loi") == "2 l\u1ed7i")
check("verdict last line wins",
      ra._verdict(0, "5/5 ca dung\nCO LOI - 2 loi", False, False) == (False, "2 l\u1ed7i"))

print("DAT \u2014 0 loi / %d ca" % CA[0] if not LOI else "HONG \u2014 %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
