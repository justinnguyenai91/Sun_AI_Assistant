# -*- coding: utf-8 -*-
"""E312: scan_count_service.chay reads node and period from the ticket only.

Hand-written plan: a stub KG index (line CA01/CA02, station Final WS1 with
machine TMS-012-0001, station Air leak test 1 WS2) and stub readers
(50 serials source (i), 20 serials source (ii)). No LLM, no MES, no DB.
The ticket is the plan dict: args node_code / equipment / from / to / day,
and khung.doi_tuong / khung.thoi_gian. The question text and raw_query
are decoys: changing them must not change the answer.
Run (from Backend): python tests/test_e312_scan_from_ticket.py
"""
import asyncio
import io
import os
import sys
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader, eq_raw_api, scan_count_service as scs  # noqa: E402

fails = 0
n = 0


def check(name, cond, detail=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def run(coro):
    return asyncio.run(coro)


VN7 = timezone(timedelta(hours=7))
T0 = datetime(2026, 10, 1, 6, 0, tzinfo=VN7)
T1 = datetime(2026, 10, 2, 6, 0, tzinfo=VN7)
T3 = datetime(2026, 10, 3, 6, 0, tzinfo=VN7)

INDEX = {
    "factory": "FAC01",
    "version": 1,
    "nodes": [
        {"node_type": "line", "node_id": 1, "code": "CA01", "name": "CA01"},
        {"node_type": "line", "node_id": 2, "code": "CA02", "name": "CA02"},
        {"node_type": "work_station", "node_id": 3, "code": "WS1", "name": "Final"},
        {"node_type": "equipment", "node_id": 10, "code": "TMS-012-0001", "name": "M1"},
        {"node_type": "work_station", "node_id": 4, "code": "WS2", "name": "Air leak test 1"},
    ],
    "edges": [
        {"rel": "chua", "src_type": "line", "src_id": 1, "dst_type": "work_station", "dst_id": 3},
        {"rel": "chua", "src_type": "work_station", "src_id": 3, "dst_type": "equipment", "dst_id": 10},
        {"rel": "chua", "src_type": "line", "src_id": 2, "dst_type": "work_station", "dst_id": 4},
    ],
}


async def fake_index(factory):
    return INDEX


def counted(serials, cutoff):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": cutoff, "snapshot": "x"}


CALLS = {"stations": None, "equipment": None}


async def fake_scan_all(factory, codes, a, b):
    CALLS["stations"] = list(codes)
    return counted(50, b)


async def fake_raw(factory, ids, a, b):
    CALLS["equipment"] = list(ids)
    return counted(20, b)


async def fake_eq_api(factory, ids, a, b):
    return {"serials": 20, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0}


def plan(args, khung=None, text="", raw_query=None):
    out = {"filters": {"factoryCode": "FAC01"}, "args": args, "text": text, "locale": "en"}
    if khung is not None:
        out["khung"] = khung
    if raw_query is not None:
        out["raw_query"] = raw_query
    return out


def summary(out):
    result = out["result"]
    return (result["node"]["code"], result["period"]["t0"], result["period"]["t1"],
            (result.get("source1") or {}).get("serials"), (result.get("source2") or {}).get("serials"))


def try_plan(args, khung=None, text="", raw_query=None):
    """Run chay, catching the ask-again path so one red case cannot abort the file."""
    try:
        return ("ok", run(scs.chay(plan(args, khung=khung, text=text, raw_query=raw_query), index_loader=fake_index)))
    except scs.ScanClarify as e:
        return ("clarify", e.reason)

def node_code_cases():
    out = run(scs.chay(plan({"node_code": "WS1", "day": "2026-10-01"}, text="scan count WS1 2026-10-01"), index_loader=fake_index))
    check("node_code resolves the ticket node", summary(out) == ("CA01", T0, T1, 50, 20), str(summary(out)))
    check("node_code counts the station leaf set", CALLS["stations"] == ["WS1"], str(CALLS["stations"]))
    check("node_code counts the machine under the station", CALLS["equipment"] == [10], str(CALLS["equipment"]))


def period_cases():
    kind, out = try_plan({"node_code": "WS1", "from": "2026-10-01", "to": "2026-10-01"}, text="")
    check("period comes from args from/to", kind == "ok" and summary(out) == ("CA01", T0, T1, 50, 20), str((kind, out)))
    kind, out = try_plan({"node_code": "WS1"}, khung={"thoi_gian": {"from": "2026-10-01", "to": "2026-10-01"}}, text="")
    check("period comes from khung.thoi_gian from/to", kind == "ok" and summary(out) == ("CA01", T0, T1, 50, 20), str((kind, out)))
    kind, out = try_plan({"node_code": "WS1"}, khung={"thoi_gian": {"from": "2026-10-01", "to": "2026-10-02"}}, text="")
    check("period range covers both days", kind == "ok" and summary(out) == ("CA01", T0, T3, 50, 20), str((kind, out)))
    kind, out = try_plan({"node_code": "WS1", "time_window": {"day": "2026-10-01"}}, text="")
    check("period comes from args time_window day", kind == "ok" and summary(out) == ("CA01", T0, T1, 50, 20), str((kind, out)))


def frame_cases():
    khung = {"doi_tuong": [{"nguyen_van": "CA01", "loai": "line"}, {"nguyen_van": "final", "loai": "tram"}],
             "thoi_gian": {"from": "2026-10-01", "to": "2026-10-01"}}
    kind, out = try_plan({"line": "CA01"}, khung=khung, text="how many scans at Air leak test 1 on 2026-10-02")
    check("frame tram resolves the station, text names another station", kind == "ok" and summary(out) == ("CA01", T0, T1, 50, 20), str((kind, out)))
    kind, out = try_plan({"day": "2026-10-01"}, khung={"doi_tuong": [{"nguyen_van": "final", "loai": "tram"}]}, text="")
    check("frame tram resolves with empty text", kind == "ok" and summary(out) == ("CA01", T0, T1, 50, 20), str((kind, out)))
    kind, out = try_plan({"day": "2026-10-01"}, khung={"doi_tuong": [{"nguyen_van": "TMS-012-0001", "loai": "may"}]}, text="")
    check("frame may resolves the machine up to its station", kind == "ok" and summary(out) == ("WS1", T0, T1, 50, 20), str((kind, out)))
    check("frame may counts the named machine", kind == "ok" and CALLS["equipment"] == [10], str(CALLS["equipment"]))
    kind, out = try_plan({"equipment": "TMS-012-0001", "day": "2026-10-01"}, text="")
    check("args equipment resolves the machine code", kind == "ok" and summary(out) == ("WS1", T0, T1, 50, 20), str((kind, out)))

def clarify_cases():
    for name, args, khung in [
        ("no node at all", {"day": "2026-10-01"}, None),
        ("unknown node_code", {"node_code": "WS9", "day": "2026-10-01"}, None),
        ("frame line only names no station", {"day": "2026-10-01"}, {"doi_tuong": [{"nguyen_van": "CA01", "loai": "line"}]}),
    ]:
        try:
            run(scs.chay(plan(args, khung=khung, text="scan count WS1 2026-10-01"), index_loader=fake_index))
            check("missing node asks again: " + name, False)
        except scs.ScanClarify as e:
            check("missing node asks again: " + name, e.reason == "node_not_found", e.reason)
    try:
        run(scs.chay(plan({"node_code": "WS1"}, text=""), index_loader=fake_index))
        check("missing period asks again", False)
    except scs.ScanClarify as e:
        check("missing period asks again", e.reason == "missing_period", e.reason)


def invariance_cases():
    base = None
    for text in ("scan count WS1 2026-10-01", "scan count WS2 2026-10-02", "",
                 "how many scans at Air leak test 1 on 2026-10-02"):
        kind, out = try_plan({"node_code": "WS1", "day": "2026-10-01"}, text=text)
        got = summary(out) if kind == "ok" else (kind, out)
        if base is None:
            base = got
        check("same ticket, different text gives the same answer: %r" % text, got == base, str(got))
    for raw in (None, "scan count WS2 2026-10-02", ""):
        kind, out = try_plan({"node_code": "WS1", "day": "2026-10-01"}, text="scan count WS1 2026-10-01", raw_query=raw)
        got = summary(out) if kind == "ok" else (kind, out)
        check("same ticket, different raw_query gives the same answer: %r" % raw, got == base, str(got))
    khung = {"doi_tuong": [{"nguyen_van": "final", "loai": "tram"}],
             "thoi_gian": {"from": "2026-10-01", "to": "2026-10-01"}}
    base = None
    for text in ("", "scan count WS2 2026-10-02", "how many scans at Air leak test 1"):
        kind, out = try_plan({"line": "CA01"}, khung=khung, text=text)
        got = summary(out) if kind == "ok" else (kind, out)
        if base is None:
            base = got
        check("same frame, different text gives the same answer: %r" % text, got == base, str(got))

async def down_index(factory):
    raise dw_reader.DwUnavailable("dw off")


def warehouse_down_case():
    try:
        run(scs.chay(plan({"node_code": "WS1", "day": "2026-10-01"}, text=""), index_loader=down_index))
        check("warehouse down raises ScanClarify", False)
    except scs.ScanClarify as e:
        check("warehouse down raises ScanClarify", e.reason == "warehouse_unavailable", e.reason)


def source_guard():
    src = open(os.path.join(BACKEND, "app", "adapters", "scan_count_service.py"), encoding="utf-8").read()
    check("service never reads raw_query", "raw_query" not in src)
    check("service never reads user_input", "user_input" not in src)
    check("service uses no regex on the question", "re.search" not in src and "re.findall" not in src)
    check("period comes from args or the frame, never the question", 'plan.get("text")' not in src)


_orig = (dw_reader.scan_all_serials, dw_reader.raw_serials, eq_raw_api.fetch_raw_serials)
dw_reader.scan_all_serials = fake_scan_all
dw_reader.raw_serials = fake_raw
eq_raw_api.fetch_raw_serials = fake_eq_api
try:
    node_code_cases()
    period_cases()
    frame_cases()
    clarify_cases()
    invariance_cases()
    warehouse_down_case()
    source_guard()
finally:
    dw_reader.scan_all_serials, dw_reader.raw_serials, eq_raw_api.fetch_raw_serials = _orig
print("DAT — 0 loi / %d/%d ca dung" % (n, n) if fails == 0 else "CO LOI — %d loi / %d/%d ca dung" % (fails, n - fails, n))
sys.exit(1 if fails else 0)
