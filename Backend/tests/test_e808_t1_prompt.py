# -*- coding: utf-8 -*-
"""KHOAN-E808 (M1, T1 prompt): pins for the loss_count mapping and for the
_span_in_phrase fold decision.

Item 3: loss_count (produced by oee_service next to loss_minutes) belongs
to exactly one chi_so in mo_hinh_mien.yaml: dung_may_dung_line.
Item 4: GS E808(1) chose (a) - extra whitespace is NOT an overlay word,
so the hand-written fold in _span_in_phrase IS replaced by
dw/mo_hinh_mien.ten_chuan(strip_diacritics=True) (V2): on the
comparison table below (51 hand-written vi/en/ko strings + every nguyen_van
/ gio value in the test_ticket_adapter and test_e774 fixtures) the two
normalizers differ on 20/51 folded outputs and _span_in_phrase differs on
1/241 pairs - the whitespace row ("sang  nay" vs "sang nay"): old False,
ten_chuan True. That row is now pinned KEPT, and this file pins the NEW
behaviour. Overlay spans (words not in the sentence, vi/en/ko, including
near-similar words differing by one character) stay rejected.

Run: python tests/test_e808_t1_prompt.py (from Backend, python3).
0 LLM / MES / DB / Redis.
"""
import io
import os
import sys
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.dw.mo_hinh_mien import ten_chuan  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

CONFIG = os.path.join(BACKEND, "app", "config")


