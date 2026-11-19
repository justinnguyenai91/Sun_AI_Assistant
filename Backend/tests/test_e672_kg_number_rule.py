# -*- coding: utf-8 -*-
"""KHOAN-E672-M4-KG-KY-LUAT-SO-V1 (GS E672, GS E666 (2)): the KG number rule.

A number or a single letter in a phrase only selects inside the group
the name words already matched; the KG must not use it to create or keep
a single when no node of the group carries it in its name / alias.

- 'may plasma 1' -> ambiguous (the one Plasma cleaning M/C node holds
  no "1"), so giai_may falls through to the catalogue, which asks back
  with many {Plasma cleaning M/C};
- 'airleak test 1' -> single Air leak test M/C 1 (the "1" is in its name);
- '1 may' -> none (no name word at all);
- a phrase with no number keeps the old behaviour.

The fake KG index is built only from the catalogue labels of
test_e666_station_match_spec (_TMS_SPEC / _DJVN_SPEC): one station node
per label, one equipment child per catalogue machine on that station.
No phrase outside test_e666 is used as an index label. The end-to-end
section replays every phrase of test_e666 (real + made-up, 50 cases)
through KG-first-then-catalogue, the giai_may order, and checks it
against the test_e666 expectations.

Run (from Backend): python tests/test_e672_kg_number_rule.py
Prints one row per case, then 'DAT - N loi / M ca'. Exit 1 on failure.
"""
import logging
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.planner import kg_station_resolver as kg  # noqa: E402
import test_e666_station_match_spec as spec  # noqa: E402

_FAILS = []
_COUNT = [0]


def _node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code,
            "name": name, "aliases": []}


def _edge(src_type, src_id, dst_type, dst_id):
    return {"src_type": src_type, "src_id": src_id, "rel": "chua",
            "dst_type": dst_type, "dst_id": dst_id}


def _build_index(dm, spec_list):
    labels = []
    for item in spec_list:
        if item[0] not in labels:
            labels.append(item[0])
    nodes = [_node("line", 1, "L1", "Line 1"),
             _node("process", 10, "P1", "Process 1")]
    edges = [_edge("line", 1, "process", 10)]
    sid, eid = 100, 1000
    for lab in labels:
        nodes.append(_node("work_station", sid, "WS-%03d" % sid, lab))
        edges.append(_edge("process", 10, "work_station", sid))
        count = sum(1 for row in dm if row["workstation_name"] == lab)
        for _ in range(max(count, 1)):
            eid += 1
            nodes.append(_node("equipment_id", eid, "EQ-%04d" % eid, lab))
            edges.append(_edge("work_station", sid, "equipment_id", eid))
        sid += 1
    return {"nodes": nodes, "edges": edges}


_INDEX = {"TMS": _build_index(spec._DM_TMS, spec._TMS_SPEC),
          "DJVN": _build_index(spec._DM_DJVN, spec._DJVN_SPEC)}


def _names(res):
    return sorted(n.get("name") for n in res["nodes"])


def _check(name, cond, extra=""):
    _COUNT[0] += 1
    print("%s | %s%s" % ("DAT" if cond else "DO", name,
                         (" | " + str(extra)) if extra else ""))
    if not cond:
        _FAILS.append(name)
    return cond

