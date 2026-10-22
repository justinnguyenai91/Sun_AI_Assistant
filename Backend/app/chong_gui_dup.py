"""B68b: chong gui dup cung mot cau.

Nguoi dung (hoac FE retry) gui hai request giong het nhau (cung sid + user + cau hoi) cach nhau vai giay:
truoc day ca hai chay MES + Groq roi ghi de nhau vao lich su. Gio request den sau KHONG chay gi, doi ket qua
cua request truoc roi tra dung payload do (cung request_id).

Co che: SET NX khoa chinh -> thang thi chay; xong thanh cong thi ghi payload vao khoa ":kq" vai giay
(cho request den muon van nhan duoc), loi thi xoa khoa de lan gui lai chay that. Redis chet -> bo dedupe.
Khoa gom MOI dau vao lam doi ket qua (vong sua 2, tester T3/T5b): ngoai sid/user/cau con van tay cua toan bo
context (factoryCode, locale, ten_goi, debug, userName... va token nguoi dung — token chi dua vao duoi dang sha256),
locale da chuan hoa, header x-mes-token va Authorization. Gop thua (khac truong khong anh huong -> chay 2 lan) chap
nhan duoc; gop thieu thi tra nham ket qua nha may / quyen MES cua luot khac.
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


def _bam(v: Any) -> str:
    """sha256 cua mot gia tri bi mat: khoa / log / Redis khong bao gio mang token tho."""
    return hashlib.sha256(str(v).encode("utf-8", "replace")).hexdigest()


def _khoa_token() -> tuple:
    # Cung tap khoa voi _request_secrets (app.py): moi ten khoa token nguoi dung + "token".
    try:
        from app.adapters.mes_token import USER_TOKEN_KEYS
        return tuple(USER_TOKEN_KEYS) + ("token",)
    except Exception:  # noqa: BLE001
        return ("mesToken", "mes_token", "externalApiToken", "external_api_token", "externalApiBearer", "token")


def van_tay_ngu_canh(context: Any, locale: Any = None, *bi_mat: Any) -> str:
    """Van tay cua moi dau vao (ngoai sid/user/cau) co the doi ket qua.

    Bam CA context chu khong chon truong: truong moi FE them (hay truong ta chua biet anh huong) mac dinh duoc tinh,
    vi gop thieu = tra nham ket qua. Token trong context va `bi_mat` (header x-mes-token, Authorization) bam rieng
    truoc khi vao chuoi -> chuoi trung gian cung khong mang token tho."""
    ctx: dict = {}
    if isinstance(context, dict):
        tk = set(_khoa_token())
        for k, v in context.items():
            ctx[str(k)] = ("#" + _bam(v)) if (k in tk and v is not None) else v
    else:
        ctx = {"__khac__": repr(type(context).__name__)}
    try:
        s = json.dumps(ctx, sort_keys=True, ensure_ascii=False, default=repr)
    except Exception:  # noqa: BLE001 — context la khong dump duoc thi van co van tay rieng, khong gop
        s = repr(sorted((str(k), repr(v)) for k, v in ctx.items()))
    bm = [("#" + _bam(b)) if b not in (None, "") else "" for b in bi_mat]
    return _bam(json.dumps([s, str(locale or ""), bm], ensure_ascii=False))


def khoa_dup(sid: str, user_id: Optional[str], cau: str, ngu_canh: str = "") -> str:
    h = hashlib.sha256(("%s|%s|%s|%s" % (sid, user_id or "", _norm(cau), ngu_canh or ""))
                       .encode("utf-8", "replace")).hexdigest()[:40]
    return "sun:dup:" + h


def _loc2(locale: Any) -> str:
    loc = str(locale or "vi")[:2].lower()
    return loc if loc in _NOTICE else "vi"


def _notice_payload(locale: str, request_id: Optional[str], session_id: Optional[str]) -> dict:
    """Notice 'dang xu ly' theo hop dong v2 (docs/huong-dan-FE-tich-hop-Sun.md muc 3, 9.2): FE kiem
    response_version === 2, khac thi ve chat_text — thieu mot trong hai la bong bong rong.
    request_id SINH MOI: day khong phai cau tra loi cua luot dang chay, khong muon request_id cua luot do."""
    from uuid import uuid4

    from app.response_blocks import bao_dam_khoi_text
    msg = _NOTICE[_loc2(locale)]
    return {
        "response_version": 2,
        "request_id": uuid4().hex[:16],
        "session_id": session_id,
        # B106: cung bat bien voi build_blocks — FE chua ve notice van doc duoc thong diep o khoi text
        "blocks": bao_dam_khoi_text([{"type": "notice", "level": "info", "code": "dang_xu_ly", "message": msg}],
                                    msg, _loc2(locale)),
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "llm_calls": 0},
        "chat_text": msg,
    }


def _payload_v2(body: bytes) -> Optional[str]:
    """Chi luu lai payload dung hop dong v2 (dict, response_version 2, co request_id + blocks) de tra cho luot dup;
    payload khac (raw tu nhanh cu) khong luu -> luot dup chay that, khong phat lai thu FE ve khong duoc."""
    try:
        txt = body.decode("utf-8")
        d = json.loads(txt)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(d, dict) and d.get("response_version") == 2 and d.get("request_id") \
            and isinstance(d.get("blocks"), list):
        return txt
    return None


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
                         chay: Callable[[], Awaitable[Any]], request_id: Optional[str] = None,
                         ngu_canh: str = ""):
    """Chay `chay()` (tra JSONResponse / dict) toi da mot lan cho moi (sid, user, cau, ngu_canh) trong cua so dup.
    `ngu_canh` = van_tay_ngu_canh(...) cua request; bo trong thi chi gop khi moi truong khac cung trong."""
    if not isinstance(sid, str) or not sid or not isinstance(cau, str) or not cau.strip():
        return await chay()
    r = _redis()
    if r is None:
        return await chay()
    khoa = khoa_dup(sid, user_id, cau, ngu_canh)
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
        luu = _payload_v2(resp.body) if (status < 400 and isinstance(resp, JSONResponse)) else None
        if luu is not None:
            try:
                await r.set(kq, luu, ex=TTL_KET_QUA)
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
