from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.yaml_chat import nap_chat


def _read_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        doc = nap_chat(f)
    return doc if isinstance(doc, dict) else {}


@dataclass(frozen=True)
class _Matcher:
    canonical: str
    pattern: Any  # re.Pattern before MUSE-N9-REG; now _SynonymPattern (same search/finditer surface)
    gate_bare: str = ""
    gate_material: Tuple[str, ...] = ()


# BAI59-dong: subject-class gate for a bare stem, ONE rule for spaced and
# attached forms. No Hangul literal in this file (ratchet). Particles come
# from ontology.khung.tro_tu_han (hieu_cau). "Is this token a time anchor"
# is owned by the TIME layer (time_expressions.la_moc_thoi_gian_tron); the
# gate never keeps its own time word list or suffix guess.
_PARTICLE_RE: Optional[re.Pattern] = None


def _particle_re() -> Optional[re.Pattern]:
    global _PARTICLE_RE
    if _PARTICLE_RE is None:
        try:
            from app.planner.hieu_cau import tro_tu_han_nhom

            grp = tro_tu_han_nhom()
        except Exception:
            grp = ""
        _PARTICLE_RE = re.compile(grp + "$") if grp else False  # type: ignore[assignment]
    return _PARTICLE_RE or None


def _strip_particles(tu: str) -> str:
    rx = _particle_re()
    return rx.sub("", tu) if rx is not None else tu


def _is_time_anchor(tu: str) -> bool:
    """WHOLE token (not a substring) is a time anchor per the time layer."""
    try:
        from app.planner import time_expressions as _te

        return bool(_te.la_moc_thoi_gian_tron(tu))
    except Exception:
        return False


def _is_material(tu: str, material: Tuple[str, ...]) -> bool:
    for m in material:
        if not m:
            continue
        if tu == m:
            return True
        if len(m) >= 2 and tu.endswith(m):
            return True
    return False


def _has_hangul(tu: str) -> bool:
    return any(0xAC00 <= ord(c) <= 0xD7A3 for c in tu)


def _subject_gate_allows(text: str, start: int, material: Tuple[str, ...]) -> bool:
    """Allow a bare stem only when its subject noun is not a foreign class.

    The subject noun is the token ADJACENT to the stem (particles
    stripped). Time anchors are modifiers standing before it, not the
    subject: drop trailing tokens (one or two joined) the time layer
    recognises as a WHOLE anchor, then judge the last remaining token.
    No token left (bare stem / time anchors only) -> allow. Subject is a
    material root (equal, or a compound ending in a root of >= 2
    syllables) or has no Hangul (Latin/digit code) -> allow. Any other
    Hangul noun -> block, without listing it anywhere.
    """
    tokens = text[:start].split()
    while tokens:
        dropped = False
        for k in (2, 1):
            if len(tokens) >= k and _is_time_anchor(_strip_particles(" ".join(tokens[-k:]))):
                del tokens[-k:]
                dropped = True
                break
        if not dropped:
            break
    if not tokens:
        return True
    subj = _strip_particles(tokens[-1])
    if not subj:
        return True
    return _is_material(subj, material) or not _has_hangul(subj)


def _matcher_matches(matcher: _Matcher, text: str) -> bool:
    if matcher.gate_bare:
        for m in matcher.pattern.finditer(text):
            if _subject_gate_allows(text, m.start(), matcher.gate_material):
                return True
        return False
    return matcher.pattern.search(text) is not None


