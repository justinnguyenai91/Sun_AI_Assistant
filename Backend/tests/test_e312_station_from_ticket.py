# -*- coding: utf-8 -*-
"""KHOAN-E312-C-STATION-SUA-V1 (M2): station scope comes from the ticket only.

E312 / E554: resolve_for_plan reads the station / machine name only from
the ticket fields station_query already reads (filters equipment /
equipmentCode, args equipment / node_code, from tools.yaml common_args
and the ontology station mapping). It never reads raw_query / text.
V2: also khung.doi_tuong, after the equipment fields: only an item
whose loai the ontology maps to a station / machine (tram / may)
counts, its nguyen_van resolves like an equipment value; other kinds
(line / model / ...) never scope. Still never raw_query.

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

# KHOAN-E835: stub the live MES catalogue check that resolve_scope runs on
# a KG miss (GS E796 M9 law). The code is correct to answer mes_unreachable
# when the catalogue cannot be reached, so the not_found expectation below
# only holds when the catalogue answers; this stub simulates exactly that
# answer (available, no such code), the same way test_31c stubs MES. No
# other case reaches the fallback: KG hits return a scope, suggest /
# ambiguous return before it, and absent fields never load the index.
async def _catalogue_answers_no_such_code(factory, query, node_types=None, **_kw):
    return {"found": False, "available": True, "source": "mes_api",
            "code": str(query or "").strip(), "name": None, "node_type": None, "reason": ""}

ss.dw_reader.catalog_fallback = _catalogue_answers_no_such_code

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


def _plan(filters=None, args=None, raw="", khung=None):
    plan = {"filters": {"factoryCode": "FAC01"}}
    plan["filters"].update(filters or {})
    if args is not None:
        plan["args"] = args
    if khung is not None:
        plan["khung"] = khung
    plan["raw_query"] = raw
    return plan


def _frame(items):
    return {"doi_tuong": items}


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


def frame_cases():
    calls = []
    loader = _loader(calls)
    # Frame-only station (the real-ticket shape S2 found): no equipment
    # field, only khung.doi_tuong [{loai: 'tram', nguyen_van: 'EOLE'}].
    got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "tram", "nguyen_van": "EOLE"}])), index_loader=loader))
    check("frame tram EOLE -> clarify suggest",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "suggest", str(got))
    got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "tram", "nguyen_van": "Air leak test 1"}])), index_loader=loader))
    check("frame tram Air leak test 1 -> single station",
          _key(got) == ("scope", "single", ("WS-AIRLEAK-1",), ("TMS-029-0001",)), str(got))
    got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "may", "nguyen_van": "airleak"}])), index_loader=loader))
    check("frame may airleak -> grouped scope",
          _key(got) == ("scope", "grouped", ("WS-AIRLEAK-1", "WS-AIRLEAK-2"),
                        ("TMS-029-0001", "TMS-030-0001")), str(got))
    got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "tram", "nguyen_van": "XYZ99"}])), index_loader=loader))
    check("frame tram XYZ99 -> clarify not_found",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "not_found"
          and got.get("typed") == "XYZ99", str(got))
    # A non-station kind never scopes: the same name that scopes as a
    # station / machine leaves the question whole-factory as a line.
    for loai in ("line", "model", "cong_doan"):
        calls.clear()
        got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": loai, "nguyen_van": "airleak"}]),
                                       raw="loi cua tram airleak hom qua"), index_loader=loader))
        check("frame %s airleak -> None, loader 0" % loai, got is None and len(calls) == 0, str(got))
    # A non-station kind listed first is skipped for the station after it.
    got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "line", "nguyen_van": "airleak"},
                                                      {"loai": "tram", "nguyen_van": "EOLE"}])), index_loader=loader))
    check("frame line then tram EOLE -> clarify suggest",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "suggest", str(got))
    # The equipment field still wins over the frame object.
    got = run(ss.resolve_for_plan(_plan({"equipment": "airleak"},
                                       khung=_frame([{"loai": "tram", "nguyen_van": "EOLE"}])), index_loader=loader))
    check("field airleak + frame tram EOLE -> airleak scope",
          _key(got) == ("scope", "grouped", ("WS-AIRLEAK-1", "WS-AIRLEAK-2"),
                        ("TMS-029-0001", "TMS-030-0001")), str(got))
    # Malformed frame shapes are no signal, never a raise, no index load.
    for khung in ({"doi_tuong": "EOLE"}, {"doi_tuong": ["EOLE"]},
                  {"doi_tuong": [{"loai": "tram", "nguyen_van": "   "}]},
                  {"doi_tuong": [{"loai": "tram"}]}, "EOLE"):
        calls.clear()
        got = run(ss.resolve_for_plan(_plan(khung=khung, raw="loi cua tram EOLE hom qua"), index_loader=loader))
        check("frame malformed %r -> None, loader 0" % (khung,), got is None and len(calls) == 0, str(got))
    # Raw-text invariance holds for the frame path too: the same frame,
    # raw text changed, resolves the same way.
    first = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "tram", "nguyen_van": "EOLE"}]),
                                    raw="loi cua tram EOLE hom qua"), index_loader=loader))
    got = run(ss.resolve_for_plan(_plan(khung=_frame([{"loai": "tram", "nguyen_van": "EOLE"}]), raw=""), index_loader=loader))
    check("invariance: frame tram EOLE + raw empty -> same clarify",
          isinstance(got, dict) and got.get("kind") == "clarify" and got.get("reason") == "suggest"
          and got.get("typed") == first.get("typed"), str(got))


if __name__ == "__main__":
    ticket_cases()
    absent_cases()
    invariance_cases()
    frame_cases()
    print(("DAT — 0 loi: %d/%d ca dung" % (n, n)) if fails == 0 else ("CO LOI — %d loi: %d/%d ca dung" % (fails, n - fails, n)))
    sys.exit(1 if fails else 0)

