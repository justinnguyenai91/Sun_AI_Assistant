"""
Redis cache layer for MES API responses and LLM results.
"""
import os
import json
import hashlib
import logging
from typing import Any, Optional
from datetime import timedelta
import redis.asyncio as redis

logger = logging.getLogger(__name__)

# Redis configuration
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_ENABLED = os.getenv("REDIS_ENABLED", "true").lower() in ("true", "1", "yes")

# TTL defaults (in seconds)
DEFAULT_TTL = 300  # 5 minutes
MES_DATA_TTL = 600  # 10 minutes
LLM_RESULT_TTL = 1800  # 30 minutes
SESSION_TTL = 3600  # 1 hour


def khoa_chu_phien(session_id: str) -> str:
    return f"session:{session_id}:chu"


def khoa_phien(session_id: str) -> list:
    """B68: MOI khoa Redis gan voi mot sid, liet ke mot cho. Them khoa theo sid moi -> them vao day,
    neu khong xoa phien se bo sot va nguoi dung lai sid doc duoc du lieu cu."""
    return [f"session:{session_id}", khoa_last_result(session_id),
            f"session:{session_id}:last_result_cat", khoa_chua_co_so(session_id), khoa_chu_phien(session_id),
            production_source_key(session_id)]


def production_source_key(session_id: str) -> str:
    return f"session:{session_id}:production_source"


def khoa_chua_co_so(session_id: str) -> str:
    return f"session:{session_id}:chua_co_so"


def khoa_last_result(session_id: str) -> str:
    """Single definition of the last_result key, shared by set/get_last_result
    and get_last_result_age (E701: app.py must not read its TTL directly)."""
    return f"session:{session_id}:last_result"


