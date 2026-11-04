"""Be key Groq: xoay vong khi mot key cham gioi han.

Vi sao can:
    Goi free cua Groq gioi han ca theo phut (TPM) va theo ngay (TPD). Voi MOT
    key duy nhat, cham nguong la ca he thong dung: rewriter roi ve model local
    (cham va kem chinh xac), phan tich bi bo trong. Co nhieu key thi doi key
    NGAY trong cung mot request thay vi ngoi cho retry-after.

Cach dung:
    - Dan key vao file `app/config/groq_keys.txt`, moi dong mot key
      (dong bat dau bang '#' la ghi chu). File duoc doc lai tu dong khi thay doi
      -> them key khong can restart container.
    - Hoac dat bien moi truong GROQ_API_KEYS="key1,key2,key3".
    - GROQ_API_KEY (mot key) van duoc chap nhan de tuong thich nguoc.

Quy tac phat key:
    - 429  -> cho key do nghi dung bang retry-after (toi da 6 gio).
    - 401/403 -> key sai hoac bi thu hoi, nghi 1 gio.
    - Key vua goi thanh cong duoc giu lai cho lan sau (sticky) de tan dung
      prompt cache cua Groq.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Groq nam sau Cloudflare, User-Agent mac dinh cua python bi chan (error 1010).
USER_AGENT = "sun-mes-assistant/1.0"

_DEFAULT_KEYS_FILE = Path(__file__).resolve().parents[1] / "config" / "groq_keys.txt"
_KEYS_FILE = Path(os.getenv("GROQ_KEYS_FILE") or _DEFAULT_KEYS_FILE)

_MAX_COOLDOWN = 6 * 3600.0
_AUTH_COOLDOWN = 3600.0

_lock = threading.Lock()
_keys: list[str] = []
_cooldown: dict[str, float] = {}  # key -> moc monotonic duoc phep dung lai
_cursor = 0
_file_stamp: tuple[float, int] | None = None
_loaded = False


# ----------------------------------------------------------------------
# Nap key
# ----------------------------------------------------------------------
def _split(raw: str) -> list[str]:
    return [t.strip() for t in re.split(r"[\s,;]+", raw or "") if t.strip()]


# Dau van tay + nhan cua tung key, de bao cao biet key nao cua ai.
_key_labels: dict[str, str] = {}


def key_ref(key: str | None) -> str:
    """8 ky tu dau + 4 ky tu cuoi — du de nhan ra key ma khong lo lo key."""
    k = str(key or "")
    return (k[:8] + "..." + k[-4:]) if len(k) > 14 else "(khong ro)"


def key_label(ref: str) -> str:
    return _key_labels.get(ref, "")


def keys_overview() -> list[dict]:
    """Danh sach key kem nhan va trang thai nghi (cho trang bao cao)."""
    _load()
    now = time.monotonic()
    out = []
    with _lock:
        for k in _keys:
            ref = key_ref(k)
            until = _cooldown.get(k, 0.0)
            out.append({"key_ref": ref, "label": _key_labels.get(ref, ""),
                        "cooldown_seconds": max(0, int(until - now))})
    return out


def _read_file_keys() -> list[str]:
    global _file_stamp
    try:
        st = _KEYS_FILE.stat()
    except OSError:
        _file_stamp = None
        return []
    _file_stamp = (st.st_mtime, st.st_size)
    out: list[str] = []
    try:
        for line in _KEYS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # Cho phep ghi nhan sau key:  gsk_xxx   # anh Tuan - tai khoan 1
            label = ""
            if "#" in line:
                line, label = line.split("#", 1)
                line, label = line.strip(), label.strip()
            found = _split(line)
            out.extend(found)
            for k in found:
                if label:
                    _key_labels[key_ref(k)] = label
    except OSError as e:
        logger.warning("Khong doc duoc %s: %s", _KEYS_FILE, e)
    return out


def _file_changed() -> bool:
    try:
        st = _KEYS_FILE.stat()
    except OSError:
        return _file_stamp is not None
    return _file_stamp != (st.st_mtime, st.st_size)


def _load(force: bool = False) -> None:
    """Nap lai danh sach key. Giu nguyen cooldown cua cac key con ton tai."""
    global _keys, _loaded, _cursor
    with _lock:
        if _loaded and not force and not _file_changed():
            return
        raw: list[str] = []
        raw += _split(os.getenv("GROQ_API_KEYS", ""))
        raw += _split(os.getenv("GROQ_API_KEY", ""))
        raw += _read_file_keys()

        seen: set[str] = set()
        keys: list[str] = []
        for k in raw:
            # Loc rac: key Groq that su dai; bo qua placeholder kieu "your_key"
            if len(k) < 20 or k in seen:
                continue
            seen.add(k)
            keys.append(k)

        if keys != _keys:
            logger.info(
                "[Groq] nap %d key: %s", len(keys), ", ".join(mask(k) for k in keys) or "(trong)"
            )
        _keys = keys
        for dead in [k for k in _cooldown if k not in seen]:
            _cooldown.pop(dead, None)
        if _cursor >= len(_keys):
            _cursor = 0
        _loaded = True


def mask(key: str) -> str:
    k = str(key or "")
    return f"{k[:8]}...{k[-4:]}" if len(k) > 14 else "***"


# ----------------------------------------------------------------------
# Trang thai
# ----------------------------------------------------------------------
def has_keys() -> bool:
    """True when some LLM channel can answer: a Groq key, or the Claude key file under LLM_PROVIDER=claude."""
    _load()
    if _keys:
        return True
    if _is_claude_provider():
        from app.ai import claude_client

        return claude_client._read_key() is not None
    return False


def _usable(now: float) -> list[str]:
    """Key kha dung, bat dau tu key dang dung (sticky)."""
    order = _keys[_cursor:] + _keys[:_cursor]
    return [k for k in order if _cooldown.get(k, 0.0) <= now]


def _soonest_wait(now: float) -> float:
    if not _keys:
        return 0.0
    return max(0.0, min(_cooldown.get(k, 0.0) for k in _keys) - now)


def soonest_wait() -> float:
    """Seconds until the first Groq key is usable again (0 = one is free now)."""
    _load()
    with _lock:
        return _soonest_wait(time.monotonic()) if not _usable(time.monotonic()) else 0.0


def penalize(key: str, seconds: float, reason: str = "") -> None:
    seconds = max(1.0, min(float(seconds or 1.0), _MAX_COOLDOWN))
    with _lock:
        _cooldown[key] = time.monotonic() + seconds
    logger.warning(
        "[Groq] key %s nghi %.0fs%s", mask(key), seconds, f" ({reason})" if reason else ""
    )


def _promote(key: str) -> None:
    """Giu key vua thanh cong lam key mac dinh cho lan goi sau."""
    global _cursor
    with _lock:
        _cooldown.pop(key, None)
        try:
            _cursor = _keys.index(key)
        except ValueError:
            pass


def status() -> dict:
    _load()
    now = time.monotonic()
    return {
        "total": len(_keys),
        "usable": len(_usable(now)),
        "keys": [
            {
                "key": mask(k),
                "cooldown_s": round(max(0.0, _cooldown.get(k, 0.0) - now), 1),
                "current": bool(_keys and _keys[_cursor % max(1, len(_keys))] == k),
            }
            for k in _keys
        ],
        "source_file": str(_KEYS_FILE),
    }


# ----------------------------------------------------------------------
# Doc retry-after
# ----------------------------------------------------------------------
def _retry_after(resp) -> float:
    raw = ""
    try:
        raw = resp.headers.get("retry-after", "") or ""
    except Exception:
        pass
    try:
        return float(raw)
    except (TypeError, ValueError):
        pass
    # Groq nhet thoi gian vao message: "Please try again in 25m30.5s"
    try:
        body = resp.text or ""
    except Exception:
        body = ""
    m = re.search(r"try again in\s+(?:(\d+)m)?([\d.]+)s", body, re.IGNORECASE)
    if m:
        return int(m.group(1) or 0) * 60 + float(m.group(2))
    # Cham gioi han theo NGAY: khong co con so -> nghi lau
    if re.search(r"per day|\bTPD\b|\bRPD\b", body, re.IGNORECASE):
        return 1800.0
    return 5.0


# ----------------------------------------------------------------------
# Goi API co xoay key
# ----------------------------------------------------------------------
def _headers(key: str) -> dict:
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }


# ----------------------------------------------------------------------
# LLM channel selection (MUSE-M1B-KENH)
# ----------------------------------------------------------------------
# Single interception point: every LLM call in the product goes through
# chat_async below, so channel selection lives only here and no call site
# changes. When LLM_PROVIDER is not exactly "muse", the original Groq
# path runs untouched (same payload, same headers, same call order).
# When it is "muse", the request goes to an OpenAI-compatible gateway
# with a trimmed body, and any gateway failure falls back to the original
# Groq payload. The gateway key is read from a file at call time and is
# never logged, printed, put in an exception, or stored in a counter.
PROVIDER_COUNTS: dict[str, int] = {}
_MUSE_ALLOWED_FIELDS = ("model", "messages", "tools", "tool_choice")
# Test-only transport injection. None in production, so the Groq path
# constructs httpx.AsyncClient exactly as before. Tests set this to an
# httpx.MockTransport to capture both Groq and gateway requests.
_TEST_TRANSPORT = None


def _count(name: str) -> None:
    PROVIDER_COUNTS[name] = PROVIDER_COUNTS.get(name, 0) + 1


def _current_purpose() -> str:
    try:
        from app.usage import meter

        return str(meter._PURPOSE.get() or "other")
    except Exception:
        return "other"


def _record(provider: str, fallback: str | None, ms: int) -> None:
    _count(provider)
    if fallback is not None:
        _count("fallback_" + fallback)
    logger.info("[LLM] provider=%s fallback=%s ms=%d purpose=%s",
                provider, fallback if fallback is not None else "None",
                ms, _current_purpose())


def _async_client(timeout: float):
    if _TEST_TRANSPORT is not None:
        return httpx.AsyncClient(timeout=timeout, transport=_TEST_TRANSPORT)
    return httpx.AsyncClient(timeout=timeout)


def _sync_client(timeout: float):
    if _TEST_TRANSPORT is not None:
        return httpx.Client(timeout=timeout, transport=_TEST_TRANSPORT)
    return httpx.Client(timeout=timeout)


def _is_muse_provider() -> bool:
    """Shared channel decision for chat_async and chat_sync."""
    return (os.getenv("LLM_PROVIDER") or "").strip().lower() == "muse"


def _is_claude_provider() -> bool:
    """LLM_PROVIDER=claude: Claude first, original Groq payload on any Claude failure."""
    return (os.getenv("LLM_PROVIDER") or "").strip().lower() == "claude"


def _claude_timeout(timeout: float) -> float:
    """Claude turn timeout: CLAUDE_TIMEOUT when set, else the caller's timeout."""
    try:
        value = float(os.getenv("CLAUDE_TIMEOUT", "0") or "0")
    except (TypeError, ValueError):
        value = 0.0
    return value if value > 0 else float(timeout)


