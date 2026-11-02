# -*- coding: utf-8 -*-
"""MUSE-M1B-KENH: LLM channel selection in groq_keys.chat_async.

Run:  python tests/test_m1_llm_channel.py   (from Backend; no MES / DB / real network)
All fake servers are httpx.MockTransport handlers; no real HTTP is sent.
"""
import asyncio
import io
import json
import logging
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Groq keys must be present before importing groq_keys (it reads them at import
# time for the default file path, and _load reads the env on every reset).
_GROQ_FILE = tempfile.NamedTemporaryFile(delete=False, suffix=".txt")
_GROQ_FILE.close()
_MUSE_KEY_FILE = tempfile.NamedTemporaryFile(delete=False, suffix=".txt")
_MUSE_KEY_FILE.write(b"sk-TEST-SECRET-123\n")
_MUSE_KEY_FILE.close()
SECRET = "sk-TEST-SECRET-123"
GROQ_KEY = "gsk-fake-groq-key-1234567890abcdef"
os.environ["GROQ_API_KEYS"] = GROQ_KEY
os.environ["GROQ_KEYS_FILE"] = _GROQ_FILE.name
os.environ.pop("LLM_PROVIDER", None)

import httpx  # noqa: E402
from app.ai import groq_keys as gk  # noqa: E402
from app.usage import meter  # noqa: E402

MUSE_URL = "http://muse-gw.test/v1/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

LOGS = []


class _ListHandler(logging.Handler):
    def emit(self, record):
        try:
            LOGS.append(record.getMessage())
        except Exception:
            pass


_gk_logger = logging.getLogger("app.ai.groq_keys")
_gk_logger.setLevel(logging.INFO)
_gk_logger.addHandler(_ListHandler())

CAPTURED = []  # (host, headers dict, body bytes)
STATE = {"muse_mode": "ok", "groq_mode": "ok"}


def _muse_body(content=None, tool_calls=None):
    msg = {}
    if content is not None:
        msg["content"] = content
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    return {"choices": [{"message": msg}], "model": "muse-spark"}


def _handler(request):
    body = request.content or b""
    CAPTURED.append((request.url.host, dict(request.headers), body))
    if request.url.host == "muse-gw.test":
        mode = STATE["muse_mode"]
        if mode == "net":
            raise httpx.ConnectError("fake connect", request=request)
        if mode == "timeout":
            raise httpx.TimeoutException("fake timeout", request=request)
        if mode == "http500":
            return httpx.Response(500, text="muse error")
        if mode == "bad_json":
            return httpx.Response(200, text="{not json")
        if mode == "empty":
            return httpx.Response(200, json=_muse_body())
        if mode == "tool_calls":
            return httpx.Response(200, json=_muse_body(tool_calls=[{"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]))
        if mode == "usage":
            _body = _muse_body(content="muse-answer")
            _body["usage"] = {"prompt_tokens": 7, "completion_tokens": 8}
            return httpx.Response(200, json=_body)
        return httpx.Response(200, json=_muse_body(content="muse-answer"))
    mode = STATE["groq_mode"]
    if mode == "http500":
        return httpx.Response(500, text="groq error")
    return httpx.Response(200, json={"choices": [{"message": {"content": "groq-answer"}}], "model": "groq-model"})


def _reset(muse_mode="ok", groq_mode="ok"):
    STATE["muse_mode"] = muse_mode
    STATE["groq_mode"] = groq_mode
    CAPTURED.clear()
    LOGS.clear()
    for key in ("LLM_PROVIDER", "MUSE_GW_URL", "MUSE_GW_MODEL", "MUSE_GW_KEY_FILE", "MUSE_TIMEOUT"):
        os.environ.pop(key, None)
    os.environ["MUSE_GW_URL"] = MUSE_URL
    os.environ["MUSE_GW_KEY_FILE"] = _MUSE_KEY_FILE.name
    if hasattr(gk, "PROVIDER_COUNTS"):
        gk.PROVIDER_COUNTS.clear()
    if hasattr(gk, "_TEST_TRANSPORT"):
        gk._TEST_TRANSPORT = httpx.MockTransport(_handler)
    gk._keys = []
    gk._loaded = False
    gk._file_stamp = None
    gk._cursor = 0
    gk._cooldown.clear()


def _groq_reqs():
    return [c for c in CAPTURED if c[0] == "api.groq.com"]


def _muse_reqs():
    return [c for c in CAPTURED if c[0] == "muse-gw.test"]


def _body_json(entry):
    return json.loads(entry[2].decode("utf-8")) if entry[2] else None


def _run(payload, timeout=30):
    return asyncio.run(gk.chat_async(payload, timeout=timeout))


def _run_with_purpose(payload, purpose):
    async def _go():
        with meter.purpose(purpose):
            return await gk.chat_async(payload, timeout=30)
    return asyncio.run(_go())


PAYLOAD = {
    "model": "groq-model",
    "messages": [{"role": "user", "content": "hello"}],
    "temperature": 0,
    "max_tokens": 10,
    "reasoning_effort": "low",
    "response_format": {"type": "json_object"},
    "tools": [{"type": "function", "function": {"name": "f"}}],
    "tool_choice": "auto",
}

# (a) no flag / groq / unknown value: byte-identical Groq request, zero Muse calls.
_ref_body = None
_ref_headers = None
for _value in (None, "groq", "bogus"):
    _reset()
    if _value is not None:
        os.environ["LLM_PROVIDER"] = _value
    _out = _run(dict(PAYLOAD))
    _g = _groq_reqs()
    check("a groq-only for %r" % (_value,), len(_g) == 1 and len(_muse_reqs()) == 0)
    check("a result shape for %r" % (_value,), _out.get("choices", [{}])[0].get("message", {}).get("content") == "groq-answer")
    if _ref_body is None:
        _ref_body, _ref_headers = _g[0][2], _g[0][1]
    check("a byte-identical body for %r" % (_value,), _g[0][2] == _ref_body)
    check("a byte-identical headers for %r" % (_value,), _g[0][1] == _ref_headers)
    check("a groq body equals original payload for %r" % (_value,), _body_json(_g[0]) == PAYLOAD)
    check("a groq header bearer for %r" % (_value,), _g[0][1].get("authorization") == "Bearer " + GROQ_KEY)

# (b) muse success: trimmed body, correct bearer, Groq-shaped result, dropped fields counted.
_reset()
os.environ["LLM_PROVIDER"] = "muse"
_out = _run_with_purpose(dict(PAYLOAD), "tool_select")
_m = _muse_reqs()
check("b one muse call, no groq call", len(_m) == 1 and len(_groq_reqs()) == 0)
check("b muse body keys only", set(_body_json(_m[0]).keys()) == {"model", "messages", "tools", "tool_choice"})
check("b muse model default", _body_json(_m[0])["model"] == "muse-spark")
check("b muse messages kept", _body_json(_m[0])["messages"] == PAYLOAD["messages"])
check("b muse bearer", _m[0][1].get("authorization") == "Bearer " + SECRET)
check("b muse result shape", _out.get("choices", [{}])[0].get("message", {}).get("content") == "muse-answer")
_counts = getattr(gk, "PROVIDER_COUNTS", {})
check("b provider count muse", _counts.get("muse", 0) == 1)
for _field in ("temperature", "max_tokens", "reasoning_effort", "response_format"):
    check("b dropped field counted: " + _field, _counts.get("dropped_" + _field, 0) >= 1)
check("b log provider muse", any("[LLM]" in line and "provider=muse" in line and "fallback=None" in line and "purpose=tool_select" in line for line in LOGS))
check("b log has no payload content", not any("hello" in line or "muse-answer" in line for line in LOGS if "[LLM]" in line))

# (b2) muse without tools: body is only model + messages. Custom model env is honoured.
_reset()
os.environ["LLM_PROVIDER"] = "muse"
os.environ["MUSE_GW_MODEL"] = "custom-model"
_payload2 = {"model": "groq-model", "messages": PAYLOAD["messages"], "temperature": 0}
_out = _run(_payload2)
_m = _muse_reqs()
check("b2 body keys without tools", len(_m) == 1 and set(_body_json(_m[0]).keys()) == {"model", "messages"})
check("b2 custom model", _body_json(_m[0])["model"] == "custom-model")

# (b3) muse tool_calls without content is a valid answer, not an empty fallback.
_reset(muse_mode="tool_calls")
os.environ["LLM_PROVIDER"] = "muse"
_out = _run(dict(PAYLOAD))
check("b3 tool_calls answer not fallback", len(_muse_reqs()) == 1 and len(_groq_reqs()) == 0 and _out.get("choices", [{}])[0].get("message", {}).get("tool_calls"))

# (c) every fallback reason returns the ORIGINAL Groq payload result.
for _mode, _reason in (("timeout", "timeout"), ("http500", "http_500"), ("net", "net"), ("bad_json", "bad_json"), ("empty", "empty")):
    _reset(muse_mode=_mode)
    os.environ["LLM_PROVIDER"] = "muse"
    _out = _run(dict(PAYLOAD))
    _g = _groq_reqs()
    check("c fallback %s returns groq" % _reason, _out.get("choices", [{}])[0].get("message", {}).get("content") == "groq-answer")
    check("c fallback %s groq body is original payload" % _reason, len(_g) == 1 and _body_json(_g[0]) == PAYLOAD)
    check("c fallback %s count" % _reason, getattr(gk, "PROVIDER_COUNTS", {}).get("fallback_" + _reason, 0) == 1)
    check("c fallback %s log" % _reason, any("[LLM]" in line and "provider=groq" in line and ("fallback=" + _reason) in line for line in LOGS))

# (c2) missing key file: no Muse call at all, then Groq.
_reset()
os.environ["LLM_PROVIDER"] = "muse"
os.environ["MUSE_GW_KEY_FILE"] = "/tmp/does-not-exist-muse-key-12345.txt"
_out = _run(dict(PAYLOAD))
check("c2 no_key returns groq, no muse call", len(_muse_reqs()) == 0 and _out.get("choices", [{}])[0].get("message", {}).get("content") == "groq-answer")
check("c2 no_key count", getattr(gk, "PROVIDER_COUNTS", {}).get("fallback_no_key", 0) == 1)

# (d) + (e) secret never leaks; both providers failing raises the old Groq error.
_reset(muse_mode="http500", groq_mode="http500")
os.environ["LLM_PROVIDER"] = "muse"
_exc = None
try:
    _run(dict(PAYLOAD))
except Exception as _e:  # noqa: BLE001 - the point is the old error text
    _exc = _e
check("e both fail raises", _exc is not None and "Groq HTTP 500" in str(_exc))
check("d secret not in exception", _exc is not None and SECRET not in str(_exc))
check("d secret not in logs", SECRET not in "\n".join(LOGS))
check("d secret not in counts", SECRET not in str(getattr(gk, "PROVIDER_COUNTS", {})))
check("d secret not in muse request log line", not any(SECRET in line for line in LOGS))

# --- V2: sync channel repeats (a)-(e) for chat_sync, plus meter (g) and (h). ---
import requests as _requests_mod  # noqa: E402


class _FakeResp:
    def __init__(self, status_code, data=None, text=""):
        self.status_code = status_code
        self._data = data
        self.text = text

    def json(self):
        return self._data


_GROQ_CALLS = []
_ORIG_POST = _requests_mod.post


def _fake_groq_post(url, headers=None, json=None, timeout=None):
    _GROQ_CALLS.append((url, dict(headers or {}), json))
    if STATE["groq_mode"] == "http500":
        return _FakeResp(500, text="groq error")
    return _FakeResp(200, data={"choices": [{"message": {"content": "groq-answer"}}], "model": "groq-model"})


_requests_mod.post = _fake_groq_post
_METER_CALLS = []
_ORIG_RECORD = meter.record


def _fake_record(provider, model, usage, latency_ms, success=True, error=None, key_ref=None):
    _METER_CALLS.append({"provider": provider, "model": model, "usage": usage,
                         "latency_ms": latency_ms, "success": success,
                         "error": error, "key_ref": key_ref})


meter.record = _fake_record


def _reset_sync(muse_mode="ok", groq_mode="ok"):
    _reset(muse_mode, groq_mode)
    _GROQ_CALLS.clear()
    _METER_CALLS.clear()


def _muse_meter():
    return [c for c in _METER_CALLS if c["provider"] == "muse"]


def _no_secret(call):
    return SECRET not in str(call) and GROQ_KEY not in str(call)


def _run_sync(payload, timeout=30):
    return gk.chat_sync(payload, timeout=timeout)


# (a-sync) no flag / groq / unknown: byte-identical Groq request, zero Muse calls.
_ref_sync_body = None
_ref_sync_headers = None
for _value in (None, "groq", "bogus"):
    _reset_sync()
    if _value is not None:
        os.environ["LLM_PROVIDER"] = _value
    _out = _run_sync(dict(PAYLOAD))
    check("a-sync groq-only for %r" % (_value,), len(_GROQ_CALLS) == 1 and len(_muse_reqs()) == 0)
    check("a-sync result for %r" % (_value,), _out.get("choices", [{}])[0].get("message", {}).get("content") == "groq-answer")
    check("a-sync groq url for %r" % (_value,), _GROQ_CALLS[0][0] == GROQ_URL)
    if _ref_sync_body is None:
        _ref_sync_body, _ref_sync_headers = _GROQ_CALLS[0][2], _GROQ_CALLS[0][1]
    check("a-sync byte-identical body for %r" % (_value,), _GROQ_CALLS[0][2] == _ref_sync_body)
    check("a-sync byte-identical headers for %r" % (_value,), _GROQ_CALLS[0][1] == _ref_sync_headers)
    check("a-sync groq body equals original payload for %r" % (_value,), _GROQ_CALLS[0][2] == PAYLOAD)
    check("a-sync groq header bearer for %r" % (_value,), (_GROQ_CALLS[0][1].get("authorization") or _GROQ_CALLS[0][1].get("Authorization")) == "Bearer " + GROQ_KEY)
    check("a-sync no muse meter for %r" % (_value,), len(_muse_meter()) == 0)

# (b-sync) muse success: trimmed body, correct bearer, no Groq call.
_reset_sync()
os.environ["LLM_PROVIDER"] = "muse"
_out = _run_sync(dict(PAYLOAD))
_m = _muse_reqs()
check("b-sync one muse call, no groq call", len(_m) == 1 and len(_GROQ_CALLS) == 0)
check("b-sync muse body keys only", len(_m) == 1 and set(_body_json(_m[0]).keys()) == {"model", "messages", "tools", "tool_choice"})
check("b-sync muse model default", len(_m) == 1 and _body_json(_m[0])["model"] == "muse-spark")
check("b-sync muse bearer", len(_m) == 1 and _m[0][1].get("authorization") == "Bearer " + SECRET)
check("b-sync muse result shape", _out.get("choices", [{}])[0].get("message", {}).get("content") == "muse-answer")
check("b-sync provider count muse", getattr(gk, "PROVIDER_COUNTS", {}).get("muse", 0) == 1)
check("b-sync log provider muse", any("[LLM]" in line and "provider=muse" in line and "fallback=None" in line for line in LOGS))

# (b2-sync) muse without tools: body is only model + messages, custom model honoured.
_reset_sync()
os.environ["LLM_PROVIDER"] = "muse"
os.environ["MUSE_GW_MODEL"] = "custom-model"
_out = _run_sync({"model": "groq-model", "messages": PAYLOAD["messages"], "temperature": 0})
_m = _muse_reqs()
check("b2-sync body keys without tools", len(_m) == 1 and set(_body_json(_m[0]).keys()) == {"model", "messages"})
check("b2-sync custom model", len(_m) == 1 and _body_json(_m[0])["model"] == "custom-model")

# (c-sync) every fallback reason returns the ORIGINAL Groq payload result.
for _mode, _reason in (("timeout", "timeout"), ("http500", "http_500"), ("net", "net"), ("bad_json", "bad_json"), ("empty", "empty")):
    _reset_sync(muse_mode=_mode)
    os.environ["LLM_PROVIDER"] = "muse"
    _out = _run_sync(dict(PAYLOAD))
    check("c-sync fallback %s returns groq" % _reason, _out.get("choices", [{}])[0].get("message", {}).get("content") == "groq-answer")
    check("c-sync fallback %s groq body is original payload" % _reason, len(_GROQ_CALLS) == 1 and _GROQ_CALLS[0][2] == PAYLOAD)
    check("c-sync fallback %s count" % _reason, getattr(gk, "PROVIDER_COUNTS", {}).get("fallback_" + _reason, 0) == 1)
    check("c-sync fallback %s log" % _reason, any("[LLM]" in line and "provider=groq" in line and ("fallback=" + _reason) in line for line in LOGS))
    _mm = _muse_meter()
    check("c-sync fallback %s muse meter fail" % _reason, len(_mm) == 1 and _mm[0]["success"] is False and _mm[0]["error"] == _reason and _mm[0]["key_ref"] is None)

# (c2-sync) missing key file: no Muse call at all, then Groq.
_reset_sync()
os.environ["LLM_PROVIDER"] = "muse"
os.environ["MUSE_GW_KEY_FILE"] = "/tmp/does-not-exist-muse-key-12345.txt"
_out = _run_sync(dict(PAYLOAD))
check("c2-sync no_key returns groq, no muse call", len(_muse_reqs()) == 0 and _out.get("choices", [{}])[0].get("message", {}).get("content") == "groq-answer")
check("c2-sync no_key count", getattr(gk, "PROVIDER_COUNTS", {}).get("fallback_no_key", 0) == 1)
check("c2-sync no_key muse meter fail", len(_muse_meter()) == 1 and _muse_meter()[0]["success"] is False and _muse_meter()[0]["error"] == "no_key")

# (d)+(e-sync) secret never leaks; both providers failing raises the old Groq error.
_reset_sync(muse_mode="http500", groq_mode="http500")
os.environ["LLM_PROVIDER"] = "muse"
_exc = None
try:
    _run_sync(dict(PAYLOAD))
except Exception as _e:  # noqa: BLE001 - the point is the old error text
    _exc = _e
check("e-sync both fail raises", _exc is not None and "Groq HTTP 500" in str(_exc))
check("d-sync secret not in exception", _exc is not None and SECRET not in str(_exc))
check("d-sync secret not in logs", SECRET not in "\n".join(LOGS))
check("d-sync secret not in meter calls", all(_no_secret(c) for c in _METER_CALLS))
check("e-sync muse meter fail recorded before groq raise", len(_muse_meter()) == 1 and _muse_meter()[0]["success"] is False and _muse_meter()[0]["error"] == "http_500")

# (g) meter.record is called for Muse success and failure, async and sync.
_reset()
_METER_CALLS.clear()
os.environ["LLM_PROVIDER"] = "muse"
_out = _run(dict(PAYLOAD))
_mm = _muse_meter()
check("g async muse meter success", len(_mm) == 1 and _mm[0]["success"] is True and _mm[0]["model"] == "muse-spark" and _mm[0]["usage"] is None and _mm[0]["key_ref"] is None and isinstance(_mm[0]["latency_ms"], int))
check("g async muse meter no secret", all(_no_secret(c) for c in _mm))
_reset(muse_mode="usage")
_METER_CALLS.clear()
os.environ["LLM_PROVIDER"] = "muse"
_out = _run(dict(PAYLOAD))
_mm = _muse_meter()
check("g async muse meter usage passthrough", len(_mm) == 1 and _mm[0]["usage"] == {"prompt_tokens": 7, "completion_tokens": 8})
_reset(muse_mode="http500")
_METER_CALLS.clear()
os.environ["LLM_PROVIDER"] = "muse"
_out = _run(dict(PAYLOAD))
_mm = _muse_meter()
check("g async muse meter fail", len(_mm) == 1 and _mm[0]["success"] is False and _mm[0]["error"] == "http_500" and _mm[0]["key_ref"] is None and _mm[0]["usage"] is None)
_reset_sync(muse_mode="usage")
os.environ["LLM_PROVIDER"] = "muse"
_out = _run_sync(dict(PAYLOAD))
_mm = _muse_meter()
check("g sync muse meter success usage", len(_mm) == 1 and _mm[0]["success"] is True and _mm[0]["model"] == "muse-spark" and _mm[0]["usage"] == {"prompt_tokens": 7, "completion_tokens": 8} and _mm[0]["key_ref"] is None)
check("g sync muse meter no secret", all(_no_secret(c) for c in _mm))
_reset_sync()
os.environ["LLM_PROVIDER"] = "muse"
_out = _run_sync(dict(PAYLOAD))
_mm = _muse_meter()
check("g sync muse meter success no usage", len(_mm) == 1 and _mm[0]["success"] is True and _mm[0]["usage"] is None)

# (h) end to end through call_llm_online.call_llm (which uses chat_sync).
from app.ai import call_llm_online as _clo  # noqa: E402
_reset_sync(muse_mode="usage")
os.environ["LLM_PROVIDER"] = "muse"
_text = _clo.call_llm([{"role": "user", "content": "hello"}])
check("h muse via call_llm", _text == "muse-answer" and len(_muse_reqs()) == 1 and len(_GROQ_CALLS) == 0 and len(_muse_meter()) == 1)
_reset_sync()
_text = _clo.call_llm([{"role": "user", "content": "hello"}])
check("h groq via call_llm no flag", _text == "groq-answer" and len(_muse_reqs()) == 0 and len(_GROQ_CALLS) == 1)

_requests_mod.post = _ORIG_POST
meter.record = _ORIG_RECORD

print("DAT \u2014 0 loi" if fails == 0 else "CO LOI \u2014 %d loi" % fails, "(%d ca)" % total)
sys.exit(1 if fails else 0)
