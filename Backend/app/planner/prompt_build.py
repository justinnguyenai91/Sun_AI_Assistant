"""System-prompt builder driven by config/prompt_spec.yaml (MUSE-PR-BUILD).

The prompt is assembled from the spec only: hand-written sections render
their rules in spec order, and the two generated sections are produced from
live configuration (tool contracts from tools.yaml, time examples from
ontology.yaml), never typed here. The legacy hand-assembled prompt in
tool_selector._build_messages stays the default; this builder is used only
when PROMPT_BUILD=spec (see prompt_build_mode and the branch there).

Tool contracts prefer the M2 generator (tool_selector.tool_contract_block)
when it exists and fall back to rendering the current tool descriptions.
Time examples mirror the ones _khoi_thoi_gian_prompt renders from the same
ontology table (one example per time kind).
"""
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

_SPEC_PATH = Path(__file__).resolve().parents[1] / "config" / "prompt_spec.yaml"
_SPEC_DOC: Optional[dict] = None
_SPEC_STAMP = None

SECTION_ORDER = (
    "role_context",
    "sentence_kind",
    "parameters",
    "history_askback",
    "tool_contracts",
    "priority_terms",
    "time_examples",
)
GENERATED_SECTIONS = ("tool_contracts", "priority_terms", "time_examples")


def prompt_build_mode() -> str:
    """PROMPT_BUILD config flag, read at call time: 'spec' or 'legacy' (default)."""
    return "spec" if str(os.getenv("PROMPT_BUILD") or "").strip().lower() == "spec" else "legacy"


def load_spec(spec_doc: Optional[dict] = None) -> dict:
    """The prompt spec doc: the argument when given, else prompt_spec.yaml
    (cached by file stamp, the same pattern as tool_selector._doc)."""
    global _SPEC_DOC, _SPEC_STAMP
    if spec_doc is not None:
        return spec_doc
    try:
        st = _SPEC_PATH.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if _SPEC_DOC is None or stamp != _SPEC_STAMP:
        from app.yaml_chat import nap_chat

        with _SPEC_PATH.open("r", encoding="utf-8") as f:
            _SPEC_DOC = nap_chat(f) or {}
        _SPEC_STAMP = stamp
    return _SPEC_DOC


def spec_sections(spec_doc: Optional[dict] = None) -> List[dict]:
    """Spec sections in SECTION_ORDER (sections missing from the spec are skipped)."""
    doc = load_spec(spec_doc)
    by_name = {}
    for sec in doc.get("sections") or []:
        if isinstance(sec, dict) and sec.get("name"):
            by_name[str(sec["name"])] = sec
    return [by_name[name] for name in SECTION_ORDER if name in by_name]


def _real_tools_doc() -> dict:
    from . import tool_selector

    return tool_selector._doc() or {}


def _real_ontology_doc() -> dict:
    from .domain_registry import get_registry

    return getattr(get_registry(), "_doc", None) or {}


def tool_contract_text(tools_doc: Optional[dict] = None) -> str:
    """Generated tool_contracts section. Uses the M2 generator
    (tool_selector.tool_contract_block) when present; otherwise renders the
    current tool descriptions in the legacy _tool_lines shape."""
    doc = _real_tools_doc() if tools_doc is None else tools_doc
    try:
        from . import tool_selector

        block = getattr(tool_selector, "tool_contract_block", None)
        if callable(block):
            try:
                # Live doc (None given): call with no argument so the block
                # lists tools(), the gated view (tra_kho is hidden while
                # TRA_KHO_CHAT is off). Passing the full doc would list
                # every tool in it and bypass that gate (KHOAN-B16 B6).
                out = block() if tools_doc is None else block(doc)
            except TypeError:
                out = block()
            if isinstance(out, str) and out:
                return out
    except Exception:
        pass
    lines = []
    live_names = None
    if tools_doc is None:
        try:
            from . import tool_selector as _ts

            live_names = {str(t["name"]) for t in _ts.tools()}
        except Exception:
            live_names = None
    for t in doc.get("tools") or []:
        if not isinstance(t, dict) or not t.get("name"):
            continue
        if live_names is not None and str(t["name"]) not in live_names:
            continue
        gb = ", ".join(t.get("group_by") or []) or "khong"
        extra = " | ".join("%s: %s" % (k, v) for k, v in (t.get("extra") or {}).items())
        suffix = (" | " + extra) if extra else ""
        req = ", ".join(str(x) for x in (t.get("requires_one") or []) if str(x).strip())
        if req:
            suffix += " | requires_one: " + req
        lines.append("- %s: %s | group_by cho phep: %s%s" % (t["name"], t.get("desc") or "", gb, suffix))
    return "Tools:\n" + "\n".join(lines) if lines else ""


_PRIORITY_TERMS_HEADER = (
    "Priority terms: the ontology's priority phrases for each tool, "
    "A question containing one asks for that tool, even when the phrase "
    "joins several operations in one report name and even when it names a period; "
    "a priority term is never an unknown span."
)

