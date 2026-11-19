"""E701: RedisCache.get_last_result_age(session_id) -> int | None.

Age in seconds since the last_result rows were saved (SESSION_TTL minus the
remaining TTL); None when there is no such key, it has no TTL, or the lookup
fails. Standalone: python3 tests/test_last_result_age.py (from Backend/).
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_ENABLED", "false")

from app.cache import redis_cache as RC  # noqa: E402

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class _FakeRedis:
    """Minimal fake: stores setex values, answers ttl from a per-key map."""

    def __init__(self, ttl_map=None, raise_ttl=False):
        self.d = {}
        self.ttl_map = dict(ttl_map or {})
        self.raise_ttl = raise_ttl
        self.ttl_keys = []

    async def get(self, k):
        return self.d.get(k)

    async def setex(self, k, ttl, v):
        self.d[k] = v

    async def delete(self, *ks):
        for k in ks:
            self.d.pop(k, None)

    async def exists(self, k):
        return int(k in self.d)

    async def ttl(self, k):
        self.ttl_keys.append(k)
        if self.raise_ttl:
            raise ConnectionError("redis down")
        return self.ttl_map.get(k, -2)


def _cache(fake=None, enabled=True):
    c = RC.RedisCache()
    c.enabled = enabled
    c.redis_client = fake
    return c


async def _run():
    # 1. One key definition, shared by set/get/age.
    check("khoa_last_result: session:s1:last_result",
          RC.khoa_last_result("s1") == "session:s1:last_result")
    check("khoa_phien: chua khoa last_result dung ten",
          RC.khoa_last_result("s1") in RC.khoa_phien("s1"))

    # 2. Remaining TTL 100 -> age SESSION_TTL - 100; bounds 0 and SESSION_TTL.
    c = _cache(_FakeRedis({"session:s1:last_result": 100}))
    check("ttl con 100 -> SESSION_TTL-100",
          await c.get_last_result_age("s1") == RC.SESSION_TTL - 100)
    c = _cache(_FakeRedis({"session:s1:last_result": 0}))
    check("ttl con 0 -> SESSION_TTL", await c.get_last_result_age("s1") == RC.SESSION_TTL)
    c = _cache(_FakeRedis({"session:s1:last_result": RC.SESSION_TTL}))
    check("ttl con SESSION_TTL -> 0", await c.get_last_result_age("s1") == 0)

    # 3. Missing key / no TTL / out-of-range TTL / error -> None.
    c = _cache(_FakeRedis({}))
    check("khoa vang (ttl -2) -> None", await c.get_last_result_age("s1") is None)
    c = _cache(_FakeRedis({"session:s1:last_result": -1}))
    check("ttl -1 (khong co han) -> None", await c.get_last_result_age("s1") is None)
    c = _cache(_FakeRedis({"session:s1:last_result": RC.SESSION_TTL + 1}))
    check("ttl vuot SESSION_TTL -> None", await c.get_last_result_age("s1") is None)
    c = _cache(_FakeRedis(raise_ttl=True))
    check("ttl loi -> None", await c.get_last_result_age("s1") is None)
    check("redis tat -> None", await _cache(_FakeRedis(), enabled=False).get_last_result_age("s1") is None)
    check("khong co client -> None", await _cache(None).get_last_result_age("s1") is None)

    # 4. Same key as set_last_result: set writes it, age reads ITS ttl (wrong-key
    # mutant asks ttl of another key and fails the key check below).
    fake = _FakeRedis()
    c = _cache(fake)
    await c.set_last_result("s1", [{"a": 1}])
    fake.ttl_map = {k: 100 for k in fake.d}
    check("set+age: cung khoa, ttl 100 -> SESSION_TTL-100",
          await c.get_last_result_age("s1") == RC.SESSION_TTL - 100)
    check("age: chi hoi ttl dung khoa last_result",
          fake.ttl_keys == ["session:s1:last_result"])

    # 5. Static pins: app.py E4 no longer reads the key/ttl directly; the
    # tester D check pins exactly 4 ':last_result"' literals in redis_cache.py.
    backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app_src = open(os.path.join(backend, "app", "app.py"), encoding="utf-8").read()
    check("app.py: khong doc thang 'session:%s:last_result'",
          "session:%s:last_result" not in app_src)
    check("app.py: khong goi redis_client.ttl", "redis_client.ttl" not in app_src)
    rc_src = open(os.path.join(backend, "app", "cache", "redis_cache.py"), encoding="utf-8").read()
    check("redis_cache: dung 4 literal ':last_result\"' (tester D ghim)",
          rc_src.count(':last_result"') == 4)


asyncio.run(_run())
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
