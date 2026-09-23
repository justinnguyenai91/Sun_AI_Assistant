"""Chon noi goi LLM cho cac buoc dung `route_llm` (chat, viet lai cau, /chat).

19/09/2026, chu san pham chot: giai doan phat trien dung 100% Groq. Model noi
bo (llama.cpp, container `sun_model`) da tat de tra lai 7,8 GB RAM tren 113.
Muon bat lai: LOCAL_LLM_ENABLED=true + AI_MODEL_URL (call_llm.py) — chi khi co
yeu cau du lieu khong duoc ra ngoai.

Truoc day file nay dinh nghia moi ham HAI LAN (ban sau de ban truoc), voi
danh sach "tu nhay cam" ep moi cau co chu "MES"/"line" ve model noi bo — tuc
gan nhu moi cau. Nay chi con mot dinh nghia.
"""
from __future__ import annotations

import logging
import os

from app.ai.call_llm_online import call_llm as call_llm_online

logger = logging.getLogger(__name__)

_PII = ("số điện thoại", "mã nhân viên", "password", "secret")


def local_llm_enabled() -> bool:
    return os.getenv("LOCAL_LLM_ENABLED", "false").strip().lower() in ("1", "true", "yes")


def mask_sensitive(messages: list) -> list:
    """Che vai tu khoa PII truoc khi gui ra ngoai (giu nguyen hanh vi cu)."""
    out = []
    for msg in messages:
        content = str(msg.get("content", ""))
        for kw in _PII:
            content = content.replace(kw, "[MASKED]")
        out.append({**msg, "content": content})
    return out


def route_llm(messages: list, temperature=0, max_tokens=512) -> str:
    """Groq truoc; model noi bo chi khi duoc bat bang LOCAL_LLM_ENABLED."""
    try:
        return call_llm_online(mask_sensitive(messages), temperature, max_tokens)
    except Exception:
        if not local_llm_enabled():
            raise
        logger.warning("Groq loi, roi ve model noi bo (LOCAL_LLM_ENABLED=true)", exc_info=True)
        from app.ai.call_llm import call_llm as call_llm_offline

        return call_llm_offline(messages, temperature, max_tokens)
