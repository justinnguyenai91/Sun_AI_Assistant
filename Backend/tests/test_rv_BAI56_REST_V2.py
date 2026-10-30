# -*- coding: utf-8 -*-
"""MUSE-R-BAI56-REST-V2 reviewer tests (M1, round-2 cross-review of M3's v2 fix).

Expectations come from PHAN-HOI-v2.md and Backend/tests/test_rv_42_NO_V2.py,
NOT from the product code under review. They extend test_rv_BAI56_REST.py
(which covers chua #2/#6, tham_chieu #1, phan_loai #1, roots plant/line)
to cases that test does NOT list, so a v1-style shortening cannot hide
behind the listed indices:
  1. Dropping any OTHER 'chua' edge must name 'vai_tro_canh.chua:'.
  2. Dropping tham_chieu #0 must get the generic 'assign one role'
     message and must NOT be labelled 'vai_tro_canh.chua:'.
  3. A kg.to_chuc root that is not a 'chua' tree root (team/group/
     shift_info, none of them listed in the round-1 reviewer test) must
     name 'chua' in its to_chuc.goc message.
Run: python tests/test_rv_BAI56_REST_V2.py (from Backend).
Prints 'DAT - 0 loi' when the contract holds. Red on BAI56-REST v1
(0001-0005), green on v2 (0001-0008); on the pre-BAI56 master these
tokens were already in the long-form messages, so this test isolates
the v1 regression, not a master-vs-v2 difference.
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
    path = os.path.join(tempfile.mkdtemp(prefix="rvbai56v2_"), "b.yaml")
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(b, f, allow_unicode=True)
    try:
        mhm.nap_b(duong_b=path)
    except Exception as e:  # noqa: BLE001
        return str(e)
    return ""


B0 = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))

for idx in (0, 1, 3, 4, 5):
    edge = B0["vai_tro_canh"]["chua"][idx]
    b = copy.deepcopy(B0)
    b["vai_tro_canh"]["chua"].pop(idx)
    msg = nap_b_msg(b)
    check("drop chua #%d %s->%s names vai_tro_canh.chua:" % (idx, edge["cha"], edge["con"]),
          "vai_tro_canh.chua:" in msg, msg)

edge = B0["vai_tro_canh"]["tham_chieu"][0]
b = copy.deepcopy(B0)
b["vai_tro_canh"]["tham_chieu"].pop(0)
msg = nap_b_msg(b)
check("drop tham_chieu #0 %s->%s generic assign one role" % (edge["cha"], edge["con"]),
      "assign one role" in msg and "vai_tro_canh.chua:" not in msg, msg)

for goc in ("team", "group", "shift_info"):
    b = copy.deepcopy(B0)
    b["kg"]["to_chuc"]["goc"] = goc
    msg = nap_b_msg(b)
    check("to_chuc.goc=%s message names chua" % goc,
          "to_chuc.goc" in msg and "chua" in msg, msg)

print("%d/%d ca dung" % (TOTAL[0] - len(FAILS), TOTAL[0]))
print("DAT — 0 loi" if not FAILS else "CO LOI — %d loi" % len(FAILS))
sys.exit(1 if FAILS else 0)
