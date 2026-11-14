# -*- coding: utf-8 -*-
"""MUSE-B108 — retry of the immediately previous data question.

Pure module, like cho_bo_sung.py: no LLM, no state outside the arguments passed in.
The previous question is stored by the caller in the session context under the key
"previous_question" as record() returns it: {"question": "<verbatim question>", "recorded_at": "<ISO8601>"}.
KHOAN-31B: record() also stores the question's tool, when the caller passes it, so the
rerun note can require this turn to run the same tool as the question it names.
KHOAN-RERUN-THAM-SO (GS E237): record() also stores the plan_parameters snapshot of
the turn's validated plan, and plan_changes_parameter compares the next turn's plan
against that whole snapshot, not only its period.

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


def record(question: str, recorded_at: Any = None, tool: Any = None, params: Any = None) -> Dict[str, Any]:
    """Stored previous-question entry {question, recorded_at}, plus "tool" when given and "params" (a plan_parameters snapshot of the turn's validated plan) when given."""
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
    if isinstance(params, dict) and params:
        entry["params"] = params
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


_FILL_PATHS = ("args/from", "args/to", "args/factory")
_FRAME_SKIP = ("tham_chieu_cau_truoc", "loai_cau", "thoi_gian", "hien_thi")


def _param_value(value: Any) -> Any:
    """Normalised copy of one plan parameter value, or None when it carries nothing: mappings and lists keep only their filled entries, strings are stripped, and any other scalar is kept as-is. The result is plain data, so a snapshot built from it can be stored in the session context."""
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for key in sorted(value, key=str):
            item = _param_value(value[key])
            if item is not None:
                out[str(key)] = item
        return out or None
    if isinstance(value, (list, tuple)):
        items = []
        for entry in value:
            item = _param_value(entry)
            if item is not None:
                items.append(item)
        return items or None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    if value is None:
        return None
    return str(value)


def _flat_into(out: Dict[str, Any], prefix: str, value: Any) -> None:
    item = _param_value(value)
    if item is None:
        return
    if isinstance(item, dict):
        for key in sorted(item, key=str):
            _flat_into(out, "%s/%s" % (prefix, key), item[key])
        return
    if isinstance(item, list) and item and all(isinstance(entry, dict) for entry in item):
        item = sorted(item, key=lambda entry: str(sorted(entry.items())))
    out[prefix] = item


def plan_parameters(plan: Any) -> Dict[str, Any]:
    """Snapshot of every parameter a validated plan carries, as one flat dict of path -> value: tool, kind, entity and metrics, every leaf of args under "args/...", every leaf of the frame under "frame/..." (without its reference / type / display entries), and the period as "period/from" and "period/to". This is the single place that reads a plan for the rerun comparison; the caller stores the snapshot with the previous question (record) so the next turn compares plans, never question text.

    A turn whose factory was never resolved (the turn that then asked the factory back) snapshots no factory at all, which is what lets a later supplement fill it without counting as a change.
    """
    if not isinstance(plan, dict):
        return {}
    frame = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    out: Dict[str, Any] = {}
    for key in ("tool", "kind", "entity"):
        text = str(plan.get(key) or "").strip().lower()
        if text:
            out[key] = text
    metrics = _param_value(plan.get("chi_so") or plan.get("metrics"))
    if isinstance(metrics, list) and metrics:
        out["metrics"] = sorted(metrics, key=str)
    norm_args = _param_value(args)
    if isinstance(norm_args, dict) and norm_args:
        if isinstance(norm_args.get("group_by"), list):
            norm_args["group_by"] = sorted(norm_args["group_by"], key=str)
        _flat_into(out, "args", norm_args)
    frame_part = {key: value for key, value in frame.items() if key not in _FRAME_SKIP}
    norm_frame = _param_value(frame_part)
    if isinstance(norm_frame, dict) and norm_frame:
        _flat_into(out, "frame", norm_frame)
    period = frame.get("thoi_gian") if isinstance(frame.get("thoi_gian"), dict) else {}
    start = period.get("from") or args.get("from")
    end = period.get("to") or args.get("to")
    if start:
        out["period/from"] = str(start)[:10]
    if end:
        out["period/to"] = str(end)[:10]
    return out


def _scalar_differs(new_params: Dict[str, Any], old_params: Dict[str, Any]) -> bool:
    for key in ("tool", "kind", "entity", "metrics"):
        if key in new_params and key in old_params and new_params[key] != old_params[key]:
            return True
    return False


def _period_differs(new_params: Dict[str, Any], old_params: Dict[str, Any]) -> bool:
    for key in ("period/from", "period/to"):
        if key in new_params and key in old_params and new_params[key] != old_params[key]:
            return True
    return False


def _args_differ(new_params: Dict[str, Any], old_params: Dict[str, Any]) -> bool:
    for path in set(new_params) | set(old_params):
        if not path.startswith("args/") or path == "args/group_by":
            continue
        in_new, in_old = path in new_params, path in old_params
        if in_new and in_old:
            if new_params[path] != old_params[path]:
                return True
        elif path not in _FILL_PATHS:
            return True
    return False


def _group_by_differs(new_params: Dict[str, Any], old_params: Dict[str, Any]) -> bool:
    in_new, in_old = "args/group_by" in new_params, "args/group_by" in old_params
    if in_new and in_old:
        return new_params["args/group_by"] != old_params["args/group_by"]
    return in_new != in_old


def _frame_differs(new_params: Dict[str, Any], old_params: Dict[str, Any]) -> bool:
    for path in set(new_params) & set(old_params):
        if path.startswith("frame/") and new_params[path] != old_params[path]:
            return True
    return False


def plan_changes_parameter(plan: Any, saved_ctx: Any) -> bool:
    """True when this turn is a new question rather than a rerun of the stored previous turn (GS E237, completing E138-R1 V4): the validated plan is compared with the full parameter snapshot stored with that previous question (plan_parameters, kept by record).

    Every parameter counts: tool, kind (a switch to a chat, about-the-result or ask-back kind is a new question), entity, metrics, period, group_by, and every filter or object in args and in the frame — line, serial, lot, model, station, machine and any other key, because the two mappings are walked whole and no filter key is named beyond the structural ones. A value held by both turns with a different value settles it, and so does a filter that appears in, or disappears from, args.

    Supplement exception (E138-R1 B3): when the previous turn asked back, this turn only fills the slot that was missing, so a slot the stored turn never held never counts on its own — a period or a factory filled in args, and anything that only appears in the frame (the object the ask-back asked for included), keeps the turn a rerun of the original question. A turn that names no new period keeps the note too.

    A stored entry with no snapshot (saved before snapshots existed) keeps the original period-only comparison against the session period, the only parameters such an entry reliably holds.
    """
    if not isinstance(plan, dict) or not isinstance(saved_ctx, dict):
        return False
    stored = saved_ctx.get("previous_question")
    old_params = stored.get("params") if isinstance(stored, dict) else None
    if isinstance(old_params, dict) and old_params:
        new_params = plan_parameters(plan)
        if _scalar_differs(new_params, old_params):
            return True
        if _period_differs(new_params, old_params):
            return True
        if _args_differ(new_params, old_params):
            return True
        if _group_by_differs(new_params, old_params):
            return True
        if _frame_differs(new_params, old_params):
            return True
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

