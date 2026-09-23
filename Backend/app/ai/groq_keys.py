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
    _load()
    return bool(_keys)


def _usable(now: float) -> list[str]:
    """Key kha dung, bat dau tu key dang dung (sticky)."""
    order = _keys[_cursor:] + _keys[:_cursor]
    return [k for k in order if _cooldown.get(k, 0.0) <= now]


def _soonest_wait(now: float) -> float:
    if not _keys:
        return 0.0
    return max(0.0, min(_cooldown.get(k, 0.0) for k in _keys) - now)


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


async def chat_async(payload: dict, timeout: float) -> dict:
    """POST len Groq, tu doi key khi 429/401. Nem loi neu moi key deu hong."""
    _load()
    if not _keys:
        raise RuntimeError("Chua cau hinh key Groq nao")

    last_err = "khong ro"
    async with httpx.AsyncClient(timeout=timeout) as client:
        for round_no in range(2):
            now = time.monotonic()
            candidates = _usable(now)
            if not candidates:
                wait = _soonest_wait(now)
                if round_no == 0 and wait <= 5.0:
                    # Tat ca key deu dinh gioi han theo PHUT -> cho mot nhip ngan
                    await asyncio.sleep(wait + 0.2)
                    continue
                raise RuntimeError(
                    f"Toan bo {len(_keys)} key Groq dang bi gioi han "
                    f"(key som nhat con {wait:.0f}s): {last_err}"
                )
            for key in candidates:
                _t0 = time.monotonic()
                try:
                    resp = await client.post(GROQ_URL, headers=_headers(key), json=payload)
                except Exception as e:  # loi mang: doi key khong giup, nem luon
                    raise RuntimeError(f"Khong goi duoc Groq: {type(e).__name__}: {e}") from e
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
                    raise RuntimeError(f"Groq HTTP {resp.status_code}: {resp.text[:300]}")
                _promote(key)
                data = resp.json()
                _meter_ok(payload, data, _t0, key)
                return data
    raise RuntimeError(f"Groq that bai tren moi key: {last_err}")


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


def chat_sync(payload: dict, timeout: float = 60.0) -> dict:
    """Ban dong bo cua chat_async (dung cho code chay ngoai event loop)."""
    import requests

    _load()
    if not _keys:
        raise RuntimeError("Chua cau hinh key Groq nao")

    last_err = "khong ro"
    for round_no in range(2):
        now = time.monotonic()
        candidates = _usable(now)
        if not candidates:
            wait = _soonest_wait(now)
            if round_no == 0 and wait <= 5.0:
                time.sleep(wait + 0.2)
                continue
            raise RuntimeError(
                f"Toan bo {len(_keys)} key Groq dang bi gioi han "
                f"(key som nhat con {wait:.0f}s): {last_err}"
            )
        for key in candidates:
            _t0 = time.monotonic()
            resp = requests.post(GROQ_URL, headers=_headers(key), json=payload, timeout=timeout)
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
                raise RuntimeError(f"Groq HTTP {resp.status_code}: {resp.text[:300]}")
            _promote(key)
            data = resp.json()
            _meter_ok(payload, data, _t0, key)
            return data
    raise RuntimeError(f"Groq that bai tren moi key: {last_err}")