_PRIORITY_SEP_RE = re.compile(r"[-/\s]+")


def _priority_key(phrase: str) -> str:
    """Dedup key for one priority phrase (E114): accents folded away and
    every separator (space, hyphen, slash) removed, so two spellings that
    differ only in accents or separators share one key. Korean has no
    accents to fold; its syllables pass through unchanged apart from
    separator removal."""
    folded = phrase.replace("đ", "d").replace("Đ", "D")
    folded = unicodedata.normalize("NFD", folded)
    folded = "".join(c for c in folded if unicodedata.combining(c) == 0)
    return _PRIORITY_SEP_RE.sub("", folded.lower()).strip()


def _priority_has_accent(phrase: str) -> bool:
    """True when the phrase carries a Vietnamese diacritic (the kept form
    when a group has one: the model reads the unaccented twin as well)."""
    if "đ" in phrase or "Đ" in phrase:
        return True
    return any(unicodedata.combining(c) > 0
               for c in unicodedata.normalize("NFD", phrase))


def _priority_forms(phrases, omit=None) -> List[str]:
    """One prompt form per phrase group (E114): phrases sharing a dedup
    key collapse to a single form — the first accented spelling when the
    group has one, else the first spelling — in ontology order. The
    ontology itself is untouched, so the registry still matches every
    spelling; only the prompt listing is deduplicated. E788: a phrase
    whose dedup key is listed under the entity's `priority_prompt_omit`
    leaves the prompt listing only; the registry still matches it."""
    omit_keys = {_priority_key(str(o or "")) for o in (omit or [])}
    forms: List[str] = []
    slot: Dict[str, int] = {}
    for raw in phrases or []:
        p = str(raw or "").strip()
        if not p:
            continue
        key = _priority_key(p)
        if key in omit_keys:
            continue
        if key not in slot:
            slot[key] = len(forms)
            forms.append(p)
        elif _priority_has_accent(p) and not _priority_has_accent(forms[slot[key]]):
            forms[slot[key]] = p
    return forms


def priority_terms_text(ontology_doc: Optional[dict] = None, tools_doc: Optional[dict] = None) -> str:
    """Generated priority_terms section: the ontology priority_synonyms of
    every entity, one line per tool (entity -> tools taken from tools.yaml).
    The registry already treats these phrases as decisive on the
    deterministic paths, but the selection LLM never saw them: it filed the
    combined stock-report phrase as an unknown span and chose the receipt
    tool (KH05-A048). This section hands the model the same vocabulary;
    nothing is typed here, every phrase comes from the ontology. Since
    E114 the listing carries one form per phrase (_priority_forms): the
    ontology also lists unaccented and separator variants of most phrases,
    which the model reads as the same phrase, so repeating them only
    inflated every selection call."""
    odoc = _real_ontology_doc() if ontology_doc is None else ontology_doc
    tdoc = _real_tools_doc() if tools_doc is None else tools_doc
    tool_by_entity: Dict[str, List[str]] = {}
    for t in (tdoc.get("tools") or []) if isinstance(tdoc, dict) else []:
        if isinstance(t, dict) and t.get("name") and t.get("entity"):
            tool_by_entity.setdefault(str(t["entity"]), []).append(str(t["name"]))
    lines: List[str] = []
    entities = (odoc.get("entities") or {}) if isinstance(odoc, dict) else {}
    for key, spec in entities.items():
        if not isinstance(spec, dict):
            continue
        phrases = _priority_forms(spec.get("priority_synonyms"), spec.get("priority_prompt_omit"))
        if not phrases:
            continue
        canon = str(spec.get("canonical") or key)
        for name in tool_by_entity.get(canon) or [canon]:
            lines.append("- %s: %s" % (name, ", ".join(phrases)))
    return _PRIORITY_TERMS_HEADER + "\n" + "\n".join(lines) if lines else ""


def _flat_time_example(frame: Any) -> Any:
    """One ontology time example frame rewritten in the flat ticket shape
    the spec-mode model must answer in: nested ngay/moc descriptors move
    to the shared flat fields, and khoang endpoints keep only their
    verbatim span (the adapter re-parses each span with the existing time
    engine). A string chot passes through unchanged; the nested moc
    descriptor of tu_moc_den_nay is still flattened into its own fields.
    Legacy frames are never shown in spec mode, so the model is
    not taught a shape the ticket schema forbids."""
    if not isinstance(frame, dict):
        return frame
    out: Dict[str, Any] = {}
    for key in ("kieu", "nguyen_van", "don_vi", "vi_tri", "ngay_tuan", "so_nguyen_van",
                "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van", "chot",
                "bat_dau", "ket_thuc", "gio_bat_dau_nguyen_van",
                "gio_ket_thuc_nguyen_van", "ca_nguyen_van"):
        if frame.get(key):
            out[key] = frame[key]
    ngay = frame.get("ngay")
    if isinstance(ngay, dict) and ngay.get("vi_tri"):
        out["vi_tri"] = ngay["vi_tri"]
    moc = frame.get("moc")
    if isinstance(moc, dict):
        for key in ("don_vi", "vi_tri", "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van"):
            if moc.get(key):
                out[key] = moc[key]
    for side, key in (("tu", "tu_nguyen_van"), ("den", "den_nguyen_van")):
        sub = frame.get(side)
        if isinstance(sub, dict) and sub.get("nguyen_van"):
            out[key] = sub["nguyen_van"]
    return out


