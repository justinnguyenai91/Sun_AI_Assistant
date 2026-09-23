from app.intent.llm_intent_parser import LLMIntentParser
from app.settings import settings

# 19/09/2026: 100% Groq. Model noi bo chi khi LOCAL_LLM_ENABLED=true.
from app.ai.llm_router import local_llm_enabled

if local_llm_enabled():
    from app.adapters import llama_client, ollama_client

    llm_client = ollama_client if settings.BACKEND.lower() == "ollama" else llama_client
else:
    from app.adapters import groq_llm_client as llm_client

# Tạo instance intent parser
intent_parser = LLMIntentParser(llm_client=llm_client, enable_llm=True)
