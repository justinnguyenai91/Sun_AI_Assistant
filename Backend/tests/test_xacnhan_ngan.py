# -*- coding: utf-8 -*-
"""KHOAN-XACNHAN-NGAN-V3: brief confirmation after a data turn (spec mode).

Rewritten for the spec prompt. V2 tested the legacy _ONE_BRAIN_RULES text,
which prod never uses: prod runs PROMPT_BUILD=spec. Expectations come from
the de-bai, not from the product code: new rule R4.4 sits right after the
ask-back rule R4.2 in history_askback, English, source GS E235 (2); the
edited acknowledgement sentence in R2.10 keeps plain thanks as chao_hoi and
routes a go-ahead confirmation after a data turn to R4.4; the legacy prompt
keeps hash bb1f7eb8...; describe_turn is unchanged; removing the new rule and
restoring the old sentence reproduces the base spec prompt byte-for-byte
(len 20399, sha256 c0d4acc5...).

Budgets are NOT asserted here: the new rule (+193 chars in history_askback)
and the longer R2.10 sentence (+77 in sentence_kind) exceed the current
ceilings (700 / 3176) by 156 / 69 chars. Raising a ceiling needs GS approval,
so this round records the delta in CAN-S2.txt and leaves the budget checks
in test_pr_prompt_build / test_pr_prompt_lint red on purpose.

Run: python tests/test_xacnhan_ngan.py (from the Backend directory).
"""
import copy
import hashlib
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.tool_selector import describe_turn  # noqa: E402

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


BASE_SPEC_LEN = 20399
BASE_SPEC_SHA256 = "c0d4acc53874f36536a06539b778a0c55cbfe709e748d163b568bf7d1d2de8f8"
LEGACY_HASH = "bb1f7eb8957a321d2e2e656a90601d79c247e564ffc9869f2117342c7a5bf774"
R44_TEXT = ("A brief confirmation to go ahead, with no new subject, right after "
            "a data turn: `du_lieu` with that turn's tool, factory, period and "
            "group_by. After an ask-back, follow R4.2. Never `chao_hoi`.")
OLD_ACK = ("An acknowledgement alone is not a question: `chao_hoi` (R2.4), "
           "never `hoi_lai`.")
NEW_ACK = ("A plain acknowledgement or thanks, with no request, is `chao_hoi` "
           "(R2.4), never `hoi_lai`; a confirmation asking to go ahead after "
           "a data turn follows R4.4.")

# --- 1. New rule R4.4 in the spec -------------------------------------------
doc = pb.load_spec()
secs = {str(s.get("name")): s for s in pb.spec_sections()}
hist_rules = secs["history_askback"].get("rules") or []
ids = [str(r.get("id")) for r in hist_rules]
check("history_askback has R4.4 exactly once", ids.count("R4.4") == 1, str(ids))
check("R4.4 sits right after the ask-back rule R4.2",
      "R4.4" in ids and "R4.2" in ids and ids.index("R4.4") == ids.index("R4.2") + 1,
      str(ids))
r44_list = [r for r in hist_rules if str(r.get("id")) == "R4.4"]
r44 = r44_list[0] if len(r44_list) == 1 else {}
check("R4.4 text is verbatim", str(r44.get("text")) == R44_TEXT)
check("R4.4 source", str(r44.get("source")) == "GS E235 (2); KHOAN-XACNHAN-NGAN",
      str(r44.get("source")))
check("R4.4 tests", list(r44.get("tests") or []) == ["test_pr_prompt_build", "test_pr_prompt_lint"],
      str(r44.get("tests")))
check("R4.4 is English (ASCII)", R44_TEXT.isascii())
prompt = pb.build_system_prompt()
check("R4.4 occurs exactly once in the built spec prompt", prompt.count(R44_TEXT) == 1)
for frag in ("`du_lieu`", "tool", "factory", "period", "group_by", "data turn",
             "R4.2", "Never `chao_hoi`", "no new subject"):
    check("R4.4 names %s" % frag, frag in R44_TEXT)

# --- 2. Edited acknowledgement sentence in R2.10 ----------------------------
r210 = [r for r in (secs["sentence_kind"].get("rules") or [])
        if str(r.get("id")) == "R2.10"][0]
r210_text = str(r210.get("text"))
check("old acknowledgement sentence is gone", OLD_ACK not in r210_text)
check("new acknowledgement sentence is verbatim", NEW_ACK in r210_text)
check("R2.10 rest untouched (pronoun sentence)",
      "Pronouns and short follow-ups refer to the subject of the earlier turns" in r210_text)
