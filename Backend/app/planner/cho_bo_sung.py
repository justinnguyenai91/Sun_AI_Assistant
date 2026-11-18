# -*- coding: utf-8 -*-
"""MHM P5-CHO — the CHO BO SUNG (waiting for a supplement) state of layer 1 (B100).

Contract: when a turn asks back because a data tool lacks a parameter, the
system stores a waiting item in the session context, via
context_manager.update_context(session_id, {...}), under the key
"cho_bo_sung" =
    {"tool": ..., "cau_goc": "<original question>", "thieu": ..., "luc": "<ISO8601 with tz>"}

The next turn of the SAME session runs the selector on the reply VERBATIM
(E138-R1: no rewrite before routing). The merge / new-question decision is
then made from that turn's ticket, by apply_ticket() in this module: the
ticket's structured fields (kind, tool, args, missing, khung.tham_chieu_
cau_truoc, khung.thoi_gian, khung.doi_tuong) plus the waiting item (tool,
thieu, luc, factory). A merge runs the ticket with the waiting question's
object when the ticket names none; any other ticket runs as a new question.
One narrow exception (GS E544): a ticket that does not refer to the
previous question still merges when it passes every other gate, carries a
concrete window for the missing "khung_gio" slot and names no object at
all — the window-only reply is filled with the waiting question's object
and every other ticket field is kept exactly as the selector wrote it.
The waiting key is deleted on the next turn either way (app.py).

Expiry is het_han_phut from config/cho_bo_sung.yaml; a different factory
also means no merge. A missing parameter other than "khung_gio" is never
guessed from a time value here: it returns None.

Pure functions, no LLM, no raw-sentence regex, no state outside the
arguments passed in.
"""
import logging
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from app.dw import gio_vn
from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)

VN = gio_vn.VN
_CONFIG = Path(__file__).resolve().parents[1] / "config" / "cho_bo_sung.yaml"
_CACHE: Dict[str, Any] = {"stamp": None, "han": None}


def het_han_phut() -> float:
    """Expiry in minutes, read from config/cho_bo_sung.yaml (chu SP 27/10: a parameter).

    A missing or invalid value raises: a silent default would hide a broken config,
    and the caller in app.py already turns any exception into a logged no-merge.
    """
    st = _CONFIG.stat()
    stamp = (st.st_mtime, st.st_size)
    if _CACHE["stamp"] == stamp and _CACHE["han"] is not None:
        return _CACHE["han"]
    with _CONFIG.open("r", encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    han = doc.get("het_han_phut")
    if isinstance(han, bool) or not isinstance(han, (int, float)) or han <= 0:
        raise ValueError("cho_bo_sung_yaml_het_han_phut_invalid")
    _CACHE["stamp"], _CACHE["han"] = stamp, han
    return han


def _bay_gio_mac_dinh() -> datetime:
    """Current time from the single product clock (gio_vn), so tests can fake it."""
    return gio_vn.bay_gio()


def _parse_luc(raw: Any) -> Optional[datetime]:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=VN)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=VN)


def ghi(tool: str, cau_goc: str, thieu: str, luc: Any = None) -> Dict[str, Any]:
    """Tao muc cho bo sung {tool, cau_goc, thieu, luc}.

    `luc`: datetime hoac chuoi ISO; None = bay gio (gio_vn.bay_gio).
    """
    if luc is None:
        luc_iso = _bay_gio_mac_dinh().isoformat()
    elif isinstance(luc, datetime):
        luc_iso = (luc if luc.tzinfo is not None else luc.replace(tzinfo=VN)).isoformat()
    else:
        luc_iso = str(luc)
    return {"tool": str(tool or "").strip(), "cau_goc": str(cau_goc or "").strip(),
            "thieu": str(thieu or "").strip(), "luc": luc_iso}


