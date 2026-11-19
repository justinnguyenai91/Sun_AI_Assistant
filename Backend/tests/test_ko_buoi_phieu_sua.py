# -*- coding: utf-8 -*-
"""KHOAN-KO-BUOI-PHIEU-SUA-V1-L2 (M4, vong SUA 1, GS E447): day-part of an
hour range reaches MES.

L1: a day-part word written once at the end of the range covers BOTH ends:
the ticket copies it onto both hour spans, and the check anchors a span
through a range connector plus the other hour (hieu_cau._neo_gio_noi_khoang).
L2: '12 gio trua' / '12 noon' / jeong-o 12si = 12:00, other hours with trua
stay unread. L3: jeonyeok / evening = afternoon-evening (+12 under 12).
L4: an overnight window (22-02) still asks back: the tool takes same-day
from/to only, so khung_dao is kept.

Two ticket shapes per sentence, both with the day-part on both ends:
  (C)  legacy path, as the THIETKE probe measured it (adapter converts the
       flat ticket once, then kiem + _doi_trong_ngay);
  (L1) flat path, the shape the spec schema returns (ngay: {vi_tri}), which
       pins the connector-joined anchor on the flat frame itself.
Forms (A)/(B) keep the probe's verdicts (no silent misread); the one change
is vi3-B, which now reads its morning window correctly (09-11) because the
join also anchors a morning start -- a correct read, not a misread.

en2 ('between 1 and 3 in the afternoon') stays HOI-LAI on purpose: 'and' is
not in L1's connector list, and adding it to dau_khoang_gio would let the
DET rescue read 01:00-15:00 silently. S2 decides (see XONG.txt).

SUA 2 (M4, vong SUA 2): (A) a span copied with its range marker reads as
the bare hour (_parse_gio strips dau_khoang_gio + dau_moc_keo_dai from the
same config source, only when the as-typed parse fails); (B) the
ontology description now says a day-part written once, at the start OR at
the end, is copied onto the other span, and the ko contrast example is a
buteo..kkaji range; the DO tickets below prove the copied shape reads,
and the un-copied shapes still ask back (no code spreading, E442);
(C) reconcile_with_text never fills whole-day args from find() when the
ticket's time_result carries hoi_lai.

SUA 3 (M4, vong SUA 3): the real en3 ticket asked back on the short path
(a hand-made khong_ro fed into reconcile) but answered the WHOLE DAY on
the real path: the frame check dropped the rejected trong_ngay frame, so
no hoi_lai ever reached reconcile and find() read 'today'. _kiem_khung
now keeps the ask-back verdict for a stated frame whose phrase the
sentence contains, so guard C fires on the full path too.

0 LLM / MES / DB. Fixed now 2026-11-17 22:30, as the probe. Run:
PYTHONPATH=Backend python3 Backend/tests/test_ko_buoi_phieu_sua.py.
Korean/Vietnamese text is written with \\u escapes (BAI 59).
"""
import copy
import io
import json
import os
import sys
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn as gv  # noqa: E402  (SUA 3: expected yesterday)
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402  (SUA 2 C: reconcile)

TODAY = date(2026, 11, 17)
BAY_GIO = datetime(2026, 11, 17, 22, 30)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


def _verdict(kq):
    if kq.get("gio_tu") and kq.get("gio_den"):
        return "%s-%s" % (kq["gio_tu"][:2], kq["gio_den"][:2])
    return "CA-NGAY"


def _doi(cleaned):
    """Cleaned trong_ngay frame -> 'HH-HH' or 'HOI-LAI'."""
    if not isinstance(cleaned, dict) or cleaned.get("kieu") in ("khong_ro", "khong_co"):
        return "HOI-LAI"
    try:
        return _verdict(kt._doi_trong_ngay(cleaned, TODAY, BAY_GIO, lich=None, cat=False))
    except kt.HoiLai:
        return "HOI-LAI"
    except Exception as exc:  # noqa: BLE001 - a crash is a wrong verdict, not a pass
        return "LOI:%r" % (exc,)


def verdict_legacy(cau, phrase, vi_tri, start, end):
    flat = {"kieu": "trong_ngay", "nguyen_van": phrase, "vi_tri": vi_tri,
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": start,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": end}
    legacy = ta._legacy_thoi_gian(flat, ta._ontology_doc())
    return _doi(hc.kiem_khung_thoi_gian({"thoi_gian": legacy}, cau))


