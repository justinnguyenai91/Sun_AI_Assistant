# -*- coding: utf-8 -*-
"""KHOAN-E624-PROMPT-DOT14-GON-A-V2: prompt trimmed (D1-D9) then P1/P2 added.

P1 (R3.8): a specific date is `ngay_ten`, never `ky_lich`.
P2 (R2.2): a suggestion/remark/proposal about the table on screen is
`ve_ket_qua`, not `du_lieu`.

D1 R3.4, D3 R3.1, D4 R3.9, D6/D7 R2.10 (safe trim, commit 1);
D2 R3.8, D9 tools.yaml san_luong, D8 prompt_build.py priority header
(trim with E300 pin updates, commit 2); D5 R2.11 (commit 3, CAN GS E92).
Commit 6 trims outside R2.11: R3.8 year-before clause, R2.10 month
sentence, R3.6 target wording, loi contract PPM, dung_may contract
stop counts (62 chars saved in total).
Lengths on the full stack (commit 6): system 24022/24100,
parameters 3984/4027, sentence_kind 3180/3245. Without D5 the system
total is 24056, within the ceiling by 44, so the stack fits with
or without D5.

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

# --- P1 / P2 present, under their own rule ids ---------------------------
check("P1 present in R3.8 by id", P1 in _RULES.get("R3.8", ""))
check("P1 present in the built prompt", P1 in PROMPT)
check("P2 present in R2.2 by id", P2 in _RULES.get("R2.2", ""))
check("P2 present in the built prompt", P2 in PROMPT)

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
check("fingerprint recorded", hashlib.sha256(PROMPT.encode()).hexdigest()[:12] == "12cc34f2f89b",
      hashlib.sha256(PROMPT.encode()).hexdigest()[:12])

# --- Old ky_lich examples untouched (ontology time examples) -------------
_TIME = pb.time_examples_text()
check("ky_lich old example still in time examples",
      "output for Thursday last week" in _TIME and "ky_lich" in _TIME)
check("ky_lich still named in the built prompt", "ky_lich" in PROMPT)

# --- Every trimmed item D1-D9: new wording in, old wording out ----------
check("D1 old follow-up sentence gone",
      "A follow-up changing one thing keeps the table's tool, factory and filters." not in PROMPT)
check("D1 R3.4 keeps tham_chieu/thieu",
      "Set `tham_chieu` to the earlier turn it continues" in _RULES.get("R3.4", ""))
check("D2 old 'previous period kept' clause gone",
      "the previous turn's period is kept" not in PROMPT)
check("D2 R3.8 keeps khong_co + cau_truoc",
      "set `thoi_gian` to `khong_co` and `tham_chieu` to `cau_truoc`" in _RULES.get("R3.8", ""))
check("D3 old near-tool reason gone",
      "a near tool returns wrong figures" not in PROMPT)
check("D3 R3.1 keeps the tool-choice rule",
      "Choose the tool whose contract describes the object asked about." in _RULES.get("R3.1", ""))
check("D4 old 'server can ask which' gone",
      "so the server can ask which" not in PROMPT)
check("D4 R3.9 keeps the bare object in doi_tuong",
      "do not drop it or treat the question as factory-wide" in _RULES.get("R3.9", ""))
check("D5 old 'ask back for a missing period' gone",
      "and ask back for a missing period" not in PROMPT)
check("D5 R2.11 keeps the Q4 boundary without the ask-back clause",
      "look it up; it is not a challenge under H41" in _RULES.get("R2.11", ""))
check("D6 old 'before considering an ask-back' gone",
      "before considering an ask-back" not in PROMPT)
check("D6 R2.10 resolves pronouns from HISTORY first",
      "resolve them from HISTORY first" in _RULES.get("R2.10", ""))
check("D7 old code-mechanism clause gone",
      "code keeps the table's period or asks back itself" not in PROMPT)
check("D7 R2.10 keeps 'leave the time span empty'",
      "A missing period is not a reason for `hoi_lai`: leave the time span empty." in _RULES.get("R2.10", ""))
check("D8 old 'and even when it names a period' gone",
      "and even when it names a period" not in PROMPT)
check("D8 priority header keeps 'or names a period'",
      "or names a period" in PROMPT)
check("D9 old dem_serial clause gone",
      "dem_serial counts serials and scans by station instead" not in PROMPT)
check("D9 san_luong contract says 'use dem_serial instead'",
      "use dem_serial instead" in PROMPT)

# --- Commit 6 trims (outside R2.11): new wording in, old wording out ---
check("C6 R3.8 old 'not covered by that rule' gone",
      "not covered by that rule" not in PROMPT)
check("C6 R3.8 keeps 'names its own period.'",
      "names its own period." in _RULES.get("R3.8", ""))
check("C6 R2.10 old 'is a complete period' gone",
      "is a complete period" not in PROMPT)
check("C6 R2.10 keeps 'A month without a year is complete.'",
      "A month without a year is complete." in _RULES.get("R2.10", ""))
check("C6 R3.6 old 'Fill a target number' gone",
      "Fill a target number" not in PROMPT)
check("C6 R3.6 keeps 'Fill the target'",
      "Fill the target (`phep_tinh.muc_tieu_nguyen_van`)" in _RULES.get("R3.6", ""))
check("C6 loi old 'defect parts per million' gone",
      "defect parts per million" not in PROMPT)
check("C6 loi contract says 'defect PPM'",
      "defect counts, defect rates, defect PPM, scrap quantity" in PROMPT)
check("C6 dung_may old 'the number of stops' gone",
      "the number of stops" not in PROMPT)
check("C6 dung_may contract says 'stop counts'",
      "downtime hours and stop counts, summed over the period" in PROMPT)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