def _ticket_window(ticket: Any) -> Optional[tuple]:
    """Concrete time window the ticket carries, as (from, to), else None.

    Read from the structured ticket only: khung.thoi_gian, then args
    (from/to, or a time_window mapping). A window the ticket still lists
    in missing does not count: the missing list is the selector's own
    verdict that the value is not supplied yet.
    """
    if not isinstance(ticket, dict):
        return None
    raw_missing = ticket.get("missing")
    missing = [str(m).strip() for m in raw_missing if str(m).strip()] \
        if isinstance(raw_missing, list) else []
    if "khung_gio" in missing or "thoi_gian" in missing:
        return None
    args = ticket.get("args") if isinstance(ticket.get("args"), dict) else {}
    khung = ticket.get("khung") if isinstance(ticket.get("khung"), dict) else {}
    period = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else {}
    window = args.get("time_window") if isinstance(args.get("time_window"), dict) else {}
    start = period.get("from") or args.get("from") or window.get("from")
    end = period.get("to") or args.get("to") or window.get("to")
    if start and end:
        return (str(start), str(end))
    return None


def _norm_doi_tuong(items: Any) -> list:
    """doi_tuong entries normalised to a sorted list of (loai, nguyen_van) pairs."""
    out = []
    if isinstance(items, list):
        for entry in items:
            if isinstance(entry, dict):
                name = unicodedata.normalize("NFC", str(entry.get("nguyen_van") or ""))
                name = " ".join(name.strip().lower().split())
                if name:
                    out.append((str(entry.get("loai") or "").strip().lower(), name))
            elif str(entry).strip():
                name = unicodedata.normalize("NFC", str(entry))
                out.append(("", " ".join(name.strip().lower().split())))
    return sorted(out)