def verdict_flat(cau, phrase, vi_tri, start, end):
    flat = {"kieu": "trong_ngay", "nguyen_van": phrase, "ngay": {"vi_tri": vi_tri},
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": start,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": end}
    return _doi(hc.kiem_khung_thoi_gian({"thoi_gian": flat}, cau))


def phai_giu_flat(name, cau, frame):
    got = hc.kiem_khung_thoi_gian({"thoi_gian": frame}, cau)
    check(name, isinstance(got, dict) and got.get("kieu") == "trong_ngay", got)


# (id, sentence, phrase, vi_tri, A-start, A-end, B-start, B-end,
#  C-start, C-end, expected C/L1 verdict)
CASES = [
    ("vi1", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 6 \u0111\u1ebfn 8 gi\u1edd t\u1ed1i qua",
     "t\u1eeb 6 \u0111\u1ebfn 8 gi\u1edd t\u1ed1i qua", "truoc",
     "6", "8 gi\u1edd", "6 gi\u1edd t\u1ed1i", "8 gi\u1edd",
     "6 gi\u1edd t\u1ed1i", "8 gi\u1edd t\u1ed1i", "18-20"),
    ("vi2", "t\u1eeb 1 \u0111\u1ebfn 3 gi\u1edd chi\u1ec1u nay",
     "t\u1eeb 1 \u0111\u1ebfn 3 gi\u1edd chi\u1ec1u nay", "nay",
     "1", "3 gi\u1edd", "1 gi\u1edd chi\u1ec1u", "3 gi\u1edd",
     "1 gi\u1edd chi\u1ec1u", "3 gi\u1edd chi\u1ec1u", "13-15"),
    ("vi3", "t\u1eeb 9 \u0111\u1ebfn 11 gi\u1edd s\u00e1ng nay",
     "t\u1eeb 9 \u0111\u1ebfn 11 gi\u1edd s\u00e1ng nay", "nay",
     "9", "11 gi\u1edd", "9 gi\u1edd s\u00e1ng", "11 gi\u1edd",
     "9 gi\u1edd s\u00e1ng", "11 gi\u1edd s\u00e1ng", "09-11"),
    ("vi4", "t\u1eeb 11 gi\u1edd s\u00e1ng \u0111\u1ebfn 1 gi\u1edd chi\u1ec1u",
     "t\u1eeb 11 gi\u1edd s\u00e1ng \u0111\u1ebfn 1 gi\u1edd chi\u1ec1u", "nay",
     "11 gi\u1edd", "1 gi\u1edd", "11 gi\u1edd s\u00e1ng", "1 gi\u1edd",
     "11 gi\u1edd s\u00e1ng", "1 gi\u1edd chi\u1ec1u", "11-13"),
    ("vi5", "12 gi\u1edd tr\u01b0a \u0111\u1ebfn 2 gi\u1edd chi\u1ec1u",
     "12 gi\u1edd tr\u01b0a \u0111\u1ebfn 2 gi\u1edd chi\u1ec1u", "nay",
     "12 gi\u1edd", "2 gi\u1edd", "12 gi\u1edd tr\u01b0a", "2 gi\u1edd",
     "12 gi\u1edd tr\u01b0a", "2 gi\u1edd chi\u1ec1u", "12-14"),
    ("vi6", "t\u1eeb 10 gi\u1edd t\u1ed1i \u0111\u1ebfn 2 gi\u1edd s\u00e1ng",
     "t\u1eeb 10 gi\u1edd t\u1ed1i \u0111\u1ebfn 2 gi\u1edd s\u00e1ng", "nay",
     "10 gi\u1edd", "2 gi\u1edd", "10 gi\u1edd t\u1ed1i", "2 gi\u1edd",
     "10 gi\u1edd t\u1ed1i", "2 gi\u1edd s\u00e1ng", "HOI-LAI"),
    ("en1", "output from 6 to 8 pm yesterday", "from 6 to 8 pm yesterday", "truoc",
     "6", "8", "6 pm", "8", "6 pm", "8 pm", "18-20"),
    ("en2", "between 1 and 3 in the afternoon today", "between 1 and 3 in the afternoon today", "nay",
     "1", "3", "1 in the afternoon", "3", "1 in the afternoon", "3 in the afternoon", "HOI-LAI"),
    ("ko1", "\uc5b4\uc81c \uc800\ub141 6\uc2dc\ubd80\ud130 8\uc2dc\uae4c\uc9c0 \uc0dd\uc0b0\ub7c9",
     "\uc800\ub141 6\uc2dc\ubd80\ud130 8\uc2dc\uae4c\uc9c0", "truoc",
     "6\uc2dc", "8\uc2dc", "\uc800\ub141 6\uc2dc", "8\uc2dc",
     "\uc800\ub141 6\uc2dc", "\uc800\ub141 8\uc2dc", "18-20"),
    ("ko2", "\uc624\ub298 \uc624\ud6c4 1\uc2dc~3\uc2dc \uc0dd\uc0b0\ub7c9",
     "\uc624\ud6c4 1\uc2dc~3\uc2dc", "nay",
     "1\uc2dc", "3\uc2dc", "\uc624\ud6c4 1\uc2dc", "3\uc2dc",
     "\uc624\ud6c4 1\uc2dc", "\uc624\ud6c4 3\uc2dc", "13-15"),
    ("ko3", "\uc624\ub298 \uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0",
     "\uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0", "nay",
     "9\uc2dc", "11\uc2dc", "\uc624\uc804 9\uc2dc", "11\uc2dc",
     "\uc624\uc804 9\uc2dc", "\uc624\uc804 11\uc2dc", "09-11"),
]

