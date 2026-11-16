import os
"""
Context manager for maintaining conversation context across messages.
"""
import logging
from typing import Optional, Dict, Any, List
from datetime import date, datetime, timezone
from app.dw import gio_vn  # B64-2: the one VN clock source (bay_gio / hom_nay / VN)
from app.models.database import get_db_session
from app.models.conversation import Conversation, Message, SessionContext
from app.cache.redis_cache import cache
from sqlalchemy import select
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)



# Qua so gio nay khong hoi gi -> cau tiep theo la cau hoi MOI (chi giu nha may).
CONTEXT_STALE_HOURS = float(os.getenv("CONTEXT_STALE_HOURS", "8"))
_FACTORY_KEYS = ("factory_code", "factory_codes")
# B65-3b (H53): nguong anh dat song het hoi thoai (hoac den khi "bo nguong"), khong mat theo ngu canh cu 8 gio
_GIU_KHI_CU = _FACTORY_KEYS + ("nguong_gia_dinh",)
# MUSE-B108: keys that live only in the session-context cache (no DB column).
# An update that rebuilds the cache from the DB row must carry them over, or the
# previous question (and the pending supplement) would vanish on the next turn
# that saves ordinary context — exactly the turn after the one that stored them.
# last_frame has no DB column either: it is the multi-metric path's own full
# frame of its last turn. last_scope_frame (1B-G6b-v3, renamed from the v2 use
# of last_frame) has none either: the inheritable part of the last data turn's
# validated frame lives in the session cache like the keys above. The two keys
# are separate on purpose: an ordinary data turn rewrites last_scope_frame
# only, so it can never clobber the multi-metric frame (which carries
# thoi_gian; the slim scope frame does not).
_CACHE_ONLY_KEYS = ("previous_question", "cho_bo_sung", "last_frame", "last_scope_frame", "data_topic")


def _ngay_vn(ts: Any) -> Optional[date]:
    """VN calendar date of a timestamp stored UTC-naive
    or tz-aware; None when unreadable. The VN offset comes from gio_vn.VN
    (the one clock source), never a local +07. Shared by _drop_if_stale and
    recent_turns so both use one day boundary."""
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "")) if isinstance(ts, str) else ts
    except ValueError:
        return None
    if not isinstance(dt, datetime):
        return None
    return (dt.astimezone(gio_vn.VN) if dt.tzinfo is not None
            else dt.replace(tzinfo=timezone.utc).astimezone(gio_vn.VN)).date()


def bo_sung_nha_may_phien(ctx: Dict[str, Any], factory_code: Any) -> Dict[str, Any]:
    """KHOAN-LUAT-0811 B2 (Q5 02/11): after the day drop, the first question
    of a new day has no factory in context; the session's own factory (the
    request's, already validated by the caller) fills it, so the turn answers
    instead of asking back. Never overwrites a factory already in context,
    and never fills when the session has none (A1 ask-back cases)."""
    if ctx is None:
        return {}
    if not ctx.get("factory_code") and factory_code:
        ctx["factory_code"] = factory_code
    return ctx


def _factory_codes(frame: Any) -> list:
    """Distinct factory codes of a validated frame, upper-cased, in order."""
    if not isinstance(frame, dict):
        return []
    codes = frame.get("nha_may")
    if not isinstance(codes, (list, tuple)):
        return []
    return list(dict.fromkeys(str(x).strip().upper() for x in codes if isinstance(x, str) and x.strip()))


def frame_has_factory_span(frame: Any) -> bool:
    """Whether a frame carries a non-empty factory span (nha_may_nguyen_van).

    The pre-CT1511 data-turn evidence: a non-empty span alone proves the
    turn named a factory, whatever the resolved codes look like. Pure."""
    if not isinstance(frame, dict):
        return False
    span = frame.get("nha_may_nguyen_van")
    if isinstance(span, str):
        return bool(span.strip())
    return bool(isinstance(span, (list, tuple)) and any(isinstance(x, str) and x.strip() for x in span))


def frame_has_factory_code(frame: Any) -> bool:
    """Whether a frame carries at least one resolved factory code.

    The pre-CT1511 validated-turn-frame evidence: the turn frame's codes
    exist exactly when the ticket named a factory the question confirms.
    Pure."""
    return bool(_factory_codes(frame))


def frame_names_factory(frame: Any) -> bool:
    """Whether a validated frame explicitly names exactly one factory.

    Explicit evidence is a non-empty factory span (frame
    nha_may_nguyen_van, a string or a list of strings, span-checked
    against the question by hieu_cau) resolving to exactly one distinct
    code in frame nha_may. No span, no code, or several codes -> False:
    an inherited or multi-factory scope never becomes the session's
    single factory from this turn alone. The caller supplies the value
    to save (the already-validated turn factory); this helper only
    answers whether the frame names one. Pure. The exactly-one-code
    condition applies only where this helper is called (the catalogue
    branch in app.py); data turns use frame_has_factory_span /
    frame_has_factory_code instead."""
    return frame_has_factory_span(frame) and len(_factory_codes(frame)) == 1


