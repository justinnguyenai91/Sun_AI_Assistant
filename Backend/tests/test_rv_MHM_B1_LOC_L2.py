# -*- coding: utf-8 -*-
"""Reviewer test for MUSE-R-MHM-B1-LOC-L2 (cross-review of MUSE-MHM-B1-LOC-L2).

Red test: bai56 acceptance requires ZERO errors, but after the article's
patches bai56 still reports 1 error (I1) for three functions in
app/dw/quet_luoc_do.py whose Vietnamese strings are not in the bai56
exception list. This test reuses bai56's own scanner (the same one
test_bai56.py uses) on that one file and asserts the unlisted set is
empty, so it FAILS on the article's code with exactly those three keys.
It does not copy any product table or regex; it checks behaviour (the
scanner's verdict on the shipped file).

Run: python tests/test_rv_MHM_B1_LOC_L2.py (from Backend).
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import _bai56_quet_cau as _qc  # noqa: E402
import _bai56_viet_ngoai_le as _vnl  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS  " if cond else "FAIL  ") + name + (" | %s" % detail if detail and not cond else ""))
    if not cond:
        fails += 1


def test_bai56_i1_quet_luoc_do_has_no_unlisted_vietnamese_strings():
    rel = "app/dw/quet_luoc_do.py"
    with open(os.path.join(BACKEND, rel), encoding="utf-8") as fh:
        found = _qc.quet(fh.read(), rel, _qc.khoa_khai_bao())
    unlisted = sorted(k for k in found if k not in _vnl.VIET_NGOAI_LE)
    check("bai56 I1: quet_luoc_do.py has no unlisted Vietnamese strings", not unlisted, str(unlisted))


test_bai56_i1_quet_luoc_do_has_no_unlisted_vietnamese_strings()
print("RESULT: %d failed / %d cases" % (fails, total))
sys.exit(1 if fails else 0)
