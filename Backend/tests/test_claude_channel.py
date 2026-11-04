# -*- coding: utf-8 -*-
"""Claude (Haiku) channel for every Sun LLM call (owner 04/11, LUAT 1.13 rule 10).

LLM_PROVIDER=claude: groq_keys.chat_async / chat_sync call Claude first; Groq gets the ORIGINAL payload
only when Claude fails (error, no credit, overloaded, refusal, empty, budget cap, no key).
Zero network: the SDK client is a fake, the Groq paths are fakes; the key file is a temp file.
Cases:
  R1 request: system messages merged into one cached block, model haiku, effort low, max_tokens floor,
     temperature / response_format / reasoning_effort not sent
  R2 request: first turn assistant -> a user turn is put first; empty turns dropped
  A1 reply: text blocks joined, ```json fence stripped when JSON was asked, kept otherwise
  A2 reply: stop max_tokens -> finish_reason length; usage mapped to prompt/completion tokens
  S1 chat_async success -> Groq never called, provider counter "claude"
  F1 billing error 402 -> Groq called with the original payload, reason claude_credit
  F2 overloaded 529 / rate limit 429 / timeout / connection -> Groq fallback with the kind as reason
  F3 refusal / empty text -> Groq fallback
  F4 budget cap reached -> no Claude call, reason budget
  F5 no key file -> reason no_key; has_keys True with only the Claude key file
  F6 Claude fails and Groq fails -> the Groq error is raised (busy path unchanged)
  P1 other provider (unset / groq) -> Claude client never built, Groq path as before
  Y1 chat_sync mirrors chat_async (success, fallback)
  K1 the key never appears in logs, counters or the reason
  F7 malformed reply (usage not a number, text not a str) / broken SDK import in the error path -> Groq fallback
  R3 request: consecutive same-role turns joined; system-only payload gets one user turn
  B1 concurrent calls reserve their worst-case cost: a cap of ~2 calls lets exactly 2 of 6 parallel calls through
  B2 prompts above 100K tokens are priced on the 5x rate card
  B3 the reservation stays an upper bound at one char per token, across the 100K rate-card edge
  M  mutation: chat_async skips the Claude channel -> S1 goes red
Run: python tests/test_claude_channel.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import asyncio
import io
import logging
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

TMP = tempfile.mkdtemp(prefix="sun_claude_channel_")
KEY = "fake-claude-key-must-never-leak-0042"
KEY_FILE = os.path.join(TMP, "anthropic.key")
with open(KEY_FILE, "w", encoding="utf-8") as fh:
    fh.write(KEY + "\n")

os.environ.update({"LLM_PROVIDER": "claude", "CLAUDE_KEY_FILE": KEY_FILE, "GROQ_API_KEYS": "",
                   "GROQ_KEYS_FILE": os.path.join(TMP, "no_groq_keys.txt"), "REDIS_ENABLED": "false",
                   "DATABASE_ENABLED": "false"})
for k in ("CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_MIN_MAX_TOKENS", "CLAUDE_BUDGET_USD", "CLAUDE_TIMEOUT",
          "LLM_FALLBACK", "ANTHROPIC_API_KEY"):
    os.environ.pop(k, None)

import anthropic  # noqa: E402
import httpx2  # noqa: E402

from app.ai import claude_client as cc  # noqa: E402
from app.ai import groq_keys  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


class LogCatch(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


CATCH = LogCatch()
logging.getLogger().addHandler(CATCH)
logging.getLogger().setLevel(logging.DEBUG)


def block(text):
    return types.SimpleNamespace(type="text", text=text)


def response(text="ok", stop="end_turn", blocks=None):
    usage = types.SimpleNamespace(input_tokens=100, output_tokens=20, cache_creation_input_tokens=1000,
                                  cache_read_input_tokens=0)
    return types.SimpleNamespace(content=blocks if blocks is not None else [block(text)], stop_reason=stop,
                                 usage=usage, model="claude-haiku-5-5")


def _status_cls(code):
    return {402: anthropic.APIStatusError, 429: anthropic.RateLimitError, 529: anthropic.OverloadedError}.get(
        code, anthropic.APIStatusError)


def _make_status(code, resp, body):
    return _status_cls(code)("x", response=resp, body=body)


class FakeMessages:
    def __init__(self, owner):
        self.owner = owner

    def create(self, **kw):
        self.owner.calls.append(kw)
        out = self.owner.next
        if isinstance(out, BaseException):
            raise out
        return out


class FakeAsyncMessages(FakeMessages):
    async def create(self, **kw):
        if self.owner.yield_first:
            await asyncio.sleep(0.01)
        return FakeMessages.create(self, **kw)


class FakeClient:
    def __init__(self):
        self.calls = []
        self.next = response()
        self.built = 0
        self.yield_first = False


FAKE = FakeClient()


def fake_client(key, sync):
    FAKE.built += 1
    FAKE.last_key_ok = key == KEY
    return types.SimpleNamespace(messages=FakeMessages(FAKE) if sync else FakeAsyncMessages(FAKE))


cc._client = fake_client

GROQ = {"calls": [], "fail": None}


async def fake_groq_async(payload, timeout):
    GROQ["calls"].append(payload)
    if GROQ["fail"]:
        raise RuntimeError(GROQ["fail"])
    return {"model": "groq", "choices": [{"message": {"content": "from groq"}, "finish_reason": "stop"}]}


def fake_groq_sync(payload, timeout=60.0):
    GROQ["calls"].append(payload)
    if GROQ["fail"]:
        raise RuntimeError(GROQ["fail"])
    return {"model": "groq", "choices": [{"message": {"content": "from groq"}, "finish_reason": "stop"}]}


groq_keys._chat_async_groq = fake_groq_async
groq_keys._chat_sync_groq = fake_groq_sync


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


PAYLOAD = {"model": "openai/gpt-oss-120b", "temperature": 0, "max_tokens": 300, "reasoning_effort": "low",
           "response_format": {"type": "json_object"},
           "messages": [{"role": "system", "content": "RULES A"}, {"role": "system", "content": "RULES B"},
                        {"role": "user", "content": "sản lượng hôm nay"}]}


def reset(nxt=None):
    FAKE.calls.clear()
    FAKE.next = nxt if nxt is not None else response('{"kind":"data"}')
    GROQ["calls"].clear()
    GROQ["fail"] = None
    cc.SPENT_USD[0] = 0.0
    cc.RESERVED_USD[0] = 0.0
    FAKE.yield_first = False
    os.environ.pop("CLAUDE_BUDGET_USD", None)


def content(data):
    return data["choices"][0]["message"]["content"]


# R1
req = cc.request_of(PAYLOAD)
check("R1_model", req["model"] == "claude-haiku-5-5", req["model"])
check("R1_effort", req["output_config"] == {"effort": "low"}, str(req["output_config"]))
check("R1_max_tokens_floor", req["max_tokens"] == 4096, str(req["max_tokens"]))
check("R1_system_cached", req["system"] == [{"type": "text", "text": "RULES A\n\nRULES B",
                                             "cache_control": {"type": "ephemeral"}}], str(req.get("system")))
check("R1_messages", req["messages"] == [{"role": "user", "content": "sản lượng hôm nay"}], str(req["messages"]))
check("R1_no_openai_fields", not set(req) & {"temperature", "response_format", "reasoning_effort", "tools"},
      str(sorted(req)))
os.environ["CLAUDE_MIN_MAX_TOKENS"] = "100"
check("R1_max_tokens_kept", cc.request_of(PAYLOAD)["max_tokens"] == 300)
os.environ.pop("CLAUDE_MIN_MAX_TOKENS")

# R2
req = cc.request_of({"messages": [{"role": "assistant", "content": "trước đó"}, {"role": "user", "content": "  "},
                                  {"role": "user", "content": [{"type": "text", "text": "câu mới"}]}]})
check("R2_user_first", [m["role"] for m in req["messages"]] == ["user", "assistant", "user"]
      and req["messages"][2]["content"] == "câu mới" and "system" not in req, str(req))

# A1 / A2
d, r = cc.reply_of(response(blocks=[block("```json\n{\"a\": 1}\n```")]), PAYLOAD)
check("A1_fence_stripped", r is None and content(d) == '{"a": 1}', repr(d))
d, r = cc.reply_of(response(blocks=[block("```json\n{}\n```")]), {"messages": []})
check("A1_fence_kept_plain", content(d).startswith("```json"), repr(d))
d, r = cc.reply_of(response(blocks=[block("phần 1 "), types.SimpleNamespace(type="thinking", thinking=""),
                                    block("phần 2")]), {})
check("A1_joined", content(d) == "phần 1 phần 2", repr(d))
d, r = cc.reply_of(response("cụt", stop="max_tokens"), {})
check("A2_length", d["choices"][0]["finish_reason"] == "length")
check("A2_usage", d["usage"]["prompt_tokens"] == 1100 and d["usage"]["completion_tokens"] == 20, str(d["usage"]))

# S1
reset()
before = groq_keys.PROVIDER_COUNTS.get("claude", 0)
d = run(groq_keys.chat_async(dict(PAYLOAD), 30))
check("S1_claude_answer", content(d) == '{"kind":"data"}' and not GROQ["calls"], repr(d))
check("S1_counter", groq_keys.PROVIDER_COUNTS.get("claude", 0) == before + 1)
check("S1_key_from_file", FAKE.last_key_ok and FAKE.calls and FAKE.calls[0]["timeout"] == 30)


def fallback_case(name, exc_or_resp, want_reason):
    reset(exc_or_resp)
    before = groq_keys.PROVIDER_COUNTS.get("fallback_claude_" + want_reason, 0)
    d = run(groq_keys.chat_async(dict(PAYLOAD), 30))
    ok = (content(d) == "from groq" and len(GROQ["calls"]) == 1 and GROQ["calls"][0] == PAYLOAD
          and groq_keys.PROVIDER_COUNTS.get("fallback_claude_" + want_reason, 0) == before + 1)
    check(name, ok, "%r groq=%d counts=%s" % (d, len(GROQ["calls"]), groq_keys.PROVIDER_COUNTS))


fallback_case("F1_credit", _make_status(402, httpx2.Response(402, request=httpx2.Request("POST", "https://a")),
                                        {"type": "error", "error": {"type": "billing_error"}}), "credit")
fallback_case("F2_overloaded", _make_status(529, httpx2.Response(529, request=httpx2.Request("POST", "https://a")),
                                            {"type": "error", "error": {"type": "overloaded_error"}}), "overloaded")
fallback_case("F2_rate_limit", _make_status(429, httpx2.Response(429, request=httpx2.Request("POST", "https://a")),
                                            {"type": "error", "error": {"type": "rate_limit_error"}}), "rate_limit")
fallback_case("F2_timeout", anthropic.APITimeoutError(request=httpx2.Request("POST", "https://a")), "timeout")
fallback_case("F2_net", anthropic.APIConnectionError(request=httpx2.Request("POST", "https://a")), "net")
fallback_case("F3_refusal", response("", stop="refusal"), "refusal")
fallback_case("F3_empty", response(blocks=[]), "empty")

# F7 malformed reply / broken SDK import
bad_usage = response('{"kind":"data"}')
bad_usage.usage = types.SimpleNamespace(input_tokens="many", output_tokens=1)
fallback_case("F7_bad_usage", bad_usage, "error_ValueError")
fallback_case("F7_text_not_str", response(blocks=[types.SimpleNamespace(type="text", text=123)]), "error_TypeError")
reset(response(blocks=[types.SimpleNamespace(type="text", text=123)]))
d = groq_keys.chat_sync(dict(PAYLOAD), 30)
check("F7_sync_bad_reply", content(d) == "from groq" and GROQ["calls"] == [PAYLOAD], repr(d))
_real_anthropic = sys.modules["anthropic"]
sys.modules["anthropic"] = None  # import anthropic now raises ImportError
fallback_case("F7_sdk_import_broken", RuntimeError("boom"), "error_RuntimeError")
sys.modules["anthropic"] = _real_anthropic

# R3 message shape
req = cc.request_of({"messages": [{"role": "user", "content": "một"}, {"role": "user", "content": "hai"},
                                  {"role": "assistant", "content": "a"}, {"role": "assistant", "content": "b"}]})
check("R3_same_role_joined", req["messages"] == [{"role": "user", "content": "một\n\nhai"},
                                                 {"role": "assistant", "content": "a\n\nb"}], str(req["messages"]))
req = cc.request_of({"messages": [{"role": "system", "content": "RULES"}]})
check("R3_system_only", [m["role"] for m in req["messages"]] == ["user"] and req["system"][0]["text"] == "RULES",
      str(req))

# B1 concurrent reservation
reset()
FAKE.yield_first = True
hold = cc.reserve_usd(cc.request_of(PAYLOAD))
os.environ["CLAUDE_BUDGET_USD"] = repr(hold * 2.5)


async def _six():
    return await asyncio.gather(*[groq_keys.chat_async(dict(PAYLOAD), 30) for _ in range(6)])


outs = run(_six())
check("B1_two_of_six", len(FAKE.calls) == 2 and sum(content(o) == "from groq" for o in outs) == 4,
      "claude calls=%d" % len(FAKE.calls))
check("B1_reservation_released", cc.RESERVED_USD[0] == 0.0, str(cc.RESERVED_USD[0]))
check("B1_spent_under_cap", cc.SPENT_USD[0] <= hold * 2.5, "%s > %s" % (cc.SPENT_USD[0], hold * 2.5))
os.environ.pop("CLAUDE_BUDGET_USD")

# B3 reservation is a true upper bound even at 1 char per token near the 100K rate-card edge
reset()
big = {"max_tokens": 100, "messages": [{"role": "user", "content": "ệ" * 90_000}]}
req = cc.request_of(big)
worst = {"prompt_tokens": 90_000 + 32, "cache_creation_input_tokens": 90_000 + 32, "cache_read_input_tokens": 0,
         "completion_tokens": req["max_tokens"]}
check("B3_reserve_upper_bound", cc.reserve_usd(req) >= cc.cost_usd(worst), "%s < %s" % (cc.reserve_usd(req),
                                                                                       cc.cost_usd(worst)))
over = dict(worst, prompt_tokens=100_033, cache_creation_input_tokens=100_033)
big["messages"][0]["content"] = "ệ" * 100_001
check("B3_reserve_long_card", cc.reserve_usd(cc.request_of(big)) >= cc.cost_usd(over))

# B2 long-prompt rate card
short = {"prompt_tokens": 100_000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
         "completion_tokens": 0}
long_ = dict(short, prompt_tokens=100_001)
check("B2_short_rate", abs(cc.cost_usd(short) - 0.01) < 1e-9, str(cc.cost_usd(short)))
check("B2_long_rate", abs(cc.cost_usd(long_) - 100_001 * 0.5 / 1e6) < 1e-9, str(cc.cost_usd(long_)))

# F4 budget
reset()
os.environ["CLAUDE_BUDGET_USD"] = "0.5"
cc.SPENT_USD[0] = 0.5
d = run(groq_keys.chat_async(dict(PAYLOAD), 30))
check("F4_budget", content(d) == "from groq" and not FAKE.calls, "claude calls=%d" % len(FAKE.calls))
reset()
os.environ["CLAUDE_BUDGET_USD"] = "0.5"
run(groq_keys.chat_async(dict(PAYLOAD), 30))
check("F4_spend_counted", 0 < cc.SPENT_USD[0] < 0.5 and len(FAKE.calls) == 1, str(cc.SPENT_USD[0]))
os.environ.pop("CLAUDE_BUDGET_USD")

# F5 no key file
reset()
os.environ["CLAUDE_KEY_FILE"] = os.path.join(TMP, "missing.key")
d = run(groq_keys.chat_async(dict(PAYLOAD), 30))
check("F5_no_key", content(d) == "from groq" and not FAKE.calls)
check("F5_has_keys_false", groq_keys.has_keys() is False)
os.environ["CLAUDE_KEY_FILE"] = KEY_FILE
check("F5_has_keys_claude_only", groq_keys.has_keys() is True)

# F6 both fail
reset(anthropic.APIConnectionError(request=httpx2.Request("POST", "https://a")))
GROQ["fail"] = "Groq that bai tren moi key: rate limit"
try:
    run(groq_keys.chat_async(dict(PAYLOAD), 30))
    check("F6_raises", False, "no error")
except RuntimeError as exc:
    check("F6_raises", "Groq that bai" in str(exc), str(exc))

# P1 other providers
for value in ("", "groq"):
    reset()
    os.environ["LLM_PROVIDER"] = value
    built = FAKE.built
    d = run(groq_keys.chat_async(dict(PAYLOAD), 30))
    check("P1_" + (value or "unset"), content(d) == "from groq" and FAKE.built == built and not FAKE.calls)
os.environ["LLM_PROVIDER"] = "claude"

# Y1 sync mirror
reset()
d = groq_keys.chat_sync(dict(PAYLOAD), 30)
check("Y1_sync_ok", content(d) == '{"kind":"data"}' and not GROQ["calls"])
reset(_make_status(402, httpx2.Response(402, request=httpx2.Request("POST", "https://a")),
                   {"type": "error", "error": {"type": "billing_error"}}))
d = groq_keys.chat_sync(dict(PAYLOAD), 30)
check("Y1_sync_fallback", content(d) == "from groq" and GROQ["calls"] == [PAYLOAD])

# K1 key never leaks
blob = "\n".join(CATCH.lines) + repr(groq_keys.PROVIDER_COUNTS) + repr(cc.COUNTS)
check("K1_no_key_anywhere", KEY not in blob and "never-leak" not in blob)
check("K1_no_prompt_in_logs", "sản lượng hôm nay" not in "\n".join(CATCH.lines) and "RULES A" not in "\n".join(CATCH.lines))

# M mutation
_real = groq_keys._is_claude_provider
groq_keys._is_claude_provider = lambda: False
reset()
d = run(groq_keys.chat_async(dict(PAYLOAD), 30))
groq_keys._is_claude_provider = _real
check("M", content(d) == "from groq", "mutation not caught")

if ERRORS:
    print("HONG — %d loi / %d ca" % (len(ERRORS), COUNT[0]))
    sys.exit(1)
print("DAT — 0 loi / %d ca" % COUNT[0])