def _meter_claude(data: dict | None, t0: float, err: str | None) -> None:
    """Record a Claude turn (tokens on success, reason on failure). Never records any key."""
    try:
        from app.ai import claude_client
        from app.usage import meter

        meter.record("claude", (data or {}).get("model") or claude_client.model(), (data or {}).get("usage"),
                     int((time.monotonic() - t0) * 1000), success=err is None, error=err, key_ref=None)
    except Exception:
        pass


# Groq failure kinds that may fall back to Muse (MUSE-M1B-DUPHONG).
_FALLBACK_KINDS = frozenset({"all_limited", "keys_exhausted", "network", "http_5xx", "no_key"})


def _groq_error(message: str, kind: str) -> RuntimeError:
    """Original Groq RuntimeError plus a machine-readable failure kind."""
    err = RuntimeError(message)
    err.failure_kind = kind  # type: ignore[attr-defined]
    return err


def _use_muse_fallback() -> bool:
    """Shared fallback decision for chat_async and chat_sync.

    LLM_FALLBACK=muse enables the reverse fallback only when the primary
    channel is Groq; LLM_PROVIDER=muse keeps the V2B behaviour untouched.
    """
    return not _is_muse_provider() and (os.getenv("LLM_FALLBACK") or "").strip().lower() == "muse"