# --- Fast synonym patterns (MUSE-N9-REG) -----------------------------------
# Boundary semantics are EXACTLY the ones the old regexes encoded (BAI59):
# one shared boundary definition, symmetric on both sides, chosen by the
# synonym's own first/last character.
# - starts with Hangul: anything may precede except a digit or "_" (a digit
#   before is a date value, not a boundary; Latin or Hangul may precede).
# - starts with ASCII letter/digit: classic \b behaviour, plus a Hangul
#   syllable before (script change is a boundary).
# - starts with anything else: (?:^|\b), the old vi/en behaviour.
# - ends with Hangul: end, \b, a following Hangul syllable, or a following
#   ASCII letter/digit all close the match; ends otherwise: \b, end, or a
#   following Hangul syllable.
# - excluded_before stems block a synonym when one of them (optionally
#   followed by one space) stands immediately before it.
# - synonyms are tried longest-first, so a longer compound form wins over
#   its own stem at the same position.
#
# The old code compiled ONE regex per spec with the guards and lookbehinds
# repeated inside every alternative, all under re.IGNORECASE. That cost
# ~2.7 s of cold start: re._compiler._optimize_charset re-processed the
# repeated large charsets (\w, the Hangul range) once per alternative
# (measured: guarded+IGNORECASE 1.80 s vs plain alternation 0.03 s for the
# same synonym sets). _SynonymPattern instead compiles ONE plain
# alternation (escaped synonyms, longest first, re.IGNORECASE) to find
# candidate positions, then tries the branches at each candidate position
# in the original order and checks the guards in Python. Group 1 of the
# old pattern always covered exactly the synonym (the guards are
# zero-width), so _SynonymMatch reports span(1) == span(0) == the synonym
# span, as the old grouped pattern did.
_LEFT_HANGUL_START = 0
_LEFT_ASCII_START = 1
_LEFT_OTHER_START = 2
_RIGHT_HANGUL_END = 0
_RIGHT_OTHER_END = 1

# Characters that [A-Za-z0-9] also matches under re.IGNORECASE (the Unicode
# case mates of ASCII letters), written as escapes: long s, Kelvin sign,
# dotless i, dotted capital I. Verified against the root interpreter.
_ASCII_CLASS_EXTRA = frozenset("\u017f\u212a\u0131\u0130")


def _is_hangul_char(ch: str) -> bool:
    return 0xAC00 <= ord(ch) <= 0xD7A3


def _is_word_char(ch: str) -> bool:
    # re \w for str patterns: alphanumeric (str.isalnum) or underscore.
    return ch == "_" or ch.isalnum()


def _chars_equal(a: str, b: str) -> bool:
    """One-character equality under re.IGNORECASE (Unicode rules).

    Two characters match when they are equal, share a one-character
    lowercase, or share a one-character uppercase. U+0130 (dotted capital
    I) is special: its full lowercase is two characters, but the regex
    engine's simple mapping pairs it with "i"/"I", so it is handled
    explicitly. Multi-character folds (e.g. sharp s -> "SS") never make
    two single characters equal here, exactly as in the regex engine.
    """
    if a == b:
        return True
    if a == "\u0130" or b == "\u0130":
        other = b if a == "\u0130" else a
        return other == "i" or other == "I"
    la, lb = a.lower(), b.lower()
    if len(la) == 1 and la == lb:
        return True
    ua, ub = a.upper(), b.upper()
    if len(ua) == 1 and ua == ub:
        return True
    return False


def _literal_at(text: str, pos: int, lit: str) -> bool:
    if pos < 0 or pos + len(lit) > len(text):
        return False
    for i, ch in enumerate(lit):
        if not _chars_equal(text[pos + i], ch):
            return False
    return True


def _left_guard_ok(kind: int, text: str, pos: int) -> bool:
    if pos == 0:
        return True
    prev = text[pos - 1]
    if kind == _LEFT_HANGUL_START:
        return prev not in "0123456789_"
    if kind == _LEFT_ASCII_START:
        return _is_hangul_char(prev) or not _is_word_char(prev)
    return _is_word_char(prev) != _is_word_char(text[pos])


def _right_guard_ok(kind: int, text: str, end: int) -> bool:
    if end == len(text):
        return True
    nxt = text[end]
    if _is_hangul_char(nxt):
        return True
    if kind == _RIGHT_HANGUL_END:
        if nxt.isascii() and nxt.isalnum():
            return True
        if nxt in _ASCII_CLASS_EXTRA:
            return True
    return _is_word_char(text[end - 1]) != _is_word_char(nxt)


