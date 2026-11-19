# -*- coding: utf-8 -*-
"""KHOAN-E683-M1-M9-LINE-SAN-LUONG-V1 (GS E683, chu SP E46-M9): a named line
in a san_luong question is resolved against the KG before any tool runs.
XYZ99 -> no call, not-in-catalogue; EOLE -> suggestion (the resolver's own
EOLE case); CA01 -> runs as before; KG unreadable -> fail open; a defect
question naming a station is unchanged. Small hand-written KG index (same
shape as test_kg_station_resolver, made-up codes). No Groq / MES / DB:
_execute_api is stubbed and counts its own calls. Run (from Backend):
python tests/test_m9_line_san_luong.py
"""
import asyncio
import io
import os
import sys
import types

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# Cut package has no app/ai/groq_keys.py: stub it in memory (raises on use).
import app.ai as _ai_pkg  # noqa: E402
_groq_stub = types.ModuleType("app.ai.groq_keys")


async def _chat_stub(*a, **k):
    raise RuntimeError("test m9: stub groq_keys, no real LLM")


_groq_stub.chat_async = _chat_stub
_groq_stub.has_keys = lambda: True
_groq_stub.soonest_wait = lambda: 0.0
_groq_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_groq_stub.chat_sync = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("test m9: stub groq_keys"))
_groq_stub.status = lambda: {}
_groq_stub.keys_overview = lambda: []
_groq_stub.GROQ_API_KEY = "stub"
sys.modules["app.ai.groq_keys"] = _groq_stub
_ai_pkg.groq_keys = _groq_stub

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402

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


INDEX = {"factory": "FAC01", "version": "sample", "nodes": [
    node("line", 1, "CA01", "CA01"), node("line", 2, "MO01", "MO01"),
    node("process", 10, "P-FINAL-CA", "Final inspection CA"),
    node("work_station", 100, "TMS-FI-C", "FINAL INSPECTION CASE"),
    node("equipment_id", 200, "TMS-035-0001", "EOL test machine"),
], "edges": [
    edge("line", 1, "process", 10), edge("process", 10, "work_station", 100),
    edge("work_station", 100, "equipment_id", 200),
]}

ROWS = [{"lineCode": "CA01", "actualQty": 100}, {"lineCode": "MO01", "actualQty": 50}]


async def _fake_kg(fac):
    return INDEX


async def _failing_kg(fac):
    raise dw_reader.DwUnavailable("test m9: KG unreadable")

def sl_plan(line_name, with_frame=True):
    """A san_luong execution plan as the selector builds it for
    'san luong line <name> hom nay' (prod.stat.line, group by line)."""
    plan = {"template_id": "prod.stat.line", "action": "statistic", "group_by": ["line"],
            "entity": "production", "endpoint": "/productionOrder/search", "method": "GET",
            "filters": {"factoryCode": "FAC01", "from": "2026-11-19", "to": "2026-11-19"},
            "locale": "vi", "khung": {"doi_tuong": []},
            "raw_query": "san luong line %s hom nay" % line_name}
    if line_name is not None:
        plan["filters"]["lineCode"] = line_name
        if with_frame:
            plan["khung"] = {"doi_tuong": [{"loai": "line", "nguyen_van": line_name}]}
    return plan


def defect_plan(station_name):
    return {"template_id": "quality.process_defect.raw", "action": "statistic",
            "entity": "quality", "endpoint": "/process-defect/search", "method": "GET",
            "filters": {"factoryCode": "FAC01"}, "locale": "vi",
            "khung": {"doi_tuong": [{"loai": "tram", "nguyen_van": station_name}]},
            "raw_query": "loi tram %s hom nay" % station_name}


def _run(plan, api_calls):
    adapter = ApiDataAdapter("http://khong-duoc-dung:1")

    async def fake_execute_api(p):
        api_calls.append(p)
        return list(ROWS)

    adapter._execute_api = fake_execute_api
    data_notes.begin()
    rows = asyncio.run(adapter.execute(plan))
    notes = " | ".join(vi for vi, _en in data_notes.snapshot()["notes"])
    return rows, notes


def main():
    saved_kg = dw_reader.kg_index
    dw_reader.kg_index = _fake_kg
    try:
        calls = []
        rows, notes = _run(sl_plan("XYZ99"), calls)
        check("(i) XYZ99 -> no rows", rows == [], rows)
        check("(i) XYZ99 -> 0 tool calls", calls == [], calls)
        check("(i) XYZ99 -> not-in-catalogue sentence", "chưa có trong danh mục" in notes, notes)
        check("(i) XYZ99 -> no figures", "100" not in notes and "50" not in notes, notes)

        calls = []
        rows, notes = _run(sl_plan("EOLE"), calls)
        check("(ii) EOLE -> no rows", rows == [], rows)
        check("(ii) EOLE -> 0 tool calls", calls == [], calls)
        check("(ii) EOLE -> suggests EOL test machine", "EOL test machine" in notes, notes)

        calls = []
        plan = sl_plan("CA01")
        rows, notes = _run(plan, calls)
        check("(iii) CA01 -> runs as before", rows == ROWS, rows)
        check("(iii) CA01 -> 1 tool call", len(calls) == 1, calls)
        check("(iii) CA01 -> line scope stashed",
              isinstance(plan.get("_kg_line_scope"), dict) and plan["_kg_line_scope"].get("kind") == "scope",
              plan.get("_kg_line_scope"))

        calls = []
        rows, notes = _run(sl_plan(None), calls)
        check("(iii-b) no line named -> runs as before", rows == ROWS and len(calls) == 1, (rows, calls))

        calls = []
        rows, notes = _run(sl_plan("XYZ99", with_frame=False), calls)
        check("(i-b) XYZ99 via filter only -> no rows", rows == [], rows)
        check("(i-b) XYZ99 via filter only -> 0 tool calls", calls == [], calls)

        calls = []
        rows, notes = _run(defect_plan("XYZ99"), calls)
        check("(v) defect station XYZ99 -> no rows", rows == [], rows)
        check("(v) defect station XYZ99 -> 0 tool calls", calls == [], calls)
        check("(v) defect station XYZ99 -> not-in-catalogue sentence", "chưa có trong danh mục" in notes, notes)
    finally:
        dw_reader.kg_index = saved_kg

    dw_reader.kg_index = _failing_kg
    try:
        calls = []
        rows, notes = _run(sl_plan("XYZ99"), calls)
        check("(iv) KG unreadable -> fail open, runs as before", rows == ROWS and len(calls) == 1, (rows, calls))
    finally:
        dw_reader.kg_index = saved_kg

    print("%s — %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
    if _FAILS:
        sys.exit(1)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    main()
