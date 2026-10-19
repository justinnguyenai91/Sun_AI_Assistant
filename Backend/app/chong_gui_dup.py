"""B68b: chong gui dup cung mot cau.

Nguoi dung (hoac FE retry) gui hai request giong het nhau (cung sid + user + cau hoi) cach nhau vai giay:
truoc day ca hai chay MES + Groq roi ghi de nhau vao lich su. Gio request den sau KHONG chay gi, doi ket qua
cua request truoc roi tra dung payload do (cung request_id).

Co che: SET NX khoa chinh -> thang thi chay; xong thanh cong thi ghi payload vao khoa ":kq" vai giay
(cho request den muon van nhan duoc), loi thi xoa khoa de lan gui lai chay that. Redis chet -> bo dedupe.
Khong bam mesToken: hai nguoi khac token nhung cung user/sid/cau hoi khong ton tai trong thuc te
(sid da gan chu), con token cung nguoi thi cung ket qua.
"""
import asyncio
import hashlib
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable, Optional

from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

# Cua so giu khoang "dang chay" — lon hon thoi gian xu ly toi da cua mot luot (MES + Groq).
TTL_DANG_CHAY = 120
# Sau khi xong thanh cong: giu ket qua bay nhieu giay cho nguoi gui dup den muon.
TTL_KET_QUA = 6
# Nguoi den sau cho ket qua: chu ky va tong thoi gian toi da.
CHU_KY_CHO = 0.25
CHO_TOI_DA = 30.0

_NOTICE = {
    "vi": "Sun đang xử lý câu này, vui lòng chờ một chút rồi hỏi lại.",
    "en": "Sun is still working on this question, please wait a moment and ask again.",
    "ko": "Sun이 이 질문을 처리 중입니다. 잠시 기다린 후 다시 질문해 주세요.",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).casefold()


def khoa_dup(sid: str, user_id: Optional[str], cau: str) -> str:
    h = hashlib.sha1(("%s|%s|%s" % (sid, user_id or "", _norm(cau))).encode("utf-8", "replace")).hexdigest()[:32]
    return "sun:dup:" + h


def _notice_payload(locale: str, request_id: Optional[str], session_id: Optional[str]) -> dict:
    loc = (locale or "vi")[:2]
    return {
        "session_id": session_id,
        "request_id": request_id,
        "blocks": [{"type": "notice", "level": "info", "code": "dang_xu_ly",
                    "message": _NOTICE.get(loc, _NOTICE["vi"])}],
    }


def _redis():
    try:
        from app.cache.redis_cache import cache
        if cache.enabled and cache.redis_client:
            return cache.redis_client
    except Exception:
        pass
    return None


async def _gianh(r, khoa: str, rid: Optional[str]) -> bool:
    return bool(await r.set(khoa, json.dumps({"rid": rid}), nx=True, ex=TTL_DANG_CHAY))


async def chay_chong_dup(sid: Any, user_id: Optional[str], cau: Any, locale: str,
                         chay: Callable[[], Awaitable[Any]], request_id: Optional[str] = None):
    """Chay `chay()` (tra JSONResponse / dict) toi da mot lan cho moi (sid, user, cau) trong cua so dup."""
    if not isinstance(sid, str) or not sid or not isinstance(cau, str) or not cau.strip():
        return await chay()
    r = _redis()
    if r is None:
        return await chay()
    khoa = khoa_dup(sid, user_id, cau)
    kq = khoa + ":kq"
    try:
        thang = await _gianh(r, khoa, request_id)
    except Exception as e:  # noqa: BLE001 — Redis loi thi bo dedupe, khong lam hong cau tra loi
        logger.warning("[Dup] Redis loi (%s) -> bo qua chong dup", type(e).__name__)
        return await chay()

    han = time.monotonic() + CHO_TOI_DA
    while not thang:
        try:
            v = await r.get(kq)
            if v:
                logger.info("[Dup] tra lai ket qua luot truoc")
                return JSONResponse(status_code=200, content=json.loads(v))
            if not await r.exists(khoa):
                # luot truoc loi / chet giua chung -> tranh giua lai quyen chay
                thang = await _gianh(r, khoa, request_id)
                continue
        except Exception as e:  # noqa: BLE001
            logger.warning("[Dup] Redis loi khi cho (%s) -> chay binh thuong", type(e).__name__)
            return await chay()
        if time.monotonic() >= han:
            return JSONResponse(status_code=200, content=_notice_payload(locale, request_id, sid))
        await asyncio.sleep(CHU_KY_CHO)

    ok = False
    try:
        resp = await chay()
        status = getattr(resp, "status_code", 200)
        if status < 400 and isinstance(resp, JSONResponse):
            try:
                await r.set(kq, resp.body.decode("utf-8"), ex=TTL_KET_QUA)
                await r.expire(khoa, TTL_KET_QUA)
                ok = True
            except Exception as e:  # noqa: BLE001
                logger.warning("[Dup] khong ghi duoc ket qua (%s)", type(e).__name__)
        return resp
    finally:
        if not ok:
            try:
                await r.delete(khoa, kq)
            except Exception:
                pass
