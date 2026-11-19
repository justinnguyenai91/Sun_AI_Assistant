# -*- coding: utf-8 -*-
"""KHOAN-E312-NODE-TEXT-XOA-V1: date / node code come from the ticket only.

scan_count, danh_muc and station_scope never scan the question text for a
date or a node code: the period comes from args (t0/t1, day/date, from/to)
and the node from args.node_code / equipmentCode or the ticket frame
object phrases (khung.doi_tuong nguyen_van). A date or a code that only
the question text carries asks back instead of answering. The frame used
here is a real ticket frame shape (khung.doi_tuong items with nguyen_van,
args from/to as reconcile_with_text sets them); the KG index is
hand-written, one line with one station, no real warehouse data.
Run (from Backend): python tests/test_e312_node_text_xoa.py
"""
import asyncio
import io
import os
import re
import sys
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import danh_muc_service as dms  # noqa: E402
from app.adapters import dw_reader, scan_count_service as scs  # noqa: E402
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


def node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code,
            "name": name, "state": "RUNNING", "aliases": []}


def edge(src_type, src_id, dst_type, dst_id):
    return {"src_type": src_type, "src_id": src_id, "rel": "chua",
            "dst_type": dst_type, "dst_id": dst_id}


INDEX = {"factory": "FAC01", "version": "sample", "nodes": [
    node("line", 1, "CAS01", "CAS01"),
    node("work_station", 30, "CAS01-030", "Station 030"),
], "edges": [edge("line", 1, "work_station", 30)]}

VN7 = timezone(timedelta(hours=7))
DAY = datetime(2026, 11, 17, 6, 0, tzinfo=VN7)
NEXT = datetime(2026, 11, 18, 6, 0, tzinfo=VN7)


async def fake_index(factory):
    return INDEX


def counted(serials, cutoff):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": cutoff, "snapshot": "x"}


def scan_cases():
    seen = {}

    async def fake_scan_all(factory, codes, a, b):
        seen["codes"] = list(codes)
        return counted(100, NEXT)

    orig_scan_all = dw_reader.scan_all_serials
    dw_reader.scan_all_serials = fake_scan_all
    try:
        # Ticket carries both the object and the period: right node and day.
        out = run(scs.chay({"filters": {"factoryCode": "FAC01"},
                            "args": {"from": "2026-11-17", "to": "2026-11-17"},
                            "khung": {"doi_tuong": [{"nguyen_van": "CAS01-030", "loai": "tram"}]},
                            "text": "CAS01-030 hom qua co bao nhieu luot quet", "locale": "vi"},
                           index_loader=fake_index))
        # The service reports the parent line as the node (pre-existing);
        # the framed station is what gets counted (workstation codes).
        check("scan frame object + period -> counts the framed station",
              seen.get("codes") == ["CAS01-030"], str(seen))
        check("scan frame object + period -> parent line reported",
              out["result"]["node"]["code"] == "CAS01", str(out["result"]["node"]))
        check("scan frame period -> 2026-11-17 production day",
              out["result"]["period"] == {"t0": DAY, "t1": NEXT}, str(out["result"]["period"]))
        check("scan frame count comes from source (i)", out["result"]["source1"]["serials"] == 100)
        check("scan frame answer prints the count", "100 serial" in out["chat_text"], out["chat_text"][:200])
        # Same through args day + node_code (no frame).
        out = run(scs.chay({"filters": {"factoryCode": "FAC01"},
                            "args": {"day": "2026-11-17", "node_code": "CAS01-030"},
                            "text": "hom qua co bao nhieu luot quet", "locale": "vi"},
                           index_loader=fake_index))
        check("scan args day + node_code -> right station and day",
              seen.get("codes") == ["CAS01-030"]
              and out["result"]["period"] == {"t0": DAY, "t1": NEXT}, str(seen))
        # The question text carries a date but the ticket has no period: ask back.
        try:
            run(scs.chay({"filters": {"factoryCode": "FAC01"}, "args": {},
                          "text": "CAS01-030 ngay 2026-11-17 co bao nhieu luot quet", "locale": "vi"},
                         index_loader=fake_index))
            check("scan text-only date -> missing_period clarify", False)
        except scs.ScanClarify as e:
            check("scan text-only date -> missing_period clarify", e.reason == "missing_period", e.reason)
        # The question text carries the node but the ticket names none: ask back.
        try:
            run(scs.chay({"filters": {"factoryCode": "FAC01"}, "args": {"day": "2026-11-17"},
                          "text": "CAS01-030 hom qua co bao nhieu luot quet", "locale": "vi"},
                         index_loader=fake_index))
            check("scan text-only node -> node_not_found clarify", False)
        except scs.ScanClarify as e:
            check("scan text-only node -> node_not_found clarify", e.reason == "node_not_found", e.reason)
    finally:
        dw_reader.scan_all_serials = orig_scan_all