def _excluded_at(text: str, pos: int, stems: Tuple[str, ...]) -> bool:
    for e in stems:
        if _literal_at(text, pos - len(e), e):
            return True
        if _literal_at(text, pos - len(e) - 1, e + " "):
            return True
    return False


def _fold_key(ch: str) -> str:
    # First-character index key: characters that can be equal under
    # _chars_equal share a key, except pairs joined only by a shared
    # uppercase (dotless i vs i), which the second index covers.
    if ch == "\u0130":
        return "i"
    return ch.casefold()


class _SynonymMatch:
    """Match object with the surface callers use: span/start/end/group.

    The old pattern had exactly one group covering the whole match, so
    group 0 and group 1 are the same span.
    """

    __slots__ = ("_text", "_start", "_end")

    def __init__(self, text: str, start: int, end: int):
        self._text = text
        self._start = start
        self._end = end

    def _check(self, group: int) -> None:
        if group not in (0, 1):
            raise IndexError("no such group")

    def span(self, group: int = 0) -> Tuple[int, int]:
        self._check(group)
        return (self._start, self._end)

    def start(self, group: int = 0) -> int:
        self._check(group)
        return self._start

    def end(self, group: int = 0) -> int:
        self._check(group)
        return self._end

    def group(self, *groups: int):
        if not groups:
            groups = (0,)
        out = []
        for g in groups:
            self._check(g)
            out.append(self._text[self._start:self._end])
        return out[0] if len(out) == 1 else tuple(out)

    def __getitem__(self, group: int) -> str:
        return self.group(group)


class _SynonymPattern:
    """Drop-in replacement for the per-spec guarded regex.

    branches: list of (synonym, left_guard_kind, right_guard_kind) in the
    original trial order (longest first). excluded: the spec's
    excluded_before stems (lowercased). search/finditer/match reproduce
    the old pattern's results; the plain alternation regex is only used
    to locate candidate positions quickly.
    """

    def __init__(self, branches: List[Tuple[str, int, int]], excluded: Tuple[str, ...]):
        self._branches = list(branches)
        self._excluded = tuple(excluded)
        self.pattern = "(" + "|".join(re.escape(b[0]) for b in self._branches) + ")"
        self.flags = re.IGNORECASE
        self._plain = re.compile(self.pattern, re.IGNORECASE)
        self._by_fold: Dict[str, List[int]] = {}
        self._by_upper: Dict[str, List[int]] = {}
        for i, b in enumerate(self._branches):
            first = b[0][0]
            self._by_fold.setdefault(_fold_key(first), []).append(i)
            up = first.upper()
            if len(up) == 1:
                self._by_upper.setdefault(up, []).append(i)

    def _candidate_indices(self, ch: str) -> List[int]:
        idx = set(self._by_fold.get(_fold_key(ch), ()))
        up = ch.upper()
        if len(up) == 1:
            idx.update(self._by_upper.get(up, ()))
        return sorted(idx)

    def _match_at(self, text: str, pos: int) -> Optional[_SynonymMatch]:
        if pos >= len(text):
            return None
        if self._excluded and _excluded_at(text, pos, self._excluded):
            return None
        for i in self._candidate_indices(text[pos]):
            syn, left_kind, right_kind = self._branches[i]
            if not _literal_at(text, pos, syn):
                continue
            if not _left_guard_ok(left_kind, text, pos):
                continue
            if not _right_guard_ok(right_kind, text, pos + len(syn)):
                continue
            return _SynonymMatch(text, pos, pos + len(syn))
        return None

    def search(self, text: str, pos: int = 0, endpos: Optional[int] = None) -> Optional[_SynonymMatch]:
        if endpos is not None:
            text = text[:endpos]
        start = max(pos, 0)
        while start <= len(text):
            cand = self._plain.search(text, start)
            if cand is None:
                return None
            m = self._match_at(text, cand.start())
            if m is not None:
                return m
            start = cand.start() + 1
        return None

    def match(self, text: str, pos: int = 0, endpos: Optional[int] = None) -> Optional[_SynonymMatch]:
        if endpos is not None:
            text = text[:endpos]
        if pos < 0:
            pos = 0
        if pos > len(text):
            return None
        return self._match_at(text, pos)

    def fullmatch(self, text: str, pos: int = 0, endpos: Optional[int] = None) -> Optional[_SynonymMatch]:
        if endpos is not None:
            text = text[:endpos]
        m = self.match(text, pos)
        if m is not None and m.end() == len(text):
            return m
        return None

    def finditer(self, text: str, pos: int = 0, endpos: Optional[int] = None):
        if endpos is not None:
            text = text[:endpos]
        start = max(pos, 0)
        while start <= len(text):
            m = self.search(text, start)
            if m is None:
                return
            yield m
            start = m.end() if m.end() > start else start + 1

    def __repr__(self) -> str:
        return "_SynonymPattern(%r)" % (self.pattern,)


