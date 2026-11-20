# -*- coding: utf-8 -*-
"""KHOAN-E788-M2-PROMPT-OMIT-V1: the 8 GS-approved prompt segments
(KHOANH-GON.md #1-#7, #9) cut as in E776 V2, except #2-#4 now leave the
prompt ONLY through `priority_prompt_omit` (E788): the ontology
`priority_synonyms` stay untouched, so the registry still matches every
omitted spelling, and `prompt_build._priority_forms` skips the omitted
dedup keys when it builds the priority_terms listing.

Before (base 4f2b7809ee33): system prompt 24096 chars, sections
role 965, sentence_kind 3416, parameters 3480, history 1027,
tool_contracts 10049, priority_terms 1751, time_examples 3402.
After: 23949 chars (24096 - 223 for the 8 cuts - 78 extra redundant
words + 154 for the E786/E787 drill sentence in R3.3), sections
932 / 3416 / 3524 / 1003 / 10027 / 1639 / 3402. No section over
budget; total cap 24100 kept.
KHOAN-E796 step 0 (GS E795): R3.7 ', with its exact words' restored
(+22); step-0 trims R3.1 'only' and R3.10 'first' (-11). After step 0:
23960 chars, sections 932 / 3416 / 3535 / 1003 / 10027 / 1639 / 3402.
KHOAN-E796 contract step: 3 contracts -2 (san_luong -15, scan_count +9,
dem_serial +4). After contracts: 23958 chars, tool_contracts 10025.
KHOAN-E796 V2 (GS E799): scan_count +111. After V2: 24069 chars,
tool_contracts 10136 (24096 - 27, cap 24100 kept).
KHOAN-E802 (E773 material): +26. After E802: 24095 chars,
tool_contracts 10162 (cap 24100 kept).

#2 note: the omit is matched by dedup key (_priority_key), so every
spelling of the group (space, hyphen, double-space, slash, unaccented)
leaves the listing together; the kho forms stay kept.

No Groq / MES / DB. Run:  python tests/test_e776_gon_prompt.py
(from the Backend directory)
"""
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import prompt_build as pb  # noqa: E402

fails = 0
cases = 0


def check(name, cond, got=None):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


PROMPT = pb.build_system_prompt()
STATS = pb.section_stats()

# --- #1-#7, #9: the 8 cut segments are gone from the real prompt --------
CUT = [
    ("#1 header", "one form per phrase"),
    ("#2 ton space", "nh\u1eadp xu\u1ea5t t\u1ed3n"),
    ("#2 ton space rev", "xu\u1ea5t nh\u1eadp t\u1ed3n"),
    ("#2 ton unaccented", "nhap xuat ton"),
    ("#2 ton unaccented rev", "xuat nhap ton"),
    ("#2 ton hyphen", "nh\u1eadp-xu\u1ea5t-t\u1ed3n"),
    ("#2 ton slash", "nh\u1eadp/xu\u1ea5t/t\u1ed3n"),
    ("#3 can_doi a", "c\u00f3 \u0111\u1ee7 hay kh\u00f4ng"),
    ("#3 can_doi a unaccented", "co du hay khong"),
    ("#3 can_doi b", "c\u00f3 \u0111\u1ee7 kh\u00f4ng"),
    ("#3 can_doi b unaccented", "co du khong"),
    ("#4 can_doi a", "\u0111\u1ee7 v\u1eadt t\u01b0"),
    ("#4 can_doi a unaccented", "du vat tu"),
    ("#4 can_doi b", "\u0111\u1ee7 nguy\u00ean v\u1eadt li\u1ec7u"),
    ("#4 can_doi b unaccented", "du nguyen vat lieu"),
    ("#5 R4.1", "never the answer text"),
    ("#6 truy_vet", "; there is no grouping"),
    ("#7 R1.4", "Two mistakes cost the user most"),
    ("#9 R3.8", "and is not covered by that rule"),
]
for name, frag in CUT:
    check("cut %s gone" % name, frag not in PROMPT, frag)

# --- extra redundant words (E788 item 2) are gone, except R3.7 --------
# KHOAN-E796 step 0 (GS E795): R3.7 keeps ", with its exact words" again.
check("extra R3.7 kept (GS E795)", "with its exact words" in PROMPT, "with its exact words")
for name, frag in [
    ("R3.9", "so the server can ask which one"),
]:
    check("extra %s gone" % name, frag not in PROMPT, frag)