check("plain acknowledgement still chao_hoi, never hoi_lai",
      "is `chao_hoi` (R2.4), never `hoi_lai`" in NEW_ACK)
# --- 3. Revert reproduces the base prompt byte-for-byte ----------------------
rev = copy.deepcopy(doc)
for _sec in rev.get("sections") or []:
    if str(_sec.get("name")) == "history_askback":
        _sec["rules"] = [r for r in (_sec.get("rules") or []) if str(r.get("id")) != "R4.4"]
    if str(_sec.get("name")) == "sentence_kind":
        for _r in (_sec.get("rules") or []):
            if str(_r.get("id")) == "R2.10":
                _r["text"] = str(_r.get("text")).replace(NEW_ACK, OLD_ACK)
base_prompt = pb.build_system_prompt(spec_doc=rev)
check("revert: prompt length back to base 20399", len(base_prompt) == BASE_SPEC_LEN,
      str(len(base_prompt)))
check("revert: prompt hash back to base",
      hashlib.sha256(base_prompt.encode("utf-8")).hexdigest() == BASE_SPEC_SHA256)
check("patch adds exactly the new rule + sentence delta",
      len(prompt) == BASE_SPEC_LEN + len(R44_TEXT) + 1 + (len(NEW_ACK) - len(OLD_ACK)),
      str(len(prompt)))
stats = pb.section_stats()
rev_stats = pb.section_stats(spec_doc=rev)
check("history_askback grows by exactly the new rule + newline",
      stats["history_askback"]["chars"] == rev_stats["history_askback"]["chars"] + len(R44_TEXT) + 1,
      str(stats["history_askback"]))
check("sentence_kind grows by exactly the sentence delta",
      stats["sentence_kind"]["chars"] == rev_stats["sentence_kind"]["chars"] + (len(NEW_ACK) - len(OLD_ACK)),
      str(stats["sentence_kind"]))
print("spec prompt: %d chars (base %d, +%d); sha256 %s"
      % (len(prompt), BASE_SPEC_LEN, len(prompt) - BASE_SPEC_LEN,
         hashlib.sha256(prompt.encode("utf-8")).hexdigest()))
print("history_askback: %d / 700 (over by %d); sentence_kind: %d / 3176 (over by %d)"
      % (stats["history_askback"]["chars"], stats["history_askback"]["chars"] - 700,
         stats["sentence_kind"]["chars"], stats["sentence_kind"]["chars"] - 3176))

# --- 4. Legacy prompt unchanged; spec mode renders the spec ------------------
saved = os.environ.pop("PROMPT_BUILD", None)
try:
    legacy = ts._build_messages("san luong hom qua", {}, "vi")
    check("legacy system prompt keeps hash bb1f7eb8...",
          hashlib.sha256(legacy[0]["content"].encode("utf-8")).hexdigest() == LEGACY_HASH)
    os.environ["PROMPT_BUILD"] = "spec"
    spec_msgs = ts._build_messages("san luong hom qua", {}, "vi")
    check("spec mode system prompt equals build_system_prompt()",
          spec_msgs[0]["content"] == prompt)
    check("spec mode leaves the user message unchanged", spec_msgs[1] == legacy[1])
finally:
    if saved is None:
        os.environ.pop("PROMPT_BUILD", None)
    else:
        os.environ["PROMPT_BUILD"] = saved

# --- 5. describe_turn unchanged ----------------------------------------------
check("describe_turn turn_record",
      describe_turn({"turn_record": {"question_type": "data", "tool": "san_luong",
                                     "factory": "DJVN",
                                     "period": {"kind": "thang", "from": "2026-09-01",
                                                "to": "2026-09-30"},
                                     "group_by": ["line"], "rows": 5}})
      == "type=data tool=san_luong factory=DJVN period=thang(2026-09-01..2026-09-30) group_by=line rows=5")
check("describe_turn legacy entity",
      describe_turn({"entity": "san_luong",
                     "execution_plan": {"filters": {"factoryCode": "DJVN", "from": "2026-09-01",
                                                    "to": "2026-09-30"}, "group_by": ["line"]},
                     "result_rows": 3})
      == "type=data entity=san_luong factory=DJVN period=?(2026-09-01..2026-09-30) group_by=line rows=3")
check("describe_turn non-dict", describe_turn("x") == "no_answer")
check("describe_turn empty", describe_turn({}) == "type=chat_or_ask_back")

print("DAT - 0 loi / %d ca" % cases if not fails else "HONG - %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
