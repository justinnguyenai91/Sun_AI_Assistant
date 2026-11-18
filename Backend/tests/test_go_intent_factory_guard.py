# -*- coding: utf-8 -*-
"""Factory guard after the legacy intent parser removal (E554, GS E561 Q2).

The guard in app.py used to fire on the parser's intent label
(report / statistic / query). It now fires on the ticket only:
`isinstance(tool_plan, dict) and tool_plan.get("kind") == "data"`.
The guard body is unchanged: when it fires and no factory can be
resolved (session / context / ticket args all empty) it asks back
with needs_factory True.

This test reads the guard condition from the shipped app.py source
and evaluates that exact line, so restoring the intent-based
condition makes it go red. It does not copy the condition.

Documented behaviour change (for S2): when tool_plan is not a dict
(a broken LLM ticket) the guard does not fire and does not ask for
a factory; previously it could still fire from the rules-only
parser intent. No extra branch was added for that case.
Run: python tests/test_go_intent_factory_guard.py (from Backend).
Last line "DAT — 0 loi / N ca"."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()

# The guard condition is the `if` line right after the factory-guard header.
_marker = "# 1.9"
_guard_at = src.index(_marker)
_if_at = src.index("if ", _guard_at)
_if_end = src.index(":", _if_at)
_condition = src[_if_at + 3:_if_end].strip()

check("guard_condition_is_ticket_kind",
      _condition == 'isinstance(tool_plan, dict) and tool_plan.get("kind") == "data"',
      _condition)
check("guard_old_intent_condition_gone",
      '("report", "statistic", "query")' not in src)
check("guard_no_intent_parser_call",
      "intent_parser" not in src and "llm_intent_parser" not in src
      and "intent_pipeline" not in src)
check("guard_body_still_asks_factory",
      '"needs_factory": True' in src and "_hoi_nha_may(locale)" in src)


def _fires(tool_plan):
    return bool(eval(_condition, {}, {"tool_plan": tool_plan}))  # noqa: S307 - test evaluates the shipped line


# Ticket kind=data with no factory anywhere: the guard fires, so the
# unchanged body asks back (needs_factory True).
check("data_ticket_no_factory_fires", _fires({"kind": "data", "args": {}}))
check("data_ticket_empty_args_fires", _fires({"kind": "data"}))
# A non-data ticket never asks for a factory.
check("chat_ticket_does_not_fire", not _fires({"kind": "chat"}))
check("clarify_ticket_does_not_fire", not _fires({"kind": "clarify"}))
# A broken (non-dict) ticket does not fire: documented change, see header.
check("non_dict_ticket_does_not_fire", not _fires(None) and not _fires("data"))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
