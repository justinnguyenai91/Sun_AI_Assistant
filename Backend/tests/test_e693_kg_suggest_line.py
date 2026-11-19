# -*- coding: utf-8 -*-
"""KHOAN-E693-M1-CA02-GOI-Y-LINE-V1 (GS E693(2)): a mistyped line code
in the KG gets a line suggestion, never a resolve.

CA02 -> suggest CA01 (status suggest, no single); CA011 / XCA01 / A1B
never resolve to CA01; XYZ99 stays not_found; a mistyped station name
(EOLE) suggests as before; a KG with no line node keeps the old result.
Small hand-written KG (same shape as test_kg_station_resolver, made-up
codes). No Groq / MES / DB. Run (from Backend):
python tests/test_e693_kg_suggest_line.py
"""
import io
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import kg_station_resolver as kg  # noqa: E402

_FAILS = []
_COUNT = [0]


def check(name, ok, detail=""):
    _COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


def node(t, i, code, name):
    return {"node_type": t, "node_id": i, "code": code, "name": name, "state": "RUNNING", "aliases": []}


def edge(s, si, d, di):
    return {"src_type": s, "src_id": si, "rel": "chua", "dst_type": d, "dst_id": di}


NODES = [
    node("line", 1, "CA01", "CA01"), node("line", 2, "MO01", "MO01"),
    node("line", 3, "RA01", "RA01"), node("line", 4, "SA01", "SA01"),
    node("process", 14, "P-EOL", "EOL test"),
    node("work_station", 102, "TMS-035", "EOL test machine"),
    node("work_station", 103, "WS-AIRLEAK-1", "Air leak test 1"),
    node("equipment_id", 200, "TMS-035-0001", "EOL test machine"),
    node("equipment_id", 201, "TMS-029-0001", "CAS01-110 (Air Leak Test)"),
]
EDGES = [
    edge("line", 1, "process", 14), edge("process", 14, "work_station", 102),
    edge("work_station", 102, "equipment_id", 200),
    edge("work_station", 103, "equipment_id", 201),
]
INDEX = {"factory": "FAC01", "version": "sample", "nodes": NODES, "edges": EDGES}
INDEX_NOLINE = {"factory": "FAC01", "version": "sample-noline",
                "nodes": [n for n in NODES if n["node_type"] != "line"],
                "edges": [e for e in EDGES if e["src_type"] != "line"]}


def _codes(nodes):
    return [str(n.get("code")) for n in nodes or []]


def main():
    # (1) CA02 suggests the CA01 line, never resolves to it.
    got = kg.suggest(INDEX, "CA02")
    check("CA02 -> suggest holds CA01", _codes(got) == ["CA01"], _codes(got))
    r = kg.resolve(INDEX, "CA02")
    check("CA02 -> status suggest", r["status"] == "suggest", r["status"])
    check("CA02 -> no single, no nodes", r["status"] != "single" and r["nodes"] == [], str(r))
    check("CA02 -> suggestion is the CA01 line", "CA01" in _codes(r["suggestions"]), str(r))
    r = kg.resolve(INDEX, "san luong line CA02 hom nay", node_code="CA02")
    check("CA02 as code -> still no resolve", r["status"] != "single" and r["nodes"] == [], str(r))
    r = kg.resolve(INDEX, "CA02 bia")
    check("CA02 bia -> still suggest, no nodes", r["status"] == "suggest" and r["nodes"] == [], str(r))
    check("MO02 -> suggest holds MO01 (not hard-coded CA01)",
          _codes(kg.suggest(INDEX, "MO02")) == ["MO01"], _codes(kg.suggest(INDEX, "MO02")))
    check("suggest respects limit=3", len(kg.suggest(INDEX, "CA02", limit=3)) <= 3)
    # (2) Near-but-different codes never resolve to CA01.
    for query in ("CA011", "XCA01", "A1B"):
        r = kg.resolve(INDEX, query)
        check("%s -> no resolve, no CA01 suggestion" % query,
              r["status"] != "single" and r["nodes"] == [] and "CA01" not in _codes(r["suggestions"]), str(r))
    # (3) A code close to nothing stays not_found.
    r = kg.resolve(INDEX, "XYZ99")
    check("XYZ99 -> not_found, no suggestion", r["status"] == "not_found" and r["suggestions"] == [], str(r))
    # (4) A mistyped station name suggests as before.
    r = kg.resolve(INDEX, "EOLE")
    check("EOLE -> suggest, EOL test machine first",
          r["status"] == "suggest" and kg.describe(r["suggestions"][0]).startswith("EOL test machine"), str(r))
    check("EOLE -> station suggestions unchanged with lines present",
          _codes(kg.suggest(INDEX, "EOLE")) == _codes(kg.suggest(INDEX_NOLINE, "EOLE")),
          (_codes(kg.suggest(INDEX, "EOLE")), _codes(kg.suggest(INDEX_NOLINE, "EOLE"))))
    # (5) A KG with no line node keeps the old result (fail open).
    check("no-line KG -> CA02 suggests nothing", kg.suggest(INDEX_NOLINE, "CA02") == [], _codes(kg.suggest(INDEX_NOLINE, "CA02")))
    r = kg.resolve(INDEX_NOLINE, "CA02")
    check("no-line KG -> CA02 not_found", r["status"] == "not_found" and r["suggestions"] == [], str(r))
    r = kg.resolve(INDEX_NOLINE, "EOLE")
    check("no-line KG -> EOLE suggests as before",
          r["status"] == "suggest" and kg.describe(r["suggestions"][0]).startswith("EOL test machine"), str(r))
    # (6) The suggest path of extract_typed_name, vi / en / ko, is unchanged.
    check("extract vi EOLE -> eole", kg.extract_typed_name("l\u1ed7i c\u1ee7a m\u00e1y EOLE h\u00f4m qua", INDEX) == ("eole", False))
    check("extract en EOLE -> eole", kg.extract_typed_name("error of machine EOLE yesterday", INDEX) == ("eole", False))
    check("extract ko EOLE -> eole",
          kg.extract_typed_name("\uc5b4\uc81c \uae30\uacc4 EOLE \uc624\ub958", INDEX) == ("eole", False))
    # A line code is not a station / machine typed name in any language.
    check("extract vi line CA02 -> None", kg.extract_typed_name("s\u1ea3n l\u01b0\u1ee3ng line CA02 h\u00f4m nay", INDEX) is None)
    check("extract en line CA02 -> None", kg.extract_typed_name("output of line CA02 today", INDEX) is None)
    check("extract ko line CA02 -> None",
          kg.extract_typed_name("\ub77c\uc778 CA02 \uc624\ub298", INDEX) is None)
    # (7) The line-code rule itself: same length, one substitution only.
    check("line score CA02/CA01 is 0.75", kg._line_code_score("CA02", "CA01") == 0.75, kg._line_code_score("CA02", "CA01"))
    check("line score CA011/CA01 is 0", kg._line_code_score("CA011", "CA01") == 0.0)
    check("line score XCA01/CA01 is 0", kg._line_code_score("XCA01", "CA01") == 0.0)
    check("line score A1B/CA01 is 0", kg._line_code_score("A1B", "CA01") == 0.0)
    check("line score XYZ99/CA01 is 0", kg._line_code_score("XYZ99", "CA01") == 0.0)
    print("%s \u2014 %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    if _FAILS:
        sys.exit(1)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    main()
