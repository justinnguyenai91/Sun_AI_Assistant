# -*- coding: utf-8 -*-
"""E794 (M1 round 1): scan_count renders MANUAL rows and the no-data case.

Calls scan_count_service directly (count_scans + render) with fake readers:
0 LLM / 0 MES / 0 DB. Hand-written numbers; expected MANUAL / empty lines
are literal strings below (Korean written as \\u escapes), the machine
lines are pinned through the shared sc_* templates with hand-written
numbers, so a render that rewords or renumbers a machine line still fails.

- person station with manual_rows=3 / manual_qty=30: a separate MANUAL
  line appears and the (i) serial count is unchanged;
- machine-less station with (i)=0 and no MANUAL rows: the 'no scan data
  in this period' sentence replaces the '(i) 0 serial' line;
- machine station: (i), (ii) and gap lines stay verbatim, line by line.

Run (from Backend): python tests/test_e794_scan_manual.py
Last line "DAT - 0 loi / N ca".
"""
import asyncio
import io
import os
import sys
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import scan_count_service as scs  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def run(coro):
    return asyncio.run(coro)


VN7 = timezone(timedelta(hours=7))
T0 = datetime(2026, 10, 1, 6, 0, tzinfo=VN7)
T1 = datetime(2026, 10, 2, 6, 0, tzinfo=VN7)
PERSON = {"node_type": "work_station", "code": "WS9", "has_machine": False,
          "stations_without_machine": []}
MACHINE = {"node_type": "line", "code": "L1", "has_machine": True,
           "stations_without_machine": []}

# Literal expected lines, one per language (de-bai wording, not copied
# from any other test's table).
MANUAL_LINE = {
    "vi": "- Nh\u1eadp tay (MANUAL): 3 d\u00f2ng, t\u1ed5ng 30 s\u1ea3n ph\u1ea9m, KH\u00d4NG c\u1ed9ng v\u00e0o ngu\u1ed3n (i).",
    "en": "- Manual entries (MANUAL): 3 rows totalling 30 units, NOT added to source (i).",
    "ko": "- \uc218\uae30 \uc785\ub825(MANUAL): 3\ud589, \ud569\uacc4 30\uac1c, \ucd9c\ucc98 (i)\uc5d0 \ud3ec\ud568\ud558\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4.",
}
EMPTY_LINE = {
    "vi": "- Kh\u00f4ng c\u00f3 d\u1eef li\u1ec7u qu\u00e9t trong k\u1ef3 n\u00e0y.",
    "en": "- No scan data in this period.",
    "ko": "- \uc774 \uae30\uac04\uc5d0\ub294 \uc2a4\uce94 \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.",
}


def counted(serials, cutoff, manual_rows=0, manual_qty=0):
    return {"serials": serials, "unlabeled": 0, "manual_rows": manual_rows,
            "manual_qty": manual_qty, "dropped_rows": 0, "cutoff": cutoff,
            "snapshot": "x"}


def dw_of(value):
    async def _fn(a, b):
        return value
    return _fn


def manual_cases(lang):
    out = run(scs.count_scans("FAC01", PERSON, ["WS9"], [], T0, T1,
                              source1_dw=dw_of(counted(42, T1, manual_rows=3, manual_qty=30))))
    check(lang + "-manual-source1-keeps-serials-and-manual", out["source1"]["serials"] == 42
          and out["source1"]["manual_rows"] == 3 and out["source1"]["manual_qty"] == 30)
    check(lang + "-manual-gap-is-none", out["gap"] is None)
    txt = scs.render(out, lang)
    check(lang + "-manual-line-present", MANUAL_LINE[lang] in txt)
    check(lang + "-manual-line-after-source-i",
          MANUAL_LINE[lang] in txt and ktl.cau("sc_s1", lang, n=42) in txt
          and txt.index(MANUAL_LINE[lang]) > txt.index(ktl.cau("sc_s1", lang, n=42)))
    check(lang + "-manual-source-i-unchanged", ktl.cau("sc_s1", lang, n=42) in txt)
    check(lang + "-manual-not-added-to-source-i", "45 serial" not in txt and "72 serial" not in txt)


def empty_cases(lang):
    out = run(scs.count_scans("FAC01", PERSON, ["WS9"], [], T0, T1,
                              source1_dw=dw_of(counted(0, T1))))
    txt = scs.render(out, lang)
    check(lang + "-empty-sentence-present", EMPTY_LINE[lang] in txt)
    check(lang + "-empty-no-zero-serial-line", "0 serial" not in txt)
    check(lang + "-empty-no-manual-line", "MANUAL" not in txt)


def machine_cases(lang):
    out = run(scs.count_scans("FAC01", MACHINE, ["WS1"], [10], T0, T1,
                              source1_dw=dw_of(counted(100, T1)),
                              source2_dw=dw_of(counted(97, T1))))
    txt = scs.render(out, lang)
    lines = txt.split("\n")
    check(lang + "-machine-source-i-verbatim", lines[1] == ktl.cau("sc_s1", lang, n=100))
    check(lang + "-machine-source-ii-verbatim", lines[2] == ktl.cau("sc_s2", lang, n=97))
    check(lang + "-machine-gap-verbatim",
          lines[3] == ktl.cau("sc_gap", lang, sign="", gap=-3,
                             pct=ktl.cau("sc_gap_pct", lang, pct=-3.0)))
    check(lang + "-machine-no-manual-no-extra-line", "MANUAL" not in txt and len(lines) == 4)
    out2 = run(scs.count_scans("FAC01", MACHINE, ["WS1"], [10], T0, T1,
                               source1_dw=dw_of(counted(100, T1, manual_rows=5, manual_qty=12)),
                               source2_dw=dw_of(counted(97, T1))))
    txt2 = scs.render(out2, lang)
    check(lang + "-machine-with-manual-source-i-still-100",
          ktl.cau("sc_s1", lang, n=100) in txt2)
    check(lang + "-machine-with-manual-line-present",
          ktl.cau("sc_manual", lang, d=5, q=12) in txt2)


for _lang in ("vi", "en", "ko"):
    manual_cases(_lang)
    empty_cases(_lang)
    machine_cases(_lang)

print("DAT \u2014 0 loi / %d ca" % n if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, n))
sys.exit(1 if fails else 0)
