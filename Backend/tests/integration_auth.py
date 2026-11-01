# -*- coding: utf-8 -*-
"""Shared integration/auth classification for the Q9 split.

A turn belongs to the integration/auth section only when it failed and
its structured error code is in INTEGRATION_AUTH_ERRORS. Classification
never reads turn ids, questions, chat text, or error message strings,
so a new turn with the same code classifies itself. A passing turn never
moves, and an unknown or missing code stays in the understanding score.

Two shapes are supported:

* eval-shaped results (run_eval): the code lives in the top-level
  ``error`` field, otherwise in the stored ``raw`` copy.
* L0-shaped turns (hoi_quy_chat_that): the code lives in
  ``that.error_code`` and failure comes from ``_cham`` first, then the
  stored manual verdict ``ket_qua_that``, then the automatic verdict.
"""
import os
import sys

_BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

from app.adapters import errors as ERR  # noqa: E402

INTEGRATION_AUTH_ERRORS = frozenset({
    ERR.MES_CAN_DANG_NHAP,
    ERR.MES_UNAUTHORIZED,
    ERR.MES_MISSING_ACCESS_TOKEN,
    ERR.NO_PERMISSION,
})


def _clean_code(code):
    """Return a stripped string code, or None for anything else."""
    if not isinstance(code, str):
        return None
    code = code.strip()
    return code or None


def integration_auth_reason_for_code(code):
    """Return the code when it is an integration/auth code, else None."""
    code = _clean_code(code)
    if code is None:
        return None
    return code if code in INTEGRATION_AUTH_ERRORS else None


def integration_auth_reason(result):
    """Return the integration/auth error code of a failed eval turn.

    A passing turn (``ok`` true) never moves, even when a code is
    stored. A failed turn without a known structured code stays in
    the understanding score.
    """
    if not isinstance(result, dict) or result.get("ok"):
        return None
    code = _clean_code(result.get("error"))
    if code is None:
        raw = result.get("raw")
        code = _clean_code(raw.get("error")) if isinstance(raw, dict) else None
    return integration_auth_reason_for_code(code)


def l0_integration_auth_reason(turn, auto_pass=None):
    """Return the integration/auth error code of a failed L0 turn.

    ``turn`` is one fixture turn; its stored answer is ``turn['that']``
    and its structured code is ``that['error_code']``. Failure is taken
    from the pre-scored ``_cham`` verdict when present (the --chay path),
    otherwise from the stored manual verdict ``ket_qua_that`` (the --that
    path: only ``SAI`` is a failure; ``DUNG`` never moves), otherwise
    from ``auto_pass`` when the caller supplies it. A turn with no
    determinable failure stays in the understanding score.
    """
    if not isinstance(turn, dict):
        return None
    that = turn.get("that")
    if not isinstance(that, dict):
        return None
    code = integration_auth_reason_for_code(that.get("error_code"))
    if code is None:
        return None
    if "_cham" in turn:
        failed = not bool(turn["_cham"][0])
    elif turn.get("ket_qua_that") in ("DUNG", "SAI"):
        failed = turn["ket_qua_that"] == "SAI"
    elif auto_pass is not None:
        failed = not bool(auto_pass)
    else:
        failed = False
    return code if failed else None


def integration_gate_ok(count, prod_count):
    """Separate integration/auth gate: True when no prod baseline was
    given, or when the current count did not rise above the prod count."""
    return prod_count is None or count <= prod_count


def format_integration_auth(entries):
    """Compact listing of the integration/auth section: id=reason pairs."""
    if not entries:
        return "none"
    return ", ".join("%s=%s" % (e.get("id"), e.get("reason")) for e in entries)
