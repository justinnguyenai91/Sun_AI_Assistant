# -*- coding: utf-8 -*-
"""KHOAN-E312-C-STATION-SUA-V1 (M2): station scope comes from the ticket only.

E312 / E554: resolve_for_plan reads the station / machine name only from
the ticket fields station_query already reads (filters equipment /
equipmentCode, args equipment / node_code, from tools.yaml common_args
and the ontology station mapping). It never reads raw_query / text.

Sample KG is the hand-written one from test_kg_station_resolver.py (air
leak test stations WS-AIRLEAK-1 / WS-AIRLEAK-2 with TMS-029-0001 /
TMS-030-0001, FINAL INSPECTION CASE, Laser printer, EOL test machine).
Expectations come from de-bai.md, not from the code under test. No real
warehouse data. Run (from Backend): python tests/test_e312_station_from_ticket.py
"""
import asyncio
import os
import sys

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout.reconfigure(encoding="utf-8")  # khong boc lai buffer: wrapper cu bi thu hoi se dong stdout

from test_kg_station_resolver import INDEX  # noqa: E402  (sample KG only)
from app.adapters import station_scope as ss  # noqa: E402

fails = 0
n = 0


def check(name, cond, extra=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


def run(coro):
    return asyncio.run(coro)


def _loader(calls):
    def load(factory):
        calls.append(factory)
        return INDEX
    return load


def _plan(filters=None, args=None, raw=""):
    plan = {"filters": {"factoryCode": "FAC01"}}
    plan["filters"].update(filters or {})
    if args is not None:
        plan["args"] = args
    plan["raw_query"] = raw
    return plan


def _key(scope):
    if scope is None:
        return None
    return (scope.get("kind"), scope.get("status"),
            tuple(scope.get("station_codes") or []),
            tuple(scope.get("equipment_codes") or []))


def ticket_cases():
    calls = []
    loader = _loader(calls)
    # Ticket field present and matching -> the right station scope.
    calls.clear()
    got = run(ss.resolve_for_plan(_plan({"equipment": "airleak"}), index_loader=loader))
    check("field filters.equipment airleak -> grouped scope",
          _key(got) == ("scope", "grouped", ("WS-AIRLEAK-1", "WS-AIRLEAK-2"),
                        ("TMS-029-0001", "TMS-030-0001")), str(got))
    check("field airleak -> loader 1", len(calls) == 1, str(calls))
    got = run(ss.resolve_for_plan(_plan({"equipmentCode": "TMS-029-0001"}), index_loader=loader))
    check("field filters.equipmentCode -> single station",
          _key(got) == ("scope", "single", ("WS-AIRLEAK-1",), ("TMS-029-0001",)), str(got))
    got = run(ss.resolve_for_plan(_plan(args={"equipment": "Air leak test 1"}), index_loader=loader))
    check("field args.equipment -> single station",
          _key(got) == ("scope", "single", ("WS-AIRLEAK-1",), ("TMS-029-0001",)), str(got))
    got = run(ss.resolve_for_plan(_plan(args={"node_code": "WS-AIRLEAK-1"}), index_loader=loader))
    check("field args.node_code -> single station",
          _key(got) == ("scope", "single", ("WS-AIRLEAK-1",), ("TMS-029-0001",)), str(got))
    # Ticket field present but not in the KG -> clarify as before.
    got = run(ss.resolve_for_plan(_plan({"equipment": "EOLE"}), index_loader=loader))
    check("field EOLE -> clarify suggest",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "suggest", str(got))
    got = run(ss.resolve_for_plan(_plan({"equipment": "XYZ99"}), index_loader=loader))
    check("field XYZ99 -> clarify not_found",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "not_found"
          and got.get("typed") == "XYZ99", str(got))


def absent_cases():
    calls = []
    loader = _loader(calls)
    # No ticket field -> None, whatever the raw text names, no index load.
    for raw in ("l\u1ed7i c\u1ee7a m\u00e1y airleak h\u00f4m qua", "l\u1ed7i h\u00f4m qua", ""):
        calls.clear()
        got = run(ss.resolve_for_plan(_plan(raw=raw), index_loader=loader))
        check("absent field + raw %r -> None, loader 0" % raw, got is None and len(calls) == 0, str(got))
    # Non-dict filters (B57) and a blank field are also "no field".
    calls.clear()
    got = run(ss.resolve_for_plan({"filters": ["FAC01"], "raw_query": "l\u1ed7i c\u1ee7a m\u00e1y airleak h\u00f4m qua"}, index_loader=loader))
    check("filters list + raw airleak -> None, loader 0", got is None and len(calls) == 0, str(got))
    calls.clear()
    got = run(ss.resolve_for_plan(_plan({"equipment": "   "}, raw="l\u1ed7i c\u1ee7a m\u00e1y airleak h\u00f4m qua"), index_loader=loader))
    check("blank field + raw airleak -> None, loader 0", got is None and len(calls) == 0, str(got))


def invariance_cases():
    # Main criterion: the same ticket, raw text changed (names another
    # station, names none, empty) -> the result does not change.
    calls = []
    loader = _loader(calls)
    raws = ("l\u1ed7i c\u1ee7a tr\u1ea1m final h\u00f4m qua", "l\u1ed7i h\u00f4m qua", "")
    first = run(ss.resolve_for_plan(_plan({"equipment": "airleak"}, raw=raws[0]), index_loader=loader))
    check("invariance: field airleak + tram final -> airleak scope",
          _key(first) == ("scope", "grouped", ("WS-AIRLEAK-1", "WS-AIRLEAK-2"),
                          ("TMS-029-0001", "TMS-030-0001")), str(first))
    for raw in raws[1:]:
        got = run(ss.resolve_for_plan(_plan({"equipment": "airleak"}, raw=raw), index_loader=loader))
        check("invariance: field airleak + raw %r -> same scope" % raw, _key(got) == _key(first), str(got))
    first = run(ss.resolve_for_plan(_plan({"equipment": "XYZ99"}, raw="l\u1ed7i c\u1ee7a m\u00e1y airleak h\u00f4m qua"), index_loader=loader))
    check("invariance: field XYZ99 + raw airleak -> clarify not_found",
          isinstance(first, dict) and first.get("kind") == "clarify" and first.get("reason") == "not_found", str(first))
    got = run(ss.resolve_for_plan(_plan({"equipment": "XYZ99"}, raw=""), index_loader=loader))
    check("invariance: field XYZ99 + raw empty -> same clarify",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "not_found"
          and got.get("typed") == "XYZ99", str(got))


if __name__ == "__main__":
    ticket_cases()
    absent_cases()
    invariance_cases()
    print("DAT %d / %d" % (n - fails, n))
    sys.exit(1 if fails else 0)

