"""Lich su chat theo nguoi dung cho frontend.

Hai phan:
  1. record_exchange(): sau moi /analyze, luu NGUYEN VAN phan hoi (blocks) vao
     tin nhan assistant cua luot do. Truoc day cau tra loi du lieu chi luu chuoi
     "Retrieved N records" -> khong the hien thi lai lich su. Mot so nhanh (lenh
     an/hien cot) con khong luu gi -> bo sung luon ca cau hoi lan cau tra loi.
  2. API /history/*: danh sach cuoc tro chuyen cua mot user, chi tiet tung cuoc,
     xoa cuoc tro chuyen.
  3. POST /feedback (B56a): phieu up/down + ly do cho mot cau tra loi. Phieu
     KHONG bi xoa cung cuoc tro chuyen — la nguon de Sun tu ra va cai tien.

Phan quyen: bat buoc API key (nhu /analyze) VA user_id phai trung voi chu cuoc
tro chuyen. user_id do client gui len -> an toan that su chi khi MES goi qua
backend cua MES (xem tai lieu FE, muc Bao mat).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request
from sqlalchemy import and_, func, or_, select
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)
router = APIRouter()

_TITLE_LEN = 80
_LY_DO_MAX = 500
# Mot cau cho ca "khong co" lan "cua nguoi khac": khong de do request_id cua nguoi khac.
_FEEDBACK_404 = "Khong tim thay cau tra loi."
# B65-2: khoa noi bo trong response_json (ket qua kiem so) — /history bo truoc khi tra FE
KHOA_KIEM_SO = "kiem_so"
# GS E435 hotfix: the MES FE renders a reopened assistant message with the same renderer as a live /analyze
# answer, so /history returns each assistant message's "response" with the same top-level keys /analyze returned
# for that turn. FULL_PAYLOAD_KEY marks a message stored with every top-level payload key (from this hotfix on);
# INTERNAL_KEYS never reach the FE.
FULL_PAYLOAD_KEY = "_full_payload"
INTERNAL_KEYS = (KHOA_KIEM_SO, "turn_record", FULL_PAYLOAD_KEY)
# Frame for messages stored before the hotfix (only response_version / request_id / blocks / usage kept): the keys
# of a /analyze data answer, values not stored come back empty. chat_text / user_input / session_id / locale /
# request_id are filled from the message and its conversation in _analyze_shape.
LEGACY_FRAME = {
    "response_version": 2, "request_id": None, "session_id": "", "locale": "", "user_input": "", "chat_text": "",
    "blocks": [], "usage": None, "intent": {}, "decision": {}, "planner_result": {"data": [], "count": 0},
    "insights": {}, "data_warnings": [], "chat_backend": {},
}


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return (dt.isoformat(timespec="seconds") + "Z") if dt else None


def _assistant_text(payload: Dict[str, Any]) -> str:
    text = str(payload.get("chat_text") or "").strip()
    if text:
        return text
    for b in payload.get("blocks") or []:
        if b.get("type") == "clarify":
            return str(b.get("question") or "")
        if b.get("type") == "notice":
            return str(b.get("message") or "")
        if b.get("type") == "ui_command":
            cmd = b.get("command") or {}
            return "[Lệnh giao diện: %s %s]" % (cmd.get("type"), cmd.get("column") or "")
    return ""


def _blocks_hien_thi(content: Any, response_json: Any, locale: Any) -> list:
    """Blocks FE thay khi mo lai mot tin assistant — MOT nguon cho /history/conversations/{sid} (messages) va
    /history/conversations (last_message_preview). Qua response_blocks.bao_dam_co_chu, cung luat voi luc tra loi:
    tin luu truoc bat bien (chi clarify / notice) duoc them khoi text (content = chat_text luc do); tin ui_command cu
    (content = nhan noi bo "[Lenh giao dien: ...]") ra mo ta lenh theo locale; tin loi luu truoc B106 sua (blocks [] /
    khoi text rong, content rong) ra notice internal_error + cau co dinh. Tin cu khong luu blocks: chi con chu."""
    from app.response_blocks import bao_dam_co_chu

    resp = response_json if isinstance(response_json, dict) else None
    if resp and resp.get("blocks"):
        return bao_dam_co_chu(resp["blocks"], content, locale)
    return bao_dam_co_chu([{"type": "text", "format": "markdown", "content": content or ""}], "", locale)


def _chu_hien_thi(content: Any, response_json: Any, locale: Any) -> str:
    """Phan chu FE thay cua mot tin assistant (cac khoi text cua _blocks_hien_thi)."""
    return "\n\n".join(str(b.get("content") or "").strip() for b in _blocks_hien_thi(content, response_json, locale)
                       if b.get("type") == "text" and str(b.get("content") or "").strip())


def _turn_locale(response_json: Any, question: Any, conv_locale: Any) -> str:
    """GS E452: the language of ONE turn, not of the conversation. A conversation opened in English keeps
    conv.locale "en" while a later Vietnamese question was answered in Vietnamese, so its reopened table took
    English labels. The locale stored with the turn (B112) wins; a message stored without it gets the locale
    /analyze computed for that question (locale_detect.effective_locale, same call as when answering, with the
    conversation locale as the previous turn's)."""
    from app.ai import khung_tra_loi as ktl
    from app.locale_detect import effective_locale

    resp = response_json if isinstance(response_json, dict) else {}
    stored = str(resp.get("locale") or "").strip()
    if stored:  # BAI 56 H1: the one locale normaliser decides, no local comparison
        return ktl.MA_NGON_NGU[ktl.ngon_ngu(stored)]
    conv_loc = str(conv_locale or "").strip().lower() or None
    return effective_locale(str(question or ""), conv_loc or "vi", conv_loc)


def _analyze_shape(m: Any, conv: Any, question: str) -> Dict[str, Any]:
    """GS E435: the "response" of one assistant message in /history, with the top-level keys /analyze returned.

    Stored with the full payload (FULL_PAYLOAD_KEY) -> those keys, internal ones (kiem_so, turn_record) dropped.
    Stored before (blocks / usage only, or nothing) -> LEGACY_FRAME with what the message still holds: chat_text
    = the text its display blocks show, user_input from the question before it, session / locale from the conversation; the
    rest stays empty. blocks always go through _blocks_hien_thi (same display rule as when answering)."""
    resp = m.response_json if isinstance(m.response_json, dict) else None
    locale = _turn_locale(resp, question, conv.locale)
    if resp and resp.get(FULL_PAYLOAD_KEY):
        out = {k: v for k, v in resp.items() if k not in INTERNAL_KEYS}
    else:
        out = json.loads(json.dumps(LEGACY_FRAME))
        out.update({k: v for k, v in (resp or {}).items() if k in LEGACY_FRAME and v is not None})
        out.update({"user_input": question or "", "session_id": conv.session_id, "locale": locale,
                    "request_id": m.request_id})
    out["blocks"] = _blocks_hien_thi(m.content, m.response_json, locale)
    if not (resp and resp.get(FULL_PAYLOAD_KEY)):
        # chat_text = the text the blocks show, not the raw message text: an old ui_command message stored an
        # internal label as its text (B106 P3), the blocks already describe the command in the user's language.
        out["chat_text"] = "\n\n".join(b.get("content") or "" for b in out["blocks"]
                                       if isinstance(b, dict) and b.get("type") == "text" and b.get("content"))
    return out


def _loc_luot(request_id: Optional[str], started_at: datetime):
    """B68b: tin cua MOT luot hoi. Co request_id -> chon theo request_id (+ tin cu khong co request_id va moi hon
    started_at, de khong mat tin luu bang duong khong co contextvar). Khong co -> theo gio nhu truoc.
    Chon theo gio don thuan thi hai luot song song cung sid ghi de len tin nhau."""
    from app.models.conversation import Message

    if not request_id:
        return Message.created_at >= started_at
    return or_(Message.request_id == request_id,
               and_(Message.request_id.is_(None), Message.created_at >= started_at))


async def record_exchange(*, session_id: str, user_id: Optional[str], factory_code: Optional[str],
                          locale: str, question: str, payload: Dict[str, Any],
                          started_at: datetime, request_id: Optional[str],
                          kiem_so: Optional[Dict[str, Any]] = None,
                          turn_record: Optional[Dict[str, Any]] = None) -> None:
    """Gan phan hoi day du vao tin nhan cua luot hoi nay (tao moi neu nhanh xu ly chua luu).

    kiem_so (B65-2 tang 7): ket qua kiem so — luu cung cot response_json (khong them bang / cot) de ra soat doc lai;
    /history bo khoa nay truoc khi tra FE."""
    from app.models.conversation import Conversation, Message
    from app.models.database import get_db_session

    if not session_id:
        return
    # GS E435: keep every top-level key of the payload (planner_result rows included: the MES FE may draw its
    # table from them) so /history can return the same shape as /analyze.
    stored = {k: v for k, v in payload.items() if k not in INTERNAL_KEYS}
    # B112: /analyze sets payload["locale"] = this turn's locale right after this call -> store the same value.
    stored["locale"] = locale
    stored["blocks"] = payload.get("blocks") or []
    if "request_id" in payload or request_id:
        stored["request_id"] = request_id
    stored[FULL_PAYLOAD_KEY] = True
    if isinstance(kiem_so, dict):
        stored[KHOA_KIEM_SO] = kiem_so
    if isinstance(turn_record, dict):
        # 1B.4: what this turn answered (no data values); the next turn's selector window reads it
        stored["turn_record"] = turn_record
    try:
        async with get_db_session() as db:
            if db is None:
                return
            conv = (await db.execute(
                select(Conversation).where(Conversation.session_id == session_id)
            )).scalars().first()
            if conv is None:
                conv = Conversation(session_id=session_id, user_id=user_id,
                                    factory_code=factory_code, locale=locale or "vi")
                db.add(conv)
                await db.flush()
            elif conv.user_id != user_id:
                # B68: phien cua nguoi khac (hoac chua co chu) -> khong ghi chen vao; truoc day nguoi gui
                # sau con "chiem" duoc phien chua co chu va doc lai lich su cua nguoi truoc.
                logger.info("Bo qua luu lich su: phien khong thuoc nguoi hoi")
                return
            conv.updated_at = datetime.utcnow()

            recent = list((await db.execute(
                select(Message).where(Message.conversation_id == conv.id, _loc_luot(request_id, started_at))
                .order_by(Message.id.asc())
            )).scalars().all())
            if not any(m.role == "user" for m in recent):
                db.add(Message(conversation_id=conv.id, role="user", content=question or "",
                               request_id=request_id, created_at=started_at))
            else:
                for m in recent:
                    if m.role == "user" and not m.request_id:
                        m.request_id = request_id
            assistants = [m for m in recent if m.role == "assistant"]
            text = _assistant_text(payload)
            if assistants:
                last = assistants[-1]
                last.content = text or last.content
                last.response_json = stored
                last.request_id = request_id
                if text and _chan_da_sua(kiem_so):
                    # B65-2c: nhanh xu ly da save_message cau LLM goc (con so la) TRUOC khi chan chay; luot co
                    # nhieu tin assistant thi cac tin truoc van giu cau goc -> doi het sang cau da chan
                    for m in assistants[:-1]:
                        m.content = text
            else:
                db.add(Message(conversation_id=conv.id, role="assistant", content=text,
                               response_json=stored, request_id=request_id))
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # lich su hong KHONG duoc lam hong cau tra loi
        logger.warning("Khong luu duoc lich su chat (%s): %s", session_id, type(e).__name__)
        if _chan_da_sua(kiem_so):
            await _thay_cau_da_chan(session_id, user_id, started_at, _assistant_text(payload), request_id)


# B65-2c: hanh dong cua chan_so co doi chat_text (cau goc co so la). "giu" / "chi_log" / "bo_qua" / gia tri la ->
# khong chac cau goc sai -> giu hanh vi cu (chi tin assistant cuoi nhan chat_text).
_CHAN_DA_SUA = ("viet_lai", "cau_mau", "cau_co_dinh")


def _chan_da_sua(kiem_so: Any) -> bool:
    chan = kiem_so.get("chan") if isinstance(kiem_so, dict) else None
    hd = chan.get("hanh_dong") if isinstance(chan, dict) else None
    return isinstance(hd, str) and hd in _CHAN_DA_SUA


async def _thay_cau_da_chan(session_id: str, user_id: Optional[str], started_at: datetime, text: str,
                            request_id: Optional[str] = None) -> None:
    """B65-2c: lan ghi day du hong (rollback) thi tin assistant cua luot con cau LLM goc do save_message ghi truoc
    -> thu MOT lan nua chi doi content (khong response_json / khong them dong). Hong nua thi chiu, chi log."""
    from app.models.conversation import Conversation, Message
    from app.models.database import get_db_session

    if not session_id or not text:
        return
    try:
        async with get_db_session() as db:
            if db is None:
                return
            conv = (await db.execute(
                select(Conversation).where(Conversation.session_id == session_id)
            )).scalars().first()
            if conv is None or conv.user_id != user_id:
                return
            for m in (await db.execute(
                select(Message).where(Message.conversation_id == conv.id, _loc_luot(request_id, started_at))
                .order_by(Message.id.asc())
            )).scalars().all():
                if m.role == "assistant":
                    m.content = text
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001
        logger.warning("Khong thay duoc cau da chan vao lich su (%s): %s", session_id, type(e).__name__)


async def _phien_redis_hop_le(session_id: str, user_id: Optional[str], db_bat: bool) -> bool:
    """B68 (tester T6): sid khong co cuoc trong DB (hoac DB tat). Redis co ghi chu -> so CHINH XAC.
    Khong ghi chu: DB bat ma van con bang tam / ngu canh theo sid (cuoc da xoa, ban ghi cu truoc B68) -> khong ro
    chu -> False; DB tat -> True (giu hanh vi cu, khong co nguon chu nao khac); khong co gi -> True.
    Redis loi -> False. Khong xoa du lieu cua ai: chi khong cho dung lai sid."""
    try:
        from app.cache.redis_cache import cache as _rc

        chu = await _rc.get_chu_phien(session_id)
        if chu is not None:
            return chu.get("u") == user_id
        if not db_bat:
            return True
        if await _rc.co_last_result(session_id):  # B111: chi su ton tai, khong doc du lieu MES
            return False
        if await _rc.get_session_context(session_id):
            return False
        # B68b: sid thuc su moi -> GIANH chu nguyen tu. Truoc day chu chi ghi muon (cuoi luot) nen hai nguoi
        # cung sid moi cung luc deu lot qua; gio nguoi thua doc lai chu va so sanh.
        if await _rc.gianh_chu_phien(session_id, user_id):
            return True
        chu = await _rc.get_chu_phien(session_id)
        return chu is not None and chu.get("u") == user_id
    except Exception as e:
        logger.warning("Khong kiem duoc chu phien trong Redis (%s) -> coi nhu phien moi", type(e).__name__)
        return False


async def phien_hop_le(session_id: Any, user_id: Optional[str]) -> bool:
    """B68: nguoi hoi co duoc dung tiep session_id nay khong (doc ngu canh / last_result / ghi lich su).

    So khop CHINH XAC nhu owned_conversation (khong tu strip / ha chu — userId da qua _ctx_user_id):
      - conv.user_id == user_id (ke ca hai deu None: hoi an danh tiep phien an danh) -> True;
      - co cuoc ma chu khac (chu khac, phien chua co chu ma nguoi hoi co userId, "" vs None) -> False;
      - chua co cuoc mang sid nay, hoac DB tat -> xet du lieu Redis cua sid (_phien_redis_hop_le): cuoc da xoa
        ma bang tam con thi DB khong biet chu, phai so chu ghi kem trong Redis.
    sid khong phai chuoi / rong -> False. Loi DB -> False: khong chac thi coi nhu phien moi, khong lo du lieu."""
    from app.models.conversation import Conversation
    from app.models.database import get_db_session

    if not isinstance(session_id, str) or not session_id:
        return False
    try:
        async with get_db_session() as db:
            conv = None
            db_bat = db is not None
            if db_bat:
                conv = (await db.execute(
                    select(Conversation).where(Conversation.session_id == session_id))).scalars().first()
            if conv is not None:
                return conv.user_id == user_id
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:
        logger.warning("Khong kiem duoc chu phien (%s) -> coi nhu phien moi", type(e).__name__)
        return False
    return await _phien_redis_hop_le(session_id, user_id, db_bat)


async def owned_conversation(db, session_id: str, user_id: Optional[str]):
    """Cuoc tro chuyen cua session_id NEU user_id la chu; khong thi 404.

    Mot luat chung cho /history/* va /export (B54s): khong phan biet "khong ton tai" va
    "cua nguoi khac" de khong do duoc ma phien; cuoc chua gan chu (hoi khong kem userId)
    thi khong ai mo duoc."""
    from app.models.conversation import Conversation

    conv = (await db.execute(
        select(Conversation).where(Conversation.session_id == session_id))).scalars().first()
    if conv is None or not conv.user_id or not user_id or conv.user_id != user_id:
        raise HTTPException(404, "Khong tim thay cuoc tro chuyen.")
    return conv


def _require_key(authorization: Optional[str]) -> None:
    from app.security import require_bearer

    require_bearer(authorization)


async def _votes_for(db, user_id: str, request_ids) -> Dict[str, str]:
    from app.models.conversation import MessageFeedback

    ids = sorted(set(request_ids))
    if not ids:
        return {}
    rows = (await db.execute(
        select(MessageFeedback.request_id, MessageFeedback.vote)
        .where(MessageFeedback.user_id == user_id, MessageFeedback.request_id.in_(ids)))).all()
    return {r: v for r, v in rows}


def _chuoi(payload: Dict[str, Any], ten: str, max_len: int, bat_buoc: bool) -> Optional[str]:
    v = payload.get(ten)
    if v is None:
        if bat_buoc:
            raise HTTPException(422, "Thieu %s." % ten)
        return None
    if not isinstance(v, str):
        raise HTTPException(422, "%s phai la chuoi." % ten)
    # Postgres tu choi NUL va chuoi khong ma hoa UTF-8 duoc (surrogate le) -> 500 neu de lot xuong DB
    if "\x00" in v:
        raise HTTPException(422, "%s khong duoc chua ky tu NUL." % ten)
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        raise HTTPException(422, "%s khong phai UTF-8 hop le." % ten)
    if ten == "ly_do":
        v = v.strip()
    if len(v) > max_len:
        raise HTTPException(422, "%s toi da %d ky tu." % (ten, max_len))
    if bat_buoc and not v:
        raise HTTPException(422, "Thieu %s." % ten)
    return v or None


@router.post("/feedback")
async def post_feedback(request: Request, authorization: Optional[str] = Header(None)):
    """Nguoi dung bam up/down (kem ly do tuy chon) cho mot cau tra loi cua chinh ho.

    Tu doc body thay vi model Pydantic: loi 422 mac dinh cua FastAPI chep lai dau vao,
    dau vao co surrogate le thi chinh trang loi do vo (500). Kiem key TRUOC khi doc body.
    """
    _require_key(authorization)
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.models.conversation import Conversation, Message, MessageFeedback
    from app.models.database import get_db_session

    try:
        payload = json.loads(await request.body())
    except (ValueError, RecursionError):  # JSON hong, byte khong phai UTF-8, long qua sau
        raise HTTPException(422, "Body phai la JSON.")
    if not isinstance(payload, dict):
        raise HTTPException(422, "Body phai la doi tuong JSON.")
    user_id = _chuoi(payload, "user_id", 100, True)
    request_id = _chuoi(payload, "request_id", 40, True)
    vote = payload.get("vote")
    if vote not in ("up", "down"):
        raise HTTPException(422, "vote chi nhan up hoac down.")
    ly_do = _chuoi(payload, "ly_do", _LY_DO_MAX, False)

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        conv = (await db.execute(
            select(Conversation.factory_code)
            .join(Message, Message.conversation_id == Conversation.id)
            .where(Message.request_id == request_id, Message.role == "assistant",
                   Conversation.user_id == user_id)
            .limit(1))).first()
        if conv is None:
            raise HTTPException(404, _FEEDBACK_404)
        now = datetime.utcnow()
        stmt = pg_insert(MessageFeedback).values(
            request_id=request_id, user_id=user_id, vote=vote, ly_do=ly_do,
            factory_code=conv[0], created_at=now, updated_at=now)
        # Upsert nguyen tu: hai lan bam gan nhau (2 tab, mang cham) khong sinh 2 dong hay loi trung khoa
        stmt = stmt.on_conflict_do_update(
            constraint="uq_message_feedback_request_user",
            set_={"vote": stmt.excluded.vote, "ly_do": stmt.excluded.ly_do,
                  "updated_at": stmt.excluded.updated_at})
        await db.execute(stmt)
    return {"ok": True, "request_id": request_id, "vote": vote}


@router.get("/history/conversations")
async def list_conversations(
    user_id: str = Query(..., description="Email nguoi dung (trung context.userId)"),
    limit: int = 30,
    offset: int = 0,
    factory: Optional[str] = None,
    authorization: Optional[str] = Header(None),
):
    _require_key(authorization)
    from app.models.conversation import Conversation, Message
    from app.models.database import get_db_session

    limit = max(1, min(int(limit), 100))
    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        q = select(Conversation).where(Conversation.user_id == user_id)
        cq = select(func.count(Conversation.id)).where(Conversation.user_id == user_id)
        if factory:
            q = q.where(Conversation.factory_code == factory)
            cq = cq.where(Conversation.factory_code == factory)
        convs = list((await db.execute(
            q.order_by(Conversation.updated_at.desc()).limit(limit).offset(max(0, int(offset)))
        )).scalars().all())
        total = int((await db.execute(cq)).scalar() or 0)
        items = []
        for cv in convs:
            first_user = (await db.execute(
                select(Message.content).where(Message.conversation_id == cv.id, Message.role == "user")
                .order_by(Message.id.asc()).limit(1))).scalar()
            last_msg = (await db.execute(
                select(Message.content, Message.role, Message.response_json).where(Message.conversation_id == cv.id)
                .order_by(Message.id.desc()).limit(1))).first()
            # GS E452: the preview takes the locale of the last turn, as the reopened message does
            last_question = (await db.execute(
                select(Message.content).where(Message.conversation_id == cv.id, Message.role == "user")
                .order_by(Message.id.desc()).limit(1))).scalar()
            count = int((await db.execute(
                select(func.count(Message.id)).where(Message.conversation_id == cv.id))).scalar() or 0)
            if count == 0:
                continue
            title = (first_user or "").strip().replace("\n", " ")
            items.append({
                "session_id": cv.session_id,
                "title": (title[:_TITLE_LEN] + "…") if len(title) > _TITLE_LEN else title,
                "factory_code": cv.factory_code,
                "created_at": _iso(cv.created_at),
                "updated_at": _iso(cv.updated_at),
                "message_count": count,
                # B106 sua 2: tin assistant -> chu FE thay (khoi text / mo ta lenh theo locale), khong phai
                # Message.content (co the la nhan noi bo cua ui_command; _assistant_text giu nguyen cho ngu canh).
                "last_message_preview": (((_chu_hien_thi(last_msg[0], last_msg[2],
                                                         _turn_locale(last_msg[2], last_question, cv.locale))
                                           if last_msg[1] == "assistant" else last_msg[0]) or "")[:120]
                                         if last_msg else ""),
            })
    return {"user_id": user_id, "total": total, "limit": limit, "offset": offset, "items": items}


@router.get("/history/conversations/{session_id}")
async def get_conversation(
    session_id: str,
    user_id: str = Query(...),
    authorization: Optional[str] = Header(None),
):
    _require_key(authorization)
    from app.models.conversation import Conversation, Message
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        conv = await owned_conversation(db, session_id, user_id)
        msgs = list((await db.execute(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.asc())
        )).scalars().all())
        votes = await _votes_for(db, user_id, [m.request_id for m in msgs
                                               if m.role == "assistant" and m.request_id])
    out = []
    question = ""
    for m in msgs:
        item = {"id": m.id, "role": m.role, "created_at": _iso(m.created_at), "request_id": m.request_id}
        if m.role == "user":
            item["content"] = m.content
            question = m.content or ""
        else:
            # FE to sang nut da bam khi mo lai lich su
            item["feedback"] = votes.get(m.request_id) if m.request_id else None
            shape = _analyze_shape(m, conv, question)
            # GS E437: the MES FE reads a reopened message like a live /analyze payload, i.e. the /analyze keys at
            # the message level; "response" keeps the same keys for readers of the earlier shape. Message metadata
            # (id / role / created_at / feedback) is not an /analyze key; request_id is the same value in both.
            for k, v in shape.items():
                if k not in ("id", "role", "created_at", "feedback", "response"):
                    item[k] = v
            item["response"] = shape
        out.append(item)
    return {"session_id": conv.session_id, "factory_code": conv.factory_code,
            "created_at": _iso(conv.created_at), "updated_at": _iso(conv.updated_at), "messages": out}


