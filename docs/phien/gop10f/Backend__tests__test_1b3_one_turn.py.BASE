# -*- coding: utf-8 -*-
"""1B.3 (one brain): each question is understood by exactly ONE LLM call.

Zero Groq / MES / DB / Redis: fake groq_keys.chat_async records every payload and its meter purpose.
Cases:
  C1 one brain on: select() makes one call (purpose tool_select), understand_time is never called
  C2 the prompt carries the time block with ontology examples, HISTORY, SUMMARY_OLDER and NOW
  C3 HISTORY: at most CONTEXT_TURNS turns, oldest first; answers are descriptions, never answer text
  C4 CONTEXT_TOKEN_CAP drops the oldest turns first
  C5 the cache key changes with the window (a follow-up never reuses a plan made for another history)
  C6 the ONE_BRAIN flag is gone (1B.5): no env value brings back the time call
  C7 intent parser: allow_llm=False never calls the LLM
  C8 system prompt is the same for two different windows (only the user message changes)
  C9 app.py: rewriter skipped and intent parse without LLM under one brain (source check)
  M  mutations: re-enable the time call / leak answer text -> named cases go red
Run: python tests/test_1b3_one_turn.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import asyncio
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-1b3", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_1b3",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)

from app.planner import tool_selector as ts  # noqa: E402
from app.planner import time_understanding as tu  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.usage import meter  # noqa: E402

LOI = []
CA = [0]
CALLS = []
TIME_CALLS = []

REPLY = {"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"},
         "khung": {"thoi_gian": {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc", "nguyen_van": "hom qua"}}}


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


async def fake_chat(payload, timeout=None):
    CALLS.append({"payload": payload, "purpose": getattr(meter, "_purpose_name", None)})
    return {"choices": [{"message": {"content": json.dumps(REPLY)}, "finish_reason": "stop"}]}


async def fake_time(text, locale="vi"):
    TIME_CALLS.append(text)
    return {"kieu": "khong_co"}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True
tu.understand_time = fake_time

# record the meter purpose active at call time
_orig_purpose = meter.purpose


class _Purpose:
    def __init__(self, name):
        self.name, self.inner = name, _orig_purpose(name)

    def __enter__(self):
        meter._purpose_name = self.name
        return self.inner.__enter__()

    def __exit__(self, *a):
        meter._purpose_name = None
        return self.inner.__exit__(*a)


meter.purpose = _Purpose

TURNS = [
    {"question": "san luong TMS hom qua", "answer": {"query_type": "report", "entity": "production",
                                                    "execution_plan": {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}},
                                                    "result_rows": 4}},
    {"question": "xin chao", "answer": {"query_type": None, "entity": None, "execution_plan": None, "result_rows": None}},
    {"question": "theo tung line", "answer": {"query_type": "report", "entity": "production",
                                             "execution_plan": {"entity": "production", "group_by": ["line"], "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}},
                                             "result_rows": 12}},
    {"question": "con defect thi sao", "answer": {"query_type": "report", "entity": "defect",
                                                 "execution_plan": {"turn_record": {"question_type": "data", "tool": "loi", "entity": "defect", "factory": "FAC01",
                                                                                    "period": {"kind": "ky_lich", "from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}},
                                                 "result_rows": 7}},
]


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def select_with(ctx, text="san luong hom qua"):
    CALLS.clear()
    TIME_CALLS.clear()
    ts._khung_luot.set(None)
    return run(ts.select(text, dict(ctx), "vi"))


def user_msg(call):
    return call["payload"]["messages"][1]["content"]


def system_msg(call):
    return call["payload"]["messages"][0]["content"]


# C1
plan = select_with({"factory_code": "FAC01", "history": TURNS})
check("C1_one_call", len(CALLS) == 1, "calls=%d" % len(CALLS))
check("C1_purpose_tool_select", CALLS and CALLS[0]["purpose"] == "tool_select", str([c["purpose"] for c in CALLS]))
check("C1_no_time_call", TIME_CALLS == [], str(TIME_CALLS))
check("C1_plan_data", isinstance(plan, dict) and plan.get("tool") == "san_luong", str(plan)[:200])

# C2
sysm, usr = (system_msg(CALLS[0]), user_msg(CALLS[0])) if CALLS else ("", "")
check("C2_time_block", "\"thoi_gian\":{\"kieu\"" in sysm)
check("C2_time_examples", "thoi_gian examples:" in sysm)
check("C2_window_lines", "HISTORY (oldest first):" in usr and "SUMMARY_OLDER:" in usr and "\nNOW: " in usr)
check("C2_prompt_size", len(sysm) + len(usr) < 12450, "chars=%d" % (len(sysm) + len(usr)))  # 12000 + 450: GS E69 allowance for the danh_muc contract + bieu_do default (KHOAN-NHOM-0811)

# C3
hist = usr.split("HISTORY (oldest first):\n", 1)[-1].split("\nSUMMARY_OLDER:", 1)[0]
lines = [x for x in hist.split("\n") if x.startswith("[-")]
check("C3_three_turns", len(lines) == 3, str(lines))
check("C3_oldest_first", lines and lines[0].startswith("[-3] Q: xin chao") and lines[-1].startswith("[-1] Q: con defect"), str(lines))
check("C3_turn_record_used", "period=ky_lich(2026-11-02..2026-11-02)" in hist and "rows=7" in hist, hist)
check("C3_fallback_description", "entity=production" in hist and "group_by=line" in hist and "rows=12" in hist, hist)
check("C3_chat_turn", "A: type=chat_or_ask_back" in hist, hist)
os.environ["CONTEXT_TURNS"] = "1"
check("C3_turns_config", ts.history_block(TURNS).count("\n") == 0 and ts.history_block(TURNS).startswith("[-1] Q: con defect"),
      ts.history_block(TURNS))
os.environ["CONTEXT_TURNS"] = "0"
check("C3_turns_zero", ts.history_block(TURNS) == "")
os.environ.pop("CONTEXT_TURNS")
leak = [{"question": "q", "answer": {"query_type": "report", "entity": "production", "content": "San luong la 98765",
                                     "execution_plan": {}, "result_rows": 3}}]
check("C3_no_answer_text", "98765" not in ts.history_block(leak), ts.history_block(leak))

# C4
long_turns = [{"question": "cau %d " % i + "x" * 290, "answer": None} for i in range(3)]
os.environ["CONTEXT_TOKEN_CAP"] = "100"
blk = ts.history_block(long_turns)
check("C4_cap_drops_oldest", blk.count("[-") == 1 and "cau 2" in blk, blk[:80])
os.environ.pop("CONTEXT_TOKEN_CAP")

# C5
k1 = ts._khoa_cache("theo tung line", {"factory_code": "FAC01", "history": TURNS[:1]}, "vi")
k2 = ts._khoa_cache("theo tung line", {"factory_code": "FAC01", "history": TURNS[:2]}, "vi")
check("C5_cache_key_window", k1 != k2)

# C6 (1B.5): the flag is gone; ONE_BRAIN=tat / HIEU_CAU_THOI_GIAN=tat no longer bring back the time call
os.environ["ONE_BRAIN"] = "tat"
os.environ["HIEU_CAU_THOI_GIAN"] = "tat"
select_with({"factory_code": "FAC01"})
check("C6_flag_removed_no_time_call", len(TIME_CALLS) == 0 and len(CALLS) == 1, "%s %d" % (TIME_CALLS, len(CALLS)))
check("C6_window_always", CALLS and "HISTORY (oldest first):" in user_msg(CALLS[0]))
os.environ.pop("ONE_BRAIN")
os.environ.pop("HIEU_CAU_THOI_GIAN")

# C7
from app.intent.llm_intent_parser import LLMIntentParser  # noqa: E402


class _NoLLM:
    called = 0

    def __getattr__(self, name):
        _NoLLM.called += 1
        raise AssertionError("llm used")


p = LLMIntentParser(llm_client=_NoLLM(), enable_llm=True)
p._rule_based_parse = lambda q: None


async def _boom(q):
    _NoLLM.called += 1
    raise AssertionError("llm used")


p._llm_parse = _boom
run(p.parse("cau la", allow_llm=False))
check("C7_intent_no_llm", _NoLLM.called == 0, str(_NoLLM.called))

# C8
select_with({"factory_code": "FAC01", "history": TURNS[:1]})
s1 = system_msg(CALLS[0]) if CALLS else "a"
select_with({"factory_code": "FAC01", "history": TURNS})
s2 = system_msg(CALLS[0]) if CALLS else "b"
check("C8_system_static", s1 == s2)

# C9
src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
check("C9_rewriter_off", "elif tool_selector.one_brain():" in src and "[Rewriter] off: one brain" in src)
check("C9_intent_rules_only", "intent = await intent_parser.parse(effective_input)" in src)
check("C9_window_passed", "context_manager.recent_turns(" in src)

# M: mutations
_m_ok = []
_real_select_src = ts.select


async def _mutant_select(user_input, saved_context, locale="vi", luot=None):
    await tu.understand_time(user_input, locale)
    return await _real_select_src(user_input, saved_context, locale, luot)


ts.select = _mutant_select
select_with({"factory_code": "FAC01"})
_m_ok.append(len(TIME_CALLS) != 0)  # C1_no_time_call would go red
ts.select = _real_select_src
_real_describe = ts.describe_turn
ts.describe_turn = lambda a: str((a or {}).get("content") or "")
_m_ok.append("98765" in ts.history_block(leak))  # C3_no_answer_text would go red
ts.describe_turn = _real_describe
check("M_mutations_caught", all(_m_ok), str(_m_ok))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
