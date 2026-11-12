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

from . import auth_plan, data_notes, mes_token
from .errors import MesAuthError, la_ma_cau_hinh
from app.dw import gio_vn  # B61: 'hom nay' la ngay VN, may 113 chay UTC

logger = logging.getLogger(__name__)

# One shared page-size convention for every MES read (work 7.2 slice C):
# the paging services (oee / supply / wh) and the screen read client all
# take the value from here instead of keeping their own copies.
PAGE_SIZE = 500

_semaphore: Optional[asyncio.Semaphore] = None
_flight_locks: Dict[str, asyncio.Lock] = {}
_mem_cache: Dict[str, tuple[float, str]] = {}  # key -> (expires_at, body)
_MEM_CACHE_MAX = 256


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(int(os.getenv("MES_MAX_CONCURRENCY", "4")))
    return _semaphore


def _bo_query(url: Any) -> str:
    """URL MES bo query + fragment (token co the nam trong query). MOT cho cho loi MES va log MES."""
    return str(url).split("?", 1)[0].split("#", 1)[0]


def _request_khong_query(url: str | None, method: str) -> httpx.Request | None:
    """Request gan vao loi MES (loi_http / loi_khong_doc_duoc): URL bo query."""
    return httpx.Request(method, _bo_query(url)) if url else None


def loi_http(status_code: int, url: str | None, method: str = "GET", thong_diep: str | None = None) -> httpx.HTTPStatusError:
    """B93/B93b: MOT cach dung loi cho MES tra ma khong phai 2xx va khong phai quyen (404/5xx/599...), dung chung cho
    moi adapter (CachedResponse, mes_api_adapter, oee_service): HTTPStatusError gan ma + URL (bo query) -> app.py
    _tra_loi_mes_http tra cau "MES chua tra duoc du lieu (loi N)" HTTP 200. Cau loi khong chua URL / token."""
    req = _request_khong_query(url, method)
    return httpx.HTTPStatusError(
        thong_diep or f"status {status_code}", request=req,  # type: ignore[arg-type]
        response=httpx.Response(status_code, request=req),
    )


class MesKhongDocDuoc(httpx.HTTPStatusError):
    """B93c: MES CO tra loi (2xx) nhung than khong doc duoc thanh JSON (trang HTML cua proxy, JSON cut ngang, rong).
    Khac "khong co du lieu" (MES tra JSON rong) va khac "MES loi N" (4xx/5xx). La HTTPStatusError de di CUNG duong B93
    voi loi_http (moi cho da bat HTTPStatusError -> app.py _tra_loi_mes_http), cau tra loi rieng theo lop nay."""


def loi_khong_doc_duoc(url: str | None, method: str = "GET", status_code: int = 200) -> MesKhongDocDuoc:
    """B93c: MOT cach dung loi "MES tra du lieu khong doc duoc", canh loi_http (URL bo query, khong token)."""
    req = _request_khong_query(url, method)
    return MesKhongDocDuoc(
        "MES tra ma %d nhung du lieu khong doc duoc" % status_code, request=req,  # type: ignore[arg-type]
        response=httpx.Response(status_code, request=req),
    )


def doc_json(resp: Any, url: str | None = None, method: str = "GET") -> Any:
    """B93c: MOT cho doc JSON tu tra loi MES (CachedResponse hay httpx.Response cua duong goi thang). Than khong phai
    JSON -> MesKhongDocDuoc (truoc day: OEE/dung may JSONDecodeError -> HTTP 500; san luong/loi nuot thanh [] ->
    "chua co du lieu", sai vi MES co tra loi)."""
    try:
        return json.loads(resp.text)
    except ValueError:
        raise loi_khong_doc_duoc(url or getattr(resp, "url", None), method,
                                 getattr(resp, "status_code", 200)) from None


def _la_json(body: str) -> bool:
    try:
        json.loads(body)
        return True
    except ValueError:
        return False


def log_an_toan(url: Any = None, body: Any = None, params: Any = None) -> str:
    """B93c: MOT cach ghi URL / than / tham so cua MES vao log, dung cho MOI dong log MES. URL bo query + fragment
    (token co the nam trong query), than chi ghi do dai (MES/proxy co the lap lai token, du lieu khach), tham so /
    payload chi ghi TEN khoa (gia tri co the la token)."""
    phan = []
    if url is not None:
        phan.append("url=%s" % _bo_query(url))
    if body is not None:
        phan.append("than=%d ky tu" % len(body if isinstance(body, (str, bytes)) else str(body)))
    if params is not None:
        phan.append("tham_so=%s" % (sorted(str(k) for k in params) if isinstance(params, dict) else type(params).__name__))
    return " | ".join(phan)


_MA_LOI_TOI_DA = 64


def _la_ma(s: str) -> bool:
    """Ma loi co cau truc: 1..64 ky tu ASCII chu / so / '_' / '-' (vd unauthorized_invalid_token, FORBIDDEN). Khong
    nhan chuoi co khoang trang, dau cham, '<' ... (cau van, HTML, JWT): do la than tu do, khong phai ma."""
    return 0 < len(s) <= _MA_LOI_TOI_DA and all(c.isascii() and (c.isalnum() or c in "_-") for c in s)


def _than_loi(resp: Any) -> tuple[str, Any]:
    """(chuoi phan loai, statusCode) tu than tra loi quyen cua MES. Chuoi phan loai = dung chuoi detail cu (statusCode,
    khong co thi 120 ky tu dau cua than) — CHI de phan loai FeatureCode, khong bao gio vao thong diep / log."""
    text = getattr(resp, "text", "") or ""
    try:
        d = json.loads(text)
    except ValueError:
        return text[:120], None
    sc = d.get("statusCode") if isinstance(d, dict) else None
    return str(sc or text[:120]), sc