class RedisCache:
    """Redis cache manager."""
    
    def __init__(self):
        self.redis_client: Optional[redis.Redis] = None
        self.enabled = REDIS_ENABLED
    
    async def connect(self):
        """Initialize Redis connection."""
        if not self.enabled:
            logger.info("Redis cache disabled")
            return
        
        try:
            self.redis_client = await redis.from_url(
                REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5
            )
            await self.redis_client.ping()
            logger.info("Redis cache connected successfully")
        except Exception as e:
            logger.warning("Redis connection failed, cache disabled: %s", type(e).__name__)
            self.enabled = False
            self.redis_client = None
    
    async def close(self):
        """Close Redis connection."""
        if self.redis_client:
            await self.redis_client.close()
    
    def _make_key(self, prefix: str, data: dict) -> str:
        """Generate cache key from data."""
        # Sort keys for consistent hashing
        sorted_data = json.dumps(data, sort_keys=True, ensure_ascii=False)
        hash_val = hashlib.sha256(sorted_data.encode()).hexdigest()[:16]
        return f"{prefix}:{hash_val}"
    
    async def get(self, key: str) -> Optional[Any]:
        """Get value from cache."""
        if not self.enabled or not self.redis_client:
            return None
        
        try:
            value = await self.redis_client.get(key)
            if value:
                logger.debug(f"Cache HIT: {key}")
                return json.loads(value)
            logger.debug(f"Cache MISS: {key}")
            return None
        except Exception as e:
            logger.warning(f"Cache get error: {e}")
            return None
    
    async def set(self, key: str, value: Any, ttl: int = DEFAULT_TTL):
        """Set value in cache with TTL."""
        if not self.enabled or not self.redis_client:
            return
        
        try:
            serialized = json.dumps(value, ensure_ascii=False)
            await self.redis_client.setex(key, ttl, serialized)
            logger.debug(f"Cache SET: {key} (TTL: {ttl}s)")
        except Exception as e:
            logger.warning(f"Cache set error: {e}")
    
    async def delete(self, key: str):
        """Delete key from cache."""
        if not self.enabled or not self.redis_client:
            return
        
        try:
            await self.redis_client.delete(key)
            logger.debug(f"Cache DEL: {key}")
        except Exception as e:
            logger.warning(f"Cache delete error: {e}")
    
    async def get_mes_data(self, execution_plan: dict) -> Optional[Any]:
        """Get cached MES API response."""
        key = self._make_key("mes_data", execution_plan)
        return await self.get(key)
    
    async def set_mes_data(self, execution_plan: dict, data: Any):
        """Cache MES API response."""
        key = self._make_key("mes_data", execution_plan)
        await self.set(key, data, ttl=MES_DATA_TTL)
    
    async def get_llm_result(self, prompt: str, model: str = "qwen2-7b") -> Optional[str]:
        """Get cached LLM response."""
        key = self._make_key("llm_result", {"prompt": prompt, "model": model})
        result = await self.get(key)
        return result.get("response") if result else None
    
    async def set_llm_result(self, prompt: str, response: str, model: str = "qwen2-7b"):
        """Cache LLM response."""
        key = self._make_key("llm_result", {"prompt": prompt, "model": model})
        await self.set(key, {"response": response, "model": model}, ttl=LLM_RESULT_TTL)
    
    async def get_session_context(self, session_id: str) -> Optional[dict]:
        """Get session context."""
        key = f"session:{session_id}"
        return await self.get(key)
    
    async def set_session_context(self, session_id: str, context: dict):
        """Cache session context."""
        key = f"session:{session_id}"
        await self.set(key, context, ttl=SESSION_TTL)
    
    async def get_last_result(self, session_id: str) -> Optional[list]:
        """Get the previous query's result rows (for follow-up Q&A about the result).

        B102: ngu canh hien tai "chua co so" (luot MES loi da ghi ky / nha may moi, bang con giu la so cua ky CU)
        -> None: moi cho doc bang vua xem (hoi tren bang, ve bieu do, tai CSV) coi nhu chua co bang, khong tra so
        cu nhu the la so cua ky dang hoi. Dau chua co so doc loi -> cung coi la chua co so (an toan).
        B111 (luat B1): bang la du lieu MES lay bang token nguoi hoi -> luot khong token MES khong doc duoc
        (auth_plan.kiem_doc_du_lieu_mes nem CanDangNhapMes, cua ra tra cau "can dang nhap MES"). Chi kiem "co bang
        khong" (chu phien) thi dung co_last_result, khong doc du lieu."""
        from app.adapters import auth_plan as _ap
        _ap.kiem_doc_du_lieu_mes()
        try:
            if self.enabled and self.redis_client and await self.redis_client.exists(khoa_chua_co_so(session_id)):
                return None
        except Exception as e:
            logger.warning(f"Cache chua_co_so check error: {e}")
            return None
        return await self.get(f"session:{session_id}:last_result")

    async def co_last_result(self, session_id: str) -> bool:
        """B111: phien da co bang vua xem chua (chi su ton tai, KHONG doc du lieu MES) - cho kiem chu phien (history)."""
        if not (self.enabled and self.redis_client):
            return False
        return bool(await self.redis_client.exists(f"session:{session_id}:last_result"))

    async def set_last_result(self, session_id: str, rows: list):
        """Cache the latest result rows so follow-up questions can be answered without re-querying MES."""
        from app.adapters import auth_plan as _ap
        if _ap.token_rejected():  # HF-B1: rows of a turn whose token MES rejected are never kept (follow-up / CSV)
            return
        await self.set(f"session:{session_id}:last_result", rows, ttl=SESSION_TTL)
        # B102: bang moi la so cua ngu canh hien tai -> bo dau "chua co so" (SAU khi ghi bang: xoa loi thi bang
        # moi bi an, khong bao gio lo bang cu)
        await self.delete(khoa_chua_co_so(session_id))

    async def get_last_result_age(self, session_id: str) -> Optional[int]:
        """Seconds since the last_result rows were saved (SESSION_TTL minus the
        remaining TTL); None when there is no such key, it has no TTL, or the
        lookup fails. Reads only the key's TTL, never the rows."""
        if not (self.enabled and self.redis_client):
            return None
        try:
            _ttl_left = await self.redis_client.ttl(khoa_last_result(session_id))
        except Exception as e:
            logger.warning(f"Cache last_result age error: {e}")
            return None
        if not isinstance(_ttl_left, int) or _ttl_left < 0 or _ttl_left > SESSION_TTL:
            return None
        return SESSION_TTL - _ttl_left

    async def get_data_topic(self, session_id: str) -> Optional[dict]:
        """KHOAN-B12-VET-V6: the session's latest data topic (GS E117) under its
        OWN key, like last_result. The topic is a cache-only key of the session
        context dict; a context rebuild from the DB row (which has no column
        for it) used to drop it for good — the follow-up fill then had no
        topic and that turn's own save rewrote the topic without its objects.
        This key is written only by data turns (through update_context) and
        no context rebuild overwrites it."""
        result = await self.get(f"session:{session_id}:data_topic")
        return result if isinstance(result, dict) else None

    async def set_data_topic(self, session_id: str, topic: dict):
        """Store the latest data topic under its own key (see get_data_topic)."""
        await self.set(f"session:{session_id}:data_topic", topic, ttl=SESSION_TTL)

    async def get_production_source(self, session_id: str) -> Optional[dict]:
        """KHOAN-NGUON-LECH: the previous production-number turn of this session:
        {"factory": str, "day": "YYYY-MM-DD", "source": "final_scan" | "production_order",
        "lines": {line_code: number}}. Its OWN key (never last_result: a serial-count
        turn in between overwrites last_result). Written only by production-number turns."""
        result = await self.get(production_source_key(session_id))
        if not isinstance(result, dict):
            return None
        lines = result.get("lines")
        if not isinstance(result.get("factory"), str) or not result.get("factory").strip() \
                or not isinstance(result.get("day"), str) or not result.get("day").strip() \
                or result.get("source") not in ("final_scan", "production_order") \
                or not isinstance(lines, dict):
            return None
        return result

    async def set_production_source(self, session_id: str, snapshot: dict):
        """Store the production-number snapshot of this turn (see get_production_source)."""
        await self.set(production_source_key(session_id), snapshot, ttl=SESSION_TTL)

    async def danh_dau_chua_co_so(self, session_id: str, ky: dict):
        """B102: ngu canh vua ghi o nhanh MES loi (ky, nha may, chu de trong `ky`) CHUA CO SO; bang dang giu la cua
        ky truoc. Het khi set_last_result ghi bang moi."""
        await self.set(khoa_chua_co_so(session_id), ky, ttl=SESSION_TTL)

    async def set_chu_phien(self, session_id: str, user_id: Optional[str], ttl: int = SESSION_TTL):
        """B68: chu cua du lieu Redis theo sid (None = an danh). Ghi TRUOC bang: ghi chu loi thi bang
        thanh mo coi -> phien_hop_le coi la khong ro chu -> cap phien moi (an toan)."""
        await self.set(khoa_chu_phien(session_id), {"u": user_id}, ttl=ttl)

    async def gianh_chu_phien(self, session_id: str, user_id: Optional[str], ttl: int = SESSION_TTL) -> bool:
        """B68b: gianh chu phien NGUYEN TU (SET NX) — hai nguoi cung gui sid moi cung luc thi dung mot nguoi thang.
        Cung khoa / dinh dang voi set_chu_phien. Redis tat -> True (khong co nguon chu nao); Redis loi -> nem loi
        de phien_hop_le coi la phien moi (fail-closed)."""
        if not self.enabled or not self.redis_client:
            return True
        ok = await self.redis_client.set(khoa_chu_phien(session_id), json.dumps({"u": user_id}, ensure_ascii=False),
                                         nx=True, ex=ttl)
        return bool(ok)

    async def get_chu_phien(self, session_id: str) -> Optional[dict]:
        """{"u": user_id} neu da ghi chu; None = khong co / sai dang (coi nhu khong ro chu)."""
        v = await self.get(khoa_chu_phien(session_id))
        return v if isinstance(v, dict) and "u" in v else None

    async def xoa_phien(self, session_id: str):
        """Xoa MOI khoa Redis theo sid (danh sach o khoa_phien) — xoa cuoc tro chuyen ma con bang tam
        thi nguoi khac dung lai sid van doc duoc."""
        for k in khoa_phien(session_id):
            await self.delete(k)

    async def extend_session(self, session_id: str):
        """Extend session TTL."""
        if not self.enabled or not self.redis_client:
            return
        
        try:
            key = f"session:{session_id}"
            await self.redis_client.expire(key, SESSION_TTL)
        except Exception as e:
            logger.warning(f"Session extend error: {e}")


# Global cache instance
cache = RedisCache()


async def init_cache():
    """Initialize cache connection."""
    await cache.connect()


async def cleanup_cache():
    """Cleanup cache connection."""
    await cache.close()