def _synonym_branch(s: str) -> Tuple[str, int, int]:
    if _is_hangul_char(s[0]):
        left = _LEFT_HANGUL_START
    elif s[0].isascii() and s[0].isalnum():
        left = _LEFT_ASCII_START
    else:
        left = _LEFT_OTHER_START
    right = _RIGHT_HANGUL_END if _is_hangul_char(s[-1]) else _RIGHT_OTHER_END
    return (s, left, right)


def _compile_synonyms(mapping: Dict[str, Any]) -> List[_Matcher]:
    matchers: List[_Matcher] = []
    for _, spec in (mapping or {}).items():
        canonical = str(spec.get("canonical") or "").strip()
        if not canonical:
            continue
        synonyms = spec.get("synonyms") or []
        parts: List[str] = []
        for s in synonyms:
            s = str(s or "").strip().lower()
            if not s:
                continue
            parts.append(s)
        if not parts:
            continue
        parts.sort(key=len, reverse=True)
        _excl: List[str] = []
        for _e in (spec.get("excluded_before") or []):
            _e = str(_e or "").strip().lower()
            if not _e:
                continue
            _excl.append(_e)
        # BAI59v4: subject-class gate, read from YAML (subject_gate: bare +
        # material class). The bare stem leaves the shared alternation and
        # gets its own matcher so the gate is checked per occurrence;
        # compound/material stems keep the old shared pattern unchanged.
        _gate = spec.get("subject_gate") if isinstance(spec.get("subject_gate"), dict) else {}
        _gate_bare = str(_gate.get("bare") or "").strip().lower()
        _gate_material = tuple(
            str(m or "").strip().lower()
            for m in (_gate.get("material") or [])
            if str(m or "").strip()
        )
        _normal = [s for s in parts if s != _gate_bare] if _gate_bare else parts
        if _normal:
            pat = _SynonymPattern([_synonym_branch(s) for s in _normal], tuple(_excl))
            matchers.append(_Matcher(canonical=canonical, pattern=pat))
        if _gate_bare and _gate_bare in parts:
            _gpat = _SynonymPattern([_synonym_branch(_gate_bare)], tuple(_excl))
            matchers.append(_Matcher(canonical=canonical, pattern=_gpat, gate_bare=_gate_bare, gate_material=_gate_material))
    return matchers


# Cau hoi that ngan; cau dai hon gan nhu chac chan dan van ban khac -> khong doan chu de tu no
_CHU_DE_CAU_TOI_DA = 500