def _muse_fallback_reason(exc: BaseException) -> str | None:
    """Fallback reason for a classified Groq failure, else None."""
    if not _use_muse_fallback():
        return None
    kind = getattr(exc, "failure_kind", None)
    if kind in _FALLBACK_KINDS:
        return "groq_" + str(kind)
    return None


def _muse_fallback_timeout() -> float:
    """Timeout for a fallback Muse turn only; default 90 seconds."""
    try:
        value = float(os.getenv("MUSE_FALLBACK_TIMEOUT", "90") or "90")
    except (TypeError, ValueError):
        return 90.0
    return value if value > 0 else 90.0


def _muse_timeout() -> float:
    try:
        value = float(os.getenv("MUSE_TIMEOUT", "60") or "60")
    except (TypeError, ValueError):
        return 60.0
    return value if value > 0 else 60.0


def _read_muse_key() -> str | None:
    path = os.getenv("MUSE_GW_KEY_FILE") or ""
    if not path:
        return None
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            key = line.strip()
            if key:
                return key
    except OSError:
        return None
    return None


def _muse_body(payload: dict) -> dict:
    body: dict = {"model": os.getenv("MUSE_GW_MODEL") or "muse-spark",
               "messages": payload.get("messages")}
    for field in ("tools", "tool_choice"):
        if field in payload:
            body[field] = payload[field]
    for field in payload:
        if field not in _MUSE_ALLOWED_FIELDS:
            _count("dropped_" + str(field))
    return body


