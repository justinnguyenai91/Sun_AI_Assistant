"""Client cho intent parser dung Groq — cung giao dien `complete(prompt)` voi
llama_client / ollama_client, de intent_pipeline chi doi mot dong.

Buoc nay chi chay khi luat khong bat duoc cau (rat hiem): dung model nho.
"""
from __future__ import annotations

import os

from app.ai import groq_keys

MODEL = os.getenv("INTENT_MODEL", "openai/gpt-oss-20b")


async def complete(prompt: str) -> str:
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": 256,
    }
    from app.usage import meter

    with meter.purpose("intent"):
        data = await groq_keys.chat_async(payload, timeout=30)
    return ((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
