"""1B.4: one turn record per /analyze request and ONE place that saves the session state.

Branches of app._analyze_impl only note what they decided (selector plan, time frame, planner plan); nothing
is written to the session there. app._analyze_chinh, the single exit, calls save() once: the session context
(factory, period, entity, group_by, filters) and the turn record that goes into the message history
(response_json["turn_record"]), which is what the next turn's selector window reads, period kind included.
The record never holds data values: only the row count of the table shown."""
from __future__ import annotations

import contextvars
import logging
from typing import Any, Dict, Optional

from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len
from app.dw import gio_vn

logger = logging.getLogger(__name__)

_HOLDER: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("sun_turn_record", default=None)

# keys of the time frame copied into the record (the frame is symbolic: no computed numbers)
_FRAME_KEYS = ("kieu", "don_vi", "vi_tri", "bat_dau", "ket_thuc", "ngay", "nguyen_van", "so_nguyen_van",
               "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van", "ca_nguyen_van", "ngay_nguyen_van",
               "thang_nguyen_van", "nam_nguyen_van")
# kinds a follow-up inherits as a FRAME and recomputes at its own time ("from shift start to now" stays that);
# calendar / named / range kinds inherit their dates as before
RELATIVE_KINDS = ("trong_ngay", "ca", "gan_day", "tu_moc_den_nay")


def begin() -> Dict[str, Any]:
    """Open the holder for one request (called by _analyze_chinh before _analyze_impl)."""
    holder: Dict[str, Any] = {}
    _HOLDER.set(holder)
    return holder


def _holder() -> Optional[Dict[str, Any]]:
    return _HOLDER.get()


def note_session(session_id: Any, user_id: Any) -> None:
    h = _holder()
    if h is not None and session_id:
        h["session_id"], h["user_id"] = str(session_id), user_id


def note_plan(plan: Any) -> None:
    """The selector's final plan for this turn (after the only LLM call)."""
    h = _holder()
    if h is not None and isinstance(plan, dict):
        h["plan"] = dict(plan)


def note_frame(frame: Any, inherited: bool = False) -> None:
    """The time frame this turn used (from the question, or inherited from the table on screen)."""
    h = _holder()
    if h is not None and isinstance(frame, dict) and frame.get("kieu"):
        h["frame"] = {k: frame[k] for k in _FRAME_KEYS if k in frame}
        h["frame_inherited"] = bool(inherited)


def note_planner_plan(semantic_plan: Any, execution_plan: Any) -> None:
    """The planner's settled (semantic_plan, execution_plan); replaces the old save in the finally block."""
    h = _holder()
    if h is not None and isinstance(execution_plan, dict):
        h["planner"] = (semantic_plan if isinstance(semantic_plan, dict) else {}, execution_plan)


def note_declaration_error() -> None:
    """A requester-declaration error (auth_plan.LOI_KHAI_BAO) left the planner: the turn saves no context, even through
    the selector fallback in save() (B102b-loi a)."""
    h = _holder()
    if h is not None:
        h["declaration_error"] = True


def note_table_written() -> None:
    """This turn wrote a new result table (set_last_result). The exit save then clears the "no rows yet" mark it
    writes: the save runs AFTER the table, so the mark would hide the table it belongs to (B102)."""
    h = _holder()
    if h is not None:
        h["table_written"] = True


def note_display_mode(mode: Any) -> None:
    """The name/code display mode this turn's validated frame carries (noted by the selector when
    the turn is about the result on screen). save() records it into the stored scope frame: a
    display turn writes no planner plan, so the data-turn writer never sees its mode."""
    h = _holder()
    if h is not None and isinstance(mode, str) and mode.strip():
        h["display_mode"] = mode.strip()