def _muse_answer_is_empty(data) -> bool:
    if not isinstance(data, dict):
        return True
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return True
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        return True
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return False
    tool_calls = message.get("tool_calls")
    return not (isinstance(tool_calls, list) and tool_calls)


async def _chat_muse(payload: dict, timeout: float | None = None) -> tuple[dict | None, str | None]:
    """Try the Muse gateway. Return (data, None) on success, else (None, reason)."""
    url = (os.getenv("MUSE_GW_URL") or "").strip()
    if not url:
        return None, "net"
    key = _read_muse_key()
    if key is None:
        return None, "no_key"
    body = _muse_body(payload)
    try:
        async with _async_client(_muse_timeout() if timeout is None else timeout) as client:
            resp = await client.post(url, headers=_headers(key), json=body)
    except httpx.TimeoutException:
        return None, "timeout"
    except Exception:
        return None, "net"
    if resp.status_code != 200:
        return None, f"http_{resp.status_code}"
    try:
        data = resp.json()
    except Exception:
        return None, "bad_json"
    if not isinstance(data, dict):
        return None, "bad_json"
    if _muse_answer_is_empty(data):
        return None, "empty"
    return data, None


def _chat_muse_sync(payload: dict, timeout: float | None = None) -> tuple[dict | None, str | None]:
    """Sync mirror of _chat_muse: same body, key, timeout, fallback reasons."""
    url = (os.getenv("MUSE_GW_URL") or "").strip()
    if not url:
        return None, "net"
    key = _read_muse_key()
    if key is None:
        return None, "no_key"
    body = _muse_body(payload)
    try:
        with _sync_client(_muse_timeout() if timeout is None else timeout) as client:
            resp = client.post(url, headers=_headers(key), json=body)
    except httpx.TimeoutException:
        return None, "timeout"
    except Exception:
        return None, "net"
    if resp.status_code != 200:
        return None, f"http_{resp.status_code}"
    try:
        data = resp.json()
    except Exception:
        return None, "bad_json"
    if not isinstance(data, dict):
        return None, "bad_json"
    if _muse_answer_is_empty(data):
        return None, "empty"
    return data, None


async def chat_async(payload: dict, timeout: float) -> dict:
    """POST len Groq, tu doi key khi 429/401. Nem loi neu moi key deu hong.

    Channel selection (MUSE-M1B-KENH): LLM_PROVIDER=muse routes to the
    Muse gateway first and falls back to the original Groq path below
    on any gateway failure; any other value keeps the Groq path.
    """
    _t0 = time.monotonic()
    if _is_claude_provider():
        from app.ai import claude_client

        data, reason = await claude_client.chat(payload, _claude_timeout(timeout))
        _meter_claude(data, _t0, reason)
        if data is not None:
            _record("claude", None, int((time.monotonic() - _t0) * 1000))
            return data
        try:
            result = await _chat_async_groq(payload, timeout)
        except Exception:
            _record("groq", "claude_" + str(reason), int((time.monotonic() - _t0) * 1000))
            raise
        _record("groq", "claude_" + str(reason), int((time.monotonic() - _t0) * 1000))
        return result
    if _is_muse_provider():
        data, reason = await _chat_muse(payload)
        if data is not None:
            _record("muse", None, int((time.monotonic() - _t0) * 1000))
            _meter_muse_ok(data, _t0)
            return data
        _meter_muse_fail(_t0, reason)
        try:
            result = await _chat_async_groq(payload, timeout)
        except Exception:
            _record("groq", reason, int((time.monotonic() - _t0) * 1000))
            raise
        _record("groq", reason, int((time.monotonic() - _t0) * 1000))
        return result
    try:
        result = await _chat_async_groq(payload, timeout)
    except Exception as exc:
        reason = _muse_fallback_reason(exc)
        if reason is None:
            raise
        data, muse_reason = await _chat_muse(payload, timeout=_muse_fallback_timeout())
        if data is not None:
            _record("muse", reason, int((time.monotonic() - _t0) * 1000))
            _meter_muse_ok(data, _t0)
            return data
        _meter_muse_fail(_t0, muse_reason)
        _record("muse", reason, int((time.monotonic() - _t0) * 1000))
        raise exc
    _record("groq", None, int((time.monotonic() - _t0) * 1000))
    return result


