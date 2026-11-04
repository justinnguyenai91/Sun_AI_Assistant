"""Claude (Haiku) channel for every Sun LLM call (owner 04/11, LUAT 1.13 rule 10).

groq_keys.chat_async / chat_sync stay the single interception point. With
LLM_PROVIDER=claude they call this module first; any failure here returns a
reason and the caller falls back to the original Groq payload.

Callers build OpenAI-style payloads (messages, max_tokens, temperature,
reasoning_effort, response_format). This module translates them to the
Messages API, and translates the reply back to the OpenAI shape every caller
already reads (choices[0].message.content, finish_reason, usage).

Secrets: the key is read from CLAUDE_KEY_FILE (a read-only mounted file) at
call time. The key, the prompt and the reply are never logged, printed, put
in an exception, or stored in a counter; only the error class name is kept.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"
# USD per million tokens, Claude Haiku 5.5 (prompts up to 100K tokens).
_PRICE_IN = 0.10
_PRICE_OUT = 0.50
_PRICE_CACHE_WRITE = 0.125
_PRICE_CACHE_READ = 0.01
# Prompts above 100K tokens use the second rate card (5x every rate).
_LONG_PROMPT_TOKENS = 100_000
_LONG_PROMPT_FACTOR = 5.0

_lock = threading.Lock()
_clients: dict = {}
SPENT_USD = [0.0]
# Worst-case cost of calls in flight, held against the budget until each reply is priced.
RESERVED_USD = [0.0]
COUNTS: dict[str, int] = {}

_FENCE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def _count(name: str) -> None:
    COUNTS[name] = COUNTS.get(name, 0) + 1


def model() -> str:
    return (os.getenv("CLAUDE_MODEL") or DEFAULT_MODEL).strip()


def _effort() -> str:
    value = (os.getenv("CLAUDE_EFFORT") or "low").strip().lower()
    return value if value in ("low", "medium", "high", "xhigh", "max") else "low"


def _min_max_tokens() -> int:
    try:
        value = int(os.getenv("CLAUDE_MIN_MAX_TOKENS", "4096") or "4096")
    except (TypeError, ValueError):
        return 4096
    return value if value > 0 else 4096


def _budget_usd() -> float | None:
    """Per-process spend cap (test runs set it; prod leaves it unset)."""
    raw = (os.getenv("CLAUDE_BUDGET_USD") or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _read_key() -> str | None:
    path = os.getenv("CLAUDE_KEY_FILE") or ""
    if not path:
        return None
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            key = line.strip()
            if key:
                return key
    except OSError:
        return None
    return None


def _client(key: str, sync: bool):
    """One SDK client per (key, kind); built lazily so Groq-only runs never import anthropic."""
    import anthropic

    slot = (key, sync)
    with _lock:
        client = _clients.get(slot)
        if client is None:
            cls = anthropic.Anthropic if sync else anthropic.AsyncAnthropic
            client = cls(api_key=key, max_retries=1)
            if len(_clients) > 4:  # key file rotated: drop clients of old keys
                _clients.clear()
            _clients[slot] = client
        return client


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return "" if content is None else str(content)


def request_of(payload: dict) -> dict:
    """OpenAI-style payload -> Messages API kwargs (no key, no client)."""
    system_parts: list[str] = []
    messages: list[dict] = []
    for m in payload.get("messages") or []:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        text = _text_of(m.get("content"))
        if role == "system":
            if text.strip():
                system_parts.append(text)
        elif role in ("user", "assistant") and text.strip():
            if messages and messages[-1]["role"] == role:
                # The Messages API rejects two turns of the same role in a row: join them.
                messages[-1]["content"] += "\n\n" + text
            else:
                messages.append({"role": role, "content": text})
    if not messages:
        # A system-only payload: the Messages API needs at least one user turn.
        messages.append({"role": "user", "content": "(follow the instructions above)"})
    elif messages[0]["role"] != "user":
        # The Messages API needs a user turn first; keep the earlier assistant text as context.
        messages.insert(0, {"role": "user", "content": "(earlier conversation)"})
    try:
        asked = int(payload.get("max_tokens") or 0)
    except (TypeError, ValueError):
        asked = 0
    req: dict = {
        "model": model(),
        "max_tokens": max(asked, _min_max_tokens()),
        "messages": messages,
        "output_config": {"effort": _effort()},
    }
    if system_parts:
        # Stable instructions first, one cache breakpoint at the end of the system prompt.
        req["system"] = [{"type": "text", "text": "\n\n".join(system_parts),
                          "cache_control": {"type": "ephemeral"}}]
    return req


def _wants_json(payload: dict) -> bool:
    rf = payload.get("response_format")
    return isinstance(rf, dict) and rf.get("type") in ("json_object", "json_schema")


def _usage_of(usage) -> dict:
    inp = int(getattr(usage, "input_tokens", 0) or 0)
    out = int(getattr(usage, "output_tokens", 0) or 0)
    cw = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
    cr = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
    return {"prompt_tokens": inp + cw + cr, "completion_tokens": out, "total_tokens": inp + cw + cr + out,
            "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr}


def cost_usd(usage: dict) -> float:
    plain = usage["prompt_tokens"] - usage["cache_creation_input_tokens"] - usage["cache_read_input_tokens"]
    factor = _LONG_PROMPT_FACTOR if usage["prompt_tokens"] > _LONG_PROMPT_TOKENS else 1.0
    return factor * (plain * _PRICE_IN + usage["cache_creation_input_tokens"] * _PRICE_CACHE_WRITE
                     + usage["cache_read_input_tokens"] * _PRICE_CACHE_READ
                     + usage["completion_tokens"] * _PRICE_OUT) / 1_000_000


def reserve_usd(req: dict) -> float:
    """Upper-bound cost of one request: every input char counted as a token (no token is
    shorter than one char, whatever the language), plus per-turn overhead, full max_tokens of output."""
    chars = sum(len(b.get("text", "")) for b in req.get("system") or [])
    chars += sum(len(m["content"]) for m in req["messages"])
    prompt = chars + 16 * (len(req["messages"]) + 1)
    factor = _LONG_PROMPT_FACTOR if prompt > _LONG_PROMPT_TOKENS else 1.0
    return factor * (prompt * _PRICE_CACHE_WRITE + req["max_tokens"] * _PRICE_OUT) / 1_000_000


def reply_of(resp, payload: dict) -> tuple[dict | None, str | None]:
    """Messages API response -> (OpenAI-shaped dict, None) or (None, reason)."""
    stop = getattr(resp, "stop_reason", None)
    usage = _usage_of(getattr(resp, "usage", None))
    with _lock:
        SPENT_USD[0] += cost_usd(usage)
    if stop == "refusal":
        return None, "refusal"
    text = "".join(getattr(b, "text", "") or "" for b in (getattr(resp, "content", None) or [])
                   if getattr(b, "type", None) == "text")
    if _wants_json(payload):
        fenced = _FENCE.match(text)
        if fenced:
            text = fenced.group(1)
    if not text.strip():
        return None, "empty"
    finish = "length" if stop == "max_tokens" else "stop"
    return {"model": getattr(resp, "model", None) or model(),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                         "finish_reason": finish}],
            "usage": usage}, None


def _precheck(hold: float) -> tuple[str | None, str | None]:
    """Check the budget and reserve `hold` USD for this call (check and reserve under one lock)."""
    key = _read_key()
    if key is None:
        return None, "no_key"
    budget = _budget_usd()
    with _lock:
        if budget is not None and SPENT_USD[0] + RESERVED_USD[0] + hold > budget:
            return None, "budget"
        RESERVED_USD[0] += hold
    return key, None


def _release(hold: float) -> None:
    with _lock:
        RESERVED_USD[0] = max(0.0, RESERVED_USD[0] - hold)


def _reason_of(exc: BaseException) -> str:
    """Short failure kind from the SDK error class; never the message text."""
    try:
        import anthropic
    except Exception:
        return "error_" + type(exc).__name__

    if isinstance(exc, anthropic.APITimeoutError):
        return "timeout"
    if isinstance(exc, anthropic.APIConnectionError):
        return "net"
    if isinstance(exc, anthropic.APIStatusError):
        kind = getattr(exc, "type", None)
        if kind == "billing_error" or exc.status_code == 402:
            return "credit"
        if isinstance(exc, anthropic.RateLimitError):
            return "rate_limit"
        if isinstance(exc, anthropic.OverloadedError) or exc.status_code == 529:
            return "overloaded"
        if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return "auth"
        return "http_%d" % exc.status_code
    return "error_" + type(exc).__name__


def _done(reason: str | None) -> None:
    _count("ok" if reason is None else reason)
    if reason in ("credit", "auth", "budget"):
        logger.warning("[LLM] claude unavailable: %s", reason)


# chat / chat_sync never raise (except cancellation): every failure, including a
# malformed reply or a broken SDK import, becomes a reason so the caller falls back to Groq.
async def chat(payload: dict, timeout: float) -> tuple[dict | None, str | None]:
    """Try Claude. Return (data, None) on success, else (None, reason)."""
    try:
        req = request_of(payload)
        hold = reserve_usd(req)
    except Exception:
        _done("bad_request")
        return None, "bad_request"
    key, reason = _precheck(hold)
    if key is None:
        _done(reason)
        return None, reason
    try:
        resp = await _client(key, sync=False).messages.create(timeout=timeout, **req)
        data, reason = reply_of(resp, payload)
    except Exception as exc:
        data, reason = None, _reason_of(exc)
    finally:
        _release(hold)
    _done(reason)
    return data, reason


def chat_sync(payload: dict, timeout: float) -> tuple[dict | None, str | None]:
    """Sync mirror of chat: same request, key, reasons."""
    try:
        req = request_of(payload)
        hold = reserve_usd(req)
    except Exception:
        _done("bad_request")
        return None, "bad_request"
    key, reason = _precheck(hold)
    if key is None:
        _done(reason)
        return None, reason
    try:
        resp = _client(key, sync=True).messages.create(timeout=timeout, **req)
        data, reason = reply_of(resp, payload)
    except Exception as exc:
        data, reason = None, _reason_of(exc)
    finally:
        _release(hold)
    _done(reason)
    return data, reason