# Form (A)/(B) keep the probe's verdicts, except vi3-B (now a correct 09-11
# morning read, see the header) and vi6 (expected HOI-LAI in every form).
EXPECTED_AB = {
    "vi1": ("HOI-LAI", "HOI-LAI"), "vi2": ("HOI-LAI", "HOI-LAI"),
    "vi3": ("HOI-LAI", "09-11"), "vi4": ("HOI-LAI", "HOI-LAI"),
    "vi5": ("HOI-LAI", "HOI-LAI"), "vi6": ("HOI-LAI", "HOI-LAI"),
    "en1": ("HOI-LAI", "HOI-LAI"), "en2": ("HOI-LAI", "HOI-LAI"),
    "ko1": ("HOI-LAI", "HOI-LAI"), "ko2": ("HOI-LAI", "HOI-LAI"),
    "ko3": ("09-11", "09-11"),
}

for cid, cau, phrase, vt, sa, ea, sb, eb, sc, ec, exp in CASES:
    ea_exp, eb_exp = EXPECTED_AB[cid]
    check(cid + "-A legacy", verdict_legacy(cau, phrase, vt, sa, ea) == ea_exp,
          verdict_legacy(cau, phrase, vt, sa, ea))
    check(cid + "-B legacy", verdict_legacy(cau, phrase, vt, sb, eb) == eb_exp,
          verdict_legacy(cau, phrase, vt, sb, eb))
    check(cid + "-C legacy", verdict_legacy(cau, phrase, vt, sc, ec) == exp,
          verdict_legacy(cau, phrase, vt, sc, ec))
    check(cid + "-L1 flat", verdict_flat(cau, phrase, vt, sc, ec) == exp,
          verdict_flat(cau, phrase, vt, sc, ec))

# Morning canaries, hand-written on the probe mechanics (fixed today 22:30):
# a morning range must read 07-09, never +12.
CANARY = [
    ("can-vi", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 7 \u0111\u1ebfn 9 gi\u1edd s\u00e1ng nay",
     "t\u1eeb 7 \u0111\u1ebfn 9 gi\u1edd s\u00e1ng nay", "nay",
     "7 gi\u1edd s\u00e1ng", "9 gi\u1edd s\u00e1ng", "07-09"),
    ("can-en", "output from 7 to 9 in the morning today", "from 7 to 9 in the morning today", "nay",
     "7 in the morning", "9 in the morning", "07-09"),
    ("can-ko", "\uc624\ub298 \uc624\uc804 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0",
     "\uc624\uc804 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0", "nay",
     "\uc624\uc804 7\uc2dc", "\uc624\uc804 9\uc2dc", "07-09"),
]
for cid, cau, phrase, vt, sc, ec, exp in CANARY:
    check(cid + "-C legacy", verdict_legacy(cau, phrase, vt, sc, ec) == exp,
          verdict_legacy(cau, phrase, vt, sc, ec))
    check(cid + "-L1 flat", verdict_flat(cau, phrase, vt, sc, ec) == exp,
          verdict_flat(cau, phrase, vt, sc, ec))