def note_candidates(candidates: Any) -> None:
    """KHOAN-CHON-MAY-V1 (A): the structured machine candidates of this turn's nhieu_may ask-back
    (code, name, station when known), noted by app.py from the HoiLai. Only the shape is kept:
    a list of dicts with a non-empty code, at most 10, no other fields."""
    h = _holder()
    if h is None or not isinstance(candidates, (list, tuple)):
        return
    kept = []
    for c in candidates:
        if not isinstance(c, dict):
            continue
        ma = str(c.get("ma") or "").strip()
        if not ma:
            continue
        kept.append({"ma": ma, "ten": str(c.get("ten") or "").strip(),
                     "tram": str(c.get("tram") or "").strip()})
        if len(kept) >= 10:
            break
    if kept:
        h["may_ung_vien"] = kept


def pending_machine_candidates(turns: Any) -> list:
    """KHOAN-CHON-MAY-V1 (A): the candidate machines of the last ask_back turn that asked for a
    machine (asked_back_missing holds 'may'), or []. Only the last turn can be pending: a newer
    turn replaces the question. Shape-checked here so readers never trust a stored record blindly."""
    if not isinstance(turns, list) or not turns:
        return []
    rec = record_of(turns[-1])
    if not isinstance(rec, dict) or rec.get("question_type") != "ask_back":
        return []
    if "may" not in [str(m) for m in (rec.get("asked_back_missing") or [])]:
        return []
    out = []
    for c in (rec.get("may_ung_vien") or []):
        if isinstance(c, dict) and str(c.get("ma") or "").strip():
            out.append({"ma": str(c["ma"]).strip(), "ten": str(c.get("ten") or "").strip(),
                        "tram": str(c.get("tram") or "").strip()})
    return out[:10]


def note_context_updates(updates: Any) -> None:
    """Extra session-context keys of this turn (e.g. the multi-metric frame), written by save() after the plan."""
    h = _holder()
    if h is not None and isinstance(updates, dict):
        h.setdefault("updates", {}).update(updates)


def frame_from_history(turns: Any) -> Optional[Dict[str, Any]]:
    """Frame of the last data turn in the selector window (the table on screen), or None."""
    if not isinstance(turns, list):
        return None
    for t in reversed(turns):
        ans = t.get("answer") if isinstance(t, dict) else None
        rec = ans.get("turn_record") if isinstance(ans, dict) else None
        if isinstance(rec, dict) and rec.get("question_type") == "data":
            fr = (rec.get("period") or {}).get("frame") if isinstance(rec.get("period"), dict) else None
            return dict(fr) if isinstance(fr, dict) and fr.get("kieu") else None
    return None


def frame_from_pending(turns: Any) -> Optional[Dict[str, Any]]:
    """1B.5: the previous turn asked back for something other than the period (factory, line...) and had a period
    frame -> that frame, any kind (the answer "TMS" keeps "hom qua" of the asked question). None otherwise."""
    if not isinstance(turns, list) or not turns:
        return None
    ans = turns[-1].get("answer") if isinstance(turns[-1], dict) else None
    rec = ans.get("turn_record") if isinstance(ans, dict) else None
    if not isinstance(rec, dict) or rec.get("question_type") != "ask_back":
        return None
    missing = [str(m) for m in (rec.get("asked_back_missing") or [])]
    if any(m in ("period", "ky", "khung_gio") for m in missing):
        return None
    fr = (rec.get("period") or {}).get("frame") if isinstance(rec.get("period"), dict) else None
    return dict(fr) if isinstance(fr, dict) and fr.get("kieu") not in (None, "khong_co", "khong_ro") else None


def today_vn() -> str:
    """Current date in Vietnam time (UTC+7), as YYYY-MM-DD."""
    return gio_vn.hom_nay().isoformat()


def record_of(turn: Any) -> Optional[Dict[str, Any]]:
    """Turn record carried by one history turn, in any shape the session
    window uses: answer.turn_record, answer.execution_plan.turn_record,
    a top-level turn_record, or a bare record itself."""
    if not isinstance(turn, dict):
        return None
    ans = turn.get("answer")
    if isinstance(ans, dict):
        rec = ans.get("turn_record")
        if isinstance(rec, dict):
            return rec
        plan = ans.get("execution_plan")
        if isinstance(plan, dict) and isinstance(plan.get("turn_record"), dict):
            return plan["turn_record"]
    rec = turn.get("turn_record")
    if isinstance(rec, dict):
        return rec
    if any(k in turn for k in ("question_type", "rows", "day")):
        return turn
    return None