def _drop_if_stale(ctx: Dict[str, Any]) -> Dict[str, Any]:
    if not ctx or not ctx.get("updated_at") or CONTEXT_STALE_HOURS <= 0:
        return ctx or {}
    try:
        ts = datetime.fromisoformat(str(ctx["updated_at"]).replace("Z", ""))
    except ValueError:
        return ctx
    # KHOAN-LUAT-0811 B2 (Q5 02/11): context (factory, period, scope) inherits
    # only within the same VN calendar day. The first question of a new day
    # takes its factory from the session/question, never from yesterday's
    # conversation — even when the gap is under CONTEXT_STALE_HOURS (a 23:30
    # turn and a 01:00 turn are 1.5h apart but different days). updated_at is
    # stored UTC-naive (datetime.utcnow()); its VN day and today's VN day
    # both come from gio_vn (hom_nay follows the app clock). Only the user
    # threshold (nguong_gia_dinh, B65-3b) survives the day change.
    ngay_ts = _ngay_vn(ts)
    hom_nay = gio_vn.hom_nay()
    if ngay_ts is not None and ngay_ts != hom_nay:
        logger.info("Ngu canh sang ngay moi VN (%s -> %s) -> chi giu nguong", ngay_ts, hom_nay)
        return {k: ctx.get(k) for k in ("nguong_gia_dinh",) if ctx.get(k)}
    # KHOAN-NHOM-0811-V7 (S2 verdict 08/11 20:35): age from the same VN
    # clock as the day branch above (gio_vn.bay_gio), read back as UTC
    # naive like _ngay_vn reads stored timestamps — the raw machine
    # clock mixes two clocks whenever "now" does not come from it.
    _now_utc = gio_vn.bay_gio().astimezone(timezone.utc).replace(tzinfo=None)
    _ts_utc = ts.astimezone(timezone.utc).replace(tzinfo=None) if ts.tzinfo is not None else ts
    age_h = (_now_utc - _ts_utc).total_seconds() / 3600
    if age_h <= CONTEXT_STALE_HOURS:
        return ctx
    logger.info("Ngu canh da %.1f gio khong dung (> %s) -> chi giu nha may", age_h, CONTEXT_STALE_HOURS)
    return {k: ctx.get(k) for k in _GIU_KHI_CU if ctx.get(k)}

def _turn_frame() -> Any:
    """The validated frame of the turn being saved (set by tool_selector in this request context)."""
    try:
        from app.planner.tool_selector import khung_luot

        return khung_luot()
    except Exception:  # noqa: BLE001 - no frame reachable -> the turn simply has none
        return None


def slim_frame_for_inheritance(khung: Any) -> Dict[str, Any]:
    """The only part of a validated frame a follow-up turn may inherit (1B-G6b-v2): the scope
    values and the name/code display mode, with no verbatim question text. {} when the frame
    carries neither (or there is no frame)."""
    out: Dict[str, Any] = {}
    if not isinstance(khung, dict):
        return out
    scope: Dict[str, Any] = {}
    pham_vi = khung.get("pham_vi")
    if isinstance(pham_vi, dict):
        for key, entry in pham_vi.items():
            if isinstance(key, str) and isinstance(entry, dict):
                value = entry.get("gia_tri")
                if isinstance(value, str) and value.strip():
                    scope[key] = {"gia_tri": value}
    if scope:
        out["pham_vi"] = scope
    hien_thi = khung.get("hien_thi")
    if isinstance(hien_thi, dict):
        mode = hien_thi.get("ten_ma")
        if isinstance(mode, str) and mode.strip():
            out["hien_thi"] = {"ten_ma": mode}
    return out


def _copy_scope_frame(frame: Any) -> Dict[str, Any]:
    """A copy of a stored scope frame (both dict levels copied), or {} when frame
    is not a dict. Stored scope frames only ever hold pham_vi / hien_thi."""
    if not isinstance(frame, dict):
        return {}
    out: Dict[str, Any] = {}
    for key, value in frame.items():
        if isinstance(value, dict):
            out[key] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in value.items()}
        else:
            out[key] = value
    return out


def next_scope_frame(prev: Any, khung: Any, loai: str) -> Dict[str, Any]:
    """The scope frame to store after a turn, derived from the previously stored
    one (supervisor decision 06/11, BAO-CAO-M3): a display preference the user
    stated (hien_thi) is kept for the whole conversation until they state
    another one, while the filter scope (pham_vi) is only ever taken from a
    data turn's own validated frame (E30).

    - data: the scope part comes from this turn's frame (as
      slim_frame_for_inheritance); the display part comes from this turn's
      frame when it states one, otherwise it is kept from prev.
    - about_result: the scope part is kept from prev; the display part is
      updated when this turn states one.
    - chat / ask_back (and any other kind): prev is returned unchanged.

    Pure: neither prev nor khung is mutated. The grading harness calls this
    same function after every turn with the turn's kind, so the product and
    the measurement can no longer drift apart."""
    kind = str(loai or "").strip().lower()
    if kind == "data":
        out = slim_frame_for_inheritance(khung)
        if "hien_thi" not in out:
            prev_ht = prev.get("hien_thi") if isinstance(prev, dict) else None
            mode = prev_ht.get("ten_ma") if isinstance(prev_ht, dict) else None
            if isinstance(mode, str) and mode.strip():
                out["hien_thi"] = {"ten_ma": mode}
        return out
    if kind == "about_result":
        out = _copy_scope_frame(prev)
        stated = slim_frame_for_inheritance(khung).get("hien_thi")
        if stated:
            out["hien_thi"] = stated
        return out
    return _copy_scope_frame(prev)


