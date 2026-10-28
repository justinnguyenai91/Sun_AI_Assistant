# -*- coding: utf-8 -*-
"""MUSE-R-35-G2-V2 cross-review test (English names).

Lock the tier-1 prompt when the frame switch is off. With
HIEU_CAU_KHUNG=tat and HIEU_CAU_THOI_GIAN=tat the production path
builds the prompt with khung=False, so the system prompt must be
byte-identical to the original production prompt: the constants below
were measured on the pre-change commit (goc) and re-measured on the
reviewed commit, and they agree (length 4265, sha256 starting
3ae4759c). The G2 change adds exactly "|chi_so" (7 characters) to
the frame-on prompt only; it must never leak into this off prompt, so
a mutation that inserts "|chi_so" here must turn this test red.

Run (from Backend): python3 tests/test_rv_35_G2_V2.py
"""
import hashlib
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})
os.environ["HIEU_CAU_KHUNG"] = "tat"
os.environ["HIEU_CAU_THOI_GIAN"] = "tat"

from app.planner import tool_selector as ts  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


EXPECTED_LEN = 4265
EXPECTED_SHA = "3ae4759cd7d74d181d4c8b73fc4f02c6d45cc9adf6a2a6909e8a521e4c1e90c9"

check("off: frame switch reads tat", ts.che_do_khung() == "tat", ts.che_do_khung())
check("off: time switch reads tat", ts.che_do_thoi_gian() == "tat", ts.che_do_thoi_gian())

# The production call site passes khung=(che_do_khung() != "tat").
for question, locale, ctx in [
    ("loi thang truoc", "vi", {}),
    ("san luong hom nay", "vi", {}),
    ("loi thang truoc", "en", {}),
    ("loi thang truoc", "vi", {"factory_code": "TMS"}),
]:
    msgs = ts._build_messages(question, ctx, locale, khung=ts.che_do_khung() != "tat")
    prompt = msgs[0]["content"]
    check("off: system prompt length %s/%s" % (question, locale), len(prompt) == EXPECTED_LEN, len(prompt))
    check("off: system prompt sha %s/%s" % (question, locale), hashlib.sha256(prompt.encode()).hexdigest() == EXPECTED_SHA, hashlib.sha256(prompt.encode()).hexdigest())
    check("off: no frame kind marker %s/%s" % (question, locale), "|chi_so" not in prompt, prompt.count("|chi_so"))
    check("off: no frame section %s/%s" % (question, locale), '"khung"' not in prompt and "chua_hieu" not in prompt and "DANH MUC KHUNG" not in prompt, prompt)

print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
