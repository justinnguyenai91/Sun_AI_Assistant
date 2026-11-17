# -*- coding: utf-8 -*-
"""MUSE-C16 tester (trimmed).

HAM-CHET V3B (GS E516): khung_vat_ngay removed, no production caller.
All cases that called khung_vat_ngay.doc_khung_vat_ngay were deleted with
the module. Only section 7 survives: it never calls khung_vat_ngay, it
checks that time_expressions.hieu_thoi_gian is stable across repeated
calls for same-day questions (5 cases). Run: python tests/test_muse_c16_tester.py
(from Backend). Prints DAT/HONG, exits 1 on failure.
"""
import io
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner import time_expressions as te

fails = n = 0


def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:220])


# 7. hieu_thoi_gian is stable across repeated calls (same-day questions
# return the same result twice, no stray key). This guards the kept
# time_expressions module, not the removed khung_vat_ngay module.
t0 = date(2026, 10, 20)
for q in ["7h-9h hôm qua", "sản lượng sáng nay", "tối qua", "from 7:00 to 9:00 yesterday", "어제 22시"]:
    a, b = te.hieu_thoi_gian(q, t0), te.hieu_thoi_gian(q, t0)
    chk("hieu_thoi_gian stable " + q, a == b)

print(("HONG — %d loi / %d ca" if fails else "DAT — %d loi / %d ca") % (fails, n))
sys.exit(1 if fails else 0)