# L2 extras: noon in the other two languages, and a non-12 hour with trua
# must stay unread (L2 is hour-12-only).
check("en-noon-C legacy", verdict_legacy("output from 12 noon to 2 in the afternoon today",
      "from 12 noon to 2 in the afternoon today", "nay", "12 noon", "2 in the afternoon") == "12-14")
check("en-noon-L1 flat", verdict_flat("output from 12 noon to 2 in the afternoon today",
      "from 12 noon to 2 in the afternoon today", "nay", "12 noon", "2 in the afternoon") == "12-14")
check("ko-noon-C legacy", verdict_legacy("\uc624\ub298 \uc815\uc624 12\uc2dc\ubd80\ud130 \uc624\ud6c4 2\uc2dc\uae4c\uc9c0",
      "\uc815\uc624 12\uc2dc\ubd80\ud130 \uc624\ud6c4 2\uc2dc\uae4c\uc9c0", "nay",
      "\uc815\uc624 12\uc2dc", "\uc624\ud6c4 2\uc2dc") == "12-14")
check("ko-noon-L1 flat", verdict_flat("\uc624\ub298 \uc815\uc624 12\uc2dc\ubd80\ud130 \uc624\ud6c4 2\uc2dc\uae4c\uc9c0",
      "\uc815\uc624 12\uc2dc\ubd80\ud130 \uc624\ud6c4 2\uc2dc\uae4c\uc9c0", "nay",
      "\uc815\uc624 12\uc2dc", "\uc624\ud6c4 2\uc2dc") == "12-14")
check("vi-trua11-C legacy", verdict_legacy("s\u1ea3n l\u01b0\u1ee3ng 11 gi\u1edd tr\u01b0a \u0111\u1ebfn 1 gi\u1edd chi\u1ec1u nay",
      "11 gi\u1edd tr\u01b0a \u0111\u1ebfn 1 gi\u1edd chi\u1ec1u nay", "nay",
      "11 gi\u1edd tr\u01b0a", "1 gi\u1edd chi\u1ec1u") == "HOI-LAI")
check("vi-trua11-L1 flat", verdict_flat("s\u1ea3n l\u01b0\u1ee3ng 11 gi\u1edd tr\u01b0a \u0111\u1ebfn 1 gi\u1edd chi\u1ec1u nay",
      "11 gi\u1edd tr\u01b0a \u0111\u1ebfn 1 gi\u1edd chi\u1ec1u nay", "nay",
      "11 gi\u1edd tr\u01b0a", "1 gi\u1edd chi\u1ec1u") == "HOI-LAI")

# SUA 2 A: an hour span copied with its range marker reads as the bare
# hour; a day-part word that shares a spelling with a connector keeps its
# day-part reading ('8 gio toi' = evening, never stripped as 'until').
check("A parse 10si-kkaji", kt._parse_gio("10\uc2dc\uae4c\uc9c0") == "10:00")
check("A parse 1si-buteo", kt._parse_gio("1\uc2dc\ubd80\ud130") == "01:00")
check("A parse ohu-1si-buteo", kt._parse_gio("\uc624\ud6c4 1\uc2dc\ubd80\ud130") == "13:00")
check("A parse to-5", kt._parse_gio("to 5") == "05:00")
check("A parse from-2", kt._parse_gio("from 2") == "02:00")
check("A parse 5-to", kt._parse_gio("5 to") == "05:00")
check("A parse 8h30-den", kt._parse_gio("8h30 \u0111\u1ebfn") == "08:30")
check("A parse 8-gio-toi stays pm", kt._parse_gio("8 gi\u1edd toi") == "20:00")
check("A parse 7h-toi stays pm", kt._parse_gio("7h t\u1ed1i") == "19:00")
check("A parse today stays None", kt._parse_gio("today") is None)
check("A parse 10h-dem stays None", kt._parse_gio("10h \u0111\u00eam") is None)
check("A parse 2-afternoon", kt._parse_gio("2 in the afternoon") == "14:00")

# SUA 2 A (anchor): the marker may sit spaced from the hour, or on the
# start span; the bare hour still anchors.
check("A ko3 spaced-kkaji legacy", verdict_legacy("\uc624\ub298 \uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0",
      "\uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0", "nay",
      "\uc624\uc804 9\uc2dc", "11\uc2dc \uae4c\uc9c0") == "09-11")