def danh_muc_cases():
    # Station name is in the ticket frame but the KG has no such station: ask back.
    try:
        run(dms.chay({"filters": {"factoryCode": "FAC01"}, "args": {},
                      "khung": {"doi_tuong": [{"nguyen_van": "Tram Khong Co", "loai": "doi_tuong"}]},
                      "text": "tram Khong Co thuoc line nao", "locale": "vi"},
                     index_loader=fake_index))
        check("danh_muc frame station missing from KG -> ask back", False)
    except dms.DmClarify as e:
        check("danh_muc frame station missing from KG -> ask back", e.reason == "node_not_found", e.reason)
    # Same station name only in the question text, ticket names nothing:
    # the later missing_object rule asks back instead of listing lines.
    try:
        run(dms.chay({"filters": {"factoryCode": "FAC01"}, "args": {},
                      "text": "tram Khong Co thuoc line nao", "locale": "vi"},
                     index_loader=fake_index))
        check("danh_muc text-only station name -> missing_object ask-back", False)
    except dms.DmClarify as e:
        check("danh_muc text-only station name -> missing_object ask-back",
              e.reason == "missing_object", e.reason)
    # Frame station that IS in the KG answers from the frame.
    out = run(dms.chay({"filters": {"factoryCode": "FAC01"}, "args": {},
                        "khung": {"doi_tuong": [{"nguyen_van": "CAS01-030", "loai": "doi_tuong"}]},
                        "text": "tram CAS01-030 thuoc line nao", "locale": "vi"},
                       index_loader=fake_index))
    check("danh_muc frame station in KG -> station answer",
          out["result"]["kind"] == "catalogue"
          and out["rows"] and out["rows"][0].get("code") == "CAS01-030", str(out["result"]))


def station_scope_cases():
    async def never_loader(factory):
        raise AssertionError("index must not load without a ticket object")

    out = run(ss.resolve_for_plan({"filters": {"factoryCode": "FAC01"},
                                   "raw_query": "loi o tram CAS01-030 hom qua",
                                   "text": "loi o tram CAS01-030 hom qua"},
                                  index_loader=never_loader))
    check("station_scope no ticket object -> None, index untouched", out is None, str(out))
    out = run(ss.resolve_for_plan({"filters": {"factoryCode": "FAC01"},
                                   "khung": {"doi_tuong": [{"nguyen_van": "CAS01-030", "loai": "doi_tuong"}]},
                                   "text": "loi hom qua"},
                                  index_loader=fake_index))
    check("station_scope frame object -> scope on that station",
          isinstance(out, dict) and out.get("kind") == "scope"
          and out.get("station_codes") == ["CAS01-030"], str(out))


def source_cases():
    files = ["app/adapters/scan_count_service.py", "app/adapters/danh_muc_service.py",
             "app/adapters/station_scope.py"]
    for rel in files:
        src = open(os.path.join(BACKEND, rel), encoding="utf-8").read()
        check("%s never reads raw_query" % rel, "raw_query" not in src, rel)
        for m in re.finditer(r"re\.(findall|search)\(([^)]*)\)", src):
            check("%s regex call reads no question text: %s" % (rel, m.group(0)),
                  "text" not in m.group(2) and "raw_query" not in m.group(2), m.group(0))
    src = open(os.path.join(BACKEND, "app/adapters/scan_count_service.py"), encoding="utf-8").read()
    check("scan_count has no date regex on text", "re.search" not in src and "import re" not in src)
    src = open(os.path.join(BACKEND, "app/adapters/station_scope.py"), encoding="utf-8").read()
    check("station_scope never extracts a typed name from text",
          "extract_typed_name" not in src and "has_type_marker" not in src)


scan_cases()
danh_muc_cases()
station_scope_cases()
source_cases()
print("DAT — 0 loi / %d/%d ca dung" % (n, n) if fails == 0 else "CO LOI — %d loi / %d/%d ca dung" % (fails, n - fails, n))
sys.exit(1 if fails else 0)