def ma_loi_mes(resp: Any) -> Optional[str]:
    """B93d: MOT cach doc ma loi co cau truc cua MES: truong `statusCode` cua than JSON, chi khi la so nguyen hoac
    dung dang ma (_la_ma). Khong JSON / khong co / dang tu do -> None (khong bao gio lay nguyen than)."""
    sc = _than_loi(resp)[1]
    if isinstance(sc, int) and not isinstance(sc, bool):
        return str(sc)
    if isinstance(sc, str) and _la_ma(sc.strip()):
        return sc.strip()
    return None


def loi_quyen(resp: Any, endpoint: str) -> MesAuthError:
    """B93d: MOT cach dung MesAuthError khi MES tra 401/403/601, cho moi adapter (mes_api_adapter, wh, oee, supply).
    Truoc day moi adapter tu dung detail = statusCode HOAC 120 ky tu dau cua than -> proxy / MES lap lai token trong
    than thi token vao thong diep loi -> log, chat_text (nhanh token tich hop), tin luu DB, warnings da nha may.
    Nay: endpoint bo query; detail = ma MES co cau truc (ma_loi_mes) hoac ma HTTP; phan loai FeatureCode (la_ma_cau_hinh)
    tinh tu than ngay tai day roi bo than -> nhanh no_permission / mes_unauthorized giu nguyen."""
    status = getattr(resp, "status_code", None)
    phan_loai, _ = _than_loi(resp)
    return MesAuthError(_bo_query(endpoint), ma_loi_mes(resp) or str(status), status=status,
                        cau_hinh=la_ma_cau_hinh(phan_loai))


# HF-B1: body of the local 401 for MES calls after the asker's token was rejected in the same turn
_REJECTED_BODY = json.dumps({"statusCode": "unauthorized_invalid_token"})


class CachedResponse:
    """Duck-types the parts of httpx.Response the adapters use."""

    def __init__(self, status_code: int, body: str, url: str | None = None,
                 content: bytes | None = None, headers: Dict[str, str] | None = None):
        self.status_code = status_code
        self.text = body
        self.url = url  # B93: URL (khong query) de app.py ghi endpoint khi MES tra loi HTTP
        # BAI 55: chi co khi request(nhi_phan=True) (tai file MES): bytes nguyen + header tra loi (content-type)
        self.content = content
        self.headers = headers or {}

    def json(self) -> Any:
        return doc_json(self, self.url)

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
    auth = auth_plan.doc_header(headers)  # BAI 54 v5: ten header MES chi o auth_plan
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
    nhi_phan: bool = False,
) -> CachedResponse:
    method = method.upper()
    # BAI 54 v7: CHOT khai bao o noi gia tri duoc DUNG (moi luot HTTP toi MES cua app/ di qua day): luot khong khop khai
    # bao cua yeu cau (chua khai / token hong / header khac token nguoi hoi / quyen dich vu trong tien trinh phuc vu)
    # -> nem truoc cache va truoc khi gui. Doc / nuot khai bao o tang tren bang duong nao cung khong doi duoc quyen.
    auth_plan.kiem_luot_mes(headers)
    # HF-B1: MES already rejected the asker's token in this turn -> no MES call, no cache: answer as MES did
    if auth_plan.token_rejected():
        return CachedResponse(401, _REJECTED_BODY, url=url)
    # BAI 53: token MES chi di trong header Authorization. Body / tham so URL qua CUNG bo loc bi mat voi response
    # (mes_token.scrub_secrets, B54s): ban sao bo khoa ten bi mat / "auth" la dict, che chuoi dang token. Plan mang
    # auth.mes_token cua nguoi hoi -> khong bao gio vao body / URL du ben goi dung payload tu plan.
    # BAI 55: che THEM theo gia tri bi mat cua luot (token trong header + token dich vu): token duoi khoa la
    # ({"x": tok}, {"filters": {"maBaoMat": tok}}) truoc day di nguyen vi scrub chi biet ten khoa + dang Bearer/JWT.
    bi_mat = mes_token.bi_mat_luot(headers)
    if json_body is not None:
        json_body = mes_token.scrub_secrets(json_body, bi_mat)
    if params:
        params = mes_token.scrub_secrets(params, bi_mat)
    # nhi_phan (tai file): bytes khong cache (cache chi giu than chu JSON)
    use_cache = cacheable and method == "GET" and not nhi_phan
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
                if nhi_phan:
                    resp = CachedResponse(r.status_code, "", url=url, content=r.content, headers=dict(r.headers))
                else:
                    resp = CachedResponse(r.status_code, r.text, url=url)
                # HF-B1: MES rejected the asker's token -> the token is invalid for the whole turn
                if r.status_code in (401, 601) and not la_ma_cau_hinh(_than_loi(resp)[0]):
                    auth_plan.mark_token_rejected()
                data_notes.mark_fetch(time.time())
                # cacheable=False chi dung cho lenh kiem token truoc khi doc kho -> khong phai so lieu tu API
                if cacheable:
                    data_notes.mark_origin(data_notes.ORIGIN_API)
                # B93c: than 200 khong doc duoc (HTML proxy...) khong cache — neu khong, loi bi giu toi 24h (thang da dong)
                if use_cache and r.status_code == 200 and _la_json(r.text):
                    await _cache_set(key, r.text, _ttl_for(params))
                return resp
            except (httpx.RemoteProtocolError, httpx.ReadTimeout, httpx.ConnectError) as e:
                last_exc = e
                logger.warning("MES %s attempt %d failed: %s | %s", method, attempt + 1, type(e).__name__,
                               log_an_toan(url))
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