def _load_yaml(name):
    with open(os.path.join(CONFIG, name), encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------- item 3
_B = _load_yaml("mo_hinh_mien.yaml")
_ONT = _load_yaml("ontology.yaml")
_CHI_SO = _B.get("chi_so") or {}
_OWNERS = [item for item, spec in _CHI_SO.items()
           if "loss_count" in ((spec or {}).get("metrics") or [])]
check("loss_count is in ontology.metrics", "loss_count" in (_ONT.get("metrics") or {}))
check("loss_count is in chi_so.dung_may_dung_line.metrics",
      "loss_count" in ((_CHI_SO.get("dung_may_dung_line") or {}).get("metrics") or []))
check("loss_count belongs to exactly one chi_so (dung_may_dung_line)",
      _OWNERS == ["dung_may_dung_line"], _OWNERS)

# ---------------------------------------------------------------- item 4
# 51 hand-written strings: accented / plain / upper / lower, extra spaces,
# NBSP / tab / zero-width, Hangul NFC / NFD, fullwidth, casefold edge cases.
STRINGS = [
    "s\u00e1ng", "S\u00c1NG", "sang", "SANG", "s\u00e1ng nay", "s\u00e1ng  nay",
    "  s\u00e1ng nay  ", "s\u00e1ng\u00a0nay", "t\u1eeb\u00a0s\u00e1ng t\u1edbi gi\u1edd",
    "8 gi\u1edd s\u00e1ng", "8 GI\u1edc S\u00c1NG", "12/10", "th\u00e1ng 9", "TH\u00c1NG 9",
    "\u0111\u1ea7u qu\u00fd", "D\u1ea6u Qu\u00fd", "dau quy", "\u0111\u00eam", "\u0110\u00caM",
    "this morning", "THIS MORNING", "This  Morning", "morning", "evening", "ch\u1ec1u",
    "\uc624\ub298 \uc624\uc804", "\uc624\ub298\uc624\uc804", "\uc624\ub298 \uc624\uc804 ",
    "11\uc6d4", "11\uc6d4 3\uc77c", "3\uc77c", "\uc218\uc6d4", "\ud55c\uad6d",
    "s\u00e1ng\u200bnay", "\uff53\uff41\uff4e\uff47", "Stra\u00dfe", "STRASSE",
    "\u0130stanbul", "caf\u00e9", "CAFE\u0301", "e\u0301", "\u00e9",
    "s\u00e1ng.", "s\u00e1ng, nay", "", "   ", "s\u00e1ng\t nay", "\u00a0s\u00e1ng\u00a0",
] + [unicodedata.normalize("NFD", s) for s in
      ("s\u00e1ng nay", "th\u00e1ng 9", "\uc624\ub298 \uc624\uc804")]
check("comparison table has 51 strings", len(STRINGS) == 51, len(STRINGS))
for _s in STRINGS:
    check("span is in itself unless blank: %r" % _s,
          ta._span_in_phrase(_s, _s) == bool(_s.strip()), _s)

# Every nguyen_van / gio value in the test_ticket_adapter and test_e774
# fixtures (43 values, collected from those files).
FIXTURE = [
    "", "11\uc6d4 3\uc77c", "3 ng\u00e0y qua", "7 gi\u1edd", "8 gi\u1edd s\u00e1ng",
    "CA01", "LB7", "October 21", "SN1", "ca 2 h\u00f4m nay", "c\u00f9ng l\u00f4",
    "hom nay", "h\u00f4m nay", "last month", "morning", "ngay 15/9", "ngay 21/10",
    "nh\u1eadp mua", "sang", "s\u00e1ng", "s\u00e1ng gi\u1edd", "thang truoc",
    "th\u00e1ng 9", "th\u00e1ng tr\u01b0\u1edbc", "today",
    "t\u1eeb 3/11 \u0111\u1ebfn 9/11", "t\u1eeb 7 gi\u1edd t\u1edbi gi\u1edd",
    "t\u1eeb 8 gi\u1edd s\u00e1ng t\u1edbi gi\u1edd", "t\u1eeb chi\u1ec1u t\u1edbi gi\u1edd",
    "t\u1eeb h\u00f4m qua \u0111\u1ebfn h\u00f4m nay", "t\u1eeb qu\u00fd 3 \u0111\u1ebfn qu\u00fd 4",
    "t\u1eeb s\u00e1ng t\u1edbi gi\u1edd", "t\u1eeb th\u00e1ng 9 \u0111\u1ebfn nay",
    "t\u1eeb th\u00e1ng 9 \u0111\u1ebfn th\u00e1ng 10", "t\u1eeb th\u00e1ng tr\u01b0\u1edbc t\u1edbi nay",
    "t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y",
    "t\u1eeb \u0111\u1ea7u ca t\u1edbi gi\u1edd", "t\u1eeb \u0111\u1ea7u n\u0103m t\u1edbi nay",
    "t\u1eeb \u0111\u1ea7u qu\u00fd \u0111\u1ebfn nay", "xu\u00f4i",
    "\uc544\uce68", "\uc624\ub298", "\uc9c0\ub09c\ub2ec",
]
check("fixture table has 43 values", len(FIXTURE) == 43, len(FIXTURE))
for _v in FIXTURE:
    check("fixture span is in itself unless blank: %r" % _v,
          ta._span_in_phrase(_v, _v) == bool(_v.strip()), _v)
    _w = _v.split()
    if len(_w) > 1:
        check("fixture first word is in its phrase: %r" % _v,
              ta._span_in_phrase(_w[0], _v) is True, _v)
        check("fixture first two words are in its phrase: %r" % _v,
              ta._span_in_phrase(" ".join(_w[:2]), _v) is True, _v)

# Realistic span/phrase pairs with hand-written expected results under the
# ten_chuan fold (GS E808(1), option (a)). The whitespace row below is the
# GS E807 evidence, now pinned KEPT: extra whitespace is not an overlay.
_NFD = unicodedata.normalize
BASE = [
    ("s\u00e1ng", "s\u00e1ng nay", True), ("S\u00c1NG", "s\u00e1ng nay", True),
    ("sang", "s\u00e1ng nay", True), ("s\u00e1ng", "S\u00c1NG NAY", True),
    ("8 gi\u1edd", "8 gi\u1edd s\u00e1ng", True), ("8 gio", "8 gi\u1edd s\u00e1ng", True),
    ("s\u00e1ng 12/10", "s\u00e1ng 12/10", True),
    ("s\u00e1ng", "t\u1eeb s\u00e1ng t\u1edbi gi\u1edd", True),
    ("\uc624\uc804", "\uc624\ub298 \uc624\uc804", True),
    ("morning", "this morning", True), ("MORNING", "this morning", True),
    ("this morning", "this morning", True),
    ("ch\u1ec1u", "s\u00e1ng nay", False),
    ("\uc624\ud6c4", "\uc624\ub298 \uc624\uc804", False),
    ("evening", "this morning", False),
    ("12/10", "s\u00e1ng 12/10", True), ("s\u00e1ng 12/10", "s\u00e1ng 12/10", True),
    (_NFD("NFD", "s\u00e1ng"), "s\u00e1ng nay", True),
    ("s\u00e1ng", _NFD("NFD", "s\u00e1ng nay"), True),
    ("s\u00e1ng  nay", "s\u00e1ng nay", True),
    ("s\u00e1ng nay", "s\u00e1ng  nay", True),
    ("s\u00e1ng", "s\u00e1ng  nay", True),
    ("s\u00e1ng", "s\u00e1ng\u200bnay", True),
    ("s\u00e1ng\u200bnay", "s\u00e1ng nay", False),
    ("sang", "S\u00c1NG NAY", True), ("\u0111\u1ea7u qu\u00fd", "\u0111\u1ea7u qu\u00fd", True),
    ("th\u00e1ng 9", "t\u1eeb th\u00e1ng 9 \u0111\u1ebfn th\u00e1ng 10", True),
    ("ca 2", "ca 2 h\u00f4m nay", True), ("CA 2", "ca 2 h\u00f4m nay", True),
    ("3 ng\u00e0y qua", "3 ng\u00e0y qua", True),
    ("3 ngay qua", "3 ng\u00e0y qua", True),
    ("", "s\u00e1ng nay", False), ("   ", "s\u00e1ng nay", False),
    ("s\u00e1ng", "", False),
]
for _span, _phrase, _want in BASE:
    check("span/phrase pair %r in %r is %s" % (_span, _phrase, _want),
          ta._span_in_phrase(_span, _phrase) is _want, (_span, _phrase))

# Overlay spans (words not in the sentence) stay rejected, vi/en/ko.
check("overlay span vi stays rejected",
      ta._span_in_phrase("m\u00e1y l\u1ea1", "s\u00e1ng nay") is False)
check("overlay span en stays rejected",
      ta._span_in_phrase("CA99", "line CA01 h\u00f4m nay") is False)
check("overlay span ko stays rejected",
      ta._span_in_phrase("\uc624\ud6c4", "\uc624\ub298 \uc624\uc804") is False)

# Overlay spans that only LOOK similar (one character off the words in the
# sentence) stay rejected too, vi/en/ko - the whitespace widening above
# must not let a near-similar word through.
check("overlay span vi near-similar (one char off) stays rejected",
      ta._span_in_phrase("s\u00e1ng nai", "s\u00e1ng nay") is False)
check("overlay span en near-similar (one char off) stays rejected",
      ta._span_in_phrase("CA02", "line CA01 h\u00f4m nay") is False)
check("overlay span ko near-similar (one char off) stays rejected",
      ta._span_in_phrase("\uc624\ub298 \uc624\ud6c4", "\uc624\ub298 \uc624\uc804") is False)
check("overlay span vi other words stays rejected",
      ta._span_in_phrase("t\u1ed1i nay", "s\u00e1ng nay") is False)

# The GS E807 evidence, pinned: ten_chuan collapses the double space, so
# it accepts this span (GS E808(1), option (a): extra whitespace is kept,
# not an overlay word).
check("ten_chuan keeps the double-space whitespace row",
      ten_chuan("s\u00e1ng  nay", strip_diacritics=True) == "sang nay"
      and ta._span_in_phrase("s\u00e1ng  nay", "s\u00e1ng nay") is True)

print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