check("A ko3 start-buteo legacy", verdict_legacy("\uc624\ub298 \uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0",
      "\uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0", "nay",
      "9\uc2dc\ubd80\ud130", "11\uc2dc\uae4c\uc9c0") == "09-11")
check("A ko3 start-buteo flat", verdict_flat("\uc624\ub298 \uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0",
      "\uc624\uc804 9\uc2dc\ubd80\ud130 11\uc2dc\uae4c\uc9c0", "nay",
      "9\uc2dc\ubd80\ud130", "11\uc2dc\uae4c\uc9c0") == "09-11")

# SUA 2 B: the shape the rewritten description + the new ko example teach:
# the day-part word written once in the question is copied onto BOTH spans
# (ko1/ko2/ko3/en3 as S2 measured them in DO, with the copy done).
check("B ko1-DO legacy", verdict_legacy("\uc5b4\uc81c \uc800\ub141 5\uc2dc\ubd80\ud130 7\uc2dc\uae4c\uc9c0",
      "\uc800\ub141 5\uc2dc\ubd80\ud130 7\uc2dc\uae4c\uc9c0", "truoc",
      "\uc800\ub141 5\uc2dc", "\uc800\ub141 7\uc2dc") == "17-19")
check("B ko1-DO flat", verdict_flat("\uc5b4\uc81c \uc800\ub141 5\uc2dc\ubd80\ud130 7\uc2dc\uae4c\uc9c0",
      "\uc800\ub141 5\uc2dc\ubd80\ud130 7\uc2dc\uae4c\uc9c0", "truoc",
      "\uc800\ub141 5\uc2dc", "\uc800\ub141 7\uc2dc") == "17-19")
check("B ko2-DO legacy", verdict_legacy("\uc624\ub298 \uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0",
      "\uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0", "nay",
      "\uc624\ud6c4 1\uc2dc", "\uc624\ud6c4 4\uc2dc") == "13-16")
check("B ko2-DO flat", verdict_flat("\uc624\ub298 \uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0",
      "\uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0", "nay",
      "\uc624\ud6c4 1\uc2dc", "\uc624\ud6c4 4\uc2dc") == "13-16")
check("B ko3-DO legacy", verdict_legacy("\uc624\ub298 \uc624\uc804 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
      "\uc624\uc804 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "nay",
      "\uc624\uc804 8\uc2dc", "\uc624\uc804 10\uc2dc") == "08-10")
check("B ko3-DO flat", verdict_flat("\uc624\ub298 \uc624\uc804 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
      "\uc624\uc804 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "nay",
      "\uc624\uc804 8\uc2dc", "\uc624\uc804 10\uc2dc") == "08-10")
# en3 even with the day-part copied still asks back: the copied start
# span '2 in the afternoon' is not verbatim in the sentence ('2 and 5 in
# the afternoon'), and 'and' is not a range connector (CAN-S2 en2 stands),
# so the span cannot anchor. en3's correct SUA 2 outcome is HOI-LAI
# (via C, never whole-day data), not a window.
check("B en3-DO legacy", verdict_legacy("TMS output between 2 and 5 in the afternoon today",
      "between 2 and 5 in the afternoon today", "nay",
      "2 in the afternoon", "5 in the afternoon") == "HOI-LAI")
check("B en3-DO flat", verdict_flat("TMS output between 2 and 5 in the afternoon today",
      "between 2 and 5 in the afternoon today", "nay",
      "2 in the afternoon", "5 in the afternoon") == "HOI-LAI")

# SUA 2 B (no code spreading, E442): the DO tickets exactly as the LLM
# wrote them (day-part on the start span only) still ask back.
check("B ko1-nocopy legacy", verdict_legacy("\uc5b4\uc81c \uc800\ub141 5\uc2dc\ubd80\ud130 7\uc2dc\uae4c\uc9c0",
      "\uc800\ub141 5\uc2dc\ubd80\ud130 7\uc2dc\uae4c\uc9c0", "truoc",
      "\uc800\ub141 5\uc2dc", "7\uc2dc") == "HOI-LAI")
check("B ko2-nocopy legacy", verdict_legacy("\uc624\ub298 \uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0",
      "\uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0", "nay",
      "\uc624\ud6c4 1\uc2dc", "4\uc2dc") == "HOI-LAI")
check("B en3-nocopy legacy", verdict_legacy("TMS output between 2 and 5 in the afternoon today",
      "between 2 and 5 in the afternoon today", "nay", "2", "5 in the afternoon") == "HOI-LAI")

