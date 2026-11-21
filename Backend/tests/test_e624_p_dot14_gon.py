# -*- coding: utf-8 -*-
"""KHOAN-E624-PROMPT-DOT14-GON-A-V2: prompt trimmed (D1-D9) then P1/P2 added.

P1 (R3.8): a specific date is `ngay_ten`, never `ky_lich`.
P2 (R2.2): a suggestion/remark/proposal about the table on screen is
`ve_ket_qua`, not `du_lieu`.

D1 R3.4, D3 R3.1, D4 R3.9, D6/D7 R2.10 (safe trim, commit 1);
D2 R3.8, D9 tools.yaml san_luong, D8 prompt_build.py priority header
(trim with E300 pin updates, commit 2); D5 R2.11 (commit 3, CAN GS E92).

KHOAN-E842-M2-GHIM-DOT14-GON-V1 (GS E842, test-only): the dot-13 tree
never applied the D1-D9 trims, so this file re-pins the verbatim dot-13
wording instead; P1/P2 are expected ABSENT (E624-DOT14-GON-A dropped
per GS E841, 48270ef9); fingerprint 33de5f869e59 (GS E838). 29 cases kept.
Lengths on the full stack (commit 4): system 24084/24100,
parameters 4015/4027, sentence_kind 3189/3245. Without D5 the system
total is 24118, over by 18, so D5 is what makes the stack fit.

No Groq / MES / DB. Run:  python tests/test_e624_p_dot14_gon.py
(from the Backend directory)
"""
import hashlib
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

P1 = ("A specific date (day and month, with or without a year) is "
      "`ngay_ten`, with its day, month and year as typed, never "
      "`ky_lich`. For example, 'ngay 27/8' is `ngay_ten`.")
P2 = ("A request for a suggestion, remark or proposal about the table "
      "on screen is `ve_ket_qua`, not `du_lieu`. For example, asking "
      "which line in the table shown looks best is `ve_ket_qua`.")

# --- P1 / P2 absent: E624-DOT14-GON-A dropped per GS E841 (48270ef9) -----
# GS E842: E624-DOT14-GON-A dropped per GS E841 (48270ef9); P1/P2 are
# expected absent from the rules and the built prompt on the dot-13 tree.
check("P1 absent from R3.8 by id", P1 not in _RULES.get("R3.8", ""))
check("P1 absent from the built prompt", P1 not in PROMPT)
check("P2 absent from R2.2 by id", P2 not in _RULES.get("R2.2", ""))
check("P2 absent from the built prompt", P2 not in PROMPT)

# --- Lengths within the ceilings -----------------------------------------
check("system prompt within 24100", len(PROMPT) <= 24100, len(PROMPT))
check("parameters within its budget",
      STATS["parameters"]["chars"] <= STATS["parameters"]["budget_chars"],
      STATS["parameters"])
check("sentence_kind within its budget",
      STATS["sentence_kind"]["chars"] <= STATS["sentence_kind"]["budget_chars"],
      STATS["sentence_kind"])
check("no section over budget",
      not any(s["over_budget"] for s in STATS.values()),
      {k: v["chars"] for k, v in STATS.items()})
# GS E842 (GS E838): fingerprint pinned to the value on this tree.
# GS E957: re-pinned on the dot-18 candidate (24096 chars).
check("fingerprint recorded", hashlib.sha256(PROMPT.encode()).hexdigest()[:12] == "70b4e49280e5",
      hashlib.sha256(PROMPT.encode()).hexdigest()[:12])

# --- Old ky_lich examples untouched (ontology time examples) -------------
_TIME = pb.time_examples_text()
check("ky_lich old example still in time examples",
      "output for Thursday last week" in _TIME and "ky_lich" in _TIME)
check("ky_lich still named in the built prompt", "ky_lich" in PROMPT)

# --- Every trimmed item D1-D9: new wording in, old wording out ----------
check("D1 old follow-up sentence gone",
      "A follow-up changing one thing keeps the table's tool, factory and filters." not in PROMPT)
# GS E842: 86eb31f9 (KHOAN-B16-V1, 07/11, S2 git log -S); old "Set `tham_chieu` to the
# earlier turn it continues" -> new verbatim R3.4 sentence below.
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D1 R3.4 keeps tham_chieu/thieu",
      "Set `tham_chieu` to the earlier turn this message continues (`cau_truoc` or `ket_qua_tren_man`, else `khong`), and list in `thieu` only what the message leaves unidentified (`chu_de`, `doi_tuong` or `nha_may`)." in _RULES.get("R3.4", ""))
# GS E842: 31a84748 (CT1411-L3, same period, 16/11, S2 git log -S); the dot-13 R3.8 keeps the
# 'previous period kept' clause, pinned verbatim below (Hangul as \u).
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D2 'previous period kept' clause present",
      "A phrase that only points back to the period of the previous turn and names no period of its own (for example 'same period', 'cung ky' or '\uac19\uc740 \uae30\uac04') states no new period: set `thoi_gian` to `khong_co` and `tham_chieu` to `cau_truoc`, so the previous turn's period is kept." in PROMPT)
