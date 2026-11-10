# -*- coding: utf-8 -*-
"""DEM4 cache log (M1, V2): one [LLM-usage] line per Claude turn.

Zero network: the SDK client is a fake, the key is stubbed via _read_key, and
the test runs without the real anthropic SDK installed (claude_client imports
it lazily; the fake client replaces _client before any call).

Cases (expectations from de-bai.md, not from the code under test):
  U1 async success, cache hit: line has all five numeric fields, input is the
     whole prompt (plain + cache_write + cache_read), ms is a non-negative int
  U2 sync success: same checks on chat_sync
  U3 usage missing the cache fields: they count as 0
  U4 usage None: every field is 0, the line is still written
  U5 async schema-rejected retry: the failed attempt logs nothing, the retry
     logs its own usage once
  U6 refusal: no reply data, but the turn still logs its usage
  U7 sync schema-rejected retry: same as U5 on chat_sync
  K1 the key, the prompt text and any sk-ant / gsk_ string never appear in logs
Removing the log line in claude_client makes U1-U7 go red (verified by hand).
Run: python tests/test_dem4_cache_log.py (from Backend). Last line "DAT — 0 loi / N ca".
"""
import asyncio
import io
import logging
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

KEY = "fake-claude-key-must-never-leak-0042"

for k in ("CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_MIN_MAX_TOKENS", "CLAUDE_BUDGET_USD"):
    os.environ.pop(k, None)

from app.ai import claude_client as cc  # noqa: E402

# No key file: _read_key is stubbed to return the fake key, so the test never
# touches a key file (the file-reading path is covered by test_claude_channel).
cc._read_key = lambda: KEY  # noqa: E731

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


def response(text='{"kind":"data"}', stop="end_turn", usage=None):
    if usage is None:
        usage = types.SimpleNamespace(input_tokens=100, output_tokens=20,
                                      cache_creation_input_tokens=1000,
                                      cache_read_input_tokens=800)
    return types.SimpleNamespace(content=[block(text)], stop_reason=stop,
                                 usage=usage, model="claude-haiku-5-5")


def usage_ns(inp, out, cw, cr):
    return types.SimpleNamespace(input_tokens=inp, output_tokens=out,
                                 cache_creation_input_tokens=cw,
                                 cache_read_input_tokens=cr)


class SchemaError(Exception):
    def __init__(self):
        super().__init__("schema rejected")
        self.status_code = 400
        self.body = {"error": {"message": "schema not supported",
                               "type": "invalid_request_error"}}


class FakeMessages:
    def __init__(self, owner):
        self.owner = owner

    def create(self, **kw):
        self.owner.calls.append(kw)
        out = self.owner.plan.pop(0)
        if isinstance(out, BaseException):
            raise out
        return out


class FakeAsyncMessages(FakeMessages):
    async def create(self, **kw):
        return FakeMessages.create(self, **kw)


class FakeClient:
    def __init__(self):
        self.calls = []
        self.plan = [response()]


FAKE = FakeClient()


def fake_client(key, sync):
    assert key == KEY, "fake client got the wrong key"
    return types.SimpleNamespace(messages=FakeMessages(FAKE) if sync else FakeAsyncMessages(FAKE))


cc._client = fake_client

PAYLOAD = {"model": "openai/gpt-oss-120b", "temperature": 0, "max_tokens": 300,
           "messages": [{"role": "system", "content": "RULES A"},
                        {"role": "user", "content": "sản lượng hôm nay"}]}

SCHEMA_PAYLOAD = dict(PAYLOAD, response_format={"type": "json_schema",
                                                "json_schema": {"name": "other",
                                                                "schema": {"type": "object"}}})


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def reset(plan=None):
    FAKE.calls.clear()
    FAKE.plan = list(plan) if plan is not None else [response()]
    CATCH.lines.clear()
    cc.SPENT_USD[0] = 0.0
    cc.RESERVED_USD[0] = 0.0
    os.environ.pop("CLAUDE_BUDGET_USD", None)


LINE_RE = re.compile(r"^\[LLM-usage\] provider=claude ms=(\d+) input=(\d+) cache_read=(\d+)"
                     r" cache_write=(\d+) output=(\d+)$")


def usage_lines():
    return [line for line in CATCH.lines if line.startswith("[LLM-usage]")]


def check_line(name, want):
    lines = usage_lines()
    check(name + "_one_line", len(lines) == 1, "lines=%r" % (lines,))
    if len(lines) != 1:
        return
    m = LINE_RE.match(lines[0])
    check(name + "_format", m is not None, lines[0])
    if m is None:
        return
    ms, inp, cr, cw, out = (int(x) for x in m.groups())
    check(name + "_ms", ms >= 0, str(ms))
    check(name + "_values", (inp, cr, cw, out) == want,
          "got (%d, %d, %d, %d) want %r" % (inp, cr, cw, out, want))
    check(name + "_no_purpose", "purpose=" not in lines[0], lines[0])


# U1 async success, cache hit
reset([response(usage=usage_ns(100, 20, 1000, 800))])
d, r = run(cc.chat(dict(PAYLOAD), 30))
check("U1_reason", r is None, str(r))
check("U1_content", d["choices"][0]["message"]["content"] == '{"kind":"data"}', repr(d))
check_line("U1", (1900, 800, 1000, 20))

# U2 sync success, cache read only
reset([response(usage=usage_ns(50, 10, 0, 5000))])
d, r = cc.chat_sync(dict(PAYLOAD), 30)
check("U2_reason", r is None, str(r))
check_line("U2", (5050, 5000, 0, 10))

# U3 usage missing the cache fields
reset([response(usage=types.SimpleNamespace(input_tokens=50, output_tokens=5))])
d, r = run(cc.chat(dict(PAYLOAD), 30))
check("U3_reason", r is None, str(r))
check_line("U3", (50, 0, 0, 5))

# U4 usage None
resp = response()
resp.usage = None
reset([resp])
d, r = run(cc.chat(dict(PAYLOAD), 30))
check("U4_reason", r is None, str(r))
check_line("U4", (0, 0, 0, 0))

# U5 async schema-rejected retry logs only the retry
reset([SchemaError(), response(usage=usage_ns(10, 3, 200, 123))])
d, r = run(cc.chat(dict(SCHEMA_PAYLOAD), 30))
check("U5_reason", r is None, str(r))
check_line("U5", (333, 123, 200, 3))

# U6 refusal: no reply data, the turn still logs its usage
reset([response("", stop="refusal", usage=usage_ns(40, 0, 30, 7))])
d, r = run(cc.chat(dict(PAYLOAD), 30))
check("U6_refusal", d is None and r == "refusal", repr((d, r)))
check_line("U6", (77, 7, 30, 0))

# U7 sync schema-rejected retry
reset([SchemaError(), response(usage=usage_ns(10, 3, 200, 123))])
d, r = cc.chat_sync(dict(SCHEMA_PAYLOAD), 30)
check("U7_reason", r is None, str(r))
check_line("U7", (333, 123, 200, 3))

# K1 nothing secret in any captured log line
blob = "\n".join(CATCH.lines)
check("K1_no_key", KEY not in blob)
check("K1_no_key_prefix", "sk-ant" not in blob and "gsk_" not in blob, blob[-500:])
check("K1_no_prompt", "sản lượng hôm nay" not in blob and "RULES A" not in blob)

print("%s — %d loi / %d ca" % ("DAT" if not ERRORS else "HONG", len(ERRORS), COUNT[0]))
sys.exit(1 if ERRORS else 0)
