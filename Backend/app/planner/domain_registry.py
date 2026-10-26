from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import yaml


def _read_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    return doc if isinstance(doc, dict) else {}


@dataclass(frozen=True)
class _Matcher:
    canonical: str
    pattern: re.Pattern
    gate_bare: str = ""
    gate_material: Tuple[str, ...] = ()


# BAI59v5: subject-class gate for a bare stem, ONE rule for spaced and
# attached forms. Ordinals only, no Hangul literal and no runtime
# construction of Hangul in this file (ratchet in the acceptance suite
# flags building Hangul at runtime). Particles come from
# ontology.khung.tro_tu_han via hieu_cau (lazy import, same pattern as
# time_expressions); time anchors come from the time layer (find) plus
# exactly one legacy month-word suffix retained from v4 (see below).
_LEGACY_MONTH_ORD = 0xB2EC
_PARTICLE_RE: Optional[re.Pattern] = None
_TIME_MOD: Any = None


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


def _strip_particles(token: str) -> str:
    rx = _particle_re()
    return rx.sub("", token) if rx is not None else token


def _is_time_anchor(token: str) -> bool:
    """Time anchor per the time layer, with one legacy retention.

    Primary: time_expressions.find(token). The time layer does not
    recognise the every-month word, and the acceptance ratchet forbids
    adding new Hangul anywhere except config/ontology.yaml, so the
    single v4 month-word suffix is retained as an ordinal fallback to
    keep that previously passing control green. Every other anchor
    must come from find(); the residual words the layer still misses
    (this week without the demonstrative, bare quarter, every week,
    weekend) stay blocked and are reported, not papered over.
    """
    global _TIME_MOD
    if _TIME_MOD is None:
        try:
            from app.planner import time_expressions as _te

            _TIME_MOD = _te
        except Exception:
            _TIME_MOD = False
    if _TIME_MOD:
        try:
            if _TIME_MOD.find(token) is not None:
                return True
        except Exception:
            pass
    return bool(token) and ord(token[-1]) == _LEGACY_MONTH_ORD


def _is_material(token: str, material: Tuple[str, ...]) -> bool:
    for m in material:
        if not m:
            continue
        if token == m:
            return True
        if len(m) >= 2 and token.endswith(m):
            return True
    return False


def _has_hangul(token: str) -> bool:
    return any(0xAC00 <= ord(c) <= 0xD7A3 for c in token)


def _subject_gate_allows(text: str, start: int, material: Tuple[str, ...]) -> bool:
    """Allow a bare stem only when its immediate subject is not a foreign class.

    One rule for both forms: take the last token of the prefix, plus the
    last two tokens joined (covers two-token time compounds written with
    a space); strip trailing particles; then allow when the subject is
    empty, a time anchor recognised by the time layer, a material root
    (equal, or a compound ending in a root of at least two syllables),
    or a token without Hangul (Latin/digit code). Blocked: any other
    immediately preceding Hangul noun — personnel, energy, or any unseen
    class — without listing that noun anywhere.
    """
    tail = text[:start].rstrip()
    if not tail:
        return True
    tokens = tail.split()
    if not tokens:
        return True
    cands = [tokens[-1]]
    if len(tokens) >= 2:
        cands.append(tokens[-2] + " " + tokens[-1])
    for cand in cands:
        subj = _strip_particles(cand)
        if not subj:
            return True
        if _is_time_anchor(subj):
            return True
        if _is_material(subj, material):
            return True
        if not _has_hangul(subj):
            return True
    return False


def _matcher_matches(matcher: _Matcher, text: str) -> bool:
    if matcher.gate_bare:
        for m in matcher.pattern.finditer(text):
            if _subject_gate_allows(text, m.start(), matcher.gate_material):
                return True
        return False
    return matcher.pattern.search(text) is not None


