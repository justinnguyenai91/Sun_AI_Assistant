# -*- coding: utf-8 -*-
"""MUSE-B108 — retry and correction of the immediately previous data question.

Pure module, like cho_bo_sung.py: no LLM, no state outside the arguments passed in.
The previous question is stored by the caller in the session context under the key
"previous_question" as record() returns it: {"question": "<verbatim question>", "recorded_at": "<ISO8601>"}.

Recognition:
- Retry is a core phrase from the closed set in config/rerun.yaml (de B108 item 3 exception:
  a retry phrase carries no data content for the shared understanding layer to parse),
  optionally wrapped in polite parts declared in the same file (polite_prefixes /
  polite_suffixes). Matching is after NFC normalisation with Vietnamese diacritics
  removed and spaces collapsed, so an undiacritised or politely phrased retry still
  matches; one wrong character on the core phrase is allowed via difflib at the
  ratio declared in the config (fuzzy_ratio_threshold) with at most one character
  of length difference. A turn with no core phrase is not a retry, whatever else
  it contains.
- A correction is recognised only through the shared readers: factory names from
  thuc_the.ten_nha_may_go, periods from time_expressions.hieu_thoi_gian, line codes
  from tool_selector._ma_line_trong_cau. No phrase list of its own. A correction
  that names a metric/entity is left alone: it is a self-contained question and the
  normal pipeline (with context inheritance) handles it.
- Anything else (no dimension, several values for one dimension, several periods in
  the previous question) returns None: the caller must not guess (hard rule 6).
"""
import difflib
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


def _strip_diacritics(text: str) -> str:
    """Remove combining marks (Vietnamese tones) and map d-with-stroke to d.

    Hangul syllables survive the round trip: NFD splits them into jamo
    (letter category, kept) and NFC puts them back together.
    """
    decomposed = unicodedata.normalize("NFD", text)
    kept = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return unicodedata.normalize("NFC", kept).replace("\u0111", "d").replace("\u0110", "d")


def _match_text(text: Any) -> str:
    """Match form: normalised, diacritics removed, punctuation turned into spaces."""
    t = _strip_diacritics(_normalize(text))
    t = re.sub(r"[^\w ]", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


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


def _polite_parts(key: str) -> List[str]:
    """Polite parts for one config key, normalised for matching, longest first."""
    raw = _load_config().get(key)
    if not isinstance(raw, list) or not raw:
        raise ValueError("rerun_yaml_polite_parts_not_list")
    result = []
    for item in raw:
        if not isinstance(item, str) or not _match_text(item):
            raise ValueError("rerun_yaml_polite_part_not_string")
        result.append(_match_text(item))
    return sorted(set(result), key=len, reverse=True)


def _strip_polite(matched: str) -> str:
    """Remainder after repeatedly stripping polite parts from both ends."""
    text = matched
    prefixes = _polite_parts("polite_prefixes")
    suffixes = _polite_parts("polite_suffixes")
    changed = True
    while changed:
        changed = False
        for part in prefixes:
            if text == part:
                text = ""
                changed = True
            elif text.startswith(part + " "):
                text = text[len(part) + 1:]
                changed = True
        for part in suffixes:
            if text == part:
                text = ""
                changed = True
            elif text.endswith(" " + part):
                text = text[: -len(part) - 1]
                changed = True
    return text.strip()


def _fuzzy_ratio_threshold() -> float:
    """Difflib ratio threshold for one wrong character on the core phrase."""
    value = _load_config().get("fuzzy_ratio_threshold")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1:
        raise ValueError("rerun_yaml_fuzzy_ratio_threshold_invalid")
    return float(value)


def is_rerun(text: Any) -> bool:
    """True when the turn is a retry: a core phrase from the config, optionally
    wrapped in polite parts, allowing one wrong character on the core phrase."""
    try:
        matched = _match_text(text)
        if not matched:
            return False
        cores = [_match_text(item) for item in _rerun_phrases()]
        if matched in cores:
            return True
        remainder = _strip_polite(matched)
        if not remainder or remainder in cores:
            return bool(remainder)
        threshold = _fuzzy_ratio_threshold()
        for core in cores:
            if abs(len(remainder) - len(core)) > 1:
                continue
            if difflib.SequenceMatcher(None, remainder, core).ratio() >= threshold:
                return True
        return False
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


def record(question: str, recorded_at: Any = None) -> Dict[str, Any]:
    """Stored previous-question entry {question, recorded_at}."""
    if recorded_at is None:
        time_iso = _default_now().isoformat()
    elif isinstance(recorded_at, datetime):
        time_iso = (recorded_at if recorded_at.tzinfo is not None else recorded_at.replace(tzinfo=VN)).isoformat()
    else:
        time_iso = str(recorded_at)
    return {"question": str(question or "").strip(), "recorded_at": time_iso}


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
def _today(now: Any):
    dt = _parse_time(now) if now is not None else _default_now()
    if dt is None:
        dt = _default_now()
    return dt.astimezone(VN).date()


def _has_metric(text: str) -> bool:
    """Shared ontology signal: the turn names a metric or an entity itself."""
    try:
        from app.planner.domain_registry import get_registry
        reg = get_registry()
        return bool(reg.canonical_entity(text, fallback=None) or reg.parse_metrics(text))
    except Exception:
        return False


def _period_spans(text: str, today: Any) -> List[Dict[str, Any]]:
    """Period frames from the shared time reader (period kind with a date range)."""
    try:
        from app.planner import time_expressions as _te
        items = _te.hieu_thoi_gian(text, today) or []
    except Exception:
        return []
    return [x for x in items if isinstance(x, dict) and x.get("loai") == "moc"
            and x.get("from") and x.get("to") and isinstance(x.get("span"), (list, tuple))]


def _factory_codes(text: str) -> List[str]:
    """Factory codes named in the turn, via the shared factory reader; [] on all-factories."""
    try:
        from app.planner import thuc_the as _tt
        if _tt.nha_may_trong_cau(text).get("tat_ca"):
            return []
        return [str(x) for x in _tt.ten_nha_may_go(text) if str(x).strip()]
    except Exception:
        return []


def _line_codes(text: str) -> List[str]:
    """Line codes named in the turn, via the shared line-code reader."""
    try:
        from app.planner import tool_selector as _ts
        codes = _ts._ma_line_trong_cau(text) or []
        return [str(c) for c in codes if _ts._ma_line_chu_va_so(str(c))]
    except Exception:
        return []


def _replace_token(text: str, old: str, new_value: str) -> str:
    pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(old) + r"(?![A-Za-z0-9])", re.IGNORECASE)
    return pat.sub(new_value, text, count=1)