check("D2 R3.8 keeps khong_co + cau_truoc",
      "set `thoi_gian` to `khong_co` and `tham_chieu` to `cau_truoc`" in _RULES.get("R3.8", ""))
# GS E842: 2ed6dabf (PR-BUILD2, 05/11, S2 git log -S); old "(absent) a near tool returns
# wrong figures" -> new verbatim R3.1 sentence present in the prompt.
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D3 near-tool reason present",
      "Choose the one tool whose contract describes the object asked about. When no contract describes it, use `ngoai_pham_vi`, `khai_niem` or `huong_dan` instead of a tool that looks similar, because a near tool returns wrong figures." in PROMPT)
# GS E842: 2ed6dabf (PR-BUILD2, 05/11, S2 git log -S); old "Choose the tool whose
# contract describes the object asked about." -> new "Choose the one tool ...".
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D3 R3.1 keeps the tool-choice rule",
      "Choose the one tool whose contract describes the object asked about." in _RULES.get("R3.1", ""))
check("D4 old 'server can ask which' gone",
      "so the server can ask which" not in PROMPT)
check("D4 R3.9 keeps the bare object in doi_tuong",
      "do not drop it or treat the question as factory-wide" in _RULES.get("R3.9", ""))
# GS E842: c6bed4e9 (B6 round 6, GS E92, 09/11, S2 git log -S); old "(absent) and
# ask back for a missing period" -> new verbatim R2.11 sentence present.
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D5 'ask back for a missing period' present",
      "Asking why a figure or rate is what it is is a data question about that object under owner rule Q4: look it up and ask back for a missing period; it is not a challenge under H41." in PROMPT)
# GS E842: c6bed4e9 (B6 round 6, GS E92, 09/11, S2 git log -S); old "look it up; it is not a challenge
# under H41" -> new "look it up and ask back for a missing period; ...".
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D5 R2.11 keeps the Q4 boundary with the ask-back clause",
      "look it up and ask back for a missing period; it is not a challenge under H41" in _RULES.get("R2.11", ""))
# GS E842: 2ed6dabf (PR-BUILD2, 05/11, S2 git log -S); old "(absent) before considering
# an ask-back" -> new verbatim R2.10 sentence present in the prompt.
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D6 'before considering an ask-back' present",
      "Pronouns and short follow-ups refer to the subject of the earlier turns, so resolve them from HISTORY before considering an ask-back." in PROMPT)
# GS E842: 2ed6dabf (PR-BUILD2, 05/11, S2 git log -S); old "resolve them from HISTORY
# first" -> new "resolve them from HISTORY before considering an ask-back".
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D6 R2.10 resolves pronouns from HISTORY before considering an ask-back",
      "resolve them from HISTORY before considering an ask-back" in _RULES.get("R2.10", ""))
check("D7 old code-mechanism clause gone",
      "code keeps the table's period or asks back itself" not in PROMPT)
# GS E842: 2ed6dabf (PR-BUILD2, 05/11, S2 git log -S); old "...leave the time span
# empty." -> new full sentence with "; code keeps the period ... itself".
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D7 R2.10 keeps 'leave the time span empty'",
      "A missing period is not a reason for `hoi_lai`: leave the time span empty; code keeps the period of the table on screen or asks back itself." in _RULES.get("R2.10", ""))
# GS E842: dd15061d (E114, 10/11, S2 git log -S); header in prompt_build.py:134 on this tree;
# old "(absent) and even when it names a period" -> new
# verbatim priority-header sentence present in the prompt.
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D8 'and even when it names a period' present",
      "A question containing one asks for that tool, even when the phrase joins several operations in one report name and even when it names a period; a priority term is never an unknown span." in PROMPT)
# GS E842: dd15061d (E114, 10/11, S2 git log -S); same header source; old "or names a period" -> new "and even
# when it names a period".
# Original sentence stays: package A (sentence cut) dropped per GS E841.
check("D8 priority header keeps 'and even when it names a period'",
      "and even when it names a period" in PROMPT)
# GS E842: 2836dc29 (KHOAN-E796, S2 git log -S); old "dem_serial counts serials
# and scans by station instead" is absent on this tree (unchanged).
check("D9 old dem_serial clause gone",
      "dem_serial counts serials and scans by station instead" not in PROMPT)
# GS E842: 2836dc29 (KHOAN-E796, S2 git log -S); old "use dem_serial instead"
# -> new "scan_count reports output at a station" (full sentence; ' instead' cut GS E957).
check("D9 san_luong contract says 'scan_count reports output at a station'",
      "Do not use it for serial or scan counts or for output at a station, because scan_count reports output at a station; for plan or yield at a station, keep the station." in PROMPT)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
