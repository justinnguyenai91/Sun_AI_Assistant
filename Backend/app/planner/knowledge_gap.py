# -*- coding: utf-8 -*-
"""KHOAN-410A (4.10a): how-to question with no knowledge source yet.

The selector already signals a how-to turn: its plan has kind "chat" and its
frame carries loai_cau "huong_dan" / chu_the "cach_dung" (sentence_kind
mapping). This module only reads that signal; it never reads the question
text and adds no tool-selection rule. The guide source is empty (7.4 has no
documents yet), so every such turn gets one fixed sentence instead of an LLM
chat answer, which would invent MES screens / steps (C1).

Flag KNOWLEDGE_GAP_ENABLED is read at call time like DW_READ_ENABLED, off
by default. With the flag off gap_reply returns None and the turn answers
exactly like the base.
"""
import os
from typing import Any, Dict, Optional

from app.ai import khung_tra_loi as ktl

SOURCE = "chua_co_tri_thuc"
ANSWER_KIND = "chua_co_tri_thuc"


def enabled() -> bool:
    """Flag read at call time (DW_READ_ENABLED idiom)."""
    return str(os.getenv("KNOWLEDGE_GAP_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _frame_of(plan: Any, frame: Any) -> Optional[Dict[str, Any]]:
    if isinstance(frame, dict):
        return frame
    if isinstance(plan, dict) and isinstance(plan.get("khung"), dict):
        return plan["khung"]
    return None


def is_knowledge_gap(plan: Any, frame: Any = None) -> bool:
    """True only for a selector-decided chat turn whose frame is huong_dan / cach_dung.

    The cleaned frame stores the sentence kind under "kind" (a raw frame under
    "loai_cau" — same read as app.py _loai_cau_dt); the new ticket shape maps
    huong_dan to kind "chat", so both spellings count. chu_the is the
    deciding signal either way: only huong_dan maps to cach_dung, and
    _validate already treats any cach_dung frame as a how-to turn.
    """
    if not isinstance(plan, dict) or _norm(plan.get("kind")) != "chat":
        return False
    frame = _frame_of(plan, frame)
    if not isinstance(frame, dict):
        return False
    if _norm(frame.get("chu_the")) != "cach_dung":
        return False
    return _norm(frame.get("loai_cau") or frame.get("kind")) in ("huong_dan", "chat")


def find_guide_source(plan: Any, frame: Any = None) -> None:
    """The single place a guide source is consulted. No source exists yet (7.4 replaces this)."""
    return None


def gap_reply(plan: Any, frame: Any = None, locale: Any = "vi") -> Optional[Dict[str, Any]]:
    """Fixed reply for a knowledge-gap turn, or None (base behaviour). No numbers, no table."""
    if not enabled() or not is_knowledge_gap(plan, frame):
        return None
    if find_guide_source(plan, frame) is not None:
        return None
    return {"chat_text": ktl.cau("chua_co_tri_thuc", locale),
            "intent": {"intent": "chat", "source": SOURCE},
            "decision": {"mode": "chat", "viz": None, "target": None}}


def gap_response(plan: Any, frame: Any, locale: Any, user_input: Any, session_id: Any) -> Optional[Dict[str, Any]]:
    """The /analyze response body for a knowledge-gap turn (route "chat"), or None."""
    reply = gap_reply(plan, frame, locale)
    if reply is None:
        return None
    return {"user_input": user_input, "intent": dict(reply["intent"], tuyen="chat"), "decision": reply["decision"],
            "planner_result": {"data": [], "count": 0}, "chat_text": reply["chat_text"], "session_id": session_id}
