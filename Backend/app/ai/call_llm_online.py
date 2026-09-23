import os

from app.ai import groq_keys


def call_llm(messages: list, temperature=0, max_tokens=512) -> str:
    """Goi Groq API (OpenAI-compatible) qua be key co xoay vong."""
    print("[LOG] Dang goi Groq LLM online (call_llm_online)")
    payload = {
        # llama-3.3-70b-versatile da bi Groq go (404 model_not_found)
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    # Cham gioi han tren mot key -> doi key ngay; het key moi bao loi.
    data = groq_keys.chat_sync(payload, timeout=60)
    return data["choices"][0]["message"]["content"].strip()
