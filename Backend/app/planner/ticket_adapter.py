"""Adapter from the unified understanding ticket to the legacy select shape.

The ticket (ticket_schema.build_ticket_schema, SCHEMA-TONG-0611) is the one
flat contract the LLM fills in spec mode: every field present, one type per
field, empty shown as "" or []. The rest of the selector still reads the
PR-SCHEMA shape {loai_cau, tool, args, missing, phep_tinh, khung}, so this
module converts one into the other deterministically:

- loai_cau / tool / missing / phep_tinh are carried or renamed;
- args are rebuilt from the ticket plus tools.yaml (the tool's allowed
  group_by, the common arg keys and the per-tool extras), never copied
  blindly, so a ticket can never smuggle another tool's argument;
- khung is rebuilt field by field into the frame shape hieu_cau validates.

Scope keys that only exist on the ticket (huong_truy_vet, cung_lo) have no
legacy frame slot; they are routed to the arg destinations ticket_args
defines for them (huong, cung_lo), and the nhan/lo/serial object kinds go
to the code arg the same way. Any other scope key missing from ontology
khung.pham_vi is dropped with a warning, never silently. A scope key
declared multi_value in the ontology keeps every stated value (in ticket
order, duplicates removed) with one nguyen_van per kept value; a single
stated value stays a single string, and any other key keeps the old
behaviour where the later item overwrites the earlier one.
"""
import logging
import re
from typing import Any, Dict, List, Optional

from .follow_up_dims import read_dims_mode
from .time_expressions import safe_log_text

logger = logging.getLogger(__name__)

_TICKET_MARKERS = ("cong_cu", "chi_so", "doi_tuong", "pham_vi")
_THIEU_TO_MISSING = {"nha_may": "factory", "chu_de": "topic", "doi_tuong": "doi_tuong"}


def _first_number_text(text: str) -> str:
    """First run of digits in text, keeping one decimal separator
    ('.' or ','); '' when the text carries no digits."""
    out: List[str] = []
    seen_sep = False
    for ch in text:
        if ch.isdigit():
            out.append(ch)
        elif ch in ".," and out and not seen_sep:
            out.append(ch)
            seen_sep = True
        elif out:
            break
    return "".join(out).rstrip(".,")


def stated_count_limit(value: Any) -> Optional[int]:
    """Stated count limit of a sap_xep.so_luong_nguyen_van field value (GS E834).

    The field is a count limit only when its value yields one integer from
    digits; a bare comparative word ('most', 'highest', ...) carries no
    digits, so it is not a limit. No spelled-out number words are added:
    this repo has no spelled-number reader, so digits only. A decimal
    separator means the value is not one integer, so it yields None.
    ticket_args.py:443 has a similar digit loop; it is left unchanged.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if not isinstance(value, str):
        return None
    num = _first_number_text(value)
    if not num or "." in num or "," in num:
        return None
    return int(num)


def is_ticket(obj: Any) -> bool:
    """True for a raw ticket: it has loai_cau plus ticket-only fields and
    none of the legacy shape's tool/kind keys."""
    if not isinstance(obj, dict):
        return False
    if "tool" in obj or "kind" in obj:
        return False
    if not isinstance(obj.get("loai_cau"), str):
        return False
    return any(k in obj for k in _TICKET_MARKERS)


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _str_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [x for x in value if isinstance(x, str) and x]
    return []


def _scope_values(value: Any) -> List[str]:
    """One ticket scope item as a value list: a string is one value, a
    list is its string members, anything else is one empty value. The
    list is never empty, so a single-value item behaves exactly like the
    old single-string read."""
    if isinstance(value, list):
        out = [_str(v) for v in value]
        return out if out else [""]
    return [_str(value)]


class TicketConfigError(RuntimeError):
    """tools.yaml or ontology.yaml could not be read. A ticket converted
    against an empty config would silently lose its args, scope and time
    frame, so the conversion stops instead (E45 (e))."""


def _tools_doc() -> dict:
    try:
        from . import tool_selector
        doc = tool_selector._doc()
    except Exception as exc:
        raise TicketConfigError("tools.yaml unreadable: %s" % exc) from exc
    if not isinstance(doc, dict) or not doc:
        raise TicketConfigError("tools.yaml is empty or not a mapping")
    return doc


def _ontology_doc() -> dict:
    try:
        from .domain_registry import get_registry
        doc = get_registry()._doc
    except Exception as exc:
        raise TicketConfigError("ontology.yaml unreadable: %s" % exc) from exc
    if not isinstance(doc, dict) or not doc:
        raise TicketConfigError("ontology.yaml is empty or not a mapping")
    return doc


def _allowed_arg_keys(tools_doc: dict, tool_name: str) -> set:
    keys = set((tools_doc.get("common_args") or {}).keys())
    for tool in tools_doc.get("tools") or []:
        if isinstance(tool, dict) and tool.get("name") == tool_name:
            keys.update((tool.get("extra") or {}).keys())
    keys.add("group_by")
    return keys


_TIME_COPY_FIELDS = ("don_vi", "vi_tri", "ngay_tuan", "so_nguyen_van", "ngay_nguyen_van",
                     "thang_nguyen_van", "nam_nguyen_van", "chot", "bat_dau", "ket_thuc",
                     "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van",
                     "ca_nguyen_van")
_TICKET_ONLY_SCOPE = ("huong_truy_vet", "cung_lo")
# E900: the engine key 'now' ('now', '\uC9C0\uAE08', 'bay gio') reads
# as today, like 'today'.
_RELATIVE_KEYS = ("yesterday", "today", "tomorrow", "day_before_yesterday", "now")


def _today() -> Any:
    try:
        from app.dw.gio_vn import hom_nay
        return hom_nay()
    except Exception as exc:
        logger.warning("[TicketAdapter] khong lay duoc ngay VN hien tai: %s", exc)
        return None


def _frame_range(frame: dict, today: Any) -> Optional[tuple]:
    """(from, to) ISO strings a ky_lich/ngay_ten sub-frame computes to,
    via the time engine's own range functions; None when uncomputable."""
    from . import kieu_thoi_gian as kt
    rg = None
    if frame.get("kieu") == "ky_lich":
        rg = kt._ky_lich_range(frame.get("don_vi"), frame.get("vi_tri"), today)
    elif frame.get("kieu") == "ngay_ten":
        for rule in ("qua_khu_gan_nhat", "gan_nhat_hai_phia"):
            rg = kt._ngay_ten_range(frame, today, False, rule)
            if rg:
                break
    if not rg:
        return None
    return (rg[0].isoformat(), rg[1].isoformat())


def _parse_time_span(text: str) -> Optional[Dict[str, Any]]:
    """Legacy sub-frame for one verbatim time span (a khoang endpoint),
    read by the existing time engine (time_expressions.hieu_thoi_gian).
    The span must be read as exactly one whole period: a relative
    calendar span becomes a ky_lich sub-frame only when the engine's
    rule is a relative one and a (don_vi, vi_tri) pair reproduces its
    exact range; a named span becomes a ngay_ten sub-frame only when
    the engine's own ngay_ten reader reproduces the same range. When
    the engine cannot read the span, or the legacy grammar has no slot
    for it (a named quarter), None is returned — no frame is fabricated
    from the span's characters."""
    text = text.strip()
    today = _today()
    if not text or today is None:
        return None
    try:
        from .time_expressions import hieu_thoi_gian
        spans = [x for x in hieu_thoi_gian(text, today)
                 if isinstance(x, dict) and x.get("loai") == "moc"
                 and tuple(x.get("span") or ()) == (0, len(text))]
        if len(spans) != 1:
            return None
        el = spans[0]
        want = (el.get("from"), el.get("to"))
        key = str(el.get("key") or "")
        don_vi = el.get("do_chi_tiet")
        if key.startswith(("last_", "this_")) or key in _RELATIVE_KEYS:
            for vi_tri in ("nay", "truoc", "truoc_nua"):
                sub = {"kieu": "ky_lich", "nguyen_van": text,
                       "don_vi": don_vi, "vi_tri": vi_tri}
                if _frame_range(sub, today) == want:
                    return sub
        field = {"ngay": "ngay_nguyen_van", "thang": "thang_nguyen_van",
                 "nam": "nam_nguyen_van"}.get(don_vi or "")
        if field:
            sub = {"kieu": "ngay_ten", "nguyen_van": text, field: text}
            if _frame_range(sub, today) == want:
                return sub
        return None
    except Exception as exc:
        logger.warning("[TicketAdapter] loi doc cum thoi gian %r: %s", safe_log_text(text), exc)
        return None


def _year_words() -> frozenset:
    """Single-token year markers from the ontology dimensions.year
    synonyms (the same source the domain registry reads); an empty set
    when the config cannot be read, so the bare-year gate below then
    accepts bare digits only. No year word is written in code here."""
    try:
        doc = _ontology_doc()
        spec = (doc.get("dimensions") or {}).get("year") or {}
        words = [str(w).strip() for w in (spec.get("synonyms") or [])
                 if isinstance(w, str)]
    except Exception:
        words = []
    # "yearly" is an adverb in that list, not a year marker.
    return frozenset(w.lower() for w in words
                     if w and " " not in w and w.lower() != "yearly")


def _yw_alt() -> str:
    words = sorted(_year_words(), key=len, reverse=True)
    return "|".join(re.escape(w) for w in words)


def _ytok_re():
    alt = _yw_alt()
    if alt:
        return re.compile(r"(?:%s\s*)?(?P<y>(?:19|20)\d{2})(?!\d)(?:\s*%s)?" % (alt, alt), re.I)
    return re.compile(r"(?P<y>(?:19|20)\d{2})(?!\d)")


def _ytail_re():
    alt = _yw_alt()
    if alt:
        return re.compile(r"(?:%s\s*)?(?:19|20)\d{2}(?:\s*%s)?\s*$" % (alt, alt), re.I)
    return re.compile(r"(?:19|20)\d{2}\s*$")


def _bare_year_subframe(text: str) -> Optional[Dict[str, Any]]:
    """A khoang endpoint that is exactly one year, as a ngay_ten
    sub-frame in the same shape the engine branch of _parse_time_span
    builds for a year with its word ('nam 2025'): {kieu: ngay_ten,
    nguyen_van: text, nam_nguyen_van: text}. The value is exactly four
    digits (19xx/20xx), optionally with one year word from
    _year_words() before or after it, attached or spaced. Anything
    else (short/long digits, extra words, a trailing letter) returns
    None. The candidate is accepted only when _frame_range reproduces
    the whole year, so the frame is engine-verified, never guessed
    from characters. Callers must use this only on a khoang endpoint
    field value, never on a whole question or another field."""
    text = text.strip()
    today = _today()
    if not text or today is None:
        return None
    words = sorted(_year_words(), key=len, reverse=True)
    word = "(?:%s)" % "|".join(re.escape(w) for w in words) if words else None
    if word:
        pat = (r"(?:(?P<pre>%s)\s*)?(?P<y>(?:19|20)\d{2})"
               r"(?:\s*(?P<post>%s))?" % (word, word))
    else:
        pat = r"(?P<y>(?:19|20)\d{2})"
    m = re.fullmatch(pat, text, re.IGNORECASE)
    if m is None or (m.groupdict().get("pre") and m.groupdict().get("post")):
        return None
    year = m.group("y")
    sub = {"kieu": "ngay_ten", "nguyen_van": text, "nam_nguyen_van": text}
    if _frame_range(sub, today) == ("%s-01-01" % year, "%s-12-31" % year):
        return sub
    return None