def time_examples_text(ontology_doc: Optional[dict] = None) -> str:
    """Generated time_examples section: the ontology time examples, one per
    kind, as 'text -> flat ticket time fields' (the shape the spec-mode
    schema enforces; the legacy nested shape stays in the legacy prompt).
    When a kind's first example carries no chot but a later example of
    the same kind does, that first chot example is appended right after
    it, so the model sees the field in use; kinds without one are unchanged."""
    doc = _real_ontology_doc() if ontology_doc is None else ontology_doc
    bang = ((doc.get("khung") or {}).get("thoi_gian_kieu") or {}) if isinstance(doc, dict) else {}
    if not isinstance(bang, dict):
        return ""
    lines = []
    contrast_groups: Dict[str, List[str]] = {}
    contrast_order: List[str] = []
    for _kieu, dac in bang.items():
        for ex in (dac.get("examples") or []) if isinstance(dac, dict) else []:
            if isinstance(ex, dict) and ex.get("text") and isinstance(ex.get("frame"), dict):
                if ex.get("contrast"):
                    key = str(ex["contrast"])
                    if key not in contrast_groups:
                        contrast_groups[key] = []
                        contrast_order.append(key)
                    contrast_groups[key].append("%s -> %s" % (ex["text"], json.dumps(_flat_time_example(ex["frame"]), ensure_ascii=False)))
    for _kieu, dac in bang.items():
        examples = (dac.get("examples") or []) if isinstance(dac, dict) else []
        first_flat = None
        for ex in examples:
            if isinstance(ex, dict) and ex.get("text") and isinstance(ex.get("frame"), dict):
                first_flat = _flat_time_example(ex["frame"])
                lines.append("%s -> %s" % (ex["text"], json.dumps(first_flat, ensure_ascii=False)))
                break
        if first_flat is not None and "chot" not in first_flat:
            for ex in examples:
                if isinstance(ex, dict) and ex.get("text") and isinstance(ex.get("frame"), dict):
                    flat = _flat_time_example(ex["frame"])
                    if "chot" in flat:
                        lines.append("%s -> %s" % (ex["text"], json.dumps(flat, ensure_ascii=False)))
                        break
    if contrast_order:
        lines.append("Contrast examples:")
        for key in contrast_order:
            lines.extend(contrast_groups[key])
    return "thoi_gian examples:\n" + "\n".join(lines) if lines else ""


def section_texts(spec_doc: Optional[dict] = None, tools_doc: Optional[dict] = None,
                  ontology_doc: Optional[dict] = None) -> Dict[str, str]:
    """Rendered text of every spec section, keyed by section name, in order."""
    out: Dict[str, str] = {}
    for sec in spec_sections(spec_doc):
        name = str(sec["name"])
        if name == "tool_contracts":
            out[name] = tool_contract_text(tools_doc)
        elif name == "priority_terms":
            out[name] = priority_terms_text(ontology_doc, tools_doc)
        elif name == "time_examples":
            out[name] = time_examples_text(ontology_doc)
        else:
            texts = [str(r.get("text") or "") for r in (sec.get("rules") or []) if isinstance(r, dict)]
            out[name] = "\n".join(t for t in texts if t)
    return out


def build_system_prompt(spec_doc: Optional[dict] = None, tools_doc: Optional[dict] = None,
                        ontology_doc: Optional[dict] = None) -> str:
    """The full system prompt: section texts joined in spec order."""
    texts = section_texts(spec_doc, tools_doc, ontology_doc)
    return "\n".join(texts[name] for name in SECTION_ORDER if texts.get(name))


def section_stats(spec_doc: Optional[dict] = None, tools_doc: Optional[dict] = None,
                  ontology_doc: Optional[dict] = None) -> Dict[str, Dict[str, Any]]:
    """Per-section character count against its budget_chars from the spec."""
    texts = section_texts(spec_doc, tools_doc, ontology_doc)
    stats: Dict[str, Dict[str, Any]] = {}
    for sec in spec_sections(spec_doc):
        name = str(sec["name"])
        budget = sec.get("budget_chars")
        budget = int(budget) if isinstance(budget, (int, float)) else 0
        chars = len(texts.get(name, ""))
        stats[name] = {"chars": chars, "budget_chars": budget, "over_budget": chars > budget}
    return stats
