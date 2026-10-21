"""Shared gateway for every HTTP call to the MES.

Protects the MES (and ourselves) from uncontrolled query load:

- **Concurrency cap**: a global semaphore (MES_MAX_CONCURRENCY, default 4)
  so N simultaneous chat users never translate into N parallel MES calls.
- **Response cache** (Redis, falls back to in-process dict): keyed by
  method+url+params. TTL depends on the data window: a range that ends
  before the current month is immutable history -> MES_CACHE_TTL_CLOSED
  (default 24h); anything touching the current month -> MES_CACHE_TTL_LIVE
  (default 300s).
- **Single-flight**: concurrent identical requests share one upstream call
  instead of stampeding the MES.
- **Retries** with backoff on connection errors (kept from the old adapter).

Only GET responses with status 200 are cached. POST is passed through
uncached (used rarely, for gateways that require body params).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from datetime import date
from typing import Any, Dict, Optional

import httpx

from . import data_notes
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC

logger = logging.getLogger(__name__)

_semaphore: Optional[asyncio.Semaphore] = None
_flight_locks: Dict[str, asyncio.Lock] = {}
_mem_cache: Dict[str, tuple[float, str]] = {}  # key -> (expires_at, body)
_MEM_CACHE_MAX = 256


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(int(os.getenv("MES_MAX_CONCURRENCY", "4")))
    return _semaphore


def loi_http(status_code: int, url: str | None, method: str = "GET", thong_diep: str | None = None) -> httpx.HTTPStatusError:
    """B93/B93b: MOT cach dung loi cho MES tra ma khong phai 2xx va khong phai quyen (404/5xx/599...), dung chung cho
    moi adapter (CachedResponse, mes_api_adapter, oee_service): HTTPStatusError gan ma + URL (bo query) -> app.py
    _tra_loi_mes_http tra cau "MES chua tra duoc du lieu (loi N)" HTTP 200. Cau loi khong chua URL / token."""
    req = httpx.Request(method, str(url).split("?", 1)[0]) if url else None
    return httpx.HTTPStatusError(
        thong_diep or f"status {status_code}", request=req,  # type: ignore[arg-type]
        response=httpx.Response(status_code, request=req),
    )


class CachedResponse:
    """Duck-types the parts of httpx.Response the adapters use."""

    def __init__(self, status_code: int, body: str, url: str | None = None):
        self.status_code = status_code
        self.text = body
        self.url = url  # B93: URL (khong query) de app.py ghi endpoint khi MES tra loi HTTP

    def json(self) -> Any:
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        if not (200 <= self.status_code < 300):
            # B93: gan response (va request neu biet URL) -> app.py doc duoc ma HTTP + endpoint, khong phai doan
            raise loi_http(self.status_code, self.url)


def _auth_fingerprint(headers: Dict[str, str] | None) -> str:
    """Van tay cua token dung cho request nay.

    Khi MES truyen token RIENG cua tung user, moi nguoi thay mot pham vi du lieu
    khac nhau. Dung chung khoa cache thi cau tra loi cua nguoi co quyen rong se
    duoc phuc vu lai cho nguoi khong co quyen -> ro du lieu. Token khac nhau =>
    khoa cache khac nhau.
    """
    auth = ((headers or {}).get("Authorization") or (headers or {}).get("authorization") or "")
    if not auth:
        return "-"
    return hashlib.sha256(auth.encode("utf-8")).hexdigest()[:16]


def _cache_key(method: str, url: str, params: Dict[str, Any] | None,
               headers: Dict[str, str] | None = None) -> str:
    try:
        p = json.dumps(params or {}, sort_keys=True, default=str, ensure_ascii=False)
    except Exception:
        p = str(params)
    tok = _auth_fingerprint(headers)
    return "mes:" + hashlib.md5(f"{method}|{url}|{p}|{tok}".encode("utf-8")).hexdigest()


def _ttl_for(params: Dict[str, Any] | None) -> int:
    live = int(os.getenv("MES_CACHE_TTL_LIVE", "300"))
    closed = int(os.getenv("MES_CACHE_TTL_CLOSED", "86400"))
    try:
        to_s = str((params or {}).get("to") or "")[:10]
        if to_s:
            y, m, _ = to_s.split("-")
            # Thang cua `to` da qua het (gio VN) -> du lieu khong doi nua, giu cache lau
            if gio_vn.thang_da_qua("%04d-%02d" % (int(y), int(m))):
                return closed
    except Exception:
        pass
    return live


_STAMP = "\x00T"  # dau dong: gio MES tra du lieu (epoch), de bao "du lieu lay luc hh:mm"


def _unstamp(raw: str) -> str:
    """Tach gio lay du lieu khoi noi dung cache va ghi vao data_notes."""
    # Cache trung van la so MES (gio lay cu): nguon van la mes_api, ca ban ghi cu chua co gio
    data_notes.mark_origin(data_notes.ORIGIN_API)
    if raw.startswith(_STAMP):
        head, _, body = raw.partition("\n")
        try:
            data_notes.mark_fetch(float(head[len(_STAMP):]))
        except ValueError:
            pass
        return body
    return raw                                      # ban ghi cu chua co gio


async def _cache_get(key: str) -> Optional[str]:
    # Redis first (shared across workers), then process-local fallback.
    try:
        from app.cache.redis_cache import cache
        if cache.enabled and cache.redis_client:
            val = await cache.redis_client.get(key)
            if val:
                return _unstamp(val if isinstance(val, str) else val.decode("utf-8"))
    except Exception:
        pass
    hit = _mem_cache.get(key)
    if hit and hit[0] > time.monotonic():
        return _unstamp(hit[1])
    return None


async def _cache_set(key: str, body: str, ttl: int) -> None:
    body = "%s%.0f\n%s" % (_STAMP, time.time(), body)
    try:
        from app.cache.redis_cache import cache
        if cache.enabled and cache.redis_client:
            await cache.redis_client.setex(key, ttl, body)
            return
    except Exception:
        pass
    if len(_mem_cache) >= _MEM_CACHE_MAX:
        now = time.monotonic()
        for k in [k for k, v in _mem_cache.items() if v[0] <= now][:64] or list(_mem_cache)[:32]:
            _mem_cache.pop(k, None)
    _mem_cache[key] = (time.monotonic() + ttl, body)


async def request(
    method: str,
    url: str,
    *,
    params: Dict[str, Any] | None = None,
    json_body: Any = None,
    headers: Dict[str, str] | None = None,
    timeout: float = 60,
    verify: bool = True,
    retries: int = 3,
    cacheable: bool = True,
) -> CachedResponse:
    method = method.upper()
    use_cache = cacheable and method == "GET"
    key = _cache_key(method, url, params, headers) if use_cache else ""

    if use_cache:
        cached = await _cache_get(key)
        if cached is not None:
            return CachedResponse(200, cached)

    async def _do_request() -> CachedResponse:
        last_exc: Exception | None = None
        for attempt in range(retries):
            try:
                async with _sem():
                    async with httpx.AsyncClient(timeout=timeout, verify=verify) as client:
                        if method == "POST":
                            r = await client.post(url, params=params, json=json_body, headers=headers)
                        else:
                            r = await client.get(url, params=params, headers=headers)
                resp = CachedResponse(r.status_code, r.text, url=url)
                data_notes.mark_fetch(time.time())
                # cacheable=False chi dung cho lenh kiem token truoc khi doc kho -> khong phai so lieu tu API
                if cacheable:
                    data_notes.mark_origin(data_notes.ORIGIN_API)
                if use_cache and r.status_code == 200:
                    await _cache_set(key, r.text, _ttl_for(params))
                return resp
            except (httpx.RemoteProtocolError, httpx.ReadTimeout, httpx.ConnectError) as e:
                last_exc = e
                logger.warning("MES %s attempt %d failed: %s", method, attempt + 1, e)
                if attempt + 1 < retries:
                    await asyncio.sleep(2 ** attempt)
        assert last_exc is not None
        raise last_exc

    if not use_cache:
        return await _do_request()

    # Single-flight: identical concurrent GETs share one upstream call.
    lock = _flight_locks.setdefault(key, asyncio.Lock())
    try:
        async with lock:
            cached = await _cache_get(key)
            if cached is not None:
                return CachedResponse(200, cached)
            return await _do_request()
    finally:
        if len(_flight_locks) > 512:
            _flight_locks.pop(key, None)
