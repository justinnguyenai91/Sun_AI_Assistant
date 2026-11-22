# -*- coding: utf-8 -*-
"""KHOAN-XACNHAN-V4-V1: brief confirmation only right after a data turn (spec mode).

V4 tightens the V3 rule R4.4 (GS E249 (2)): it applies ONLY when the
immediately preceding turn is a data turn; after an ask-back of any kind it
does not apply and R4.2 governs instead. A message carrying only a period,
factory or filter is not a confirmation. Expectations come from the de-bai,
not from the product code: R4.4 sits right after R4.2 in history_askback,
English, source GS E249 (2); R4.2 is unchanged verbatim; the edited
acknowledgement sentence in R2.10 keeps plain thanks as chao_hoi and routes
a go-ahead confirmation after a data turn to R4.4; the legacy prompt keeps
hash 2ea28cb3...; describe_turn is unchanged; removing the new rule and
restoring the old sentence reproduces the base spec prompt byte-for-byte
(len 23646, sha256 29146961...). E699 re-based the base to the approved dot-10 prompt (GS E41, fingerprint 4011b08d89e0); the legacy hash is re-pinned to the scan-count build (818baa0/e28c98e, GS E69).

Khoanh vung (A) on this base, by driving the real turn_record.build() and
describe_turn(): an ask-back for a missing period and an ask-back choosing
a machine both describe as type=ask_back with asked_back_missing, never
type=data, so no describe_turn change is needed; the two new describe_turn
checks pin that finding and the data-turn line stays byte-identical.

Budgets are NOT asserted here: the longer R4.4 exceeds the history_askback
ceiling on this base (856). Raising a ceiling needs GS approval, so this
round records the delta in CAN-S2.txt and leaves the budget checks in
test_pr_prompt_build / test_pr_prompt_lint red on purpose.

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


# E699 re-base (GS E676): the V4 base (20399 / c0d4acc5...) predates the approved
# dot-10 prompt (GS E41, fingerprint 4011b08d89e0); the revert prompt was
# 23646 chars (sha 29146961...). The legacy hash was re-pinned to the scan-count
# build (818baa0/e28c98e, GS E69): the new scan_count entry and the shortened
# dem_serial desc in tools.yaml flow into the legacy prompt.
# GS E838 re-pins all three values to the dot13 tree (see the constants below).
# GS E838: van tay 2fdbf504d03c (cay dot13): base len 23646 -> 23654, base sha 29146961... -> ed9e9e56..., legacy hash 2ea28cb3... -> 503adaf6... (exact values measured on this tree).
# GS E982 (ung18, dot18): base len 23654 -> 23655 (+1 char, shared generated
# content: the tools.yaml-fed tool_contracts feed both prompts, both moved
# together; the single-char edit itself is "chua truy", S2 checks the commit),
# base sha ed9e9e56... -> e4bfcb6b..., legacy hash 503adaf6... -> 8ffd6830...
# (exact values measured on this tree).
BASE_SPEC_LEN = 23655
BASE_SPEC_SHA256 = "e4bfcb6b204ad9d925d061cc549619655fc4552eef92e9edb9363d2bb5fbfdc1"
LEGACY_HASH = "8ffd6830d35ab51d1bf081f397c40ce74ae9f442144ad2d45b60d62fdca2b4ec"
R44_TEXT = ("A brief confirmation to go ahead, with no new subject, only when the "
            "immediately preceding turn is a data turn: `du_lieu` with that turn's "
            "tool, factory, period and group_by. If the immediately preceding turn "
            "is an ask-back of any kind, R4.4 does not apply; follow R4.2. "
            "A message carrying only a period, factory or filter is not a "
            "confirmation. Never `chao_hoi`.")
R42_TEXT = ("After an ask-back, a message giving only a period, factory or filter continues the asked question: `du_lieu`, same tool, factory and filters, plus the new value, even if the asked value is still missing. A new question or chat (another metric, object or topic) ignores the ask-back.")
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
check("R4.4 source", str(r44.get("source")) == "GS E249 (2); KHOAN-XACNHAN-V4",
      str(r44.get("source")))
check("R4.4 tests", list(r44.get("tests") or []) == ["test_pr_prompt_build", "test_pr_prompt_lint"],
      str(r44.get("tests")))
r42_list = [r for r in hist_rules if str(r.get("id")) == "R4.2"]
check("R4.2 unchanged (verbatim)", len(r42_list) == 1 and str(r42_list[0].get("text")) == R42_TEXT,
      str([r.get("text") for r in r42_list]))
check("R4.4 is English (ASCII)", R44_TEXT.isascii())
prompt = pb.build_system_prompt()
check("R4.4 occurs exactly once in the built spec prompt", prompt.count(R44_TEXT) == 1)
for frag in ("`du_lieu`", "tool", "factory", "period", "group_by", "data turn",
             "R4.2", "Never `chao_hoi`", "no new subject",
             "immediately preceding turn", "ask-back of any kind",
             "only a period, factory or filter", "is not a confirmation"):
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
check("revert: prompt length back to base 23655", len(base_prompt) == BASE_SPEC_LEN,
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
print("history_askback: %d / %d (over by %d); sentence_kind: %d / %d (over by %d)"
      % (stats["history_askback"]["chars"], stats["history_askback"]["budget_chars"],
         stats["history_askback"]["chars"] - stats["history_askback"]["budget_chars"],
         stats["sentence_kind"]["chars"], stats["sentence_kind"]["budget_chars"],
         stats["sentence_kind"]["chars"] - stats["sentence_kind"]["budget_chars"]))

# --- 4. Legacy prompt unchanged; spec mode renders the spec ------------------
saved = os.environ.pop("PROMPT_BUILD", None)
try:
    legacy = ts._build_messages("san luong hom qua", {}, "vi")
    check("legacy system prompt keeps hash 8ffd6830... (GS E838)",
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
check("describe_turn ask-back missing period",
      describe_turn({"turn_record": {"question_type": "ask_back", "tool": "dem_serial",
                                     "factory": "TMS", "asked_back_missing": ["period"],
                                     "rows": 0}})
      == "type=ask_back tool=dem_serial factory=TMS asked_back_missing=period rows=0")
check("describe_turn ask-back choice of machine",
      describe_turn({"turn_record": {"question_type": "ask_back", "tool": "dem_serial",
                                     "factory": "TMS", "asked_back_missing": ["may"],
                                     "rows": 0}})
      == "type=ask_back tool=dem_serial factory=TMS asked_back_missing=may rows=0")
check("describe_turn non-dict", describe_turn("x") == "no_answer")
check("describe_turn empty", describe_turn({}) == "type=chat_or_ask_back")

print("DAT — 0 loi / %d ca" % cases if not fails else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