async def _chat_async_groq(payload: dict, timeout: float) -> dict:
    """Original Groq path, unchanged: POST, rotate keys on 429/401."""
    _load()
    if not _keys:
        raise _groq_error("Chua cau hinh key Groq nao", "no_key")

    last_err = "khong ro"
    async with _async_client(timeout) as client:
        for round_no in range(2):
            now = time.monotonic()
            candidates = _usable(now)
            if not candidates:
                wait = _soonest_wait(now)
                if round_no == 0 and wait <= 5.0:
                    # Tat ca key deu dinh gioi han theo PHUT -> cho mot nhip ngan
                    await asyncio.sleep(wait + 0.2)
                    continue
                raise _groq_error(
                    f"Toan bo {len(_keys)} key Groq dang bi gioi han "
                    f"(key som nhat con {wait:.0f}s): {last_err}",
                    "all_limited",
                )
            for key in candidates:
                _t0 = time.monotonic()
                try:
                    resp = await client.post(GROQ_URL, headers=_headers(key), json=payload)
                except Exception as e:  # loi mang: doi key khong giup, nem luon
                    raise _groq_error(f"Khong goi duoc Groq: {type(e).__name__}: {e}", "network") from e
                if resp.status_code == 429:
                    last_err = "rate limit"
                    penalize(key, _retry_after(resp), "429")
                    continue
                if resp.status_code in (401, 403):
                    last_err = f"HTTP {resp.status_code}"
                    penalize(key, _AUTH_COOLDOWN, "key bi tu choi")
                    continue
                if resp.status_code >= 400:
                    _meter_fail(payload, _t0, f"HTTP {resp.status_code}", key)
                    raise _groq_error(f"Groq HTTP {resp.status_code}: {resp.text[:300]}", "http_5xx" if resp.status_code >= 500 else "http_4xx")
                _promote(key)
                data = resp.json()
                _meter_ok(payload, data, _t0, key)
                return data
    raise _groq_error(f"Groq that bai tren moi key: {last_err}", "keys_exhausted")


def _muse_model(data: dict | None) -> str:
    """Model for Muse meter rows: gateway model, else configured model."""
    return (data or {}).get("model") or os.getenv("MUSE_GW_MODEL") or "muse-spark"


def _meter_muse_ok(data: dict, t0: float) -> None:
    """Record a successful Muse turn. Never records any key."""
    try:
        from app.usage import meter

        meter.record("muse", _muse_model(data), (data or {}).get("usage"),
                     int((time.monotonic() - t0) * 1000), key_ref=None)
    except Exception:
        pass


def _meter_muse_fail(t0: float, err: str) -> None:
    """Record a failed Muse turn (fallback reason as error, no key)."""
    try:
        from app.usage import meter

        meter.record("muse", _muse_model(None), None,
                     int((time.monotonic() - t0) * 1000),
                     success=False, error=err, key_ref=None)
    except Exception:
        pass


def _meter_ok(payload: dict, data: dict, t0: float, key: str | None = None) -> None:
    """Ghi token that Groq bao ve (truong usage) cho nguoi dang hoi."""
    try:
        from app.usage import meter

        meter.record("groq", (data or {}).get("model") or payload.get("model"),
                     (data or {}).get("usage"), int((time.monotonic() - t0) * 1000),
                     key_ref=key_ref(key))
    except Exception:
        pass


