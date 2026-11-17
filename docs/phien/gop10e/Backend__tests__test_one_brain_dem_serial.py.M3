# -*- coding: utf-8 -*-
"""One brain for dem_serial (GS E405, law E312): the LLM ticket decides.

_rule_tool_params used to run two raw-text rule parsers over a dem_serial
ticket: dem_serial_plan (which only confirmed the ticket -- its match and
its None outcome both kept the ticket, GS E293) and scan_count_plan
(which could still replace the ticket with a scan_count plan and drop
the ticket args). Both calls are removed. This suite pins, with
hand-written stub tickets (0 LLM / 0 MES):

- D16/D17/D21: a dem_serial ticket on a question whose machine signal is
  not a Vietnamese machine word (Korean machine word, an English machine
  name with no machine noun, a Vietnamese by-line question) keeps the
  ticket tool AND the ticket args.
- S01-S03: a dem_serial ticket on scan-count wording (vi/en/ko) stays
  dem_serial -- the regex no longer overrides the ticket, and the
  ticket args are not dropped.
- S04: a dem_serial ticket on a serial-count question that merely
  contains a scan verb stays dem_serial.
- A scan_count ticket is not rewritten either: _rule_tool_params returns
  None for it, so select() keeps the ticket as the LLM wrote it.
- The retired pre-LLM gate tra_loi_chua_co_cong_cu is gone.

Korean strings are written as unicode escapes (no raw Hangul in .py).
Run: python tests/test_one_brain_dem_serial.py (from Backend).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def ticket(tool):
    ent = {"dem_serial": "serial_count", "scan_count": "scan_count"}[tool]
    return {"kind": "data", "tool": tool, "entity": ent,
            "args": {"factory": "FAC01"}, "missing": []}


# D16 (ko): the machine word is the Korean unit word, which the old
# dem_serial_plan machine pattern never contained.
D16 = "\uc624\ub298 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 \ud50c\ub77c\uc988\ub9c8 1\ud638\uae30 \uc2dc\ub9ac\uc5bc \uba87 \uac1c"
# D17 (en): a machine name with no machine noun at all.
D17 = "how many serials passed plasma 1 this morning from 7:00 to 9:00"
# D21 (vi): a by-line serial question; "line" was never a machine signal.
D21 = "H\u00f4m nay c\u00f3 bao nhi\u00eau s\u1ed1 serial \u0111\u01b0\u1ee3c s\u1ea3n xu\u1ea5t cho t\u1eebng line r\u1ed3i?"

for label, q in (("D16 ko", D16), ("D17 en", D17), ("D21 vi by-line", D21)):
    rp = ts._rule_tool_params(ticket("dem_serial"), q, {})
    check(label + " keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
    check(label + " keeps ticket args",
          isinstance(rp, dict) and (rp.get("args") or {}).get("factory") == "FAC01",
          rp.get("args") if isinstance(rp, dict) else rp)

# S01-S03: scan-count wording at one node, in vi/en/ko. The ticket says
# dem_serial, so the answer plan stays dem_serial with its args intact.
S01 = "L\u01b0\u1ee3t qu\u00e9t \u1edf line L1 ng\u00e0y 2026-10-01 l\u00e0 bao nhi\u00eau?"
S02 = "How many scans counted at station WS1 on 2026-10-01?"
S03 = "WS1 \uc2a4\uce94 \ud69f\uc218 2026-10-01"
for label, q in (("S01 vi", S01), ("S02 en", S02), ("S03 ko", S03)):
    rp = ts._rule_tool_params(ticket("dem_serial"), q, {})
    check(label + " dem_serial ticket is not switched to scan_count",
          isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)
    check(label + " ticket args are not dropped",
          isinstance(rp, dict) and (rp.get("args") or {}).get("factory") == "FAC01",
          rp.get("args") if isinstance(rp, dict) else rp)

# S04: a serial-count question containing a scan verb is not a scan count.
rp = ts._rule_tool_params(ticket("dem_serial"),
                          "M\u00e1y EQ10 qu\u00e9t bao nhi\u00eau serial h\u00f4m nay?", {})
check("S04 keeps dem_serial", isinstance(rp, dict) and rp.get("tool") == "dem_serial", rp)

# A scan_count ticket runs as the ticket says: this branch does not touch
# it at all (None = no rule override, select() keeps the LLM plan).
rp = ts._rule_tool_params(ticket("scan_count"), S01, {})
check("scan_count ticket is left to the ticket (no rule override)", rp is None, rp)

check("retired gate tra_loi_chua_co_cong_cu is absent",
      not hasattr(ts, "tra_loi_chua_co_cong_cu"))

print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