# No-anchor: a word that is not a range connector between the span's words
# ('ca') must refuse the window even when both hour digits are present.
check("noanchor-C legacy", verdict_legacy("s\u1ea3n l\u01b0\u1ee3ng 6 ca 8 gi\u1edd t\u1ed1i nay",
      "6 ca 8 gi\u1edd t\u1ed1i nay", "nay", "6 gi\u1edd t\u1ed1i", "8 gi\u1edd t\u1ed1i") == "HOI-LAI")
check("noanchor-L1 flat", verdict_flat("s\u1ea3n l\u01b0\u1ee3ng 6 ca 8 gi\u1edd t\u1ed1i nay",
      "6 ca 8 gi\u1edd t\u1ed1i nay", "nay", "6 gi\u1edd t\u1ed1i", "8 gi\u1edd t\u1ed1i") == "HOI-LAI")

# Old trong_ngay examples are unchanged: kept as trong_ngay by the check.
phai_giu_flat("giu 8h-sang-toi-gio", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 8 gi\u1edd s\u00e1ng t\u1edbi gi\u1edd",
              {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 8 gi\u1edd s\u00e1ng t\u1edbi gi\u1edd",
               "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "gio_bat_dau_nguyen_van": "8 gi\u1edd s\u00e1ng",
               "ket_thuc": "bay_gio"})
phai_giu_flat("giu 9am-until-now", "output from 9 in the morning until now",
              {"kieu": "trong_ngay", "nguyen_van": "from 9 in the morning until now",
               "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "gio_bat_dau_nguyen_van": "9 in the morning",
               "ket_thuc": "bay_gio"})
phai_giu_flat("giu ko-9am-jigeum", "\uc624\uc804 9\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0 \uc0dd\uc0b0\ub7c9",
              {"kieu": "trong_ngay", "nguyen_van": "9\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0",
               "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "gio_bat_dau_nguyen_van": "\uc624\uc804 9\uc2dc",
               "ket_thuc": "bay_gio"})
phai_giu_flat("giu dau-ca-toi-nay", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
              {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
               "ngay": {"vi_tri": "nay"}, "bat_dau": "current_shift", "ket_thuc": "bay_gio"})

# SUA 2 C: a ticket whose hours could not be anchored/read (khong_ro)
# must ask back, never silently take the text's whole-day period.
def _reconcile(text, tg):
    os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
    ts._khung_luot.set({"thoi_gian": tg})
    try:
        t = ts.tool_by_name("san_luong")
        plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {"factory": "TMS"}}
        return ts.reconcile_with_text(plan, text, {})
    finally:
        ts._khung_luot.set(None)
        os.environ.pop("HIEU_CAU_THOI_GIAN", None)


_en3 = "TMS output between 2 and 5 in the afternoon today"
_out = _reconcile(_en3, {"kieu": "khong_ro"})
check("C en3 no whole-day args", "from" not in (_out.get("args") or {}) and "to" not in (_out.get("args") or {}), _out.get("args"))
check("C en3 hoi_lai kept", isinstance(_out.get("time_result"), dict) and _out["time_result"].get("hoi_lai") == "khong_ro", _out.get("time_result"))
check("C en3 no time_window", "time_window" not in (_out.get("args") or {}), _out.get("args"))
_out = _reconcile("TMS output today", {"kieu": "khong_ro"})
check("C plain-today khong_ro no args", "from" not in (_out.get("args") or {}), _out.get("args"))
_out = _reconcile("TMS output today", {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "nay", "nguyen_van": "today"})
check("C ky_lich today keeps args", bool((_out.get("args") or {}).get("from")) and (_out.get("args") or {}).get("from") == (_out.get("args") or {}).get("to"), _out.get("args"))
check("C ky_lich today no hoi_lai", not ((_out.get("time_result") or {}).get("hoi_lai")), _out.get("time_result"))