def _bo_dau(s: str) -> str:
    """Chu thuong, bo dau tieng Viet (d gach -> d), gop khoang trang: "quét"/"quet"/"QUÉT" khop cung mot mau."""
    t = unicodedata.normalize("NFD", s.lower().replace("đ", "d").replace("Đ", "d"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip()


def _compile_list(items: Any) -> List[re.Pattern]:
    """Danh sach regex trong YAML. Mau hong bi bo qua (khong de mot dong YAML sai lam vo ca registry)."""
    out: List[re.Pattern] = []
    for s in items if isinstance(items, list) else []:
        try:
            out.append(re.compile(str(s), re.IGNORECASE))
        except re.error:
            continue
    return out


class DomainRegistry:
    """Config-driven domain registry for entity/action/group-by parsing.

    Designed to be extended by editing YAML files (text changes) rather than adding code.
    """

    def __init__(self, ontology_path: Optional[str] = None):
        root = Path(__file__).resolve().parents[1]  # Backend/app
        default_path = root / "config" / "ontology.yaml"
        path = Path(ontology_path) if ontology_path else default_path
        self._doc = _read_yaml(path)

        self._entity_matchers = _compile_synonyms(self._doc.get("entities") or {})
        # Tu uu tien (priority_synonyms) duoc xet TRUOC thu tu entity trong YAML.
        self._priority_entity_matchers = _compile_synonyms({
            k: {"canonical": (v or {}).get("canonical"), "synonyms": (v or {}).get("priority_synonyms"),
                "excluded_before": (v or {}).get("excluded_before"),
                "subject_gate": (v or {}).get("subject_gate")}
            for k, v in (self._doc.get("entities") or {}).items()
            if isinstance(v, dict) and v.get("priority_synonyms")
        })
        self._action_matchers = _compile_synonyms(self._doc.get("actions") or {})
        self._dimension_matchers = _compile_synonyms(self._doc.get("dimensions") or {})
        self._metric_matchers = _compile_synonyms(self._doc.get("metrics") or {})
        # B65-4d: dang HOI mot chieu ("loi gi", "which defects") — tach khoi synonyms vi parse_group_by chay ca cau
        # dau phien ("hom qua TMS co loi gi khong" khong duoc tu chia theo symptom). Chi E4 doc.
        self._dimension_ask_matchers = _compile_synonyms({
            k: {"canonical": (v or {}).get("canonical"), "synonyms": (v or {}).get("dang_hoi")}
            for k, v in (self._doc.get("dimensions") or {}).items()
            if isinstance(v, dict) and v.get("dang_hoi")
        })
        cd = self._doc.get("chu_de_chi_kho")
        cd = cd if isinstance(cd, dict) else {}
        self._chu_de_kho_khop = _compile_list(cd.get("khop"))
        self._chu_de_kho_loai = _compile_list(cd.get("loai_tru"))
        # B65-4d luot 4: lop thu nguoi dung hoi ma chua cong cu nao lam duoc (serial, khung gio, thong so may)
        self._chua_co_cc = []
        for m in self._doc.get("chua_co_cong_cu") or []:
            if isinstance(m, dict) and m.get("khoa") and m.get("khop"):
                self._chua_co_cc.append((m, _compile_list(m.get("khop")), _compile_list(m.get("loai_tru"))))
        # 1B-G1 (S2): continuation words (ontology.follow_up_markers)
        self._follow_up = _compile_list(self._doc.get("follow_up_markers"))
        self._vague_follow_up = _compile_list(self._doc.get("vague_follow_ups"))
        self._reply_in_language = _compile_list(self._doc.get("reply_in_language"))
        # 1B-G1 (S2): phrases naming several data tools (ontology.ambiguous_phrases)
        self._ambiguous = []
        for m in self._doc.get("ambiguous_phrases") or []:
            if isinstance(m, dict) and m.get("tools") and m.get("match"):
                pins = {str(k): _compile_list(v) for k, v in (m.get("pins") or {}).items()}
                self._ambiguous.append(([str(x) for x in m["tools"]], _compile_list(m.get("match")), pins,
                                        _compile_list(m.get("excluded"))))

    def is_follow_up(self, text: str | None) -> bool:
        """The question carries a continuation word of ontology.follow_up_markers; empty / too long -> False."""
        if not isinstance(text, str) or not text.strip() or len(text) > _CHU_DE_CAU_TOI_DA:
            return False
        nfd = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).replace("đ", "d").replace("Đ", "D"))
        t = unicodedata.normalize("NFC", "".join(c for c in nfd if not unicodedata.combining(c))).lower()
        return any(p.search(t) for p in self._follow_up)

    def is_vague_follow_up(self, text: str | None) -> bool:
        """The question is a follow-up whose only topic is a vague noun (ontology.vague_follow_ups)."""
        if not isinstance(text, str) or not text.strip() or len(text) > _CHU_DE_CAU_TOI_DA:
            return False
        nfd = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).replace("đ", "d").replace("Đ", "D"))
        t = unicodedata.normalize("NFC", "".join(c for c in nfd if not unicodedata.combining(c))).lower()
        return any(p.search(t) for p in self._vague_follow_up)

    def is_reply_in_language(self, text: str | None) -> bool:
        """The whole question asks the last answer again in another language (ontology.reply_in_language)."""
        if not isinstance(text, str) or not text.strip() or len(text) > _CHU_DE_CAU_TOI_DA:
            return False
        nfd = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).replace("đ", "d").replace("Đ", "D"))
        t = unicodedata.normalize("NFC", "".join(c for c in nfd if not unicodedata.combining(c))).lower()
        return any(p.search(t) for p in self._reply_in_language)

    def ambiguous_tools(self, text: str | None) -> Optional[dict]:
        """First ontology.ambiguous_phrases entry whose phrase is in the question, with no excluded pattern and no
        pin of any tool -> {"tools": [...], "phrase": the matched text as the user wrote it}; else None.
        A pin of a listed tool means the question already chose -> None (the plan stands)."""
        if not isinstance(text, str) or not text.strip() or len(text) > _CHU_DE_CAU_TOI_DA:
            return None
        # Accent-stripped, NFC again so Hangul jamo recombine; no space folding, so positions match `text`
        nfd = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).replace("đ", "d").replace("Đ", "D"))
        src = unicodedata.normalize("NFC", text)
        t = unicodedata.normalize("NFC", "".join(c for c in nfd if not unicodedata.combining(c))).lower()
        for tools, match, pins, excluded in self._ambiguous:
            hit = next((h for h in (p.search(t) for p in match) if h), None)
            if hit is None or any(p.search(t) for p in excluded):
                continue
            if any(any(p.search(t) for p in pins.get(tool, ())) for tool in tools):
                return None
            phrase = src[hit.start():hit.end()] if len(src) == len(t) else hit.group(0)
            return {"tools": list(tools), "phrase": phrase.strip()}
        return None

    def chu_de_chi_kho(self, text: str | None) -> bool:
        """B10s2b2g: cau hoi chi so CHI kho ban sao co (luot quet). Cau rat dai / khong phai chuoi -> False: khong
        chac thi de duong cu xu ly."""
        if not isinstance(text, str) or not text.strip() or len(text) > _CHU_DE_CAU_TOI_DA:
            return False
        t = _bo_dau(text)
        if any(p.search(t) for p in self._chu_de_kho_loai):
            return False
        return any(p.search(t) for p in self._chu_de_kho_khop)

    def chua_co_cong_cu(self, text: str | None, da_co=(), thuc_the_co=()) -> Optional[dict]:
        """B65-4d luot 4: muc dau tien trong ontology.chua_co_cong_cu khop cau ma khoa KHONG nam trong da_co (khoa
        cac cong cu dang co: group_by + ho_tro, app.py tinh tu tools.yaml) -> dict muc do; khong thi None.
        Muc loai "measure" (thuoc do chua co) bi bo qua khi cau DA neu mot thuoc do / loai du lieu ma cong cu dang
        co tra duoc (thuc_the_co = entity cua tools.yaml): "so luong serial loi hom qua" la so loi, chu "serial" chi
        la cach goi. Muc filter (khung gio) van xet: co loai du lieu nhung bo loc thi chua co.
        Cau rong / qua dai / khong phai chuoi -> None: khong chac thi de duong cu."""
        if not isinstance(text, str) or not text.strip() or len(text) > _CHU_DE_CAU_TOI_DA:
            return None
        # Ky tu vo hinh (Cf: zero-width, BOM, WJ) chen giua "19h04<ZWSP> den" lam truot mau -> bo truoc khi do
        sach = "".join(c for c in text if unicodedata.category(c) != "Cf")
        t = _bo_dau(sach)
        co = {str(k) for k in (da_co or ())}
        tt_co = {str(k) for k in (thuc_the_co or ())}
        do_co = None  # tinh luoi: chi khi gap muc measure
        for m, khop, loai in self._chua_co_cc:
            if str(m.get("khoa")) in co or any(p.search(t) for p in loai):
                continue
            if str(m.get("loai")) == "measure" and tt_co:
                if do_co is None:
                    ent = self.canonical_entity(sach, fallback=None)
                    do_co = (ent in tt_co) or any(self.metric_entity(x) in tt_co for x in self.parse_metrics(sach))
                if do_co:
                    continue
            if any(p.search(t) for p in khop):
                return dict(m)
        return None

    def known_entities(self) -> list:
        """Ten cac thuc the hop le (production, defect, loss_time, ...).

        Dung de phat hien khi LLM tra ve entity rac ("thang 3") — luc do phai
        lay lai chu de tu ngu canh chu khong duoc mac dinh ve 'production'.
        """
        return [m.canonical for m in self._entity_matchers]

    def canonical_entity(self, text: str | None, fallback: str | None = None) -> Optional[str]:
        t = (text or "").strip().lower()
        if not t:
            return fallback
        for m in getattr(self, "_priority_entity_matchers", []):
            if _matcher_matches(m, t):
                return m.canonical
        for m in self._entity_matchers:
            if _matcher_matches(m, t):
                return m.canonical
        return fallback

    def priority_entity(self, text: str | None) -> Optional[str]:
        """Entity co tu UU TIEN trong cau (vd. OP, thoi gian van hanh -> oee), hoac None."""
        t = (text or "").strip().lower()
        for m in getattr(self, "_priority_entity_matchers", []):
            if t and _matcher_matches(m, t):
                return m.canonical
        return None

    def canonical_action(self, text: str | None, fallback: str | None = None) -> Optional[str]:
        t = (text or "").strip().lower()
        if not t:
            return fallback
        for m in self._action_matchers:
            if m.pattern.search(t):
                return m.canonical
        return fallback

    def matches_action(self, text: str | None, action: str) -> bool:
        """Cau hoi co chua dong tu cua MOT action cu the khong.

        canonical_action() tra ve matcher dau tien: "thong ke ... chi tiet ..."
        luon ra "report" va nuot mat y "chi tiet" (= liet ke ban ghi).
        """
        t = (text or "").strip().lower()
        if not t:
            return False
        want = str(action or "").strip().lower()
        return any(m.canonical == want and m.pattern.search(t) for m in self._action_matchers)

    def parse_group_by(self, text: str | None) -> List[str]:
        t = (text or "").strip().lower()
        if not t:
            return []

        # Try to focus on the segment after 'theo'/'by'/'per'/'별'
        gb_segment = t
        m = re.search(r"\b(theo|by|per)\b(.+)$", t)
        if m:
            gb_segment = m.group(2)

        # "theo line, nha may TMS" — ten NHA MAY khong phai chieu nhom. Bo cum do
        # truoc khi so khop, neu khong chu "may" trong "nha may" bi hieu la chieu
        # 'equipment' va bang bi gom sai (eval A03/A07, 18/09).
        gb_segment = re.sub(r"(nh[aà]\s*m[aá]y|nha\s*may|factory|plant)\s*[\w\-]*", " ", gb_segment)

        dims: List[str] = []
        for matcher in self._dimension_matchers:
            if matcher.pattern.search(gb_segment):
                dims.append(matcher.canonical)

        # Stable order: keep the order defined in ontology.yaml by preserving matcher list order.
        # Remove duplicates while preserving order.
        out: List[str] = []
        seen = set()
        for d in dims:
            if d in seen:
                continue
            seen.add(d)
            out.append(d)
        return out

    def parse_chieu_hoi(self, text: str | None) -> List[str]:
        """Chieu duoc hoi bang dang cau hoi (ontology dimensions.*.dang_hoi), thu tu nhu YAML. Khong khop -> []."""
        # Gop khoang trang: mau YAML viet mot dau cach ("lỗi gì"), nguoi dung go "lỗi   gì"
        t = re.sub(r"\s+", " ", (text or "")).strip().lower()
        if not t:
            return []
        out: List[str] = []
        for m in getattr(self, "_dimension_ask_matchers", []):
            if m.canonical not in out and m.pattern.search(t):
                out.append(m.canonical)
        return out

    def parse_metrics(self, text: str | None) -> List[str]:
        t = (text or "").strip().lower()
        if not t:
            return []

        found: List[str] = []
        for matcher in self._metric_matchers:
            if matcher.pattern.search(t):
                found.append(matcher.canonical)

        # Remove duplicates while preserving order.
        out: List[str] = []
        seen = set()
        for m in found:
            if m in seen:
                continue
            seen.add(m)
            out.append(m)
        return out

    def metric_entity(self, metric_id: str | None) -> Optional[str]:
        mid = str(metric_id or "").strip()
        if not mid:
            return None
        metrics = self._doc.get("metrics")
        if not isinstance(metrics, dict):
            return None
        mdef = metrics.get(mid)
        if not isinstance(mdef, dict):
            return None
        ent = mdef.get("entity")
        if not ent:
            return None
        ent_str = str(ent).strip()
        return ent_str or None


