# -*- coding: utf-8 -*-
"""B66 v2 S3 tester — dinh tuyen dem_serial (tool_selector.dem_serial_plan + select + bang loai tru tools.yaml).
0 Groq / 0 MES / 0 mang. Goc fb91508 khong co dem_serial trong selector => moi cau dem_serial_plan tra ke hoach la
cau "doi cong cu"; test khang dinh tap do chi gom cau dem serial theo may that.
Chay: python tests/test_b66v2_dinh_tuyen_tester.py (tu Backend). Thoat 1 neu co SAI.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI  %s -> %r" % (name, got))


# HAM-CHET V2 (GS E516): dem_serial_plan removed, no production caller
# Every case in this file pinned that function directly (sections 1, 1b, 1c, 3, 4, 5);
# the select() cases were gated on its result, so they are removed with it.

print("%d ca, %d SAI" % (n_ca, fails))
sys.exit(1 if fails else 0)