def _meter_fail(payload: dict, t0: float, err: str, key: str | None = None) -> None:
    try:
        from app.usage import meter

        meter.record("groq", payload.get("model"), None, int((time.monotonic() - t0) * 1000),
                     success=False, error=err, key_ref=key_ref(key))
    except Exception:
        pass


def _chat_sync_groq(payload: dict, timeout: float = 60.0) -> dict:
    """Original Groq sync path, unchanged: POST, rotate keys on 429/401."""
    import requests

    _load()
    if not _keys:
        raise _groq_error("Chua cau hinh key Groq nao", "no_key")

    last_err = "khong ro"
    for round_no in range(2):
        now = time.monotonic()
        candidates = _usable(now)
        if not candidates:
            wait = _soonest_wait(now)
            if round_no == 0 and wait <= 5.0:
                time.sleep(wait + 0.2)
                continue
            raise _groq_error(
                f"Toan bo {len(_keys)} key Groq dang bi gioi han "
                f"(key som nhat con {wait:.0f}s): {last_err}",
                "all_limited",
            )
        for key in candidates:
            _t0 = time.monotonic()
            try:
                resp = requests.post(GROQ_URL, headers=_headers(key), json=payload, timeout=timeout)
            except Exception as e:  # network failure: tag the kind, re-raise unchanged
                e.failure_kind = "network"  # type: ignore[attr-defined]
                raise
            if resp.status_code == 429:
                last_err = "rate limit"
                penalize(key, _retry_after(resp), "429")
                continue
            if resp.status_code in (401, 403):
                last_err = f"HTTP {resp.status_code}"
                penalize(key, _AUTH_COOLDOWN, "key bi tu choi")
                continue
            if resp.status_code >= 400:
                _meter_fail(payload, _t0, f"HTTP {resp.status_code}", key)
                raise _groq_error(f"Groq HTTP {resp.status_code}: {resp.text[:300]}", "http_5xx" if resp.status_code >= 500 else "http_4xx")
            _promote(key)
            data = resp.json()
            _meter_ok(payload, data, _t0, key)
            return data
    raise _groq_error(f"Groq that bai tren moi key: {last_err}", "keys_exhausted")


def chat_sync(payload: dict, timeout: float = 60.0) -> dict:
    """Sync version of chat_async (for code outside an event loop).

    Channel selection (MUSE-M1B-KENH-V2): LLM_PROVIDER=muse routes to
    the Muse gateway first and falls back to the original Groq path
    with the ORIGINAL payload on any gateway failure; any other value
    keeps the original Groq path untouched.
    """
    _t0 = time.monotonic()
    if _is_claude_provider():
        from app.ai import claude_client

        data, reason = claude_client.chat_sync(payload, _claude_timeout(timeout))
        _meter_claude(data, _t0, reason)
        if data is not None:
            _record("claude", None, int((time.monotonic() - _t0) * 1000))
            return data
        try:
            result = _chat_sync_groq(payload, timeout)
        except Exception:
            _record("groq", "claude_" + str(reason), int((time.monotonic() - _t0) * 1000))
            raise
        _record("groq", "claude_" + str(reason), int((time.monotonic() - _t0) * 1000))
        return result
    if _is_muse_provider():
        data, reason = _chat_muse_sync(payload)
        if data is not None:
            _record("muse", None, int((time.monotonic() - _t0) * 1000))
            _meter_muse_ok(data, _t0)
            return data
        _meter_muse_fail(_t0, reason)
        try:
            result = _chat_sync_groq(payload, timeout)
        except Exception:
            _record("groq", reason, int((time.monotonic() - _t0) * 1000))
            raise
        _record("groq", reason, int((time.monotonic() - _t0) * 1000))
        return result
    try:
        return _chat_sync_groq(payload, timeout)
    except Exception as exc:
        reason = _muse_fallback_reason(exc)
        if reason is None:
            raise
        data, muse_reason = _chat_muse_sync(payload, timeout=_muse_fallback_timeout())
        if data is not None:
            _record("muse", reason, int((time.monotonic() - _t0) * 1000))
            _meter_muse_ok(data, _t0)
            return data
        _meter_muse_fail(_t0, muse_reason)
        _record("muse", reason, int((time.monotonic() - _t0) * 1000))
        raise exc