_registry_singleton: Optional[DomainRegistry] = None


def get_registry() -> DomainRegistry:
    global _registry_singleton
    if _registry_singleton is None:
        _registry_singleton = DomainRegistry()
    return _registry_singleton


def chua_co_cong_cu(text: str | None, da_co=(), thuc_the_co=()) -> Optional[dict]:
    """Loi tat cho registry.chua_co_cong_cu; loi bat ky -> None (khong chac thi khong chan)."""
    try:
        return get_registry().chua_co_cong_cu(text, da_co, thuc_the_co)
    except Exception:
        return None


def is_follow_up(text: str | None) -> bool:
    """Shortcut for registry.is_follow_up; any error -> False (not sure -> no marker)."""
    try:
        return get_registry().is_follow_up(text)
    except Exception:
        return False


def is_vague_follow_up(text: str | None) -> bool:
    """Shortcut for registry.is_vague_follow_up; any error -> False (not sure -> the plan stands)."""
    try:
        return get_registry().is_vague_follow_up(text)
    except Exception:
        return False


def is_reply_in_language(text: str | None) -> bool:
    """Shortcut for registry.is_reply_in_language; any error -> False (not sure -> the plan stands)."""
    try:
        return get_registry().is_reply_in_language(text)
    except Exception:
        return False


def ambiguous_tools(text: str | None) -> Optional[dict]:
    """Shortcut for registry.ambiguous_tools; any error -> None (not sure -> no ask)."""
    try:
        return get_registry().ambiguous_tools(text)
    except Exception:
        return None


def chu_de_chi_kho(text: str | None) -> bool:
    """Loi tat cho registry.chu_de_chi_kho; loi bat ky -> False (khong chac thi khong doi duong)."""
    try:
        return get_registry().chu_de_chi_kho(text)
    except Exception:
        return False