# SUA 3 (C): the real en3 ticket on the FULL path (adapter -> kiem_khung
# -> khung_luot -> reconcile), as goi_tool_select runs it. SUA 2 C only
# fed a hand-made khong_ro into reconcile, so it never saw the frame
# check drop the verdict and let find() answer the whole day.
_EN3_TICKET_PATH = "/srv/muse/cau_noi/s2_m4_en3_phieu_that_sua2.json"
_EN3_CAU = "TMS output between 2 and 5 in the afternoon today"
# Exact real ticket (machine-copied from _EN3_TICKET_PATH, not retyped);
# the check below proves the copy matches the file whenever it exists.
_EN3_TICKET = {
    "loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"],
    "y_dinh": "", "nha_may": "TMS", "nha_may_nguyen_van": "TMS",
    "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "between 2 and 5 in the afternoon today",
                  "don_vi": "", "vi_tri": "nay", "so_nguyen_van": "", "ngay_nguyen_van": "",
                  "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "gio", "ket_thuc": "gio",
                  "gio_bat_dau_nguyen_van": "2 in the afternoon",
                  "gio_ket_thuc_nguyen_van": "5 in the afternoon",
                  "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
    "doi_tuong": [], "pham_vi": [], "chia_theo": [],
    "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
    "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
    "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
    "tham_chieu": "khong", "thieu": [],
    "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
}
if os.path.exists(_EN3_TICKET_PATH):
    with open(_EN3_TICKET_PATH, encoding="utf-8") as _f:
        check("SUA3 en3 ticket is the real file", json.load(_f) == _EN3_TICKET, _EN3_TICKET_PATH)


def _full_path(ticket, cau):
    """Real-ticket path: adapter conversion, whole-frame check (which sets
    the turn frame, as goi_tool_select does), then reconcile."""
    kh = hc.kiem_khung(ta.to_legacy_obj(ticket), cau, {})
    ts._khung_luot.set(kh)
    try:
        t = ts.tool_by_name("san_luong")
        plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {"factory": "TMS"}}
        return kh, ts.reconcile_with_text(plan, cau, {})
    finally:
        ts._khung_luot.set(None)


def _ticket_en(cau, vi_tri, start, end):
    tk = copy.deepcopy(_EN3_TICKET)
    tk["thoi_gian"] = {"kieu": "trong_ngay", "nguyen_van": cau, "vi_tri": vi_tri,
                       "bat_dau": "gio", "gio_bat_dau_nguyen_van": start,
                       "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": end}
    return tk


_kh, _out = _full_path(_EN3_TICKET, _EN3_CAU)
check("SUA3 en3 verdict kept", isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "khong_ro", _kh)
check("SUA3 en3 no whole-day args", "from" not in (_out.get("args") or {}) and "to" not in (_out.get("args") or {}), _out.get("args"))
check("SUA3 en3 hoi_lai kept", isinstance(_out.get("time_result"), dict) and _out["time_result"].get("hoi_lai") == "khong_ro", _out.get("time_result"))
check("SUA3 en3 no time_window", "time_window" not in (_out.get("args") or {}), _out.get("args"))
check("SUA3 en3 frame not ky_lich", (_kh.get("thoi_gian") or {}).get("kieu") != "ky_lich", (_kh or {}).get("thoi_gian"))

_morning = "TMS output between 9 and 11 in the morning today"
_kh, _out = _full_path(_ticket_en(_morning, "nay", "9 in the morning", "11 in the morning"), _morning)
check("SUA3 morning between no whole-day args", "from" not in (_out.get("args") or {}) and "to" not in (_out.get("args") or {}), _out.get("args"))
check("SUA3 morning between hoi_lai", isinstance(_out.get("time_result"), dict) and _out["time_result"].get("hoi_lai") == "khong_ro", _out.get("time_result"))

_yesterday = "TMS output from 1 to 3 in the afternoon yesterday"
_kh, _out = _full_path(_ticket_en(_yesterday, "truoc", "1 in the afternoon", "3 in the afternoon"), _yesterday)
_exp_day = (gv.bay_gio().date() - timedelta(days=1)).isoformat()
check("SUA3 yesterday window day", (_out.get("args") or {}).get("from") == _exp_day and (_out.get("args") or {}).get("to") == _exp_day, _out.get("args"))
check("SUA3 yesterday window hours", (_out.get("time_result") or {}).get("gio_tu") == "13:00" and (_out.get("time_result") or {}).get("gio_den") == "15:00", _out.get("time_result"))
check("SUA3 yesterday no hoi_lai", not ((_out.get("time_result") or {}).get("hoi_lai")), _out.get("time_result"))
check("SUA3 yesterday frame kept", isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay", (_kh or {}).get("thoi_gian"))

print("DAT — 0 loi / %d ca" % total if fails == 0 else "CO LOI — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
