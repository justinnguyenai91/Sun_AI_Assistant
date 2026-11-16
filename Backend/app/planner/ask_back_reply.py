"""1B-G1: ask-back replies built from data, never a fixed menu.

compose(locale, khung, history) answers a clarify turn:
- the previous turn, same day, asked back, and this turn only answers
  it while still missing the asked slot -> remind its question and
  what it still needs;
- the previous turn asked back but this turn's frame brings its own
  topic (metrics / objects that do not supply the asked slot), or it
  now supplies the asked slot itself -> ask about THIS turn from its
  own frame, never remind the old question (KHOAN-L5-HOI-LAI-NUOT);
  a frame with no content signal either way is uncertain, so it keeps
  the remind: repeating the question the user just saw loses less
  than inventing a new-topic ask-back for a bare slot answer;
- the previous turn, same day, failed (rows=0 or an error source) ->
  say that question could not be answered, and why;
- otherwise -> state the not-understood phrase (verbatim) from the
  frame, the factory in the frame, and the tools of same-day data
  turns (at most 3); with no such tools, an open question.
A previous turn without a day is never treated as same-day, so an old
error is never reminded. No last_tool / last_entity, no question
text is read except the previous question itself and the frame's
verbatim phrase."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.ai import khung_tra_loi as ktl

from . import turn_record as tr

# All user-facing words live in the shared answer-frame source
# (ai/khung_tra_loi.py): this module must hold no Hangul literal of
# its own, or the BAI59 ratchet trips on it.
_MISSING_KEY = {
    "factory": "ask_back_thieu_factory",
    "may": "ask_back_thieu_may",
    "khung_gio": "ask_back_thieu_khung_gio",
    "topic": "ask_back_thieu_topic",
    "table": "ask_back_thieu_table",
    "period": "ask_back_thieu_period",
    "ky": "ask_back_thieu_period",
    "line": "ask_back_thieu_line",
    "ma": "ask_back_thieu_ma",
    "tram": "ask_back_thieu_tram",
    "loai_so_lieu": "ask_back_thieu_loai_so_lieu",
}

_ERROR_SOURCES = ("llm_busy", "llm_unclear", "loi_goi", "timeout", "429", "mes_error", "error")

_REASON_KEY = {
    "busy": "ask_back_lydo_busy",
    "no_data": "ask_back_lydo_no_data",
    "error": "ask_back_lydo_error",
}


def _lang(locale: Any) -> int:
    return ktl.ngon_ngu(locale)


def _frame(khung: Any) -> Dict[str, Any]:
    if not isinstance(khung, dict):
        return {}
    inner = khung.get("khung")
    if isinstance(inner, dict) and not any(k in khung for k in ("chua_hieu", "nha_may_nguyen_van", "factory")):
        return inner
    return khung


def _factory(frame: Dict[str, Any]) -> Optional[str]:
    for key in ("nha_may_nguyen_van", "factory", "factory_code", "nha_may"):
        v = frame.get(key)
        if isinstance(v, list):
            v = v[0] if v else None
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _phrase(frame: Dict[str, Any]) -> Optional[str]:
    items = frame.get("chua_hieu")
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                v = item.get("nguyen_van")
            else:
                v = item
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _prev(history: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(history, list) or not history:
        return None
    turn = history[-1]
    if not isinstance(turn, dict):
        return None
    rec = tr.record_of(turn)
    question = turn.get("question")
    if not isinstance(question, str):
        question = ""
    return {"record": rec or {}, "question": question.strip()}


def _same_day(rec: Dict[str, Any]) -> bool:
    day = rec.get("day")
    return isinstance(day, str) and bool(day) and day == tr.today_vn()


def _is_error(rec: Dict[str, Any]) -> Optional[str]:
    if isinstance(rec.get("rows"), int) and rec.get("rows") == 0:
        return "no_data"
    src = str(rec.get("source") or "").strip().lower()
    if src in _ERROR_SOURCES or "error" in src or "busy" in src or "loi" in src:
        return "busy" if src in ("llm_busy", "busy") or "busy" in src else "error"
    return None


def _missing_text(missing: Any, locale: Any) -> str:
    labels = []
    for m in (missing or []):
        m = str(m).strip()
        if not m:
            continue
        key = _MISSING_KEY.get(m)
        try:
            labels.append(ktl.cau(key, locale) if key else m)
        except KeyError:
            labels.append(m)
    if labels:
        return ", ".join(labels)
    return ktl.cau("ask_back_thieu_topic", locale)


def _same_day_tools(history: Any, lang: int) -> List[str]:
    tools: List[str] = []
    if not isinstance(history, list):
        return tools
    for turn in reversed(history):
        rec = tr.record_of(turn)
        if not isinstance(rec, dict) or not _same_day(rec):
            continue
        if str(rec.get("question_type") or "").strip().lower() != "data":
            continue
        tool = rec.get("tool")
        if isinstance(tool, str) and tool.strip() and tool.strip() not in tools:
            tools.append(tool.strip())
        if len(tools) >= 3:
            break
    return tools


# 1B-G1-v2: verbatim phrases of requires_one slots that were not resolved.
# Explicit plan phrases win; frame doi_tuong items fill the rest, with a
# station item filling the machine slot of dem_serial (the only tool
# with requires_one; its service resolves one physical node).

def _unresolved_phrases(frame, missing, explicit):
    out = {}
    if isinstance(explicit, dict):
        for k, v in explicit.items():
            if isinstance(v, str) and v.strip():
                out[str(k).strip()] = v.strip()
    items = frame.get('doi_tuong') if isinstance(frame, dict) else None
    if isinstance(items, list):
        for m in (missing or []):
            key = str(m).strip()
            if not key or key in out:
                continue
            kinds = [key] + (['tram'] if key == 'may' else [])
            for item in items:
                if not isinstance(item, dict):
                    continue
                if str(item.get('loai') or '').strip().lower() not in kinds:
                    continue
                phrase = item.get('nguyen_van')
                if isinstance(phrase, str) and phrase.strip():
                    out[key] = phrase.strip()
                    break
    return out



# KHOAN-L5-HOI-LAI-NUOT-CAU-MOI-V1: is this turn a continuation of the
# pending ask-back, or a question of its own? Only structured frame
# signals decide (never the raw user text): the frame's metrics
# (chi_so), its objects (doi_tuong kinds) and its named period phrase
# (cum_ky_nguyen_van). The factory phrase alone is session context,
# not a topic signal. A signal counts as supplying an asked slot when
# its kind can fill that slot; any other metric / object signal is a
# topic of this turn, not an answer to the pending ask-back.
_SUPPLY_KINDS = {
    "may": ("may", "tram"),
    "tram": ("tram", "may"),
    "line": ("line",),
    "ma": ("ma", "nhan", "lo", "serial"),
    "factory": ("factory",),
}


def _frame_signals(frame: Dict[str, Any]):
    metrics = set()
    raw_metrics = frame.get("chi_so") if isinstance(frame, dict) else None
    if isinstance(raw_metrics, list):
        metrics = {str(x).strip().lower() for x in raw_metrics if isinstance(x, str) and x.strip()}
    kinds = set()
    items = frame.get("doi_tuong") if isinstance(frame, dict) else None
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                kind = str(item.get("loai") or "").strip().lower()
                if kind:
                    kinds.add(kind)
    return metrics, kinds


def _supplies(slot: str, frame: Dict[str, Any], metrics: set, kinds: set) -> bool:
    if slot in ("period", "ky", "khung_gio"):
        return isinstance(frame.get("cum_ky_nguyen_van"), str) and bool(frame.get("cum_ky_nguyen_van").strip())
    if slot in ("topic", "loai_so_lieu"):
        return bool(metrics or kinds)
    return any(kind in kinds for kind in _SUPPLY_KINDS.get(slot, ()))


def _asks_about_current_turn(frame: Dict[str, Any], rec: Dict[str, Any]) -> bool:
    """True when this turn must be asked about itself, not reminded of
    the previous question: its frame supplies a slot the previous turn
    asked for, or it carries a metric / object topic of its own that
    does not fill any asked slot (a new question). No content signal
    at all -> False (uncertain: keep the previous remind behaviour)."""
    if not isinstance(frame, dict) or not frame:
        return False
    metrics, kinds = _frame_signals(frame)
    asked = [str(m).strip().lower() for m in (rec.get("asked_back_missing") or []) if str(m).strip()]
    if any(_supplies(slot, frame, metrics, kinds) for slot in asked):
        return True
    return bool(metrics or kinds)


def _current_turn_text(locale: Any, frame: Dict[str, Any], history: Any, lang: int) -> str:
    """The ask-back about this turn itself, from its own frame."""
    parts: List[str] = []
    phrase = _phrase(frame)
    if phrase:
        parts.append(ktl.cau("ask_back_chua_hieu", locale, cum=phrase).strip())
    factory = _factory(frame)
    if factory:
        parts.append(ktl.cau("ask_back_nha_may", locale, nha_may=factory).strip())
    tools = _same_day_tools(history, lang)
    if tools:
        parts.append(ktl.cau("ask_back_goi_y", locale, cong_cu=", ".join(tools)))
    elif not parts:
        parts.append(ktl.cau("ask_back_mo", locale))
    else:
        parts.append(ktl.cau("ask_back_mo", locale))
    return " ".join(parts)


def _candidates_text(phrase: Any, candidates: Any, locale: Any) -> Optional[str]:
    """1B-G1 (S2): "<phrase> could mean A or B" for an ambiguous phrase; no phrase or < 2 tools -> None."""
    if not isinstance(phrase, str) or not phrase.strip() or not isinstance(candidates, list):
        return None
    labels = []
    for tool in candidates:
        try:
            labels.append(ktl.cau("ask_back_cong_cu_" + str(tool), locale))
        except KeyError:
            labels.append(str(tool))
    if len(labels) < 2:
        return None
    return ktl.cau("ask_back_nhap_nhang", locale, cum=phrase.strip(),
                   lua_chon=ktl.cau("ask_back_hoac", locale).join(labels))


def compose(locale: Any, khung: Any, history: Any, missing_phrases: Any = None, candidates: Any = None,
            phrase: Any = None) -> str:
    """Ask-back text for a clarify turn, from the frame and the history."""
    lang = _lang(locale)
    frame = _frame(khung)
    listed = _candidates_text(phrase, candidates, locale)
    if listed:
        factory = _factory(frame)
        return ((ktl.cau("ask_back_nha_may", locale, nha_may=factory).strip() + " ") if factory else "") + listed
    prev = _prev(history)
    if prev is not None:
        rec, question = prev["record"], prev["question"]
        if question and _same_day(rec):
            if str(rec.get("question_type") or "").strip().lower() == "ask_back":
                if _asks_about_current_turn(frame, rec):
                    phrases = _unresolved_phrases(frame, rec.get("asked_back_missing"), missing_phrases)
                    current = _current_turn_text(locale, frame, history, lang)
                    if phrases:
                        not_found = " ".join(
                            ktl.cau("ask_back_khong_tim_thay", locale, cum=phrases[str(m).strip()])
                            for m in (rec.get("asked_back_missing") or [])
                            if str(m).strip() in phrases)
                        return (not_found + " " + current) if not_found else current
                    return current
                remind = ktl.cau("ask_back_nhac", locale, cau=question,
                               thieu=_missing_text(rec.get("asked_back_missing"), locale))
                phrases = _unresolved_phrases(frame, rec.get("asked_back_missing"), missing_phrases)
                if phrases:
                    not_found = " ".join(
                        ktl.cau("ask_back_khong_tim_thay", locale, cum=phrases[str(m).strip()])
                        for m in (rec.get("asked_back_missing") or [])
                        if str(m).strip() in phrases)
                    return (not_found + " " + remind) if not_found else remind
                return remind

            reason = _is_error(rec)
            if reason is not None:
                return ktl.cau("ask_back_loi", locale, cau=question,
                               ly_do=ktl.cau(_REASON_KEY[reason], locale))
    return _current_turn_text(locale, frame, history, lang)