def _line_codes_list(value: Any) -> List[Any]:
    """Line codes as a list (E713): the single place that normalises them.

    A bare string stored in the JSON column / cache is one line code,
    never its characters; a list/tuple is copied as a list; anything else
    (None, a number, a dict) is no line at all. Every context dict built
    in this module goes through this helper, so readers of the dict
    (hoi_sau_plan, _reason_about_table, _prev_turn_line_codes) can iterate
    it without splitting a string."""
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _copy_data_topic(topic: Any) -> Dict[str, Any]:
    """A copy of a stored data topic (dict and list values copied), or {} when
    topic is not a dict. Topics only hold plain JSON values."""
    if not isinstance(topic, dict):
        return {}
    out: Dict[str, Any] = {}
    for key, value in topic.items():
        if key == "line_codes":
            out[key] = _line_codes_list(value)
        elif isinstance(value, dict):
            out[key] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in value.items()}
        elif isinstance(value, list):
            out[key] = list(value)
        else:
            out[key] = value
    return out


# Scalar topic fields (named as the session-context keys they mirror). A data
# turn that leaves one empty keeps the previous topic's value (the turn
# inherited it); the object filters (pham_vi) follow the scope law instead:
# only ever from the data turn's own validated frame.
_TOPIC_SCALAR_KEYS = ("last_entity", "factory_code", "factory_codes", "last_time_from",
                      "last_time_to", "last_group_by", "line_codes", "model_codes",
                      "process_types", "last_metrics")


def _topic_objects(value: Any) -> List[Dict[str, Any]]:
    """The object phrases of a data topic: plain {nguyen_van, loai} dicts
    copied from the data turn's validated frame, at most 5 (the frame's own
    cap in hieu_cau). Anything else is dropped."""
    if not isinstance(value, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in value:
        if isinstance(item, dict) and str(item.get("nguyen_van") or "").strip() \
                and str(item.get("loai") or "").strip():
            out.append({"nguyen_van": str(item["nguyen_van"]), "loai": str(item["loai"])})
        if len(out) >= 5:
            break
    return out


def next_data_topic(prev: Any, turn: Any) -> Dict[str, Any]:
    """GS E117: the session's latest DATA topic, kept separately so a non-data
    turn (chat / danh_muc / gop_y) never overwrites it.

    turn is a plain dict {"loai": ..., "pham_vi": ..., <scalar topic fields>}.
    Only a genuine data turn (loai == "data") rebuilds the topic: pham_vi
    comes from this turn alone (a data turn stating no object filter clears
    the old one, so a topic switch never carries old filters), and a scalar
    field the turn leaves empty keeps the previous topic's value. Any other
    turn kind returns prev unchanged. Pure: neither prev nor turn is mutated.
    Like next_scope_frame, the grading harness can call this same function
    after every turn, so product and measurement cannot drift apart."""
    kind = str(turn.get("loai") or "").strip().lower() if isinstance(turn, dict) else ""
    if kind != "data":
        return _copy_data_topic(prev)
    old = _copy_data_topic(prev)
    out: Dict[str, Any] = {}
    for key in _TOPIC_SCALAR_KEYS:
        value = turn.get(key)
        if value is None or value == "" or value == []:
            value = old.get(key)
        if value is not None and value != "" and value != []:
            out[key] = _line_codes_list(value) if key == "line_codes" else (list(value) if isinstance(value, list) else value)
    pham_vi = turn.get("pham_vi")
    if isinstance(pham_vi, dict) and pham_vi:
        out["pham_vi"] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in pham_vi.items()}
    # The object phrases follow the same law as pham_vi: only ever from this
    # data turn's own validated frame. A data turn naming no object clears
    # the old ones, so the topic always describes the latest data turn.
    doi_tuong = _topic_objects(turn.get("doi_tuong"))
    if doi_tuong:
        out["doi_tuong"] = doi_tuong
    return out


def fill_from_data_topic(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """GS E117: fill the EMPTY topic cells of a session context from its stored
    latest data topic (data_topic). A value already in ctx always wins;
    this only restores what a non-data turn (or a cache rebuild) left blank.
    Whether the filled values are actually inherited is still decided by the
    existing follow-up mechanism (the LLM's follow-up reference flag and the
    frame validator), never by this fill. The topic is read from ctx itself,
    after _drop_if_stale has run, so a new VN day (which drops the topic with
    the rest of the context) fills nothing. Returns a new dict; ctx is not
    mutated."""
    if not isinstance(ctx, dict):
        return {}
    topic = ctx.get("data_topic")
    if not isinstance(topic, dict) or not topic:
        return dict(ctx)
    out = dict(ctx)
    for key in _TOPIC_SCALAR_KEYS:
        if not out.get(key) and topic.get(key):
            out[key] = _line_codes_list(topic[key]) if key == "line_codes" else (list(topic[key]) if isinstance(topic[key], list) else topic[key])
    pham_vi = topic.get("pham_vi")
    if isinstance(pham_vi, dict) and pham_vi:
        scope = out.get("last_scope_frame")
        scope = dict(scope) if isinstance(scope, dict) else {}
        if not scope.get("pham_vi"):
            scope["pham_vi"] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in pham_vi.items()}
            out["last_scope_frame"] = scope
    return out


def _number_checked(response_json: Any) -> bool:
    """True when the stored assistant answer went through the number gate.

    The gate record lives at response_json["kiem_so"]["chan"] and is only
    written when the gate actually ran (kiem_so.py adds "chan" only when the
    gate result is not None); "hanh_dong" names what the gate did. Anything
    unreadable or missing the gate action counts as unchecked: an unchecked
    number must never reach the LLM through chat history.
    """
    try:
        if isinstance(response_json, str):
            import json as _json
            response_json = _json.loads(response_json)
        if not isinstance(response_json, dict):
            return False
        kiem_so = response_json.get("kiem_so")
        if not isinstance(kiem_so, dict):
            return False
        chan = kiem_so.get("chan")
        return isinstance(chan, dict) and "hanh_dong" in chan
    except Exception:  # noqa: BLE001
        # Unreadable gate record: fail closed, the message counts as unchecked.
        return False