def apply_ticket(muc: Any, ticket: Any, bay_gio: Any = None,
                 nha_may: Any = None, nha_may_goc: Any = None,
                 doi_tuong_cho: Any = None) -> Optional[Dict[str, Any]]:
    """Decide, AFTER the selector, whether this turn's reply merges into the
    waiting ask-back question, reading the ticket's structured fields only.

    Returns the ticket to run when the reply merges (with the waiting
    question's object filled into khung.doi_tuong when the ticket names
    none), else None for a new question (the caller runs the ticket as-is;
    the waiting key is already deleted by the caller).

    Merge needs all of: a well-formed waiting item whose missing parameter
    is "khung_gio"; the reply inside het_han_phut and from the same factory;
    a data ticket for the same tool that carries a concrete time window for
    the missing parameter; and no different object: a ticket object that
    differs from the waiting question's object is a new question. The
    ticket normally also refers to the previous question
    (khung.tham_chieu_cau_truoc); without that reference it merges only as
    a window-only fill (GS E544): it must name no object at all and a
    waiting object must exist to fill in, and no ticket field — the
    reference flag included — is rewritten.

    Pure function: no LLM, no raw-sentence regex, no tool_selector call.
    A ticket that lacks a field the decision needs is a new question, and
    the missing field is logged; no extra LLM call is ever made.
    """
    if not isinstance(muc, dict):
        logger.info("[ChoBoSung] no merge: waiting item is not a dict")
        return None
    tool = str(muc.get("tool") or "").strip()
    cau_goc = str(muc.get("cau_goc") or "").strip()
    thieu = str(muc.get("thieu") or "").strip()
    if not tool or not cau_goc or thieu != "khung_gio":
        logger.info("[ChoBoSung] no merge: waiting item lacks tool/cau_goc or thieu=%s (not khung_gio)",
                    thieu or "?")
        return None
    luc = _parse_luc(muc.get("luc"))
    if luc is None:
        logger.info("[ChoBoSung] no merge: waiting item luc is unreadable")
        return None
    now = _parse_luc(bay_gio) if bay_gio is not None else _bay_gio_mac_dinh()
    if now is None:
        return None
    han = het_han_phut()
    tuoi_phut = (now - luc).total_seconds() / 60.0
    if tuoi_phut > han:
        # Expiry is only observable at the next turn (no timer), so both events are
        # logged here: the wait expired, and a reply arrived after it (+ whether that
        # reply's ticket carried a window, i.e. would have merged had it come in time).
        logger.info("[ChoBoSung] wait expired: tool=%s age=%.1f min limit=%s min", tool, tuoi_phut, han)
        logger.info("[ChoBoSung] late reply -> new question: has_time_window=%s",
                    _ticket_window(ticket) is not None)
        return None
    fm = str(nha_may or "").strip().upper()
    fg = str(nha_may_goc or "").strip().upper()
    if fm and fg and fm != fg:
        logger.info("[ChoBoSung] no merge: factory differs (%s != %s)", fm, fg)
        return None
    if not isinstance(ticket, dict):
        logger.info("[ChoBoSung] no merge: ticket is not a dict")
        return None
    kind = str(ticket.get("kind") or "").strip().lower()
    if kind != "data":
        logger.info("[ChoBoSung] no merge: ticket kind=%s (not data)", kind or "?")
        return None
    ticket_tool = str(ticket.get("tool") or "").strip()
    if not ticket_tool:
        logger.info("[ChoBoSung] no merge: ticket lacks field 'tool'")
        return None
    if ticket_tool != tool:
        logger.info("[ChoBoSung] no merge: ticket tool=%s differs from waiting tool=%s", ticket_tool, tool)
        return None
    khung = ticket.get("khung") if isinstance(ticket.get("khung"), dict) else {}
    if _ticket_window(ticket) is None:
        logger.info("[ChoBoSung] no merge: ticket carries no time window for the missing parameter")
        return None
    if khung.get("tham_chieu_cau_truoc") is not True:
        # GS E544 window-only fill: every gate above has already passed
        # (waiting item inside its expiry, same factory, a data ticket for
        # the same tool, a concrete window for the missing khung_gio slot).
        # A ticket that fills exactly that slot and names no object at all
        # merges by filling the waiting question's object; the ticket's own
        # fields are kept as they are, tham_chieu_cau_truoc included (never
        # rewritten). A ticket naming any object, or no waiting object to
        # fill, stays a new question.
        if khung.get("doi_tuong"):
            logger.info("[ChoBoSung] no merge: window-only ticket names an object, not a plain slot fill")
            return None
        if not (isinstance(doi_tuong_cho, list) and doi_tuong_cho):
            logger.info("[ChoBoSung] no merge: window-only ticket and no waiting object to fill")
            return None
        merged = dict(ticket)
        merged_khung = dict(khung)
        merged_khung["doi_tuong"] = [dict(d) for d in doi_tuong_cho if isinstance(d, dict)]
        merged["khung"] = merged_khung
        logger.info("[ChoBoSung] merged window-only reply into waiting question: tool=%s (kept waiting question object)", tool)
        return merged
    doi_tuong_phieu = khung.get("doi_tuong") or []
    if doi_tuong_phieu:
        cho = _norm_doi_tuong(doi_tuong_cho)
        if cho and _norm_doi_tuong(doi_tuong_phieu) != cho:
            logger.info("[ChoBoSung] no merge: ticket names a different object than the waiting question")
            return None
        logger.info("[ChoBoSung] merged reply into waiting question: tool=%s (object from ticket)", tool)
        return ticket
    if isinstance(doi_tuong_cho, list) and doi_tuong_cho:
        merged = dict(ticket)
        merged_khung = dict(khung)
        merged_khung["doi_tuong"] = [dict(d) for d in doi_tuong_cho if isinstance(d, dict)]
        merged["khung"] = merged_khung
        logger.info("[ChoBoSung] merged reply into waiting question: tool=%s (kept waiting question object)", tool)
        return merged
    logger.info("[ChoBoSung] merged reply into waiting question: tool=%s", tool)
    return ticket
