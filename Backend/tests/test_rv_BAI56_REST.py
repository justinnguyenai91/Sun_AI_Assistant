# -*- coding: utf-8 -*-
"""MUSE-R-BAI56-REST reviewer tests (M1 cross-review of M3's BAI56-REST fix).

Expectations come from Backend/tests/test_rv_42_NO_V2.py (a prior reviewer
test already in the repo), NOT from the product code under review:
  1. Dropping a 'chua' edge from B must make nap_b fail with the specific
     role name 'vai_tro_canh.chua:', not a generic message.
  2. Dropping a non-'chua' edge must get the generic 'assign one role'
     message, and must NOT be labelled 'vai_tro_canh.chua:'.
  3. A kg.to_chuc root that is not a 'chua' tree root must say so with
     the word 'chua' in the to_chuc.goc message.

These are the cases M3's shortening broke: on the reviewed code the
messages are 'no chua parent', 'role missing' and "to_chuc.goc ...
invalid (...)", which lose the specific role name / instruction / 'chua'
word above. Run: python tests/test_rv_BAI56_REST.py (from Backend).
Prints 'DAT - 0 loi' when the contract holds.
"""
import copy
import os
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.dw import mo_hinh_mien as mhm  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, cond, detail=""):
    TOTAL[0] += 1
    if cond:
        print("DAT  %s" % name)
    else:
        FAILS.append(name)
        print("SAI  %s  %s" % (name, str(detail)[:200]))


def nap_b_msg(b):
    path = os.path.join(tempfile.mkdtemp(prefix="rvbai56_"), "b.yaml")
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(b, f, allow_unicode=True)
    try:
        mhm.nap_b(duong_b=path)
    except Exception as e:  # noqa: BLE001
        return str(e)
    return ""


B0 = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))

# 1. dropping a 'chua' edge must name the specific role
for idx in (2, 6):
    edge = B0["vai_tro_canh"]["chua"][idx]
    b = copy.deepcopy(B0)
    b["vai_tro_canh"]["chua"].pop(idx)
    msg = nap_b_msg(b)
    check("drop chua #%d %s->%s names vai_tro_canh.chua:" % (idx, edge["cha"], edge["con"]),
          "vai_tro_canh.chua:" in msg, msg)

# 2. dropping a non-'chua' edge must get the generic instruction
for role in ("tham_chieu", "phan_loai"):
    edge = B0["vai_tro_canh"][role][1]
    b = copy.deepcopy(B0)
    b["vai_tro_canh"][role].pop(1)
    msg = nap_b_msg(b)
    check("drop %s #1 %s->%s generic assign one role" % (role, edge["cha"], edge["con"]),
          "assign one role" in msg and "vai_tro_canh.chua:" not in msg, msg)

# 3. a non-'chua' org root must name 'chua' in its message
for goc in ("plant", "line"):
    b = copy.deepcopy(B0)
    b["kg"]["to_chuc"]["goc"] = goc
    msg = nap_b_msg(b)
    check("to_chuc.goc=%s message names chua" % goc,
          "to_chuc.goc" in msg and "chua" in msg, msg)

print("%d/%d ca dung" % (TOTAL[0] - len(FAILS), TOTAL[0]))
print("DAT — 0 loi" if not FAILS else "CO LOI — %d loi" % len(FAILS))
sys.exit(1 if FAILS else 0)