def _kg_cases():
    tms, djvn = _INDEX["TMS"], _INDEX["DJVN"]
    # Number on no label of the group -> ambiguous, never single (vi/en/ko).
    for phrase in ("may plasma 1", "m\u00e1y plasma 1", "plasma machine 1",
                   "\uba38\uc2e0 plasma 1"):
        res = kg.resolve(tms, phrase)
        _check("yield %r -> ambiguous Plasma" % phrase,
               res["status"] == "ambiguous"
               and _names(res) == ["Plasma cleaning M/C"], res)
    # Number in exactly one name of the group -> single that node (vi/en/ko).
    for phrase in ("airleak test 1", "air leak test 1",
                   "m\u00e1y air leak test 1",
                   "\uba38\uc2e0 air leak test 1"):
        res = kg.resolve(tms, phrase)
        _check("select %r -> single Air leak 1" % phrase,
               res["status"] == "single"
               and _names(res) == ["Air leak test M/C 1"], res)
    # Bare number / type word -> no node at all.
    res = kg.resolve(tms, "1 may")
    _check("bare '1 may' -> none",
           res["status"] in ("not_found", "suggest") and not res["nodes"], res)
    # Single letter selector: on no label -> ambiguous; on one label -> one.
    res = kg.resolve(tms, "Laser printer B")
    _check("letter B on no Laser label -> ambiguous",
           res["status"] == "ambiguous" and len(res["nodes"]) == 4, res)
    res = kg.resolve(djvn, "Core pressing A")
    _check("letter A on Core pressing A -> single",
           res["status"] == "single" and _names(res) == ["Core pressing A"], res)
    res = kg.resolve(djvn, "Core pressing B")
    _check("letter B on no Core label -> ambiguous, not single",
           res["status"] == "ambiguous"
           and {"Core pressing A", "Core pressing C", "Core Pressing D", "Core Pressing E"} <= set(_names(res)), res)
    res = kg.resolve(djvn, "Balance 2")
    _check("number 2 in BALANCE 2 -> single",
           res["status"] == "single" and _names(res) == ["BALANCE 2"], res)
    res = kg.resolve(djvn, "Balance 9")
    _check("number 9 on no Balance label -> ambiguous, not single",
           res["status"] == "ambiguous"
           and {"BALANCE 1", "BALANCE 2", "BALANCE 3", "BALANCE 4"} <= set(_names(res)), res)
    # No number -> old behaviour.
    res = kg.resolve(tms, "Plasma cleaning")
    _check("no number 'Plasma cleaning' -> single as before",
           res["status"] == "single" and _names(res) == ["Plasma cleaning M/C"], res)
    res = kg.resolve(tms, "Laser printer")
    _check("no number 'Laser printer' -> grouped as before",
           res["status"] == "grouped" and len(res["nodes"]) == 4, res)
    # Full name and code still resolve exactly, number rule does not block.
    res = kg.resolve(tms, "Winding machine 1")
    _check("full name 'Winding machine 1' -> single",
           res["status"] == "single" and _names(res) == ["Winding machine 1"], res)
    code = next(n["code"] for n in tms["nodes"]
                if n.get("name") == "Air leak test M/C 1"
                and n["node_type"] == "work_station")
    res = kg.resolve(tms, "", node_code=code)
    _check("node_code %s -> single" % code,
           res["status"] == "single" and _names(res) == ["Air leak test M/C 1"], res)


def _giai_may_final(phrase, fac):
    """giai_may order: KG first, only a KG single with a machine is taken;
    anything else falls through to the catalogue decision."""
    idx = _INDEX[fac]
    res = kg.resolve(idx, phrase)
    if res["status"] == "single" and kg.equipment_codes(idx, res["nodes"]):
        return "one", {"station": res["nodes"][0].get("name")}
    return dss._station_decision(spec._DMS[fac], phrase)


def _simulation_cases():
    for phrase, fac, exp in spec._REAL + spec._FAB:
        kind, payload = _giai_may_final(phrase, fac)
        _check("giai_may %r (%s) -> %s" % (phrase, fac, spec._expect_text(exp)),
               spec._matches(kind, payload, exp),
               spec._current_text(kind, payload))


def _mutation_check():
    """Removing the 'number on no label' branch must bring the bug back:
    with the selector rule disabled, 'may plasma 1' is single again."""
    orig = kg._selector_tokens
    try:
        kg._selector_tokens = lambda text: []
        res = kg.resolve(_INDEX["TMS"], "may plasma 1")
        caught = res["status"] == "single"
        print("mutation (no number rule): %s" % ("caught" if caught else "MISSED"))
        if not caught:
            _FAILS.append("mutation-no-number-rule")
    finally:
        kg._selector_tokens = orig
    res = kg.resolve(_INDEX["TMS"], "may plasma 1")
    _check("after restore, 'may plasma 1' -> ambiguous again",
           res["status"] == "ambiguous", res)


def main():
    logging.disable(logging.CRITICAL)
    _kg_cases()
    _simulation_cases()
    _mutation_check()
    print("%s \u2014 %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    return 1 if _FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

