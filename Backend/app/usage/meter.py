"""Do luong token LLM theo nguoi dung de tinh phi.

Moi lan goi LLM (Groq hay model local) deu ghi lai: ai hoi, nha may nao, muc
dich gi (viet lai cau, phan tich, hoi-dap, tro chuyen...), bao nhieu token vao /
ra, mat bao lau. Cuoi moi request /analyze ghi them mot dong tong hop.

Thiet ke:
  - ContextVar giu thong tin request hien tai (nguoi dung, phien...). asyncio va
    asyncio.to_thread deu sao chep context -> ca code dong bo chay trong thread
    (route_llm, chat_sync) cung biet dang tinh cho ai.
  - Ghi DB KHONG chan luong tra loi: ban ghi vao hang doi thread-safe, mot tac vu
    nen xa xuong Postgres moi vai giay. Mat DB thi chi mat log, chat van chay.
"""
from __future__ import annotations

import asyncio
import logging
import os
import queue
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, Optional

logger = logging.getLogger(__name__)

# Tinh phi theo NGAY GIO VIET NAM: mot cau hoi luc 06:30 sang (23:30 UTC hom
# truoc) phai roi vao hom nay, khong phai hom qua.
BILLING_TZ = timezone(timedelta(hours=int(os.getenv("USAGE_TZ_OFFSET_HOURS", "7"))))
FLUSH_INTERVAL = float(os.getenv("USAGE_FLUSH_SECONDS", "3"))

_REQUEST: ContextVar[Optional[Dict[str, Any]]] = ContextVar("sun_usage_request", default=None)
_PURPOSE: ContextVar[str] = ContextVar("sun_usage_purpose", default="other")

_QUEUE: "queue.SimpleQueue[tuple]" = queue.SimpleQueue()
_LOCK = threading.Lock()
_TASK: Optional[asyncio.Task] = None


def billing_date(ts: Optional[datetime] = None) -> str:
    ts = ts or datetime.now(timezone.utc)
    return ts.astimezone(BILLING_TZ).date().isoformat()


# ------------------------------------------------------------------ request
def start_request(**fields: Any) -> Dict[str, Any]:
    """Mo mot request moi. Tra ve dict dung chung (bo dem token cong don vao day)."""
    ctx = {
        "request_id": fields.pop("request_id", None) or uuid.uuid4().hex[:16],
        "started": time.time(),
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "llm_calls": 0,
        **fields,
    }
    _REQUEST.set(ctx)
    return ctx


def update_request(**fields: Any) -> None:
    ctx = _REQUEST.get()
    if ctx is not None:
        with _LOCK:
            ctx.update({k: v for k, v in fields.items() if v not in (None, "")})


def current_request() -> Optional[Dict[str, Any]]:
    return _REQUEST.get()


@contextmanager
def purpose(name: str) -> Iterator[None]:
    """Gan nhan muc dich cho cac lan goi LLM ben trong khoi `with`."""
    token = _PURPOSE.set(name)
    try:
        yield
    finally:
        _PURPOSE.reset(token)