_APP_ADDED_CTX_KEYS = ("history", "has_last_result_table", "factory_code")
# Metadata key, not session state.
_CTX_METADATA_KEYS = ("updated_at",)


def _has_saved_ctx(saved_ctx: Any) -> bool:
    """E530(3): True when saved_ctx carries a non-empty state value beyond
    the keys the app adds itself when it builds the selector context
    (history window, has_last_result_table fact, session factory). A fresh
    DB session returns every context key, but all its state values are
    empty (None, '', [], {}), so counting keys alone mistook it for saved
    state. State only, no question text is read, no regex."""
    if not isinstance(saved_ctx, dict):
        return False
    for key, value in saved_ctx.items():
        if key in _APP_ADDED_CTX_KEYS or key in _CTX_METADATA_KEYS:
            continue
        if isinstance(value, str):
            if value.strip():
                return True
        elif isinstance(value, (list, dict, set, tuple)):
            if len(value) > 0:
                return True
        elif value is not None:
            return True
    return False


def table_on_screen(history: Any, saved_ctx: Any = None) -> Optional[Dict[str, Any]]:
    """1B-G1 (E5.6): the table on screen, from the history window.

    A non-list history is uncertain, never a block: None. An empty
    history is uncertain too when a saved context exists (the window may
    have been lost to a DB error), never a block: None; with no saved
    context it is a fresh session: {"found": False}. Walking back
    from the last turn, only about_result turns are skipped (in
    production they carry rows=0 over the table they comment on); the
    walk stops at the nearest data turn, or at the nearest other turn
    (chat / ask_back / ...), which means the table is no longer on
    screen: {"found": False, "last_kind": <that turn type>}. No data
    turn and no blocking turn -> {"found": False}. A data
    turn -> found, its distance from the end, its row count (None when
    unknown) and whether it is from today in Vietnam time (None when
    the record carries no day). No last_tool / last_entity, no
    question text is read."""
    if not isinstance(history, list):
        return None
    if not history:
        return None if _has_saved_ctx(saved_ctx) else {"found": False}
    for idx in range(len(history) - 1, -1, -1):
        rec = record_of(history[idx])
        if not isinstance(rec, dict):
            continue
        qtype = str(rec.get("question_type") or "").strip().lower()
        if qtype == "about_result":
            continue
        if qtype != "data":
            if not qtype:
                continue
            return {"found": False, "last_kind": qtype}
        rows = rec.get("rows")
        rows = rows if isinstance(rows, int) and not isinstance(rows, bool) else None
        day = rec.get("day")
        same_day = None if not isinstance(day, str) or not day else (day == today_vn())
        return {"found": True, "turns_since": len(history) - 1 - idx, "rows": rows, "same_day": same_day}
    return {"found": False}


def has_table(info: Any) -> bool:
    """1B-G1 (E5.6): a table is on screen when one was found, its row
    count is unknown or positive, and it is not from another day."""
    if not isinstance(info, dict) or not info.get("found"):
        return False
    rows = info.get("rows")
    if rows is not None and not (isinstance(rows, (int, float)) and not isinstance(rows, bool) and rows > 0):
        return False
    return info.get("same_day") is not False


def _rows(payload: Dict[str, Any]) -> Optional[int]:
    pr = payload.get("planner_result")
    if isinstance(pr, dict):
        if isinstance(pr.get("count"), int):
            return pr["count"]
        if isinstance(pr.get("data"), list):
            return len(pr["data"])
    return None


