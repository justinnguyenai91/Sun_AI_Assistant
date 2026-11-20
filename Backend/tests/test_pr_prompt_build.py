# -*- coding: utf-8 -*-
"""Build tests for the spec-driven system prompt (MUSE-PR-BUILD).

Expectations come from the task spec, not from the product code: the target
section order is written out below, the synthetic tools/ontology docs are
hand-written, and the legacy byte identity is pinned by a sha256 recorded
from the root commit's _build_messages output.

Run: python tests/test_pr_prompt_build.py (from the Backend directory).
"""
import hashlib
import io
import os
import sys

import yaml  # noqa: E402
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


TARGET_ORDER = ["role_context", "sentence_kind", "parameters",
                "history_askback", "tool_contracts", "priority_terms", "time_examples"]
# Re-pinned in M3-DIEU-PHOI-0611: the legacy prompt embeds the tools.yaml
# extra descriptions, and LUAT-TOM-TAT item 3 ordered the san_luong detail
# and hoi_sau chi_so extras rewritten in English (root pin was 34a77bf4...).
LEGACY_SHA256 = "3c1d18d6327731287bd75d224ecbe356c534699ccd8c0ca734a8475ac92dbfd6"

TOOLS_DOC = {"tools": [
    {"name": "alpha_tool", "desc": "Alpha description.", "group_by": ["line"], "extra": {}, "requires_one": []},
    {"name": "beta_tool", "desc": "Beta description.", "group_by": [], "extra": {"mode": "fast"}, "requires_one": ["factory"]},
]}
ONTOLOGY_DOC = {"khung": {"thoi_gian_kieu": {
    "hom_nay": {"examples": [{"text": "hom nay", "frame": {"kieu": "hom_nay"}}]},
    "thang_nay": {"examples": [{"text": "thang nay", "frame": {"kieu": "thang_nay"}}]},
}}}

# --- spec file structure ---------------------------------------------------
doc = pb.load_spec()
file_order = [str(s.get("name")) for s in (doc.get("sections") or []) if isinstance(s, dict)]
check("spec file lists the seven sections in target order", file_order == TARGET_ORDER, str(file_order))
check("builder section order matches target order",
      [str(s["name"]) for s in pb.spec_sections()] == TARGET_ORDER)
for sec in pb.spec_sections():
    check("section %s has a positive budget" % sec["name"],
          isinstance(sec.get("budget_chars"), int) and sec["budget_chars"] > 0)
    if sec["name"] not in pb.GENERATED_SECTIONS:
        for rule in sec.get("rules") or []:
            check("rule %s has id/source/text/tests" % rule.get("id"),
                  all(rule.get(k) for k in ("id", "source", "text")) and isinstance(rule.get("tests"), list))

# --- build ------------------------------------------------------------------
prompt = pb.build_system_prompt()
texts = pb.section_texts()
pos = -1
in_order = True
for name in TARGET_ORDER:
    nxt = prompt.find(texts[name]) if texts.get(name) else -1
    if nxt <= pos:
        in_order = False
    pos = nxt
check("built prompt renders sections in target order", in_order)
# GS E514: the spec (prod) prompt has its own total ceiling, measured on the
# dot-10 merged tree after the legacy cut (24078 chars) and rounded up to 100.
# Any later growth is a delta for GS with a DUYET PROMPT line.
check("spec_total_le_24100", 0 < len(prompt) <= 24100, "%d chars" % len(prompt))
for sec in pb.spec_sections():
    for rule in sec.get("rules") or []:
        check("rule text of %s is in the built prompt" % rule.get("id"), str(rule["text"]) in prompt)

custom = pb.build_system_prompt(tools_doc=TOOLS_DOC, ontology_doc=ONTOLOGY_DOC)
check("tool contracts generated from tool descriptions",
      "- alpha_tool: Alpha description." in custom and "- beta_tool: Beta description." in custom)
check("time examples generated from ontology examples",
      'hom nay -> {"kieu": "hom_nay"}' in custom and 'thang nay -> {"kieu": "thang_nay"}' in custom)

