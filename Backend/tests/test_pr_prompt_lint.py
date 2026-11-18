# -*- coding: utf-8 -*-
"""Lint for the spec-built system prompt (MUSE-PR-BUILD, tier 1).

Checks, on the prompt built from prompt_spec.yaml:
  (a) no copied L0 / 405 question text appears in the prompt (compared
      accent-stripped and lowercased): a whole question counts only when it
      has at least 3 words, and a shared run counts from 5 consecutive
      words. Word windows never cross punctuation (, . ; : ( ) [ ] | / ->)
      or a newline, on the prompt side or the question side, so shared
      business phrases of 4 words or short fragments stay green. The
      question list is
      read from tests/fixtures/hoi_quy_chat_that.yaml when present; when the
      repo has no list file, the check is skipped and DIEU CHUA CHAC is
      printed (the fixture is excluded from this package).
  (b) no forced-uppercase word (3+ letters, all caps) outside the allowlist
      built from a base set plus the codes found in tools.yaml, ontology.yaml
      and the factory registry.
  (c) every hand-written rule has a non-empty source; a placeholder source
      is a warning, not an error (the shipped spec carries the real core,
      so the shipped lint must show no placeholder warning at all).
  (d) every section stays within its budget_chars.
  (e) the built prompt matches the spec: every rule text present, in order,
      and nothing outside the spec but the generated sections.

Run as tests:  python tests/test_pr_prompt_lint.py
Print a report: python tests/test_pr_prompt_lint.py --report
"""
import copy
import io
import os
import re
import sys
import unicodedata

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.planner import prompt_build as pb  # noqa: E402

BASE_ALLOWLIST = {"JSON", "MES", "OEE", "PO", "ID", "HISTORY", "NGU", "CANH"}
RUN_WORDS = 5
MIN_SENTENCE_WORDS = 3
_BOUNDARY = re.compile(r"[,.;:()\[\]|/]|->|\n")
_WORD = re.compile(r"[A-Za-z]{3,}")


