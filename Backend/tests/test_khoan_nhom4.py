# -*- coding: utf-8 -*-
"""KHOAN-B8-HAI-NHA-MAY-V1 — group 4: a question that scopes both/all
factories must record the FULL scope in the plan ts.select() returns.

Business rule, stated in words (owner rule H62=a): a question about both
factories is answered with a separate figure per factory (only factories
the asker may use), never one merged figure. Baseline failure: the ticket
field nha_may offered only single factories, so the model could not write
a two-factory scope at all; with no factory written, validation fell back
to the session factory and the plan named one factory only.

The fix is at the model's surfaces, not in selection code (1B.5): the
ticket schema offers combined scope values generated from the live
factory list (factory_registry.scope_values), prompt rule R3.2 states the
H62 rule, and _factory_from_llm resolves a combined value part by part
with the single-value rule. No code reads the user's words to pick a
factory: a plan whose model wrote ONE factory keeps that one factory
even when the question names two (case V6 below).

Expectations are hand-written from the rule above and from the factory
registry's documented name->code mapping. No sentence or figure comes
from the real chat fixture.
Run: python tests/test_khoan_nhom4.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import factory_registry as fr  # noqa: E402
from app.planner import prompt_build, ticket_adapter, ticket_args, ticket_schema  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


KEYS = list(fr.LIVE_MAP)
COMBINED = "+".join(KEYS)
RESOLVED = "+".join(fr.api_code(k) for k in KEYS)
REVERSED = "+".join(reversed(KEYS))
RESOLVED_REVERSED = "+".join(fr.api_code(k) for k in reversed(KEYS))

# --- S: the schema offers the combined scope, generated from the live list
vals = fr.scope_values()
check("S1 scope values: empty first, then the single live keys in order",
      vals[0] == "" and vals[1:1 + len(KEYS)] == KEYS, vals)
check("S2 scope values: the full combination is offered", COMBINED in vals, vals)
check("S3 scope values: distinct, parts are distinct live keys",
      len(set(vals)) == len(vals)
      and all(v == "" or (set(v.split("+")) <= set(KEYS)
                           and len(set(v.split("+"))) == len(v.split("+"))) for v in vals), vals)
check("S4 ticket enums carry the scope values",
      ticket_schema.ticket_enums()["nha_may"] == vals)
_schema = ticket_schema.build_ticket_schema()
check("S5 ticket schema nha_may enum carries the scope values",
      _schema["properties"]["nha_may"]["enum"] == vals)
check("S6 nha_may description states the combined form",
      "joined by '+'" in str(_schema["properties"]["nha_may"].get("description") or ""),
      _schema["properties"]["nha_may"].get("description"))
check("S7 format description names the combined value",
      COMBINED in ticket_schema.describe_ticket_format())
check("S8 routing covers every enum value, nothing extra",
      ticket_args.check_routing(ticket_schema.ticket_enums()) == {"missing": [], "extra": []},
      ticket_args.check_routing(ticket_schema.ticket_enums()))
check("S9 combined value routes to the factory handler, empty stays a no-op",
      ticket_args.ROUTES["nha_may"].get(COMBINED) == "_route_nha_may"
      and ticket_args.ROUTES["nha_may"].get("") == "_route_khong_chon")

def _ticket(nha_may):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong",
            "chi_so": ["actual_production_qty"], "nha_may": nha_may}


# --- A: ticket -> tool arguments keeps the scope as written
_out = ticket_args.build_tool_args(_ticket(COMBINED))
check("A1 build_tool_args keeps the combined scope",
      (_out.get("args") or {}).get("factory") == COMBINED, _out)
_out = ticket_args.build_tool_args(_ticket(KEYS[-1]))
check("A2 build_tool_args keeps a single factory",
      (_out.get("args") or {}).get("factory") == KEYS[-1], _out)
_out = ticket_args.build_tool_args(_ticket(""))
check("A3 build_tool_args with no factory writes no factory arg",
      "factory" not in (_out.get("args") or {}), _out)

# --- D: the adapter on the select() path keeps the scope as written
_obj = ticket_adapter.to_legacy_obj(_ticket(COMBINED))
check("D1 adapter keeps the combined scope in args.factory",
      ((_obj.get("args") or {}).get("factory") == COMBINED), _obj.get("args"))

# --- V: validation resolves the model's scope, never expands it from the question
_fac, _unk = ts._factory_from_llm(COMBINED)
check("V1 combined value resolves to every configured key, in order",
      (_fac, _unk) == (RESOLVED, False), (_fac, _unk))
_fac, _unk = ts._factory_from_llm(REVERSED)
check("V2 combined value keeps the model's order",
      (_fac, _unk) == (RESOLVED_REVERSED, False), (_fac, _unk))
_fac, _unk = ts._factory_from_llm(KEYS[0])
check("V3 single value resolves as before", (_fac, _unk) == (fr.api_code(KEYS[0]), False), (_fac, _unk))
_fac, _unk = ts._factory_from_llm(KEYS[0] + "+XXX")
check("V4 an unknown part of a combined value is unknown", _unk is True, (_fac, _unk))
_plan = ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": COMBINED}}, {}, None, "")
check("V5 validated plan records the full scope and asks nothing back",
      ((_plan.get("args") or {}).get("factory") == RESOLVED) and not _plan.get("missing"), _plan)
_plan = ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": KEYS[0]}},
                     {"factory_code": KEYS[-1]}, None, "output of both factories compared")
check("V6 a single factory the model wrote is kept, even when the question names two",
      ((_plan.get("args") or {}).get("factory") == fr.api_code(KEYS[0])), _plan)
_plan = ts._validate({"kind": "data", "tool": "san_luong", "args": {}},
                     {"factory_code": KEYS[0]}, None, "")
check("V7 no factory written: the session factory fallback is unchanged",
      ((_plan.get("args") or {}).get("factory") == KEYS[0]), _plan)
_plan = ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": KEYS[0] + "+XXX"}}, {}, None, "")
check("V8 combined value with an unknown part asks back for the factory",
      _plan.get("missing") == ["factory"], _plan)
_plan = ts._validate(ticket_adapter.to_legacy_obj(_ticket(COMBINED)), {}, None, "")
check("V9 adapter + validate chain: the plan records the full scope",
      ((_plan.get("args") or {}).get("factory") == RESOLVED), _plan)

# --- P: the prompt states the H62 rule at the factory field
_params = prompt_build.section_texts()["parameters"]
check("P1 parameters section states the combined-scope rule",
      "joined by '+'" in _params and "owner rule H62" in _params)
_r32 = next((r for s in prompt_build.load_spec()["sections"] if s.get("name") == "parameters"
             for r in s.get("rules") or [] if r.get("id") == "R3.2"), {})
check("P2 R3.2 cites the owner rule as its source", "H62" in str(_r32.get("source") or ""), _r32.get("source"))

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
