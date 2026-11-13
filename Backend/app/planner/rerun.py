# -*- coding: utf-8 -*-
"""MUSE-B108 — retry of the immediately previous data question.

Pure module, like cho_bo_sung.py: no LLM, no state outside the arguments passed in.
The previous question is stored by the caller in the session context under the key
"previous_question" as record() returns it: {"question": "<verbatim question>", "recorded_at": "<ISO8601>"}.
KHOAN-31B: record() also stores the question's tool, when the caller passes it, so the
rerun note can require this turn to run the same tool as the question it names.

Recognition:
- Retry is the single closed set in config/rerun.yaml (de B108 item 3 exception:
  a retry phrase carries no data content for the shared understanding layer to parse).
- E138-R1: corrections are NO LONGER rewritten here. The selector sees the user's
  verbatim sentence and resolves it from the session history and the ticket frame
  (khung.tham_chieu_cau_truoc); this module only answers whether a turn is a retry
  and which previous question it reruns, for the rerun note.
"""
import logging
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.dw import gio_vn
from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)

VN = gio_vn.VN
_CONFIG = Path(__file__).resolve().parents[1] / "config" / "rerun.yaml"
_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}


def _load_config() -> Dict[str, Any]:
    """Config document from rerun.yaml, re-read when the file changes."""
    st = _CONFIG.stat()
    stamp = (st.st_mtime, st.st_size)
    if _CACHE["stamp"] == stamp and _CACHE["doc"] is not None:
        return _CACHE["doc"]
    with _CONFIG.open("r", encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    if not isinstance(doc, dict):
        raise ValueError("rerun_yaml_not_mapping")
    _CACHE["stamp"], _CACHE["doc"] = stamp, doc
    return doc


def expiry_minutes() -> float:
    """Expiry in minutes for the stored previous question (config, not code)."""
    expiry = _load_config().get("expiry_minutes")
    if isinstance(expiry, bool) or not isinstance(expiry, (int, float)) or expiry <= 0:
        raise ValueError("rerun_yaml_expiry_minutes_invalid")
    return float(expiry)


def _normalize(text: Any) -> str:
    """Normalise for closed-set matching: NFC, lower, collapse space, drop final punctuation."""
    t = unicodedata.normalize("NFC", str(text or "")).strip().lower()
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .!?\u2026")


def _rerun_phrases() -> List[str]:
    raw = _load_config().get("phrases")
    if not isinstance(raw, list) or not raw:
        raise ValueError("rerun_yaml_phrases_not_list")
    result = []
    for item in raw:
        if not isinstance(item, str) or not _normalize(item):
            raise ValueError("rerun_yaml_phrase_not_string")
        result.append(_normalize(item))
    return result


def is_rerun(text: Any) -> bool:
    """True when the whole turn is exactly a retry phrase from the config."""
    try:
        return _normalize(text) in _rerun_phrases()
    except Exception:
        return False


def _default_now() -> datetime:
    return gio_vn.bay_gio()


def _parse_time(raw: Any) -> Optional[datetime]:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=VN)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=VN)


def record(question: str, recorded_at: Any = None, tool: Any = None) -> Dict[str, Any]:
    """Stored previous-question entry {question, recorded_at}, plus "tool" when given."""
    if recorded_at is None:
        time_iso = _default_now().isoformat()
    elif isinstance(recorded_at, datetime):
        time_iso = (recorded_at if recorded_at.tzinfo is not None else recorded_at.replace(tzinfo=VN)).isoformat()
    else:
        time_iso = str(recorded_at)
    entry = {"question": str(question or "").strip(), "recorded_at": time_iso}
    tool_name = str(tool or "").strip()
    if tool_name:
        entry["tool"] = tool_name
    return entry


def _not_expired(entry: Any, now: Any = None) -> Optional[str]:
    """Stored question text when the entry is well formed and not expired, else None."""
    if not isinstance(entry, dict):
        return None
    question = str(entry.get("question") or "").strip()
    if not question:
        return None
    recorded_at = _parse_time(entry.get("recorded_at"))
    if recorded_at is None:
        return None
    now = _parse_time(now) if now is not None else _default_now()
    if now is None:
        return None
    try:
        expiry = expiry_minutes()
    except Exception:
        return None
    if (now - recorded_at).total_seconds() / 60.0 > expiry:
        return None
    return question


def target_question(context: Any, pending: Any = None, now: Any = None) -> Optional[str]:
    """Question a retry / correction must run: the pending supplemented question
    first (it is the immediately previous turn), otherwise the stored data question."""
    if isinstance(pending, dict):
        pending_question = _not_expired({"question": pending.get("cau_goc"), "recorded_at": pending.get("luc")}, now)
        if pending_question:
            return pending_question
    if isinstance(context, dict):
        return _not_expired(context.get("previous_question"), now)
    return None


def target_tool(context: Any, pending: Any = None) -> Optional[str]:
    """Tool of the question target_question would rerun: the pending supplemented question's tool first, otherwise the stored data question's tool. None when unknown (old entries carry no tool)."""
    if isinstance(pending, dict):
        tool = str(pending.get("tool") or "").strip()
        if tool:
            return tool
    if isinstance(context, dict):
        prev = context.get("previous_question")
        if isinstance(prev, dict):
            tool = str(prev.get("tool") or "").strip()
            if tool:
                return tool
    return None


def plan_same_tool(plan: Any, context: Any, pending: Any = None) -> bool:
    """True when this turn may be titled as rerunning the target question's tool. Fail-open: when either tool is unknown (old stored entries carry no tool, a plan with no tool), the note keeps its previous behaviour — only a KNOWN difference suppresses it."""
    target = target_tool(context, pending)
    if not target:
        return True
    if not isinstance(plan, dict):
        return True
    mine = str(plan.get("tool") or "").strip()
    if not mine:
        return True
    return mine.lower() == target.lower()


def plan_changes_parameter(plan: Any, saved_ctx: Any) -> bool:
    """True when the validated plan carries a period different from the stored previous turn: a follow-up that moves the question to another period is not a retry (E138-R1 V4).

    Only a period difference suppresses the rerun note. A factory or group-by change alone keeps it: the established supplement case (E138-R1 B3) re-runs the previous question under a new factory and the note names that question, so the general law is narrowed to the period here — whether a factory / dimension change should also suppress is a CAN-S2 decision, not this round's. A slot the previous turn never stored (a supplement answering an ask-back, E138-R1 B3) keeps the note, and a turn that names no new period keeps it too.
    """
    if not isinstance(plan, dict) or not isinstance(saved_ctx, dict):
        return False
    frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    period = frame.get("thoi_gian") if isinstance(frame.get("thoi_gian"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    new_from = period.get("from") or args.get("from")
    new_to = period.get("to") or args.get("to")
    if new_from and saved_ctx.get("last_time_from") and str(new_from)[:10] != str(saved_ctx["last_time_from"])[:10]:
        return True
    if new_to and saved_ctx.get("last_time_to") and str(new_to)[:10] != str(saved_ctx["last_time_to"])[:10]:
        return True
    return False