def normalize(text):
    """Accent-stripped, lowercased word list (for the L0 overlap check)."""
    text = str(text or "").replace("đ", "d").replace("Đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.findall(r"[a-z0-9]+", text.lower())


def word_segments(text):
    """Accent-stripped, lowercased word lists, split at punctuation and
    newlines: a word window never crosses a segment boundary."""
    text = str(text or "").replace("đ", "d").replace("Đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    out = []
    for part in _BOUNDARY.split(text.lower()):
        words = re.findall(r"[a-z0-9]+", part)
        if words:
            out.append(words)
    return out


def _cau_values(node, out):
    if isinstance(node, dict):
        for key, val in node.items():
            if key == "cau" and isinstance(val, str):
                out.append(val)
            else:
                _cau_values(val, out)
    elif isinstance(node, list):
        for item in node:
            _cau_values(item, out)


def load_question_list():
    """(questions, source_path) from the L0/405 list file, or (None, None)
    when the repo carries no such file."""
    candidates = [os.path.join(TESTS_DIR, "fixtures", "hoi_quy_chat_that.yaml")]
    for root, _dirs, files in os.walk(TESTS_DIR):
        for name in files:
            if "405" in name and name.endswith((".yaml", ".yml")):
                candidates.append(os.path.join(root, name))
    for path in candidates:
        if os.path.isfile(path):
            from app.yaml_chat import nap_chat

            with open(path, "r", encoding="utf-8") as f:
                doc = nap_chat(f)
            out = []
            _cau_values(doc, out)
            if out:
                return out, path
    return None, None


def _strings(node, out):
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        for val in node.values():
            _strings(val, out)
    elif isinstance(node, list):
        for item in node:
            _strings(item, out)


def uppercase_allowlist():
    """Base codes plus every all-caps token the config itself uses: factory
    and line codes, tool/ontology codes (from tools.yaml + ontology.yaml
    values and the live factory registry)."""
    allowed = set(BASE_ALLOWLIST)
    texts = []
    try:
        from app.planner import tool_selector

        _strings(tool_selector._doc() or {}, texts)
    except Exception:
        pass
    try:
        from app.planner.domain_registry import get_registry

        _strings(getattr(get_registry(), "_doc", None) or {}, texts)
    except Exception:
        pass
    try:
        from app.planner import factory_registry as fr

        texts += [str(k) for k in fr.LIVE_MAP.keys()] + [str(v) for v in fr.LIVE_MAP.values()]
    except Exception:
        pass
    for text in texts:
        for tok in _WORD.findall(text):
            if tok.isupper():
                allowed.add(tok)
    return allowed


def lint_prompt(prompt, spec_doc, questions, allowlist):
    """(errors, warnings) of one built prompt against one spec doc."""
    errors, warnings = [], []
    # (a) L0 / 405 overlap: a whole question (>= MIN_SENTENCE_WORDS words,
    # single segment) copied into one prompt segment, or any RUN_WORDS-word
    # run inside one segment on both sides.
    if questions is not None:
        p_segments = word_segments(prompt)
        p_texts = [" " + " ".join(seg) + " " for seg in p_segments]
        p_grams = set()
        for seg in p_segments:
            for i in range(len(seg) - RUN_WORDS + 1):
                p_grams.add(tuple(seg[i:i + RUN_WORDS]))
        for q in questions:
            q_segments = word_segments(q)
            if not q_segments:
                continue
            hit = False
            if len(q_segments) == 1 and len(q_segments[0]) >= MIN_SENTENCE_WORDS:
                needle = " " + " ".join(q_segments[0]) + " "
                if any(needle in p_text for p_text in p_texts):
                    errors.append("L0 sentence in prompt: %s" % q[:60])
                    hit = True
            if not hit:
                for seg in q_segments:
                    if any(tuple(seg[i:i + RUN_WORDS]) in p_grams for i in range(len(seg) - RUN_WORDS + 1)):
                        errors.append("L0 %d-word run in prompt: %s" % (RUN_WORDS, q[:60]))
                        break
    # (b) forced uppercase outside the allowlist.
    bad = sorted({tok for tok in _WORD.findall(prompt) if tok.isupper() and tok not in allowlist})
    if bad:
        errors.append("uppercase words outside allowlist: %s" % ", ".join(bad))
    # (c) rule sources; (e) rule texts present in order, nothing extra.
    hand_texts = []
    for sec in pb.spec_sections(spec_doc):
        for rule in sec.get("rules") or []:
            if not str(rule.get("source") or "").strip():
                errors.append("rule %s has an empty source" % rule.get("id"))
            elif str(rule.get("source")).strip() == "placeholder":
                warnings.append("rule %s is a placeholder (core text missing)" % rule.get("id"))
            if sec["name"] not in pb.GENERATED_SECTIONS:
                hand_texts.append(str(rule.get("text") or ""))
    pos = -1
    for text in hand_texts:
        nxt = prompt.find(text, pos + 1) if text else -1
        if nxt < 0:
            errors.append("rule text missing or out of order in prompt: %s" % text[:60])
            break
        pos = nxt
    rest = prompt
    for name, text in pb.section_texts(spec_doc).items():
        if text and name in pb.GENERATED_SECTIONS:
            rest = rest.replace(text, "", 1)
    for text in hand_texts:
        if text:
            rest = rest.replace(text, "", 1)
    if rest.strip():
        errors.append("prompt has text outside the spec: %s" % rest.strip()[:60])
    # (d) budgets.
    for name, st in pb.section_stats(spec_doc).items():
        if st["over_budget"]:
            errors.append("section %s over budget: %d > %d" % (name, st["chars"], st["budget_chars"]))
    return errors, warnings


def print_report():
    spec_doc = pb.load_spec()
    prompt = pb.build_system_prompt()
    questions, qpath = load_question_list()
    allowlist = uppercase_allowlist()
    errors, warnings = lint_prompt(prompt, spec_doc, questions, allowlist)
    print("PROMPT LINT REPORT")
    print("sections (chars / budget_chars):")
    for name, st in pb.section_stats().items():
        print("  %-16s %6d / %6d %s" % (name, st["chars"], st["budget_chars"], "OVER" if st["over_budget"] else ""))
    print("question list: %s" % (qpath or "NOT FOUND — DIEU CHUA CHAC: L0/405 overlap not checked"))
    print("uppercase allowlist (%d): %s" % (len(allowlist), ", ".join(sorted(allowlist))))
    for w in warnings:
        print("WARN ", w)
    if spec_doc.get("core_status") == "placeholder":
        print("WARN  core text is placeholder-only (chua co loi)")
    for e in errors:
        print("ERROR", e)
    print("RESULT:", "FAIL" if errors else "OK")
    return 1 if errors else 0


def main():
    if "--report" in sys.argv:
        return print_report()
    fails = 0
    cases = 0

    def check(name, cond, extra=""):
        nonlocal fails, cases
        cases += 1
        if not cond:
            fails += 1
            print("SAI ", name, extra)
        else:
            print("DUNG", name)

    spec_doc = pb.load_spec()
    prompt = pb.build_system_prompt()
    questions, qpath = load_question_list()
    allowlist = uppercase_allowlist()
    errors, warnings = lint_prompt(prompt, spec_doc, questions, allowlist)
    check("shipped spec-built prompt passes the lint", not errors, "; ".join(errors))
    if questions is None:
        print("GHI CHU DIEU CHUA CHAC: no L0/405 question list file in this repo, overlap check skipped")
        check("question-list absence is noted, not silently passed", True)
    check("core text is real: core_status real and no placeholder warning",
          spec_doc.get("core_status") == "real" and not warnings, "; ".join(warnings))
    # KHOAN-B9-NHOM5-V4 (GS E106): parameters budget 2270 -> 2420, approved
    # for the narrow R3.8 sentence (E104); number only, no sentence changed.
    # GS E343 (E300): 2420 -> 2544, delta +124, R3.5 multi-value sentence +
    # ontology-sourced gia_tri enum; the section measures 2544 chars.
    # GS E395 (E300): 2544 -> 2979, same number GS approved for
    # test_pr_prompt_build in E372 (L3-CUNGKY); number only.
    # GS E496/E498 (E300): 2979 -> 3204, same number as test_pr_prompt_build;
    # number only, for the R3.9 bare object-type rule.
    # KHOAN-E312-SAP-XEP-M4-V1 (GS E567): 3204 -> 3539, same number as
    # test_pr_prompt_build; number only, for the R3.10 negated-direction rule.
    # KHOAN-PROMPT-GON-DOT13-V1 (E300): 3539 -> 4027, same number as
    # test_pr_prompt_build; number only, for the dot-13 shrink + 4 items.
    _par_lint = [s for s in spec_doc["sections"] if s.get("name") == "parameters"][0]
    check("parameters budget is 4027 (KHOAN-PROMPT-GON-DOT13-V1, supersedes 3539)",
          _par_lint.get("budget_chars") == 4027, str(_par_lint.get("budget_chars")))
    # Self-tests: each planted violation must be caught (hand-written data).
    fake_q = ["san luong thang nay cua line mot la bao nhieu"]
    e1, _ = lint_prompt(prompt + "\nSan luong thang nay cua line mot la bao nhieu?", spec_doc, fake_q, allowlist)
    check("planted L0 sentence is caught", any("L0" in e for e in e1), str(e1))
    e1b, _ = lint_prompt(prompt + "\nzz san luong thang nay cua line zz", spec_doc, fake_q, allowlist)
    check("planted L0 5-word run is caught", any("L0" in e for e in e1b), str(e1b))
    e1c, _ = lint_prompt(prompt + "\nalpha, beta gamma delta epsilon", spec_doc,
                         ["alpha beta gamma delta epsilon"], allowlist)
    check("a run split by a comma in the prompt is not flagged", not any("L0" in e for e in e1c), str(e1c))
    e1d, _ = lint_prompt(prompt, spec_doc, ["data"], allowlist)
    check("a one-word L0 question present in the prompt is not flagged", not any("L0" in e for e in e1d), str(e1d))
    e1e, _ = lint_prompt(prompt + "\nzz san xuat theo line zz", spec_doc,
                         ["ket qua san xuat theo line thang truoc"], allowlist)
    check("a shared 4-word business phrase is not flagged", not any("L0" in e for e in e1e), str(e1e))
    e2, _ = lint_prompt(prompt + "\nalways pick this tool", spec_doc, None, allowlist | {"ALWAYS"})
    e2b, _ = lint_prompt(prompt + "\nALWAYS pick this tool", spec_doc, None, allowlist)
    check("planted ALWAYS is caught", any("ALWAYS" in e for e in e2b) and not any("ALWAYS" in e for e in e2), str(e2b))
    spec_nosrc = copy.deepcopy(spec_doc)
    spec_nosrc["sections"][0]["rules"][0].pop("source", None)
    e3, _ = lint_prompt(pb.build_system_prompt(spec_nosrc), spec_nosrc, None, allowlist)
    check("a rule without source is caught", any("empty source" in e for e in e3), str(e3))
    spec_tiny = copy.deepcopy(spec_doc)
    spec_tiny["sections"][0]["budget_chars"] = 10
    e4, _ = lint_prompt(pb.build_system_prompt(spec_tiny), spec_tiny, None, allowlist)
    check("an over-budget section is caught", any("over budget" in e for e in e4), str(e4))
    e5, _ = lint_prompt(prompt + "\nHand-written extra sentence outside the spec.", spec_doc, None, allowlist)
    check("hand text outside the spec is caught", any("outside the spec" in e for e in e5), str(e5))
    print("DAT — 0 loi / %d ca" % cases if not fails else "HONG — %d loi / %d ca" % (fails, cases))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
