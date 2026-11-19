# -*- coding: utf-8 -*-
"""Fallback stub for app.ai.groq_keys on cut packages (GS E655).

Cut Muse snapshots ship without Backend/app/ai/groq_keys.py (the bridge
strips it), so any test doing 'from app.ai import groq_keys' dies with
ImportError before its first case. install_if_missing() imports the real
module when it exists and only then does nothing; when the module itself
is missing it installs an in-memory stub carrying exactly the names the
app and the tests read (found by grep 'groq_keys\\.' over Backend/app and
Backend/tests, not guessed):

  GROQ_URL, PROVIDER_COUNTS, has_keys, chat_async, chat_sync,
  _chat_async_groq, _chat_sync_groq, _is_claude_provider,
  soonest_wait, status, keys_overview

The stub never pretends to have keys: has_keys() is False and every chat
entry point raises RuntimeError, so a test that forgets to install its
own fake fails loudly instead of calling a live LLM. A ModuleNotFoundError
for any other module (e.g. the real groq_keys.py exists but its own
'httpx' import fails) is re-raised untouched.
"""
import sys
import types

_STUB_MESSAGE = "groq_keys stub: no live LLM"


async def _chat_async_stub(payload=None, timeout=60, *args, **kwargs):
    raise RuntimeError(_STUB_MESSAGE)


def _chat_sync_stub(payload=None, timeout=60, *args, **kwargs):
    raise RuntimeError(_STUB_MESSAGE)


def _build_stub():
    stub = types.ModuleType("app.ai.groq_keys")
    stub.__doc__ = "In-memory stub installed by tests/_groq_keys_fallback.py (GS E655)."
    stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
    stub.PROVIDER_COUNTS = {}
    stub.has_keys = lambda: False
    stub.chat_async = _chat_async_stub
    stub.chat_sync = _chat_sync_stub
    stub._chat_async_groq = _chat_async_stub
    stub._chat_sync_groq = _chat_sync_stub
    stub._is_claude_provider = lambda: False
    stub.soonest_wait = lambda: 0.0
    stub.status = lambda: {}
    stub.keys_overview = lambda: []
    return stub


def install_if_missing():
    """Return False when the real app.ai.groq_keys imports fine (and keep
    that exact module object); stub it and return True only when the
    module itself is missing. Any other import error propagates."""
    try:
        import app.ai.groq_keys  # noqa: F401
        return False
    except ModuleNotFoundError as exc:
        if exc.name != "app.ai.groq_keys":
            raise
    stub = _build_stub()
    sys.modules["app.ai.groq_keys"] = stub
    import app.ai as _ai_pkg
    _ai_pkg.groq_keys = stub
    return True
