# -*- coding: utf-8 -*-
"""KHOAN-E655-PROMPT-DOT15-DRILL-V2: drill-down rule for grouped tables.

Adds one general rule to R3.3 (the only place about `chia_theo`): after a
table already split by one dimension, per-group detail is a request to split
further -- keep the previous dimensions, add the next finer dimension, and
keep the same metric. It states the drill-down IS a split request, so it
combines with the opening rule of R3.3 ("Fill `chia_theo` only when the user
asks to split ...") instead of contradicting it (GS E657). No line or error
code is named; every 20-char segment of the rule greps to 0 in Backend/tests.

The rule costs 141 chars plus one sentence separator (142 in total), paid back by 14 trims in the parameters section
(net 0: system 24022, parameters 3984, sentence_kind 3180 -- the dot-14
lengths). Each trim keeps its meaning, removes no example, and repeats none
of the D1-D9 / c6 trims.

No Groq / MES / DB. Run:  python tests/test_e655_p_dot15_drill.py
(from the Backend directory)
"""
import copy
import os
import sys

import yaml  # noqa: E402

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import prompt_build as pb  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


_SPEC = yaml.safe_load(open(os.path.join(BACKEND, "app", "config",
                                         "prompt_spec.yaml"),
                            encoding="utf-8"))
_RULES = {}
for _sec in _SPEC["sections"]:
    for _rule in _sec.get("rules", []):
        _RULES[_rule["id"]] = _rule.get("text", "")

PROMPT = pb.build_system_prompt()
STATS = pb.section_stats()

RULE = ("After a grouped table, per-group detail is a request to split "
        "further: keep previous dimensions, add the next finer one, and "
        "keep the metric.")

# --- The new rule: present once, in R3.3 only ------------------------------
check("rule present in R3.3 by id", RULE in _RULES.get("R3.3", ""))
check("rule present in the built prompt", RULE in PROMPT)
check("rule appears exactly once in the built prompt",
      PROMPT.count(RULE) == 1, PROMPT.count(RULE))
check("rule in no other rule",
      all(RULE not in t for i, t in _RULES.items() if i != "R3.3"))
# GS E657: the old split rule stays, in its trimmed wording.
check("old split rule kept (trimmed wording)",
      "Fill `chia_theo` only when the user asks to split, rank or compare "
      "by it, using allowed dimensions." in _RULES.get("R3.3", ""))
check("depth sentence kept",
      "In a follow-up asking for more detail, keep the previous `chia_theo` "
      "and append the new child dimension: detail by `symptom` for each "
      "`line` keeps `line` and adds `symptom`." in _RULES.get("R3.3", ""))

# --- Lengths: ceilings held, surplus >= 20 per block, net 0 ----------------
check("system prompt within 24100", len(PROMPT) <= 24100, len(PROMPT))
check("parameters within 4041 (tran)", STATS["parameters"]["chars"] <= 4041,
      STATS["parameters"])
check("parameters within its budget",
      STATS["parameters"]["chars"] <= STATS["parameters"]["budget_chars"],
      STATS["parameters"])
check("sentence_kind within 3245",
      STATS["sentence_kind"]["chars"] <= 3245, STATS["sentence_kind"])
check("system surplus >= 20", 24100 - len(PROMPT) >= 20,
      24100 - len(PROMPT))
check("parameters surplus >= 20 vs tran",
      4041 - STATS["parameters"]["chars"] >= 20,
      4041 - STATS["parameters"]["chars"])
check("sentence_kind surplus >= 20",
      3245 - STATS["sentence_kind"]["chars"] >= 20,
      3245 - STATS["sentence_kind"]["chars"])
check("no section over budget",
      not any(s["over_budget"] for s in STATS.values()),
      {k: v["chars"] for k, v in STATS.items()})
check("system chars back at dot-14 length 24022", len(PROMPT) == 24022,
      len(PROMPT))
check("parameters chars back at dot-14 length 3984",
      STATS["parameters"]["chars"] == 3984, STATS["parameters"])
check("sentence_kind chars unchanged at 3180",
      STATS["sentence_kind"]["chars"] == 3180, STATS["sentence_kind"])
# --- Every trim: new wording in, old wording out ---------------------------
_TRIMS = [
    ("using the tool's allowed dimensions", "using allowed dimensions"),
    ("only when the user asks to sort or rank",
     "only when asked to sort or rank"),
    ("instead of a similar-looking tool", "instead of a similar one"),
    ("so each is answered separately", "joined by '+' (owner rule H62)"),
    ("only when the user typed it", "only when typed"),
    ("only when the user asks for a calculation",
     "only when asked for a calculation"),
    ("using a `phep_tinh.loai` name", "with a `phep_tinh.loai` name"),
    ("copy the period phrase into `thoi_gian`",
     "copy the period phrase to `thoi_gian`"),
    ("only what it leaves unidentified", "only what stays unidentified"),
    ("A phrase anchored to the year before", "A phrase anchored to last year"),
    ("With no factory named, leave it empty.",
     "With none named, leave it empty."),
    ("For both or all factories, fill", "For both or all, fill"),
    ("Put anything you cannot map (an unknown phrase or object) in "
     "`chua_hieu` with its exact words.",
     "Put anything you cannot map in `chua_hieu` with its exact words."),
    ("asks for the lowest first, so `sap_xep.chieu` is `tang`",
     "asks for the lowest first (`sap_xep.chieu` is `tang`)"),
]
for _old, _new in _TRIMS:
    check("trim new in prompt: %s" % _new[:40], _new in PROMPT)
    check("trim old gone: %s" % _old[:40], _old not in PROMPT)

# --- Mutations ---------------------------------------------------------------
_doc1 = copy.deepcopy(pb.load_spec())
for _s in _doc1["sections"]:
    for _r in (_s.get("rules") or []):
        if _r["id"] == "R3.3":
            _r["text"] = _r["text"].replace(RULE, "")
_p1 = pb.build_system_prompt(spec_doc=_doc1)
check("mutation: deleting the rule makes it red", RULE not in _p1)
_doc2 = copy.deepcopy(pb.load_spec())
for _s in _doc2["sections"]:
    for _r in (_s.get("rules") or []):
        if _r["id"] == "R3.2":
            _r["text"] = _r["text"].replace(
                "joined by '+' (owner rule H62)",
                "joined by '+', so each is answered separately (owner rule H62)")
_p2 = pb.build_system_prompt(spec_doc=_doc2)
check("mutation: restoring one trimmed sentence makes it red",
      "so each is answered separately" in _p2)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

