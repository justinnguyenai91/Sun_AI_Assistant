# -*- coding: utf-8 -*-
"""MUSE-R-35-G2 cross-review tests (English names).

Two errors of the reviewed MUSE-35-G2 change, each red on that change:
- RV1: goi_tool_select must accept only the real Groq envelope. A bare tool
  dict (no choices) is not a Groq response: every other fake Groq in this
  repo returns {"choices": [{"message": {"content": json}}]}, and every other
  product caller parses choices. Accepting a bare dict in product code only
  makes the scripted-LLM harness work; it is a test-shaped accommodation.
- RV2: _validate_frame_config must report a missing key as a code, as in
  BAI57-V3 (for example FRAME_CONFIG_MISSING: KEY=khung.chua_hieu_loai),
  not as an English sentence. The sentence form is what the bai56 scanner
  newly flags for this function.

Run (from Backend): ../.venv/bin/python tests/test_rv_35_G2.py
"""
import asyncio
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu", "TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000"})
os.environ["HIEU_CAU_KHUNG"] = "bat"

import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app import app as appmod  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def scripted_frame(tool, key):
    return {"kind": "data", "tool": tool, "args": {}, "khung": {"loai_cau": "data", "chi_so": [key], "cum_ky_nguyen_van": "hom nay", "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}}}


orig_chat = groq_keys.chat_async
orig_has = groq_keys.has_keys


def run_bare(sentence, tool, key):
    async def _bare(payload, timeout=None, *a, **kw):
        return scripted_frame(tool, key)
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _bare
    try:
        return asyncio.run(ts.goi_tool_select(sentence, {}, "vi"))
    finally:
        groq_keys.chat_async = orig_chat
        groq_keys.has_keys = orig_has


# RV1: bare dicts in vi/ko/en, different tools, must not become a frame.
for sentence, tool, key in [
    ("loi hom nay", "loi", "defect_count"),
    ("dung may hom nay", "dung_may", "loss_minutes"),
    ("defects today", "loi", "defect_count"),
    ("downtime today", "dung_may", "loss_minutes"),
    ("오늘 불량", "loi", "defect_count"),
]:
    out = run_bare(sentence, tool, key)
    check("RV1 bare dict is not accepted: %s" % sentence, not out.get("obj") and out.get("loi") == "json_hong", out)

# Control: the real envelope shape is still accepted.
async def _envelope(payload, timeout=None, *a, **kw):
    return {"choices": [{"message": {"content": json.dumps(scripted_frame("loi", "defect_count"), ensure_ascii=False)}}]}
groq_keys.has_keys = lambda: True
groq_keys.chat_async = _envelope
try:
    out = asyncio.run(ts.goi_tool_select("loi hom nay", {}, "vi"))
    check("RV1 control envelope is accepted", (out.get("obj") or {}).get("tool") == "loi", out)
finally:
    groq_keys.chat_async = orig_chat
    groq_keys.has_keys = orig_has

# RV2: startup config errors must be codes, not English sentences.
validate = getattr(appmod, "_validate_frame_config", None)
if validate is None:
    check("RV2 no new validator on this code (no new bai56 flag)", True)
else:
    reg = get_registry()
    khung = (reg._doc or {}).get("khung") or {}
    orig_khung = copy.deepcopy(khung)

    def expect_code(name, broken):
        reg._doc["khung"] = broken
        try:
            validate()
            check(name, False, "no error")
        except ValueError as e:
            msg = str(e)
            check(name, msg.startswith("FRAME_CONFIG_") and "KEY=" in msg and "missing ontology configuration" not in msg, msg)
        finally:
            reg._doc["khung"] = orig_khung
    try:
        validate()
        check("RV2 control valid config passes", True)
    except Exception as e:
        check("RV2 control valid config passes", False, e)
    broken = copy.deepcopy(orig_khung)
    broken.pop("chua_hieu_loai", None)
    expect_code("RV2 missing chua_hieu_loai is a code", broken)
    broken = copy.deepcopy(orig_khung)
    broken.pop("max_metrics_per_question", None)
    expect_code("RV2 missing max_metrics_per_question is a code", broken)
    broken = copy.deepcopy(orig_khung)
    broken["max_metrics_per_question"] = 0
    expect_code("RV2 invalid max_metrics_per_question is a code", broken)
    reg._doc["khung"] = None
    try:
        validate()
        check("RV2 missing khung section is a code", False, "no error")
    except ValueError as e:
        msg = str(e)
        check("RV2 missing khung section is a code", msg.startswith("FRAME_CONFIG_") and "KEY=" in msg and "missing ontology configuration" not in msg, msg)
    finally:
        reg._doc["khung"] = orig_khung

print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