# -------------------------------------------------------------------- record
def record(provider: str, model: str, usage: Optional[Dict[str, Any]], latency_ms: int,
           success: bool = True, error: Optional[str] = None, key_ref: Optional[str] = None) -> None:
    """Ghi mot lan goi LLM. An toan khi goi tu thread; khong bao gio nem loi."""
    try:
        usage = usage or {}
        pt = int(usage.get("prompt_tokens") or 0)
        ct = int(usage.get("completion_tokens") or 0)
        ctx = _REQUEST.get() or {}
        if ctx:
            with _LOCK:
                ctx["prompt_tokens"] = int(ctx.get("prompt_tokens") or 0) + pt
                ctx["completion_tokens"] = int(ctx.get("completion_tokens") or 0) + ct
                ctx["llm_calls"] = int(ctx.get("llm_calls") or 0) + 1
        now = datetime.now(timezone.utc)
        _QUEUE.put(("llm", {
            "created_at": now.replace(tzinfo=None),
            "usage_date": billing_date(now),
            "request_id": ctx.get("request_id"),
            "session_id": ctx.get("session_id"),
            "user_id": ctx.get("user_id"),
            "user_name": ctx.get("user_name"),
            "factory_code": ctx.get("factory_code"),
            "channel": ctx.get("channel"),
            "purpose": _PURPOSE.get(),
            "provider": provider,
            "key_ref": key_ref,
            "model": str(model or "")[:80],
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "total_tokens": pt + ct,
            "latency_ms": int(latency_ms or 0),
            "success": bool(success),
            "error": (str(error)[:300] if error else None),
        }))
    except Exception as e:  # do luong KHONG duoc lam hong cau tra loi
        logger.warning("Khong ghi duoc usage LLM: %s", e)


def finish_request(**fields: Any) -> Dict[str, Any]:
    """Dong request: xep dong tong hop vao hang doi, tra ve so token de gan vao response."""
    ctx = _REQUEST.get() or {}
    try:
        now = datetime.now(timezone.utc)
        row = {
            "created_at": now.replace(tzinfo=None),
            "usage_date": billing_date(now),
            "request_id": ctx.get("request_id"),
            "session_id": ctx.get("session_id"),
            "user_id": ctx.get("user_id"),
            "user_name": ctx.get("user_name"),
            "factory_code": ctx.get("factory_code"),
            "channel": ctx.get("channel"),
            "question": (str(ctx.get("question") or "")[:500] or None),
            "prompt_tokens": int(ctx.get("prompt_tokens") or 0),
            "completion_tokens": int(ctx.get("completion_tokens") or 0),
            "llm_calls": int(ctx.get("llm_calls") or 0),
            "latency_ms": int((time.time() - float(ctx.get("started") or time.time())) * 1000),
        }
        row["total_tokens"] = row["prompt_tokens"] + row["completion_tokens"]
        row.update({k: v for k, v in fields.items() if k in (
            "answer_kind", "entity", "result_rows", "status_code", "error_code")})
        if row.get("request_id"):
            _QUEUE.put(("request", row))
        return {"prompt_tokens": row["prompt_tokens"], "completion_tokens": row["completion_tokens"],
                "total_tokens": row["total_tokens"], "llm_calls": row["llm_calls"]}
    except Exception as e:
        logger.warning("Khong dong duoc request usage: %s", e)
        return {}


# --------------------------------------------------------------------- flush
async def flush_now() -> int:
    items = []
    while True:
        try:
            items.append(_QUEUE.get_nowait())
        except queue.Empty:
            break
    if not items:
        return 0
    try:
        from app.models.database import get_db_session
        from app.models.conversation import LlmUsage, RequestLog

        async with get_db_session() as db:
            if db is None:
                return 0
            for kind, data in items:
                db.add(LlmUsage(**data) if kind == "llm" else RequestLog(**data))
        return len(items)
    except Exception as e:
        # Tra lai hang doi de lan sau thu tiep thay vi mat log tinh tien.
        # B54s2: loi ket noi/cau hinh DB co the mang manh DSN -> chi ten loai
        logger.warning("Ghi usage xuong DB that bai (%d ban ghi, se thu lai): %s", len(items), type(e).__name__)
        for it in items[-5000:]:
            _QUEUE.put(it)
        return 0


async def _loop() -> None:
    while True:
        await asyncio.sleep(FLUSH_INTERVAL)
        await flush_now()


def start_background() -> None:
    global _TASK
    if _TASK is None or _TASK.done():
        _TASK = asyncio.create_task(_loop())
        logger.info("Usage meter: bat dau ghi log token moi %.0fs", FLUSH_INTERVAL)


async def stop_background() -> None:
    global _TASK
    if _TASK is not None:
        _TASK.cancel()
        _TASK = None
    await flush_now()