# R3.4 only: the same phrase still opens R2.1, so pin the rule text.
_SECS = {s["name"]: s for s in pb.spec_sections()}
_R34 = [r for r in (_SECS.get("parameters", {}).get("rules") or [])
        if str(r.get("id")) == "R3.4"]
check("extra R3.4 gone", len(_R34) == 1
      and "of the table on screen" not in str(_R34[0].get("text") or ""), _R34)

# --- GS E776 keep: #8 R3.2, #10 R2.10, #11/#12 KO examples stay --------
KEEP = [
    ("#8 R3.2", "TMS and DJVN are factory names, never model, line or machine codes"),
    ("#10 R2.10 month", "A month named without a year is a complete period"),
    ("#11 KO", "\uac19\uc740 \uae30\uac04"),
    ("#12 KO", "\uc791\ub144 \uac19\uc740 \uae30\uac04"),
    ("R3.8 same period", "same period last year"),
]
for name, frag in KEEP:
    check("keep %s stays" % name, frag in PROMPT, frag)

# --- drill sentence (GS E786/E787) at the end of R3.3 -------------------
DRILL = ("For more detail after a grouped table, keep `chia_theo` and the "
         "metric and add the next finer dimension: error detail per `line` "
         "gives `line`, `symptom`.")
check("drill sentence in prompt", DRILL in PROMPT, DRILL)

# --- totals and section sizes -------------------------------------------
check("total 24095 = 24096 - 223 - 78 + 154 + 22 - 11 - 2 + 111 + 26 E773 material (E802)", len(PROMPT) == 24095, len(PROMPT))
check("total <= 24100 cap", 0 < len(PROMPT) <= 24100, len(PROMPT))
EXPECTED = {"role_context": 932, "sentence_kind": 3416, "parameters": 3535,
            "history_askback": 1003, "tool_contracts": 10162,
            "priority_terms": 1639, "time_examples": 3402}
for key, want in EXPECTED.items():
    got = STATS[key]
    check("section %s %d" % (key, want), got["chars"] == want, got)
    check("section %s not over budget" % key, not got["over_budget"], got)

# --- omit is prompt-only: ontology priority data stays ------------------
ONTO = pb._real_ontology_doc()
INV = ONTO["entities"]["inventory"]
check("omit list on inventory",
      INV.get("priority_prompt_omit") == ["nh\u1eadp xu\u1ea5t t\u1ed3n", "xu\u1ea5t nh\u1eadp t\u1ed3n"],
      INV.get("priority_prompt_omit"))
check("priority_synonyms keep ton forms",
      "nh\u1eadp xu\u1ea5t t\u1ed3n" in INV["priority_synonyms"]
      and "nhap xuat ton" in INV["priority_synonyms"])
MC = ONTO["entities"]["material_coverage"]
check("omit list on material_coverage",
      MC.get("priority_prompt_omit") == ["c\u00f3 \u0111\u1ee7 hay kh\u00f4ng", "c\u00f3 \u0111\u1ee7 kh\u00f4ng",
                                        "\u0111\u1ee7 v\u1eadt t\u01b0", "\u0111\u1ee7 nguy\u00ean v\u1eadt li\u1ec7u"],
      MC.get("priority_prompt_omit"))
check("priority_synonyms keep can_doi forms",
      "c\u00f3 \u0111\u1ee7 hay kh\u00f4ng" in MC["priority_synonyms"]
      and "\u0111\u1ee7 v\u1eadt t\u01b0" in MC["priority_synonyms"]
      and "\u0111\u1ee7 hay kh\u00f4ng" in MC["priority_synonyms"])
check("_priority_forms drops an omitted key only",
      pb._priority_forms(["nh\u1eadp xu\u1ea5t t\u1ed3n", "t\u1ed3n kho"], ["nh\u1eadp xu\u1ea5t t\u1ed3n"]) == ["t\u1ed3n kho"])

print(("DAT - 0 loi / %d ca" % cases) if not fails else ("HONG - %d loi / %d ca" % (fails, cases)))
sys.exit(1 if fails else 0)