def _moc_subframe(flat: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """The moc sub-frame of a tu_moc_den_nay ticket. The descriptor
    fields say WHICH start point (ky_lich don_vi/vi_tri or a named
    date); its verbatim is the matching span the time engine finds
    inside the ticket's own nguyen_van phrase — never the whole phrase
    and never a guess. No descriptor fields, or no engine span with
    the same start point: no moc is built (REVIEW-GS-1 item 2)."""
    phrase = flat.get("nguyen_van", "")
    cands: List[Dict[str, Any]] = []
    if flat.get("don_vi") or flat.get("vi_tri"):
        cands.append({"kieu": "ky_lich", "don_vi": flat.get("don_vi", ""),
                      "vi_tri": flat.get("vi_tri", "")})
    if any(flat.get(k) for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van")):
        cand = {"kieu": "ngay_ten"}
        for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van"):
            if flat.get(k):
                cand[k] = flat[k]
        cands.append(cand)
    today = _today()
    if not cands or not phrase or today is None:
        return None
    try:
        from .time_expressions import hieu_thoi_gian
        # The engine reads a whole 'from X to now' phrase as one span
        # ending today, so the start point is located by scanning the
        # phrase's word-boundary prefixes, shortest first. A prefix moc
        # names the descriptor's start point when its start IS the
        # descriptor's start: its end is the descriptor's own end for a
        # whole past period, or today for the start of a period that is
        # still running — the moc is a start point, not a full period.
        # A descriptor that computes no range (a unit with no position)
        # is skipped, so a named-date descriptor the ticket also
        # carries still gets its chance.
        words = phrase.split(" ")
        for cand in cands:
            rng = _frame_range(cand, today)
            if rng is None:
                continue
            for n in range(1, len(words) + 1):
                for el in hieu_thoi_gian(" ".join(words[:n]), today):
                    if (isinstance(el, dict) and el.get("loai") == "moc"
                            and el.get("from") == rng[0]
                            and el.get("to") in (rng[1], today.isoformat())
                            and el.get("text")):
                        cand["nguyen_van"] = el["text"]
                        if cand["kieu"] == "ngay_ten":
                            # Sync the named fields to the matched span
                            # ONLY when the span still names the same
                            # period: a relative span ("from the start of
                            # the month") matched by start point carries
                            # no month identity, and overwriting with it
                            # would destroy the descriptor's own field.
                            _orig = {k: cand[k] for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van") if k in cand}
                            for k in _orig:
                                cand[k] = el["text"]
                            if _frame_range(cand, today) != rng:
                                cand.update(_orig)
                        return cand
        return None
    except Exception as exc:
        logger.warning("[TicketAdapter] loi dung moc tu_moc tu %r: %s", safe_log_text(phrase), exc)
        return None


def _khoang_moc_subframe(flat: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Rebuild a khoang ticket as tu_moc_den_nay when it is one in
    substance: its endpoints did not parse (a "start of <period>" start
    and an "until now" end are not khoang endpoints), but the time
    engine reads the ticket's whole nguyen_van as ONE since-* moc span.
    The moc is the period sub-frame parsed from a word-boundary suffix
    of the start endpoint's own verbatim whose engine start equals the
    whole span's start — engine-verified at both steps, never guessed
    from characters. Anything else keeps the khoang as sent."""
    phrase = flat.get("nguyen_van", "")
    tu_text = flat.get("tu_nguyen_van", "")
    today = _today()
    if not phrase or not tu_text or today is None:
        return None
    try:
        from .time_expressions import hieu_thoi_gian
        whole = [x for x in hieu_thoi_gian(phrase, today)
                 if isinstance(x, dict) and x.get("loai") == "moc"
                 and tuple(x.get("span") or ()) == (0, len(phrase))
                 and str(x.get("key") or "").startswith("since_")]
        if len(whole) != 1:
            return None
        want_from = whole[0].get("from")
        words = tu_text.split(" ")
        for n in range(1, len(words)):
            suffix = " ".join(words[n:])
            spans = [x for x in hieu_thoi_gian(suffix, today)
                     if isinstance(x, dict) and x.get("loai") == "moc"
                     and tuple(x.get("span") or ()) == (0, len(suffix))
                     and x.get("from") == want_from]
            if len(spans) == 1:
                sub = _parse_time_span(suffix)
                if sub:
                    return sub
        return None
    except Exception as exc:
        logger.warning("[TicketAdapter] loi dung moc tu khoang %r: %s", safe_log_text(phrase), exc)
        return None


def _kind_owned_fields(bang: dict, kieu: str) -> set:
    """Flat ticket fields the legacy kind owns, from ontology
    khung.thoi_gian_kieu: the kind's enum fields plus its allowed
    verbatim fields. Falls back to nguyen_van only when the kind is
    unknown to the config."""
    dac = bang.get(kieu) if isinstance(bang.get(kieu), dict) else {}
    owned = set()
    for key, val in dac.items():
        if key == "nguyen_van_cho_phep" and isinstance(val, list):
            owned.update(x for x in val if isinstance(x, str))
        elif isinstance(val, list):
            owned.add(key)
    return owned or {"nguyen_van"}


def _span_in_phrase(span: str, phrase: str) -> bool:
    """True when span occurs in phrase, comparing through the single
    domain-model normalizer dw/mo_hinh_mien.ten_chuan (GS E808(1),
    option (a)): case- and accent-insensitive, extra whitespace
    collapses, so it is not an overlay word. The span check still
    rejects every word that is not in the sentence (the folding the
    span checks in hieu_cau apply to the raw sentence; the adapter
    holds only the frame's own period phrase, so that phrase is the
    anchor available here)."""
    from app.dw.mo_hinh_mien import ten_chuan

    folded_span = ten_chuan(span, strip_diacritics=True)
    return bool(folded_span) and folded_span in ten_chuan(phrase, strip_diacritics=True)


def _morning_start(out: Dict[str, Any]) -> None:
    """Canonicalize a trong_ngay start that names only the morning.

    The time engine itself reads an hour-start whose verbatim is only a
    morning day-part as a shift start (kieu_thoi_gian._doi_trong_ngay),
    but consumers that key on bat_dau alone (the symbolic time window,
    tier 4) never see that reading, and a missing bat_dau makes the
    frame check drop the whole period. When neither the frame's hour
    verbatim nor its own phrase carries an explicit clock hour and the
    day-part named is the morning one, the start IS the shift start:
    bat_dau becomes dau_ca and a morning-only hour verbatim is dropped.
    An explicit hour (a verbatim the engine's hour parser reads) keeps
    the gio start, and any other day-part is left alone. A morning of
    today with no end mark ends now: the frame check requires both
    marks, and _day_span_default (which would complete an empty start)
    exits once bat_dau is set, so the end is completed here as bay_gio,
    the same end the already-marked morning frames carry. A morning of
    another day has no "now" end and is left exactly as sent."""
    bat = out.get("bat_dau") or ""
    if bat == "dau_ca" or bat not in ("gio", "dau_ngay_lam_viec", ""):
        return
    gio_text = out.get("gio_bat_dau_nguyen_van") or ""
    try:
        from .kieu_thoi_gian import _parse_gio, day_part_kind
        if gio_text and _parse_gio(gio_text) is not None:
            return
        part = day_part_kind(gio_text) if gio_text else None
        if part is None:
            part = day_part_kind(out.get("nguyen_van") or "")
    except Exception as exc:
        logger.warning("[TicketAdapter] khong doc duoc buoi cua khung trong_ngay: %s", exc)
        return
    if part != "sang":
        return
    if gio_text and not _span_in_phrase(gio_text, out.get("nguyen_van") or ""):
        # KHOAN-E774 (GS E774, K2-c): the morning span is popped below, so
        # it must be the asker's own words. A span that is not part of the
        # frame's own period phrase is left exactly as sent (bat_dau stays
        # the hour mark _hour_marks set, the verbatim stays) for the frame
        # check and the E721 (6) decision in hieu_cau, instead of being
        # silently turned into a shift start here.
        return
    out["bat_dau"] = "dau_ca"
    out.pop("gio_bat_dau_nguyen_van", None)
    if not out.get("ket_thuc") and (out.get("ngay") or {}).get("vi_tri") == "nay":
        out["ket_thuc"] = "bay_gio"


def _hour_marks(out: Dict[str, Any]) -> None:
    """Mark an empty trong_ngay start or end as an hour mark when the frame carries its hour verbatim (3.1, GS E192).

    The hour verbatims (gio_bat_dau_nguyen_van / gio_ket_thuc_nguyen_van)
    belong only to an hour mark, and hieu_cau keeps them only when they are
    the user's own words. A ticket that copied the hour ("7h toi") but left
    the mark empty lost its whole period: the empty start blocked the
    today default, the frame check dropped the frame and the turn silently
    inherited the previous turn's period (DO E192, '7h toi den gio' at
    16:40). The verbatim is the evidence, so the mark becomes gio and the
    time engine reads the hour: a readable future hour asks back, an
    unreadable one asks back (gio_la), a morning-only word turns into the
    shift start (_morning_start). Marks already set are never changed."""
    if not out.get("bat_dau") and out.get("gio_bat_dau_nguyen_van"):
        out["bat_dau"] = "gio"
    if not out.get("ket_thuc") and out.get("gio_ket_thuc_nguyen_van"):
        out["ket_thuc"] = "gio"


def _until_now_today(out: Dict[str, Any]) -> None:
    """Give today to a trong_ngay frame that ends "now" and names no day (3.1a).

    The frame check requires ngay on a trong_ngay frame, so a ticket with
    the user's own phrase, a start mark and an "until now" end, but an
    empty day position, lost its whole period (CT1211-04 at 21:30:
    "7h toi den gio" -> ask-back for a window). An interval ending now
    lies on today (owner 12/11: "7h toi den gio" = 19:00 -> the moment
    asked). Only structured fields are read; a frame without the user's
    phrase or without a start mark is left as sent (GS E105 basis)."""
    if out.get("ngay") or not out.get("nguyen_van") or not out.get("bat_dau"):
        return
    if out.get("ket_thuc") != "bay_gio":
        return
    out["ngay"] = {"vi_tri": "nay"}


def _day_span_default(out: Dict[str, Any], co_chi_so: bool = False,
                      tiep_noi: bool = False) -> None:
    """Complete a trong_ngay frame that names today and no start mark.

    The frame check requires both marks of a trong_ngay frame, so a
    ticket that declares today (ngay vi_tri=nay) with an empty start —
    and no end other than "until now" — lost its whole period and the
    turn asked back for a period the user had already named. Such a
    frame is the working day so far, which the time engine itself
    reads as dau_ngay_lam_viec -> bay_gio (its fixed day start to now);
    those are the marks a fully marked frame for the same words
    carries. A frame naming an hour start, an end-of-shift end, or a
    day other than today is left exactly as sent.

    GS E105: the completion needs a basis. It runs only when the
    ticket carries the user's own period phrase (nguyen_van), or when
    the ticket carries no figure metric at all — the shape the model
    declares for a current-state question under the narrowed rule
    (owner Q2). A figure question (a chi_so is present) with no period
    phrase has no basis: nothing is completed, the frame check drops
    the unmarked frame and the period ask-back runs (hard rule 6).
    A continuation ticket (tiep_noi) never mints a basis here: it
    inherits its question — figure and period status included — from
    the turn it continues, so a fresh today is not declared for it."""
    if out.get("bat_dau"):
        return
    if tiep_noi:
        return
    if not out.get("nguyen_van") and co_chi_so:
        return
    if (out.get("ngay") or {}).get("vi_tri") != "nay":
        return
    if out.get("ket_thuc") not in (None, "", "bay_gio"):
        return
    out["bat_dau"] = "dau_ngay_lam_viec"
    out["ket_thuc"] = "bay_gio"


_VALUE_FIELDS = ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van",
                "tu_nguyen_van", "den_nguyen_van", "gio_bat_dau_nguyen_van",
                "gio_ket_thuc_nguyen_van")

# Value fields a kind's structural branch already consumes from the flat
# ticket, so they are not stray for that kind: tu_moc_den_nay reads the
# named-date fields into its moc sub-frame (_moc_subframe); khoang reads
# its endpoints through _parse_time_span / _khoang_moc_subframe.
_STRUCTURE_CONSUMED_VALUE_FIELDS = {
    "tu_moc_den_nay": frozenset(("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van")),
    "khoang": frozenset(("tu_nguyen_van", "den_nguyen_van")),
}


def _standalone_digit(value: str, cau_chuan: str) -> bool:
    """A one-digit value occurs as its own digit token in the question:
    the digit itself, with no digit on either side. Only digits bound
    the token: a letter next to the digit does not ('8' in '8' plus the
    Korean day particle, or 'line8', is really in the question), while a digit next to it does
    ('8' in '18' is part of another number, not the value)."""
    return re.search(r"(?<!\d)" + re.escape(value) + r"(?!\d)", cau_chuan) is not None


def _stray_value_field(flat: Dict[str, str], owned: set, kieu: str,
                       question: Optional[str] = None,
                       extra_consumed=frozenset()) -> Optional[str]:
    """First value field the frame carries but its kind neither owns nor
    consumes structurally, or None. A non-empty verbatim value (a day, a
    month, a year, an endpoint, an hour) that belongs to another kind is
    evidence the frame mixes two periods: silently dropping it would let
    the frame answer for a period the user never stated. Only a stray
    value that is also a substring of the question counts
    (hieu_cau._la_chuoi_con): a value the model invented is dropped
    silently like the base, and with no question there is nothing to
    check the value against, so the base drop applies. A one-digit value
    can never anchor through _la_chuoi_con (its shortest cluster is two
    characters), so it anchors through _standalone_digit instead: the
    digit as its own token in the normalized question. Longer values
    anchor as before."""
    if not question:
        return None
    from .hieu_cau import _bo_dau, _chuan, _la_chuoi_con
    consumed = _STRUCTURE_CONSUMED_VALUE_FIELDS.get(kieu, frozenset()) | frozenset(extra_consumed)
    cau_chuan = _chuan(question)
    for field in _VALUE_FIELDS:
        if flat.get(field) and field not in owned and field not in consumed:
            value = flat[field].strip()
            if len(value) == 1 and value.isdigit():
                if _standalone_digit(value, cau_chuan):
                    return field
            elif _la_chuoi_con(value, cau_chuan, _bo_dau(cau_chuan)) is not None:
                return field
    return None


_SUBFRAME_KEYS = ("ngay", "moc", "tu", "den")

# Nested sub-frames a kind's structural branch already consumes, so they
# are not stray for that kind: trong_ngay/ca carry their day in ngay
# (rebuilt from vi_tri), tu_moc_den_nay builds its moc, khoang reads its
# tu/den endpoints.
_STRUCTURE_CONSUMED_SUBFRAMES = {
    "trong_ngay": frozenset(("ngay",)),
    "ca": frozenset(("ngay",)),
    "tu_moc_den_nay": frozenset(("moc",)),
    "khoang": frozenset(("tu", "den")),
}


def _stray_subframe(thoi_gian: dict, kieu: str) -> Optional[str]:
    """First nested sub-frame key the ticket carries but the kind does
    not consume structurally, or None. The flat rebuild in
    _legacy_thoi_gian keeps only string values, so a nested frame (a
    named day inside a calendar period) would vanish before the frame
    check and the E721 decision could see it: dropping it would widen
    the period (a lost day -> the whole month), which GS E721 class (2)
    answers with khong_ro, never the wider period."""
    consumed = _STRUCTURE_CONSUMED_SUBFRAMES.get(kieu, frozenset())
    for key in _SUBFRAME_KEYS:
        if key not in consumed and isinstance(thoi_gian.get(key), dict) and thoi_gian.get(key):
            return key
    return None


def _single_period_subframe(text: str) -> Optional[Dict[str, Any]]:
    """One named period as a legacy sub-frame, engine-verified.

    _parse_time_span first: a period the legacy grammar has a slot for
    (a named month, a relative span) comes back with its field. A named
    quarter has no slot there, but the legacy range reader still reads
    it from the verbatim alone (_ngay_ten_range through
    _relative_period_range), so a verbatim-only ngay_ten sub-frame is
    accepted ONLY when the time engine reads the whole text as exactly
    one moc span AND _frame_range reproduces that same range. Anything
    else returns None: no frame is fabricated from the text's
    characters, and a quarter the range reader cannot place (no year,
    like the E687 'quy 3' endpoint) stays unreadable.
    """
    sub = _parse_time_span(text)
    if sub is not None:
        return sub
    text = text.strip()
    today = _today()
    if not text or today is None:
        return None
    try:
        from .time_expressions import hieu_thoi_gian
        spans = [x for x in hieu_thoi_gian(text, today)
                 if isinstance(x, dict) and x.get("loai") == "moc"
                 and tuple(x.get("span") or ()) == (0, len(text))]
        if len(spans) != 1:
            return None
        want = (spans[0].get("from"), spans[0].get("to"))
        cand = {"kieu": "ngay_ten", "nguyen_van": text}
        if _frame_range(cand, today) == want:
            return cand
        return None
    except Exception as exc:
        logger.warning("[TicketAdapter] loi doc mot ky %r: %s", safe_log_text(text), exc)
        return None


def _endpoint_subframe(token_text: str, year: Optional[int], year_text: str) -> Optional[Dict[str, Any]]:
    """One listed period as a sub-frame: its own token text plus the year.

    The year rides in the form the ticket itself uses (the year field's
    own words), tried after the token and before it, because Korean
    writes the year first ('2025... 1...') while Vietnamese and English
    write it after ('quy 1 nam 2025', 'Q1 2025'). A token that already
    carries its year ('11/2025') is tried bare. Every candidate must
    verify through _single_period_subframe; the first that does wins,
    otherwise None.
    """
    cands = []
    try:
        from .time_expressions import _DUOI_NAM_KY
        has_year = _DUOI_NAM_KY.search(token_text) is not None
    except Exception:
        has_year = False
    if not has_year:
        if year_text:
            cands.append(token_text + " " + year_text)
            cands.append(year_text + " " + token_text)
        elif year is not None:
            cands.append(token_text + " " + str(year))
            cands.append(str(year) + " " + token_text)
    cands.append(token_text)
    for cand in cands:
        sub = _single_period_subframe(cand)
        if sub is not None:
            return sub
    return None



def _contiguous_endpoint(token_text: str, year: Optional[int], year_text: str,
                         unit: str, verified: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One listed period rebuilt from contiguous substrings (GS E856 V2).

    kiem_khung (contract C1) drops a khoang whose endpoint verbatim is
    not a continuous substring of the question, so an endpoint verified
    as 'thang 2 nam 2025' cannot ride the merged khoang: its pieces
    live on both sides of the other endpoint in the ticket phrase. The
    rebuild keeps only ticket-phrase substrings: the token text itself,
    the unit field for a month token (a quarter is not a month, so no
    thang_nguyen_van is written for it), and the ticket's year field
    (or the bare year when the ticket carries no year words). A token
    already carrying its year keeps its verified sub-frame: its verbatim
    is the token itself. The caller checks the rebuilt frame computes
    exactly the verified range; anything else asks back.
    """
    try:
        from .time_expressions import _DUOI_NAM_KY
        has_year = _DUOI_NAM_KY.search(token_text) is not None
    except Exception:
        has_year = False
    if has_year:
        return verified
    sub: Dict[str, Any] = {"kieu": "ngay_ten", "nguyen_van": token_text}
    if unit == "thang":
        sub["thang_nguyen_van"] = token_text
    if year_text:
        sub["nam_nguyen_van"] = year_text
    elif year is not None:
        sub["nam_nguyen_van"] = str(year)
    return sub


def _ask_back_frame(flat: Dict[str, str]) -> Dict[str, Any]:
    """{"kieu": "khong_ro"} carrying the ticket phrase, as the stray branch does."""
    out: Dict[str, Any] = {"kieu": "khong_ro"}
    if flat.get("nguyen_van"):
        out["nguyen_van"] = flat["nguyen_van"]
    return out


# The ticket fields _listed_periods reads (the shared year comes from
# nam_nguyen_van, the period tokens from nguyen_van / thang_nguyen_van).
# When _period_list_frame settles a ticket, exactly these fields are
# consumed by it, so _legacy_thoi_gian does not count them as stray
# (GS E949 A1Q2: a ky_lich listed-quarter ticket carrying its year in
# the separate nam_nguyen_van field merged like the same ticket with
# the year inside nguyen_van). Any other value field stays stray.
_LISTED_PERIOD_FIELDS = ("nguyen_van", "thang_nguyen_van", "nam_nguyen_van")


def _cluster_consumed_fields(flat: Dict[str, str]) -> set:
    """Value fields whose value belongs to the very period cluster the
    frame itself reads, so they are consumed, not stray (GS E970 (2)).

    A year field is consumed when every year it names also appears in
    the ticket's other time fields (the phrase or an endpoint carries
    the same year: the field only repeats the cluster's shared year).
    A month field is consumed when every month it lists is one of the
    periods the frame's own texts name (the phrase plus the khoang
    endpoints, read with _listed_periods): the field only restates the
    listed cluster. A value naming a period or a year outside that
    cluster stays stray, exactly as the base.
    """
    out = set()
    nam = flat.get("nam_nguyen_van", "")
    if nam:
        yrs = set(re.findall(r"(?:19|20)\d{2}", nam))
        others = " ".join(v for k, v in flat.items() if k != "nam_nguyen_van")
        if yrs and yrs <= set(re.findall(r"(?:19|20)\d{2}", others)):
            out.add("nam_nguyen_van")
    thang = flat.get("thang_nguyen_van", "")
    if thang:
        joined = " ".join(flat.get(f, "") for f in
                           ("nguyen_van", "tu_nguyen_van", "den_nguyen_van"))
        cluster = _listed_periods({"nguyen_van": joined, "nam_nguyen_van": nam})
        solo = _listed_periods({"nguyen_van": thang, "nam_nguyen_van": nam})
        cpairs = {(y, n) for u, pairs, _p, _t in cluster if u == "thang"
                  for (y, n) in pairs}
        spairs = {(y, n) for u, pairs, _p, _t in solo if u == "thang"
                  for (y, n) in pairs}
        if spairs and all(n in {cn for _cy, cn in cpairs} and
                          (y is None or (y, n) in cpairs or (None, n) in cpairs)
                          for (y, n) in spairs):
            out.add("thang_nguyen_van")
    return out


def _range_unit(rg) -> Optional[str]:
    """The unit of a range that is exactly one aligned calendar period
    (a whole month, a whole quarter, a whole year), else None. Read off
    the real dates only: the range starts on a period boundary and ends
    on the last day of a month."""
    from datetime import date as _date, timedelta as _timedelta
    try:
        a = _date.fromisoformat(rg[0])
        b = _date.fromisoformat(rg[1])
    except Exception:
        return None
    if a.day != 1 or (b + _timedelta(days=1)).day != 1:
        return None
    months = (b.year - a.year) * 12 + (b.month - a.month) + 1
    if months == 1:
        return "thang"
    if months == 3 and a.month in (1, 4, 7, 10):
        return "quy"
    if months == 12 and a.month == 1:
        return "nam"
    return None


def _khoang_endpoint_unit(flat: Dict[str, str]) -> Optional[str]:
    """The shared unit when a khoang's two endpoints are two distinct
    contiguous single periods of one unit (GS E970 (1) / GS E971 (2):
    the linked comparison shape is one range split by that unit), else
    None. Endpoint ranges come from the shared endpoint readers."""
    from datetime import date as _date, timedelta as _timedelta
    today = _today()
    if today is None:
        return None

    def _ep_range(text):
        rg = _khoang_endpoint_range(text, today)
        if rg is not None:
            return rg
        # An endpoint naming a period without its year (a bare quarter
        # token has no single-period frame) reads with the ticket's own
        # shared year segment, through the shared endpoint builder.
        try:
            from .time_expressions import _DUOI_NAM_KY
            _m = _DUOI_NAM_KY.search(flat.get("nguyen_van", "") + " " +
                                     flat.get("tu_nguyen_van", "") + " " +
                                     flat.get("den_nguyen_van", ""))
        except Exception:
            _m = None
        if _m is None:
            return None
        sub = _endpoint_subframe(text, int(_m.group("y")), _m.group(0).strip())
        return _frame_range(sub, today) if sub is not None else None

    tu = _ep_range(flat.get("tu_nguyen_van", ""))
    den = _ep_range(flat.get("den_nguyen_van", ""))
    if tu is None or den is None or tu == den:
        return None
    unit = _range_unit(tu)
    if unit is None or unit != _range_unit(den):
        return None
    lo, hi = sorted((tu, den))
    if _date.fromisoformat(lo[1]) + _timedelta(days=1) != _date.fromisoformat(hi[0]):
        return None
    return unit


def _merged_period_unit(flat: Dict[str, str]) -> Optional[str]:
    """The unit a no-split-context ticket merges several periods of,
    or None: a listed-period ticket settled into one khoang by
    _period_list_frame carries the listed unit; a khoang carries the
    unit of its two contiguous single-period endpoints. A single
    period, or a range that is not whole periods, yields None, so the
    ticket keeps the base arguments byte for byte."""
    kieu = flat.get("kieu", "")
    if kieu in ("ngay_ten", "ky_lich"):
        merged = _period_list_frame(flat, kieu)
        if isinstance(merged, dict) and merged.get("kieu") == "khoang":
            listed = _listed_periods(flat)
            if len(listed) == 1:
                return listed[0][0]
        return None
    if kieu == "khoang":
        return _khoang_endpoint_unit(flat)
    return None


def _listed_periods(flat: Dict[str, str]):
    """Distinct (year, number) pairs of one unit named in the ticket fields.

    Returns one entry per unit with at least two distinct periods:
    (unit, pairs, phrase, tokens), where pairs maps (year, n) to the
    token text first seen for it, phrase is the field text holding the
    most tokens of that unit, and tokens are that phrase's matches in
    written order. A unit naming only one period, or a period repeated
    in two fields, yields no entry. Per-token year comes from a year
    written inside the token ('11/2025'), then from a year right after
    it ('Q1 2025'), then from the shared year of nam_nguyen_van (else
    the phrases), read with the engine's own year parser. Reads only
    the ticket's nguyen_van / thang_nguyen_van / nam_nguyen_van.
    """
    try:
        from .time_expressions import _DUOI_NAM_KY, _NAM_SAU_TOK, _TOK_QUY, _TOK_THANG, _so_ky
        from . import kieu_thoi_gian as kt
    except Exception as exc:
        logger.warning("[TicketAdapter] khong doc duoc cau hinh ky: %s", exc)
        return []
    try:
        shared_year = None
        for src in (flat.get("nam_nguyen_van", ""), flat.get("nguyen_van", ""), flat.get("thang_nguyen_van", "")):
            if not src:
                continue
            try:
                year = kt._parse_truong(src, "nam").get("nam")
            except Exception:
                year = None
            if isinstance(year, int):
                shared_year = year
                break
        texts = [flat.get("nguyen_van", ""), flat.get("thang_nguyen_van", "")]
        # GS E950 A1Q3 (3b): a separate year field carrying more than one
        # year ('nam 2025 va nam 2026') gives its years to the listed
        # periods in written order, for a period token that carries no
        # year of its own; a single year keeps the shared-year path.
        _nsrc = flat.get("nam_nguyen_van", "")
        field_yrs = [int(s) for s in re.findall(r"(?:19|20)\d{2}", _nsrc)]
        found = []
        for unit, pat, limit in (("quy", _TOK_QUY, 4), ("thang", _TOK_THANG, 12)):
            pairs = {}
            per_text = []
            for text in texts:
                toks = []
                unnamed = 0
                for m in pat.finditer(text):
                    n = _so_ky(m, unit)
                    if not isinstance(n, int) or not 1 <= n <= limit:
                        continue
                    year = None
                    token_text = m.group(0)
                    ym = _DUOI_NAM_KY.search(m.group(0))
                    if ym:
                        year = int(ym.group("y"))
                    else:
                        ym = _NAM_SAU_TOK.match(text, m.end())
                        if ym:
                            year = int(ym.group("y"))
                            if ym.group(0).strip().startswith("/"):
                                # A slash year is part of the token as
                                # written ('thang 12/2025'); keep it so the
                                # endpoint rebuild reads the same period.
                                token_text = text[m.start():ym.end()].strip()
                    if year is None:
                        # A year written right before the token (the
                        # Korean order) is that token's own year.
                        _pre = None
                        for _pm in re.finditer(r"(?:19|20)\d{2}(?:\s*\ub144)?", text[:m.start()]):
                            _pre = _pm
                        if _pre is not None and not text[_pre.end():m.start()].strip():
                            year = int(_pre.group(0)[:4])
                    if year is None and len(field_yrs) > 1 and unnamed < len(field_yrs):
                        year = field_yrs[unnamed]
                        unnamed += 1
                    if year is None:
                        year = shared_year
                    pairs.setdefault((year, n), token_text)
                    toks.append((m, n, year))
                per_text.append(toks)
            if len(pairs) < 2:
                continue
            phrase, toks = max(zip(texts, per_text), key=lambda tp: len(tp[1]))
            found.append((unit, pairs, phrase, toks))
        # GS E950 A1Q3: listed years are periods of the unit 'nam'. A year
        # already consumed as the suffix of a quarter/month token (its
        # token span extended by the year segment right after it) is not
        # a listed year; the remaining standalone year mentions are.
        tok_nam = _ytok_re()
        pairs = {}
        per_text = []
        for text in texts:
            masked = []
            for pat in (_TOK_QUY, _TOK_THANG):
                for m in pat.finditer(text):
                    start = m.start()
                    end = m.end()
                    ym = _NAM_SAU_TOK.match(text, end)
                    if ym:
                        end = ym.end()
                    pre = _ytail_re().search(text[:start])
                    if pre:
                        start = pre.start()
                    masked.append((start, end))
            toks = []
            for m in tok_nam.finditer(text):
                if any(a <= m.start() < b for a, b in masked):
                    continue
                if m.start() > 0 and text[m.start() - 1] in "/-.":
                    continue
                y = int(m.group("y"))
                pairs.setdefault((y, y), m.group(0).strip())
                toks.append((m, y, y))
            per_text.append(toks)
        if len(pairs) >= 2:
            phrase, toks = max(zip(texts, per_text), key=lambda tp: len(tp[1]))
            found.append(("nam", pairs, phrase, toks))
        return found
    except Exception as exc:
        logger.warning("[TicketAdapter] loi dem ky trong phieu: %s", exc)
        return []


def _khoang_endpoint_range(text: str, today: Any) -> Optional[tuple]:
    """(from, to) ISO dates one khoang endpoint computes to, via the same
    endpoint readers the khoang branch of _legacy_thoi_gian uses
    (_parse_time_span, then the bare-year gate, then
    _single_period_subframe with its year segment attached); None when
    the endpoint cannot be read. No text of its own is parsed here."""
    sub = _khoang_endpoint_subframe(text)
    if sub is None:
        return None
    return _frame_range(sub, today)


def _khoang_endpoint_subframe(text: str) -> Optional[Dict[str, Any]]:
    """One khoang endpoint as a single-period sub-frame (the frame a
    ticket naming only that endpoint carries), or None when the shared
    readers cannot read it. The same readers _khoang_endpoint_range
    verifies ranges through; no text of its own is parsed here."""
    sub = _parse_time_span(text)
    if sub is None:
        sub = _bare_year_subframe(text)
    if sub is None:
        sub = _single_period_subframe(text)
        if sub is not None:
            try:
                from .time_expressions import _DUOI_NAM_KY
                _m = _DUOI_NAM_KY.search(text)
            except Exception:
                _m = None
            if _m is not None:
                _yt = _m.group(0).strip().lstrip(",/").strip()
                if _yt:
                    sub = dict(sub, nam_nguyen_van=_yt)
    return sub


def _two_period_frames(flat: Dict[str, str], y_dinh: str = "") -> Optional[List[Dict[str, Any]]]:
    """The two single-period frames of a ticket naming exactly two
    non-contiguous periods (GS E940 C2 V1), in real start order, or
    None. Each element is built by the shared single-period readers
    exactly as when the user named that period alone: a period with no
    stated year keeps no year here (the shared engine resolves it, as
    for a single period); a period whose single frame cannot be built,
    a contiguous pair, or a count other than two yields None. Reads
    only the ticket's own fields, never the question."""
    kieu = flat.get("kieu", "")
    today = _today()
    if today is None:
        return None
    from datetime import date as _date, timedelta as _timedelta
    if kieu == "khoang":
        if _khoang_compare_ask_back(flat):
            built = []
            for side in ("tu", "den"):
                text = flat.get(side + "_nguyen_van", "")
                if not text:
                    return None
                sub = _khoang_endpoint_subframe(text)
                rg = _frame_range(sub, today) if sub is not None else None
                if sub is None or rg is None:
                    return None
                built.append((rg, sub))
            built.sort(key=lambda item: item[0][0])
            if _date.fromisoformat(built[0][0][1]) + _timedelta(days=1) == _date.fromisoformat(built[1][0][0]):
                return None
            return [sub for _rg, sub in built]
        # GS E970 (2): a khoang whose own phrase lists exactly two
        # disjoint periods, whose endpoints are exactly those two
        # periods, and whose ticket intent is a comparison (y_dinh
        # so_sanh: H61/H66 want two separate numbers, never one sum)
        # is the same two-period ticket in khoang dress (the Korean
        # list shape): the listed build below decides, verified
        # against the endpoint ranges. A plain range is never split:
        # its connector is a range marker (the shared _GAP_KHOANG /
        # _BETWEEN_TRUOC decision of _period_list_frame), and a khoang
        # with no comparison intent keeps the base range read even
        # when its connector is a bare list word (GS E940 C1 (c)).
        listed = _listed_periods(flat)
        _range_shape = False
        if len(listed) == 1 and len(listed[0][3]) == 2:
            try:
                from .time_expressions import _BETWEEN_TRUOC, _GAP_KHOANG
                _ph, _tk = listed[0][2], listed[0][3]
                _range_shape = bool(_GAP_KHOANG.fullmatch(_ph[_tk[0][0].end():_tk[1][0].start()])) or \
                    _BETWEEN_TRUOC.search(_ph[max(0, _tk[0][0].start() - 16):_tk[0][0].start()]) is not None
            except Exception:
                _range_shape = False
        if y_dinh == "so_sanh" and not _range_shape and len(listed) == 1 and len(listed[0][1]) == 2:
            subs = _listed_two_frames(flat)
            if subs:
                ep_rgs = sorted(r for r in (
                    _khoang_endpoint_range(flat.get("tu_nguyen_van", ""), today),
                    _khoang_endpoint_range(flat.get("den_nguyen_van", ""), today)) if r)
                sub_rgs = sorted(r for r in (_frame_range(s, today) for s in subs) if r)
                if len(ep_rgs) == 2 and ep_rgs == sub_rgs:
                    return subs
        return None
    if kieu not in ("ngay_ten", "ky_lich"):
        return None
    return _listed_two_frames(flat)


def _listed_two_frames(flat: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
    """The two single-period frames of a listed-period ticket naming
    exactly two non-contiguous periods, in real start order, or None
    (the listed build of _two_period_frames for ngay_ten / ky_lich,
    shared with the khoang list shape)."""
    today = _today()
    if today is None:
        return None
    from datetime import date as _date, timedelta as _timedelta
    listed = _listed_periods(flat)
    if len(listed) != 1:
        return None
    unit, pairs, phrase, toks = listed[0]
    if len(pairs) != 2:
        return None
    try:
        from .time_expressions import _NAM_SAU_TOK
    except Exception:
        _NAM_SAU_TOK = None
    field_text = flat.get("nam_nguyen_van", "")
    tok_by_pair = {}
    for _m, _n, _y in toks:
        tok_by_pair.setdefault((_y, _n), _m)
    built = []
    for pair, token in pairs.items():
        yr = pair[0] if isinstance(pair[0], int) and 1900 <= pair[0] <= 2100 else None
        seg = ""
        _m = tok_by_pair.get(pair)
        if yr is not None and _m is not None:
            if _NAM_SAU_TOK is not None:
                _ym = _NAM_SAU_TOK.match(phrase, _m.end())
                if _ym:
                    seg = _ym.group(0).strip()
            if not seg:
                _pre = _ytail_re().search(phrase[:_m.start()])
                if _pre:
                    seg = _pre.group(0).strip()
            if not seg and field_text:
                if len(re.findall(r"(?:19|20)\d{2}", field_text)) <= 1:
                    seg = field_text
                else:
                    _alt = _yw_alt()
                    _segm = re.search(r"(?:%s\s*)?%d(?:\s*%s)?" % (_alt, yr, _alt), field_text, re.I) if _alt else None
                    if _segm:
                        seg = _segm.group(0).strip()
        verified = _endpoint_subframe(token, yr, seg if yr is not None else "")
        if verified is None and unit == "nam":
            verified = _bare_year_subframe(token)
        if verified is None:
            return None
        element = _contiguous_endpoint(token, yr, seg if yr is not None else "", unit, verified)
        if element is None:
            return None
        rg_v = _frame_range(verified, today)
        rg_e = _frame_range(element, today)
        if rg_v is None or rg_e != rg_v:
            return None
        built.append((rg_e, element))
    built.sort(key=lambda item: item[0][0])
    if not _date.fromisoformat(built[0][0][1]) < _date.fromisoformat(built[1][0][0]):
        return None
    if _date.fromisoformat(built[0][0][1]) + _timedelta(days=1) == _date.fromisoformat(built[1][0][0]):
        return None
    return [sub for _rg, sub in built]


def _khoang_compare_ask_back(flat: Dict[str, str]) -> bool:
    """True when a khoang ticket must ask back (GS E940 C1).

    The ticket's own nguyen_van / thang_nguyen_van carries a comparison
    connector (time_expressions.is_compare_gap, the same helper E917A
    uses) and its two endpoints are not adjacent periods. Adjacency is
    read off the real dates the shared time reader computes for each
    endpoint: one end plus one day equals the other start, in either
    order. No month or quarter numbers and no strings are compared.
    When either endpoint cannot be computed, the ticket asks back
    instead of guessing. A khoang with no comparison connector never
    asks back here. The question is never consulted."""
    if flat.get("kieu", "") != "khoang":
        return False
    try:
        from .time_expressions import is_compare_gap
    except Exception as exc:
        logger.warning("[TicketAdapter] loi doc helper E940: %s", exc)
        return False
    if not any(is_compare_gap(flat.get(field, ""))
               for field in ("nguyen_van", "thang_nguyen_van")):
        return False
    today = _today()
    tu_text = flat.get("tu_nguyen_van", "")
    den_text = flat.get("den_nguyen_van", "")
    if today is None or not tu_text or not den_text:
        return True
    try:
        tu_rg = _khoang_endpoint_range(tu_text, today)
        den_rg = _khoang_endpoint_range(den_text, today)
        if tu_rg is None or den_rg is None:
            return True
        from datetime import date as _date, timedelta as _timedelta
        tu0 = _date.fromisoformat(tu_rg[0])
        tu1 = _date.fromisoformat(tu_rg[1])
        den0 = _date.fromisoformat(den_rg[0])
        den1 = _date.fromisoformat(den_rg[1])
    except Exception as exc:
        logger.warning("[TicketAdapter] loi tinh lien nhau khoang so sanh: %s", exc)
        return True
    return not (tu1 + _timedelta(days=1) == den0
                or den1 + _timedelta(days=1) == tu0)


def _period_list_frame(flat: Dict[str, str], kieu: str) -> Optional[Dict[str, Any]]:
    """A named-period ticket naming several quarters or months (GS E856).

    Reads ONLY the ticket's own field values (nguyen_van,
    thang_nguyen_van, nam_nguyen_van): the question is never consulted.
    The count comes from _listed_periods (distinct periods of one unit;
    the same period in two fields counts once); a single period keeps
    the base behavior. A range marker between two periods (config
    _GAP_KHOANG, plus a leading 'between') makes the ticket a
    mislabeled khoang, not a list.

    - Disjoint periods, a mixed range/list shape, or endpoints the
      existing mechanisms cannot build become {"kieu": "khong_ro"}
      carrying the ticket phrase, so doi_moc asks back instead of
      answering for a period never stated.
    - A consecutive run merges into one khoang with engine-verified
      tu/den sub-frames: first/last in time order for a list, written
      order for a range (a reversed range asks back, never silently
      fixed). When the source phrase carries a year, the engine must
      also read it as one merged span with the same ends. GS E856 V2:
      the endpoints are rebuilt from contiguous substrings of the
      ticket phrase (token + unit field + year field) and must compute
      exactly the verified ranges, so the khoang survives kiem_khung
      on the real path; a rebuild that reads another period (a quarter
      reads as a whole year) asks back instead.
    - ky_lich asks back here for every unit except quarters (GS E940
      A1Q: listed quarters settle like ngay_ten ones); khoang never
      reaches this function (its periods are endpoints, not a list).
    """
    if kieu not in ("ngay_ten", "ky_lich"):
        return None
    # GS E917A V2: a comparison or a disjoint-day list asks back here,
    # before the listed-period merge below can join the two periods into
    # one range. The decision lives in the time reader (time_expressions):
    # this function only calls its helpers on the ticket's own field
    # values, never the question, and adds no pattern of its own.
    try:
        from .time_expressions import is_compare_gap, is_disjoint_day_list
    except Exception as exc:
        logger.warning("[TicketAdapter] loi doc helper E917A: %s", exc)
        is_compare_gap = is_disjoint_day_list = None
    if is_compare_gap is not None:
        for field in ("nguyen_van", "thang_nguyen_van"):
            if is_compare_gap(flat.get(field, "")):
                return _ask_back_frame(flat)
        for field in ("nguyen_van", "thang_nguyen_van"):
            if is_disjoint_day_list(flat.get(field, ""), _today()):
                return _ask_back_frame(flat)
    listed = _listed_periods(flat)
    if not listed:
        return None
    # GS E856 V4: a listed month/quarter with no year anywhere (no token
    # carries a year and the ticket carries no nam_nguyen_van) asks back
    # in every language. The year is decided here, where _listed_periods
    # assigns each token its year, before any _frame_range call: a range
    # reader that defaults a missing year (English reads the current
    # year, Vietnamese/Korean read year 2) would otherwise let both
    # endpoints default to the same year and merge into a khoang for a
    # year the user never stated.
    if not flat.get("nam_nguyen_van", "").strip() and not any(
            year is not None
            for _unit, pairs, _phrase, _toks in listed
            for year, _n in pairs):
        # GS E940 A1Q: a relative year phrase trailing the listed
        # quarters (e.g. a 'this year' segment) is a year the shared
        # engine reads, not a missing year: pass the gate only when an
        # endpoint rebuilt with that trailing segment verifies through
        # the engine. A bare list with no year words still asks back.
        _rel_ok = False
        for _u, _pairs, _phrase, _toks in listed:
            if _u != "quy" or not _toks:
                continue
            _seg = _phrase[_toks[-1][0].end():].strip()
            if _seg and _endpoint_subframe(next(iter(_pairs.values())), None, _seg) is not None:
                _rel_ok = True
        if not _rel_ok:
            return _ask_back_frame(flat)
    if len(listed) > 1:
        return _ask_back_frame(flat)
    # GS E940 A1Q / GS E950 A1Q3: a ky_lich ticket listing quarters or
    # months settles here like a ngay_ten one (the merge below is
    # unit-driven, H34 makes no unit exception). GS E970 (3): listed
    # years settle the same way (contiguous years merge into one
    # khoang, disjoint years ask back and carry hai_ky, exactly as
    # ngay_ten); a ky_lich ticket naming a single year is not a listed
    # ticket and keeps the base path, and any other unit still only
    # ever asks back.
    if kieu == "ky_lich" and listed[0][0] not in ("quy", "thang", "nam"):
        return _ask_back_frame(flat)
    unit, pairs, phrase, toks = listed[0]
    try:
        from .time_expressions import (
            _BETWEEN_TRUOC, _DUOI_NAM_KY, _GAP_KHOANG, _NAM_SAU_TOK, _ke_tiep, hieu_thoi_gian,
        )
        ordered = sorted(pairs, key=lambda p: (p[0] is None, p[0] or 0, p[1]))
        gaps = [bool(_GAP_KHOANG.fullmatch(phrase[toks[i][0].end():toks[i + 1][0].start()]))
                for i in range(len(toks) - 1)]
        head = phrase[max(0, toks[0][0].start() - 16):toks[0][0].start()] if toks else ""
        between = _BETWEEN_TRUOC.search(head) is not None
        written = []
        for _, n, year in toks:
            if (year, n) in pairs and (year, n) not in written:
                written.append((year, n))

        def _le(a, b):
            if a[0] is not None and b[0] is not None:
                return (a[0], a[1]) <= (b[0], b[1])
            if a[0] is None and b[0] is None:
                return a[1] <= b[1]
            return False

        def _next(a, b):
            if a[0] is not None and b[0] is not None:
                return _ke_tiep(a, b, unit)
            if a[0] is None and b[0] is None:
                return b[1] == a[1] + 1
            return False

        list_shape = False
        if len(pairs) == 2 and len(written) == 2 and (between or (len(gaps) == 1 and gaps[0])):
            first, last = written[0], written[1]
            if not _le(first, last):
                return _ask_back_frame(flat)
            tu_pair, den_pair = first, last
        else:
            list_shape = True
            if any(gaps) or between:
                return _ask_back_frame(flat)
            # GS E940 A1Q (3) / GS E950 A1Q3: adjacency of every unit
            # (quarter, month, year) is settled below from the real
            # dates the shared time reader computes for each period
            # (previous end + 1 day == next start), like C1; no unit
            # is checked by its period number alone.
            tu_pair, den_pair = ordered[0], ordered[-1]
        year_text = flat.get("nam_nguyen_van", "")
        # GS E940 A1Q: quarters may each carry their own year right after
        # the token ('quy 4 nam 2025 va quy 1 nam 2026') with no shared
        # year field; that year segment (the engine's own _NAM_SAU_TOK
        # match on the ticket phrase) is then each pair's year text.
        pair_year_text: Dict[tuple, str] = {}
        # GS E950 A1Q3 (3b): a year segment written right after a token
        # in the ticket phrase is that period's own year text, for every
        # unit and whether or not the ticket also carries a separate
        # year field (the field used to override both endpoints with
        # one shared year, so a cross-year list asked back).
        for _m, _n, _y in toks:
            if _y is None:
                continue
            _ym = _NAM_SAU_TOK.match(phrase, _m.end())
            if _ym:
                pair_year_text[(_y, _n)] = _ym.group(0).strip()
            else:
                _pre = _ytail_re().search(phrase[:_m.start()])
                if _pre:
                    pair_year_text[(_y, _n)] = _pre.group(0).strip()
        _yt_src = year_text or ""
        _field_yrs = {int(s) for s in re.findall(r"(?:19|20)\d{2}", _yt_src)}

        def _yt_for(_pair):
            # The year text for one endpoint: its own segment when the
            # phrase carries one; the shared field when it names at most
            # one year; otherwise the segment of the field that names
            # this pair's own year (a contiguous substring of the
            # field), so each endpoint of a cross-year list is built
            # with its own year, never the other endpoint's.
            if _pair in pair_year_text:
                return pair_year_text[_pair]
            if len(_field_yrs) <= 1:
                return year_text
            if _pair[0] is not None:
                _alt = _yw_alt()
                _seg = re.search(r"(?:%s\s*)?%d(?:\s*%s)?" % (_alt, _pair[0], _alt), _yt_src, re.I) if _alt else None
                if _seg:
                    return _seg.group(0).strip()
            return ""

        if unit == "quy" and not year_text:
            _seg_by_year: Dict[int, str] = {}
            for _m, _n, _y in toks:
                if _y is None:
                    continue
                _ym = _NAM_SAU_TOK.match(phrase, _m.end())
                if _ym:
                    pair_year_text[(_y, _n)] = _ym.group(0).strip()
                    _seg_by_year[_y] = _ym.group(0).strip()
            # A year written once serves every token of that year: it
            # may trail only the last token, or lead the phrase (the
            # Korean order), where no token is followed by it.
            if len(_seg_by_year) == 1:
                _only_seg = next(iter(_seg_by_year.values()))
            elif len({p[0] for p in pairs}) == 1:
                _dm = _DUOI_NAM_KY.search(phrase)
                if _dm:
                    # The written year segment may carry a suffix word
                    # right after the digits (a year particle); keep the
                    # whole segment as it stands in the phrase.
                    _end = _dm.end() + len(re.match(r"\w*", phrase[_dm.end():]).group(0))
                    _only_seg = phrase[_dm.start():_end].strip().lstrip(",/").strip()
                else:
                    _only_seg = ""
            else:
                _only_seg = ""
            for _pair in pairs:
                if _pair not in pair_year_text:
                    _seg = _seg_by_year.get(_pair[0]) or _only_seg
                    if _seg:
                        pair_year_text[_pair] = _seg
            if not pair_year_text and toks:
                # No digit-year segment anywhere: the year is the
                # relative phrase trailing the last token, when the
                # engine verifies an endpoint rebuilt with it.
                _seg = phrase[toks[-1][0].end():].strip()
                if _seg and _endpoint_subframe(next(iter(pairs.values())), None, _seg) is not None:
                    for _pair in pairs:
                        pair_year_text[_pair] = _seg
        def _ep_for(_pair):
            # One endpoint of the run: the shared endpoint builder, plus
            # the bare-year gate for a listed year (a year token is a
            # whole period here, exactly as a khoang year endpoint is
            # read by _khoang_endpoint_range).
            _sub = _endpoint_subframe(pairs[_pair], _pair[0], _yt_for(_pair))
            if _sub is None and unit == "nam":
                _sub = _bare_year_subframe(pairs[_pair])
            return _sub

        tu = _ep_for(tu_pair)
        den = _ep_for(den_pair)
        if tu is None or den is None:
            return _ask_back_frame(flat)
        today = _today()
        tu_rg = _frame_range(tu, today) if today is not None else None
        den_rg = _frame_range(den, today) if today is not None else None
        if tu_rg is None or den_rg is None:
            return _ask_back_frame(flat)
        # GS E856 V2: a khoang built from joined endpoint verbatims does
        # not survive kiem_khung on the real path, so each endpoint is
        # rebuilt from contiguous substrings and must compute exactly
        # the verified range. A quarter cannot be rebuilt: its bare token
        # plus the year reads as the whole year (or as a month when
        # written into thang_nguyen_van), so consecutive quarters ask
        # back here instead of answering for a wrong period. A month
        # whose rebuilt endpoint infers another year asks back the same
        # way. No hieu_cau.py change; a C1 change would be a CAN-S2 item.
        tu = _contiguous_endpoint(pairs[tu_pair], tu_pair[0], _yt_for(tu_pair), unit, tu)
        den = _contiguous_endpoint(pairs[den_pair], den_pair[0], _yt_for(den_pair), unit, den)
        if tu is None or den is None:
            return _ask_back_frame(flat)
        tu_rg2 = _frame_range(tu, today) if today is not None else None
        den_rg2 = _frame_range(den, today) if today is not None else None
        if tu_rg2 != tu_rg or den_rg2 != den_rg:
            return _ask_back_frame(flat)
        tu_rg, den_rg = tu_rg2, den_rg2
        # GS E940 A1Q (3): for a listed quarter run, adjacency is read
        # off the real dates the shared time reader computes for each
        # quarter in time order: the previous quarter's last day plus
        # one day must be the next quarter's first day (so Q4 of one
        # year joins Q1 of the next). Any quarter that cannot be
        # computed, or any gap, asks back instead of merging.
        if list_shape:
            from datetime import date as _date, timedelta as _timedelta
            _prev_end = None
            for _pair in ordered:
                _ep = _ep_for(_pair)
                _rg = _frame_range(_ep, today) if _ep is not None and today is not None else None
                if _rg is None:
                    return _ask_back_frame(flat)
                if _prev_end is not None and _prev_end + _timedelta(days=1) != _date.fromisoformat(_rg[0]):
                    return _ask_back_frame(flat)
                _prev_end = _date.fromisoformat(_rg[1])
        if _DUOI_NAM_KY.search(phrase) is not None and today is not None:
            spans = [x for x in hieu_thoi_gian(phrase, today)
                     if isinstance(x, dict) and x.get("loai") == "moc"
                     and tuple(x.get("span") or ()) == (0, len(phrase))]
            if len(spans) == 1 and (spans[0].get("from"), spans[0].get("to")) != (tu_rg[0], den_rg[1]):
                return _ask_back_frame(flat)
        out: Dict[str, Any] = {"kieu": "khoang"}
        if flat.get("nguyen_van"):
            out["nguyen_van"] = flat["nguyen_van"]
        out["tu"] = tu
        out["den"] = den
        return out
    except Exception as exc:
        logger.warning("[TicketAdapter] loi gop ky liet ke: %s", exc)
        return _ask_back_frame(flat)


def _legacy_thoi_gian(thoi_gian: dict, ontology_doc: Optional[dict] = None,
                      co_chi_so: bool = False, tiep_noi: bool = False,
                      question: Optional[str] = None, y_dinh: str = "") -> Dict[str, Any]:
    """Rebuild the legacy time frame from the ticket's flat time fields.

    Only the fields the kind owns (ontology khung.thoi_gian_kieu) are
    emitted: a field of another kind left flat makes hieu_cau drop the
    whole thoi_gian, which is how stray tu_/den_/gio_* fields on real
    trong_ngay tickets used to erase the period. A non-empty value field
    the kind neither owns nor consumes structurally is not dropped
    silently either when the question is given and the value occurs in
    it: the whole frame becomes {"kieu": "khong_ro"} carrying the ticket
    phrase, so the turn asks back instead of answering for a period the
    user never stated. A stray value absent from the question, or no
    question at all, is dropped silently like the base. The nested parts are
    rebuilt structurally: trong_ngay/ca carry ngay as {vi_tri};
    tu_moc_den_nay carries a moc sub-frame whose verbatim comes from
    the time engine (_moc_subframe); khoang carries tu/den sub-frames
    parsed from each endpoint's own verbatim by the same engine
    (_parse_time_span) — never guessed from the text's characters. A
    ticket naming several quarters or months in its own fields is
    settled by _period_list_frame just after the stray branch: disjoint
    periods ask back, consecutive ones merge into one khoang."""
    flat = {k: v.strip() for k, v in thoi_gian.items() if isinstance(v, str) and v.strip()}
    kieu = flat.get("kieu", "")
    if not kieu:
        return {}
    khung = ontology_doc.get("khung") if isinstance(ontology_doc, dict) else None
    bang = khung.get("thoi_gian_kieu") if isinstance(khung, dict) else None
    owned = _kind_owned_fields(bang if isinstance(bang, dict) else {}, kieu)
    if _stray_subframe(thoi_gian, kieu) is not None:
        out: Dict[str, Any] = {"kieu": "khong_ro"}
        if flat.get("nguyen_van"):
            out["nguyen_van"] = flat["nguyen_van"]
        return out
    # GS E949 A1Q2: the listed-period frame is settled before the stray
    # check, because the fields it consumes (see _LISTED_PERIOD_FIELDS)
    # are not stray for a ticket it settles: a ky_lich ticket listing
    # contiguous quarters with the year in the separate nam_nguyen_van
    # field merges under H34 instead of asking back. A ticket it does
    # not settle (a single period, another kind) keeps the stray check
    # exactly as before, and a value field it does not consume stays
    # stray even when it settles the ticket.
    listed_frame = _period_list_frame(flat, kieu)
    # GS E970 (2): a month/year value field that only restates the
    # period cluster the frame itself reads (the listed periods of the
    # phrase and endpoints, the cluster's shared year) is consumed by
    # that cluster, not stray; a value outside the cluster stays stray.
    _extra_consumed = set(_LISTED_PERIOD_FIELDS) if listed_frame is not None else set()
    _extra_consumed |= _cluster_consumed_fields(flat)
    if _stray_value_field(flat, owned, kieu, question,
                          extra_consumed=_extra_consumed) is not None:
        out = {"kieu": "khong_ro"}
        if flat.get("nguyen_van"):
            out["nguyen_van"] = flat["nguyen_van"]
        return out
    # GS E940 C1: a khoang ticket whose own phrase carries a comparison
    # connector and whose endpoints are not adjacent periods asks back
    # here, before any khoang merge/read below can join the two periods
    # into one range. The gate reads only the ticket's own fields.
    if _khoang_compare_ask_back(flat):
        return _ask_back_frame(flat)
    # GS E970 (2): a khoang listing exactly two disjoint periods whose
    # endpoints are those periods asks back here too, so _build_frame
    # can carry the two periods as hai_ky instead of one merged range
    # answering for both (H61/H66: two separate numbers, never a sum).
    if kieu == "khoang" and _two_period_frames(flat, y_dinh):
        return _ask_back_frame(flat)
    # GS E856: a ticket naming several quarters or months in its own
    # fields (ngay_ten / ky_lich) is settled here, from those field
    # values only — disjoint periods ask back, consecutive ones merge.
    # (Already settled above, before the stray check: GS E949 A1Q2.)
    if listed_frame is not None:
        return listed_frame
    out: Dict[str, Any] = {"kieu": kieu}
    if flat.get("nguyen_van"):
        out["nguyen_van"] = flat["nguyen_van"]
    for field in _TIME_COPY_FIELDS:
        if field in owned and flat.get(field):
            if field == "chot":
                # Only an enum value the kind owns survives; anything else
                # is dropped, never guessed (TON-CUOI-THANG).
                dac = bang.get(kieu) if isinstance(bang, dict) else None
                cho = dac.get("chot") if isinstance(dac, dict) else None
                if (not isinstance(cho, list)
                        or flat[field].strip().lower() not in [str(x).strip().lower() for x in cho]):
                    continue
                out[field] = flat[field].strip().lower()
                continue
            out[field] = flat[field]
    if kieu in ("trong_ngay", "ca") and flat.get("vi_tri"):
        out["ngay"] = {"vi_tri": flat["vi_tri"]}
    if kieu == "trong_ngay":
        _hour_marks(out)
        _until_now_today(out)
        _morning_start(out)
        _day_span_default(out, co_chi_so, tiep_noi)
    elif kieu == "tu_moc_den_nay":
        moc = _moc_subframe(flat)
        if moc:
            out["moc"] = moc
    elif kieu == "khoang":
        for side in ("tu", "den"):
            text = flat.get(side + "_nguyen_van", "")
            if text:
                sub = _parse_time_span(text)
                if sub is None:
                    # E895: a khoang endpoint that is exactly one year
                    # ('2025', optionally with its year word) has no
                    # engine span, so the engine branch above cannot read
                    # it; the bare-year gate builds the same ngay_ten
                    # sub-frame the year-with-word case already yields,
                    # verified through _frame_range. Only endpoint field
                    # values reach this gate, never the whole question.
                    sub = _bare_year_subframe(text)
                if sub is None:
                    # E900: a quarter endpoint the engine reads but the
                    # legacy grammar has no slot for ('quy 3 nam 2025',
                    # 'Q3 2025', 'quy 4/2025'): the verbatim-only
                    # sub-frame passes _kiem only with its year field
                    # alongside, taken from the year segment of this
                    # same value (shared _DUOI_NAM_KY, as _split does).
                    sub = _single_period_subframe(text)
                    if sub is not None:
                        try:
                            from .time_expressions import _DUOI_NAM_KY
                            _m = _DUOI_NAM_KY.search(text)
                        except Exception:
                            _m = None
                        if _m is not None:
                            _yt = _m.group(0).strip().lstrip(",/").strip()
                            if _yt:
                                sub = dict(sub, nam_nguyen_van=_yt)
                if sub:
                    out[side] = sub
                else:
                    # GS E687 (noi E627): an endpoint the span parser cannot
                    # read is carried forward as the LLM-filled verbatim
                    # field only; out[side] stays unset for that end so the
                    # time engine can still read the verbatim itself.
                    out[side + "_nguyen_van"] = text
                    logger.warning("[TicketAdapter] dau %s cua khoang khong doc duoc: %r", side, safe_log_text(text))
        if "tu" not in out or "den" not in out:
            moc = _khoang_moc_subframe(flat)
            if moc:
                return {"kieu": "tu_moc_den_nay", "nguyen_van": out.get("nguyen_van", ""), "moc": moc}
    return out


def _dm_parent_name(nguyen_van: str, loai: str, ontology_doc: dict) -> Optional[str]:
    """E138-R3-V5: a danh_muc parent phrase without the type name of the
    object's own level. The type names come from config only: ontology
    khung.doi_tuong_loai maps the ticket kind to a domain-model type,
    whose vi / en / ko names live in mo_hinh_mien ten_loai (the same
    source hieu_cau._object_type_phrases reads); the kind word and the
    domain type name are phrases too. A leading or trailing type phrase
    is dropped and the rest is returned with its original spelling; a
    phrase that is only a type name yields None (no parent, so the
    caller lists), and a phrase with no type name is returned unchanged.
    Matching folds case and diacritics through mo_hinh_mien ten_chuan."""
    words = nguyen_van.split()
    if not words:
        return None
    try:
        from app.dw.mo_hinh_mien import nap_b, ten_chuan
    except Exception:  # noqa: BLE001 - no domain model -> kind word only
        nap_b, ten_chuan = None, None
    if ten_chuan is None:
        return nguyen_van
    def _fold(text: str) -> tuple:
        return tuple(ten_chuan(w, strip_diacritics=True) for w in str(text).split())
    phrases = set()
    kind = _fold(loai)
    if kind and all(kind):
        phrases.add(kind)
    khung = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    loai_map = khung.get("doi_tuong_loai") if isinstance(khung.get("doi_tuong_loai"), dict) else {}
    target = loai_map.get(loai)
    if isinstance(target, str) and target:
        folded_type = _fold(target.replace("_", " "))
        if folded_type and all(folded_type):
            phrases.add(folded_type)
        model = {}
        if nap_b is not None:
            try:
                model = nap_b() or {}
            except Exception:  # noqa: BLE001 - unreadable model -> no names
                model = {}
        ten_loai = model.get("ten_loai") if isinstance(model, dict) else None
        names = ten_loai.get(target) if isinstance(ten_loai, dict) else None
        if isinstance(names, dict):
            for words_in_lang in names.values():
                if isinstance(words_in_lang, (list, tuple)):
                    for word in words_in_lang:
                        folded_word = _fold(word)
                        if folded_word and all(folded_word):
                            phrases.add(folded_word)
    folded = tuple(ten_chuan(w, strip_diacritics=True) for w in words)
    for phrase in sorted(phrases, key=len, reverse=True):
        if folded == phrase:
            return None
        if len(folded) > len(phrase) and folded[:len(phrase)] == phrase:
            return " ".join(words[len(phrase):])
        if len(folded) > len(phrase) and folded[-len(phrase):] == phrase:
            return " ".join(words[:-len(phrase)])
    return nguyen_van


def _build_args(ticket: dict, tools_doc: dict, ontology_doc: dict) -> Dict[str, Any]:
    tool_name = _str(ticket.get("cong_cu"))
    allowed = _allowed_arg_keys(tools_doc, tool_name)
    khung = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    loai_map = khung.get("doi_tuong_loai") if isinstance(khung.get("doi_tuong_loai"), dict) else {}
    loc_map = khung.get("loc_theo_cap") if isinstance(khung.get("loc_theo_cap"), dict) else {}
    args: Dict[str, Any] = {}
    _tv_loai = None
    factory = _str(ticket.get("nha_may"))
    if factory and "factory" in allowed:
        args["factory"] = factory
    # E624: the ticket's detail flag rides the legacy args only when it is
    # the bool True and the chosen tool allows the detail arg.
    if ticket.get("detail") is True and "detail" in allowed:
        args["detail"] = True
    _dm_parent_line = None
    _dm_parent_tram = None
    for item in ticket.get("doi_tuong") or []:
        if not isinstance(item, dict):
            continue
        loai, nguyen_van = _str(item.get("loai")), _str(item.get("nguyen_van"))
        if not nguyen_van:
            continue
        if tool_name == "danh_muc" and loai in ("line", "tram"):
            # E138-R3: for the catalogue tool a named line / station is the
            # parent node of the listing, not a filter arg of its own.
            # E138-R3-V5: the parent drops the type name of its own level
            # ("LX01 <line in Korean>" -> "LX01"); a bare type name drops
            # the parent entirely, so the service lists instead.
            parent = _dm_parent_name(nguyen_van, loai, ontology_doc)
            if parent:
                if loai == "line" and _dm_parent_line is None:
                    _dm_parent_line = parent
                if loai == "tram" and _dm_parent_tram is None:
                    _dm_parent_tram = parent
            continue
        if loai in ("nhan", "lo", "serial"):
            # The destination ticket_args defines for these object kinds:
            # the code arg. The frame also carries the object itself.
            # E138-R5B (C5): for truy_vet the same object is also the trace
            # code the service reads (args.ma, filled in below with the
            # direction / code kind derived from this object kind and the
            # ticket's direction scope).
            args.setdefault("code", nguyen_van)
            if tool_name == "truy_vet" and _tv_loai is None:
                _tv_loai = loai
            continue
        dest = loai_map.get(loai)
        key = None
        if isinstance(dest, str):
            # The legacy arg key is the destination field itself (line,
            # model), its bare form (equipment_id -> equipment) or, last,
            # the MES filter key from loc_theo_cap when that is an arg key.
            candidates = [dest, dest.removesuffix("_id"), dest.removesuffix("_code"),
                          loc_map.get(dest)]
            for cand in candidates:
                if isinstance(cand, str) and cand in allowed:
                    key = cand
                    break
        if key:
            args[key] = nguyen_van
    _dm_parent = _dm_parent_line or _dm_parent_tram
    if _dm_parent:
        args["parent"] = _dm_parent
    chia = _str_list(ticket.get("chia_theo"))
    if tool_name == "danh_muc":
        # E138-R3: the catalogue listing level travels in chia_theo and
        # becomes args.list (priority line > work_station > equipment,
        # mapped to the service's level words); danh_muc has no group_by.
        for _dim, _level in (("line", "line"), ("work_station", "tram"), ("equipment", "may")):
            if _dim in chia:
                args["list"] = _level
                break
    else:
        # E158-D-V2: keep EVERY dimension the ticket asks for, in the
        # canonical template name (process -> processType, the pair in
        # tool_selector._DIMENSION_ALIASES). Filtering here against the
        # chosen tool's own group_by list silently dropped a requested
        # dimension the tool does not offer (defect by equipment, defect
        # by month + process), so the plan returned the total instead of
        # the legacy unsupported decision: QueryBuilder.diagnose can only
        # report a dimension it actually receives. Downstream validation
        # keeps known dimensions for the same reason; the template layer
        # decides what is representable.
        group_by: List[str] = []
        for dim in chia:
            dim = "processType" if dim == "process" else dim
            if dim not in group_by:
                group_by.append(dim)
        if group_by:
            args["group_by"] = group_by
        elif tool_name != "danh_muc":
            # GS E970 / GS E971 (H34): a ticket that merges several
            # periods of one unit into one range, with no split context
            # of its own (the ticket's chia_theo is empty), splits by
            # the unit asked (month / quarter / year). H34 (split by
            # the unit asked) is more specific than H64 (the default
            # split by line) for a multi-period question, so the unit
            # default is set here, where the ticket is read; a ticket
            # carrying its own chia_theo keeps it untouched, and a
            # single period keeps the base arguments byte for byte.
            # The linked comparison shape (H66) is the same one range
            # split by the period unit, so it takes the same default.
            _tg_flat = {k: v.strip() for k, v in (ticket.get("thoi_gian") or {}).items()
                        if isinstance(v, str) and v.strip()} if isinstance(ticket.get("thoi_gian"), dict) else {}
            _unit_dim = {"thang": "month", "quy": "quarter", "nam": "year"}
            _unit = _merged_period_unit(_tg_flat) if _tg_flat else None
            if _unit in _unit_dim:
                args["group_by"] = [_unit_dim[_unit]]
    sap_xep = ticket.get("sap_xep") if isinstance(ticket.get("sap_xep"), dict) else {}
    num = _first_number_text(_str(sap_xep.get("so_luong_nguyen_van")))
    if num and "top" in allowed:
        args["top"] = int(float(num.replace(",", ".")))
    for item in ticket.get("pham_vi") or []:
        if not isinstance(item, dict):
            continue
        khoa, gia_tri = _str(item.get("khoa")), _str(item.get("gia_tri"))
        # Ticket-only scope keys: the arg destinations ticket_args defines.
        if khoa == "huong_truy_vet" and gia_tri:
            args["huong"] = gia_tri
        elif khoa == "cung_lo" and gia_tri:
            args["cung_lo"] = gia_tri
    if tool_name == "truy_vet" and args.get("code"):
        # E138-R5B (C5): the trace service reads {ma, chieu, ten}; they come
        # from the ticket only — the object itself, its kind (a lot traces
        # forward by lot_no, a label by label_no) and the direction scope
        # when the ticket states one (a lot defaults forward, a label back).
        # KHOAN-412 (7.5), CAN-S2 proposal A approved 12/11: a serial object
        # traces its production chain — ten 'serial_no', chieu 'serial'; the
        # direction scope does not apply to a serial chain.
        args["ma"] = args["code"]
        if _tv_loai == "serial":
            args["ten"] = "serial_no"
            args["chieu"] = "serial"
        else:
            args["ten"] = "lot_no" if _tv_loai == "lo" else "label_no"
            _huong = _str(args.get("huong")).strip().lower()
            args["chieu"] = _huong if _huong in ("nguoc", "xuoi") else ("xuoi" if _tv_loai == "lo" else "nguoc")
    return args


def _build_frame(ticket: dict, ontology_doc: dict,
                 question: Optional[str] = None) -> Dict[str, Any]:
    khung_cfg = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    scope_keys = set((khung_cfg.get("pham_vi") or {}).keys())
    frame: Dict[str, Any] = {}
    chi_so = _str_list(ticket.get("chi_so"))
    if chi_so:
        frame["chi_so"] = chi_so
    # E138-R5C V2: carry the ticket's stated intent into the legacy frame;
    # D1 reads it from the plan's khung, so dropping it here would lose the
    # exemption for a plan-check question.
    if _str(ticket.get("y_dinh")):
        frame["y_dinh"] = _str(ticket.get("y_dinh"))
    chia_theo = _str_list(ticket.get("chia_theo"))
    if chia_theo:
        # Same canonical name as _build_args (process -> processType), so
        # the frame's dimension list survives the ontology-dimension check
        # in kiem_khung instead of losing the process dimension.
        frame["chieu"] = ["processType" if d == "process" else d for d in chia_theo]
    thoi_gian = ticket.get("thoi_gian") if isinstance(ticket.get("thoi_gian"), dict) else {}
    if _str(thoi_gian.get("nguyen_van")):
        frame["cum_ky_nguyen_van"] = _str(thoi_gian.get("nguyen_van"))
    if _str(ticket.get("nha_may_nguyen_van")):
        frame["nha_may_nguyen_van"] = _str(ticket.get("nha_may_nguyen_van"))
    if _str(ticket.get("tham_chieu")) in ("cau_truoc", "ket_qua_tren_man"):
        frame["tham_chieu_cau_truoc"] = True
    doi_tuong = [{"nguyen_van": _str(i.get("nguyen_van")), "loai": _str(i.get("loai"))}
                 for i in (ticket.get("doi_tuong") or []) if isinstance(i, dict)]
    if doi_tuong:
        frame["doi_tuong"] = doi_tuong
    pham_vi: Dict[str, Any] = {}
    scope_cfg = khung_cfg.get("pham_vi") if isinstance(khung_cfg.get("pham_vi"), dict) else {}
    for item in ticket.get("pham_vi") or []:
        if not isinstance(item, dict):
            continue
        khoa = _str(item.get("khoa"))
        if khoa in scope_keys:
            entry = scope_cfg.get(khoa) if isinstance(scope_cfg.get(khoa), dict) else {}
            values = _scope_values(item.get("gia_tri"))
            nv = _str(item.get("nguyen_van"))
            if bool(entry.get("multi_value")):
                # A multi-value key keeps every stated value, in ticket
                # order with duplicates removed, with one nguyen_van per
                # kept value. The list is flattened below when it holds
                # a single value, so one stated value stays a string.
                cur = pham_vi.get(khoa)
                if not isinstance(cur, dict) or not isinstance(cur.get("gia_tri"), list):
                    cur = {"gia_tri": [], "nguyen_van": []}
                    pham_vi[khoa] = cur
                for value in values:
                    if value not in cur["gia_tri"]:
                        cur["gia_tri"].append(value)
                        cur["nguyen_van"].append(nv)
                continue
            pham_vi[khoa] = {"gia_tri": values[0], "nguyen_van": nv}
        elif khoa and khoa not in _TICKET_ONLY_SCOPE:
            logger.warning("[TicketAdapter] pham_vi khong co trong ontology khung.pham_vi: %s", khoa)
    for entry in pham_vi.values():
        if isinstance(entry, dict) and isinstance(entry.get("gia_tri"), list) and len(entry["gia_tri"]) == 1:
            entry["gia_tri"] = entry["gia_tri"][0]
            entry["nguyen_van"] = entry["nguyen_van"][0] if entry.get("nguyen_van") else ""
    if pham_vi:
        frame["pham_vi"] = pham_vi
    hien_thi = ticket.get("hien_thi") if isinstance(ticket.get("hien_thi"), dict) else {}
    if _str(hien_thi.get("ten_ma")) or _str(hien_thi.get("bieu_do")) or _str_list(hien_thi.get("an_cot")):
        frame["hien_thi"] = {"ten_ma": _str(hien_thi.get("ten_ma")),
                              "bieu_do": _str(hien_thi.get("bieu_do")),
                              "cot": [], "an_cot": _str_list(hien_thi.get("an_cot"))}
    # E312 dot 12: the ticket's dims_mode rides the frame when valid
    # ('add' / 'replace'); a missing or invalid value leaves the key
    # absent (never ''), so the frame stays byte-identical to before.
    _dims_mode = read_dims_mode(ticket)
    if _dims_mode:
        frame["dims_mode"] = _dims_mode
    sap_xep = ticket.get("sap_xep") if isinstance(ticket.get("sap_xep"), dict) else {}
    if _str(sap_xep.get("chieu")):
        _sx = {"chieu": _str(sap_xep.get("chieu")),
               "nguyen_van": _str(sap_xep.get("so_luong_nguyen_van"))}
        # E312 dot 12: the count span also rides the frame under its own
        # key, like the legacy hieu_cau frame does; the merged nguyen_van
        # above stays because no frame reader was found for it, so keeping
        # both cannot change any behaviour. GS E834: the span rides the
        # frame only when it states a count (digits); a bare comparative
        # word is not a limit, so the key is dropped, as is an empty span.
        # Same rule as the chi_ra_top guard, via stated_count_limit.
        _so_luong = _str(sap_xep.get("so_luong_nguyen_van"))
        if stated_count_limit(_so_luong) is not None:
            _sx["so_luong_nguyen_van"] = _so_luong
        frame["sap_xep"] = _sx
    nguong = ticket.get("nguong") if isinstance(ticket.get("nguong"), dict) else {}
    if _str(nguong.get("che_do")):
        parts = _str_list(nguong.get("nguyen_van"))
        frame["lenh_nguong"] = {"che_do": _str(nguong.get("che_do")),
                                 "nguyen_van": " ".join(parts),
                                 "nguong": [{"nguyen_van": p} for p in parts]}
    chua_hieu = [{"nguyen_van": _str(i.get("nguyen_van")), "loai": _str(i.get("loai"))}
                 for i in (ticket.get("chua_hieu") or []) if isinstance(i, dict)]
    if chua_hieu:
        frame["chua_hieu"] = chua_hieu
    tg = _legacy_thoi_gian(thoi_gian, ontology_doc, co_chi_so=bool(chi_so),
                           tiep_noi=_str(ticket.get("tham_chieu")) in ("cau_truoc", "ket_qua_tren_man"),
                           question=question, y_dinh=_str(ticket.get("y_dinh")))
    if tg:
        frame["thoi_gian"] = tg
    # GS E940 C2 V1: a ticket that asks back because it names two
    # non-contiguous periods also carries the two single-period frames
    # at frame level (never inside thoi_gian, which stays byte-identical
    # to the base ask-back); the plan layer resolves them in V1 and a
    # later round answers with both. Any other ticket carries no key.
    if isinstance(tg, dict) and tg.get("kieu") == "khong_ro":
        _flat = {k: v.strip() for k, v in thoi_gian.items() if isinstance(v, str) and v.strip()}
        _hai_ky = _two_period_frames(_flat, _str(ticket.get("y_dinh")))
        if _hai_ky:
            frame["hai_ky"] = _hai_ky
    return frame


def _display_only_as_result_view(ticket: dict) -> dict:
    """A ticket whose only request is a display form is a view of the
    result on screen, not a missing topic.

    The model sometimes fills hien_thi.bieu_do (it understood the
    request: draw this chart) yet labels the ticket hoi_lai with
    thieu=[chu_de] because the ticket names no new tool, metric or
    object. The chart request itself is the topic — the table already
    on screen — so the sentence kind is ve_ket_qua with
    tham_chieu=ket_qua_tren_man, exactly what the model writes when it
    classifies the same request directly. A ticket that names its own
    tool, metric or object, or misses anything besides the topic,
    keeps the model's classification."""
    if _str(ticket.get("loai_cau")) != "hoi_lai":
        return ticket
    hien_thi = ticket.get("hien_thi") if isinstance(ticket.get("hien_thi"), dict) else {}
    if not _str(hien_thi.get("bieu_do")):
        return ticket
    if _str(ticket.get("cong_cu")) or _str_list(ticket.get("chi_so")) or (ticket.get("doi_tuong") or []):
        return ticket
    if any(x != "chu_de" for x in _str_list(ticket.get("thieu"))):
        return ticket
    out = dict(ticket)
    out["loai_cau"] = "ve_ket_qua"
    out["thieu"] = []
    if _str(ticket.get("tham_chieu")) in ("", "khong"):
        out["tham_chieu"] = "ket_qua_tren_man"
    return out


def to_legacy_obj(ticket: dict, tools_doc: Optional[dict] = None,
                  ontology_doc: Optional[dict] = None,
                  question: Optional[str] = None) -> Dict[str, Any]:
    """Convert one ticket into the PR-SCHEMA select shape. A ticket whose
    loai_cau is unknown to sentence_kind passes through unchanged, so the
    existing validator rejects it exactly like a bad legacy answer.
    question is the user's own question: a stray verbatim value only
    asks back when it occurs in it (see _legacy_thoi_gian); without it
    the base drop applies."""
    from .sentence_kind import resolve_sentence_kind
    ticket = _display_only_as_result_view(ticket)
    if resolve_sentence_kind(ticket.get("loai_cau")) is None:
        return ticket
    tools_doc = _tools_doc() if tools_doc is None else tools_doc
    ontology_doc = _ontology_doc() if ontology_doc is None else ontology_doc
    out: Dict[str, Any] = {"loai_cau": _str(ticket.get("loai_cau"))}
    tool_name = _str(ticket.get("cong_cu"))
    out["tool"] = tool_name or None
    out["args"] = _build_args(ticket, tools_doc, ontology_doc) if tool_name else None
    missing: List[str] = []
    for item in _str_list(ticket.get("thieu")):
        mapped = _THIEU_TO_MISSING.get(item)
        if mapped and mapped not in missing:
            missing.append(mapped)
    if out["loai_cau"] == "du_lieu" and not tool_name and "topic" not in missing:
        missing.append("topic")
    out["missing"] = missing
    phep_tinh = ticket.get("phep_tinh") if isinstance(ticket.get("phep_tinh"), dict) else {}
    # E312 dot 12: carry an explicit negation flag. A bare negation (no
    # kind) still yields a phep_tinh so the flag is not lost; a False or
    # absent flag changes nothing, keeping older pins byte-identical.
    _phu_dinh = phep_tinh.get("phu_dinh") is True
    if _str(phep_tinh.get("loai")):
        num = _first_number_text(_str(phep_tinh.get("muc_tieu_nguyen_van")))
        out["phep_tinh"] = {"loai": _str(phep_tinh.get("loai")), "cot": "",
                             "dong": [],
                             "muc_tieu": float(num.replace(",", ".")) if num else None}
        if _phu_dinh:
            out["phep_tinh"]["phu_dinh"] = True
    elif _phu_dinh:
        out["phep_tinh"] = {"phu_dinh": True}
    out["khung"] = _build_frame(ticket, ontology_doc, question=question)
    return out

