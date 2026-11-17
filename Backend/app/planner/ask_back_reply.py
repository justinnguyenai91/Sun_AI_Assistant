"""1B-G1: ask-back replies built from data, never a fixed menu.

compose(locale, khung, history) answers a clarify turn:
- the previous turn, same day, asked back -> remind its question and
  what it still needs;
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
