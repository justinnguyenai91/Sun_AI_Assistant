import requests
import os


LLM_BASE_URL = os.getenv("AI_MODEL_URL", "http://model:8080")


def call_llm(messages: list, temperature=0, max_tokens=512) -> str:
    """
    Call local LLM (llama.cpp server - OpenAI compatible)
    """

    print("[LOG] Đang gọi LLM local (call_llm_offline)")
    payload = {
        "model": "qwen2-7b",
        "messages": messages,
        "temperature": temperature,
        "top_p": 1,
        "max_tokens": max_tokens,
    }

    import time as _time
    _t0 = _time.monotonic()
    response = requests.post(
        f"{LLM_BASE_URL}/v1/chat/completions",
        json=payload,
        timeout=60
    )

    if response.status_code != 200:
        raise RuntimeError(f"LLM error: {response.text}")

    data = response.json()
    try:
        # Model local khong ton tien API nhung van ton tai nguyen may chu: ghi
        # lai de bao cao thay ro bao nhieu phan tai roi ve model local.
        from app.usage import meter
        meter.record("local", data.get("model") or payload["model"], data.get("usage"),
                     int((_time.monotonic() - _t0) * 1000))
    except Exception:
        pass
    return data["choices"][0]["message"]["content"].strip()