# M2 hook: tool_selector.tool_contract_block wins over the desc fallback.
_orig = getattr(ts, "tool_contract_block", None)
ts.tool_contract_block = lambda d=None: "HOOK CONTRACT BLOCK"
try:
    check("M2 tool_contract_block hook is used when present",
          pb.tool_contract_text(TOOLS_DOC) == "HOOK CONTRACT BLOCK")
finally:
    if _orig is None:
        del ts.tool_contract_block
    else:
        ts.tool_contract_block = _orig
check("desc fallback returns after the hook is removed",
      "- alpha_tool: Alpha description." in pb.tool_contract_text(TOOLS_DOC))

# --- real core (PR-BUILD2): the 24 rules of PROMPT-LOI-0511 section B -------
# KHOAN-NHOM-0811-V15 (GS E90): R2.11 added (owner rule H41=b), so R2 now
# runs to 11 and the core carries 25 rule ids.
# KHOAN-B12-VET-V3 (GS E112): R4.3 added (capability follow-up rule), so R4
# now runs to 3 and the core carries 26 rule ids.
# KHOAN-XACNHAN-NGAN-V3 (GS E235 (2)): R4.4 added (brief go-ahead confirmation
# after a data turn), placed right after the ask-back rule R4.2 per the de-bai,
# so the core carries 27 rule ids with R4.4 between R4.2 and R4.3.
# KHOAN-TRAM-CHUNG-PROMPT-SUA-V1 (GS E484; GS E496): R3.9 added right after
# R3.4 (bare object-type word rule), so the core carries 28 rule ids with
# R3.9 between R3.4 and R3.5.
# KHOAN-E312-SAP-XEP-M4-V1 (GS E567): R3.10 added (negated direction rule),
# so the core carries 29 rule ids with R3.10 after R3.8. Candidate only.
# KHOAN-E808 (GS E751(A)): R2.12 added, so the core carries 30 rule ids.
# Read from prompt_spec.yaml itself (raw yaml, file order), not from a
# hand-written list: hand_ids below comes from pb.spec_sections(), which
# reorders by SECTION_ORDER and loads through nap_chat, so this stays an
# independent check of the spec file against the builder.
_SPEC_DOC = yaml.safe_load(open(os.path.join(BACKEND_DIR, "app", "config", "prompt_spec.yaml"), encoding="utf-8"))
CORE_IDS = [str(r.get("id")) for sec in (_SPEC_DOC.get("sections") or [])
            if sec.get("name") not in pb.GENERATED_SECTIONS
            for r in (sec.get("rules") or [])]
hand_ids = [str(r.get("id")) for sec in pb.spec_sections() if sec["name"] not in pb.GENERATED_SECTIONS
            for r in (sec.get("rules") or [])]
check("core carries the 30 rule ids R1.1-R4.4 in order (R2.12 after R2.11, R3.9 after R3.4, R3.10 after R3.8, R4.4 after R4.2)", hand_ids == CORE_IDS, str(hand_ids))
_r39 = [str(r.get("text") or "") for sec in pb.spec_sections() if sec["name"] == "parameters"
        for r in (sec.get("rules") or []) if str(r.get("id")) == "R3.9"]
check("R3.9 bare object-type rule is in the spec prompt exactly once, with no type example word",
      len(_r39) == 1 and prompt.count(_r39[0]) == 1 and "tram" not in _r39[0].lower()
      and "station" not in _r39[0].lower()
      and "A bare object-type word with no name or code is still an object" in _r39[0]
      and "keep it in doi_tuong" in _r39[0]
      and "do not drop it or treat the question as factory-wide" in _r39[0], str(_r39))
check("core_status is real", doc.get("core_status") == "real", str(doc.get("core_status")))

# --- time contrast pairs (E40): named month vs counted span, vi + ko ---------
time_text = pb.time_examples_text()
check("time examples carry a Contrast examples block", "Contrast examples:" in time_text)
check("contrast pair vi: named month 'thang 9' as ngay_ten",
      '"nguyen_van": "tháng 9"' in time_text and '"kieu": "ngay_ten"' in time_text)
check("contrast pair vi: counted span '9 thang qua' as gan_day",
      '"nguyen_van": "9 tháng qua"' in time_text and '"kieu": "gan_day"' in time_text)
