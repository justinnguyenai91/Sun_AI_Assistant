# -*- coding: utf-8 -*-
"""KHOAN-HANGUL-RATCHET-SUA-V1: .py reads Korean business words from yaml.

Run: python tests/test_hangul_ratchet_sua.py (from Backend). No LLM / MES.
Proves the moved words still come out byte-identical to the old literals:
column labels, day-part phrases, relative-day offsets, and that the
Hangul-range check and the anchor regex still behave the same.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.columns import nhan  # noqa: E402
from app.planner import time_expressions as _te  # noqa: E402
from app.planner.kieu_thoi_gian import _la_don_vi_han  # noqa: E402
from app.services.data_freshness import _REL_DAY_OFFSET  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _yaml(rel):
    with open(os.path.join(os.path.dirname(__file__), "..", "app", "config", rel), "r", encoding="utf-8") as f:
        return nap_chat(f) or {}


# 1. columns: ko labels come from ontology.yaml, byte-equal to the old literals
_onto = _yaml("ontology.yaml")
_ko = (_onto.get("khung") or {}).get("korean_column_labels") or {}
check("columns ko serial from yaml", nhan("serial", "ko") == _ko.get("serial") == "\uC2DC\uB9AC\uC5BC", nhan("serial", "ko"))
check("columns ko scan_time from yaml", nhan("scan_time", "ko") == _ko.get("scan_time") == "\uC2A4\uCE94 \uC2DC\uAC04", nhan("scan_time", "ko"))
check("columns ko station from yaml", nhan("station", "ko") == _ko.get("station") == "\uC2A4\uD14C\uC774\uC158", nhan("station", "ko"))
check("columns vi/en labels unchanged", nhan("serial", "vi") == "Serial" and nhan("scan_time", "en") == "Scan time")

# 2. time_expressions: day-part phrases come from time_expressions.yaml
_te_yaml = _yaml("time_expressions.yaml")
_dpt = _te_yaml.get("day_part_today") or {}
_mong = {" ".join(str(x).split()).lower() for _lg in ("en", "ko") for x in (_dpt.get(_lg) or [])}
check("day_part_today from yaml", _te._day_part_today() == _mong, sorted(_te._day_part_today()))
check("day_part_today has 4 ko phrases", {"\uC624\uB298 \uC624\uC804", "\uC624\uB298 \uC624\uD6C4", "\uC624\uB298 \uC544\uCE68", "\uC624\uB298 \uC800\uB141"} <= _te._day_part_today())

# 3. anchor regex (raw \u escapes in code) still matches the Korean anchors
for _w in ("\uBD80\uD130", "\uAE4C\uC9C0", "\uC804\uC5D0", "\uC774\uD6C4", "\uD6C4\uC5D0", "\uC804", "\uD6C4"):
    check("anchor matches " + _w, _te._ANCHOR_AFTER_DAY_PART.match(_w) is not None)
check("anchor rejects latin", _te._ANCHOR_AFTER_DAY_PART.match("abc") is None)

# 4. Hangul-range check by code point, same boundaries as before
check("don_vi_han first code point", _la_don_vi_han("\uAC00") is True)
check("don_vi_han last code point", _la_don_vi_han("\uD7A3") is True)
check("don_vi_han just above range", _la_don_vi_han("\uD7A4") is False)
check("don_vi_han latin", _la_don_vi_han("a") is False)

# 5. data_freshness: relative-day offsets come from thoi_gian_ghep.yaml
_tg = _yaml("thoi_gian_ghep.yaml")
_ntd = _tg.get("ngay_tuong_doi") or {}
for _key, _off in (("nay", 0), ("truoc", -1), ("truoc_nua", -2)):
    for _w in _ntd.get(_key) or []:
        if any(0xAC00 <= ord(_c) <= 0xD7A3 for _c in str(_w)):
            check("rel offset " + str(_w), _REL_DAY_OFFSET.get(str(_w)) == _off, _REL_DAY_OFFSET.get(str(_w)))
check("rel offset eoje", _REL_DAY_OFFSET.get("\uC5B4\uC81C") == -1)
check("rel offset oneul", _REL_DAY_OFFSET.get("\uC624\uB298") == 0)
check("rel offset geuje", _REL_DAY_OFFSET.get("\uADF8\uC81C") == -2)
check("rel offset geujeokke", _REL_DAY_OFFSET.get("\uADF8\uC800\uAED8") == -2)
check("rel offset vi/en unchanged", _REL_DAY_OFFSET.get("hom qua") == -1 and _REL_DAY_OFFSET.get("today") == 0 and _REL_DAY_OFFSET.get("hom kia") == -2)

print("%s - %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
