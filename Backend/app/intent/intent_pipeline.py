from app.intent.llm_intent_parser import LLMIntentParser
from app.settings import settings

# 19/09/2026: 100% Groq. Model noi bo chi khi LOCAL_LLM_ENABLED=true.
from app.ai.llm_router import local_llm_enabled

if local_llm_enabled():
    from app.adapters import llama_client, ollama_client

    llm_client = ollama_client if settings.BACKEND.lower() == "ollama" else llama_client
else:
    from app.adapters import groq_llm_client as llm_client


def _llm_intent_allowed() -> bool:
    # 1B.3/1B.5 one brain: with the tool selector on, the selector call is the only understanding call; the
    # intent parser runs rules only. Read at call time (tests and the legacy path flip the selector flag).
    from app.planner import tool_selector

    return not tool_selector.ENABLED


# Tạo instance intent parser
intent_parser = LLMIntentParser(llm_client=llm_client, enable_llm=_llm_intent_allowed)