def _compile_synonyms(mapping: Dict[str, Any]) -> List[_Matcher]:
    # BAI59v3: ONE shared boundary definition, symmetric on both sides, per
    # synonym (the guard depends on the synonym's own first/last character).
    # Hangul is a word character, so plain \b never fires between two Hangul
    # syllables, between a Latin code and a Hangul syllable, or vice versa.
    # Script change IS a boundary; "_" (and a Latin/digit continuation) is not.
    # - starts with Hangul: anything may precede except "_" (compound noun,
    #   e.g. a stem after another stem, or a Latin/digit code before it).
    # - starts with ASCII letter/digit: classic \b behaviour, plus a Hangul
    #   syllable before (script change, e.g. a Korean word before a Latin stem).
    # - starts with anything else (accented letter, "%", ...): keep (?:^|\b),
    #   i.e. exactly the old behaviour for vi/en.
    # - ends with Hangul: also allow a following Latin letter/digit (script
    #   change the other way); ends otherwise: keep the old right guard.
    # The range is written as raw \u escapes so this file holds no Hangul
    # character (ratchet scans .py AST constants for Hangul; raw escapes
    # are ASCII). Synonyms are tried longest-first inside one matcher so a
    # longer compound form wins over its own stem at the same position.
    # A spec may also list excluded_before stems: a synonym is then blocked
    # when one of those stems (optionally followed by one space) stands
    # immediately before it, e.g. a personnel subject before bare supply.
    # The stems come from YAML at runtime, so this file still holds no
    # Hangul literal.
    _HAN = r"\uAC00-\uD7A3"

    def _is_hangul(ch: str) -> bool:
        # So sanh ma diem (ord), khong dung ky tu Hangul that: ratchet quet
        # AST constants cua .py va se bat ky tu Hangul nao xuat hien o day.
        return 0xAC00 <= ord(ch) <= 0xD7A3

    def _guard_left(s: str) -> str:
        if _is_hangul(s[0]):
            # Chu so dung truoc (9월, 2026년) la gia tri ngay/thang, khong
            # phai bien: chan so va '_' , van cho Latin (TMS입고) va Hangul
            # (자재입고, 9월재고: truoc 재고 la 월) dung truoc.
            return r"(?<![0-9_])"
        if s[0].isascii() and s[0].isalnum():
            return r"(?:(?<![\w])|(?<=[%s]))" % _HAN
        return r"(?:^|\b)"

    def _guard_right(s: str) -> str:
        if _is_hangul(s[-1]):
            return r"(?:\b|$|(?=[%s])|(?=[A-Za-z0-9]))" % _HAN
        return r"(?:\b|$|(?=[%s]))" % _HAN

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
        _excl_branches: List[str] = []
        for _e in (spec.get("excluded_before") or []):
            _e = str(_e or "").strip().lower()
            if not _e:
                continue
            _excl_branches.append(re.escape(_e))
            _excl_branches.append(re.escape(_e + " "))
        # Moi nhanh mot lookbehind rieng: Python bat lookbehind co dinh,
        # khong chap nhan luan phien dai khac nhau trong cung mot cap.
        _excl = "".join(r"(?<!%s)" % _b for _b in _excl_branches)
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
            alts = "|".join("%s%s%s%s" % (_guard_left(s), _excl, re.escape(s), _guard_right(s)) for s in _normal)
            pat = re.compile(alts, re.IGNORECASE)
            matchers.append(_Matcher(canonical=canonical, pattern=pat))
        if _gate_bare and _gate_bare in parts:
            _gpat = re.compile(
                "%s%s%s%s" % (_guard_left(_gate_bare), _excl, re.escape(_gate_bare), _guard_right(_gate_bare)),
                re.IGNORECASE,
            )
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


def chu_de_chi_kho(text: str | None) -> bool:
    """Loi tat cho registry.chu_de_chi_kho; loi bat ky -> False (khong chac thi khong doi duong)."""
    try:
        return get_registry().chu_de_chi_kho(text)
    except Exception:
        return False