def correct_question(previous_question: Any, correction: Any, now: Any = None) -> Optional[str]:
    """Previous question with exactly the corrected parts replaced, else None.

    Returns None when the correction names no dimension, names several values for
    one dimension, the previous question already carries several values for a
    dimension being corrected, or the turn itself names a metric/entity (then it
    is a question in its own right, not a fragment correction)."""
    prev = str(previous_question or "").strip()
    correction_text = str(correction or "").strip()
    if not prev or not correction_text or is_rerun(correction_text) or _has_metric(correction_text):
        return None
    today = _today(now)
    new_factories = _factory_codes(correction_text)
    old_factories = _factory_codes(prev)
    new_lines = _line_codes(correction_text)
    old_lines = _line_codes(prev)
    new_periods = _period_spans(correction_text, today)
    old_periods = _period_spans(prev, today)
    if len(new_factories) > 1 or len(new_lines) > 1 or len(new_periods) > 1:
        return None
    if not new_factories and not new_lines and not new_periods:
        return None
    result = prev
    changed = False
    if new_periods:
        item = new_periods[0]
        period_text = str(correction_text[item["span"][0]:item["span"][1]]).strip()
        if not period_text:
            return None
        if len(old_periods) == 1:
            a, b = old_periods[0]["span"]
            if str(prev[a:b]).strip() != period_text:
                result = prev[:a] + period_text + prev[b:]
                changed = True
        elif len(old_periods) == 0:
            result = result + " " + period_text
            changed = True
        else:
            return None
    if new_factories:
        new_value = new_factories[0]
        if len(old_factories) == 1:
            if old_factories[0] != new_value:
                replaced_out = _replace_token(result, old_factories[0], new_value)
                result = replaced_out if replaced_out != result else result + " " + new_value
                changed = True
        elif len(old_factories) == 0:
            result = result + " " + new_value
            changed = True
        else:
            return None
    if new_lines:
        new_value = new_lines[0]
        if len(old_lines) == 1:
            if old_lines[0] != new_value:
                replaced_out = _replace_token(result, old_lines[0], new_value)
                result = replaced_out if replaced_out != result else result + " line " + new_value
                changed = True
        elif len(old_lines) == 0:
            result = result + " line " + new_value
            changed = True
        else:
            return None
    return result.strip() if changed else None
