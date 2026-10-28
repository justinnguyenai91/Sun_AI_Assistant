# -*- coding: utf-8 -*-
"""MUSE-35-G2 new tests (English names):

- Tier-1 prompt: the chua_hieu kind list in the frame prompt comes from ontology.khung.chua_hieu_loai
  (one source with hieu_cau), not from a typed list in tool_selector. Changing the ontology list must
  change the prompt; typing the old list back must fail this test (mutation M5).
- Startup validation: a missing khung.chua_hieu_loai must raise a clear English error at startup, instead
  of kiem_khung silently dropping every chua_hieu item.
- Display names for no_tool items come from the shared columns.NHAN table (vi/en/ko); plan_metrics itself
  still returns the key, so the conversion is an answer-layer concern.
- Scripted-LLM reachability: goi_tool_select must accept the tool JSON itself (string or bare dict), the
  shape the acceptance harness scripts, so the tier-1 frame can reach kiem_khung at all.

Run (from Backend): ../.venv/bin/python tests/test_multi_metric_g2.py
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
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.columns import nhan  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def sys_prompt():
    return ts._build_messages("lỗi hôm nay", {}, "vi", khung=True)[0]["content"]


# ---- tier-1 prompt comes from ontology, contains chi_so
prompt = sys_prompt()
seg = prompt[prompt.find("chua_hieu"):prompt.find("chua_hieu") + 200]
check("T1 prompt chua_hieu list contains chi_so", "chi_so" in seg, seg)
check("T1 prompt uses the ontology list order", '"loai":"ky|doi_tuong|pham_vi|khac|chi_so"' in prompt, prompt[:0])

reg = get_registry()
khung = (reg._doc or {}).get("khung") or {}
orig_kinds = copy.deepcopy(khung.get("chua_hieu_loai"))
try:
    khung["chua_hieu_loai"] = ["ky", "loai_moi_xyz"]
    patched = sys_prompt()
    check("T2 patched ontology list changes the prompt", "ky|loai_moi_xyz" in patched, patched)
    check("T2 old typed list is gone after patch", "ky|doi_tuong|pham_vi|khac" not in patched, patched)
finally:
    khung["chua_hieu_loai"] = orig_kinds
check("T2 prompt restored after restore", '"loai":"ky|doi_tuong|pham_vi|khac|chi_so"' in sys_prompt())

# ---- startup validation
try:
    appmod._validate_frame_config()
    check("T3 valid config passes startup validation", True)
except Exception as e:
    check("T3 valid config passes startup validation", False, e)
orig_khung = copy.deepcopy(khung)
try:
    broken = copy.deepcopy(khung)
    broken.pop("chua_hieu_loai", None)
    reg._doc["khung"] = broken
    try:
        appmod._validate_frame_config()
        check("T4 missing chua_hieu_loai raises at startup", False, "no error")
    except ValueError as e:
        check("T4 missing chua_hieu_loai raises at startup", "khung.chua_hieu_loai" in str(e), e)
finally:
    reg._doc["khung"] = orig_khung

# ---- display names for no_tool items (answer layer, vi/en/ko)
check("T5 defect_count vi display", nhan("defect_count", "vi") == "Số lỗi", nhan("defect_count", "vi"))
check("T5 defect_count en display", nhan("defect_count", "en") == "Defects", nhan("defect_count", "en"))
check("T5 defect_count ko display", nhan("defect_count", "ko") == "불량 수", nhan("defect_count", "ko"))
check("T5 loss_minutes vi display", nhan("loss_minutes", "vi") == "Thời gian dừng (phút)", nhan("loss_minutes", "vi"))
check("T5 unknown key falls back to the key itself", nhan("oee", "vi") == "oee", nhan("oee", "vi"))
check("T5 unsupported line carries the name", "Số lỗi" in ktl.cau("multi_unsupported", "vi", names="Số lỗi (chưa có công cụ)"))
check("T5 reason phrases exist in vi/en/ko", all(ktl.cau("multi_reason_no_tool", loc) for loc in ("vi", "en", "ko")))
check("T5 clarify lines exist in vi/en/ko", all(ktl.cau("multi_clarify_%s" % code, loc) for code in ("no_period", "mixed_periods", "too_many_metrics") for loc in ("vi", "en", "ko")))

# ---- scripted-LLM reachability of the frame
from app.ai import groq_keys  # noqa: E402

scripted = {"kind": "data", "tool": "loi", "args": {}, "khung": {"loai_cau": "data", "chi_so": ["defect_count"], "cum_ky_nguyen_van": "hôm nay", "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"}}}
orig_chat = groq_keys.chat_async
orig_has = groq_keys.has_keys


async def _scripted(payload, timeout=None, *a, **kw):
    return json.dumps(scripted, ensure_ascii=False)

groq_keys.has_keys = lambda: True
groq_keys.chat_async = _scripted
try:
    out = asyncio.run(ts.goi_tool_select("lỗi hôm nay", {}, "vi"))
    check("T6 scripted string tool JSON is accepted", isinstance(out, dict) and (out.get("obj") or {}).get("tool") == "loi", out)
    check("T6 scripted frame survives kiem_khung", isinstance(out.get("khung"), dict) and "defect_count" in (out["khung"].get("chi_so") or []), out.get("khung"))
finally:
    groq_keys.chat_async = orig_chat
    groq_keys.has_keys = orig_has

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