class ContextManager:
    """Manages conversation context and session state."""
    
    def __init__(self):
        self.use_db = True
        self.use_cache = True
    
    async def get_or_create_conversation(
        self, 
        session_id: str, 
        user_id: Optional[str] = None,
        factory_code: Optional[str] = None,
        locale: str = "vi"
    ) -> Optional[int]:
        """Get or create conversation record."""
        try:
            async with get_db_session() as db:
                if db is None:
                    return None
                
                # Try to find existing conversation
                result = await db.execute(
                    select(Conversation).where(Conversation.session_id == session_id)
                )
                conversation = result.scalar_one_or_none()
                
                if conversation:
                    # Update timestamp
                    conversation.updated_at = datetime.utcnow()
                    await db.commit()
                    return conversation.id
                
                # Create new conversation
                conversation = Conversation(
                    session_id=session_id,
                    user_id=user_id,
                    factory_code=factory_code,
                    locale=locale
                )
                db.add(conversation)
                await db.flush()
                
                # Create session context
                context = SessionContext(
                    conversation_id=conversation.id,
                    factory_code=factory_code
                )
                db.add(context)
                await db.commit()
                
                logger.info(f"Created new conversation: {conversation.id} for session: {session_id}")
                return conversation.id
                
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.error("Error creating conversation: %s", type(e).__name__)
            return None
    
    async def save_message(
        self,
        session_id: str,
        role: str,
        content: str,
        query_type: Optional[str] = None,
        entity: Optional[str] = None,
        execution_plan: Optional[dict] = None,
        result_rows: Optional[int] = None,
        latency_ms: Optional[int] = None,
        request_id: Optional[str] = None,
    ):
        """Save message to database."""
        if not request_id:
            # B68b: gan tin voi luot hoi (contextvar cua meter) de record_exchange chon DUNG tin cua luot,
            # khong chon theo gio — hai luot song song cung sid khong ghi de nhau. Khong co -> None (cu).
            try:
                from app.usage import meter as _meter
                request_id = (_meter.current_request() or {}).get("request_id")
            except Exception:
                request_id = None
        try:
            async with get_db_session() as db:
                if db is None:
                    return
                
                # Get conversation
                result = await db.execute(
                    select(Conversation).where(Conversation.session_id == session_id)
                )
                conversation = result.scalar_one_or_none()
                
                if not conversation:
                    logger.warning(f"Conversation not found for session: {session_id}")
                    return
                
                # Create message
                message = Message(
                    conversation_id=conversation.id,
                    role=role,
                    content=content,
                    query_type=query_type,
                    entity=entity,
                    execution_plan=execution_plan,
                    result_rows=result_rows,
                    latency_ms=latency_ms,
                    request_id=request_id,
                )
                db.add(message)
                await db.commit()
                
                logger.debug(f"Saved {role} message for session: {session_id}")
                
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.error("Error saving message: %s", type(e).__name__)
    
    async def recent_messages(self, session_id: str, user_id: Optional[str] = None, limit: int = 12,
                              exclude_request_id: Optional[str] = None) -> list:
        """B88: `limit` tin gan nhat cua phien (cu -> moi) dang [{"role", "content"}], bo tin cua luot dang chay
        (exclude_request_id). DB tat / loi -> [] (chat van chay, chi thieu ngu canh).
        E321-P1: assistant rows also carry number_checked (True when the stored answer went through the
        number gate); user rows carry no mark.

        Chi lay hoi thoai CUA user_id (khop chinh xac nhu history.phien_hop_le, ke ca an danh = None): session_id
        khong UNIQUE, hai nguoi tao cung sid gan nhu cung luc khong duoc tron lich su (tester B88)."""
        chu = Conversation.user_id.is_(None) if user_id is None else Conversation.user_id == user_id
        try:
            async with get_db_session() as db:
                if db is None:
                    return []
                q = (select(Message.role, Message.content, Message.request_id, Message.response_json)
                     .join(Conversation, Message.conversation_id == Conversation.id)
                     .where(Conversation.session_id == session_id, chu)
                     .order_by(Message.id.desc()).limit(int(limit) + 4))
                rows = (await db.execute(q)).all()
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.error("Error reading messages: %s", type(e).__name__)
            return []
        out = []
        for r in rows:
            if exclude_request_id and len(r) > 2 and r[2] == exclude_request_id:
                continue
            item = {"role": r[0], "content": r[1]}
            if r[0] == "assistant":
                # E321-P1: mark whether this answer went through the number gate.
                # User rows need no mark. Short rows (older fakes) carry no
                # response_json and count as unchecked.
                item["number_checked"] = _number_checked(r[3] if len(r) > 3 else None)
            out.append(item)
        return list(reversed(out[:int(limit)]))

    async def recent_turns(self, session_id: str, user_id: Optional[str] = None, limit: int = 3,
                           exclude_request_id: Optional[str] = None) -> list:
        """1B.3: the last `limit` turns of the session (oldest first) for the tool-selector window.

        Each turn is {"question": user text, "answer": {query_type, entity, execution_plan, result_rows}}.
        The answer text is never returned: the window describes what was answered, not the numbers.
        Same ownership rule as recent_messages. DB off / error -> [] (selector runs without a window)."""
        chu = Conversation.user_id.is_(None) if user_id is None else Conversation.user_id == user_id
        try:
            async with get_db_session() as db:
                if db is None:
                    return []
                q = (select(Message.role, Message.content, Message.request_id, Message.query_type,
                            Message.entity, Message.execution_plan, Message.result_rows, Message.response_json,
                            Message.created_at)
                     .join(Conversation, Message.conversation_id == Conversation.id)
                     .where(Conversation.session_id == session_id, chu)
                     .order_by(Message.id.desc()).limit(2 * int(limit) + 4))
                rows = (await db.execute(q)).all()
        except _ap_kb.LOI_KHAI_BAO:
            raise
        except Exception as e:
            logger.error("Error reading turns: %s", type(e).__name__)
            return []
        # KHOAN-NHOM-0811-V3 (bisect BIS1, NT09-B012): the window is NOT
        # filtered by the real VN today. The B2 attempt did that here and it
        # wiped the whole window whenever the conversation's own turns were
        # not dated today (a session resumed on another day, a replayed
        # conversation), so a bare follow-up ("ok, do it") lost the turn it
        # confirmed and was classified as chat. The new-day boundary is
        # enforced on the inherited context itself by _drop_if_stale (plus
        # bo_sung_nha_may_phien for the factory); the window only describes
        # what this session already discussed, in its own timeline.
        rows = [r for r in reversed(rows)
                if not (exclude_request_id and r[2] == exclude_request_id)]
        turns: list = []
        for r in rows:
            if r[0] == "user":
                turns.append({"question": r[1], "answer": None})
            elif r[0] == "assistant" and turns and turns[-1]["answer"] is None:
                rj = r[7] if isinstance(r[7], dict) else {}
                turns[-1]["answer"] = {"query_type": r[3], "entity": r[4], "execution_plan": r[5],
                                       "result_rows": r[6], "turn_record": rj.get("turn_record")}
        return turns[-int(limit):] if int(limit) > 0 else []

    async def get_context(self, session_id: str) -> Dict[str, Any]:
        """Get session context (from cache first, then DB).

        Ngu canh CU (lau khong hoi) chi giu nha may: nguoi dung mo lai phien sau
        3 tuan hoi "nha may co may line" tung bi ke thua chu de LOI va NGAY cu.
        """
        raw = await self._get_context_raw(session_id)
        if not (isinstance(raw.get("data_topic"), dict) and raw["data_topic"]):
            # KHOAN-B12-VET-V6: data_topic is cache-only, so a context rebuilt
            # from the DB row (cold read: TTL expiry, restart, one transient
            # cache miss — the rebuilt dict is then re-cached) comes back
            # without it, the follow-up fill had no topic, and that turn's own
            # save rewrote the topic without its objects for good. The topic
            # also lives under its own cache key (written by data turns only,
            # through update_context); restore it from there when the context
            # itself lacks one. This runs BEFORE _drop_if_stale, so the VN-day
            # and age rules still drop the topic exactly as before.
            try:
                _topic = await cache.get_data_topic(session_id)
            except Exception:  # noqa: BLE001 - no readable topic store -> as before, no topic
                _topic = None
            if isinstance(_topic, dict) and _topic:
                raw = dict(raw)
                raw["data_topic"] = _topic
        out = fill_from_data_topic(_drop_if_stale(raw))
        # E713: the cache-hit path returns the cached dict as built, and a
        # stale/old cache (or a topic fill) can still carry a bare string,
        # so the dict handed to readers is normalised here, last.
        if isinstance(out, dict) and "line_codes" in out:
            out = dict(out)
            out["line_codes"] = _line_codes_list(out.get("line_codes"))
        return out

    async def _get_context_raw(self, session_id: str) -> Dict[str, Any]:
        # Try cache first
        if self.use_cache:
            cached = await cache.get_session_context(session_id)
            if cached:
                logger.debug(f"Context cache HIT for session: {session_id}")
                return cached
        
        # Try database
        try:
            async with get_db_session() as db:
                if db is None:
                    return {}

                # Query SessionContext directly: lazy-loading conversation.context
                # raises greenlet_spawn errors under the async engine.
                result = await db.execute(
                    select(SessionContext)
                    .join(Conversation, SessionContext.conversation_id == Conversation.id)
                    .where(Conversation.session_id == session_id)
                )
                ctx = result.scalar_one_or_none()

                if not ctx:
                    return {}
                context_data = {
                    "factory_code": ctx.factory_code,
                    "factory_codes": ctx.factory_codes or [],
                    "last_time_from": ctx.last_time_from,
                    "last_time_to": ctx.last_time_to,
                    "last_entity": ctx.last_entity,
                    "last_metrics": ctx.last_metrics or [],
                    "last_group_by": ctx.last_group_by or [],
                    "line_codes": _line_codes_list(ctx.line_codes),
                    "model_codes": ctx.model_codes or [],
                    "process_types": ctx.process_types or [],
                    "nguong_gia_dinh": ctx.nguong_gia_dinh or {},
                    # 1B-G6b-v3: cache-only key (no DB column); a DB read has none to give.
                    # No "last_frame" default here: that key is the multi-metric full
                    # frame, and a {} default made the reader's isinstance check always
                    # true, shadowing its last_time_from/to fallback.
                    "last_scope_frame": {},
                    "updated_at": ctx.updated_at.isoformat() if ctx.updated_at else None,
                }

                # Cache it
                if self.use_cache:
                    await cache.set_session_context(session_id, context_data)
                
                logger.debug(f"Context from DB for session: {session_id}")
                return context_data
                
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            logger.error("Error getting context: %s", type(e).__name__)
            return {}
    
    async def update_context(self, session_id: str, updates: Dict[str, Any]) -> bool:
        """Update session context. Tra True khi da commit vao DB (B65-3b: nguoi goi bao that "chua luu duoc"
        khi DB tat / khong co phien / loi); nguoi goi cu bo qua gia tri tra ve nhu truoc."""
        da_luu = False
        # MUSE-B108: snapshot the cache-only keys BEFORE this update rebuilds the
        # cache from the DB row, so an unrelated update does not drop them.
        _before: Dict[str, Any] = {}
        if self.use_cache:
            try:
                _before = await cache.get_session_context(session_id) or {}
            except Exception:
                _before = {}
        try:
            async with get_db_session() as db:
                if db is None:
                    return False

                # Query SessionContext directly (see get_context for why).
                result = await db.execute(
                    select(SessionContext)
                    .join(Conversation, SessionContext.conversation_id == Conversation.id)
                    .where(Conversation.session_id == session_id)
                )
                ctx = result.scalar_one_or_none()

                if not ctx:
                    logger.warning(f"Context not found for session: {session_id}")
                    return False
                
                # Update fields
                if "factory_code" in updates:
                    ctx.factory_code = updates["factory_code"]
                if "factory_codes" in updates:
                    ctx.factory_codes = updates["factory_codes"]
                if "last_time_from" in updates:
                    ctx.last_time_from = updates["last_time_from"]
                if "last_time_to" in updates:
                    ctx.last_time_to = updates["last_time_to"]
                if "last_entity" in updates:
                    ctx.last_entity = updates["last_entity"]
                if "last_metrics" in updates:
                    ctx.last_metrics = updates["last_metrics"]
                if "last_group_by" in updates:
                    ctx.last_group_by = updates["last_group_by"]
                if "line_codes" in updates:
                    ctx.line_codes = _line_codes_list(updates["line_codes"])
                if "model_codes" in updates:
                    ctx.model_codes = updates["model_codes"]
                if "process_types" in updates:
                    ctx.process_types = updates["process_types"]
                if "nguong_gia_dinh" in updates:
                    # B65-3b: {} = bo het (luu NULL), JSON nho do ma chuan hoa (nguong_gia_dinh.ap_dung)
                    ctx.nguong_gia_dinh = updates["nguong_gia_dinh"] or None
                
                ctx.updated_at = datetime.utcnow()
                await db.commit()
                da_luu = True

                # Update cache from the freshly committed row (calling get_context
                # here would re-read the stale cached value and re-store it).
                if self.use_cache:
                    context_data = {
                        "factory_code": ctx.factory_code,
                        "factory_codes": ctx.factory_codes or [],
                        "last_time_from": ctx.last_time_from,
                        "last_time_to": ctx.last_time_to,
                        "last_entity": ctx.last_entity,
                        "last_metrics": ctx.last_metrics or [],
                        "last_group_by": ctx.last_group_by or [],
                        "line_codes": _line_codes_list(ctx.line_codes),
                        "model_codes": ctx.model_codes or [],
                        "process_types": ctx.process_types or [],
                        "nguong_gia_dinh": ctx.nguong_gia_dinh or {},
                        "updated_at": ctx.updated_at.isoformat() if ctx.updated_at else None,
                    }
                    # MHM P5-CHO + MUSE-B108: cache-only keys have no DB column, so
                    # this rebuild (DB fields only) would drop them right after the
                    # update that wrote them. The update's own value wins (write or
                    # clear with None); otherwise the previous cached value carries
                    # over. No new DB column (out of scope). Expiry is checked by
                    # cho_bo_sung.thu_ghep / rerun.target_question, not by the cache.
                    for _key in _CACHE_ONLY_KEYS:
                        if _key in updates:
                            context_data[_key] = updates[_key]
                        elif _key in _before:
                            context_data[_key] = _before[_key]
                    await cache.set_session_context(session_id, context_data)
                    # KHOAN-B12-VET-V6: the data topic also goes to its own key,
                    # which no context rebuild overwrites (see get_context).
                    # Only an update that carries the topic writes it — in
                    # practice extract_and_save_context on a data turn (GS
                    # E117: non-data turns never write the topic).
                    if "data_topic" in updates and isinstance(updates["data_topic"], dict):
                        await cache.set_data_topic(session_id, updates["data_topic"])
                
                logger.debug(f"Updated context for session: {session_id}")
                
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
            raise
        except Exception as e:
            # Loi sau commit (vd cache) van la da luu DB
            logger.error("Error updating context: %s", type(e).__name__)
        return da_luu
    
    async def merge_context_with_request(
        self, 
        session_id: str, 
        request: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Merge saved context with current request."""
        context = await self.get_context(session_id)
        
        if not context:
            return request
        
        # Get request context
        req_context = request.get("context", {})
        
        # B102b v2: cau luot nay co NEM RO nha may ("the con DJVN?") thi pham vi nhieu nha may luu tu cau truoc khong ke thua
        try:
            from app.planner import thuc_the as _tt
            _nem_ro = bool(_tt.ten_nha_may_go(request.get("original_input") or request.get("user_input") or ""))
        except Exception:
            _nem_ro = False
        # Apply defaults from saved context (don't override explicit request values)
        if not req_context.get("factoryCode") and context.get("factory_code"):
            req_context["factoryCode"] = context["factory_code"]
        
        # "theo line thi sao?" giu ca hai nha may; "the con DJVN?" thi chi DJVN
        if not _nem_ro and not req_context.get("factoryCodes") and context.get("factory_codes"):
            req_context["factoryCodes"] = context["factory_codes"]
        
        # Update request
        request["context"] = req_context
        
        # Store historical context for reference
        request["_saved_context"] = context
        
        logger.debug(f"Merged context for session: {session_id}")
        return request
    
    async def extract_and_save_context(
        self, 
        session_id: str, 
        semantic_plan: Dict[str, Any],
        execution_plan: Dict[str, Any],
    ):
        """Extract context from current query and save for future use.

        B102/B102b: ngu canh nay LUON duoc danh dau CHUA CO SO truoc khi ghi: bang vua xem (last_result) con la so cua
        ky truoc cho toi khi luot nay ghi bang moi (set_last_result xoa dau). Luot khong ghi bang (MES loi, rong, tu
        choi) thi dau o lai, cau tiep khong doc bang cu nhu so cua ky nay. Chi app.py (_luu_ngu_canh_luot) goi."""
        updates = {}
        # GS E117: a catalogue turn is NOT a data turn. The danh_muc branch is
        # saved through a planner-shaped plan whose entity is "catalogue"
        # (turn_record synthesizes it for branches that answer without the
        # planner), and letting it write the topic fields below used to erase
        # the latest data topic: last_entity became "catalogue", the stored
        # scope frame was rebuilt from the catalogue turn's empty frame (the
        # object filters were lost) and line/factory scopes were cleared.
        # Genuine data turns are the only writers of those fields; chat and
        # feedback turns never reach this function at all.
        _la_du_lieu = execution_plan.get("entity") != "catalogue"
        
        logger.info(f"Extracting context for session {session_id}")
        # B93c: keys only, never the parameter values (factory, period, codes) in the log
        logger.info("Semantic plan params: %s", sorted((semantic_plan.get("params") or {}).keys())
                    if isinstance(semantic_plan.get("params"), dict) else type(semantic_plan.get("params")).__name__)
        logger.info("Execution plan filters: %s", sorted((execution_plan.get("filters") or {}).keys())
                    if isinstance(execution_plan.get("filters"), dict) else type(execution_plan.get("filters")).__name__)
        
        # Extract factory
        # E138-R1 V4: a factory is saved as context only when this turn's
        # ticket carries a factory span (khung.nha_may_nguyen_van). A factory
        # the planner filled from the request context (template path: trace /
        # scan / warehouse) is unconfirmed for this turn and must not become
        # session context; the previously saved factory stays (update_context
        # only writes the keys it is given). A plan without a frame
        # (turn_record's no-planner synthesis) has no span by construction.
        # The span check keeps its pre-CT1511 meaning here (span alone is
        # evidence); the exactly-one-code condition lives only in
        # frame_names_factory, used by the catalogue branch in app.py.
        _khung = semantic_plan.get("khung") if isinstance(semantic_plan, dict) else None
        _has_span = frame_has_factory_span(_khung)
        if not _has_span:
            # E158-B102: the schema path never carries "khung" on the semantic
            # plan (to_semantic_plan builds params only), so the span above
            # can never be seen here. The validated turn frame carries the
            # same evidence instead: its resolved factory codes exist exactly
            # when the ticket named a factory the question confirms.
            # A template-path turn has no frame, so its request-context
            # factory still does not become session context.
            _has_span = frame_has_factory_code(_turn_frame())
        if not _has_span:
            # E158-B102: a multi-factory turn names no factory in its
            # question (the factories come from the request's factoryCodes),
            # but its scope IS the turn's confirmed scope: the planner fanned
            # out to exactly those factories and the chot plan is the first
            # factory's (B102b v2). The first scope code is the turn's
            # primary factory. A single-factory template fill carries no
            # scope list, so it still does not become session context.
            _fcs = execution_plan.get("_pham_vi_nha_may") if isinstance(execution_plan, dict) else None
            _plan_filters = execution_plan.get("filters") if isinstance(execution_plan, dict) else None
            _fc0 = _plan_filters.get("factoryCode") if isinstance(_plan_filters, dict) else None
            _has_span = bool(isinstance(_fcs, (list, tuple)) and len(_fcs) > 1
                             and isinstance(_fc0, str) and _fc0.strip()
                             and str(_fcs[0]).strip().upper() == _fc0.strip().upper())
        filters = execution_plan.get("filters", {})
        if _la_du_lieu and _has_span and filters.get("factoryCode"):
            updates["factory_code"] = filters["factoryCode"]
            logger.info(f"Extracted factoryCode: {filters['factoryCode']}")
        else:
            # KHOAN-LUAT-0811-V4 B2: the template path carries the factory in
            # params.factoryCode (the planner fills it from the request
            # context), not in filters — without this a data turn never saves
            # its factory and the next follow-up asks for it again.
            _params = execution_plan.get("params") if isinstance(execution_plan.get("params"), dict) else {}
            if _la_du_lieu and _has_span and _params.get("factoryCode"):
                updates["factory_code"] = _params["factoryCode"]
        # B102b v2: pham vi nha may cua CA yeu cau. Cau mot nha may -> [] (xoa pham vi nhieu nha may cu, khong de
        # "con DJVN?" sau cau hai nha may bi keo ve ca hai).
        _fcs = execution_plan.get("_pham_vi_nha_may")  # planner.PHAM_VI_NHA_MAY (khong import: tranh vong)
        if _la_du_lieu:
            updates["factory_codes"] = [str(x) for x in _fcs] if isinstance(_fcs, (list, tuple)) and len(_fcs) > 1 else []
        
        # Extract time range: QueryBuilder normalizes filters.time_range into
        # filters.from / filters.to, so look there too (top-level keys are legacy).
        sem_tr = ((semantic_plan.get("params") or {}).get("time_range") or {}) if isinstance(semantic_plan, dict) else {}
        time_from = execution_plan.get("from") or filters.get("from") or (sem_tr.get("from") if isinstance(sem_tr, dict) else None)
        time_to = execution_plan.get("to") or filters.get("to") or (sem_tr.get("to") if isinstance(sem_tr, dict) else None)
        if _la_du_lieu and time_from:
            updates["last_time_from"] = str(time_from)
        if _la_du_lieu and time_to:
            updates["last_time_to"] = str(time_to)
        
        # Extract entity and metrics
        if _la_du_lieu and execution_plan.get("entity"):
            updates["last_entity"] = execution_plan["entity"]
        if _la_du_lieu and execution_plan.get("metrics"):
            updates["last_metrics"] = execution_plan["metrics"]
        if _la_du_lieu and execution_plan.get("group_by"):
            gb = execution_plan["group_by"]
            if isinstance(gb, list):
                updates["last_group_by"] = gb
            elif isinstance(gb, str):
                updates["last_group_by"] = [gb]
        # 1B-G6b-v3 + supervisor 06/11: every data turn (re)writes the inheritable
        # frame part under last_scope_frame, next to last_group_by, through
        # next_scope_frame: the scope part comes from this turn's validated frame
        # alone (a data turn without one clears the scope, so a follow-up never
        # inherits scope from an older turn), while a display preference stated
        # earlier in the conversation is kept until the user states another one.
        # Chat / about_result / ask-back turns never reach this function, so they
        # leave it untouched, exactly like last_group_by — and the multi-metric
        # path's own last_frame (full frame, with thoi_gian) is never written
        # here at all.
        _prev_scope = None
        _prev_topic = None
        if self.use_cache:
            try:
                _cached = await cache.get_session_context(session_id)
            except Exception:  # noqa: BLE001 - no stored frame readable -> nothing to keep
                _cached = None
            if isinstance(_cached, dict):
                _prev_scope = _cached.get("last_scope_frame")
                _prev_topic = _cached.get("data_topic")
            if not (isinstance(_prev_topic, dict) and _prev_topic):
                # KHOAN-B12-VET-V6: the cached context may have been rebuilt
                # from the DB row without the topic (see get_context); the
                # previous topic then still lives under its own key, and
                # next_data_topic must merge over IT — otherwise a data turn
                # read on a cold context rewrites the topic from scratch and
                # drops the scalars/objects it should have kept.
                try:
                    _prev_topic = await cache.get_data_topic(session_id)
                except Exception:  # noqa: BLE001 - no readable topic store -> no previous topic
                    _prev_topic = None
        if _la_du_lieu:
            updates["last_scope_frame"] = next_scope_frame(_prev_scope, _turn_frame(), "data")
        
        # Extract MES filters
        # Luon ghi (ke ca rong): neu khong, line da loc o cau truoc dinh mai.
        _lc = filters.get("lineCodes") or ([filters["lineCode"]] if filters.get("lineCode") else [])
        if _la_du_lieu:
            updates["line_codes"] = _line_codes_list(_lc)
        if filters.get("modelCodes"):
            updates["model_codes"] = filters["modelCodes"]
        if filters.get("processTypes"):
            updates["process_types"] = filters["processTypes"]
        # GS E117: the same data turn also (re)writes the separate latest-data
        # topic from its own settled values, so a later non-data turn (or a
        # cache rebuild) can restore the topic cells it leaves blank through
        # fill_from_data_topic. Non-data turns never write this key; the
        # cache-only carry-over in update_context preserves it.
        if _la_du_lieu:
            updates["data_topic"] = next_data_topic(_prev_topic, {
                "loai": "data",
                "last_entity": updates.get("last_entity"),
                "factory_code": updates.get("factory_code"),
                "factory_codes": updates.get("factory_codes"),
                "last_time_from": updates.get("last_time_from"),
                "last_time_to": updates.get("last_time_to"),
                "last_group_by": updates.get("last_group_by"),
                "line_codes": updates.get("line_codes"),
                "model_codes": updates.get("model_codes"),
                "process_types": updates.get("process_types"),
                "last_metrics": updates.get("last_metrics"),
                "pham_vi": (updates.get("last_scope_frame") or {}).get("pham_vi"),
                "doi_tuong": (_turn_frame() or {}).get("doi_tuong") if isinstance(_turn_frame(), dict) else None,
            })
        
        if updates:
            # Dau TRUOC ngu canh: ghi dau loi thi khong ghi ngu canh (khong bao gio co ky moi + bang cu)
            await cache.danh_dau_chua_co_so(session_id, {
                "factory_code": updates.get("factory_code"), "last_time_from": updates.get("last_time_from"),
                "last_time_to": updates.get("last_time_to"), "last_entity": updates.get("last_entity")})
            await self.update_context(session_id, updates)
            logger.info(f"Saved context updates: {list(updates.keys())}")
        else:
            logger.warning(f"No context updates extracted for session {session_id}")


# Global context manager
context_manager = ContextManager()