check("contrast pair ko: named month '9wol' as ngay_ten", '"nguyen_van": "9월"' in time_text)
check("contrast pair ko: counted span 'recent 9 months' as gan_day", '"nguyen_van": "최근 9개월"' in time_text)
check("time examples use the flat ticket shape, never nested legacy frames",
      '"ngay": {' not in time_text and '"moc": {' not in time_text
      and '"vi_tri": "nay"' in time_text and '"tu_nguyen_van"' in time_text)
check("time examples show the chot field in use (SUA-V3)",
      '"chot": "cuoi"' in time_text and "thành phẩm tồn chốt sổ cuối tháng 8 năm 2024" in time_text)
check("contrast pairs list the named month before the counted span",
      0 <= time_text.find('"nguyen_van": "tháng 9"') < time_text.find('"nguyen_van": "9 tháng qua"')
      and 0 <= time_text.find('"nguyen_van": "9월"') < time_text.find('"nguyen_van": "최근 9개월"'))

# --- stats ------------------------------------------------------------------
stats = pb.section_stats()
check("section_stats covers all seven sections", [k for k in stats] == TARGET_ORDER, str(list(stats)))
for name in TARGET_ORDER:
    check("stats chars match the rendered section for %s" % name,
          stats[name]["chars"] == len(texts[name]))
check("no section is over budget on the shipped spec", not any(s["over_budget"] for s in stats.values()),
      str(stats))
# KHOAN-B9-NHOM5-V4 (GS E106): parameters budget 2270 -> 2420, approved for
# the narrow R3.8 sentence (E104); the section measures 2407 chars. This
# round changes the budget number only — no sentence is edited.
# GS E343 (E300): 2420 -> 2544, delta +124, R3.5 multi-value sentence +
# ontology-sourced gia_tri enum; the section measures 2544 chars.
# GS E372 (E300): 2544 -> 2979, delta +435, R3.8 back-reference period rule
# (CT1411-L3 same period); the section measures 2979 chars.
# GS E496/E498 (E300): 2979 -> 3204, delta +225, raised ahead of the R3.9
# bare object-type rule (GS E484; GS E496); the section measures 3204 chars
# once that rule is added in the following commit.
# KHOAN-E312-SAP-XEP-M4-V1 (GS E567): 3204 -> 3539, delta +335, R3.10
# negated-direction rule + example; the section measures 3539 chars.
# The rule is a CANDIDATE for the dot-10 prompt approval, not approved.
check("parameters budget is 3539 (KHOAN-E312-SAP-XEP-M4-V1 GS E567, supersedes 3204)",
      stats["parameters"]["budget_chars"] == 3539, str(stats["parameters"]))
# KHOAN-B12-VET-V3 (GS E112): R4.3 fits inside the existing history_askback
# budget (525 -> 698 chars); the budget number itself is unchanged — this
# round raises no ceiling.
check("history_askback budget 1027 (GS E112 700, raised by GS E239 and GS E257 for R4.4)",
      stats["history_askback"]["budget_chars"] == 1027, str(stats["history_askback"]))

# --- legacy / spec switch -----------------------------------------------------
check("prompt_build_mode defaults to legacy", pb.prompt_build_mode() == "legacy")
saved = os.environ.pop("PROMPT_BUILD", None)
try:
    legacy = ts._build_messages("san luong hom nay?", {}, "vi", khung=True, thoi_gian=True)
    # (b) KHOAN-DON-DO-V3, GS E60 (08/11): bo dung ca so sha256 prompt legacy nay —
    # duong legacy chua tung duoc duyet va se xoa. Cac ca khac giu nguyen.
    os.environ["PROMPT_BUILD"] = "spec"
    check("prompt_build_mode reads spec", pb.prompt_build_mode() == "spec")
    spec_msgs = ts._build_messages("san luong hom nay?", {}, "vi", khung=True, thoi_gian=True)
    check("spec mode system prompt equals build_system_prompt()",
          spec_msgs[0]["content"] == pb.build_system_prompt())
    check("spec mode leaves the user message unchanged", spec_msgs[1] == legacy[1])
finally:
    if saved is None:
        os.environ.pop("PROMPT_BUILD", None)
    else:
        os.environ["PROMPT_BUILD"] = saved

print("DAT — 0 loi / %d ca" % cases if not fails else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
