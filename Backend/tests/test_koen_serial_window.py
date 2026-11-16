# -*- coding: utf-8 -*-
"""KHOAN-KOEN-SERIAL-GIO-V3-V1 (GS E293 / 1B.5): ko/en serial-count questions keep the LLM dem_serial choice.

When the LLM picks dem_serial, _rule_tool_params keeps the ticket instead of dropping it when the
Vietnamese regex gate (dem_serial_plan / scan_count_plan) does not match. The machine is resolved
downstream by the service (KG resolver, then catalogue) and asked back when unresolvable; the window
comes from reconcile_with_text. No regex was widened: dem_serial_plan still matches only vi.

Item 3: standalone 'this morning' / '오늘 오전' reads as today, like 'sáng nay' (whole day today).
The en date+hour combination ('this morning from 7:00 to 9:00') is still not combined by the shared
time layer -- the same pre-existing gap as the T1c en SAI in test_b98_tester.py; pinned here, not fixed.

0 LLM / 0 MES: planner-only imports, fixed reference date. Run: python tests/test_koen_serial_window.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


REF = date(2026, 11, 16)
DAY = "2026-11-16"


def ticket():
    return {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": {"factory": "FAC01"}, "missing": ["may"]}


# (label, question, machine named, dated window expected in kept args)
QS = [
    ("vi may+gio", "bao nhiêu serial qua máy plasma 1 từ 8h đến 10h hôm nay", True, True),
    ("ko may+gio", "오늘 8시부터 10시까지 플라즈마 1호기 시리얼 몇 개", True, True),
    ("en may+gio", "how many serials passed plasma 1 this morning from 7:00 to 9:00", True, False),
    ("vi may no gio", "máy plasma 1 hôm nay có bao nhiêu serial", True, True),
    ("ko may no gio", "플라즈마 1호기 오늘 시리얼 몇 개", True, True),
    ("en may no gio", "how many serials passed plasma 1 today", True, True),
    ("vi no may+gio", "hôm nay từ 8h đến 10h có bao nhiêu serial", False, True),
    ("ko no may+gio", "오늘 8시부터 10시까지 시리얼 몇 개", False, True),
    ("en no may+gio", "how many serials passed this morning from 7:00 to 9:00", False, False),
    ("vi no may no gio", "hôm nay có bao nhiêu serial", False, True),
    ("ko no may no gio", "오늘 시리얼 몇 개", False, True),
    ("en no may no gio", "how many serials passed today", False, True),
]

for label, q, has_may, has_window in QS:
    rp = ts._rule_tool_params(ticket(), q, {})
    check(label + " keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
    if not isinstance(rp, dict):
        continue
    check(label + " keeps factory", (rp.get("args") or {}).get("factory") == "FAC01", rp.get("args"))
    if has_window:
        check(label + " window is today", (rp.get("args") or {}).get("from") == DAY and (rp.get("args") or {}).get("to") == DAY, rp.get("args"))
    else:
        check(label + " no window yet (en date+hour gap)", "from" not in (rp.get("args") or {}) and "to" not in (rp.get("args") or {}), rp.get("args"))
    if label.startswith("vi may"):
        # vi machine cases come from the rule-parser plan, which carries no missing;
        # select() merges the ticket's missing back, so the ask-back marker survives.
        pass
    else:
        check(label + " keeps missing may", rp.get("missing") == ["may"], rp.get("missing"))

# The regex gate itself is unchanged: it still matches only vi.
check("gate still matches vi may+gio", ts.dem_serial_plan(QS[0][1], {}) is not None)
check("gate still misses ko may+gio", ts.dem_serial_plan(QS[1][1], {}) is None)
check("gate still misses en may+gio", ts.dem_serial_plan(QS[2][1], {}) is None)
check("scan gate still misses ko/en", ts.scan_count_plan(QS[1][1], {}) is None and ts.scan_count_plan(QS[2][1], {}) is None)

# Item 3: standalone 'this morning' / '오늘 오전' reads as today, like 'sáng nay'.
for q, text in [("sáng nay", "sáng nay"), ("this morning", "this morning"), ("오늘 오전", "오늘 오전"),
                ("this afternoon", "this afternoon"), ("오늘 오후", "오늘 오후")]:
    f = te.find(q, REF)
    check("today: %s" % q, isinstance(f, dict) and f.get("from") == DAY and f.get("to") == DAY
          and f.get("key") == "today" and f.get("text") == text, f)
# Dated windows still combine for vi/ko; the en combination is a known gap (see header).
f = te.find("sáng nay từ 8h đến 10h", REF)
check("vi window still combines", isinstance(f, dict) and f.get("gio_tu") == "08:00" and f.get("gio_den") == "10:00", f)
f = te.find("오늘 8시부터 10시까지", REF)
check("ko window still combines", isinstance(f, dict) and f.get("gio_tu") == "08:00" and f.get("gio_den") == "10:00", f)
check("en window combination still missing", te.find("this morning from 7:00 to 9:00", REF) is None,
      te.find("this morning from 7:00 to 9:00", REF))

print("%s — %d loi / 58 ca" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
