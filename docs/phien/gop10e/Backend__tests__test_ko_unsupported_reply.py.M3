# -*- coding: utf-8 -*-
"""KO-CCCC retired (GS E405): the unsupported-tool reply gate is gone.

This suite used to call tool_selector.tra_loi_chua_co_cong_cu directly
(9 question cases in vi/en/ko plus 2 fallback cases with a mocked
registry entry). That pre-LLM gate had no production caller left -- the
live B70a gate in app.py reads the LLM ticket instead (E326) -- so GS
E405 deleted the function and every direct-call case with it. What
remains here is the removal pin: the attribute must stay absent, so no
code path can silently resurrect a raw-text gate in front of the LLM.

Run: python tests/test_ko_unsupported_reply.py (from Backend).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


check("retired gate tra_loi_chua_co_cong_cu is absent",
      not hasattr(ts, "tra_loi_chua_co_cong_cu"))

if __name__ == "__main__":
    print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
