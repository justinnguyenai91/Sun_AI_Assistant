# -*- coding: utf-8 -*-
"""KHOAN-E788-M2-PROMPT-OMIT-V1: the #2-#4 phrase groups leave the
generated prompt through per-entity `priority_prompt_omit` only.
(a) the generated prompt carries none of the omitted groups;
(b) the domain registry still routes those phrases to the right
entity, because `priority_synonyms` are untouched;
(c) the E786/E787 drill sentence sits at the end of R3.3;
(d) the generated prompt stays within the 24100 total cap.

No Groq / MES / DB. Run:  python tests/test_e788_prompt_omit.py
(from the Backend directory)
"""
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import prompt_build as pb  # noqa: E402
from app.planner.domain_registry import DomainRegistry  # noqa: E402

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

# --- (a) the 3 omitted groups are absent from the prompt ----------------
OMITTED = [
    ("#2 ton", "nh\u1eadp xu\u1ea5t t\u1ed3n"),
    ("#2 ton rev", "xu\u1ea5t nh\u1eadp t\u1ed3n"),
    ("#2 ton unaccented", "nhap xuat ton"),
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
]
for name, frag in OMITTED:
    check("prompt lacks %s" % name, frag not in PROMPT, frag)
# Neighbours of the omitted groups stay in the listing.
for name, frag in [
    ("kho form", "nh\u1eadp xu\u1ea5t kho"),
    ("short form", "\u0111\u1ee7 hay kh\u00f4ng"),
    ("ton kho", "t\u1ed3n kho"),
]:
    check("prompt keeps %s" % name, frag in PROMPT, frag)

# --- (b) registry still routes the omitted phrases ----------------------
REG = DomainRegistry()
for name, text, want in [
    ("nxt report", "xuat nhap ton thang 8", "inventory"),
    ("nxt report rev", "nhap xuat ton thang 8", "inventory"),
    ("can_doi a", "co du hay khong", "material_coverage"),
    ("can_doi b", "co du khong", "material_coverage"),
    ("can_doi c", "co du vat tu", "material_coverage"),
    ("can_doi d", "du nguyen vat lieu", "material_coverage"),
]:
    check("registry %s -> %s" % (name, want), REG.priority_entity(text) == want,
          REG.priority_entity(text))
ONTO = pb._real_ontology_doc()
check("priority_synonyms keep omitted ton forms",
      "nh\u1eadp xu\u1ea5t t\u1ed3n" in ONTO["entities"]["inventory"]["priority_synonyms"])
check("priority_synonyms keep omitted can_doi forms",
      "c\u00f3 \u0111\u1ee7 hay kh\u00f4ng" in ONTO["entities"]["material_coverage"]["priority_synonyms"]
      and "\u0111\u1ee7 v\u1eadt t\u01b0" in ONTO["entities"]["material_coverage"]["priority_synonyms"])

# --- (c) drill sentence at the end of R3.3 ------------------------------
DRILL = ("For more detail after a grouped table, keep `chia_theo` and the "
         "metric and add the next finer dimension: error detail per `line` "
         "gives `line`, `symptom`.")
SECS = {s["name"]: s for s in pb.spec_sections()}
R33 = [r for r in (SECS.get("parameters", {}).get("rules") or [])
       if str(r.get("id")) == "R3.3"]
check("R3.3 exists once", len(R33) == 1, [r.get("id") for r in R33])
R33_TEXT = str(R33[0].get("text") or "") if R33 else ""
check("R3.3 ends with drill sentence", R33_TEXT.endswith(DRILL), R33_TEXT[-80:])
check("drill sentence in prompt", DRILL in PROMPT, DRILL)

# --- (d) total cap and no section over budget ----------------------------
check("total <= 24100", 0 < len(PROMPT) <= 24100, len(PROMPT))
for key, got in STATS.items():
    check("section %s not over budget" % key, not got["over_budget"], got)

print(("DAT - 0 loi / %d ca" % cases) if not fails else ("HONG - %d loi / %d ca" % (fails, cases)))
sys.exit(1 if fails else 0)