def build(payload: Any) -> Optional[Dict[str, Any]]:
    """Turn record from what the branches noted plus the outcome in the payload. None = nothing decided."""
    h = _holder()
    if h is None or not isinstance(payload, dict):
        return None
    plan = h.get("plan") if isinstance(h.get("plan"), dict) else {}
    planner = h.get("planner")
    exec_plan = planner[1] if planner else {}
    filters = exec_plan.get("filters") if isinstance(exec_plan.get("filters"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    kind = str(plan.get("kind") or "").strip().lower()
    asked = bool(payload.get("needs_period") or payload.get("needs_clarification")) or \
        str((payload.get("decision") or {}).get("mode") or "") == "clarify"
    if not kind and not planner:
        return None
    rec: Dict[str, Any] = {"question_type": "ask_back" if asked else ("data" if (kind == "data" or planner) else kind)}
    tool = plan.get("tool")
    entity = exec_plan.get("entity") or plan.get("entity")
    if not asked and rec["question_type"] == "data" and (tool == "danh_muc" or entity == "catalogue"):
        # GS E117: a catalogue turn is not a data turn. Labelling it "data"
        # made every history scan that looks for the latest data turn stop at
        # the catalogue turn (the aggregate/follow-up checks in the selector,
        # frame_from_history, table_on_screen), so the data topic before it
        # was lost; and save() synthesized a planner plan for it, whose
        # context save overwrote that topic in the session context. As a
        # non-data record it is skipped by those scans and save() writes no
        # context for it, exactly like a chat or feedback turn.
        rec["question_type"] = "catalogue"
    factory = filters.get("factoryCode") or args.get("factory")
    if tool:
        rec["tool"] = tool
    if entity:
        rec["entity"] = entity
    if factory:
        rec["factory"] = factory
    # E138-R1 V3 (i): the object phrases of this turn's ticket, from the
    # validated frame only (span-checked by kiem_khung), at most 5. They ride
    # in the turn record (history); the session scope / data topic are only
    # ever rebuilt by data turns (GS E117), so an ask-back turn never writes
    # them there.
    _kh_dt = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    try:
        from app.planner.context_manager import _topic_objects as _to_dt
        _dt = _to_dt(_kh_dt.get("doi_tuong"))
    except Exception:  # noqa: BLE001 - no object readable -> the record simply has none
        _dt = []
    if _dt:
        rec["doi_tuong"] = _dt
    d_from = filters.get("from") or args.get("from")
    d_to = filters.get("to") or args.get("to")
    if h.get("frame") or d_from or d_to:
        rec["period"] = {"kind": (h.get("frame") or {}).get("kieu"), "from": d_from, "to": d_to}
        if h.get("frame"):
            rec["period"]["frame"] = h["frame"]
            rec["period"]["inherited"] = bool(h.get("frame_inherited"))
    gb = exec_plan.get("group_by") or args.get("group_by")
    if gb:
        rec["group_by"] = gb if isinstance(gb, list) else [gb]
    if asked:
        # 1B-G1 (B3): the response's own missing list is what this turn
        # actually asked (a HoiLai slot, or the clarify plan echoed in
        # the response); it wins over the selector plan, which may only
        # carry an earlier guess. Otherwise the plan, else the period.
        _pay_missing = payload.get("missing") if isinstance(payload.get("missing"), list) else []
        _pay_missing = [m for m in _pay_missing if isinstance(m, str) and m]
        _plan_missing = [m for m in (plan.get("missing") or []) if isinstance(m, str) and m]
        rec["asked_back_missing"] = _pay_missing or _plan_missing or ["period"]
        # KHOAN-CHON-MAY-V1 (A): a machine ask-back also records the structured candidates
        # the service listed, so the next turn's selector window can show them. Only when
        # this turn really asked for a machine; any other ask-back keeps no candidates.
        if "may" in [str(m) for m in rec["asked_back_missing"]]:
            _cands = h.get("may_ung_vien")
            if isinstance(_cands, list) and _cands:
                rec["may_ung_vien"] = [dict(c) for c in _cands if isinstance(c, dict)][:10]
    dm = h.get("display_mode")
    if not (isinstance(dm, str) and dm.strip()):
        pkh = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
        pht = pkh.get("hien_thi") if isinstance(pkh.get("hien_thi"), dict) else {}
        dm = pht.get("ten_ma")
    if not (isinstance(dm, str) and dm.strip()) and kind == "about_result":
        # Fallback channel, same scope as the selector's note (about-the-result turns
        # only): the validated frame of this turn is still reachable even when the
        # branch that produced the plan never noted the mode (cached or rule plans).
        try:
            from app.planner.tool_selector import khung_luot as _kl_dm
            _kf = _kl_dm() or {}
            _kht = _kf.get("hien_thi") if isinstance(_kf, dict) else None
            dm = _kht.get("ten_ma") if isinstance(_kht, dict) else None
        except Exception:  # noqa: BLE001 - no frame reachable -> the record simply has none
            dm = None
    if isinstance(dm, str) and dm.strip():
        rec["display_mode"] = dm.strip()
    n = _rows(payload)
    if isinstance(n, int):
        rec["rows"] = n
    rec["day"] = today_vn()
    src = payload.get("source") if isinstance(payload.get("source"), str) else None
    if not src:
        intent = payload.get("intent") if isinstance(payload.get("intent"), dict) else {}
        src = intent.get("source") if isinstance(intent.get("source"), str) else None
    if not src:
        dec = payload.get("decision") if isinstance(payload.get("decision"), dict) else {}
        src = dec.get("mode") if isinstance(dec.get("mode"), str) else None
    if src:
        rec["source"] = src
    return rec


async def has_prior_table(session_id: Any, mes_user_token: Any) -> bool:
    """E51 #7 (B102): evidence of prior data for a chart request - True when a
    result table is stored for this session. session_id is the id already
    validated for this user by the caller, so another user's table is never
    read. The selector adds the second evidence itself (a table on screen in
    the history window); context markers are never evidence.
    With a MES token the table is read through get_last_result (B102 one
    source); a stored table that get_last_result currently withholds (stale
    period marker) still counts as evidence via co_last_result, because the
    selector must not divert the follow-up to a topic question - the chart
    gate re-reads through get_last_result and answers for the withheld table
    itself. Without a token get_last_result must NOT be called at all (B111):
    it raises CanDangNhapMes and auth_plan records that declaration error
    even when caught (loi_khai_bao_bi_nuot), which would turn even a greeting
    into the login-required reply; so a no-token turn probes existence only
    (co_last_result) and the downstream read through get_last_result produces
    the login-required answer.
    Evidence only: an unreadable store means "no evidence of prior data",
    never a failed turn - paths that truly need the table (chart gate, data
    tools) still raise their own login/data errors where they read it. A
    declaration error surfaces instead (R4, BAI 54 v5)."""
    from app.cache.redis_cache import cache as _rc_prior
    has = False
    try:
        if mes_user_token:
            _rows_prior = await _rc_prior.get_last_result(session_id)
            has = bool(_rows_prior)
        if not has:
            has = bool(await _rc_prior.co_last_result(session_id))
    except Exception as e:  # noqa: BLE001
        if isinstance(e, _ap_kb.LOI_KHAI_BAO):  # R4 (BAI 54 v5): declaration errors surface, never swallowed
            raise
        logger.warning("[Schema] last-result evidence failed: %s -> no prior table", type(e).__name__)
    return has


async def record_display_mode(session_id: Any, frame: Any) -> None:
    """Record the display mode of a display turn into the stored scope frame, merged
    over what is already stored. The app calls this when the plan of an
    about-the-result turn is settled and the session id is at hand: such a turn
    writes no planner plan, so neither the data-turn context writer nor the exit
    save reliably carries its mode, and the next data turn would clear the stored
    scope frame without ever having seen it."""
    mode = ((frame.get("hien_thi") or {}).get("ten_ma")) if isinstance(frame, dict) and isinstance(frame.get("hien_thi"), dict) else None
    if not session_id or not (isinstance(mode, str) and mode.strip() in ("ten", "ma", "ca_hai")):
        return
    from app.planner import context_manager as _cm_rd
    old = await _cm_rd.context_manager.get_context(str(session_id))
    old_scope = old.get("last_scope_frame") if isinstance(old, dict) else None
    # Supervisor 06/11: the about_result path goes through the same
    # next_scope_frame as every other turn kind (scope kept, display updated).
    scope = _cm_rd.next_scope_frame(old_scope, frame, "about_result")
    if scope == (old_scope or {}):
        return
    await _cm_rd.context_manager.update_context(str(session_id), {"last_scope_frame": scope})


async def save(payload: Any, *, swallowed_declaration_error: bool = False) -> Optional[Dict[str, Any]]:
    """THE single save point of the session state (called once by _analyze_chinh). Returns the record that
    record_exchange stores with the message. A turn ending on a requester-declaration error saves nothing."""
    h = _holder()
    if h is None or swallowed_declaration_error or h.get("declaration_error"):
        return None
    rec = build(payload)
    sid = h.get("session_id")
    if not sid or rec is None:
        return rec
    planner = h.get("planner")
    if planner is None and rec.get("question_type") == "ask_back":
        # E138-R1 V3 (i): an ask-back turn that ANSWERS the previous question
        # (its ticket marks tham_chieu_cau_truoc) also records the slots the
        # user just supplied in this turn's ticket (factory / period), taken
        # from the validated plan (never raw text or history), through this
        # same single save point. Only slots the ticket carries are written;
        # the scope frame / data topic are untouched (only data turns rebuild
        # them). A FRESH question that asks back (no tham_chieu, e.g. a future
        # period) records nothing, so it never overwrites the last good data
        # context (t_tuong_lai: "ngay mai" must not overwrite DJVN thang 9).
        _kh_tc = (h.get("plan") or {}).get("khung") if isinstance(h.get("plan"), dict) else {}
        if isinstance(_kh_tc, dict) and _kh_tc.get("tham_chieu_cau_truoc") is True:
            _slots: Dict[str, Any] = {}
            if rec.get("factory"):
                _slots["factory_code"] = rec["factory"]
            _per = rec.get("period") or {}
            if isinstance(_per, dict):
                if _per.get("from"):
                    _slots["last_time_from"] = _per["from"]
                if _per.get("to"):
                    _slots["last_time_to"] = _per["to"]
            if _slots:
                h.setdefault("updates", {}).update(_slots)
    if planner is None and rec.get("question_type") == "data":
        # branches that answer without the planner (trace, scan count, intraday, serial count, warehouse...)
        planner = ({}, {"entity": rec.get("entity"), "group_by": rec.get("group_by") or [],
                        "filters": {k: v for k, v in {"factoryCode": rec.get("factory"),
                                                       "from": (rec.get("period") or {}).get("from"),
                                                       "to": (rec.get("period") or {}).get("to")}.items() if v}})
    _display_mode_save = h.get("display_mode") if isinstance(h.get("display_mode"), str) and h["display_mode"].strip() else rec.get("display_mode")
    if not (isinstance(_display_mode_save, str) and _display_mode_save.strip()):
        _pl_save = h.get("planner")
        _sem_save = _pl_save[0] if isinstance(_pl_save, (tuple, list)) and len(_pl_save) > 0 else None
        _ep_save = _pl_save[1] if isinstance(_pl_save, (tuple, list)) and len(_pl_save) > 1 else None
        _disp_save = ((_ep_save.get("filters") or {}).get("_display") if isinstance(_ep_save, dict) else None) or ((_sem_save.get("params") or {}).get("_display") if isinstance(_sem_save, dict) else None)
        _mode_save = _disp_save.get("name_code") if isinstance(_disp_save, dict) else _disp_save
        if isinstance(_mode_save, str) and _mode_save.strip() in ("ten", "ma", "ca_hai"):
            _display_mode_save = _mode_save
    if isinstance(_display_mode_save, str) and _display_mode_save.strip():
        # A display turn (show names, not codes) writes no planner plan of its own, so the
        # data-turn writer never records its display mode, and the next data turn then clears
        # the stored scope frame without it. The selector notes the mode only for an
        # about-the-result turn whose validated frame carries one, so the note itself is the
        # scope of this rule (the noted plan can be superseded inside the same request, e.g.
        # when the turn re-runs the table it talks about). Record the mode merged into the
        # scope frame already stored, staged as an update so it lands after any planner save
        # of this same turn: the mode is a session display preference for the table on screen,
        # set by exactly the turns that change how that table is shown.
        try:
            from app.planner import context_manager as _cm_mod
            _old = await _cm_mod.context_manager.get_context(sid)
            _scope = _cm_mod.next_scope_frame(
                _old.get("last_scope_frame") if isinstance(_old, dict) else None,
                {"hien_thi": {"ten_ma": _display_mode_save.strip()}}, "about_result")
            h.setdefault("updates", {})["last_scope_frame"] = _scope
        except Exception as e:  # noqa: BLE001 - recording a display mode never breaks the answer
            if isinstance(e, _ap_kb.LOI_KHAI_BAO):  # R4 (BAI 54 v5): declaration errors surface, never swallowed
                raise
            logger.warning("[TurnRecord] recording display mode failed: %s", type(e).__name__)
    if planner is None and not h.get("updates"):
        return rec
    try:
        from app.cache.redis_cache import cache as _rc, SESSION_TTL as _ttl
        from app.planner.context_manager import context_manager

        await _rc.set_chu_phien(sid, h.get("user_id"), ttl=_ttl)
        if planner is not None:
            await context_manager.extract_and_save_context(sid, *planner)
            if h.get("table_written"):
                # B102: this save runs AFTER the turn's own table, so the "no rows yet" mark just written would hide
                # that table; the table is the rows of this context -> clear the mark (same as set_last_result)
                from app.cache.redis_cache import khoa_chua_co_so
                await _rc.delete(khoa_chua_co_so(sid))
        if h.get("updates"):
            _upd = h["updates"]
            if planner is not None and isinstance(_upd.get("last_scope_frame"), dict):
                # The staged scope above was merged over the frame stored BEFORE this
                # turn's planner save; that save has since rewritten last_scope_frame
                # from this turn's own validated frame (scope included). Re-merge the
                # staged display part over the freshly stored frame instead of
                # overwriting it, or a data turn that also carries a display mode
                # would lose the scope it just stored (1B-G6b-v3 wire).
                try:
                    _cur = await context_manager.get_context(sid)
                    _cur_scope = _cur.get("last_scope_frame") if isinstance(_cur, dict) else None
                    if isinstance(_cur_scope, dict) and _cur_scope:
                        _staged_ht = _upd["last_scope_frame"].get("hien_thi")
                        _upd = dict(_upd)
                        from app.planner.context_manager import next_scope_frame as _nsf
                        _upd["last_scope_frame"] = _nsf(
                            _cur_scope, {"hien_thi": _staged_ht} if isinstance(_staged_ht, dict) else {}, "about_result")
                except Exception as e:  # noqa: BLE001 - merging never breaks the save
                    if isinstance(e, _ap_kb.LOI_KHAI_BAO):  # R4 (BAI 54 v5): declaration errors surface, never swallowed
                        raise
                    logger.warning("[TurnRecord] re-merging display mode failed: %s", type(e).__name__)
            await context_manager.update_context(sid, _upd)
    except Exception as e:  # noqa: BLE001 - saving state never breaks the answer
        from app.adapters import auth_plan as _ap
        if isinstance(e, _ap.LOI_KHAI_BAO):
            raise
        logger.warning("[TurnRecord] saving turn context failed: %s", type(e).__name__)
    return rec