@router.delete("/history/conversations/{session_id}")
async def delete_conversation(
    session_id: str,
    user_id: str = Query(...),
    authorization: Optional[str] = Header(None),
):
    """Xoa cuoc tro chuyen khoi lich su. Nhat ky tinh phi (request_log, llm_usage) VAN GIU."""
    _require_key(authorization)
    from app.models.conversation import Conversation
    from app.models.database import get_db_session

    async with get_db_session() as db:
        if db is None:
            raise HTTPException(503, "Database dang tat.")
        conv = await owned_conversation(db, session_id, user_id)
        # Xoa bang cau lenh truc tiep: db.delete(conv) trong che do async se co nap
        # luoi messages/context de cascade va loi MissingGreenlet.
        from sqlalchemy import delete as _delete
        from app.models.conversation import Message, SessionContext
        await db.execute(_delete(Message).where(Message.conversation_id == conv.id))
        await db.execute(_delete(SessionContext).where(SessionContext.conversation_id == conv.id))
        await db.execute(_delete(Conversation).where(Conversation.id == conv.id))
    # Don ca ngu canh va bang ket qua tam trong Redis: xoa lich su ma file CSV cu
    # van tai duoc qua /export thi khong goi la xoa.
    try:
        from app.cache.redis_cache import cache as _rc
        await _rc.xoa_phien(session_id)
    except Exception:
        pass
    return {"ok": True, "session_id": session_id}


