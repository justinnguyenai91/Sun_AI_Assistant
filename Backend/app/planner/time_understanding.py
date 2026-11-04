"""3.2-R tier 1: understand a time phrase with a separate, short LLM call.

The tool-select prompt is long and the model drops the optional time fields, so time understanding runs as its own call, in parallel with tool_select. The prompt is built entirely from ontology.khung.thoi_gian_kieu at call time (schema plus the `examples` entries), never from text written in this file, so adding or removing an ontology example changes the prompt. Output is checked deterministically by hieu_cau.kiem_khung_thoi_gian; an LLM failure returns {"loi": code} and is never cached."""
import hashlib
import json
import logging
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

MODEL_FALLBACK = "openai/gpt-oss-120b"
CACHE_TTL = 600


def _ontology_table() -> Dict[str, Any]:
    """Current khung.thoi_gian_kieu table from the registry document, read on every call."""
    try:
        from .domain_registry import get_registry
        doc = getattr(get_registry(), "_doc", None) or {}
        table = (doc.get("khung") or {}).get("thoi_gian_kieu") or {}
        return table if isinstance(table, dict) else {}
    except Exception:
        logger.exception("[TimeUnderstanding] cannot read ontology time table")
        return {}


def _ontology_instructions() -> List[str]:
    """Classification rules for the prompt, from the ontology declaration
    (khung.thoi_gian_huong_dan, the same source as the examples). This file
    holds no rule text of its own: the prompt is assembled only."""
    try:
        from .domain_registry import get_registry
        doc = getattr(get_registry(), "_doc", None) or {}
        items = (doc.get("khung") or {}).get("thoi_gian_huong_dan") or []
        return [str(x) for x in items if isinstance(x, str) and x.strip()]
    except Exception:
        logger.exception("[TimeUnderstanding] cannot read ontology instructions")
        return []


def build_prompt(text: str, locale: str = "vi") -> str:
    """Prompt for one time-understanding call: schema plus examples, all from the ontology."""
    table = _ontology_table()
    schema_lines = []
    example_lines = []
    for kind, spec in table.items():
        if not isinstance(spec, dict):
            schema_lines.append(str(kind))
            continue
        parts = []
        for field, values in spec.items():
            if field in ("khung_con", "examples"):
                continue
            if field == "nguyen_van_cho_phep":
                # Metadata, not a field (same as tool_selector._khoi_thoi_gian_prompt, R-1BH8 F1)
                if isinstance(values, list) and values:
                    parts.append("text: %s" % ", ".join(str(x) for x in values))
                continue
            if isinstance(values, dict):
                parts.append("%s.%s" % (field, ", ".join("%s=%s" % (sk, "|".join(str(x) for x in sv)) for sk, sv in values.items() if isinstance(sv, list))))
            elif isinstance(values, list):
                parts.append("%s=%s" % (field, "|".join(str(x) for x in values)))
        schema_lines.append("%s: %s" % (kind, "; ".join(parts)))
        for example in spec.get("examples") or []:
            if isinstance(example, dict) and example.get("text") and isinstance(example.get("frame"), dict):
                example_lines.append("%s -> %s" % (example["text"], json.dumps(example["frame"], ensure_ascii=False)))
    instructions = _ontology_instructions()
    return ("\n".join(instructions) + "\nLanguage: %s\nSchema:\n%s\nExamples:\n%s" % (locale, "\n".join(schema_lines), "\n".join(example_lines)))


def _extract_json(content: str) -> Any:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except (ValueError, TypeError):
            return None
    return None


def _error_code(exc: BaseException) -> str:
    text = "%s %s" % (type(exc).__name__, exc)
    code = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if code == 429 or "rate limit" in text.lower() or "429" in text:
        return "429"
    if "timeout" in text.lower() or isinstance(exc, TimeoutError):
        return "timeout"
    return "loi_goi"


async def understand_time(text: str, locale: str = "vi") -> Dict[str, Any]:
    """One short Groq call for the time frame of `text`, with a `timeu:` cache. Failure -> {"loi": code}."""
    from ..ai import groq_keys
    from ..cache.redis_cache import cache as redis_cache
    from .hieu_cau import kiem_khung_thoi_gian
    try:
        from .tool_selector import MODEL as tool_model
    except Exception:
        tool_model = MODEL_FALLBACK
    prompt = build_prompt(text, locale)
    key = "timeu:" + hashlib.sha1((prompt + "\n" + str(text) + "\n" + str(locale)).encode("utf-8")).hexdigest()[:24]
    try:
        hit = await redis_cache.get(key)
        if isinstance(hit, dict) and hit.get("kieu"):
            return hit
    except Exception:
        pass
    payload = {
        "model": tool_model,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": str(text)}],
        "temperature": 0,
        "max_tokens": 400,
        "reasoning_effort": "low",
        "response_format": {"type": "json_object"},
    }
    try:
        if not groq_keys.has_keys():
            return {"loi": "khong_key"}
        data = await groq_keys.chat_async(payload, timeout=20)
    except Exception as exc:
        code = _error_code(exc)
        logger.warning("[TimeUnderstanding] LLM failed: %s", code)
        return {"loi": code}
    choice = ((data or {}).get("choices") or [{}])[0] if isinstance(data, dict) else {}
    content = ((choice.get("message") if isinstance(choice, dict) else None) or {}).get("content") or ""
    obj = _extract_json(content)
    if obj is None:
        logger.warning("[TimeUnderstanding] LLM failed: json_hong")
        return {"loi": "json_hong"}
    frame = kiem_khung_thoi_gian(obj, text)
    try:
        await redis_cache.set(key, frame, ttl=CACHE_TTL)
    except Exception:
        pass
    return frame
