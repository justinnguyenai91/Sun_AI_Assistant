# -*- coding: utf-8 -*-
"""E312 (M1): Planner._ten_goi_bo must NOT recompute set keys from the sentence.

app.py always supplies _ten_goi_bo (even empty). A direct Planner caller without it
gets {} (typed codes are still merged by _gop_ma_go_thang, B07f).
Run: python tests/test_e312_m1_ten_goi.py (from Backend). No Groq / MES / DB.
"""
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


logging.disable(logging.CRITICAL)

# (1) _ten_goi_bo supplied -> used as-is, sentence wording cannot change it.
BO = {"lineCode": ["RA01", "SA01"]}
for q in ("so sánh sản lượng line rotor a và line stator a tháng 8/2026",
          "line stator a, line rotor a"):
    got = Planner._ten_goi_bo({"_ten_goi_bo": dict(BO), "original_input": q,
                               "context": {"factoryCode": "TMS"}}, {})
    check("supplied _ten_goi_bo used as-is (%r)" % q, got == BO)

# (2) _ten_goi_bo missing -> {} and tim_ten_goi is NOT called (counted).
calls = []
_orig = tgm.tim_ten_goi


def _counting(*a, **k):
    calls.append(1)
    return _orig(*a, **k)


tgm.tim_ten_goi = _counting
try:
    for q in ("so sánh sản lượng line rotor a và line stator a tháng 8/2026",
              "line stator a với line rotor a, tháng 8/2026"):
        got = Planner._ten_goi_bo({"original_input": q, "context": {"factoryCode": "TMS"}}, {})
        check("missing _ten_goi_bo, name-only sentence -> {} (%r)" % q, got == {})
    check("missing _ten_goi_bo -> tim_ten_goi never called (%d)" % len(calls), len(calls) == 0)
    # (3) empty _ten_goi_bo supplied (app.py path) -> {} and no recompute either.
    got = Planner._ten_goi_bo({"_ten_goi_bo": {}, "original_input":
                               "so sánh sản lượng line rotor a và line stator a tháng 8/2026",
                               "context": {"factoryCode": "TMS"}}, {})
    check("empty _ten_goi_bo supplied -> {} without recompute", got == {} and len(calls) == 0)
finally:
    tgm.tim_ten_goi = _orig
    logging.disable(logging.NOTSET)

# (4) _merge_ten_goi without _ten_goi_bo: a name-only sentence does NOT strip lineName.
plan = {"params": {"factoryCode": "TMS", "lineName": "rotor"}}
Planner._merge_ten_goi(plan, {"original_input": "so sánh sản lượng line rotor a và line stator a tháng 8/2026",
                              "context": {"factoryCode": "TMS"}})
check("no _ten_goi_bo -> _merge keeps lineName", plan["params"] == {"factoryCode": "TMS", "lineName": "rotor"})

# (5) _merge_ten_goi with _ten_goi_bo supplied: the set key is stripped as before.
plan = {"params": {"factoryCode": "TMS", "lineCode": "CA01"}}
Planner._merge_ten_goi(plan, {"_ten_goi_bo": {"lineCode": ["CA01", "MO01"]},
                              "original_input": "line CA01 và line MO01",
                              "context": {"factoryCode": "TMS"}})
check("supplied _ten_goi_bo -> _merge strips lineCode", plan["params"] == {"factoryCode": "TMS"})

# (6) non-dict request -> {}.
check("non-dict request -> {}", Planner._ten_goi_bo("line CA01 và MO01", {}) == {})

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