# ------------------------------------------------------------------------------------------- B55a: ho so ca nhan
def _ho_so_ra(user_id: str, hs: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    hs = hs or {}
    return {"user_id": user_id, "factory_code": hs.get("factory_code"), "line_code": hs.get("line_code"),
            "model_code": hs.get("model_code"),
            "updated_at": _iso(hs["updated_at"]) if hs.get("updated_at") else None}


def _user_id_query(user_id: Any) -> str:
    # Cung luat body /feedback cho tham so query (NUL, surrogate, > 100 ky tu -> 422)
    return _chuoi({"user_id": user_id}, "user_id", 100, True)


@router.get("/profile")
async def get_profile(user_id: str = Query(...), authorization: Optional[str] = Header(None)):
    """Ho so ca nhan cua CHINH user_id gui len (chua khai -> cac truong null)."""
    _require_key(authorization)
    from app import ca_nhan

    uid = _user_id_query(user_id)
    ok, hs = await ca_nhan.doc(uid)
    if not ok:
        raise HTTPException(503, "Database dang tat.")
    return _ho_so_ra(uid, hs)


@router.put("/profile")
async def put_profile(request: Request, authorization: Optional[str] = Header(None)):
    """Dat / xoa tung truong ho so. Truong vang mat = giu nguyen, null = xoa. Ma line/model kiem nhu cau khai trong
    chat (ten_goi.yaml dung nha may cua ho so). Doi nha may -> bo line/model cu khong gui kem."""
    _require_key(authorization)
    from app import ca_nhan

    try:
        payload = json.loads(await request.body())
    except (ValueError, RecursionError):
        raise HTTPException(422, "Body phai la JSON.")
    if not isinstance(payload, dict):
        raise HTTPException(422, "Body phai la doi tuong JSON.")
    uid = _chuoi(payload, "user_id", 100, True)
    truong = {"factory": "factory_code", "line": "line_code", "model": "model_code"}
    gui = {loai: _chuoi(payload, cot, 60, False) for loai, cot in truong.items() if cot in payload}
    if not gui:
        raise HTTPException(422, "Can it nhat mot truong: factory_code, line_code, model_code.")
    ok, cu = await ca_nhan.doc(uid)
    if not ok:
        raise HTTPException(503, "Database dang tat.")
    hs = {c: (cu or {}).get(c) for c in truong.values()}
    if "factory" in gui:
        fc = (gui["factory"] or "").strip().upper() or None
        if fc and not ca_nhan._la_nha_may(fc):
            raise HTTPException(422, "factory_code khong phai nha may Sun doc duoc.")
        hs, _ = ca_nhan.gop_ho_so(hs, "factory", fc, None)
    for loai in ("line", "model"):
        if loai not in gui:
            continue
        v = (gui[loai] or "").strip()
        if not v:
            hs, _ = ca_nhan.gop_ho_so(hs, loai, None, None)
            continue
        r = ca_nhan.kiem_ma(loai, v, hs.get("factory_code"))
        if r.get("mo_ho"):
            raise HTTPException(422, "%s ung voi nhieu ma: %s." % (truong[loai], ", ".join(m for m, _ in r["mo_ho"])))
        if r.get("nhieu_nha_may"):
            raise HTTPException(422, "%s co o nhieu nha may: gui kem factory_code." % truong[loai])
        if not r.get("ma"):
            raise HTTPException(422, "%s khong co trong danh muc ten goi cua nha may." % truong[loai])
        hs, _ = ca_nhan.gop_ho_so(hs, loai, r["ma"], r["factory"])
    if not await ca_nhan.ghi(uid, hs):
        raise HTTPException(503, "Database dang tat.")
    ok, moi = await ca_nhan.doc(uid)
    return _ho_so_ra(uid, moi if ok else hs)


@router.delete("/profile")
async def delete_profile(user_id: str = Query(...), authorization: Optional[str] = Header(None)):
    _require_key(authorization)
    from app import ca_nhan

    uid = _user_id_query(user_id)
    if not await ca_nhan.xoa(uid):
        raise HTTPException(503, "Database dang tat.")
    return {"ok": True, "user_id": uid}
